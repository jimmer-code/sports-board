from __future__ import annotations

import json
import time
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
    upsert_apifootball_player_stats,
    upsert_squad_snapshot,
    upsert_team_provider_id,
    get_apifootball_player_stats,
    latest_squad_reference,
    list_apifootball_fixture_ids,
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
    "apifootball",
    "apifootball_squads",
    "public_squads",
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
            elif scope in {"lineups", "tactics"}:
                result = _sync_espn_lineups_and_tactics(conn, run_id)
            elif scope == "apifootball":
                result = _sync_apifootball_today(conn, run_id)
            elif scope == "apifootball_squads":
                result = _sync_apifootball_squads(conn, run_id)
            elif scope == "public_squads":
                result = _sync_public_squads(conn, run_id)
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
    # Sync injuries separately (still placeholder) and lineups+tactics together (ESPN)
    results.append(sync_world_cup_scope("injuries", force=force))
    results.append(sync_world_cup_scope("lineups", force=force))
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
    if scope in {"apifootball", "apifootball_squads"}:
        return "apifootball"
    if scope == "public_squads":
        return "wikipedia"
    return "availability_provider"


def _find_apifootball_fixture_id(match: dict[str, Any]) -> int | None:
    """Given our match dict, find the corresponding API-Football fixture ID.

    Uses the cached fixture list for a 3-day window (yesterday + today +
    tomorrow). The yesterday slot matters because API-Football indexes
    fixtures by UTC date — a match shown as "today" in Asia/Shanghai may
    fall on the previous UTC day for kickoffs before 08:00 local time.
    """
    from datetime import date, timedelta
    from wc_apifootball import fetch_wc_fixtures_for_dates

    today = date.today()
    dates = [
        (today - timedelta(days=1)).isoformat(),
        today.isoformat(),
        (today + timedelta(days=1)).isoformat(),
    ]
    fixtures, _ = fetch_wc_fixtures_for_dates(dates)

    home = match.get("homeTeam") or {}
    away = match.get("awayTeam") or {}
    home_key = _canonical_team_key(str(home.get("displayName") or ""))
    away_key = _canonical_team_key(str(away.get("displayName") or ""))

    for f in fixtures:
        teams = f.get("teams") or {}
        f_home_name = str((teams.get("home") or {}).get("name") or "")
        f_away_name = str((teams.get("away") or {}).get("name") or "")
        f_home_key = _canonical_team_key(f_home_name)
        f_away_key = _canonical_team_key(f_away_name)

        if (f_home_key == home_key and f_away_key == away_key) or \
           (f_home_key == away_key and f_away_key == home_key):
            fid = (f.get("fixture") or {}).get("id")
            if fid:
                return int(fid)

    return None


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
    # Known aliases: API-Football name → our canonical name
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


