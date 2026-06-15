from __future__ import annotations

import pytest

from wc_database import get_connection, initialize_database, prediction_archive_for_match, transaction, upsert_schedule_events
from wc_predictions import build_model_inputs, calculate_prediction, input_hash, poisson_score_matrix, prediction_for_match, stream_prediction_for_match


@pytest.fixture(autouse=True)
def no_live_polymarket_network(monkeypatch):
    monkeypatch.setattr("wc_polymarket.fetch_world_cup_events", lambda: [])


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


def test_model_inputs_include_squad_reference_without_promoting_it_to_lineup():
    inputs = build_model_inputs(
        {
            "id": "wc-squad-1",
            "homeTeam": {"displayName": "Mexico"},
            "awayTeam": {"displayName": "South Africa"},
            "squadReference": {
                "home": {
                    "status": "fresh",
                    "provider": "apifootball",
                    "playerCount": 1,
                    "positions": {"Forward": ["Santiago Gimenez"]},
                    "corePlayerPool": [{"playerId": "1", "displayName": "Santiago Gimenez", "position": "Forward"}],
                    "source": {"rawPayloadHash": "sha256:test"},
                },
                "away": {"status": "unavailable", "playerCount": 0},
            },
        },
        {
            "probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25},
            "source": {"source": "test"},
        },
    )

    assert inputs["squadReference"]["home"]["corePlayerPool"][0]["displayName"] == "Santiago Gimenez"
    assert "source" not in inputs["squadReference"]["home"]
    assert any("不是预计首发或确认首发" in warning for warning in inputs["warnings"])
    assert inputs["teamProfiles"]["home"]["status"] == "available"
    assert inputs["teamProfiles"]["home"]["fifaRank"] == 14
    assert inputs["teamProfiles"]["away"]["status"] == "available"
    assert inputs["teamProfiles"]["away"]["fifaRank"] == 60


def test_model_inputs_use_live_polymarket_sports_page_summary(monkeypatch):
    monkeypatch.setattr(
        "wc_polymarket.fetch_world_cup_events",
        lambda: [
            {
                "slug": "fifwc-esp-cvi-2026-06-15",
                "title": "Spain vs. Cabo Verde",
                "updatedAt": "2026-06-15T13:25:49Z",
                "teams": [
                    {"name": "Spain", "abbreviation": "ESP", "ordering": "home"},
                    {"name": "Cabo Verde", "abbreviation": "CVI", "ordering": "away"},
                ],
                "markets": [
                    {
                        "question": "Will Spain win on 2026-06-15?",
                        "slug": "fifwc-esp-cvi-2026-06-15-esp",
                        "sportsMarketType": "moneyline",
                        "outcomes": ["Yes", "No"],
                        "outcomePrices": ["0.925", "0.075"],
                    },
                    {
                        "question": "Will Spain vs. Cabo Verde end in a draw?",
                        "slug": "fifwc-esp-cvi-2026-06-15-draw",
                        "sportsMarketType": "moneyline",
                        "outcomes": ["Yes", "No"],
                        "outcomePrices": ["0.0575", "0.9425"],
                    },
                    {
                        "question": "Will Cabo Verde win on 2026-06-15?",
                        "slug": "fifwc-esp-cvi-2026-06-15-cvi",
                        "sportsMarketType": "moneyline",
                        "outcomes": ["Yes", "No"],
                        "outcomePrices": ["0.0245", "0.9755"],
                    },
                    {
                        "question": "Spain vs. Cabo Verde: Spread",
                        "groupItemTitle": "Spain (-2.5)",
                        "sportsMarketType": "spreads",
                        "outcomes": ["Spain", "Cabo Verde"],
                        "outcomePrices": ["0.585", "0.415"],
                        "volume": 100,
                    },
                    {
                        "question": "Spain vs. Cabo Verde: O/U 3.5",
                        "groupItemTitle": "Spain vs. Cabo Verde: O/U 3.5",
                        "sportsMarketType": "totals",
                        "outcomes": ["Over", "Under"],
                        "outcomePrices": ["0.535", "0.465"],
                        "volume": 100,
                    },
                ],
            }
        ],
    )

    inputs = build_model_inputs(
        {
            "id": "wc-esp-cpv",
            "homeTeam": {"displayName": "Spain", "countryCode": "ESP"},
            "awayTeam": {"displayName": "Cape Verde", "countryCode": "CPV"},
        },
        {"probabilities": {"home": 0.9, "draw": 0.07, "away": 0.03}},
    )

    signals = inputs["polymarketSignals"]
    summary = signals["summary"]
    assert signals["status"] == "live_sports_page"
    assert summary["eventSlug"] == "fifwc-esp-cvi-2026-06-15"
    assert summary["probabilities"] == {"home": 0.925, "draw": 0.0575, "away": 0.0245}
    assert summary["marketStatuses"] == {
        "moneyline": "available",
        "spread": "available",
        "total": "available",
    }


