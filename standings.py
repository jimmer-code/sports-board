from __future__ import annotations

import copy
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

import cache_store
from sports_sources import HTTP_TIMEOUT, USER_AGENT, _get_json


ESPN_NBA_STANDINGS_URL = "https://site.web.api.espn.com/apis/v2/sports/basketball/nba/standings"
STANDINGS_CACHE_VERSION = "standings_v1"
STANDINGS_TTL = 600
SUPPORTED_SPORTS = ("nba",)
CONFERENCE_LABELS = {"east": "东部", "west": "西部"}
CONFERENCE_ORDER = ("east", "west")
STREAK_PATTERN = re.compile(r"^([WL])\s*(\d+)$")


class StandingsError(Exception):
    """ESPN standings could not be fetched or contained no usable data."""


def get_standings(sport: str = "nba") -> dict[str, Any]:
    sport = str(sport or "").strip().lower()
    if sport not in SUPPORTED_SPORTS:
        raise ValueError("sport must be nba")

    primary_year, fallback_year = _season_years(datetime.now(timezone.utc))
    candidates = _season_candidates(primary_year, fallback_year)

    for year in candidates:
        cached = _cache_get(_season_cache_key(year))
        if cached:
            age = cache_store.age_seconds(cached)
            if age <= float(cached.get("ttl", STANDINGS_TTL)):
                response = _strip_cache_fields(cached)
                return _with_cache_meta(response, "fresh", age)

    last_error: StandingsError | None = None
    for year in candidates:
        try:
            valid, response = _fetch_season(year)
        except StandingsError as exc:
            last_error = exc
            continue
        if not valid:
            continue
        fetched_at = response.get("fetchedAt")
        _cache_set(_season_cache_key(year), response, fetched_at or "")
        _cache_set(_season_choice_key(), {"year": year}, fetched_at or "")
        return _with_cache_meta(response, "miss", 0.0)

    if last_error is not None:
        raise last_error
    raise StandingsError("ESPN returned no NBA standings data for the current season")


def _season_years(now: datetime) -> tuple[int, int]:
    """ESPN season year is the calendar year the season ends in (2026-27 -> 2027)."""
    primary = now.year + 1 if now.month >= 7 else now.year
    return primary, primary - 1


def _season_candidates(primary_year: int, fallback_year: int) -> list[int]:
    candidates = [primary_year, fallback_year]
    choice = _cache_get(_season_choice_key())
    if choice and cache_store.age_seconds(choice) <= STANDINGS_TTL:
        resolved = _int_or_none(choice.get("year"))
        if resolved is not None and resolved not in candidates:
            candidates.insert(0, resolved)
    return candidates


def _fetch_season(year: int) -> tuple[bool, dict[str, Any]]:
    url = f"{ESPN_NBA_STANDINGS_URL}?season={year}&seasontype=2"
    try:
        with _http_client() as client:
            raw = _get_json(client, url)
    except httpx.HTTPError as exc:
        raise StandingsError(f"upstream ESPN standings request failed for season {year}: {exc}") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise StandingsError(f"failed to parse ESPN standings for season {year}: {exc}") from exc

    conferences = _parse_conferences(raw)
    if not conferences or not _has_games(conferences):
        return False, {}
    return True, _build_response(raw, conferences, year)


def _parse_conferences(raw: dict[str, Any]) -> list[dict[str, Any]]:
    conferences: list[dict[str, Any]] = []
    children = raw.get("children") if isinstance(raw, dict) else None
    for child in children or []:
        if not isinstance(child, dict):
            continue
        abbreviation = str(child.get("abbreviation") or "").strip()
        key = abbreviation.lower()
        if key not in CONFERENCE_LABELS:
            continue
        standings = child.get("standings") or {}
        entries = standings.get("entries") or []
        teams = [_parse_team(entry) for entry in entries if isinstance(entry, dict)]
        teams = [team for team in teams if team.get("name") or team.get("abbreviation")]
        _rank_teams(teams)
        conferences.append({
            "name": CONFERENCE_LABELS[key],
            "englishName": child.get("name") or abbreviation,
            "abbreviation": abbreviation,
            "teams": teams,
        })
    order = {key: index for index, key in enumerate(CONFERENCE_ORDER)}
    conferences.sort(key=lambda conference: order.get(str(conference["abbreviation"]).lower(), 9))
    return conferences


def _parse_team(entry: dict[str, Any]) -> dict[str, Any]:
    team = entry.get("team") or {}
    stats = {
        str(stat.get("name")): stat
        for stat in entry.get("stats") or []
        if isinstance(stat, dict) and stat.get("name")
    }
    win_percent = _float_stat(stats, "winPercent")
    seed = _int_stat(stats, "playoffSeed")
    return {
        "rank": seed,
        "seed": seed,
        "name": team.get("displayName") or team.get("name"),
        "shortName": team.get("shortDisplayName") or team.get("name"),
        "abbreviation": team.get("abbreviation"),
        "logo": _team_logo(team),
        "wins": _int_stat(stats, "wins"),
        "losses": _int_stat(stats, "losses"),
        "winPercent": round(win_percent, 3) if win_percent is not None else None,
        "winPercentText": _percent_text(win_percent),
        "gamesBehind": _display_stat(stats, "gamesBehind"),
        "lastTen": _display_stat(stats, "Last Ten Games"),
        "streak": _display_stat(stats, "streak"),
        "streakText": _streak_text(_display_stat(stats, "streak")),
        "pointsFor": _round_stat(stats, "avgPointsFor"),
        "pointsAgainst": _round_stat(stats, "avgPointsAgainst"),
        "differential": _display_stat(stats, "differential"),
        "differentialValue": _round_stat(stats, "differential"),
        "home": _display_stat(stats, "Home"),
        "away": _display_stat(stats, "Road"),
        "conferenceRecord": _display_stat(stats, "vs. Conf."),
        "divisionRecord": _display_stat(stats, "vs. Div."),
        "clinch": _display_stat(stats, "clinch"),
    }


