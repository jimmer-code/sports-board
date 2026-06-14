from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from wc_database import (
    finish_sync_run,
    get_connection,
    initialize_database,
    list_sync_runs,
    list_matches,
    list_teams,
    now_iso,
    start_sync_run,
    transaction,
    upsert_polymarket_events,
    upsert_polymarket_price_snapshots,
    upsert_schedule_events,
    upsert_source_record,
    upsert_lineup_snapshot,
    upsert_tactical_profile_for_match,
    latest_squad_reference,
)


ALLOWED_SCOPES = {
    "teams",
    "schedule",
    "bookmaker_odds",
    "polymarket_events",
    "polymarket_prices",
    "rankings",
    "injuries",
    "lineups",
    "tactics",
    "public_squads",
    "fotmob_public",
    "all_safe",
}
POLYMARKET_EVENTS_REFRESH_TTL_SECONDS = 60 * 60

_polymarket_refresh_lock = threading.Lock()
_polymarket_refresh_inflight = False


def sync_world_cup_scope(scope: str = "all_safe", *, force: bool = False, timezone_name: str = "Asia/Shanghai") -> dict[str, Any]:
    scope = (scope or "all_safe").strip()
    if scope not in ALLOWED_SCOPES:
        return {
            "status": "failed",
            "error": {"code": "invalid_scope", "message": f"Unsupported World Cup sync scope: {scope}", "retryable": False},
        }

    initialize_database()
    with get_connection() as conn:
        running = conn.execute(
            "SELECT id FROM sync_runs WHERE scope = ? AND status = 'running' ORDER BY started_at DESC LIMIT 1",
            (scope,),
        ).fetchone()
        if running and not force:
            return {"status": "running", "syncRunId": running["id"], "scope": scope, "alreadyRunning": True}

        provider = _provider_for_scope(scope)
        with transaction(conn):
            run_id = start_sync_run(conn, provider, scope)

        try:
            if scope in {"teams", "schedule", "bookmaker_odds", "all_safe"}:
                result = _sync_schedule_and_odds(conn, run_id, timezone_name=timezone_name)
            elif scope == "polymarket_events":
                result = _sync_polymarket_events(conn, run_id)
            elif scope == "polymarket_prices":
                result = _sync_polymarket_prices(conn, run_id)
            elif scope in {"lineups", "tactics"}:
                result = _sync_espn_lineups_and_tactics(conn, run_id)
            elif scope == "public_squads":
                result = _sync_public_squads(conn, run_id)
            elif scope == "fotmob_public":
                result = _sync_fotmob_public(conn, run_id)
            elif scope in {"rankings", "injuries"}:
                result = _sync_availability_placeholder(conn, run_id, scope)
            else:
                result = {"seen": 0, "inserted": 0, "updated": 0, "unchanged": 0, "payloadHash": None}
            with transaction(conn):
                finish_sync_run(
                    conn,
                    run_id,
                    "success" if result.get("seen", 0) or result.get("status") == "success" else result.get("status", "partial_success"),
                    error_code=result.get("errorCode"),
                    error_message=result.get("errorMessage"),
                    records_seen=int(result.get("seen", 0)),
                    records_inserted=int(result.get("inserted", 0)),
                    records_updated=int(result.get("updated", 0)),
                    records_unchanged=int(result.get("unchanged", 0)),
                    request_count=int(result.get("requestCount", 0)),
                    payload_hashes=[result["payloadHash"]] if result.get("payloadHash") else [],
                )
            return {"status": "success", "syncRunId": run_id, "scope": scope, "result": result}
        except Exception as exc:
            with transaction(conn):
                finish_sync_run(
                    conn,
                    run_id,
                    "failed",
                    error_code="provider_error",
                    error_message=str(exc),
                )
            return {
                "status": "failed",
                "syncRunId": run_id,
                "scope": scope,
                "error": {"code": "provider_error", "message": str(exc), "retryable": True},
            }