def test_model_inputs_promote_confirmed_match_lineups_over_squad_reference(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    match = {
        "id": "wc-lineup-1",
        "homeTeam": {"id": "team_mex", "displayName": "Mexico"},
        "awayTeam": {"id": "team_rsa", "displayName": "South Africa"},
        "lineups": [
            {
                "teamId": "team_mex",
                "lineupType": "confirmed",
                "formation": "4-3-3",
                "starters": [
                    {"playerId": "1", "displayName": "Starter A", "jersey": "9", "position": "CF", "isCaptain": True},
                ],
                "bench": [{"playerId": "2", "displayName": "Bench A"}],
                "captain": "Starter A",
                "confidence": "high",
                "source": {"provider": "fotmob", "fetchedAt": "2026-06-13T18:15:00Z"},
            },
            {
                "teamId": "team_rsa",
                "lineupType": "confirmed",
                "formation": "5-3-2",
                "starters": [{"playerId": "3", "displayName": "Starter B"}],
                "bench": [],
                "confidence": "high",
                "source": {"provider": "fotmob"},
            },
        ],
        "squadReference": {
            "home": {
                "status": "fresh",
                "playerCount": 1,
                "corePlayerPool": [{"playerId": "99", "displayName": "Pool Player", "position": "Forward"}],
            },
            "away": {"status": "unavailable", "playerCount": 0},
        },
    }

    inputs = build_model_inputs(match, {"probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25}})
    result = calculate_prediction(inputs)

    assert inputs["matchLineups"]["status"] == "confirmed"
    assert inputs["matchLineups"]["home"]["formation"] == "4-3-3"
    assert inputs["matchLineups"]["home"]["starters"][0]["displayName"] == "Starter A"
    assert any("赛前首发阵容已公布" in warning for warning in inputs["warnings"])
    assert result["baselineModel"]["primaryScoreline"]["label"]
    assert result["modelInputs"]["matchLineups"]["home"]["starters"][0]["displayName"] == "Starter A"


def test_input_hash_changes_when_confirmed_lineup_arrives():
    base = {
        "modelVersion": "test",
        "matchId": "wc-lineup-hash",
        "homeTeam": "Mexico",
        "awayTeam": "South Africa",
        "bookmakerMarketPrior": {
            "probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25},
        },
        "matchLineups": {
            "status": "unavailable",
            "home": {"status": "unavailable", "starters": [], "bench": []},
            "away": {"status": "unavailable", "starters": [], "bench": []},
        },
    }
    with_lineup = {
        **base,
        "matchLineups": {
            "status": "confirmed",
            "home": {"status": "confirmed", "formation": "4-3-3", "starters": [{"displayName": "Starter A"}], "bench": []},
            "away": {"status": "confirmed", "formation": "5-3-2", "starters": [{"displayName": "Starter B"}], "bench": []},
        },
    }

    assert input_hash(base) != input_hash(with_lineup)


def test_squad_summary_counts_positions_and_ages():
    from wc_predictions import _squad_summary
    summary = _squad_summary({
        "home": {
            "status": "fresh",
            "playerCount": 3,
            "corePlayerPool": [
                {"displayName": "A", "position": "Goalkeeper", "age": 28},
                {"displayName": "B", "position": "Defender", "age": 24},
                {"displayName": "C", "position": "Forward", "age": 30},
            ],
            "usageNote": "pool",
        },
        "away": {"status": "unavailable", "playerCount": 0},
    })
    assert summary["home"]["positionCounts"]["GK"] == 1
    assert summary["home"]["positionCounts"]["DF"] == 1
    assert summary["home"]["positionCounts"]["FW"] == 1
    assert summary["home"]["averageAge"] == 27.3
    assert summary["home"]["notableNames"] == ["A", "B", "C"]
    assert summary["away"]["playerCount"] == 0


def test_input_hash_ignores_team_profile_freshness_metadata():
    inputs = {
        "modelVersion": "test",
        "matchId": "wc-hash-team",
        "homeTeam": "Mexico",
        "awayTeam": "South Africa",
        "bookmakerMarketPrior": {
            "probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25},
            "source": {"source": "test"},
        },
        "teamProfiles": {
            "home": {"status": "available", "fifaRank": 14, "rankingFetchedAt": "2026-06-11T10:00:00Z"},
            "away": {"status": "available", "fifaRank": 60, "rankingFetchedAt": "2026-06-11T10:00:00Z"},
        },
    }
    refreshed = {
        **inputs,
        "teamProfiles": {
            "home": {"status": "available", "fifaRank": 14, "rankingFetchedAt": "2026-06-12T10:00:00Z"},
            "away": {"status": "available", "fifaRank": 60, "rankingFetchedAt": "2026-06-12T10:00:00Z"},
        },
    }
    changed_rank = {
        **inputs,
        "teamProfiles": {
            "home": {"status": "available", "fifaRank": 15, "rankingFetchedAt": "2026-06-11T10:00:00Z"},
            "away": {"status": "available", "fifaRank": 60, "rankingFetchedAt": "2026-06-11T10:00:00Z"},
        },
    }
    assert input_hash(inputs) == input_hash(refreshed)
    assert input_hash(inputs) != input_hash(changed_rank)


def test_poisson_matrix_is_normalized():
    matrix = poisson_score_matrix(1.4, 1.0)
    assert abs(sum(matrix.values()) - 1.0) < 0.000001


def test_input_hash_ignores_volatile_source_metadata():
    inputs = {
        "modelVersion": "test",
        "matchId": "wc-cache-1",
        "homeTeam": "Home",
        "awayTeam": "Away",
        "bookmakerMarketPrior": {
            "probabilities": {"home": 0.5, "draw": 0.25, "away": 0.25},
            "source": {
                "fetchedAt": "2026-06-12T00:00:00Z",
                "expiresAt": "2026-06-12T01:00:00Z",
                "syncRunId": "sync-a",
                "rawPayloadHash": "sha256:a",
            },
        },
    }
    refreshed = {
        **inputs,
        "bookmakerMarketPrior": {
            **inputs["bookmakerMarketPrior"],
            "source": {
                "fetchedAt": "2026-06-12T00:30:00Z",
                "expiresAt": "2026-06-12T01:30:00Z",
                "syncRunId": "sync-b",
                "rawPayloadHash": "sha256:b",
            },
        },
    }
    changed_probability = {
        **inputs,
        "bookmakerMarketPrior": {
            **inputs["bookmakerMarketPrior"],
            "probabilities": {"home": 0.55, "draw": 0.23, "away": 0.22},
        },
    }
    assert input_hash(inputs) == input_hash(refreshed)
    assert input_hash(inputs) != input_hash(changed_probability)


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
    with get_connection(db_path) as conn:
        archive = prediction_archive_for_match(conn, "wc-cache-1")
    assert archive["status"] == "available"
    assert archive["archive"]["predictedScore"]["label"] == first["primaryScore"]["label"]


def test_prediction_archive_compares_against_final_score(monkeypatch, tmp_path):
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
    prediction = prediction_for_match("wc-cache-1")
    predicted = prediction["primaryScore"]
    final_event = {
        **_event(),
        "status": "final",
        "home": {**_event()["home"], "score": predicted["homeGoals"] + 1},
        "away": {**_event()["away"], "score": predicted["awayGoals"]},
    }
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [final_event],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-13T06:00:00Z"},
            )
        archive = prediction_archive_for_match(conn, "wc-cache-1")

    assert archive["actualScore"]["homeGoals"] == predicted["homeGoals"] + 1
    assert archive["archive"]["predictedScore"]["homeGoals"] == predicted["homeGoals"]
    assert archive["comparison"]["exactScore"] is False
    assert archive["comparison"]["totalGoalError"] == 1


def test_stream_prediction_can_force_refresh_cached_result(monkeypatch, tmp_path):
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
    cached = prediction_for_match("wc-cache-1")
    calls = {"count": 0}

    def fake_stream(_context):
        calls["count"] += 1
        yield {
            "type": "judgement",
            "data": {
                "aiStatus": "ready",
                "headline": "forced refresh",
                "primaryScore": {"label": "2-0", "homeGoals": 2, "awayGoals": 0, "source": "ai_judgement", "confidenceLabel": "moderate"},
                "upsetScore": {"label": "0-1", "homeGoals": 0, "awayGoals": 1, "source": "ai_judgement", "confidenceLabel": "moderate"},
                "pickType": "favorite",
                "reasoning": ["forced stream"],
                "commonScript": {"score": "2-0", "poissonProb": 0.1},
                "upsetScript": {"score": "0-1", "poissonProb": 0.05},
                "riskNotes": [],
                "dataNotes": [],
                "citedSignals": [],
                "responsibleUseText": "赔率仅供参考，不构成操作建议。",
            },
        }

    monkeypatch.setattr("wc_ai_analysis.stream_score_judgement", fake_stream)
    hit_events = list(stream_prediction_for_match("wc-cache-1"))
    assert hit_events[-1]["cacheStatus"] == "hit"
    assert hit_events[-1]["prediction"]["generatedAt"] == cached["generatedAt"]
    assert calls["count"] == 0

    forced_events = list(stream_prediction_for_match("wc-cache-1", force=True))
    assert forced_events[0]["type"] == "baseline"
    assert forced_events[-1]["cacheStatus"] == "miss"
    assert forced_events[-1]["prediction"]["headline"] == "forced refresh"
    assert calls["count"] == 1