def _rank_teams(teams: list[dict[str, Any]]) -> None:
    teams.sort(key=_team_sort_key)
    for index, team in enumerate(teams, start=1):
        if team.get("rank") is None:
            team["rank"] = index


def _team_sort_key(team: dict[str, Any]) -> tuple[int, float, float, int]:
    seed = team.get("seed")
    win_percent = team.get("winPercent") or 0.0
    wins = team.get("wins") or 0
    if seed is not None:
        return (0, float(seed), -float(win_percent), -int(wins))
    return (1, 0.0, -float(win_percent), -int(wins))


def _has_games(conferences: list[dict[str, Any]]) -> bool:
    return any(
        (team.get("wins") or 0) + (team.get("losses") or 0) > 0
        for conference in conferences
        for team in conference.get("teams") or []
    )


def _build_response(raw: dict[str, Any], conferences: list[dict[str, Any]], requested_year: int) -> dict[str, Any]:
    season = raw.get("season") if isinstance(raw, dict) else None
    season = season if isinstance(season, dict) else {}
    season_year = _int_or_none(season.get("year")) or requested_year
    display_name = str(season.get("displayName") or _season_display_name(season_year))
    return {
        "sport": "nba",
        "source": "espn-standings",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "season": {
            "year": season_year,
            "displayName": display_name,
            "label": f"{display_name} 常规赛",
        },
        "conferences": conferences,
    }


def _season_display_name(season_year: int) -> str:
    return f"{season_year - 1}-{str(season_year)[-2:]}"


def _stat(stats: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    value = stats.get(name)
    return value if isinstance(value, dict) else {}


def _display_stat(stats: dict[str, dict[str, Any]], name: str) -> str | None:
    display_value = _stat(stats, name).get("displayValue")
    if display_value is None:
        return None
    text = str(display_value).strip()
    return text or None


def _int_stat(stats: dict[str, dict[str, Any]], name: str) -> int | None:
    return _int_or_none(_stat(stats, name).get("value"))


def _float_stat(stats: dict[str, dict[str, Any]], name: str) -> float | None:
    value = _stat(stats, name).get("value")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _round_stat(stats: dict[str, dict[str, Any]], name: str) -> float | None:
    value = _float_stat(stats, name)
    return round(value, 1) if value is not None else None


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _percent_text(win_percent: float | None) -> str | None:
    if win_percent is None:
        return None
    text = f"{win_percent * 100:.1f}"
    if text.endswith(".0"):
        text = text[:-2]
    return f"{text}%"


def _streak_text(streak: str | None) -> str | None:
    if not streak:
        return None
    match = STREAK_PATTERN.match(streak.strip().upper())
    if not match:
        return None
    count = int(match.group(2))
    return f"{count}连胜" if match.group(1) == "W" else f"{count}连败"


def _team_logo(team: dict[str, Any]) -> str | None:
    logo = team.get("logo")
    if logo:
        return str(logo)
    logos = team.get("logos") or []
    if logos:
        first = logos[0]
        if isinstance(first, dict) and first.get("href"):
            return str(first["href"])
    return None


# ---------------------------------------------------------------- HTTP client


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT})


# ---------------------------------------------------------------- File cache


def _season_cache_key(year: int) -> str:
    return f"{STANDINGS_CACHE_VERSION}:nba:season:{year}"


def _season_choice_key() -> str:
    return f"{STANDINGS_CACHE_VERSION}:nba:resolved-season"


def _cache_path(key: str):
    return cache_store.cache_path("standings", key)


def _cache_get(key: str) -> dict[str, Any] | None:
    return cache_store.read(_cache_path(key))


def _cache_set(key: str, data: dict[str, Any], fetched_at: str) -> None:
    payload = dict(data)
    payload["createdAt"] = time.time()
    payload["ttl"] = STANDINGS_TTL
    payload["fetchedAt"] = fetched_at or payload.get("fetchedAt")
    cache_store.write(_cache_path(key), payload)


def _strip_cache_fields(payload: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(payload)
    for field in ("createdAt", "ttl"):
        result.pop(field, None)
    return result


def _with_cache_meta(data: dict[str, Any], status: str, age: float) -> dict[str, Any]:
    result = copy.deepcopy(data)
    rounded_age = round(max(age, 0.0), 3)
    result["cacheStatus"] = status
    result["cacheAge"] = rounded_age
    return result