def record_schedule_response(schedule: dict[str, Any]) -> dict[str, Any] | None:
    events = [event for event in schedule.get("events") or [] if isinstance(event, dict) and event.get("sport") == "wc"]
    if not events:
        return None
    initialize_database()
    with get_connection() as conn:
        with transaction(conn):
            run_id = start_sync_run(conn, "espn", "schedule")
            result = upsert_schedule_events(
                conn,
                events,
                source=(schedule.get("sources") or {}).get("wc") or (schedule.get("sources") or {}).get("espn-api") or {},
                sync_run_id=run_id,
                timezone_name=schedule.get("timezone") or "Asia/Shanghai",
            )
            finish_sync_run(
                conn,
                run_id,
                "success" if result.get("seen") else "partial_success",
                records_seen=result.get("seen", 0),
                records_inserted=result.get("inserted", 0),
                records_updated=result.get("updated", 0),
                records_unchanged=result.get("unchanged", 0),
                payload_hashes=[result.get("payloadHash")] if result.get("payloadHash") else [],
            )
        return result


def run_daily_availability_sync(*, force: bool = False) -> dict[str, Any]:
    results = []
    # Sync injuries separately (still placeholder) and lineups/timeline data from public pages.
    results.append(sync_world_cup_scope("injuries", force=force))
    results.append(sync_world_cup_scope("fotmob_public", force=force))
    results.append(sync_world_cup_scope("polymarket_events", force=force))
    return {"status": "success", "ranAt": now_iso(), "results": results}


def maybe_refresh_polymarket_events_async(
    *,
    ttl_seconds: int = POLYMARKET_EVENTS_REFRESH_TTL_SECONDS,
    force: bool = False,
) -> dict[str, Any]:
    """Kick off a low-frequency Polymarket refresh without blocking the page.

    Polymarket opens derivative markets shortly before each match day. A deploy
    or schedule refresh can otherwise leave the DB stuck on yesterday's mapped
    markets until an operator manually calls the sync endpoint.
    """
    initialize_database()
    with get_connection() as conn:
        if not force and not _sync_scope_is_stale(
            conn,
            provider="polymarket_gamma",
            scope="polymarket_events",
            ttl_seconds=ttl_seconds,
        ):
            return {"status": "skipped", "reason": "fresh", "scope": "polymarket_events"}

    global _polymarket_refresh_inflight
    with _polymarket_refresh_lock:
        if _polymarket_refresh_inflight and not force:
            return {"status": "skipped", "reason": "already_running", "scope": "polymarket_events"}
        _polymarket_refresh_inflight = True

    thread = threading.Thread(
        target=_run_polymarket_events_refresh,
        kwargs={"force": force},
        name="polymarket-events-refresh",
        daemon=True,
    )
    thread.start()
    return {"status": "scheduled", "scope": "polymarket_events"}


def _run_polymarket_events_refresh(*, force: bool) -> None:
    global _polymarket_refresh_inflight
    try:
        sync_world_cup_scope("polymarket_events", force=force)
    except Exception as exc:
        print(f"[wc-sync] background Polymarket refresh failed: {exc}", flush=True)
    finally:
        with _polymarket_refresh_lock:
            _polymarket_refresh_inflight = False


def _sync_scope_is_stale(
    conn,
    *,
    provider: str,
    scope: str,
    ttl_seconds: int,
) -> bool:
    row = conn.execute(
        """
        SELECT finished_at
        FROM sync_runs
        WHERE provider = ?
          AND scope = ?
          AND status = 'success'
        ORDER BY finished_at DESC
        LIMIT 1
        """,
        (provider, scope),
    ).fetchone()
    if not row or not row["finished_at"]:
        return True
    try:
        finished_at = datetime.fromisoformat(str(row["finished_at"]).replace("Z", "+00:00"))
    except ValueError:
        return True
    return datetime.now(timezone.utc) - finished_at.astimezone(timezone.utc) >= timedelta(seconds=ttl_seconds)