def _sync_apifootball_squads(conn, run_id: str) -> dict[str, Any]:
    """Sync API-Football World Cup squad/player-pool references.

    These squads are used as a lightweight pre-match reference for the AI
    prompt. They are not projected or confirmed starting lineups.
    """
    from wc_apifootball import (
        APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS,
        fetch_account_status,
        fetch_wc_fixtures_for_dates,
        fetch_team_squad,
        fetch_team_search,
        fetch_wc_teams,
        normalize_team_squad,
    )
    from wc_database import json_dumps

    fetched_at = datetime.now(timezone.utc).isoformat()
    default_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS)).isoformat()
    api_teams, teams_source = fetch_wc_teams(ttl=APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS)
    if not api_teams:
        api_teams, fixture_source = _apifootball_teams_from_match_fixtures(
            conn,
            fetch_wc_fixtures_for_dates=fetch_wc_fixtures_for_dates,
            ttl=APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS,
        )
        if api_teams:
            teams_source = {
                **fixture_source,
                "source": "apifootball-fixtures",
                "message": "Team IDs derived from World Cup fixture date responses because season teams endpoint was unavailable.",
            }
    payload_hash = None
    if api_teams:
        import hashlib

        payload_hash = "sha256:" + hashlib.sha256(json_dumps(api_teams).encode("utf-8")).hexdigest()

    all_teams = list_teams(conn)
    quota_status, quota_source = fetch_account_status()
    api_teams, search_summary = _augment_apifootball_teams_from_search(
        all_teams,
        api_teams,
        fetch_team_search=fetch_team_search,
        quota_status=quota_status,
    )
    if api_teams and payload_hash is None:
        import hashlib

        payload_hash = "sha256:" + hashlib.sha256(json_dumps(api_teams).encode("utf-8")).hexdigest()

    with transaction(conn):
        source_id = upsert_source_record(
            conn,
            provider="apifootball",
            source="API-Football v3 squads",
            sync_run_id=run_id,
            source_url="https://v3.football.api-sports.io/players/squads",
            retrieval_method="licensed_api",
            sync_cadence="2_months",
            fetched_at=str(teams_source.get("fetchedAt") or fetched_at),
            expires_at=default_expires_at,
            freshness="fresh" if api_teams else teams_source.get("status") or "unavailable",
            confidence="medium" if api_teams else "unknown",
            raw_payload_hash=payload_hash,
            notes="Squad/player-pool reference only; not projected or confirmed starting lineups.",
        )

    if not api_teams:
        return {
            "status": "partial_success",
            "seen": 0,
            "inserted": 0,
            "updated": 0,
            "unchanged": 0,
            "payloadHash": payload_hash,
            "errorCode": "provider_empty",
            "errorMessage": teams_source.get("message") or "API-Football returned no World Cup teams.",
        }

    api_team_lookup = _apifootball_team_lookup(api_teams)
    seen = inserted = updated = unchanged = 0
    missing: list[str] = []
    errors: list[str] = []

    for team in all_teams:
        team_id = str(team.get("id") or "")
        api_team = _match_apifootball_team(team, api_team_lookup)
        if not team_id or not api_team:
            missing.append(str(team.get("displayName") or team_id or "unknown"))
            continue

        provider_team_id = (api_team.get("team") or {}).get("id")
        provider_team_name = (api_team.get("team") or {}).get("name")
        if provider_team_id is None:
            missing.append(str(team.get("displayName") or team_id))
            continue

        seen += 1
        with transaction(conn):
            if upsert_team_provider_id(conn, team_id, "apiFootball", provider_team_id):
                updated += 1

        existing_reference = latest_squad_reference(conn, team_id)
        if (
            existing_reference.get("status") == "fresh"
            and str(existing_reference.get("providerTeamId") or "") == str(provider_team_id)
            and int(existing_reference.get("playerCount") or 0) > 0
        ):
            unchanged += 1
            continue

        squad, squad_source = fetch_team_squad(int(provider_team_id), ttl=APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS)
        if not squad:
            errors.append(f"{provider_team_name or provider_team_id}: {squad_source.get('message') or 'squad unavailable'}")
            continue
        _pause_after_live_apifootball_request(squad_source)

        snapshot_fetched_at = str(squad_source.get("fetchedAt") or fetched_at)
        snapshot = normalize_team_squad(
            squad,
            team_id=team_id,
            fetched_at=snapshot_fetched_at,
            expires_at=_expires_at_from(snapshot_fetched_at, APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS),
        )
        if not snapshot:
            errors.append(f"{provider_team_name or provider_team_id}: empty squad")
            continue
        with transaction(conn):
            upsert_squad_snapshot(conn, snapshot, source_id=source_id)
        inserted += 1

    return {
        "status": "success" if inserted else "partial_success",
        "seen": seen,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "payloadHash": payload_hash,
        "missingTeams": missing[:20],
        "searchSummary": search_summary,
        "quota": _quota_summary(quota_status, quota_source),
        "errorMessage": "; ".join(errors[:10]) if errors else None,
    }


def _sync_public_squads(conn, run_id: str) -> dict[str, Any]:
    from wc_public_squads import sync_public_squad_references

    missing_teams = [
        team for team in list_teams(conn)
        if latest_squad_reference(conn, str(team.get("id") or "")).get("status") == "unavailable"
    ]
    return sync_public_squad_references(conn, missing_teams, run_id=run_id)


