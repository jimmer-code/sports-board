from __future__ import annotations

import json
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from cache_maintenance import prune_cache_dir

CACHE_DIR = Path(__file__).resolve().parent / "cache"
APIFOOTBALL_CACHE_PREFIX = "wc_apifootball"
APIFOOTBALL_CACHE_TTL_SECONDS = 24 * 60 * 60  # 1 day
APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS = 2 * 30 * 24 * 60 * 60  # 2 months
APIFOOTBALL_BASE_URL = "https://v3.football.api-sports.io"

# Track which key index to try first (rotates on rate-limit)
_key_rotate_index = 0
_key_rotate_lock = __import__("threading").Lock()


def _apifootball_keys() -> list[str]:
    """Read API-Football keys from environment, same pattern as The Odds API.

    Reads APIFOOTBALL_KEY (single key) and APIFOOTBALL_KEYS (comma/space/
    semicolon-separated). Deduplicates and returns all non-empty keys.
    """
    keys: list[str] = []
    for value in (os.environ.get("APIFOOTBALL_KEY"), os.environ.get("APIFOOTBALL_KEYS")):
        for item in _split_secret_list(value):
            if item and item not in keys:
                keys.append(item)
    return keys


def _split_secret_list(value: str | None) -> list[str]:
    if not value:
        return []
    items: list[str] = []
    for raw_item in re.split(r"[\s,;]+", value):
        item = _strip_wrapping_quotes(raw_item)
        if item:
            items.append(item)
    return items


def _strip_wrapping_quotes(value: Any) -> str:
    text = str(value or "").strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        text = text[1:-1].strip()
    return text


def _cache_key(*parts: str) -> str:
    safe = ["".join(ch if ch.isalnum() else "_" for ch in p) for p in parts if p]
    return f"{APIFOOTBALL_CACHE_PREFIX}_{'_'.join(safe)}.json"