def recent_sync_runs(limit: int = 20, provider: str | None = None, scope: str | None = None) -> list[dict[str, Any]]:
    initialize_database()
    with get_connection() as conn:
        return list_sync_runs(conn, provider=provider, scope=scope, limit=limit)


def _sync_schedule_and_odds(conn, run_id: str, *, timezone_name: str) -> dict[str, Any]:
    from sports_sources import fetch_schedule

    schedule = fetch_schedule(days=7, timezone_name=timezone_name, sports=["wc"])
    source = (schedule.get("sources") or {}).get("wc") or {"source": "espn-api", "status": "error", "message": schedule.get("message")}
    events = [event for event in schedule.get("events") or [] if event.get("sport") == "wc"]
    with transaction(conn):
        result = upsert_schedule_events(conn, events, source=source, sync_run_id=run_id, timezone_name=timezone_name)
    if not events:
        result.update({
            "status": "failed" if schedule.get("error") else "partial_success",
            "errorCode": "provider_unavailable" if schedule.get("error") else "provider_empty",
            "errorMessage": schedule.get("message") or source.get("message") or "World Cup provider returned no events for the sync window.",
        })
    return result


def _sync_availability_placeholder(conn, run_id: str, scope: str) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    with transaction(conn):
        upsert_source_record(
            conn,
            provider="availability_provider",
            source="Configured availability provider",
            sync_run_id=run_id,
            retrieval_method="licensed_api",
            sync_cadence="daily",
            fetched_at=fetched_at,
            freshness="unavailable",
            confidence="unknown",
            raw_payload_hash=None,
            notes=f"No compliant {scope} provider is configured.",
        )
    return {
        "status": "partial_success",
        "seen": 0,
        "inserted": 0,
        "updated": 0,
        "unchanged": 0,
        "errorCode": "provider_not_configured",
        "errorMessage": f"No compliant {scope} provider is configured.",
    }


def _sync_espn_lineups_and_tactics(conn, run_id: str) -> dict[str, Any]:
    """Sync lineups and tactical data from ESPN event summaries.

    Fetches the ESPN /summary endpoint for each World Cup match within a
    relevant date window, caches the results, and persists lineup snapshots
    and tactical profiles to the database.
    """
    from wc_espn_detail import fetch_event_summary, normalize_lineups, normalize_tactics

    matches = list_matches(conn)
    if not matches:
        return {
            "status": "partial_success",
            "seen": 0, "inserted": 0, "updated": 0, "unchanged": 0,
            "errorCode": "no_matches",
            "errorMessage": "No World Cup matches found in database.",
        }

    fetched_at = datetime.now(timezone.utc).isoformat()
    seen = 0
    inserted = 0
    updated = 0
    unchanged = 0
    errors: list[str] = []

    with transaction(conn):
        upsert_source_record(
            conn,
            provider="espn",
            source="ESPN event summary API",
            sync_run_id=run_id,
            retrieval_method="public_api",
            sync_cadence="daily",
            fetched_at=fetched_at,
            freshness="fresh",
            confidence="high",
            raw_payload_hash=None,
            notes="World Cup lineups and formations from ESPN site API.",
        )

    for match in matches:
        match_id = str(match.get("id") or "")
        if not match_id:
            continue
        # Strip sport prefix (e.g. "wc-760415" → "760415") for ESPN API
        espn_event_id = match_id.split("-", 1)[1] if "-" in match_id else match_id

        home_team = match.get("homeTeam") or {}
        away_team = match.get("awayTeam") or {}
        home_team_id = str(home_team.get("id") or "")
        away_team_id = str(away_team.get("id") or "")
        if not home_team_id or not away_team_id:
            continue

        summary, source_info = fetch_event_summary(espn_event_id)
        seen += 1

        if summary is None:
            errors.append(f"event {match_id}: {source_info.get('message', 'fetch failed')}")
            continue

        # Extract and store lineups
        lineups = normalize_lineups(
            summary, match_id, home_team_id, away_team_id,
            fetched_at=fetched_at,
        )
        for lineup in lineups:
            with transaction(conn):
                upsert_lineup_snapshot(conn, lineup)
            if lineup.get("lineup_type") != "unavailable":
                inserted += 1
            else:
                unchanged += 1

        # Extract and store tactics
        tactics_list = normalize_tactics(
            summary, match_id, home_team_id, away_team_id,
        )
        for tactics in tactics_list:
            with transaction(conn):
                upsert_tactical_profile_for_match(conn, tactics)
            if tactics.get("coverage_status") == "complete":
                inserted += 1
            elif tactics.get("coverage_status") == "partial":
                updated += 1
            else:
                unchanged += 1

    return {
        "status": "success" if inserted or updated else "partial_success",
        "seen": seen,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "errorMessage": "; ".join(errors) if errors else None,
    }

