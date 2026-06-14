from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))


HISTORICAL_PREDICTIONS = [
    {
        "matchId": "wc-760415",
        "homeTeam": "Mexico",
        "awayTeam": "South Africa",
        "predictedHomeGoals": 2,
        "predictedAwayGoals": 0,
    },
    {
        "matchId": "wc-760414",
        "homeTeam": "South Korea",
        "awayTeam": "Czechia",
        "predictedHomeGoals": 1,
        "predictedAwayGoals": 1,
    },
    {
        "matchId": "wc-760416",
        "homeTeam": "Canada",
        "awayTeam": "Bosnia-Herzegovina",
        "awayAliases": ["Bosnia and Herzegovina"],
        "predictedHomeGoals": 1,
        "predictedAwayGoals": 1,
    },
    {
        "matchId": "wc-760417",
        "homeTeam": "United States",
        "awayTeam": "Paraguay",
        "predictedHomeGoals": 1,
        "predictedAwayGoals": 0,
    },
]

MODEL_VERSION = "historical_ai_user_reported_v1"
AI_STATUS = "historical_user_reported"
PREDICTED_SOURCE = "historical_ai_prediction"


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed user-reported historical AI score predictions.")
    parser.add_argument("--db", help="SQLite database path. Defaults to SPORTSBOARD_DB_PATH or instance/sportsboard.sqlite3.")
    args = parser.parse_args()
    if args.db:
        os.environ["SPORTSBOARD_DB_PATH"] = args.db

    from wc_database import archive_score_prediction, get_connection, get_match, initialize_database, transaction

    initialize_database()
    inserted = 0
    with get_connection() as conn:
        for item in HISTORICAL_PREDICTIONS:
            match = get_match(conn, item["matchId"])
            if not match:
                raise SystemExit(f"Missing match in database: {item['matchId']}")
            _assert_match_names(match, item)
            result = _prediction_result(match, item)
            with transaction(conn):
                archive_id = archive_score_prediction(conn, item["matchId"], None, result)
            if archive_id:
                inserted += 1
                print(f"{item['matchId']} {item['homeTeam']} {result['primaryScore']['label']} {item['awayTeam']} -> {archive_id}")
    print(f"seeded {inserted} historical score prediction archive(s)")
    return 0


def _assert_match_names(match: dict[str, Any], item: dict[str, Any]) -> None:
    home = (match.get("homeTeam") or {}).get("displayName")
    away = (match.get("awayTeam") or {}).get("displayName")
    home_names = {item["homeTeam"], *(item.get("homeAliases") or [])}
    away_names = {item["awayTeam"], *(item.get("awayAliases") or [])}
    if home not in home_names or away not in away_names:
        raise SystemExit(
            f"Match team mismatch for {item['matchId']}: expected "
            f"{item['homeTeam']} vs {item['awayTeam']}, got {home} vs {away}"
        )


def _prediction_result(match: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    generated_at = _estimated_generated_at(match)
    home_goals = int(item["predictedHomeGoals"])
    away_goals = int(item["predictedAwayGoals"])
    input_hash = hashlib.sha256(
        f"{MODEL_VERSION}|{item['matchId']}|{home_goals}-{away_goals}|{generated_at}".encode("utf-8")
    ).hexdigest()[:16]
    actual_home = (match.get("homeTeam") or {}).get("score")
    actual_away = (match.get("awayTeam") or {}).get("score")
    return {
        "matchId": item["matchId"],
        "status": "ok",
        "aiStatus": AI_STATUS,
        "modelVersion": MODEL_VERSION,
        "generatedAt": generated_at,
        "inputHash": input_hash,
        "modelInputs": {
            "source": "user_reported_historical_ai_prediction",
            "generatedAtEstimated": True,
        },
        "headline": "Historical AI score prediction reported by user.",
        "primaryScore": {
            "label": f"{home_goals}-{away_goals}",
            "homeGoals": home_goals,
            "awayGoals": away_goals,
            "source": PREDICTED_SOURCE,
        },
        "pickType": "primary",
        "reasoning": [],
        "riskNotes": [],
        "dataNotes": ["Historical AI prediction was reported by the user and was not regenerated."],
        "citedSignals": [],
        "dataWarnings": ["Historical generatedAt is estimated as one hour before kickoff."],
        "historicalPrediction": {
            "reportedBy": "user",
            "generatedAtEstimated": True,
            "actualScore": {
                "homeGoals": actual_home,
                "awayGoals": actual_away,
                "label": f"{actual_home}-{actual_away}" if actual_home is not None and actual_away is not None else None,
            },
        },
    }


def _estimated_generated_at(match: dict[str, Any]) -> str:
    raw = match.get("startTime") or match.get("startTimeUtc") or match.get("start_time_utc")
    if not raw:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    text = str(raw)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        kickoff = datetime.fromisoformat(text)
    except ValueError:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return (kickoff - timedelta(hours=1)).isoformat()


if __name__ == "__main__":
    raise SystemExit(main())
