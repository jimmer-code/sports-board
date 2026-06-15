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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

import wc_jobs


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
    rows = conn.execute(
        "SELECT id, start_time_utc, status FROM world_cup_matches ORDER BY start_time_utc"
    ).fetchall()
    archived_ids = {row["match_id"] for row in conn.execute("SELECT DISTINCT match_id FROM score_prediction_archives").fetchall()}
    live_ok_ids = {
        row["match_id"]
        for row in conn.execute(
            """
            SELECT DISTINCT match_id FROM score_prediction_results
            WHERE status = 'ok'
              AND (expires_at IS NULL OR expires_at > ?)
            """,
            (datetime.now(timezone.utc).isoformat(),),
        ).fetchall()
    }
    matches = [{"id": row["id"], "status": row["status"], "start_time_utc": row["start_time_utc"]} for row in rows]
    return wc_jobs.filter_upcoming_prediction_candidates(
        matches,
        now=datetime.now(timezone.utc),
        window_start_min=window_start_min,
        window_end_min=window_end_min,
        archived_ids=archived_ids,
        live_ok_ids=live_ok_ids,
    )


def _filter_candidates(
    matches: list[dict[str, Any]],
    *,
    now: datetime,
    window_start_min: int,
    window_end_min: int,
    archived_ids: set[str],
    live_ok_ids: set[str],
) -> list[dict[str, Any]]:
    """Compatibility wrapper for the shared wc_jobs filter."""
    return wc_jobs.filter_upcoming_prediction_candidates(
        matches,
        now=now,
        window_start_min=window_start_min,
        window_end_min=window_end_min,
        archived_ids=archived_ids,
        live_ok_ids=live_ok_ids,
    )


def _format_eta(start_time_utc: str) -> str:
    return wc_jobs.format_eta(start_time_utc)


def run(
    *,
    dry_run: bool,
    window_start_min: int,
    window_end_min: int,
    max_per_run: int,
    verbose: bool = True,
) -> dict[str, Any]:
    result = wc_jobs.run_task(
        "predict:upcoming",
        trigger="legacy_script",
        options={
            "dry_run": dry_run,
            "window_start_min": window_start_min,
            "window_end_min": window_end_min,
            "max_per_run": max_per_run,
            "verbose": verbose,
        },
    )
    return result.get("summary") or {}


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