def _sync_polymarket_events(conn, run_id: str) -> dict[str, Any]:
    from wc_polymarket import fetch_world_cup_events, normalize_gamma_events, fetch_event_by_slug

    raw_events = fetch_world_cup_events()
    # Also fetch -more-markets derivative events for every discovered base event.
    # Pagination may drop them, but they contain spread/total goals markets.
    from wc_polymarket import _base_match_slug_from_event_slug
    fetched_slugs = {str(e.get("slug") or "") for e in raw_events}
    extra_events: list[dict[str, Any]] = []
    for event in list(raw_events):
        slug = str(event.get("slug") or "")
        base = _base_match_slug_from_event_slug(slug)
        if not base:
            continue
        for suffix in ("-more-markets",):
            deriv_slug = base + suffix
            if deriv_slug not in fetched_slugs:
                try:
                    deriv = fetch_event_by_slug(deriv_slug)
                    if deriv:
                        extra_events.append(deriv)
                        fetched_slugs.add(deriv_slug)
                except Exception:
                    pass
    raw_events.extend(extra_events)
    normalized_events = normalize_gamma_events(raw_events)
    payload_hash = None
    if raw_events:
        from wc_database import json_dumps

        import hashlib

        payload_hash = "sha256:" + hashlib.sha256(json_dumps(raw_events).encode("utf-8")).hexdigest()
    with transaction(conn):
        source_id = upsert_source_record(
            conn,
            provider="polymarket_gamma",
            source="Polymarket Gamma API",
            sync_run_id=run_id,
            source_url="https://gamma-api.polymarket.com/events",
            retrieval_method="official_api",
            sync_cadence="hours",
            freshness="fresh",
            confidence="high",
            raw_payload_hash=payload_hash,
            notes="Official public Gamma events discovery for World Cup-related markets.",
        )
        result = upsert_polymarket_events(
            conn,
            normalized_events,
            source_record_id=source_id,
            teams=list_teams(conn),
            matches=list_matches(conn),
        )
    result.update({
        "status": "success",
        "payloadHash": payload_hash,
        "message": "No active World Cup-related Polymarket events were returned by the official Gamma API." if not normalized_events else None,
    })
    return result


