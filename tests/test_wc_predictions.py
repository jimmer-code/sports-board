from __future__ import annotations

from wc_database import get_connection, initialize_database, transaction, upsert_schedule_events
from wc_predictions import calculate_prediction, poisson_score_matrix, prediction_for_match


def _event():
    return {
        "id": "wc-cache-1",
        "sport": "wc",
        "sourceEventId": "cache-1",
        "stage": "Group Stage",
        "status": "upcoming",
        "startTime": "2026-06-13T03:00:00+08:00",
        "headline": "Cache Test",
        "venue": "Cache Stadium",
        "home": {"name": "Home", "code": "HOM"},
        "away": {"name": "Away", "code": "AWY"},
        "odds": {
            "primaryMarket": {
                "marketId": "m1",
                "marketKey": "h2h",
                "marketType": "three_way_result",
                "sourceKey": "test-provider",
                "capturedAt": "2026-06-12T00:00:00Z",
                "outcomes": [
                    {"outcomeKey": "home", "rawImpliedProbability": 0.5},
                    {"outcomeKey": "draw", "rawImpliedProbability": 0.25},
                    {"outcomeKey": "away", "rawImpliedProbability": 0.25},
                ],
            },
        },
    }


def test_prediction_returns_data_insufficient_without_market_prior():
    result = calculate_prediction({"matchId": "wc-test", "warnings": []})
    assert result["status"] == "data_insufficient"
    assert result["aiStatus"] == "not_requested"
    assert result["primaryScore"] is None
    assert result["primaryScoreline"] is None


def test_prediction_uses_bookmaker_prior_for_scoreline_matrix(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    result = calculate_prediction({
        "matchId": "wc-test",
        "bookmakerMarketPrior": {
            "probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25},
            "source": {"source": "test"},
        },
        "warnings": [],
    })
    assert result["status"] == "ok"
    assert result["aiStatus"] == "not_configured"
    assert result["primaryScore"]["source"] == "deterministic_baseline"
    assert result["baselineModel"]["primaryScoreline"]["label"] == result["primaryScoreline"]["label"]
    assert result["bookmakerView"]["status"] == "available"
    assert result["polymarketView"]["status"] == "no_mapped_markets"
    assert result["primaryScoreline"]["label"]
    assert result["probabilities"]["homeWin"] > result["probabilities"]["awayWin"]


def test_poisson_matrix_is_normalized():
    matrix = poisson_score_matrix(1.4, 1.0)
    assert abs(sum(matrix.values()) - 1.0) < 0.000001


def test_prediction_for_match_reuses_cached_result(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_event()],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
            )
    first = prediction_for_match("wc-cache-1")
    second = prediction_for_match("wc-cache-1")
    assert first["status"] == "ok"
    assert second["status"] == "ok"
    assert first["inputHash"] == second["inputHash"]
    assert first["generatedAt"] == second["generatedAt"]