def _read_cache(cache_key: str) -> dict[str, Any] | None:
    path = CACHE_DIR / cache_key
    try:
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_cache(cache_key: str, data: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / cache_key
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    prune_cache_dir(CACHE_DIR)


def _cache_age_seconds(cached: dict[str, Any]) -> float:
    fetched_at = cached.get("fetchedAt")
    if not fetched_at:
        return float("inf")
    try:
        dt = datetime.fromisoformat(fetched_at)
        return (datetime.now(timezone.utc) - dt).total_seconds()
    except (ValueError, TypeError):
        return float("inf")


# ── API client with key rotation ─────────────────────────────────────────


def _api_get(path: str, params: dict[str, str] | None = None) -> Any:
    """Make an API-Football request with automatic key rotation.

    Tries each configured API key in sequence. When a key hits a rate limit
    (HTTP 429 or error body with rateLimit message), the next key is tried.
    Raises RuntimeError only when ALL keys are exhausted.
    """
    global _key_rotate_index

    keys = _apifootball_keys()
    if not keys:
        raise RuntimeError("No API-Football key configured (set APIFOOTBALL_KEY or APIFOOTBALL_KEYS)")

    key_failures: list[dict[str, Any]] = []
    url = f"{APIFOOTBALL_BASE_URL}{path}"

    for attempt in range(len(keys)):
        idx = (_key_rotate_index + attempt) % len(keys)
        api_key = keys[idx]

        try:
            resp = httpx.get(
                url,
                params=params or {},
                headers={
                    "x-apisports-key": api_key,
                    "Accept": "application/json",
                },
                timeout=15.0,
            )

            if resp.status_code == 429:
                key_failures.append({"keyIndex": idx, "reason": "http_429_rate_limited"})
                # Rotate to next key
                with _key_rotate_lock:
                    _key_rotate_index = (idx + 1) % len(keys)
                continue

            if resp.status_code >= 400:
                raise RuntimeError(f"API-Football HTTP {resp.status_code}: {resp.text[:200]}")

            payload = resp.json()
            errors = payload.get("errors")

            # Check for rate-limit in JSON body (API-Football returns 200 with error object)
            if isinstance(errors, dict) and len(errors) > 0:
                error_msg = str(list(errors.values())[0] if len(errors) == 1 else errors)
                if "rate" in error_msg.lower() or "limit" in error_msg.lower():
                    key_failures.append({"keyIndex": idx, "reason": "api_rate_limited", "message": error_msg})
                    with _key_rotate_lock:
                        _key_rotate_index = (idx + 1) % len(keys)
                    continue
                raise RuntimeError(f"API-Football API error: {errors}")

            # Success — promote this key as the next first-try key
            with _key_rotate_lock:
                _key_rotate_index = idx
            return payload.get("response", [])

        except (httpx.HTTPError, json.JSONDecodeError, OSError) as exc:
            key_failures.append({"keyIndex": idx, "reason": str(exc)[:100]})
            continue
        except RuntimeError:
            raise  # Re-raise non-rate-limit errors immediately

    raise RuntimeError(
        f"All {len(keys)} API-Football key(s) exhausted. Failures: {key_failures}"
    )


# ── Generic cache-then-fetch ──────────────────────────────────────────────


def _get_cached_or_fetch(
    cache_key: str,
    fetch_fn,
    ttl: int = APIFOOTBALL_CACHE_TTL_SECONDS,
) -> tuple[Any, dict[str, Any]]:
    """Generic cache-then-fetch with stale fallback."""
    cached = _read_cache(cache_key)
    if cached and _cache_age_seconds(cached) <= ttl:
        data = cached.get("data")
        return data, {
            "source": "apifootball-cache",
            "status": "ok",
            "fetchedAt": cached.get("fetchedAt"),
            "credentialCount": len(_apifootball_keys()),
        }

    fetched_at = datetime.now(timezone.utc).isoformat()
    credential_count = len(_apifootball_keys())
    try:
        data = fetch_fn()
        _write_cache(cache_key, {
            "data": data,
            "status": "ok",
            "fetchedAt": fetched_at,
        })
        return data, {
            "source": "apifootball",
            "status": "ok",
            "fetchedAt": fetched_at,
            "credentialCount": credential_count,
        }
    except RuntimeError as exc:
        if cached:
            return cached.get("data"), {
                "source": "apifootball-cache",
                "status": "stale",
                "message": str(exc),
                "fetchedAt": cached.get("fetchedAt"),
                "credentialCount": credential_count,
            }
        raise


# ── Public API ───────────────────────────────────────────────────────────


def fetch_wc_fixtures_for_dates(
    dates: list[str],
    *,
    ttl: int = APIFOOTBALL_CACHE_TTL_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch World Cup fixtures for the given dates (YYYY-MM-DD)."""
    all_fixtures: list[dict[str, Any]] = []
    fetched_at = datetime.now(timezone.utc).isoformat()

    for d in dates:
        cache_key = _cache_key("fixtures_date", d)

        def _fetch(date=d):
            fixtures = _api_get("/fixtures", {"date": date})
            return [f for f in fixtures if f.get("league", {}).get("id") == 1]

        try:
            fixtures, source = _get_cached_or_fetch(cache_key, _fetch, ttl)
            if isinstance(fixtures, list):
                all_fixtures.extend(fixtures)
        except RuntimeError as exc:
            return all_fixtures, {
                "source": "apifootball",
                "status": "error",
                "message": str(exc),
                "fetchedAt": fetched_at,
            }

    return all_fixtures, {
        "source": "apifootball",
        "status": "ok" if all_fixtures else "empty",
        "message": f"Found {len(all_fixtures)} WC fixtures across {len(dates)} dates",
        "fetchedAt": fetched_at,
    }


def fetch_fixture_detail(
    fixture_id: int,
    *,
    ttl: int = APIFOOTBALL_CACHE_TTL_SECONDS,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Fetch full fixture detail including lineups, events, statistics."""
    cache_key = _cache_key("fixture_detail", str(fixture_id))

    def _fetch():
        data = _api_get("/fixtures", {"id": str(fixture_id)})
        return data[0] if data else None

    try:
        return _get_cached_or_fetch(cache_key, _fetch, ttl)
    except RuntimeError as exc:
        return None, {"source": "apifootball", "status": "error", "message": str(exc)}


def fetch_wc_teams(
    *,
    league_id: int = 1,
    season: int = 2026,
    ttl: int = APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch World Cup teams from API-Football for provider ID mapping."""
    cache_key = _cache_key("teams", str(league_id), str(season))

    def _fetch():
        return _api_get("/teams", {"league": str(league_id), "season": str(season)})

    try:
        teams, source = _get_cached_or_fetch(cache_key, _fetch, ttl)
        return teams if isinstance(teams, list) else [], source
    except RuntimeError as exc:
        return [], {"source": "apifootball", "status": "error", "message": str(exc)}


def fetch_account_status() -> tuple[dict[str, Any], dict[str, Any]]:
    """Fetch API-Football account status and aggregate daily usage for all keys."""
    keys = _apifootball_keys()
    if not keys:
        return {}, {
            "source": "apifootball",
            "status": "error",
            "message": "No API-Football key configured (set APIFOOTBALL_KEY or APIFOOTBALL_KEYS)",
            "credentialCount": 0,
        }

    statuses: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    url = f"{APIFOOTBALL_BASE_URL}/status"
    for idx, api_key in enumerate(keys):
        try:
            resp = httpx.get(
                url,
                headers={
                    "x-apisports-key": api_key,
                    "Accept": "application/json",
                },
                timeout=15.0,
            )
            if resp.status_code >= 400:
                failures.append({"keyIndex": idx, "reason": f"http_{resp.status_code}"})
                continue
            payload = resp.json()
            errors = payload.get("errors")
            if isinstance(errors, dict) and errors:
                failures.append({"keyIndex": idx, "reason": _summarize_api_errors(errors)})
                continue
            data = payload.get("response")
            if isinstance(data, dict):
                statuses.append({"keyIndex": idx, **data})
        except (httpx.HTTPError, json.JSONDecodeError, OSError) as exc:
            failures.append({"keyIndex": idx, "reason": str(exc)[:100]})

    if not statuses:
        return {}, {
            "source": "apifootball",
            "status": "error",
            "message": f"All {len(keys)} API-Football status checks failed.",
            "credentialCount": len(keys),
            "failures": failures,
        }

    status = _aggregate_account_status(statuses)
    return status, {
        "source": "apifootball",
        "status": "ok" if not failures else "partial_success",
        "credentialCount": len(keys),
        "failures": failures,
    }


def _aggregate_account_status(statuses: list[dict[str, Any]]) -> dict[str, Any]:
    first = dict(statuses[0])
    accounts: list[dict[str, Any]] = []
    current_total = 0
    limit_total = 0
    current_known = limit_known = False
    for status in statuses:
        requests = status.get("requests") if isinstance(status, dict) else {}
        if not isinstance(requests, dict):
            requests = {}
        current = _safe_int(requests.get("current"))
        limit = _safe_int(requests.get("limit_day"))
        if current is not None:
            current_total += current
            current_known = True
        if limit is not None:
            limit_total += limit
            limit_known = True
        accounts.append({
            "keyIndex": status.get("keyIndex"),
            "requests": {
                "current": current,
                "limit_day": limit,
                "remaining_day": max(0, limit - current) if current is not None and limit is not None else None,
            },
        })

    if current_known and limit_known:
        first["requests"] = {
            "current": current_total,
            "limit_day": limit_total,
            "remaining_day": max(0, limit_total - current_total),
        }
    first["credentialCount"] = len(statuses)
    first["accounts"] = accounts
    return first


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _summarize_api_errors(errors: dict[str, Any]) -> str:
    messages = []
    for key, value in errors.items():
        if value:
            messages.append(f"{key}: {value}")
        else:
            messages.append(str(key))
    return "; ".join(messages)[:200] if messages else "api_error"


def fetch_team_search(
    query: str,
    *,
    ttl: int = APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Search API-Football teams by country/name for national team IDs."""
    query = str(query or "").strip()
    if not query:
        return [], {"source": "apifootball", "status": "empty", "message": "empty query"}
    cache_key = _cache_key("team_search", query)

    def _fetch():
        return _api_get("/teams", {"search": query})

    try:
        teams, source = _get_cached_or_fetch(cache_key, _fetch, ttl)
        return teams if isinstance(teams, list) else [], source
    except RuntimeError as exc:
        return [], {"source": "apifootball", "status": "error", "message": str(exc)}


def fetch_player_stats(
    fixture_id: int,
    *,
    ttl: int = APIFOOTBALL_CACHE_TTL_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch per-player statistics for a fixture."""
    cache_key = _cache_key("player_stats", str(fixture_id))

    def _fetch():
        return _api_get("/fixtures/players", {"fixture": str(fixture_id)})

    try:
        stats, source = _get_cached_or_fetch(cache_key, _fetch, ttl)
        return stats if isinstance(stats, list) else [], source
    except RuntimeError as exc:
        return [], {"source": "apifootball", "status": "error", "message": str(exc)}


def fetch_team_squad(
    team_id: int,
    *,
    ttl: int = APIFOOTBALL_SQUAD_CACHE_TTL_SECONDS,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Fetch full team squad (26 players)."""
    cache_key = _cache_key("squad", str(team_id))

    def _fetch():
        data = _api_get("/players/squads", {"team": str(team_id)})
        return data[0] if data else None

    try:
        return _get_cached_or_fetch(cache_key, _fetch, ttl)
    except RuntimeError as exc:
        return None, {"source": "apifootball", "status": "error", "message": str(exc)}


# ── Normalization ────────────────────────────────────────────────────────


def normalize_fixture_lineups(
    fixture: dict[str, Any],
    match_id: str,
    home_team_id: str,
    away_team_id: str,
    *,
    fetched_at: str | None = None,
) -> list[dict[str, Any]]:
    """Convert API-Football fixture lineups to DB-ready lineup snapshots."""
    lineups = fixture.get("lineups") or []
    if not isinstance(lineups, list):
        return []

    fetched_at = fetched_at or datetime.now(timezone.utc).isoformat()
    teams_data = fixture.get("teams") or {}
    results: list[dict[str, Any]] = []

    api_home_id = str((teams_data.get("home") or {}).get("id") or "")
    api_away_id = str((teams_data.get("away") or {}).get("id") or "")

    for lu in lineups:
        if not isinstance(lu, dict):
            continue
        lu_team_id = str((lu.get("team") or {}).get("id") or "")
        team_id = home_team_id if lu_team_id == api_home_id else away_team_id
        if not team_id:
            continue

        formation = lu.get("formation")
        start_xi = lu.get("startXI") or []
        substitutes = lu.get("substitutes") or []

        starters = [
            {
                "playerId": str((p.get("player") or {}).get("id") or ""),
                "displayName": str((p.get("player") or {}).get("name") or ""),
                "jersey": str((p.get("player") or {}).get("number") or ""),
                "position": str((p.get("player") or {}).get("pos") or ""),
                "grid": p.get("player", {}).get("grid"),
            }
            for p in start_xi if isinstance(p, dict)
        ]
        bench = [
            {
                "playerId": str((p.get("player") or {}).get("id") or ""),
                "displayName": str((p.get("player") or {}).get("name") or ""),
                "jersey": str((p.get("player") or {}).get("number") or ""),
                "position": str((p.get("player") or {}).get("pos") or ""),
            }
            for p in substitutes if isinstance(p, dict)
        ]

        captain_name = None
        for p in start_xi:
            if isinstance(p, dict) and p.get("captain"):
                captain_name = (p.get("player") or {}).get("name")
                break

        has_lineup = len(starters) > 0
        lineup_type = "confirmed" if has_lineup else "unavailable"
        confidence = "high" if has_lineup and formation else ("low" if has_lineup else "unknown")

        snapshot_id = f"apifootball_lineup_{match_id}_{team_id}"
        results.append({
            "id": snapshot_id,
            "team_id": team_id,
            "match_id": match_id,
            "lineup_type": lineup_type,
            "formation": formation,
            "starters": starters,
            "bench": bench,
            "captain": captain_name,
            "source_record_id": None,
            "confidence": confidence,
            "published_at": fetched_at,
            "fetched_at": fetched_at,
        })

    return results


def normalize_player_stats(
    player_stats: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Flatten API-Football player stats into a list of player-stat dicts."""
    results: list[dict[str, Any]] = []
    for team_data in player_stats:
        if not isinstance(team_data, dict):
            continue
        team_info = team_data.get("team") or {}
        team_id = str(team_info.get("id") or "")
        team_name = str(team_info.get("name") or "")
        for player in team_data.get("players") or []:
            if not isinstance(player, dict):
                continue
            player_info = player.get("player") or {}
            stats_list = player.get("statistics") or []
            stats = stats_list[0] if stats_list else {}
            games = stats.get("games") or {}

            results.append({
                "teamId": team_id,
                "teamName": team_name,
                "playerId": str(player_info.get("id") or ""),
                "playerName": str(player_info.get("name") or ""),
                "position": str(games.get("position") or ""),
                "number": games.get("number"),
                "minutes": games.get("minutes"),
                "rating": games.get("rating"),
                "captain": games.get("captain", False),
                "substitute": games.get("substitute", False),
                "stats": {
                    "shots": _clean_stats(stats.get("shots")),
                    "goals": _clean_stats(stats.get("goals")),
                    "passes": _clean_stats(stats.get("passes")),
                    "tackles": _clean_stats(stats.get("tackles")),
                    "duels": _clean_stats(stats.get("duels")),
                    "dribbles": _clean_stats(stats.get("dribbles")),
                    "fouls": _clean_stats(stats.get("fouls")),
                    "cards": _clean_stats(stats.get("cards")),
                    "penalty": _clean_stats(stats.get("penalty")),
                },
            })
    return results


def normalize_team_squad(
    squad: dict[str, Any],
    *,
    team_id: str,
    fetched_at: str,
    expires_at: str,
) -> dict[str, Any] | None:
    """Normalize API-Football /players/squads response for DB storage."""
    if not isinstance(squad, dict):
        return None
    team_info = squad.get("team") or {}
    provider_team_id = team_info.get("id")
    players = []
    for raw_player in squad.get("players") or []:
        if not isinstance(raw_player, dict):
            continue
        player_id = raw_player.get("id")
        name = str(raw_player.get("name") or "").strip()
        if not name:
            continue
        players.append({
            "playerId": str(player_id or ""),
            "displayName": name,
            "age": raw_player.get("age"),
            "number": raw_player.get("number"),
            "position": str(raw_player.get("position") or "").strip(),
            "photo": raw_player.get("photo"),
        })
    if not players:
        return None
    return {
        "id": f"apifootball_squad_{team_id}",
        "team_id": team_id,
        "provider": "apifootball",
        "provider_team_id": str(provider_team_id or ""),
        "provider_team_name": str(team_info.get("name") or ""),
        "players": players,
        "player_count": len(players),
        "fetched_at": fetched_at,
        "expires_at": expires_at,
        "freshness": "fresh",
        "confidence": "medium",
    }


def _clean_stats(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Remove None values from a stats dict."""
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if v is not None}


# ── Detail-card normalizers (consumed by /apifootball endpoint) ─────────

# The five team-comparison metrics shown in the post-match card.
# Each entry is (api_field_label, response_key). We use this fixed list
# rather than echoing every stat the API returns so the UI stays focused.
_TEAM_STAT_FIELDS: list[tuple[str, str]] = [
    ("Ball Possession", "possession"),
    ("Passes %", "passAccuracy"),
    ("Total Shots", "totalShots"),
    ("Shots on Goal", "shotsOnGoal"),
    ("expected_goals", "expectedGoals"),
]


def normalize_team_statistics(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-team comparison stats (possession/passes/shots/xG).

    Returns one entry per team with raw API string values preserved
    (e.g. "65%" for possession). Empty list if the fixture has no
    statistics block — typically true before kickoff.
    """
    teams_stats = fixture.get("statistics") or []
    if not isinstance(teams_stats, list):
        return []

    results: list[dict[str, Any]] = []
    for team_block in teams_stats:
        if not isinstance(team_block, dict):
            continue
        team_info = team_block.get("team") or {}
        stat_list = team_block.get("statistics") or []
        by_type = {
            str(s.get("type") or ""): s.get("value")
            for s in stat_list if isinstance(s, dict)
        }
        entry: dict[str, Any] = {
            "teamId": team_info.get("id"),
            "teamName": team_info.get("name") or "",
            "teamLogo": team_info.get("logo") or "",
        }
        for api_label, response_key in _TEAM_STAT_FIELDS:
            value = by_type.get(api_label)
            entry[response_key] = value if value is not None else None
        results.append(entry)
    return results


# Event types we surface in the timeline. API-Football also emits "subst"
# and "Var" but those add noise without much storyline value.
_TIMELINE_EVENT_TYPES = {"Goal", "Card"}


def normalize_events(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract a compact goal/card timeline from a fixture's events.

    Filters out substitutions and VAR rulings, keeps Goal + Card events
    in chronological order. Each entry has minute, type, detail, team,
    player, and (for goals) assist.
    """
    events = fixture.get("events") or []
    if not isinstance(events, list):
        return []

    timeline: list[dict[str, Any]] = []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        ev_type = str(ev.get("type") or "")
        if ev_type not in _TIMELINE_EVENT_TYPES:
            continue
        time_info = ev.get("time") or {}
        elapsed = time_info.get("elapsed")
        extra = time_info.get("extra")
        team_info = ev.get("team") or {}
        player_info = ev.get("player") or {}
        assist_info = ev.get("assist") or {}
        timeline.append({
            "minute": elapsed if isinstance(elapsed, int) else None,
            "extra": extra if isinstance(extra, int) else None,
            "type": ev_type,
            "detail": str(ev.get("detail") or ""),
            "teamId": team_info.get("id"),
            "teamName": team_info.get("name") or "",
            "playerId": player_info.get("id"),
            "playerName": player_info.get("name") or "",
            "assistId": assist_info.get("id"),
            "assistName": assist_info.get("name") or "",
        })
    # Sort by (minute, extra) ascending; None minutes sink to the end.
    timeline.sort(key=lambda e: (
        e.get("minute") if e.get("minute") is not None else 999,
        e.get("extra") or 0,
    ))
    return timeline


def normalize_starting_lineups(fixture: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract starting lineups for the pre-match preview card.

    Returns one entry per team with formation + startXI + bench. Player
    photo URLs are not in the API lineup payload; the frontend builds
    them from player IDs via the api-sports CDN pattern.
    """
    lineups = fixture.get("lineups") or []
    if not isinstance(lineups, list):
        return []

    results: list[dict[str, Any]] = []
    for lu in lineups:
        if not isinstance(lu, dict):
            continue
        team_info = lu.get("team") or {}
        coach_info = lu.get("coach") or {}
        start_xi = lu.get("startXI") or []
        substitutes = lu.get("substitutes") or []

        results.append({
            "teamId": team_info.get("id"),
            "teamName": team_info.get("name") or "",
            "teamLogo": team_info.get("logo") or "",
            "formation": lu.get("formation"),
            "coach": coach_info.get("name") or "",
            "startXI": [_normalize_lineup_player(p) for p in start_xi if isinstance(p, dict)],
            "substitutes": [_normalize_lineup_player(p) for p in substitutes if isinstance(p, dict)],
        })
    return results


def _normalize_lineup_player(entry: dict[str, Any]) -> dict[str, Any]:
    player = entry.get("player") or {}
    return {
        "playerId": player.get("id"),
        "playerName": player.get("name") or "",
        "number": player.get("number"),
        "position": player.get("pos") or "",
        "grid": player.get("grid"),
    }