def _sync_polymarket_prices(conn, run_id: str) -> dict[str, Any]:
    from wc_database import json_dumps
    from wc_polymarket import token_snapshots_for_market

    rows = conn.execute(
        """
        SELECT id, clob_token_ids, outcomes
        FROM polymarket_markets
        WHERE active = 1 AND closed = 0
        ORDER BY COALESCE(liquidity, 0) DESC, last_update DESC
        LIMIT 6
        """
    ).fetchall()
    all_snapshots = []
    for row in rows:
        market = {
            "id": row["id"],
            "clobTokenIds": json.loads(row["clob_token_ids"] or "[]"),
            "outcomes": json.loads(row["outcomes"] or "[]"),
        }
        all_snapshots.extend(token_snapshots_for_market(market, max_tokens=2))
    payload_hash = None
    if all_snapshots:
        import hashlib

        payload_hash = "sha256:" + hashlib.sha256(json_dumps(all_snapshots).encode("utf-8")).hexdigest()
    with transaction(conn):
        source_id = upsert_source_record(
            conn,
            provider="polymarket_clob",
            source="Polymarket CLOB public read endpoints",
            sync_run_id=run_id,
            source_url="https://clob.polymarket.com",
            retrieval_method="official_api",
            sync_cadence="hours",
            freshness="fresh" if all_snapshots else "unavailable",
            confidence="high" if all_snapshots else "unknown",
            raw_payload_hash=payload_hash,
            notes="Official public CLOB price, midpoint, spread, and price-history endpoints.",
        )
        result = upsert_polymarket_price_snapshots(conn, all_snapshots, source_record_id=source_id)
    result.update({
        "status": "success",
        "payloadHash": payload_hash,
        "message": "No active stored Polymarket markets had CLOB tokens to refresh." if not all_snapshots else None,
    })
    return result


def _provider_for_scope(scope: str) -> str:
    if scope in {"teams", "schedule", "all_safe"}:
        return "espn"
    if scope == "polymarket_events":
        return "polymarket_gamma"
    if scope == "polymarket_prices":
        return "polymarket_clob"
    if scope == "public_squads":
        return "wikipedia"
    if scope == "fotmob_public":
        return "fotmob"
    return "availability_provider"


def _canonical_team_key(name: str) -> str:
    """Normalize a team name for cross-provider matching.

    Handles known aliases, accent differences, and common variations.
    """
    import unicodedata

    if not name or not name.strip():
        return ""
    key = name.strip()
    # Strip accents (e.g. Türkiye → Turkiye, Curaçao → Curacao, Côte → Cote)
    key = "".join(
        ch for ch in unicodedata.normalize("NFKD", key)
        if not unicodedata.combining(ch)
    )
    key = key.lower()
    # Known aliases from historical football data providers → our canonical name
    KNOWN_ALIASES: dict[str, str] = {
        "usa": "united states",
        "u.s.a.": "united states",
        "united states": "united states",
        "england": "england",
        "uk": "england",
        "cote d'ivoire": "cote d'ivoire",
        "ivory coast": "cote d'ivoire",
        "côte d'ivoire": "cote d'ivoire",
        "bosnia & herzegovina": "bosnia and herzegovina",
        "bosnia-herzegovina": "bosnia and herzegovina",
        "bosnia and herzegovina": "bosnia and herzegovina",
        "korea republic": "south korea",
        "south korea": "south korea",
        "korea dpr": "north korea",
        "ir iran": "iran",
        "czech republic": "czechia",
        "czech-republic": "czechia",
        "dr congo": "congo dr",
        "d r congo": "congo dr",
        "congo dr": "congo dr",
        "congo d.r.": "congo dr",
        "cabo verde": "cape verde",
        "cape verde": "cape verde",
        "saudi arabia": "saudi arabia",
        "saudi-arabia": "saudi arabia",
        "new zealand": "new zealand",
        "new-zealand": "new zealand",
        "turkey": "turkiye",
        "turkiye": "turkiye",
        "türkiye": "turkiye",
    }
    return KNOWN_ALIASES.get(key, key)


def _sync_public_squads(conn, run_id: str) -> dict[str, Any]:
    from wc_public_squads import sync_public_squad_references

    missing_teams = [
        team for team in list_teams(conn)
        if latest_squad_reference(conn, str(team.get("id") or "")).get("status") == "unavailable"
    ]
    return sync_public_squad_references(conn, missing_teams, run_id=run_id)


def _sync_fotmob_public(conn, run_id: str) -> dict[str, Any]:
    from wc_fotmob import sync_fotmob_public_cache

    return sync_fotmob_public_cache(conn, run_id=run_id)
