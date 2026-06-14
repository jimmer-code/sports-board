from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from wc_database import (
    WorldCupDatabaseError,
    apply_migrations,
    get_connection,
    initialize_database,
    latest_squad_reference,
    list_matches,
    seed_expected_world_cup_teams,
    status_payload,
    transaction,
    upsert_schedule_events,
    upsert_squad_snapshot,
)


def _event():
    return {
        "id": "wc-test-1",
        "sport": "wc",
        "sourceEventId": "test-1",
        "stage": "Group Stage",
        "status": "upcoming",
        "startTime": "2026-06-13T03:00:00+08:00",
        "headline": "Away at Home",
        "venue": "Test Stadium",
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
                    {"outcomeKey": "home", "rawImpliedProbability": 0.55},
                    {"outcomeKey": "draw", "rawImpliedProbability": 0.25},
                    {"outcomeKey": "away", "rawImpliedProbability": 0.25},
                ],
            },
        },
    }


def test_migrations_and_schedule_repository_use_temp_database(tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            result = upsert_schedule_events(
                conn,
                [_event()],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
                sync_run_id=None,
            )
        assert result["seen"] == 1
        assert status_payload(conn)["coverage"]["matchesPresent"] == 1
        matches = list_matches(conn)
        assert matches[0]["id"] == "wc-test-1"
        assert matches[0]["homeTeam"]["displayName"] == "Home"


def test_initialize_database_seeds_expected_world_cup_teams(tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        payload = status_payload(conn)
        assert payload["coverage"]["teamsExpected"] == 48
        assert payload["coverage"]["teamsPresent"] == 48
        row = conn.execute(
            "SELECT display_name, group_name, qualification_status FROM world_cup_teams WHERE id = ?",
            ("team_mex",),
        ).fetchone()
        assert row["display_name"] == "Mexico"
        assert row["group_name"] == "A"
        assert row["qualification_status"] == "qualified"


def test_seed_expected_world_cup_teams_skips_when_current(tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        before = conn.execute(
            "SELECT COUNT(*) AS count FROM source_records WHERE provider = ?",
            ("sportsboard_seed",),
        ).fetchone()["count"]

        result = seed_expected_world_cup_teams(conn)

        after = conn.execute(
            "SELECT COUNT(*) AS count FROM source_records WHERE provider = ?",
            ("sportsboard_seed",),
        ).fetchone()["count"]
        assert result == {"seen": 48, "inserted": 0, "updated": 0, "unchanged": 48}
        assert after == before


def test_migration_checksum_mismatch_raises_error(monkeypatch, tmp_path):
    from wc_database import MIGRATIONS_DIR

    temp_migrations = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, temp_migrations)
    monkeypatch.setattr("wc_database.MIGRATIONS_DIR", temp_migrations)

    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)

    migration_file = sorted(temp_migrations.glob("*.sql"))[0]
    migration_file.write_text(migration_file.read_text() + "\n-- modified", encoding="utf-8")

    with pytest.raises(WorldCupDatabaseError, match="checksum mismatch"):
        initialize_database(db_path)


def test_transaction_helper_allows_nested_calls(tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            conn.execute(
                "INSERT INTO sync_runs (id, provider, scope, status, started_at) VALUES (?, ?, ?, ?, ?)",
                ("nest-1", "p", "s", "running", "2026-06-12T00:00:00Z"),
            )
            with transaction(conn):
                conn.execute(
                    "UPDATE sync_runs SET status = ? WHERE id = ?",
                    ("success", "nest-1"),
                )
        row = conn.execute("SELECT status FROM sync_runs WHERE id = ?", ("nest-1",)).fetchone()
        assert row["status"] == "success"


def test_start_time_local_is_converted_to_requested_timezone(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_event()],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
                sync_run_id=None,
                timezone_name="America/New_York",
            )
        row = conn.execute("SELECT start_time_utc, start_time_local, timezone FROM world_cup_matches WHERE id = ?", ("wc-test-1",)).fetchone()
        assert row["timezone"] == "America/New_York"
        assert row["start_time_utc"] == "2026-06-13T03:00:00+08:00"
        assert "-04:00" in row["start_time_local"] or "-05:00" in row["start_time_local"]


def test_status_payload_profiles_partial_counts_partial_profiles(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_event()],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
                sync_run_id=None,
            )
            conn.execute(
                "UPDATE team_strength_profiles SET coverage_status = ? WHERE team_id = ?",
                ("partial", "team_hom"),
            )
        payload = status_payload(conn)
        assert payload["coverage"]["teamsPresent"] == 50
        assert payload["coverage"]["profilesPartial"] >= 1


def test_squad_reference_snapshot_is_compact_and_source_safe(tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_squad_snapshot(
                conn,
                {
                    "id": "apifootball_squad_team_mex",
                    "team_id": "team_mex",
                    "provider": "apifootball",
                    "provider_team_id": "16",
                    "provider_team_name": "Mexico",
                    "players": [
                        {"playerId": "1", "displayName": "Guillermo Ochoa", "position": "Goalkeeper", "number": 13, "age": 40, "photo": "https://example.test/photo.png"},
                        {"playerId": "2", "displayName": "Santiago Gimenez", "position": "Attacker", "number": 11, "age": 25},
                    ],
                    "player_count": 2,
                    "fetched_at": "2026-06-13T00:00:00+00:00",
                    "expires_at": "2026-06-16T00:00:00+00:00",
                    "freshness": "fresh",
                    "confidence": "medium",
                },
            )
        reference = latest_squad_reference(conn, "team_mex")

    assert reference["status"] == "fresh"
    assert reference["playerCount"] == 2
    assert reference["corePlayerPool"][0] == {
        "playerId": "1",
        "displayName": "Guillermo Ochoa",
        "position": "Goalkeeper",
        "number": 13,
        "age": 40,
    }
    assert "photo" not in reference["corePlayerPool"][0]
    assert reference["positions"]["Attacker"] == ["Santiago Gimenez"]