def _apifootball_team_lookup(api_teams: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for item in api_teams:
        if not isinstance(item, dict):
            continue
        team = item.get("team") or {}
        for name in (team.get("name"), team.get("code"), team.get("country")):
            key = _canonical_team_key(str(name or ""))
            if key and key not in lookup:
                lookup[key] = item
    return lookup


def _augment_apifootball_teams_from_search(
    teams: list[dict[str, Any]],
    api_teams: list[dict[str, Any]],
    *,
    fetch_team_search,
    quota_status: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    merged = list(api_teams)
    lookup = _apifootball_team_lookup(merged)
    budget = _team_search_budget(quota_status)
    searched = found = skipped = 0
    errors: list[str] = []

    for team in teams:
        if budget <= 0:
            break
        if _match_apifootball_team(team, lookup):
            skipped += 1
            continue
        provider_ids = team.get("providerIds") or {}
        if provider_ids.get("apiFootball"):
            item = {
                "team": {
                    "id": provider_ids.get("apiFootball"),
                    "name": team.get("displayName"),
                    "code": team.get("countryCode"),
                    "country": team.get("displayName"),
                },
            }
            merged.append(item)
            lookup = _apifootball_team_lookup(merged)
            skipped += 1
            continue
        candidate = None
        source: dict[str, Any] = {}
        for query in _team_search_queries(team):
            if budget <= 0:
                break
            candidates, source = fetch_team_search(query)
            _pause_after_live_apifootball_request(source)
            searched += 1
            budget -= 1
            candidate = _best_apifootball_team_candidate(team, candidates)
            if candidate:
                break
        if candidate:
            merged.append(candidate)
            lookup = _apifootball_team_lookup(merged)
            found += 1
        elif source.get("message"):
            errors.append(f"{team.get('displayName')}: {source.get('message')}")

    return merged, {
        "searched": searched,
        "found": found,
        "skipped": skipped,
        "remainingSearchBudget": budget,
        "errors": errors[:10],
        "quotaBefore": quota_status.get("requests") if isinstance(quota_status, dict) else None,
    }


def _team_search_budget(quota_status: dict[str, Any]) -> int:
    requests = quota_status.get("requests") if isinstance(quota_status, dict) else {}
    try:
        current = int(requests.get("current"))
        limit = int(requests.get("limit_day"))
    except (TypeError, ValueError, AttributeError):
        return 0
    remaining = max(0, limit - current)
    # Each new team normally costs one team search + one squad request. Keep a
    # small reserve so the run does not intentionally pin the key at zero.
    return max(0, (remaining - 4) // 2)


def _team_search_queries(team: dict[str, Any]) -> list[str]:
    names = [
        team.get("displayName"),
        team.get("shortName"),
        *(team.get("aliases") or []),
        team.get("countryCode"),
    ]
    key = _canonical_team_key(str(team.get("displayName") or ""))
    if key == "cape verde":
        names = ["Cape Verde", "Cabo Verde", *names]
    elif key == "congo dr":
        names = ["Congo DR", "DR Congo", "Congo", *names]
    elif key == "cote d'ivoire":
        names = ["Ivory Coast", "Cote d'Ivoire", *names]
    result: list[str] = []
    seen: set[str] = set()
    for name in names:
        value = str(name or "").strip()
        if not value or value.casefold() in seen:
            continue
        seen.add(value.casefold())
        result.append(value)
    return result


def _best_apifootball_team_candidate(team: dict[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
    expected_code = str(team.get("countryCode") or "").upper()
    expected_names = {
        _canonical_team_key(str(item or ""))
        for item in [
            team.get("displayName"),
            team.get("shortName"),
            *(team.get("aliases") or []),
        ]
        if item
    }
    best: tuple[int, dict[str, Any]] | None = None
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        info = candidate.get("team") or {}
        if not info.get("national"):
            continue
        name_key = _canonical_team_key(str(info.get("name") or ""))
        country_key = _canonical_team_key(str(info.get("country") or "").replace("-", " "))
        code = str(info.get("code") or "").upper()
        score = 0
        if expected_code and code == expected_code:
            score += 10
        if name_key in expected_names:
            score += 8
        if country_key in expected_names:
            score += 5
        if not any(suffix in name_key for suffix in (" u17", " u20", " u21", " u23", " w")):
            score += 2
        if score and (best is None or score > best[0]):
            best = (score, candidate)
    return best[1] if best else None


def _quota_summary(quota_status: dict[str, Any], quota_source: dict[str, Any]) -> dict[str, Any]:
    requests = quota_status.get("requests") if isinstance(quota_status, dict) else None
    return {
        "status": quota_source.get("status"),
        "requests": requests,
        "credentialCount": quota_source.get("credentialCount"),
        "failures": quota_source.get("failures") or [],
    }


def _apifootball_teams_from_match_fixtures(conn, *, fetch_wc_fixtures_for_dates, ttl: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dates = _apifootball_fixture_dates_for_matches(list_matches(conn))
    today = datetime.now(timezone.utc).date()
    current_window = {
        (today - timedelta(days=1)).isoformat(),
        today.isoformat(),
        (today + timedelta(days=1)).isoformat(),
    }
    dates = [item for item in dates if item in current_window]
    if not dates:
        return [], {"status": "empty", "message": "No World Cup match dates are stored."}
    fixtures, source = fetch_wc_fixtures_for_dates(dates, ttl=ttl)
    teams_by_id: dict[str, dict[str, Any]] = {}
    for fixture in fixtures:
        teams = fixture.get("teams") if isinstance(fixture, dict) else None
        if not isinstance(teams, dict):
            continue
        for side in ("home", "away"):
            team = teams.get(side) or {}
            team_id = team.get("id")
            name = team.get("name")
            if team_id is None or not name:
                continue
            teams_by_id[str(team_id)] = {
                "team": {
                    "id": team_id,
                    "name": name,
                    "code": team.get("code"),
                    "country": name,
                    "logo": team.get("logo"),
                },
            }
    return list(teams_by_id.values()), source


def _apifootball_fixture_dates_for_matches(matches: list[dict[str, Any]]) -> list[str]:
    dates: set[str] = set()
    for match in matches:
        raw = str(match.get("startTime") or "")
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        for offset in (-1, 0, 1):
            dates.add((dt + timedelta(days=offset)).date().isoformat())
    return sorted(dates)


def _match_apifootball_team(team: dict[str, Any], lookup: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    names = [
        team.get("displayName"),
        team.get("shortName"),
        team.get("countryCode"),
        *(team.get("aliases") or []),
    ]
    for name in names:
        key = _canonical_team_key(str(name or ""))
        if key in lookup:
            return lookup[key]
    return None


def _expires_at_from(fetched_at: str, ttl_seconds: int) -> str:
    try:
        base = datetime.fromisoformat(fetched_at)
    except (TypeError, ValueError):
        base = datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (base + timedelta(seconds=ttl_seconds)).isoformat()


def _pause_after_live_apifootball_request(source: dict[str, Any]) -> None:
    if source.get("source") == "apifootball":
        time.sleep(8.0)


def _sync_apifootball_today(conn, run_id: str) -> dict[str, Any]:
    """Sync World Cup match data from API-Football for the active window.

    Fetches fixtures via the date endpoint (bypassing season restriction)
    for yesterday + today + tomorrow, then fetches detail + player stats
    for each WC fixture found. The yesterday slot covers matches that
    already kicked off (post-match data is the richest), and matches that
    fall on the previous UTC day for early-morning Asia kickoffs.
    Stores lineups and player stats in the database.
    """
    from datetime import date, timedelta
    from wc_apifootball import (
        fetch_wc_fixtures_for_dates,
        fetch_fixture_detail,
        fetch_player_stats,
        normalize_fixture_lineups,
        normalize_player_stats,
    )

    today = date.today()
    dates = [
        (today - timedelta(days=1)).isoformat(),
        today.isoformat(),
        (today + timedelta(days=1)).isoformat(),
    ]

    fetched_at = datetime.now(timezone.utc).isoformat()

    with transaction(conn):
        upsert_source_record(
            conn,
            provider="apifootball",
            source="API-Football v3",
            sync_run_id=run_id,
            retrieval_method="licensed_api",
            sync_cadence="daily",
            fetched_at=fetched_at,
            freshness="fresh",
            confidence="high",
            raw_payload_hash=None,
            notes=f"WC fixtures for {dates[0]} and {dates[1]}",
        )

    fixtures, fixtures_source = fetch_wc_fixtures_for_dates(dates)
    if not fixtures:
        return {
            "status": "partial_success",
            "seen": 0, "inserted": 0, "updated": 0, "unchanged": 0,
            "errorCode": "no_fixtures",
            "errorMessage": f"No WC fixtures found for {dates[0]} or {dates[1]}",
        }

    seen_fixtures = 0
    inserted_lineups = 0
    inserted_stats = 0
    errors: list[str] = []

    # Load our teams/matches for ID mapping
    our_teams: dict[str, str] = {}  # canonical_name → our_team_id
    for team in list_teams(conn):
        tid = str(team.get("id") or "")
        names = [
            str(team.get("displayName") or ""),
            str(team.get("shortName") or ""),
        ]
        aliases = team.get("aliases") or []
        if isinstance(aliases, list):
            names.extend(str(a) for a in aliases)
        for name in names:
            key = _canonical_team_key(name)
            if key:
                our_teams[key] = tid

    our_matches = list_matches(conn)
    team_matches: dict[tuple[str, str], str] = {}  # (home_key, away_key) → match_id
    for m in our_matches:
        ht = _canonical_team_key(str((m.get("homeTeam") or {}).get("displayName") or ""))
        at = _canonical_team_key(str((m.get("awayTeam") or {}).get("displayName") or ""))
        if ht and at:
            team_matches[(ht, at)] = str(m.get("id") or "")
            team_matches[(at, ht)] = str(m.get("id") or "")  # reversed

    for fixture in fixtures:
        fixture_id = (fixture.get("fixture") or {}).get("id")
        if not fixture_id:
            continue

        teams = fixture.get("teams") or {}
        home_name = str((teams.get("home") or {}).get("name") or "").strip()
        away_name = str((teams.get("away") or {}).get("name") or "").strip()
        home_key = _canonical_team_key(home_name)
        away_key = _canonical_team_key(away_name)

        # Find our match ID by team name matching
        match_id = team_matches.get((home_key, away_key))
        if not match_id:
            continue

        home_team_id = our_teams.get(home_key, "")
        away_team_id = our_teams.get(away_key, "")
        if not home_team_id or not away_team_id:
            continue

        # Fetch full fixture detail (lineups + events + stats)
        detail, detail_source = fetch_fixture_detail(fixture_id)
        seen_fixtures += 1

        if detail:
            # Store lineups
            lineups = normalize_fixture_lineups(
                detail, match_id, home_team_id, away_team_id,
                fetched_at=fetched_at,
            )
            for lineup in lineups:
                if lineup.get("lineup_type") != "unavailable":
                    with transaction(conn):
                        upsert_lineup_snapshot(conn, lineup)
                    inserted_lineups += 1

        # Fetch player stats
        player_stats, stats_source = fetch_player_stats(fixture_id)
        if player_stats:
            normalized = normalize_player_stats(player_stats)
            for s in normalized:
                s["fixtureApiId"] = fixture_id  # attach fixture ID for DB key
            with transaction(conn):
                count = upsert_apifootball_player_stats(conn, normalized, fetched_at)
            inserted_stats += count

    return {
        "status": "success" if inserted_lineups or inserted_stats else "partial_success",
        "seen": seen_fixtures,
        "inserted": inserted_lineups + inserted_stats,
        "updated": 0,
        "unchanged": 0,
        "errorMessage": "; ".join(errors) if errors else None,
        "fixtureIds": [str((f.get("fixture") or {}).get("id")) for f in fixtures if (f.get("fixture") or {}).get("id")],
    }
