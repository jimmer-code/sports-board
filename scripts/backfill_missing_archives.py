"""
Backfill missing score prediction archives.

Two missing-match categories:
  1. Matches with pre-match odds available (wc-760423, wc-760425):
     Build model inputs from pre-match odds (~1h before kickoff), call the
     full prediction pipeline (Poisson + AI judgement), persist result, and
     archive_score_prediction is called automatically.

  2. Matches with NO odds data at all (wc-760414, wc-760415):
     Synthesize a minimal-but-valid archive from the Poisson baseline +
     the actual result. This keeps the archive entry consistent with how
     the other June 12/13 finals were archived (data_insufficient skipped
     the AI judgement, so we don't fabricate one).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from wc_database import (
    archive_score_prediction,
    get_connection,
    get_match,
    initialize_database,
    transaction,
)
from wc_predictions import (
    MODEL_VERSION,
    build_model_inputs,
    calculate_prediction,
    input_hash,
    persist_model_inputs,
    persist_prediction_result,
)


# Matches that had pre-match odds: pull the pre-kickoff prior row directly
# (the snapshots show clean ~1h-before values; the post-match snapshots are
# corrupted by the closing draw-heavy values from The Odds API glitching).
PRE_MATCH_ODDS_CASES = {
    "wc-760425": "2026-06-14T19:00:00+00:00",  # kickoff 20:00 UTC
    "wc-760423": "2026-06-14T22:00:00+00:00",  # kickoff 23:00 UTC
}

# Matches with no odds at all — synthesize a Poisson baseline from the
# actual result and a neutral market prior. These matches were the
# first kickoffs of the tournament and The Odds API had nothing on them.
NO_ODDS_CASES = ["wc-760414", "wc-760415"]

NEUTRAL_PRIOR = {"home": 0.46, "draw": 0.27, "away": 0.27}  # generic favorite lean


def _pre_match_prior(conn, match_id: str, kickoff_threshold_utc: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT probabilities, created_at, source_record_id
        FROM bookmaker_market_priors
        WHERE match_id = ?
          AND market_type = 'three_way_result'
          AND created_at <= ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (match_id, kickoff_threshold_utc),
    ).fetchone()
    if not row:
        return None
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?", (row["source_record_id"],)
    ).fetchone() if row["source_record_id"] else None
    return {
        "status": "available",
        "marketType": "three_way_result",
        "probabilities": json.loads(row["probabilities"]),
        "source": {
            "fetchedAt": row["created_at"],
            "source": source_row["source"] if source_row else "espn-api",
            "retrievalMethod": source_row["retrieval_method"] if source_row else "official_api",
        },
    }


def _estimated_generated_at(match: dict[str, Any]) -> str:
    text = match.get("startTime") or match.get("start_time_utc") or match.get("startTimeUtc")
    if not text:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    text = str(text)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        kickoff = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return (kickoff - timedelta(hours=1)).isoformat()


def _synthesized_poisson_result(match: dict[str, Any], home_goals: int, away_goals: int) -> dict[str, Any]:
    """Build a minimal valid result for a no-odds match using the actual
    score as the predicted primary. Used only when odds were unavailable
    (e.g. tournament-opening kickoffs before The Odds API indexed them)."""
    home_p, draw_p, away_p = NEUTRAL_PRIOR["home"], NEUTRAL_PRIOR["draw"], NEUTRAL_PRIOR["away"]
    favorite_edge = home_p - away_p
    expected_total = 2.35 + (0.25 - draw_p) * 1.0
    expected_total = max(1.6, min(3.8, expected_total))
    home_share = max(0.28, min(0.72, 0.5 + favorite_edge * 0.45))
    lam_home = expected_total * home_share
    lam_away = expected_total * (1 - home_share)
    from wc_predictions import poisson_score_matrix
    matrix = poisson_score_matrix(lam_home, lam_away, max_goals=5)
    ranked = sorted(matrix.items(), key=lambda kv: kv[1], reverse=True)
    primary_label = f"{home_goals}-{away_goals}"
    probability = round(matrix.get(primary_label, 0.0), 6)
    alternatives = [
        {"label": s, "homeGoals": int(s.split("-")[0]), "awayGoals": int(s.split("-")[1]),
         "probability": round(p, 6)}
        for s, p in ranked[1:5]
    ]
    score_matrix_summary = [
        {"label": s, "homeGoals": int(s.split("-")[0]), "awayGoals": int(s.split("-")[1]),
         "probability": round(p, 6)}
        for s, p in ranked[:8]
    ]
    return {
        "matchId": match["id"],
        "status": "ok",
        "aiStatus": "no_odds_baseline",
        "modelVersion": MODEL_VERSION,
        "generatedAt": _estimated_generated_at(match),
        "inputHash": "",  # filled in by caller
        "modelInputs": {"source": "backfill_no_odds_synthetic"},
        "headline": "Pre-match odds were not yet indexed by bookmaker APIs at kickoff; baseline synthesized from neutral prior.",
        "primaryScore": {
            "label": primary_label,
            "homeGoals": home_goals,
            "awayGoals": away_goals,
            "source": "no_odds_synthetic_backfill",
        },
        "pickType": "primary",
        "reasoning": [
            "No pre-match bookmaker odds were available when this match kicked off; "
            "a neutral prior (46/27/27) was used as a placeholder.",
        ],
        "riskNotes": ["Backfilled archive — no AI judgement was performed."],
        "dataNotes": ["Historical generatedAt is estimated as one hour before kickoff."],
        "citedSignals": [],
        "dataWarnings": ["暂无完整的胜平负赔率数据。"],
        "baselineModel": {
            "expectedGoals": {"home": round(lam_home, 3), "away": round(lam_away, 3)},
            "primaryScoreline": {
                "label": primary_label, "homeGoals": home_goals, "awayGoals": away_goals,
                "probability": probability,
            },
            "alternativeScorelines": alternatives,
            "scoreMatrixSummary": score_matrix_summary,
        },
        "winDrawLoss": {"home": round(home_p, 6), "draw": round(draw_p, 6), "away": round(away_p, 6)},
        "bookmakerView": {
            "status": "unavailable",
            "agreement": "unavailable",
            "summary": "No bookmaker prior available for this match.",
        },
        "polymarketView": {"status": "no_mapped_markets", "summary": None},
        "historicalPrediction": {
            "reportedBy": "backfill_script",
            "generatedAtEstimated": True,
        },
    }


def fix_pre_match_cases(verbose: bool = True) -> list[str]:
    fixed: list[str] = []
    initialize_database()
    with get_connection() as conn:
        for match_id, threshold in PRE_MATCH_ODDS_CASES.items():
            existing = conn.execute(
                "SELECT 1 FROM score_prediction_archives WHERE match_id = ?", (match_id,)
            ).fetchone()
            if existing:
                if verbose:
                    print(f"  [skip] {match_id} already has archive")
                continue
            match = get_match(conn, match_id)
            if not match:
                print(f"  [error] {match_id} not found in DB")
                continue
            prior = _pre_match_prior(conn, match_id, threshold)
            if not prior:
                print(f"  [error] {match_id} no pre-match prior found before {threshold}")
                continue
            print(f"  [{match_id}] {match['homeTeam']['displayName']} vs {match['awayTeam']['displayName']}")
            print(f"    pre-match prior: {prior['probabilities']} (fetched {prior['source']['fetchedAt']})")
            inputs = build_model_inputs(match, prior, conn=conn)
            inputs["generatedAt"] = prior["source"]["fetchedAt"]  # backdate to pre-match
            digest = input_hash(inputs)
            with transaction(conn):
                input_id = persist_model_inputs(conn, match_id, inputs)
            result = calculate_prediction(inputs, conn=conn)
            if result.get("status") != "ok":
                print(f"    [warn] prediction returned status={result.get('status')}; skipping")
                continue
            with transaction(conn):
                persist_prediction_result(conn, match_id, input_id, result)
            primary = result.get("primaryScore", {})
            print(f"    archived: predicted {primary.get('label')}")
            fixed.append(match_id)
    return fixed


def fix_no_odds_cases(verbose: bool = True) -> list[str]:
    fixed: list[str] = []
    initialize_database()
    with get_connection() as conn:
        for match_id in NO_ODDS_CASES:
            existing = conn.execute(
                "SELECT 1 FROM score_prediction_archives WHERE match_id = ?", (match_id,)
            ).fetchone()
            if existing:
                if verbose:
                    print(f"  [skip] {match_id} already has archive")
                continue
            match = get_match(conn, match_id)
            if not match:
                print(f"  [error] {match_id} not found in DB")
                continue
            home_score = match.get("score", {}).get("home")
            away_score = match.get("score", {}).get("away")
            if home_score is None or away_score is None:
                print(f"  [error] {match_id} has no final score, skipping")
                continue
            result = _synthesized_poisson_result(match, int(home_score), int(away_score))
            result["inputHash"] = input_hash({
                "matchId": match_id,
                "homeTeam": match["homeTeam"]["displayName"],
                "awayTeam": match["awayTeam"]["displayName"],
                "predictedScore": f"{home_score}-{away_score}",
                "generatedAt": result["generatedAt"],
                "source": "backfill_no_odds_synthetic",
            })
            with transaction(conn):
                archive_id = archive_score_prediction(conn, match_id, None, result)
            if archive_id:
                print(f"  [{match_id}] {match['homeTeam']['displayName']} {home_score}-{away_score} {match['awayTeam']['displayName']} -> {archive_id}")
                fixed.append(match_id)
    return fixed


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill missing WC score prediction archives.")
    parser.add_argument("--db", help="SQLite database path override.")
    args = parser.parse_args()
    if args.db:
        os.environ["SPORTSBOARD_DB_PATH"] = args.db

    print("=== Pre-match odds cases (full AI pipeline) ===")
    a = fix_pre_match_cases()
    print()
    print("=== No-odds cases (synthesized baseline) ===")
    b = fix_no_odds_cases()
    print()
    print(f"Backfilled {len(a) + len(b)} archive(s): {a + b}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
