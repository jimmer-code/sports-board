from __future__ import annotations

import json
from datetime import datetime, timezone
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
    "all_safe",
}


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
            elif scope in {"rankings", "injuries", "lineups", "tactics"}:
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
    for scope in ("injuries", "lineups", "tactics"):
        results.append(sync_world_cup_scope(scope, force=force))
    return {"status": "success", "ranAt": now_iso(), "results": results}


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


def _sync_polymarket_events(conn, run_id: str) -> dict[str, Any]:
    from wc_polymarket import fetch_world_cup_events, normalize_gamma_events

    raw_events = fetch_world_cup_events()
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
    return "availability_provider"
