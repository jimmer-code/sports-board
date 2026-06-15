from __future__ import annotations

from pathlib import Path

from server import app
from wc_database import archive_score_prediction, get_connection, transaction, upsert_schedule_events


def _wc_event():
    return {
        "id": "wc-contract-1",
        "sport": "wc",
        "sourceEventId": "contract-1",
        "stage": "Group Stage",
        "status": "upcoming",
        "startTime": "2026-06-13T03:00:00+08:00",
        "headline": "Home vs Away",
        "venue": "Contract Stadium",
        "home": {"name": "Home", "code": "HOM"},
        "away": {"name": "Away", "code": "AWY"},
        "odds": {
            "primaryMarket": {
                "marketId": "m1",
                "marketKey": "h2h",
                "marketType": "three_way_result",
                "sourceKey": "contract-provider",
                "capturedAt": "2026-06-12T00:00:00Z",
                "outcomes": [
                    {"outcomeKey": "home", "rawImpliedProbability": 0.5},
                    {"outcomeKey": "draw", "rawImpliedProbability": 0.25},
                    {"outcomeKey": "away", "rawImpliedProbability": 0.25},
                ],
            },
        },
    }


def test_world_cup_status_contract_uses_temp_database(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    response = app.test_client().get("/api/world-cup/status")
    assert response.status_code == 200
    body = response.get_json()
    assert body["data"]["database"]["ready"] is True
    assert body["data"]["coverage"]["teamsExpected"] == 48


def test_world_cup_prediction_not_found_contract(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    response = app.test_client().get("/api/world-cup/matches/nope/prediction")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_world_cup_prediction_contract_exposes_ai_and_baseline(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    app.test_client().get("/api/world-cup/status")
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_wc_event()],
                source={"source": "contract-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
            )

    response = app.test_client().get("/api/world-cup/matches/wc-contract-1/prediction")
    assert response.status_code == 200
    prediction = response.get_json()["data"]["prediction"]
    assert prediction["aiStatus"] == "not_configured"
    assert prediction["primaryScore"]["source"] == "deterministic_baseline"
    assert prediction["baselineModel"]["primaryScoreline"]["label"]
    assert prediction["bookmakerView"]["status"] == "available"
    assert "polymarketView" in prediction


def test_world_cup_prediction_archive_contract_exposes_final_comparison(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    app.test_client().get("/api/world-cup/status")
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_wc_event()],
                source={"source": "contract-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
            )

    prediction_response = app.test_client().get("/api/world-cup/matches/wc-contract-1/prediction")
    prediction = prediction_response.get_json()["data"]["prediction"]
    predicted = prediction["primaryScore"]
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [{
                    **_wc_event(),
                    "status": "final",
                    "home": {**_wc_event()["home"], "score": predicted["homeGoals"]},
                    "away": {**_wc_event()["away"], "score": predicted["awayGoals"]},
                }],
                source={"source": "contract-provider", "status": "ok", "fetchedAt": "2026-06-13T06:00:00Z"},
            )

    response = app.test_client().get("/api/world-cup/matches/wc-contract-1/prediction/archive")
    assert response.status_code == 200
    payload = response.get_json()["data"]["predictionArchive"]
    assert payload["status"] == "available"
    assert payload["archive"]["predictedScore"]["label"] == predicted["label"]
    assert payload["comparison"]["exactScore"] is True


def test_world_cup_prediction_archives_list_contract(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    app.test_client().get("/api/world-cup/status")
    final_event = {
        **_wc_event(),
        "status": "final",
        "home": {**_wc_event()["home"], "score": 2},
        "away": {**_wc_event()["away"], "score": 1},
    }
    result = {
        "matchId": "wc-contract-1",
        "status": "ok",
        "aiStatus": "historical_user_reported",
        "modelVersion": "historical_ai_user_reported_v1",
        "generatedAt": "2026-06-12T00:00:00+00:00",
        "inputHash": "history-contract-1",
        "primaryScore": {
            "label": "1-1",
            "homeGoals": 1,
            "awayGoals": 1,
            "source": "historical_ai_prediction",
        },
        "pickType": "primary",
    }
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [final_event],
                source={"source": "contract-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
            )
            archive_score_prediction(conn, "wc-contract-1", None, result)

    response = app.test_client().get("/api/world-cup/prediction-archives?limit=5&finalOnly=1")
    assert response.status_code == 200
    item = response.get_json()["data"]["predictionArchives"][0]
    assert item["matchId"] == "wc-contract-1"
    assert item["archive"]["predictedScore"]["label"] == "1-1"
    assert item["actualScore"]["label"] == "2-1"
    assert item["comparison"]["exactScore"] is False


def test_world_cup_prediction_stream_does_not_forward_thinking_events(monkeypatch):
    """Thinking content is kept internal to avoid leaking draft phrasing."""

    def fake_stream(match_id, *, force=False):
        assert match_id == "wc-stream-1"
        assert force is False
        yield {"type": "thinking_delta", "text": "thinking about squad depth"}
        yield {"type": "content_delta", "text": "visible draft"}
        yield {
            "type": "final",
            "cacheStatus": "hit",
            "prediction": {"matchId": match_id, "status": "ok"},
        }

    monkeypatch.setattr("wc_predictions.stream_prediction_for_match", fake_stream)
    response = app.test_client().get("/api/world-cup/matches/wc-stream-1/prediction/stream")
    text = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "event: content" in text
    assert "visible draft" in text
    assert "event: provider_error" not in text
    assert "event: thinking" not in text
    assert "thinking about squad depth" not in text


def test_world_cup_sync_accepts_polymarket_public_scope(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    monkeypatch.setattr("wc_polymarket.fetch_world_cup_events", lambda: [])
    response = app.test_client().post("/api/world-cup/sync", json={"scope": "polymarket_events"})
    assert response.status_code == 202
    body = response.get_json()
    assert body["data"]["scope"] == "polymarket_events"
    assert body["data"]["result"]["status"] == "success"


def test_world_cup_sync_delegates_to_wc_jobs(monkeypatch):
    calls = []

    def fake_run_task(task_key, *, trigger, options=None, payload=None):
        calls.append((task_key, trigger, options, payload))
        return {
            "taskKey": task_key,
            "status": "success",
            "summary": {"scope": "polymarket_events"},
            "related": {"syncRunId": "sync-route"},
            "raw": {"result": {"status": "success", "seen": 1}},
        }

    monkeypatch.setattr("wc_jobs.run_task", fake_run_task)
    response = app.test_client().post("/api/world-cup/sync", json={"scope": "polymarket_events", "force": True})

    assert response.status_code == 202
    assert calls == [
        (
            "sync:polymarket_events",
            "request",
            {"force": True},
            None,
        )
    ]
    body = response.get_json()["data"]
    assert body["syncRunId"] == "sync-route"
    assert body["scope"] == "polymarket_events"


def test_world_cup_sync_trims_scope_before_delegating(monkeypatch):
    calls = []

    def fake_run_task(task_key, *, trigger, options=None, payload=None):
        calls.append((task_key, trigger, options, payload))
        return {
            "taskKey": task_key,
            "status": "success",
            "summary": {"scope": "polymarket_events"},
            "related": {"syncRunId": "sync-route"},
            "raw": {"result": {"status": "success", "seen": 1}},
        }

    monkeypatch.setattr("wc_jobs.run_task", fake_run_task)
    response = app.test_client().post("/api/world-cup/sync", json={"scope": " polymarket_events "})

    assert response.status_code == 202
    assert calls[0][0] == "sync:polymarket_events"
    assert response.get_json()["data"]["scope"] == "polymarket_events"


def test_world_cup_polymarket_live_match_uses_cape_verde_slug_alias(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    monkeypatch.setattr("server.POLY_CACHE_DIR", tmp_path)
    monkeypatch.setattr(
        "sports_sources.find_world_cup_event_by_id",
        lambda match_id: {
            "id": match_id,
            "homeTeam": {"name": "Spain", "code": "ESP"},
            "awayTeam": {"name": "Cape Verde", "code": "CPV"},
        },
    )
    monkeypatch.setattr(
        "wc_polymarket.fetch_world_cup_events",
        lambda: [
            {
                "slug": "fifwc-esp-cvi-2026-06-15",
                "title": "西班牙vs佛得角",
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
                        "outcomePrices": ["0.0585", "0.9415"],
                    },
                    {
                        "question": "Will Cabo Verde win on 2026-06-15?",
                        "slug": "fifwc-esp-cvi-2026-06-15-cvi",
                        "sportsMarketType": "moneyline",
                        "outcomes": ["Yes", "No"],
                        "outcomePrices": ["0.0255", "0.9745"],
                    },
                ],
            }
        ],
    )

    response = app.test_client().get("/api/world-cup/matches/wc-760428/polymarket")

    assert response.status_code == 200
    polymarket = response.get_json()["data"]["polymarket"]
    assert polymarket["status"] == "live_sports_page"
    assert polymarket["summary"]["eventSlug"] == "fifwc-esp-cvi-2026-06-15"
    assert polymarket["summary"]["probabilities"] == {
        "home": 0.925,
        "draw": 0.0585,
        "away": 0.0255,
    }
    assert polymarket["summary"]["marketStatuses"] == {
        "moneyline": "available",
        "spread": "no_data",
        "total": "no_data",
    }


def test_world_cup_polymarket_matches_common_fifa_slug_aliases(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    monkeypatch.setattr("server.POLY_CACHE_DIR", tmp_path)

    espn_events = {
        "wc-por-cod": {
            "id": "wc-por-cod",
            "homeTeam": {"name": "Portugal", "code": "POR"},
            "awayTeam": {"name": "Congo DR", "code": "COD"},
        },
        "wc-eng-cro": {
            "id": "wc-eng-cro",
            "homeTeam": {"name": "England", "code": "ENG"},
            "awayTeam": {"name": "Croatia", "code": "CRO"},
        },
        "wc-sui-bih": {
            "id": "wc-sui-bih",
            "homeTeam": {"name": "Switzerland", "code": "SUI"},
            "awayTeam": {"name": "Bosnia-Herzegovina", "code": "BIH"},
        },
        "wc-mex-kor": {
            "id": "wc-mex-kor",
            "homeTeam": {"name": "Mexico", "code": "MEX"},
            "awayTeam": {"name": "South Korea", "code": "KOR"},
        },
    }
    monkeypatch.setattr(
        "sports_sources.find_world_cup_event_by_id",
        lambda match_id: espn_events.get(match_id),
    )
    monkeypatch.setattr(
        "wc_polymarket.fetch_world_cup_events",
        lambda: [
            _polymarket_event("fifwc-prt-cdr-2026-06-17", "Portugal", "Congo DR"),
            _polymarket_event("fifwc-eng-hrv-2026-06-17", "England", "Croatia"),
            _polymarket_event("fifwc-che-bih-2026-06-18", "Switzerland", "Bosnia-Herzegovina"),
            _polymarket_event("fifwc-mex-kr-2026-06-18", "Mexico", "South Korea"),
        ],
    )

    client = app.test_client()
    expected_slugs = {
        "wc-por-cod": "fifwc-prt-cdr-2026-06-17",
        "wc-eng-cro": "fifwc-eng-hrv-2026-06-17",
        "wc-sui-bih": "fifwc-che-bih-2026-06-18",
        "wc-mex-kor": "fifwc-mex-kr-2026-06-18",
    }
    for match_id, slug in expected_slugs.items():
        response = client.get(f"/api/world-cup/matches/{match_id}/polymarket")
        assert response.status_code == 200
        summary = response.get_json()["data"]["polymarket"]["summary"]
        assert summary["eventSlug"] == slug
        assert summary["marketStatuses"] == {
            "moneyline": "available",
            "spread": "available",
            "total": "available",
        }


def _polymarket_event(slug, home, away):
    match_date = slug[-10:]
    return {
        "slug": slug,
        "title": f"{home} vs. {away}",
        "updatedAt": "2026-06-15T13:25:49Z",
        "teams": [
            {"name": home, "ordering": "home"},
            {"name": away, "ordering": "away"},
        ],
        "markets": [
            {
                "question": f"Will {home} win on {match_date}?",
                "slug": f"{slug}-home",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.60", "0.40"],
            },
            {
                "question": f"Will {home} vs. {away} end in a draw?",
                "slug": f"{slug}-draw",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.25", "0.75"],
            },
            {
                "question": f"Will {away} win on {match_date}?",
                "slug": f"{slug}-away",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.15", "0.85"],
            },
            {
                "question": f"{home} vs. {away}: Spread",
                "groupItemTitle": f"{home} (-1.5)",
                "sportsMarketType": "spreads",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.52", "0.48"],
                "volume": 100,
            },
            {
                "question": f"{home} vs. {away}: O/U 2.5",
                "groupItemTitle": f"{home} vs. {away}: O/U 2.5",
                "sportsMarketType": "totals",
                "outcomes": ["Over", "Under"],
                "outcomePrices": ["0.51", "0.49"],
                "volume": 100,
            },
        ],
    }


def test_world_cup_polymarket_returns_no_data_without_sports_page_match(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    monkeypatch.setattr("server.POLY_CACHE_DIR", tmp_path)
    monkeypatch.setattr(
        "sports_sources.find_world_cup_event_by_id",
        lambda match_id: {
            "id": match_id,
            "homeTeam": {"name": "Spain", "code": "ESP"},
            "awayTeam": {"name": "Cape Verde", "code": "CPV"},
        },
    )
    monkeypatch.setattr("wc_polymarket.fetch_world_cup_events", lambda: [])

    response = app.test_client().get("/api/world-cup/matches/wc-760428/polymarket")

    assert response.status_code == 200
    polymarket = response.get_json()["data"]["polymarket"]
    assert polymarket["status"] == "no_data"
    assert polymarket["signals"] == []
    assert polymarket["candidates"] == []
    assert polymarket["summary"]["probabilities"] is None
    assert polymarket["summary"]["spread"] is None
    assert polymarket["summary"]["total"] is None
    assert polymarket["summary"]["marketStatuses"] == {
        "moneyline": "no_data",
        "spread": "no_data",
        "total": "no_data",
    }


def test_schedule_world_cup_side_effects_delegate_to_wc_jobs(monkeypatch):
    schedule = {
        "events": [{"id": "wc-route", "sport": "wc"}],
        "sources": {"wc": {"status": "ok"}},
        "timezone": "Asia/Shanghai",
    }
    calls = []

    monkeypatch.setattr("schedule_response_cache.get_schedule_response", lambda **_kwargs: dict(schedule))

    def fake_run_task(task_key, *, trigger, options=None, payload=None):
        calls.append((task_key, trigger, options, payload))
        return {"taskKey": task_key, "status": "success", "summary": {"seen": 1}}

    monkeypatch.setattr("wc_jobs.run_task", fake_run_task)
    response = app.test_client().get("/api/schedule?sports=wc&days=3")

    assert response.status_code == 200
    assert [call[0] for call in calls] == ["request:record_schedule_response", "request:refresh_polymarket_events"]
    assert calls[0][3]["events"] == schedule["events"]


def test_built_assets_do_not_contain_backend_secret_names():
    dist = Path("dist")
    if not dist.exists():
        return
    combined = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in dist.rglob("*") if path.is_file())
    assert "ODDS_API_KEY" not in combined
    assert "ODDS_API_KEYS" not in combined
    assert "DEEPSEEK_API_KEY" not in combined
