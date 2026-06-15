"""
Auto-generate score predictions for upcoming World Cup matches that
have no archive yet. Idempotent — matches that already have a valid
archive or cached prediction result are skipped.

Designed to run from a systemd timer (see deploy docs). Safe to run
manually for ad-hoc backfill. The --dry-run flag lists candidates
without making any prediction calls.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from wc_database import (
    get_connection,
    initialize_database,
    list_score_prediction_archives,
    now_iso,
)
from wc_predictions import prediction_for_match


# Default policy: act on matches whose kickoff is 30min..6h away.
# - Below 30min: too late, model inputs are stale and AI may refuse.
# - Above 6h: too early, lineups/odds move a lot; predictions churn
#   and burn DeepSeek quota for no gain.
DEFAULT_WINDOW_START_MIN = 30
DEFAULT_WINDOW_END_MIN = 6 * 60
# Hard cap to keep one timer tick bounded even if many matches start together.
DEFAULT_MAX_PER_RUN = 8


def _candidates(
    conn,
    *,
    window_start_min: int,
    window_end_min: int,
) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    start_min = now + timedelta(minutes=window_start_min)
    end_min = now + timedelta(minutes=window_end_min)
    rows = conn.execute(
        """
        SELECT id, start_time_utc, status
        FROM world_cup_matches
        WHERE status = 'upcoming'
          AND start_time_utc >= ?
          AND start_time_utc <= ?
        ORDER BY start_time_utc
        """,
        (start_min.isoformat(), end_min.isoformat()),
    ).fetchall()
    archived = {
        row["match_id"]
        for row in conn.execute(
            "SELECT DISTINCT match_id FROM score_prediction_archives"
        ).fetchall()
    }
    # Per-match cooldown: skip matches that already have a live (non-expired)
    # prediction result with status=ok — calling prediction_for_match() on them
    # is a cache hit and free, but we still avoid the round-trip cost and the
    # log noise. Matches with data_insufficient or expired results are
    # re-processed.
    now_iso_str = now.isoformat()
    live_ok_ids = {
        row["match_id"]
        for row in conn.execute(
            """
            SELECT DISTINCT match_id FROM score_prediction_results
            WHERE status = 'ok'
              AND (expires_at IS NULL OR expires_at > ?)
            """,
            (now_iso_str,),
        ).fetchall()
    }
    out: list[dict[str, Any]] = []
    for row in rows:
        if row["id"] in archived:
            continue
        if row["id"] in live_ok_ids:
            continue
        out.append(
            {
                "matchId": row["id"],
                "startTimeUtc": row["start_time_utc"],
            }
        )
    return out


def _filter_candidates(
    matches: list[dict[str, Any]],
    *,
    now: datetime,
    window_start_min: int,
    window_end_min: int,
    archived_ids: set[str],
    live_ok_ids: set[str],
) -> list[dict[str, Any]]:
    """Pure filter — no DB. Testable in isolation."""
    start = now + timedelta(minutes=window_start_min)
    end = now + timedelta(minutes=window_end_min)
    out: list[dict[str, Any]] = []
    for m in matches:
        if m.get("status") != "upcoming":
            continue
        kickoff_text = str(m.get("start_time_utc") or m.get("startTimeUtc") or "")
        if kickoff_text.endswith("Z"):
            kickoff_text = kickoff_text[:-1] + "+00:00"
        try:
            kickoff = datetime.fromisoformat(kickoff_text)
        except ValueError:
            continue
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        if not (start <= kickoff <= end):
            continue
        match_id = m["id"]
        if match_id in archived_ids:
            continue
        if match_id in live_ok_ids:
            continue
        out.append({"matchId": match_id, "startTimeUtc": kickoff.isoformat()})
    return out


def _format_eta(start_time_utc: str) -> str:
    text = str(start_time_utc)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        kickoff = datetime.fromisoformat(text)
    except ValueError:
        return start_time_utc
    delta = kickoff - datetime.now(timezone.utc)
    minutes = int(delta.total_seconds() // 60)
    if minutes < 0:
        return f"kickoff in {-minutes}m (past)"
    if minutes < 60:
        return f"kickoff in {minutes}m"
    return f"kickoff in {minutes // 60}h{minutes % 60}m"


def run(
    *,
    dry_run: bool,
    window_start_min: int,
    window_end_min: int,
    max_per_run: int,
    verbose: bool = True,
) -> dict[str, Any]:
    initialize_database()
    started_at = now_iso()
    started = time.time()
    with get_connection() as conn:
        candidates = _candidates(
            conn,
            window_start_min=window_start_min,
            window_end_min=window_end_min,
        )
    selected = candidates[:max_per_run]
    skipped = candidates[max_per_run:]

    print(
        f"[auto-predict] window=+{window_start_min}m..+{window_end_min}m "
        f"candidates={len(candidates)} selected={len(selected)} "
        f"skipped_over_cap={len(skipped)} dry_run={dry_run}"
    )
    if skipped and verbose:
        for c in skipped:
            print(f"  [skip-cap] {c['matchId']} ({_format_eta(c['startTimeUtc'])})")

    succeeded: list[str] = []
    failed: list[tuple[str, str]] = []
    for c in selected:
        match_id = c["matchId"]
        eta = _format_eta(c["startTimeUtc"])
        if dry_run:
            print(f"  [dry-run] {match_id} {eta}")
            continue
        t0 = time.time()
        try:
            result = prediction_for_match(match_id)
        except Exception as exc:  # pragma: no cover - defensive
            failed.append((match_id, repr(exc)))
            print(f"  [fail]    {match_id} {eta} — {exc!r} ({time.time() - t0:.1f}s)")
            continue
        status = result.get("status", "unknown")
        primary = (result.get("primaryScore") or {}).get("label", "?")
        ai_status = result.get("aiStatus", "?")
        elapsed = time.time() - t0
        if status == "ok":
            succeeded.append(match_id)
            print(f"  [ok]      {match_id} {eta} → {primary} ai={ai_status} ({elapsed:.1f}s)")
        else:
            failed.append((match_id, status))
            print(f"  [skip]    {match_id} {eta} — status={status} ai={ai_status} ({elapsed:.1f}s)")

    summary = {
        "startedAt": started_at,
        "durationSeconds": round(time.time() - started, 2),
        "candidates": len(candidates),
        "selected": len(selected),
        "skipped": len(skipped),
        "succeeded": succeeded,
        "failed": failed,
        "dryRun": dry_run,
        "windowStartMinutes": window_start_min,
        "windowEndMinutes": window_end_min,
        "maxPerRun": max_per_run,
    }
    print(
        f"[auto-predict] done succeeded={len(succeeded)} failed={len(failed)} "
        f"elapsed={summary['durationSeconds']}s"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="List candidates without calling the prediction API.")
    parser.add_argument("--window-start-min", type=int, default=DEFAULT_WINDOW_START_MIN)
    parser.add_argument("--window-end-min", type=int, default=DEFAULT_WINDOW_END_MIN)
    parser.add_argument("--max-per-run", type=int, default=DEFAULT_MAX_PER_RUN)
    parser.add_argument("--db", help="SQLite database path override.")
    args = parser.parse_args()
    if args.db:
        os.environ["SPORTSBOARD_DB_PATH"] = args.db
    run(
        dry_run=args.dry_run,
        window_start_min=args.window_start_min,
        window_end_min=args.window_end_min,
        max_per_run=args.max_per_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
