from __future__ import annotations

from pathlib import Path

from wc_database import get_connection, initialize_database, latest_squad_reference, now_iso, transaction
from wc_sync import maybe_refresh_polymarket_events_async, run_daily_availability_sync, sync_world_cup_scope


def test_invalid_sync_scope_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    result = sync_world_cup_scope("not_a_scope")
    assert result["status"] == "failed"
    assert result["error"]["code"] == "invalid_scope"


def test_apifootball_sync_scopes_are_retired(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))

    for scope in ("apifootball", "apifootball_squads"):
        result = sync_world_cup_scope(scope, force=True)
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


def test_polymarket_refresh_skips_when_recent(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            conn.execute(
                """
                INSERT INTO sync_runs(id, provider, scope, status, started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("poly-recent", "polymarket_gamma", "polymarket_events", "success", now_iso(), now_iso()),
            )

    monkeypatch.setattr("wc_sync.threading.Thread", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not schedule")))

    result = maybe_refresh_polymarket_events_async(ttl_seconds=3600)

    assert result == {"status": "skipped", "reason": "fresh", "scope": "polymarket_events"}


def test_polymarket_refresh_schedules_when_stale(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    calls = []

    class ImmediateThread:
        def __init__(self, *, target, kwargs=None, **_unused):
            self.target = target
            self.kwargs = kwargs or {}

        def start(self):
            self.target(**self.kwargs)

    monkeypatch.setattr("wc_sync.threading.Thread", ImmediateThread)
    monkeypatch.setattr("wc_sync.sync_world_cup_scope", lambda scope, force=False: calls.append((scope, force)) or {"status": "success"})

    result = maybe_refresh_polymarket_events_async(ttl_seconds=3600)

    assert result == {"status": "scheduled", "scope": "polymarket_events"}
    assert calls == [("polymarket_events", False)]


def test_daily_availability_sync_records_unavailable_states(monkeypatch, tmp_path):
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(tmp_path / "sportsboard.sqlite3"))
    monkeypatch.setattr("wc_fotmob.fetch_fotmob_page_props", lambda _path: ({"fixtures": {"allMatches": []}}, {"sourceUrl": "https://www.fotmob.com/en-GB/leagues/77/overview/world-cup", "payloadHash": "sha256:test"}))
    monkeypatch.setattr("wc_polymarket.fetch_world_cup_events", lambda: [])
    result = run_daily_availability_sync(force=True)
    assert result["status"] == "success"
    # injuries (placeholder) + public FotMob page cache + Polymarket event discovery
    assert {item["scope"] for item in result["results"]} == {"injuries", "fotmob_public", "polymarket_events"}
    # injuries still uses placeholder
    injury_result = next(item for item in result["results"] if item["scope"] == "injuries")
    assert injury_result["result"]["errorCode"] == "provider_not_configured"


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
        "wc_fotmob.py",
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
