from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo


ROOT_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = ROOT_DIR / "migrations" / "world_cup"
DEFAULT_DB_PATH = ROOT_DIR / "instance" / "sportsboard.sqlite3"
WC_DATA_DIR = ROOT_DIR / "data" / "wc"
TEAM_PROFILE_PATH = WC_DATA_DIR / "team_profiles.json"
TEAM_COVERAGE_PATH = WC_DATA_DIR / "team_profile_coverage.json"


class WorldCupDatabaseError(RuntimeError):
    pass


def database_path() -> Path:
    return Path(os.environ.get("SPORTSBOARD_DB_PATH", DEFAULT_DB_PATH)).expanduser().resolve()


def get_connection(path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    db_path = Path(path).expanduser().resolve() if path else database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Wait up to 10s for an in-flight writer before giving up. Without this,
    # a concurrent sync can make another worker fail instantly with
    # "database is locked"; WAL alone was not enough in production.
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def initialize_database(path: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    conn = get_connection(path)
    try:
        apply_migrations(conn)
        seed_expected_world_cup_teams(conn)
        return database_status(conn)
    finally:
        conn.close()


def apply_migrations(conn: sqlite3.Connection) -> None:
    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not migrations:
        raise WorldCupDatabaseError("World Cup migrations are missing.")
    with transaction(conn):
        for path in migrations:
            sql = path.read_text(encoding="utf-8")
            version = path.stem
            checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            row = conn.execute(
                "SELECT checksum FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone() if _table_exists(conn, "schema_migrations") else None
            if row:
                if row["checksum"] != checksum:
                    raise WorldCupDatabaseError(f"Migration checksum mismatch for {version}.")
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT INTO schema_migrations(version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
                (version, path.name, checksum, now_iso()),
            )


def database_status(conn: sqlite3.Connection) -> dict[str, Any]:
    if not _table_exists(conn, "schema_migrations"):
        return {"ready": False, "schemaVersion": None, "pathLabel": "local"}
    latest = conn.execute(
        "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1"
    ).fetchone()
    return {
        "ready": latest is not None,
        "schemaVersion": latest["version"] if latest else None,
        "pathLabel": "local",
    }


def status_payload(conn: sqlite3.Connection) -> dict[str, Any]:
    db = database_status(conn)
    coverage = {
        "teamsExpected": 48,
        "teamsPresent": _count(conn, "world_cup_teams"),
        "matchesPresent": _count(conn, "world_cup_matches"),
        "profilesComplete": _count_status(conn, "team_strength_profiles", "complete"),
        "profilesPartial": _count_status(conn, "team_strength_profiles", "partial"),
        "squadsPresent": _count_squad_teams(conn),
    }
    providers = []
    rows = conn.execute(
        """
        SELECT provider, scope, status, started_at, finished_at, error_code, error_message,
               quota_remaining, quota_reset_at
        FROM sync_runs
        WHERE id IN (
            SELECT id FROM (
                SELECT id, provider, scope,
                       ROW_NUMBER() OVER (PARTITION BY provider, scope ORDER BY started_at DESC) AS rn
                FROM sync_runs
            ) WHERE rn = 1
        )
        ORDER BY provider, scope
        """
    ).fetchall() if _table_exists(conn, "sync_runs") else []
    for row in rows:
        providers.append({
            "provider": row["provider"],
            "scope": row["scope"],
            "status": row["status"],
            "freshness": "fresh" if row["status"] == "success" else row["status"],
            "fetchedAt": row["finished_at"] or row["started_at"],
            "expiresAt": None,
            "lastError": row["error_message"],
            "quota": {
                "remaining": row["quota_remaining"],
                "resetAt": row["quota_reset_at"],
            },
        })
    if not providers:
        providers.append({
            "provider": "world_cup",
            "scope": "all_safe",
            "status": "not_configured",
            "freshness": "unavailable",
            "fetchedAt": None,
            "expiresAt": None,
            "lastError": "No World Cup sync has run yet.",
        })
    return {
        "database": db,
        "coverage": coverage,
        "providers": providers,
        "lastSyncRuns": list_sync_runs(conn, limit=5),
    }


def start_sync_run(conn: sqlite3.Connection, provider: str, scope: str) -> str:
    run_id = f"sync_{_slug(provider)}_{_slug(scope)}_{hashlib.sha1(now_iso().encode()).hexdigest()[:10]}"
    conn.execute(
        """
        INSERT INTO sync_runs(id, provider, scope, status, started_at)
        VALUES (?, ?, ?, 'running', ?)
        """,
        (run_id, provider, scope, now_iso()),
    )
    return run_id


def finish_sync_run(
    conn: sqlite3.Connection,
    run_id: str,
    status: str,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
    records_seen: int = 0,
    records_inserted: int = 0,
    records_updated: int = 0,
    records_deleted: int = 0,
    records_unchanged: int = 0,
    quota: dict[str, Any] | None = None,
    rate_limit_policy: str | None = None,
    request_count: int = 0,
    payload_hashes: list[str] | None = None,
) -> None:
    quota = quota or {}
    conn.execute(
        """
        UPDATE sync_runs
        SET status = ?, finished_at = ?, error_code = ?, error_message = ?,
            records_seen = ?, records_inserted = ?, records_updated = ?,
            records_deleted = ?, records_unchanged = ?, quota_remaining = ?,
            quota_reset_at = ?, rate_limit_policy = ?, request_count = ?,
            payload_hashes = ?
        WHERE id = ?
        """,
        (
            status,
            now_iso(),
            error_code,
            sanitize_text(error_message),
            records_seen,
            records_inserted,
            records_updated,
            records_deleted,
            records_unchanged,
            _string_or_none(quota.get("remaining")),
            _string_or_none(quota.get("resetAt")),
            sanitize_text(rate_limit_policy),
            request_count,
            json_dumps(payload_hashes or []),
            run_id,
        ),
    )


def upsert_source_record(
    conn: sqlite3.Connection,
    *,
    provider: str,
    source: str,
    sync_run_id: str | None,
    source_url: str | None = None,
    retrieval_method: str = "official_api",
    sync_cadence: str = "manual",
    fetched_at: str | None = None,
    source_updated_at: str | None = None,
    expires_at: str | None = None,
    freshness: str = "fresh",
    confidence: str = "high",
    raw_payload_hash: str | None = None,
    notes: str | None = None,
) -> str:
    fetched_at = fetched_at or now_iso()
    source_id = "src_" + hashlib.sha1(
        "|".join([
            provider,
            source,
            source_url or "",
            raw_payload_hash or "",
            sync_run_id or "",
            fetched_at[:19],
        ]).encode("utf-8")
    ).hexdigest()[:16]
    conn.execute(
        """
        INSERT OR REPLACE INTO source_records(
            id, provider, source, source_url, retrieval_method, sync_cadence,
            fetched_at, source_updated_at, expires_at, freshness, confidence,
            raw_payload_hash, sync_run_id, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_id,
            provider,
            source,
            sanitize_url(source_url),
            retrieval_method,
            sync_cadence,
            fetched_at,
            source_updated_at,
            expires_at,
            freshness,
            confidence,
            raw_payload_hash,
            sync_run_id,
            sanitize_text(notes),
        ),
    )
    return source_id


def seed_expected_world_cup_teams(conn: sqlite3.Connection) -> dict[str, int]:
    """Seed the expected tournament team shells from source-reviewed team data."""
    if not TEAM_COVERAGE_PATH.exists():
        return {"seen": 0, "inserted": 0, "updated": 0}
    coverage_payload = json_loads(TEAM_COVERAGE_PATH.read_text(encoding="utf-8"), {})
    profile_payload = json_loads(TEAM_PROFILE_PATH.read_text(encoding="utf-8"), {}) if TEAM_PROFILE_PATH.exists() else {}
    coverage_items = [item for item in coverage_payload.get("teams") or [] if isinstance(item, dict) and item.get("teamId")]
    profiles = {
        str(item.get("teamId")).upper(): item
        for item in profile_payload.get("profiles") or []
        if isinstance(item, dict) and item.get("teamId")
    }
    if not coverage_items:
        return {"seen": 0, "inserted": 0, "updated": 0}

    payload_hash = "sha256:" + hashlib.sha256(
        json_dumps({
            "coverage": coverage_payload,
            "profiles": profile_payload,
        }).encode("utf-8")
    ).hexdigest()
    if _seed_payload_is_current(conn, payload_hash, expected_team_count=len(coverage_items)):
        return {"seen": len(coverage_items), "inserted": 0, "updated": 0, "unchanged": len(coverage_items)}
    seen = inserted = updated = 0
    now = now_iso()
    with transaction(conn):
        source_id = upsert_source_record(
            conn,
            provider="sportsboard_seed",
            source=str(profile_payload.get("source") or "World Cup team profile coverage"),
            sync_run_id=None,
            source_url="https://inside.fifa.com/fifa-world-ranking/men",
            retrieval_method="reviewed_public_page",
            sync_cadence="manual",
            fetched_at=str(coverage_payload.get("updatedAt") or profile_payload.get("updatedAt") or now_iso()),
            freshness="fresh",
            confidence="medium",
            raw_payload_hash=payload_hash,
            notes="Source-reviewed 48-team identity and profile coverage seed; not odds, schedule, or UI fixture data.",
        )
        for coverage in coverage_items:
            seen += 1
            code = str(coverage.get("teamId") or "").upper().strip()
            profile = profiles.get(code, {})
            team_id = "team_" + _slug(code)
            existing = conn.execute("SELECT id, provider_ids FROM world_cup_teams WHERE id = ?", (team_id,)).fetchone()
            display_name = str(profile.get("displayName") or coverage.get("displayName") or code)
            short_name = _string_or_none(profile.get("shortName") or code)
            aliases = _dedupe_strings([
                display_name,
                short_name,
                code,
                *(profile.get("aliases") or []),
            ])
            provider_ids = {"fifaCode": code}
            if existing:
                existing_provider_ids = json_loads(existing["provider_ids"], {})
                if isinstance(existing_provider_ids, dict):
                    provider_ids = {**existing_provider_ids, **provider_ids}
            conn.execute(
                """
                INSERT INTO world_cup_teams(
                    id, display_name, short_name, country_code, aliases, provider_ids,
                    group_name, qualification_status, active, source_record_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    display_name = excluded.display_name,
                    short_name = excluded.short_name,
                    country_code = excluded.country_code,
                    aliases = excluded.aliases,
                    provider_ids = excluded.provider_ids,
                    group_name = excluded.group_name,
                    qualification_status = excluded.qualification_status,
                    active = 1,
                    source_record_id = excluded.source_record_id,
                    updated_at = excluded.updated_at
                """,
                (
                    team_id,
                    display_name,
                    short_name,
                    _string_or_none(profile.get("countryCode") or code),
                    json_dumps(aliases),
                    json_dumps(provider_ids),
                    _string_or_none(coverage.get("group") or profile.get("group")),
                    _string_or_none(coverage.get("qualifiedStatus") or "qualified"),
                    source_id,
                    now,
                    now,
                ),
            )
            for alias in aliases:
                conn.execute(
                    "INSERT OR IGNORE INTO world_cup_team_aliases(team_id, alias) VALUES (?, ?)",
                    (team_id, alias),
                )
            _upsert_seed_profile_rows(conn, team_id, profile, coverage, source_id, now)
            if existing:
                updated += 1
            else:
                inserted += 1
    return {"seen": seen, "inserted": inserted, "updated": updated}


def _seed_payload_is_current(conn: sqlite3.Connection, payload_hash: str, *, expected_team_count: int) -> bool:
    """Return true when the checked-in team seed already matches the DB.

    `initialize_database()` runs on read endpoints for defensive cold-start
    behavior. Without this guard, every request rewrites the same 48 team rows
    and can collide with matchday FotMob/Wikidata writes under gunicorn.
    """
    if not _table_exists(conn, "world_cup_teams") or not _table_exists(conn, "source_records"):
        return False
    if _count(conn, "world_cup_teams") < expected_team_count:
        return False
    return conn.execute(
        """
        SELECT 1
        FROM source_records
        WHERE provider = ?
          AND raw_payload_hash = ?
        LIMIT 1
        """,
        ("sportsboard_seed", payload_hash),
    ).fetchone() is not None


def _upsert_seed_profile_rows(
    conn: sqlite3.Connection,
    team_id: str,
    profile: dict[str, Any],
    coverage: dict[str, Any],
    source_id: str,
    now: str,
) -> None:
    coverage_status = _strength_coverage_status(coverage, profile)
    conn.execute(
        """
        INSERT INTO team_strength_profiles(
            id, team_id, fifa_rank, fifa_points, recent_form_summary,
            recent_matches_count, world_cup_history, coverage_status,
            source_record_id, valid_from
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            fifa_rank = excluded.fifa_rank,
            fifa_points = excluded.fifa_points,
            recent_form_summary = excluded.recent_form_summary,
            recent_matches_count = excluded.recent_matches_count,
            world_cup_history = excluded.world_cup_history,
            coverage_status = excluded.coverage_status,
            source_record_id = excluded.source_record_id,
            valid_from = excluded.valid_from
        """,
        (
            f"strength_{team_id}",
            team_id,
            _int_or_none(profile.get("fifaRank")),
            _float_or_none(profile.get("fifaPoints")),
            "; ".join(str(item) for item in (profile.get("recentForm") or []) if item),
            len(profile.get("recentForm") or []),
            json_dumps(profile.get("worldCupHistory") or {}),
            coverage_status,
            source_id,
            now,
        ),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO team_availability_reports(
            id, team_id, status, impact_rating, source_record_id, valid_from
        ) VALUES (?, ?, 'unknown', 'unknown', ?, ?)
        """,
        (f"availability_{team_id}", team_id, source_id, now),
    )
    conn.execute(
        """
        INSERT INTO team_tactical_profiles(
            id, team_id, style_tags, style_summary, source_record_id, coverage_status
        ) VALUES (?, ?, '[]', NULL, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            source_record_id = excluded.source_record_id,
            coverage_status = excluded.coverage_status
        """,
        (
            f"tactics_{team_id}",
            team_id,
            source_id,
            "partial" if coverage.get("styleStatus") == "partial" else "unknown",
        ),
    )


def _strength_coverage_status(coverage: dict[str, Any], profile: dict[str, Any]) -> str:
    if not profile:
        return "missing"
    statuses = {
        str(coverage.get("rankingStatus") or ""),
        str(coverage.get("recentFormStatus") or ""),
        str(coverage.get("historyStatus") or ""),
    }
    if "complete" in statuses and "fresh" in statuses and "partial" not in statuses and "planned" not in statuses:
        return "complete"
    return "partial"


def _dedupe_strings(values: list[Any]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def upsert_schedule_events(
    conn: sqlite3.Connection,
    events: list[dict[str, Any]],
    *,
    source: dict[str, Any] | None,
    sync_run_id: str | None = None,
    timezone_name: str = "Asia/Shanghai",
) -> dict[str, int]:
    source = source or {}
    payload_hash = "sha256:" + hashlib.sha256(json_dumps(events).encode("utf-8")).hexdigest()
    source_id = upsert_source_record(
        conn,
        provider="espn",
        source=source.get("source") or "ESPN scoreboard",
        sync_run_id=sync_run_id,
        source_url="https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard",
        retrieval_method="official_api",
        sync_cadence="minutes",
        fetched_at=source.get("fetchedAt") or now_iso(),
        expires_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        freshness="fresh" if source.get("status") in {"ok", "empty"} else source.get("status") or "unknown",
        confidence="high" if source.get("status") in {"ok", "empty"} else "unknown",
        raw_payload_hash=payload_hash,
        notes=source.get("message"),
    )
    seen = inserted = updated = unchanged = 0
    for event in events:
        if event.get("sport") != "wc":
            continue
        seen += 1
        home_id = upsert_team_from_event_side(conn, event, "home", source_id)
        away_id = upsert_team_from_event_side(conn, event, "away", source_id)
        match_id = str(event.get("id") or f"wc-{event.get('sourceEventId')}")
        existing = conn.execute("SELECT updated_at FROM world_cup_matches WHERE id = ?", (match_id,)).fetchone()
        provider_ids = {"espn": event.get("sourceEventId")}
        start_time = event.get("startTime")
        start_time_local = _to_local_time(start_time, timezone_name)
        conn.execute(
            """
            INSERT INTO world_cup_matches(
                id, espn_event_id, provider_ids, stage, venue, start_time_utc,
                start_time_local, timezone, status, home_team_id, away_team_id,
                home_score, away_score, headline, data_health, source_record_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                espn_event_id = excluded.espn_event_id,
                provider_ids = excluded.provider_ids,
                stage = excluded.stage,
                venue = excluded.venue,
                start_time_utc = excluded.start_time_utc,
                start_time_local = excluded.start_time_local,
                timezone = excluded.timezone,
                status = excluded.status,
                home_team_id = excluded.home_team_id,
                away_team_id = excluded.away_team_id,
                home_score = excluded.home_score,
                away_score = excluded.away_score,
                headline = excluded.headline,
                data_health = excluded.data_health,
                source_record_id = excluded.source_record_id,
                updated_at = excluded.updated_at
            """,
            (
                match_id,
                _string_or_none(event.get("sourceEventId")),
                json_dumps(provider_ids),
                event.get("stage"),
                event.get("venue"),
                start_time,
                start_time_local,
                timezone_name,
                event.get("status") or "unknown",
                home_id,
                away_id,
                _score(event.get("home")),
                _score(event.get("away")),
                event.get("headline"),
                _event_health(event),
                source_id,
                now_iso(),
                now_iso(),
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO world_cup_match_teams(match_id, team_id, side, mapping_confidence, mapping_evidence) VALUES (?, ?, 'home', 'high', ?)",
            (match_id, home_id, json_dumps(provider_ids)),
        )
        conn.execute(
            "INSERT OR REPLACE INTO world_cup_match_teams(match_id, team_id, side, mapping_confidence, mapping_evidence) VALUES (?, ?, 'away', 'high', ?)",
            (match_id, away_id, json_dumps(provider_ids)),
        )
        upsert_event_odds(conn, match_id, event, source_id)
        if existing:
            updated += 1
        else:
            inserted += 1
    return {
        "seen": seen,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "payloadHash": payload_hash,
    }


def upsert_team_from_event_side(conn: sqlite3.Connection, event: dict[str, Any], side: str, source_id: str) -> str:
    team = event.get(side) or event.get(f"{side}Team") or {}
    code = _string_or_none(team.get("code"))
    name = _string_or_none(team.get("name") or team.get("displayName") or team.get("city") or code or side)
    team_id = _team_id(team)
    aliases = [item for item in {name, code, team.get("city"), *(team.get("aliases") or [])} if item]
    provider_ids = {"espn": team.get("id") or team.get("uid")}
    conn.execute(
        """
        INSERT INTO world_cup_teams(
            id, display_name, short_name, country_code, aliases, espn_id, provider_ids,
            qualification_status, active, source_record_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'unknown', 1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            display_name = excluded.display_name,
            short_name = excluded.short_name,
            country_code = COALESCE(excluded.country_code, world_cup_teams.country_code),
            aliases = excluded.aliases,
            espn_id = COALESCE(excluded.espn_id, world_cup_teams.espn_id),
            provider_ids = excluded.provider_ids,
            source_record_id = excluded.source_record_id,
            updated_at = excluded.updated_at
        """,
        (
            team_id,
            name or team_id,
            team.get("shortDisplayName") or team.get("abbreviation") or code or name,
            code,
            json_dumps(aliases),
            _string_or_none(provider_ids["espn"]),
            json_dumps(provider_ids),
            source_id,
            now_iso(),
            now_iso(),
        ),
    )
    for alias in aliases:
        conn.execute(
            "INSERT OR IGNORE INTO world_cup_team_aliases(team_id, alias) VALUES (?, ?)",
            (team_id, str(alias)),
        )
    ensure_unknown_team_profile_rows(conn, team_id, source_id)
    return team_id


def ensure_unknown_team_profile_rows(conn: sqlite3.Connection, team_id: str, source_id: str) -> None:
    now = now_iso()
    conn.execute(
        """
        INSERT OR IGNORE INTO team_strength_profiles(
            id, team_id, coverage_status, source_record_id, valid_from, world_cup_history
        ) VALUES (?, ?, 'unknown', ?, ?, '{}')
        """,
        (f"strength_{team_id}", team_id, source_id, now),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO team_availability_reports(
            id, team_id, status, impact_rating, source_record_id, valid_from
        ) VALUES (?, ?, 'unknown', 'unknown', ?, ?)
        """,
        (f"availability_{team_id}", team_id, source_id, now),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO team_tactical_profiles(
            id, team_id, style_tags, source_record_id, coverage_status
        ) VALUES (?, ?, '[]', ?, 'unknown')
        """,
        (f"tactics_{team_id}", team_id, source_id),
    )


def upsert_event_odds(conn: sqlite3.Connection, match_id: str, event: dict[str, Any], source_id: str) -> None:
    odds = event.get("odds") or {}
    markets = list(odds.get("markets") or [])
    primary = odds.get("primaryMarket")
    if primary and not any(m.get("marketId") == primary.get("marketId") for m in markets if isinstance(m, dict)):
        markets.insert(0, primary)
    for market in markets:
        if not isinstance(market, dict):
            continue
        market_key = str(market.get("marketKey") or "unknown")
        market_type = str(market.get("marketType") or market_key)
        captured_at = market.get("capturedAt") or (odds.get("sourceSummary") or {}).get("capturedAt") or now_iso()
        snapshot_id = "odds_" + hashlib.sha1(
            f"{match_id}|{market.get('sourceKey')}|{market_key}|{market.get('lineSignature')}|{captured_at}".encode("utf-8")
        ).hexdigest()[:18]
        outcomes = strip_secret_fields(market.get("outcomes") or [])
        conn.execute(
            """
            INSERT OR REPLACE INTO bookmaker_odds_snapshots(
                id, match_id, provider, bookmaker_key, bookmaker_name, market_type,
                market_key, outcomes, captured_at, source_updated_at, freshness,
                source_record_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                match_id,
                market.get("sourceKey") or (odds.get("sourceSummary") or {}).get("sourceKey") or "espn-scoreboard",
                market.get("bookmakerKey"),
                market.get("providerName"),
                market_type,
                market_key,
                json_dumps(outcomes),
                captured_at,
                market.get("sourceUpdatedAt") or (odds.get("sourceSummary") or {}).get("lastUpdatedAt"),
                (market.get("freshness") or {}).get("state") or "unknown",
                source_id,
            ),
        )
        if market_type in {"three_way_result", "h2h"} or market_key == "h2h":
            probabilities = {}
            for outcome in outcomes:
                key = outcome.get("outcomeKey")
                prob = (
                    outcome.get("medianNoVigProbability")
                    or outcome.get("noVigProbability")
                    or outcome.get("marginAdjustedProbability")
                    or outcome.get("rawImpliedProbability")
                )
                if key and prob is not None:
                    probabilities[key] = float(prob)
            if {"home", "draw", "away"}.issubset(probabilities):
                prior_id = "prior_" + hashlib.sha1(f"{match_id}|{captured_at}".encode("utf-8")).hexdigest()[:18]
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bookmaker_market_priors(
                        id, match_id, market_type, probabilities, source_record_id, created_at
                    ) VALUES (?, ?, 'three_way_result', ?, ?, ?)
                    """,
                    (prior_id, match_id, json_dumps(probabilities), source_id, captured_at),
                )


def upsert_polymarket_events(
    conn: sqlite3.Connection,
    events: list[dict[str, Any]],
    *,
    source_record_id: str,
    teams: list[dict[str, Any]] | None = None,
    matches: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    from wc_polymarket import build_mapping_candidates

    from wc_polymarket import _base_match_slug_from_event_slug

    teams = teams or []
    matches = matches or []
    seen = inserted = updated = unchanged = 0
    # Collect base-slug → match mappings from base events first, then
    # derivative events (-more-markets, -total-corners etc.) inherit them.
    # Derivative markets don't mention team names, so we can't use
    # build_mapping_candidates on them — we need the base-event mapping.
    _base_slug_matches: dict[str, set[str]] = {}
    for event in events:
        slug = str(event.get("slug") or "")
        base = _base_match_slug_from_event_slug(slug)
        if not base:
            continue
        if base != slug:
            continue  # skip derivatives on first pass
        # Base event: collect match mappings from its moneyline markets.
        for market in event.get("markets") or []:
            for candidate in build_mapping_candidates(market, teams=teams, matches=matches):
                if candidate["targetType"] == "match":
                    _base_slug_matches.setdefault(base, set()).add(candidate["targetId"])
    for event in events:
        seen += 1
        existing = conn.execute("SELECT id FROM polymarket_events WHERE id = ?", (event["id"],)).fetchone()
        conn.execute(
            """
            INSERT INTO polymarket_events(
                id, polymarket_event_id, slug, title, description, category,
                start_date, end_date, active, closed, archived, liquidity,
                volume, open_interest, updated_at_source, raw_event_hash,
                source_record_id, updated_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                polymarket_event_id = excluded.polymarket_event_id,
                slug = excluded.slug,
                title = excluded.title,
                description = excluded.description,
                category = excluded.category,
                start_date = excluded.start_date,
                end_date = excluded.end_date,
                active = excluded.active,
                closed = excluded.closed,
                archived = excluded.archived,
                liquidity = excluded.liquidity,
                volume = excluded.volume,
                open_interest = excluded.open_interest,
                updated_at_source = excluded.updated_at_source,
                raw_event_hash = excluded.raw_event_hash,
                source_record_id = excluded.source_record_id,
                updated_at = excluded.updated_at,
                status = excluded.status
            """,
            (
                event["id"],
                event.get("polymarketEventId"),
                event.get("slug"),
                event.get("title"),
                event.get("description"),
                event.get("category"),
                event.get("startDate"),
                event.get("endDate"),
                int(bool(event.get("active"))),
                int(bool(event.get("closed"))),
                int(bool(event.get("archived"))),
                event.get("liquidity"),
                event.get("volume"),
                event.get("openInterest"),
                event.get("updatedAtSource"),
                event.get("rawEventHash"),
                source_record_id,
                now_iso(),
                "active" if event.get("active") else "inactive",
            ),
        )
        inserted += 0 if existing else 1
        updated += 1 if existing else 0
        for market in event.get("markets") or []:
            upsert_polymarket_market(conn, market, source_record_id=source_record_id)
            for candidate in build_mapping_candidates(market, teams=teams, matches=matches):
                upsert_market_mapping_candidate(conn, candidate)
            # Derivative events: inherit match mappings from the base event.
            slug = str(event.get("slug") or "")
            base = _base_match_slug_from_event_slug(slug)
            if base and base != slug:
                for match_id in _base_slug_matches.get(base, set()):
                    upsert_market_mapping_candidate(conn, _derivative_mapping_candidate(market, match_id))
    return {"seen": seen, "inserted": inserted, "updated": updated, "unchanged": unchanged}


def upsert_polymarket_market(conn: sqlite3.Connection, market: dict[str, Any], *, source_record_id: str) -> None:
    conn.execute(
        """
        INSERT INTO polymarket_markets(
            id, polymarket_market_id, event_id, condition_id, question_id, slug,
            question, clob_token_ids, outcomes, outcome_prices, market_category,
            sports_market_type, liquidity, volume, active, closed, accepting_orders,
            end_date, last_update, raw_market_hash, source_record_id, updated_at, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            polymarket_market_id = excluded.polymarket_market_id,
            event_id = excluded.event_id,
            condition_id = excluded.condition_id,
            question_id = excluded.question_id,
            slug = excluded.slug,
            question = excluded.question,
            clob_token_ids = excluded.clob_token_ids,
            outcomes = excluded.outcomes,
            outcome_prices = excluded.outcome_prices,
            market_category = excluded.market_category,
            sports_market_type = excluded.sports_market_type,
            liquidity = excluded.liquidity,
            volume = excluded.volume,
            active = excluded.active,
            closed = excluded.closed,
            accepting_orders = excluded.accepting_orders,
            end_date = excluded.end_date,
            last_update = excluded.last_update,
            raw_market_hash = excluded.raw_market_hash,
            source_record_id = excluded.source_record_id,
            updated_at = excluded.updated_at,
            status = excluded.status
        """,
        (
            market["id"],
            market.get("polymarketMarketId"),
            market.get("eventId"),
            market.get("conditionId"),
            market.get("questionId"),
            market.get("slug"),
            market.get("question"),
            json_dumps(market.get("clobTokenIds") or []),
            json_dumps(market.get("outcomes") or []),
            json_dumps(market.get("outcomePrices") or []),
            market.get("marketCategory") or "other",
            market.get("sportsMarketType"),
            market.get("liquidity"),
            market.get("volume"),
            int(bool(market.get("active"))),
            int(bool(market.get("closed"))),
            None if market.get("acceptingOrders") is None else int(bool(market.get("acceptingOrders"))),
            market.get("endDate"),
            market.get("lastUpdate"),
            market.get("rawMarketHash"),
            source_record_id,
            now_iso(),
            "active" if market.get("active") and not market.get("closed") else "inactive",
        ),
    )


def upsert_polymarket_price_snapshots(
    conn: sqlite3.Connection,
    snapshots: list[dict[str, Any]],
    *,
    source_record_id: str,
) -> dict[str, int]:
    inserted = updated = 0
    for snapshot in snapshots:
        existing = conn.execute(
            "SELECT id FROM polymarket_token_price_snapshots WHERE id = ?",
            (snapshot["id"],),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO polymarket_token_price_snapshots(
                id, market_id, token_id, outcome_label, price, best_bid, best_ask,
                midpoint, spread, last_trade_price, orderbook_hash,
                price_history_summary, captured_at, status, source_record_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                outcome_label = excluded.outcome_label,
                price = excluded.price,
                best_bid = excluded.best_bid,
                best_ask = excluded.best_ask,
                midpoint = excluded.midpoint,
                spread = excluded.spread,
                last_trade_price = excluded.last_trade_price,
                orderbook_hash = excluded.orderbook_hash,
                price_history_summary = excluded.price_history_summary,
                captured_at = excluded.captured_at,
                status = excluded.status,
                source_record_id = excluded.source_record_id
            """,
            (
                snapshot["id"],
                snapshot.get("marketId"),
                snapshot.get("tokenId"),
                snapshot.get("outcomeLabel"),
                snapshot.get("midpoint"),
                snapshot.get("bestBid"),
                snapshot.get("bestAsk"),
                snapshot.get("midpoint"),
                snapshot.get("spread"),
                snapshot.get("lastTradePrice"),
                snapshot.get("orderbookHash"),
                json_dumps(snapshot.get("priceHistorySummary") or {}),
                snapshot.get("capturedAt") or now_iso(),
                snapshot.get("status") or "unknown",
                source_record_id,
            ),
        )
        inserted += 0 if existing else 1
        updated += 1 if existing else 0
    return {"seen": len(snapshots), "inserted": inserted, "updated": updated, "unchanged": 0}


def upsert_market_mapping_candidate(conn: sqlite3.Connection, candidate: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO market_mapping_candidates(
            id, source_type, source_id, target_type, target_id, confidence,
            evidence, auto_merged, market_category, status, created_at, reviewed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            target_type = excluded.target_type,
            target_id = excluded.target_id,
            confidence = excluded.confidence,
            evidence = excluded.evidence,
            auto_merged = excluded.auto_merged,
            market_category = excluded.market_category,
            status = excluded.status
        """,
        (
            candidate["id"],
            candidate.get("sourceType") or "polymarket_market",
            candidate.get("sourceId"),
            candidate.get("targetType"),
            candidate.get("targetId"),
            candidate.get("confidence") or 0,
            json_dumps(candidate.get("evidence") or []),
            int(bool(candidate.get("autoMerged"))),
            candidate.get("marketCategory"),
            candidate.get("status") or "candidate",
            candidate.get("createdAt") or now_iso(),
            candidate.get("reviewedAt"),
        ),
    )


def list_teams(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM world_cup_teams WHERE active = 1 ORDER BY display_name"
    ).fetchall()
    team_ids = {row["id"] for row in rows}
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    strength_map = _latest_coverage_map(conn, "team_strength_profiles", team_ids)
    availability_map = _availability_status_map(conn, team_ids)
    tactical_map = _latest_coverage_map(conn, "team_tactical_profiles", team_ids)
    return [
        serialize_team(
            row,
            detail=False,
            source_row=sources_map.get(row["source_record_id"]),
            coverage={
                "identity": sources_map.get(row["source_record_id"], {}).get("freshness") or "unknown",
                "strength": strength_map.get(row["id"], "unknown"),
                "availability": availability_map.get(row["id"], "unknown"),
                "lineup": "unavailable",
                "tactics": tactical_map.get(row["id"], "unknown"),
            },
        )
        for row in rows
    ]


def get_team(conn: sqlite3.Connection, team_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM world_cup_teams WHERE id = ?", (team_id,)).fetchone()
    if not row:
        return None
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    coverage = {
        "identity": source_row["freshness"] if source_row else "unknown",
        "strength": _latest_coverage(conn, "team_strength_profiles", row["id"]),
        "availability": _availability_status(conn, row["id"]),
        "lineup": "unavailable",
        "tactics": _latest_coverage(conn, "team_tactical_profiles", row["id"]),
    }
    return serialize_team(row, detail=True, source_row=source_row, coverage=coverage)


def list_matches(
    conn: sqlite3.Connection,
    *,
    from_date: str | None = None,
    to_date: str | None = None,
    team_id: str | None = None,
) -> list[dict[str, Any]]:
    fragments: list[tuple[str, list[Any]]] = []
    if from_date:
        fragments.append(("date(start_time_utc) >= date(?)", [from_date]))
    if to_date:
        fragments.append(("date(start_time_utc) <= date(?)", [to_date]))
    if team_id:
        fragments.append(("(home_team_id = ? OR away_team_id = ?)", [team_id, team_id]))
    where_clauses = [f[0] for f in fragments]
    args: list[Any] = [arg for f in fragments for arg in f[1]]
    where = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    rows = conn.execute(
        f"SELECT * FROM world_cup_matches {where} ORDER BY start_time_utc, id",
        args,
    ).fetchall()
    team_ids: set[str] = set()
    for row in rows:
        if row["home_team_id"]:
            team_ids.add(row["home_team_id"])
        if row["away_team_id"]:
            team_ids.add(row["away_team_id"])
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    teams_map = _teams_map(conn, team_ids)
    sources_map = _source_records_map(conn, source_ids)
    strength_map = _latest_coverage_map(conn, "team_strength_profiles", team_ids)
    availability_map = _availability_status_map(conn, team_ids)
    tactical_map = _latest_coverage_map(conn, "team_tactical_profiles", team_ids)
    return [
        _serialize_match_row(
            row,
            teams_map=teams_map,
            sources_map=sources_map,
            strength_map=strength_map,
            availability_map=availability_map,
            tactical_map=tactical_map,
        )
        for row in rows
    ]


def get_match(conn: sqlite3.Connection, match_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM world_cup_matches WHERE id = ?", (match_id,)).fetchone()
    return serialize_match(conn, row, detail=True) if row else None


def serialize_team(
    row: sqlite3.Row,
    *,
    detail: bool,
    source_row: sqlite3.Row | None,
    coverage: dict[str, Any],
) -> dict[str, Any]:
    source = _source_record_from_row(source_row) if source_row else None
    payload = {
        "id": row["id"],
        "displayName": row["display_name"],
        "shortName": row["short_name"],
        "countryCode": row["country_code"],
        "aliases": json_loads(row["aliases"], []),
        "groupName": row["group_name"],
        "providerIds": json_loads(row["provider_ids"], {}),
        "coverage": coverage,
        "sources": [source] if source else [],
    }
    if detail:
        payload["availability"] = {"status": coverage["availability"], "items": []}
        payload["lineup"] = {"status": "unavailable", "items": []}
        payload["tactics"] = {"status": coverage["tactics"], "styleTags": [], "summary": None}
    return payload


def serialize_match(conn: sqlite3.Connection, row: sqlite3.Row, *, detail: bool) -> dict[str, Any]:
    home = get_team(conn, row["home_team_id"]) if row["home_team_id"] else None
    away = get_team(conn, row["away_team_id"]) if row["away_team_id"] else None
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    source = _source_record_from_row(source_row) if source_row else None
    payload = {
        "id": row["id"],
        "stage": row["stage"],
        "groupName": row["group_name"],
        "startTime": row["start_time_utc"],
        "status": row["status"],
        "venue": row["venue"],
        "headline": row["headline"],
        "homeTeam": home,
        "awayTeam": away,
        "score": {"home": row["home_score"], "away": row["away_score"]},
        "dataHealth": row["data_health"],
        "sources": [source] if source else [],
    }
    if detail:
        payload["bookmakerOdds"] = list_bookmaker_odds(conn, row["id"])
        payload["marketPrior"] = latest_market_prior(conn, row["id"])
        payload["availability"] = {
            "home": _team_detail_status(conn, row["home_team_id"], row["id"]),
            "away": _team_detail_status(conn, row["away_team_id"], row["id"]),
        }
        payload["squadReference"] = {
            "home": latest_squad_reference(conn, row["home_team_id"]) if row["home_team_id"] else {"status": "unavailable"},
            "away": latest_squad_reference(conn, row["away_team_id"]) if row["away_team_id"] else {"status": "unavailable"},
        }
        payload["lineups"] = get_match_lineups(conn, row["id"])
        payload["matchRecap"] = latest_match_event_snapshot(conn, row["id"])
        payload["modelInputs"] = {"status": "available" if payload["marketPrior"] else "data_insufficient"}
        payload["polymarketSignals"] = list_polymarket_signals(conn, row["id"])
        archive = latest_score_prediction_archive(conn, row["id"])
        actual = _actual_score_from_match_row(row)
        payload["predictionArchive"] = {
            "status": "available" if archive else "no_archive",
            "archive": archive,
            "actualScore": actual,
            "comparison": _score_prediction_comparison(archive, actual) if archive and actual else None,
        }
    return payload


def _serialize_match_row(
    row: sqlite3.Row,
    *,
    teams_map: dict[str, sqlite3.Row],
    sources_map: dict[str, sqlite3.Row],
    strength_map: dict[str, str],
    availability_map: dict[str, str],
    tactical_map: dict[str, str],
) -> dict[str, Any]:
    home_row = teams_map.get(row["home_team_id"]) if row["home_team_id"] else None
    away_row = teams_map.get(row["away_team_id"]) if row["away_team_id"] else None
    source_row = sources_map.get(row["source_record_id"]) if row["source_record_id"] else None
    source = _source_record_from_row(source_row) if source_row else None
    home = _team_base_payload(home_row, sources_map, strength_map, availability_map, tactical_map) if home_row else None
    away = _team_base_payload(away_row, sources_map, strength_map, availability_map, tactical_map) if away_row else None
    return {
        "id": row["id"],
        "stage": row["stage"],
        "groupName": row["group_name"],
        "startTime": row["start_time_utc"],
        "status": row["status"],
        "venue": row["venue"],
        "headline": row["headline"],
        "homeTeam": home,
        "awayTeam": away,
        "score": {"home": row["home_score"], "away": row["away_score"]},
        "dataHealth": row["data_health"],
        "sources": [source] if source else [],
    }


def _team_base_payload(
    row: sqlite3.Row,
    sources_map: dict[str, sqlite3.Row],
    strength_map: dict[str, str],
    availability_map: dict[str, str],
    tactical_map: dict[str, str],
) -> dict[str, Any]:
    source_row = sources_map.get(row["source_record_id"])
    coverage = {
        "identity": source_row["freshness"] if source_row else "unknown",
        "strength": strength_map.get(row["id"], "unknown"),
        "availability": availability_map.get(row["id"], "unknown"),
        "lineup": "unavailable",
        "tactics": tactical_map.get(row["id"], "unknown"),
    }
    return serialize_team(row, detail=False, source_row=source_row, coverage=coverage)


def list_bookmaker_odds(conn: sqlite3.Connection, match_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM bookmaker_odds_snapshots WHERE match_id = ? ORDER BY captured_at DESC LIMIT 12",
        (match_id,),
    ).fetchall()
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    return [
        {
            "id": row["id"],
            "provider": row["provider"],
            "bookmakerKey": row["bookmaker_key"],
            "bookmakerName": row["bookmaker_name"],
            "marketType": row["market_type"],
            "marketKey": row["market_key"],
            "outcomes": json_loads(row["outcomes"], []),
            "capturedAt": row["captured_at"],
            "sourceUpdatedAt": row["source_updated_at"],
            "freshness": row["freshness"],
            "source": _source_record_from_row(sources_map.get(row["source_record_id"])),
        }
        for row in rows
    ]


def latest_market_prior(conn: sqlite3.Connection, match_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM bookmaker_market_priors WHERE match_id = ? ORDER BY created_at DESC LIMIT 1",
        (match_id,),
    ).fetchone()
    if not row:
        return None
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    return {
        "id": row["id"],
        "matchId": row["match_id"],
        "marketType": row["market_type"],
        "probabilities": json_loads(row["probabilities"], {}),
        "createdAt": row["created_at"],
        "source": _source_record_from_row(source_row),
    }


def archive_score_prediction(
    conn: sqlite3.Connection,
    match_id: str,
    prediction_result_id: str | None,
    result: dict[str, Any],
) -> str | None:
    if result.get("status") != "ok":
        return None
    primary = _prediction_primary_score(result)
    if not primary:
        return None
    input_hash = str(result.get("inputHash") or "").strip()
    if not input_hash:
        return None
    generated_at = str(result.get("generatedAt") or now_iso())
    archive_id = "score_archive_" + hashlib.sha1(
        f"{match_id}|{input_hash}|{generated_at}".encode("utf-8")
    ).hexdigest()[:20]
    conn.execute(
        """
        INSERT INTO score_prediction_archives(
            id, match_id, prediction_result_id, input_hash, model_version,
            ai_status, pick_type, predicted_score_label,
            predicted_home_goals, predicted_away_goals, predicted_source,
            generated_at, archived_at, prediction_snapshot
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(match_id, input_hash) DO UPDATE SET
            prediction_result_id = excluded.prediction_result_id,
            model_version = excluded.model_version,
            ai_status = excluded.ai_status,
            pick_type = excluded.pick_type,
            predicted_score_label = excluded.predicted_score_label,
            predicted_home_goals = excluded.predicted_home_goals,
            predicted_away_goals = excluded.predicted_away_goals,
            predicted_source = excluded.predicted_source,
            generated_at = excluded.generated_at,
            archived_at = excluded.archived_at,
            prediction_snapshot = excluded.prediction_snapshot
        """,
        (
            archive_id,
            match_id,
            prediction_result_id,
            input_hash,
            str(result.get("modelVersion") or "unknown"),
            str(result.get("aiStatus") or "unknown"),
            _string_or_none(result.get("pickType")),
            primary["label"],
            primary["homeGoals"],
            primary["awayGoals"],
            _string_or_none(primary.get("source")),
            generated_at,
            now_iso(),
            json_dumps(result),
        ),
    )
    return archive_id


def latest_score_prediction_archive(conn: sqlite3.Connection, match_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT *
        FROM score_prediction_archives
        WHERE match_id = ?
        ORDER BY archived_at DESC, generated_at DESC
        LIMIT 1
        """,
        (match_id,),
    ).fetchone()
    return _score_prediction_archive_from_row(row) if row else None


def prediction_archive_for_match(conn: sqlite3.Connection, match_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM world_cup_matches WHERE id = ?", (match_id,)).fetchone()
    if not row:
        return {"status": "match_not_found", "matchId": match_id, "archive": None, "actualScore": None, "comparison": None}
    archive = latest_score_prediction_archive(conn, match_id)
    actual = _actual_score_from_match_row(row)
    payload = {
        "status": "available" if archive else "no_archive",
        "matchId": match_id,
        "matchStatus": row["status"],
        "homeTeam": get_team(conn, row["home_team_id"]) if row["home_team_id"] else None,
        "awayTeam": get_team(conn, row["away_team_id"]) if row["away_team_id"] else None,
        "actualScore": actual,
        "archive": archive,
        "comparison": _score_prediction_comparison(archive, actual) if archive and actual else None,
    }
    return payload


def list_score_prediction_archives(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
    final_only: bool = False,
) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit or 20), 100))
    rows = conn.execute(
        """
        SELECT spa.*
        FROM score_prediction_archives spa
        LEFT JOIN world_cup_matches m ON m.id = spa.match_id
        WHERE (
            ? = 0
            OR (m.home_score IS NOT NULL AND m.away_score IS NOT NULL)
        )
        ORDER BY COALESCE(m.start_time_utc, spa.generated_at) DESC, spa.generated_at DESC, spa.archived_at DESC
        LIMIT ?
        """,
        (1 if final_only else 0, limit),
    ).fetchall()
    payload = []
    for row in rows:
        archive = _score_prediction_archive_from_row(row)
        match = conn.execute("SELECT * FROM world_cup_matches WHERE id = ?", (row["match_id"],)).fetchone()
        if not match:
            payload.append({
                "matchId": row["match_id"],
                "match": None,
                "archive": archive,
                "actualScore": None,
                "comparison": None,
            })
            continue
        actual = _actual_score_from_match_row(match)
        payload.append({
            "matchId": row["match_id"],
            "match": {
                "id": match["id"],
                "status": match["status"],
                "stage": match["stage"],
                "startTime": match["start_time_local"],
                "homeTeam": get_team(conn, match["home_team_id"]) if match["home_team_id"] else None,
                "awayTeam": get_team(conn, match["away_team_id"]) if match["away_team_id"] else None,
            },
            "archive": archive,
            "actualScore": actual,
            "comparison": _score_prediction_comparison(archive, actual) if actual else None,
        })
    return payload


def list_polymarket_signals(conn: sqlite3.Connection, match_id: str) -> dict[str, Any]:
    match = conn.execute(
        "SELECT id, home_team_id, away_team_id FROM world_cup_matches WHERE id = ?",
        (match_id,),
    ).fetchone()
    if not match:
        return {"status": "match_not_found", "signals": [], "candidates": [], "summary": None}
    target_pairs = [("match", match_id)]
    if match["home_team_id"]:
        target_pairs.append(("team", match["home_team_id"]))
    if match["away_team_id"]:
        target_pairs.append(("team", match["away_team_id"]))
    clauses = ["(mmc.target_type = ? AND mmc.target_id = ?)" for _ in target_pairs]
    args: list[Any] = []
    for target_type, target_id in target_pairs:
        args.extend([target_type, target_id])
    rows = conn.execute(
        f"""
        SELECT
            mmc.id AS candidate_id,
            mmc.target_type,
            mmc.target_id,
            mmc.confidence,
            mmc.evidence,
            mmc.auto_merged,
            mmc.status AS mapping_status,
            pm.*,
            pe.slug AS event_slug,
            pe.title AS event_title,
            pe.active AS event_active,
            pe.closed AS event_closed
        FROM market_mapping_candidates mmc
        JOIN polymarket_markets pm ON pm.id = mmc.source_id
        LEFT JOIN polymarket_events pe ON pe.id = pm.event_id
        WHERE mmc.source_type = 'polymarket_market'
          AND ({' OR '.join(clauses)})
        ORDER BY mmc.confidence DESC, pm.last_update DESC
        LIMIT 20
        """,
        args,
    ).fetchall()
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    signals = []
    candidates = []
    event_ids: set[str] = set()
    for row in rows:
        snapshots = _latest_polymarket_snapshots(conn, row["id"])
        item = {
            "candidateId": row["candidate_id"],
            "marketId": row["id"],
            "event": {"slug": row["event_slug"], "title": row["event_title"]},
            "slug": row["slug"],
            "question": row["question"],
            "category": row["market_category"],
            "outcomes": json_loads(row["outcomes"], []),
            "outcomePrices": json_loads(row["outcome_prices"], []),
            "liquidity": row["liquidity"],
            "volume": row["volume"],
            "active": bool(row["active"]),
            "closed": bool(row["closed"]),
            "lastUpdate": row["last_update"],
            "mapping": {
                "targetType": row["target_type"],
                "targetId": row["target_id"],
                "confidence": row["confidence"],
                "status": row["mapping_status"],
                "evidence": json_loads(row["evidence"], []),
            },
            "tokenSnapshots": snapshots,
            "source": _source_record_from_row(sources_map.get(row["source_record_id"])),
        }
        if row["auto_merged"]:
            signals.append(item)
        else:
            candidates.append(item)
        if row["event_id"]:
            event_ids.add(row["event_id"])

    summary = _polymarket_match_summary_from_db(conn, match_id, event_ids, signals)
    status = "separate_signal_available" if signals else "unmapped_candidates" if candidates else "no_mapped_markets"
    return {
        "status": status,
        "signals": signals,
        "candidates": candidates,
        "summary": summary,
    }


def _polymarket_match_summary_from_db(
    conn: sqlite3.Connection,
    match_id: str,
    event_ids: set[str],
    signals: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Build a concise match-level summary from mapped Polymarket markets.

    The summary surfaces 1X2 probabilities, the most liquid spread, and the
    closest standard total (preferring O/U 2.5) for comparison with bookmaker
    odds in the detail panel.
    """
    # Query ALL auto-merged markets for this match so that the 20-row LIMIT in
    # list_polymarket_signals does not hide spread/total markets.
    mapped_rows = conn.execute(
        """
        SELECT
            pm.id, pm.question, pm.market_category, pm.sports_market_type,
            pm.outcomes, pm.outcome_prices, pm.liquidity, pm.volume,
            pe.slug AS event_slug, pe.title AS event_title, pe.updated_at_source
        FROM market_mapping_candidates mmc
        JOIN polymarket_markets pm ON pm.id = mmc.source_id
        JOIN polymarket_events pe ON pe.id = pm.event_id
        WHERE mmc.source_type = 'polymarket_market'
          AND mmc.target_type = 'match'
          AND mmc.target_id = ?
          AND mmc.auto_merged = 1
        ORDER BY pm.market_category, pm.liquidity DESC
        """,
        (match_id,),
    ).fetchall()
    if not mapped_rows:
        return None

    # Find or infer the main match event. Polymarket often exposes derivative
    # pages (corners, second-half, player props) in event discovery before the
    # base moneyline page appears in pagination, even though the base slug is
    # fetchable directly.
    main_event_slug = None
    main_event_title = None
    main_event_updated = None
    inferred_main_event_slug = None
    for row in mapped_rows:
        slug = row["event_slug"] or ""
        base_slug = _polymarket_base_match_slug(slug)
        if not base_slug:
            continue
        if base_slug == slug:
            main_event_slug = slug
            main_event_title = row["event_title"]
            main_event_updated = row["updated_at_source"]
            break
        if not inferred_main_event_slug:
            inferred_main_event_slug = base_slug
    if not main_event_slug and inferred_main_event_slug:
        main_event_slug = inferred_main_event_slug

    # 1X2 probabilities from moneyline markets. If the main event is missing
    # from the DB, or only the draw market auto-mapped to the match, fetch the
    # main event directly by slug.
    moneyline_rows = [r for r in mapped_rows if r["market_category"] == "match_winner"]
    home_prob = draw_prob = away_prob = None
    for row in moneyline_rows:
        question = (row["question"] or "").lower()
        prices = json_loads(row["outcome_prices"], [])
        yes_price = _float_or_none(prices[0]) if prices else None
        if yes_price is None:
            continue
        if "draw" in question:
            draw_prob = yes_price
        elif home_prob is None and ("home" in question or "win" in question):
            home_prob = yes_price
        elif away_prob is None:
            away_prob = yes_price

    probabilities = None
    if home_prob is not None or draw_prob is not None or away_prob is not None:
        probs = {"home": home_prob, "draw": draw_prob, "away": away_prob}
        defined = {k: v for k, v in probs.items() if v is not None}
        total = sum(defined.values())
        if total > 0 and len(defined) == 3:
            defined = {k: round(v / total, 6) for k, v in defined.items()}
        probabilities = {
            "home": defined.get("home"),
            "draw": defined.get("draw"),
            "away": defined.get("away"),
        }
    if _polymarket_probabilities_incomplete(probabilities) and main_event_slug:
        try:
            from wc_polymarket import extract_match_probabilities, fetch_event_by_slug

            raw_event = fetch_event_by_slug(main_event_slug)
            if raw_event:
                extracted = extract_match_probabilities(raw_event)
                if extracted:
                    main_event_title = raw_event.get("title") or main_event_title
                    main_event_updated = raw_event.get("updatedAt") or main_event_updated
                    probabilities = {
                        "home": extracted.get("home"),
                        "draw": extracted.get("draw"),
                        "away": extracted.get("away"),
                    }
        except Exception:
            pass

    return _build_polymarket_summary(
        probabilities=probabilities,
        spread_rows=[r for r in mapped_rows if r["market_category"] == "spread"],
        total_rows=[r for r in mapped_rows if r["market_category"] == "total"],
        main_event_slug=main_event_slug,
        main_event_title=main_event_title,
        main_event_updated=main_event_updated,
    )


def _build_polymarket_summary(
    *,
    probabilities: dict[str, float | None] | None,
    spread_rows: list[sqlite3.Row],
    total_rows: list[sqlite3.Row],
    main_event_slug: str | None,
    main_event_title: str | None,
    main_event_updated: str | None,
) -> dict[str, Any]:
    """Build the final summary payload from extracted database rows."""
    # Spread: pick the main line with the highest liquidity.
    spread = None
    if spread_rows:
        main = max(spread_rows, key=lambda r: _float_or_none(r["liquidity"]) or 0.0)
        title = main["question"] or ""
        point_match = re.search(r"\(\s*([+-]?\d+(?:\.5)?)\s*\)", title)
        point = _float_or_none(point_match.group(1)) if point_match else None
        prices = json_loads(main["outcome_prices"], [])
        outcomes = json_loads(main["outcomes"], [])
        spread = {
            "point": point,
            "label": title,
            "homePrice": _float_or_none(prices[0]) if len(prices) > 0 else None,
            "awayPrice": _float_or_none(prices[1]) if len(prices) > 1 else None,
            "homeOutcome": str(outcomes[0]) if len(outcomes) > 0 else None,
            "awayOutcome": str(outcomes[1]) if len(outcomes) > 1 else None,
            "liquidity": _float_or_none(main["liquidity"]),
        }

    # Total: prefer a full-time O/U 2.5 goals line. Exclude corner/card totals.
    _NON_GOALS_TOTAL = {"corner", "corners", "card", "cards", "booking", "bookings", "shot", "shots", "tackle", "tackles", "foul", "fouls", "offsides", "throw", "goal kick", "save", "saves"}
    _goals_total_rows = [
        r for r in total_rows
        if not any(w in (r["question"] or "").lower() for w in _NON_GOALS_TOTAL)
    ]
    total = None
    if _goals_total_rows:
        def total_key(r: sqlite3.Row) -> tuple[float, float, float]:
            title = r["question"] or ""
            sports_type = (r["sports_market_type"] or "").lower()
            point_match = re.search(r"O/U\s*(\d+(?:\.5)?)", title)
            point = _float_or_none(point_match.group(1)) if point_match else 99.0
            # 0 = full-time totals, 1 = team totals, 2 = half/derivative totals.
            tier = 0 if sports_type == "totals" else 1 if "team_totals" in sports_type else 2
            return (tier, abs(point - 2.5), -(_float_or_none(r["liquidity"]) or 0.0))
        main = min(_goals_total_rows, key=total_key)
        title = main["question"] or ""
        point_match = re.search(r"O/U\s*(\d+(?:\.5)?)", title)
        point = _float_or_none(point_match.group(1)) if point_match else None
        prices = json_loads(main["outcome_prices"], [])
        total = {
            "point": point,
            "label": title,
            "overPrice": _float_or_none(prices[0]) if len(prices) > 0 else None,
            "underPrice": _float_or_none(prices[1]) if len(prices) > 1 else None,
            "liquidity": _float_or_none(main["liquidity"]),
        }

    return {
        "status": "available" if probabilities else "partial",
        "eventSlug": main_event_slug,
        "eventTitle": main_event_title,
        "updatedAt": main_event_updated,
        "probabilities": probabilities,
        "spread": spread,
        "total": total,
        "sourceUrl": f"https://polymarket.com/event/{main_event_slug}" if main_event_slug else None,
    }


def _polymarket_probabilities_incomplete(probabilities: dict[str, float | None] | None) -> bool:
    if not probabilities:
        return True
    return any(probabilities.get(key) is None for key in ("home", "draw", "away"))


POLYMARKET_MATCH_DERIVATIVE_SUFFIXES = (
    "-more-markets",
    "-halftime-result",
    "-exact-score",
    "-player-props",
    "-second-half-result",
    "-total-corners",
)


def _polymarket_base_match_slug(slug: str | None) -> str | None:
    text = str(slug or "").strip()
    if not text.startswith("fifwc-"):
        return None
    for suffix in POLYMARKET_MATCH_DERIVATIVE_SUFFIXES:
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


def _derivative_mapping_candidate(market: dict[str, Any], match_id: str) -> dict[str, Any]:
    """Create a mapping candidate for a derivative-event market inheriting its base event's match mapping."""
    import hashlib
    evidence = ["derivative_inherited_from_base_event"]
    confidence = 0.92
    return {
        "id": "poly_map_" + hashlib.sha1(
            f"{market.get('id')}|match|{match_id}|{confidence}|derivative".encode("utf-8")
        ).hexdigest()[:18],
        "sourceType": "polymarket_market",
        "sourceId": market.get("id"),
        "targetType": "match",
        "targetId": match_id,
        "confidence": confidence,
        "evidence": evidence,
        "marketCategory": market.get("marketCategory"),
        "status": "auto_merged",
        "autoMerged": True,
        "createdAt": now_iso(),
    }


def _latest_polymarket_snapshots(conn: sqlite3.Connection, market_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT *
        FROM polymarket_token_price_snapshots
        WHERE market_id = ?
        ORDER BY captured_at DESC
        LIMIT 8
        """,
        (market_id,),
    ).fetchall()
    return [
        {
            "tokenId": row["token_id"],
            "outcomeLabel": row["outcome_label"],
            "bestBid": row["best_bid"],
            "bestAsk": row["best_ask"],
            "midpoint": row["midpoint"],
            "spread": row["spread"],
            "lastTradePrice": row["last_trade_price"],
            "priceHistorySummary": json_loads(row["price_history_summary"], {}),
            "capturedAt": row["captured_at"],
            "status": row["status"],
            "source": source_record(conn, row["source_record_id"]),
        }
        for row in rows
    ]


def list_sync_runs(conn: sqlite3.Connection, *, provider: str | None = None, scope: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    fragments: list[tuple[str, list[Any]]] = []
    if provider:
        fragments.append(("provider = ?", [provider]))
    if scope:
        fragments.append(("scope = ?", [scope]))
    where_clauses = [f[0] for f in fragments]
    args: list[Any] = [arg for f in fragments for arg in f[1]]
    where = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    args.append(max(1, min(int(limit), 100)))
    rows = conn.execute(
        f"SELECT * FROM sync_runs {where} ORDER BY started_at DESC LIMIT ?",
        args,
    ).fetchall()
    return [
        {
            "id": row["id"],
            "provider": row["provider"],
            "scope": row["scope"],
            "status": row["status"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "recordsSeen": row["records_seen"],
            "recordsInserted": row["records_inserted"],
            "recordsUpdated": row["records_updated"],
            "recordsUnchanged": row["records_unchanged"],
            "recordsDeleted": row["records_deleted"],
            "errorCode": row["error_code"],
            "errorMessage": row["error_message"],
            "quota": {"remaining": row["quota_remaining"], "resetAt": row["quota_reset_at"]},
            "rateLimit": {"policy": row["rate_limit_policy"], "requestCount": row["request_count"]},
        }
        for row in rows
    ]


def source_record(conn: sqlite3.Connection, source_id: str | None) -> dict[str, Any] | None:
    if not source_id:
        return None
    row = conn.execute("SELECT * FROM source_records WHERE id = ?", (source_id,)).fetchone()
    return _source_record_from_row(row)


def _source_record_from_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if not row:
        return None
    return {
        "source": row["source"],
        "sourceUrl": row["source_url"],
        "provider": row["provider"],
        "retrievalMethod": row["retrieval_method"],
        "syncCadence": row["sync_cadence"],
        "fetchedAt": row["fetched_at"],
        "sourceUpdatedAt": row["source_updated_at"],
        "expiresAt": row["expires_at"],
        "freshness": row["freshness"],
        "confidence": row["confidence"],
        "rawPayloadHash": row["raw_payload_hash"],
        "syncRunId": row["sync_run_id"],
    }


def _source_records_map(conn: sqlite3.Connection, source_ids: set[str]) -> dict[str, dict[str, Any]]:
    if not source_ids:
        return {}
    placeholders = ",".join("?" for _ in source_ids)
    rows = conn.execute(
        f"SELECT * FROM source_records WHERE id IN ({placeholders})",
        list(source_ids),
    ).fetchall()
    return {row["id"]: dict(row) for row in rows}


def _teams_map(conn: sqlite3.Connection, team_ids: set[str]) -> dict[str, sqlite3.Row]:
    if not team_ids:
        return {}
    placeholders = ",".join("?" for _ in team_ids)
    rows = conn.execute(
        f"SELECT * FROM world_cup_teams WHERE id IN ({placeholders})",
        list(team_ids),
    ).fetchall()
    return {row["id"]: row for row in rows}


def _latest_coverage_map(conn: sqlite3.Connection, table: str, team_ids: set[str]) -> dict[str, str]:
    if not team_ids:
        return {}
    allowed = {"team_strength_profiles", "team_tactical_profiles"}
    if table not in allowed:
        raise WorldCupDatabaseError(f"Invalid coverage table: {table}")
    order_by = "valid_from DESC" if table == "team_strength_profiles" else "rowid DESC"
    placeholders = ",".join("?" for _ in team_ids)
    rows = conn.execute(
        f"SELECT team_id, coverage_status FROM {table} WHERE team_id IN ({placeholders}) ORDER BY team_id, {order_by}",
        list(team_ids),
    ).fetchall()
    result: dict[str, str] = {}
    for row in rows:
        if row["team_id"] not in result:
            result[row["team_id"]] = row["coverage_status"]
    return result


def _availability_status_map(conn: sqlite3.Connection, team_ids: set[str]) -> dict[str, str]:
    if not team_ids:
        return {}
    placeholders = ",".join("?" for _ in team_ids)
    rows = conn.execute(
        f"SELECT team_id, status FROM team_availability_reports WHERE team_id IN ({placeholders}) ORDER BY team_id, valid_from DESC",
        list(team_ids),
    ).fetchall()
    result: dict[str, str] = {}
    for row in rows:
        if row["team_id"] not in result:
            result[row["team_id"]] = row["status"]
    return result


def json_dumps(value: Any) -> str:
    return json.dumps(strip_secret_fields(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def json_loads(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def strip_secret_fields(value: Any) -> Any:
    if isinstance(value, list):
        return [strip_secret_fields(item) for item in value]
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            lower = str(key).lower()
            if any(secret in lower for secret in ("apikey", "api_key", "authorization", "token", "secret")):
                continue
            if lower in {"link", "links", "href", "betslip", "tracking", "preurl"}:
                continue
            cleaned[key] = strip_secret_fields(item)
        return cleaned
    return value


def sanitize_text(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"[\r\n\t]+", " ", str(value)).strip()
    text = re.sub(r"(?i)(api[_-]?key|apikey|authorization|token|secret)=([^&\s]+)", r"\1=redacted", text)
    return text[:1000]


def sanitize_url(value: Any) -> str | None:
    text = sanitize_text(value)
    if not text:
        return None
    return re.sub(r"(?i)(apiKey|api_key|key|token)=([^&]+)", r"\1=redacted", text)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _count(conn: sqlite3.Connection, table: str) -> int:
    allowed = {"world_cup_teams", "world_cup_matches", "team_strength_profiles"}
    if table not in allowed:
        raise WorldCupDatabaseError(f"Invalid count table: {table}")
    if not _table_exists(conn, table):
        return 0
    return int(conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"])


def _count_squad_teams(conn: sqlite3.Connection) -> int:
    if not _table_exists(conn, "team_squad_snapshots"):
        return 0
    return int(conn.execute("SELECT COUNT(DISTINCT team_id) AS c FROM team_squad_snapshots").fetchone()["c"])


def _count_status(conn: sqlite3.Connection, table: str, status_value: str) -> int:
    allowed = {"team_strength_profiles"}
    if table not in allowed:
        raise WorldCupDatabaseError(f"Invalid status count table: {table}")
    if not _table_exists(conn, table):
        return 0
    return int(conn.execute(
        f"SELECT COUNT(*) AS c FROM {table} WHERE coverage_status = ?",
        (status_value,),
    ).fetchone()["c"])


def _latest_coverage(conn: sqlite3.Connection, table: str, team_id: str) -> str:
    if not team_id:
        return "unknown"
    allowed = {"team_strength_profiles", "team_tactical_profiles"}
    if table not in allowed:
        raise WorldCupDatabaseError(f"Invalid coverage table: {table}")
    order_by = "valid_from DESC" if table == "team_strength_profiles" else "rowid DESC"
    row = conn.execute(
        f"SELECT coverage_status FROM {table} WHERE team_id = ? ORDER BY {order_by} LIMIT 1",
        (team_id,),
    ).fetchone()
    return row["coverage_status"] if row else "unknown"


_AVAILABILITY_LABELS = {"unknown": "未知", "available": "全员", "injured": "伤停", "suspended": "停赛", "doubtful": "存疑"}


def _availability_status(conn: sqlite3.Connection, team_id: str) -> str:
    if not team_id:
        return "未知"
    row = conn.execute(
        "SELECT status FROM team_availability_reports WHERE team_id = ? ORDER BY valid_from DESC LIMIT 1",
        (team_id,),
    ).fetchone()
    status = row["status"] if row else "unknown"
    return _AVAILABILITY_LABELS.get(status, "未知")


def _team_detail_status(conn: sqlite3.Connection, team_id: str | None, match_id: str | None = None) -> dict[str, Any]:
    if not team_id:
        return {"status": "unknown", "items": []}
    lineup_status = _lineup_status(conn, team_id, match_id) if match_id else "unavailable"
    tactics_status = _match_tactics_status(conn, team_id, match_id) if match_id else _latest_coverage(conn, "team_tactical_profiles", team_id)
    items = _availability_items(conn, team_id, match_id)
    return {
        "status": _availability_status(conn, team_id),
        "items": items,
        "lineup": lineup_status,
        "tactics": tactics_status,
    }


def _prediction_primary_score(result: dict[str, Any]) -> dict[str, Any] | None:
    score = result.get("primaryScore") or result.get("primaryScoreline")
    if not isinstance(score, dict):
        return None
    home_goals = _int_or_none(score.get("homeGoals"))
    away_goals = _int_or_none(score.get("awayGoals"))
    label = _string_or_none(score.get("label") or score.get("score"))
    if label and (home_goals is None or away_goals is None):
        match = re.match(r"^(\d{1,2})-(\d{1,2})$", label)
        if match:
            home_goals = int(match.group(1))
            away_goals = int(match.group(2))
    if home_goals is None or away_goals is None:
        return None
    label = label or f"{home_goals}-{away_goals}"
    return {
        "label": label,
        "homeGoals": home_goals,
        "awayGoals": away_goals,
        "source": score.get("source"),
    }


def _score_prediction_archive_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "matchId": row["match_id"],
        "predictionResultId": row["prediction_result_id"],
        "inputHash": row["input_hash"],
        "modelVersion": row["model_version"],
        "aiStatus": row["ai_status"],
        "pickType": row["pick_type"],
        "predictedScore": {
            "label": row["predicted_score_label"],
            "homeGoals": row["predicted_home_goals"],
            "awayGoals": row["predicted_away_goals"],
            "source": row["predicted_source"],
        },
        "generatedAt": row["generated_at"],
        "archivedAt": row["archived_at"],
        "predictionSnapshot": json_loads(row["prediction_snapshot"], {}),
    }


def _actual_score_from_match_row(row: sqlite3.Row) -> dict[str, Any] | None:
    home_goals = _int_or_none(row["home_score"])
    away_goals = _int_or_none(row["away_score"])
    if home_goals is None or away_goals is None:
        return None
    return {
        "label": f"{home_goals}-{away_goals}",
        "homeGoals": home_goals,
        "awayGoals": away_goals,
        "status": row["status"],
    }


def _score_prediction_comparison(
    archive: dict[str, Any],
    actual: dict[str, Any],
) -> dict[str, Any]:
    predicted = archive.get("predictedScore") or {}
    predicted_home = int(predicted["homeGoals"])
    predicted_away = int(predicted["awayGoals"])
    actual_home = int(actual["homeGoals"])
    actual_away = int(actual["awayGoals"])
    total_goal_error = abs(predicted_home - actual_home) + abs(predicted_away - actual_away)
    predicted_outcome = _outcome_from_score(predicted_home, predicted_away)
    actual_outcome = _outcome_from_score(actual_home, actual_away)
    exact = predicted_home == actual_home and predicted_away == actual_away
    outcome_matched = predicted_outcome == actual_outcome
    if exact:
        summary = "比分完全命中。"
    elif outcome_matched:
        summary = f"赛果方向命中，比分差 {total_goal_error} 球。"
    else:
        summary = f"赛果方向未命中，比分差 {total_goal_error} 球。"
    return {
        "exactScore": exact,
        "outcomeMatched": outcome_matched,
        "predictedOutcome": predicted_outcome,
        "actualOutcome": actual_outcome,
        "homeGoalError": abs(predicted_home - actual_home),
        "awayGoalError": abs(predicted_away - actual_away),
        "totalGoalError": total_goal_error,
        "goalDifferenceError": abs((predicted_home - predicted_away) - (actual_home - actual_away)),
        "summary": summary,
    }


def _outcome_from_score(home_goals: int, away_goals: int) -> str:
    if home_goals > away_goals:
        return "home"
    if home_goals < away_goals:
        return "away"
    return "draw"


def _team_id(team: dict[str, Any]) -> str:
    value = team.get("code") or team.get("abbreviation") or team.get("name") or team.get("displayName") or "unknown"
    return "team_" + _slug(str(value))


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return slug or "unknown"


def _score(team: Any) -> int | None:
    if not isinstance(team, dict):
        return None
    raw = team.get("score")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _event_health(event: dict[str, Any]) -> str:
    notices = event.get("dataQuality") or []
    if any(item.get("severity") == "error" for item in notices if isinstance(item, dict)):
        return "error"
    if any(item.get("severity") == "warning" for item in notices if isinstance(item, dict)):
        return "limited"
    return "fresh"


def _to_local_time(iso_string: str | None, timezone_name: str) -> str | None:
    if not iso_string:
        return None
    try:
        dt = datetime.fromisoformat(iso_string)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ZoneInfo(timezone_name)).isoformat()
    except (ValueError, KeyError):
        return iso_string


def _string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ── Lineup & Tactical DB helpers ──────────────────────────────────────────


def _lineup_status(conn: sqlite3.Connection, team_id: str, match_id: str | None) -> str:
    """Return lineup status for a team in a match context."""
    if not team_id or not match_id:
        return "暂无"
    row = conn.execute(
        "SELECT lineup_type, confidence FROM team_lineup_snapshots WHERE team_id = ? AND match_id = ? ORDER BY fetched_at DESC LIMIT 1",
        (team_id, match_id),
    ).fetchone()
    if not row:
        return "暂无"
    lineup_type = row["lineup_type"] or ""
    if lineup_type == "unavailable" or not lineup_type:
        return "暂无"
    return "已确认"


def _match_tactics_status(conn: sqlite3.Connection, team_id: str, match_id: str | None) -> str:
    """Return tactics coverage status for a team in a match context."""
    if not team_id or not match_id:
        return _tactics_label(_latest_coverage(conn, "team_tactical_profiles", team_id))
    row = conn.execute(
        "SELECT coverage_status FROM team_tactical_profiles WHERE team_id = ? AND match_id = ? ORDER BY rowid DESC LIMIT 1",
        (team_id, match_id),
    ).fetchone()
    if row and row["coverage_status"]:
        return _tactics_label(row["coverage_status"])
    return _tactics_label(_latest_coverage(conn, "team_tactical_profiles", team_id))


_TACTICS_LABELS = {"complete": "完整", "partial": "部分", "missing": "缺失", "unknown": "未知"}


def _tactics_label(status: str) -> str:
    return _TACTICS_LABELS.get(status, "未知")


def _availability_items(conn: sqlite3.Connection, team_id: str, match_id: str | None) -> list[dict[str, Any]]:
    """Return availability report items (injuries/suspensions) for a team."""
    if not team_id:
        return []
    query = "SELECT * FROM team_availability_reports WHERE team_id = ?"
    params: list[Any] = [team_id]
    if match_id:
        query += " AND (match_id = ? OR match_id IS NULL)"
        params.append(match_id)
    query += " ORDER BY valid_from DESC LIMIT 30"
    rows = conn.execute(query, params).fetchall()
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    return [
        {
            "playerName": row["player_name"],
            "playerId": row["player_id"],
            "status": row["status"],
            "reason": row["reason"],
            "expectedReturn": row["expected_return"],
            "impactRating": row["impact_rating"],
            "source": _source_record_from_row(sources_map.get(row["source_record_id"])),
        }
        for row in rows
    ]


def upsert_lineup_snapshot(
    conn: sqlite3.Connection,
    snapshot: dict[str, Any],
    source_id: str | None = None,
) -> None:
    """Insert or replace a lineup snapshot into team_lineup_snapshots."""
    conn.execute(
        """
        INSERT INTO team_lineup_snapshots(
            id, team_id, match_id, lineup_type, formation, starters, bench, captain,
            source_record_id, confidence, published_at, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            lineup_type = excluded.lineup_type,
            formation = excluded.formation,
            starters = excluded.starters,
            bench = excluded.bench,
            captain = excluded.captain,
            source_record_id = COALESCE(excluded.source_record_id, team_lineup_snapshots.source_record_id),
            confidence = excluded.confidence,
            published_at = COALESCE(excluded.published_at, team_lineup_snapshots.published_at),
            fetched_at = excluded.fetched_at
        """,
        (
            snapshot["id"],
            snapshot["team_id"],
            snapshot["match_id"],
            snapshot.get("lineup_type", "unavailable"),
            snapshot.get("formation"),
            json_dumps(snapshot.get("starters", [])),
            json_dumps(snapshot.get("bench", [])),
            snapshot.get("captain"),
            source_id,
            snapshot.get("confidence", "unknown"),
            snapshot.get("published_at"),
            snapshot.get("fetched_at"),
        ),
    )


def upsert_tactical_profile_for_match(
    conn: sqlite3.Connection,
    profile: dict[str, Any],
    source_id: str | None = None,
) -> None:
    """Insert or replace a match-specific tactical profile."""
    conn.execute(
        """
        INSERT INTO team_tactical_profiles(
            id, team_id, match_id, formation_tendency, style_tags, style_summary,
            source_record_id, coverage_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            formation_tendency = excluded.formation_tendency,
            style_tags = excluded.style_tags,
            style_summary = excluded.style_summary,
            source_record_id = COALESCE(excluded.source_record_id, team_tactical_profiles.source_record_id),
            coverage_status = excluded.coverage_status
        """,
        (
            profile["id"],
            profile["team_id"],
            profile.get("match_id"),
            profile.get("formation_tendency"),
            json_dumps(profile.get("style_tags", [])),
            profile.get("style_summary"),
            source_id,
            profile.get("coverage_status", "unknown"),
        ),
    )


def upsert_availability_report(
    conn: sqlite3.Connection,
    report: dict[str, Any],
    source_id: str | None = None,
) -> None:
    """Insert or replace an availability report (injury/suspension)."""
    conn.execute(
        """
        INSERT INTO team_availability_reports(
            id, team_id, match_id, player_name, player_id, status, reason,
            expected_return, impact_rating, source_record_id, valid_from
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            player_name = excluded.player_name,
            player_id = excluded.player_id,
            status = excluded.status,
            reason = excluded.reason,
            expected_return = excluded.expected_return,
            impact_rating = excluded.impact_rating,
            source_record_id = COALESCE(excluded.source_record_id, team_availability_reports.source_record_id),
            valid_from = excluded.valid_from
        """,
        (
            report["id"],
            report["team_id"],
            report.get("match_id"),
            report.get("player_name"),
            report.get("player_id"),
            report.get("status", "unknown"),
            report.get("reason"),
            report.get("expected_return"),
            report.get("impact_rating", "unknown"),
            source_id,
            report.get("valid_from", now_iso()),
        ),
    )


def get_match_lineups(conn: sqlite3.Connection, match_id: str) -> list[dict[str, Any]]:
    """Return lineup snapshots for a match with player details."""
    rows = conn.execute(
        "SELECT * FROM team_lineup_snapshots WHERE match_id = ? ORDER BY team_id, fetched_at DESC",
        (match_id,),
    ).fetchall()
    latest_rows: list[sqlite3.Row] = []
    seen_teams: set[str] = set()
    for row in rows:
        if row["team_id"] in seen_teams:
            continue
        seen_teams.add(row["team_id"])
        latest_rows.append(row)
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    return [
        {
            "teamId": row["team_id"],
            "lineupType": row["lineup_type"],
            "formation": row["formation"],
            "starters": json_loads(row["starters"], []),
            "bench": json_loads(row["bench"], []),
            "captain": row["captain"],
            "confidence": row["confidence"],
            "publishedAt": row["published_at"],
            "fetchedAt": row["fetched_at"],
            "source": _source_record_from_row(sources_map.get(row["source_record_id"])),
        }
        for row in latest_rows
    ]


def get_match_tactics(conn: sqlite3.Connection, match_id: str) -> list[dict[str, Any]]:
    """Return tactical profiles for a match."""
    rows = conn.execute(
        "SELECT * FROM team_tactical_profiles WHERE match_id = ? ORDER BY team_id",
        (match_id,),
    ).fetchall()
    source_ids = {row["source_record_id"] for row in rows if row["source_record_id"]}
    sources_map = _source_records_map(conn, source_ids)
    return [
        {
            "teamId": row["team_id"],
            "formationTendency": row["formation_tendency"],
            "styleTags": json_loads(row["style_tags"], []),
            "styleSummary": row["style_summary"],
            "coverageStatus": row["coverage_status"],
            "source": _source_record_from_row(sources_map.get(row["source_record_id"])),
        }
        for row in rows
    ]


# ── Squad reference DB helpers ────────────────────────────────────────────


def upsert_team_provider_id(
    conn: sqlite3.Connection,
    team_id: str,
    provider_key: str,
    provider_value: Any,
) -> bool:
    """Attach a provider team ID to an existing World Cup team."""
    if not team_id or provider_value is None:
        return False
    row = conn.execute(
        "SELECT provider_ids FROM world_cup_teams WHERE id = ?",
        (team_id,),
    ).fetchone()
    if not row:
        return False
    provider_ids = json_loads(row["provider_ids"], {})
    if not isinstance(provider_ids, dict):
        provider_ids = {}
    value = str(provider_value)
    if provider_ids.get(provider_key) == value:
        return False
    provider_ids[provider_key] = value
    conn.execute(
        "UPDATE world_cup_teams SET provider_ids = ?, updated_at = ? WHERE id = ?",
        (json_dumps(provider_ids), now_iso(), team_id),
    )
    return True


def upsert_match_provider_id(
    conn: sqlite3.Connection,
    match_id: str,
    provider_key: str,
    provider_value: Any,
) -> bool:
    """Attach a provider match ID to an existing World Cup match."""
    if not match_id or provider_value is None:
        return False
    row = conn.execute(
        "SELECT provider_ids FROM world_cup_matches WHERE id = ?",
        (match_id,),
    ).fetchone()
    if not row:
        return False
    provider_ids = json_loads(row["provider_ids"], {})
    if not isinstance(provider_ids, dict):
        provider_ids = {}
    value = str(provider_value)
    if provider_ids.get(provider_key) == value:
        return False
    provider_ids[provider_key] = value
    conn.execute(
        "UPDATE world_cup_matches SET provider_ids = ?, updated_at = ? WHERE id = ?",
        (json_dumps(provider_ids), now_iso(), match_id),
    )
    return True


def upsert_squad_snapshot(
    conn: sqlite3.Connection,
    snapshot: dict[str, Any],
    source_id: str | None = None,
) -> None:
    """Insert or replace a compact team squad reference snapshot."""
    players = list(snapshot.get("players") or [])
    conn.execute(
        """
        INSERT INTO team_squad_snapshots(
            id, team_id, provider, provider_team_id, provider_team_name,
            players, player_count, source_record_id, fetched_at, expires_at,
            freshness, confidence
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            provider_team_id = excluded.provider_team_id,
            provider_team_name = excluded.provider_team_name,
            players = excluded.players,
            player_count = excluded.player_count,
            source_record_id = COALESCE(excluded.source_record_id, team_squad_snapshots.source_record_id),
            fetched_at = excluded.fetched_at,
            expires_at = excluded.expires_at,
            freshness = excluded.freshness,
            confidence = excluded.confidence
        """,
        (
            snapshot["id"],
            snapshot["team_id"],
            snapshot.get("provider") or "cached_squad",
            _string_or_none(snapshot.get("provider_team_id")),
            _string_or_none(snapshot.get("provider_team_name")),
            json_dumps(players),
            int(snapshot.get("player_count") or len(players)),
            source_id,
            snapshot.get("fetched_at") or now_iso(),
            snapshot.get("expires_at"),
            snapshot.get("freshness") or "fresh",
            snapshot.get("confidence") or "medium",
        ),
    )


def latest_squad_reference(conn: sqlite3.Connection, team_id: str) -> dict[str, Any]:
    """Return a compact squad reference for prediction context.

    This is a player pool, not a projected or confirmed starting XI.
    """
    if not team_id:
        return {"status": "unavailable", "reason": "missing_team"}
    row = conn.execute(
        """
        SELECT *
        FROM team_squad_snapshots
        WHERE team_id = ?
        ORDER BY fetched_at DESC
        LIMIT 1
        """,
        (team_id,),
    ).fetchone()
    if not row:
        return {
            "status": "unavailable",
            "reason": "squad_not_synced",
            "playerCount": 0,
            "corePlayerPool": [],
            "positions": {},
        }
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    status = row["freshness"] or "unknown"
    if row["expires_at"] and row["expires_at"] < now_iso():
        status = "stale"
    players = _compact_squad_players(json_loads(row["players"], []))
    visual_players = _visual_squad_players(json_loads(row["players"], []))
    return {
        "status": status,
        "provider": row["provider"],
        "providerTeamId": row["provider_team_id"],
        "providerTeamName": row["provider_team_name"],
        "playerCount": row["player_count"],
        "corePlayerPool": players,
        "visualPlayerPool": visual_players,
        "positions": _squad_positions(players),
        "fetchedAt": row["fetched_at"],
        "expiresAt": row["expires_at"],
        "confidence": row["confidence"],
        "usageNote": "squadReference is a squad/player pool from the recorded provider, not a projected or confirmed starting XI.",
        "source": _source_record_from_row(source_row),
    }


def _compact_squad_players(players: Any) -> list[dict[str, Any]]:
    if not isinstance(players, list):
        return []
    compact: list[dict[str, Any]] = []
    for player in players:
        if not isinstance(player, dict):
            continue
        name = _string_or_none(player.get("displayName") or player.get("playerName") or player.get("name"))
        if not name:
            continue
        compact.append({
            "playerId": _string_or_none(player.get("playerId")),
            "displayName": name,
            "position": _string_or_none(player.get("position")),
            "number": _int_or_none(player.get("number")),
            "age": _int_or_none(player.get("age")),
        })
    return compact[:30]


def _visual_squad_players(players: Any) -> list[dict[str, Any]]:
    if not isinstance(players, list):
        return []
    visual: list[dict[str, Any]] = []
    for player in players:
        if not isinstance(player, dict):
            continue
        name = _string_or_none(player.get("displayName") or player.get("playerName") or player.get("name"))
        if not name:
            continue
        visual.append({
            "playerId": _string_or_none(player.get("playerId")),
            "displayName": name,
            "position": _string_or_none(player.get("position")),
            "number": _int_or_none(player.get("number")),
            "age": _int_or_none(player.get("age")),
            "club": _string_or_none(player.get("club")),
            "photo": sanitize_url(player.get("photo")),
            "providerUrl": sanitize_url(player.get("providerUrl")),
        })
    return visual[:30]


def _squad_positions(players: list[dict[str, Any]]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for player in players:
        position = str(player.get("position") or "Unknown").strip() or "Unknown"
        grouped.setdefault(position, []).append(str(player.get("displayName") or ""))
    return {key: values[:10] for key, values in sorted(grouped.items())}


# ── Match event / recap cache helpers ─────────────────────────────────────


def upsert_match_event_snapshot(
    conn: sqlite3.Connection,
    snapshot: dict[str, Any],
    source_id: str | None = None,
) -> None:
    """Insert or replace a match event timeline/top-player snapshot."""
    conn.execute(
        """
        INSERT INTO match_event_snapshots(
            id, match_id, provider, provider_match_id, events, top_players,
            player_stats, metadata, source_record_id, fetched_at, freshness,
            confidence
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            provider_match_id = excluded.provider_match_id,
            events = excluded.events,
            top_players = excluded.top_players,
            player_stats = excluded.player_stats,
            metadata = excluded.metadata,
            source_record_id = COALESCE(excluded.source_record_id, match_event_snapshots.source_record_id),
            fetched_at = excluded.fetched_at,
            freshness = excluded.freshness,
            confidence = excluded.confidence
        """,
        (
            snapshot["id"],
            snapshot["match_id"],
            snapshot.get("provider") or "public_html",
            _string_or_none(snapshot.get("provider_match_id")),
            json_dumps(snapshot.get("events", [])),
            json_dumps(snapshot.get("top_players", {})),
            json_dumps(snapshot.get("player_stats", {})),
            json_dumps(snapshot.get("metadata", {})),
            source_id,
            snapshot.get("fetched_at") or now_iso(),
            snapshot.get("freshness") or "fresh",
            snapshot.get("confidence") or "medium",
        ),
    )


def latest_match_event_snapshot(conn: sqlite3.Connection, match_id: str) -> dict[str, Any]:
    if not match_id:
        return {"status": "unavailable", "reason": "missing_match"}
    row = conn.execute(
        """
        SELECT *
        FROM match_event_snapshots
        WHERE match_id = ?
        ORDER BY fetched_at DESC
        LIMIT 1
        """,
        (match_id,),
    ).fetchone()
    if not row:
        return {"status": "unavailable", "reason": "match_events_not_synced", "events": []}
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    events = json_loads(row["events"], [])
    top_players = json_loads(row["top_players"], {})
    metadata = json_loads(row["metadata"], {})
    return {
        "status": row["freshness"] or "unknown",
        "provider": row["provider"],
        "providerMatchId": row["provider_match_id"],
        "events": events,
        "goals": _goal_events(events),
        "topPlayers": top_players,
        "topThreePlayers": _top_three_players(top_players),
        "playerStats": json_loads(row["player_stats"], {}),
        "metadata": metadata,
        "score": _recap_score(metadata, events),
        "fetchedAt": row["fetched_at"],
        "confidence": row["confidence"],
        "source": _source_record_from_row(source_row),
    }


def _goal_events(events: Any) -> list[dict[str, Any]]:
    if not isinstance(events, list):
        return []
    goals = []
    for event in events:
        if not isinstance(event, dict):
            continue
        event_type = str(event.get("type") or "").casefold()
        if "goal" not in event_type:
            continue
        goals.append({
            "eventId": event.get("eventId"),
            "type": event.get("type"),
            "minute": event.get("minute"),
            "addedTime": event.get("addedTime"),
            "timeLabel": event.get("timeLabel"),
            "side": event.get("side"),
            "teamId": event.get("teamId"),
            "player": event.get("player"),
            "assist": event.get("assist"),
            "scoreAfter": event.get("scoreAfter"),
            "detail": event.get("detail"),
        })
    return goals


def _top_three_players(top_players: Any) -> list[dict[str, Any]]:
    if not isinstance(top_players, dict):
        return []
    combined: list[dict[str, Any]] = []
    for side in ("home", "away"):
        for player in top_players.get(side) or []:
            if isinstance(player, dict):
                combined.append({**player, "side": side})
    combined.sort(key=lambda item: float(item.get("rating") or 0), reverse=True)
    return combined[:3]


def _recap_score(metadata: Any, events: Any) -> dict[str, Any] | None:
    if isinstance(metadata, dict):
        score = metadata.get("score")
        if isinstance(score, list) and len(score) >= 2:
            return {
                "home": score[0].get("score") if isinstance(score[0], dict) else None,
                "away": score[1].get("score") if isinstance(score[1], dict) else None,
                "homeName": score[0].get("name") if isinstance(score[0], dict) else None,
                "awayName": score[1].get("name") if isinstance(score[1], dict) else None,
            }
    if isinstance(events, list):
        for event in reversed(events):
            if not isinstance(event, dict):
                continue
            score_after = event.get("scoreAfter")
            if isinstance(score_after, dict):
                return {"home": score_after.get("home"), "away": score_after.get("away")}
    return None
