from __future__ import annotations

from pathlib import Path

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


def test_runtime_code_does_not_restore_fixture_path_or_scraping():
    runtime_files = [
        "server.py",
        "sports_sources.py",
        "wc_database.py",
        "wc_sync.py",
        "wc_team_profiles.py",
        "wc_bookmaker_odds.py",
        "wc_predictions.py",
        "wc_ai_analysis.py",
    ]
    combined = "\n".join(Path(name).read_text(encoding="utf-8") for name in runtime_files)
    assert "ODDS_API_FIXTURE_PATH" not in combined
    assert "selenium" not in combined.lower()
    assert "playwright" not in combined.lower()
