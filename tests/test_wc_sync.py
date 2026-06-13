from __future__ import annotations

from pathlib import Path

from wc_apifootball import APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS
from wc_database import get_connection, initialize_database, latest_squad_reference, transaction, upsert_schedule_events
from wc_sync import run_daily_availability_sync, sync_world_cup_scope


def test_invalid_sync_scope_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    result = sync_world_cup_scope("not_a_scope")
    assert result["status"] == "failed"
    assert result["error"]["code"] == "invalid_scope"


def test_polymarket_event_scope_uses_public_api_without_provider_key(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))

    def fake_fetch_world_cup_events():
        return []

    monkeypatch.setattr("wc_polymarket.fetch_world_cup_events", fake_fetch_world_cup_events)
    result = sync_world_cup_scope("polymarket_events")

    assert result["status"] == "success"
    assert result["scope"] == "polymarket_events"
    assert result["result"]["status"] == "success"


def test_daily_availability_sync_records_unavailable_states(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    result = run_daily_availability_sync(force=True)
    assert result["status"] == "success"
    # injuries (placeholder) + lineups (which also syncs tactics via ESPN)
    assert {item["scope"] for item in result["results"]} == {"injuries", "lineups"}
    # injuries still uses placeholder; lineups may succeed or partially succeed depending on ESPN data
    injury_result = next(item for item in result["results"] if item["scope"] == "injuries")
    assert injury_result["result"]["errorCode"] == "provider_not_configured"


def test_apifootball_squad_sync_caches_team_player_pool(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    seen_ttls: dict[str, list[int] | int] = {}

    def fake_fetch_wc_teams(*, ttl=0, league_id=1, season=2026):
        seen_ttls["teams"] = ttl
        return [
            {"team": {"id": 16, "name": "Mexico", "code": "MEX", "country": "Mexico"}},
            {"team": {"id": 17, "name": "South Africa", "code": "RSA", "country": "South Africa"}},
        ], {"source": "apifootball", "status": "ok", "fetchedAt": "2026-06-13T00:00:00+00:00"}

    def fake_fetch_team_squad(team_id, *, ttl=0):
        seen_ttls.setdefault("squads", []).append(ttl)
        names = {
            16: ("Mexico", "Guillermo Ochoa"),
            17: ("South Africa", "Teboho Mokoena"),
        }
        team_name, player_name = names[team_id]
        return {
            "team": {"id": team_id, "name": team_name},
            "players": [
                {"id": team_id * 100, "name": player_name, "age": 30, "number": 8, "position": "Midfielder"},
            ],
        }, {"source": "apifootball-cache", "status": "ok", "fetchedAt": "2026-06-13T00:00:00+00:00"}

    monkeypatch.setattr("wc_apifootball.fetch_wc_teams", fake_fetch_wc_teams)
    monkeypatch.setattr("wc_apifootball.fetch_team_squad", fake_fetch_team_squad)

    result = sync_world_cup_scope("apifootball_squads", force=True)

    assert result["status"] == "success"
    assert result["result"]["inserted"] == 2
    assert seen_ttls["teams"] == APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS
    assert seen_ttls["squads"] == [APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS, APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS]
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        mexico = latest_squad_reference(conn, "team_mex")
        row = conn.execute("SELECT provider_ids FROM world_cup_teams WHERE id = ?", ("team_mex",)).fetchone()
    assert mexico["status"] == "fresh"
    assert mexico["corePlayerPool"][0]["displayName"] == "Guillermo Ochoa"
    assert '"apiFootball":"16"' in row["provider_ids"]


def test_apifootball_squad_sync_falls_back_to_fixture_team_ids(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [{
                    "id": "wc-mex-rsa",
                    "sport": "wc",
                    "sourceEventId": "mex-rsa",
                    "status": "upcoming",
                    "startTime": "2026-06-13T03:00:00+08:00",
                    "headline": "South Africa at Mexico",
                    "home": {"name": "Mexico", "code": "MEX"},
                    "away": {"name": "South Africa", "code": "RSA"},
                }],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-13T00:00:00+00:00"},
            )

    def fake_fetch_wc_teams(*, ttl=0, league_id=1, season=2026):
        return [], {"source": "apifootball", "status": "error", "message": "season unavailable"}

    def fake_fetch_wc_fixtures_for_dates(dates, *, ttl=0):
        return [
            {
                "teams": {
                    "home": {"id": 16, "name": "Mexico"},
                    "away": {"id": 17, "name": "South Africa"},
                },
            },
        ], {"source": "apifootball", "status": "ok", "fetchedAt": "2026-06-13T00:00:00+00:00", "dates": dates}

    def fake_fetch_team_squad(team_id, *, ttl=0):
        team_name = "Mexico" if team_id == 16 else "South Africa"
        return {
            "team": {"id": team_id, "name": team_name},
            "players": [
                {"id": team_id * 100, "name": f"{team_name} Player", "age": 30, "number": 9, "position": "Attacker"},
            ],
        }, {"source": "apifootball-cache", "status": "ok", "fetchedAt": "2026-06-13T00:00:00+00:00"}

    monkeypatch.setattr("wc_apifootball.fetch_wc_teams", fake_fetch_wc_teams)
    monkeypatch.setattr("wc_apifootball.fetch_wc_fixtures_for_dates", fake_fetch_wc_fixtures_for_dates)
    monkeypatch.setattr("wc_apifootball.fetch_team_squad", fake_fetch_team_squad)

    result = sync_world_cup_scope("apifootball_squads", force=True)

    assert result["status"] == "success"
    assert result["result"]["seen"] == 2
    assert result["result"]["inserted"] == 2


def test_public_squad_sync_uses_reviewed_public_pages(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))

    def fake_fetch_wikipedia_current_squad(url):
        assert url.startswith("https://en.wikipedia.org/wiki/")
        return [
            {
                "playerId": "wiki:england-1",
                "displayName": "Jordan Pickford",
                "position": "Goalkeeper",
                "number": 1,
                "age": 32,
                "club": "Everton",
            },
        ]

    monkeypatch.setattr("wc_public_squads.fetch_wikipedia_current_squad", fake_fetch_wikipedia_current_squad)

    result = sync_world_cup_scope("public_squads", force=True)

    assert result["status"] == "success"
    assert result["result"]["seen"] == 11
    assert result["result"]["inserted"] == 11
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        england = latest_squad_reference(conn, "team_eng")
    assert england["provider"] == "wikipedia"
    assert england["source"]["retrievalMethod"] == "reviewed_public_page"
    assert england["source"]["sourceUrl"] == "https://en.wikipedia.org/wiki/England_national_football_team"
    assert england["corePlayerPool"][0]["displayName"] == "Jordan Pickford"


def test_runtime_code_does_not_restore_fixture_path_or_scraping():
    runtime_files = [
        "server.py",
        "sports_sources.py",
        "wc_database.py",
        "wc_sync.py",
        "wc_public_squads.py",
        "wc_team_profiles.py",
        "wc_bookmaker_odds.py",
        "wc_predictions.py",
        "wc_ai_analysis.py",
    ]
    combined = "\n".join(Path(name).read_text(encoding="utf-8") for name in runtime_files)
    assert "ODDS_API_FIXTURE_PATH" not in combined
    assert "selenium" not in combined.lower()
    assert "playwright" not in combined.lower()
