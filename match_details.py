from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

import cache_store
from sports_sources import HTTP_TIMEOUT, USER_AGENT, _get_json, _normalize_status


ESPN_NBA_SUMMARY_URL = "https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
ESPN_CORE_TENNIS_BASE = "https://sports.core.api.espn.com/v2/sports/tennis"
MATCH_DETAIL_CACHE_VERSION = "match_detail_v1"
DETAIL_TTL = {
    "live": 20,
    "final": 21600,
    "upcoming": 600,
}
SUPPORTED_SPORTS = ("nba", "tennis", "f1")
TENNIS_LEAGUES = ("atp", "wta")
INCH_TO_CM = 2.54
LB_TO_KG = 0.45359237
TENNIS_HAND_LABELS = {"R": "右手", "L": "左手"}
NBA_TEAM_STAT_ORDER = (
    ("FG", "FG"),
    ("FG%", "FG%"),
    ("3PT", "3PT"),
    ("3P%", "3P%"),
    ("FT", "FT"),
    ("FT%", "FT%"),
    ("REB", "REB"),
    ("AST", "AST"),
    ("TO", "TO"),
    ("STL", "STL"),
    ("BLK", "BLK"),
    ("PTS", "PTS"),
)
NBA_PLAYER_STAT_FIELDS = {
    "min": "MIN",
    "pts": "PTS",
    "fg": "FG",
    "threePt": "3PT",
    "ft": "FT",
    "reb": "REB",
    "ast": "AST",
    "to": "TO",
    "stl": "STL",
    "blk": "BLK",
    "oreb": "OREB",
    "dreb": "DREB",
    "pf": "PF",
    "plusMinus": "+/-",
}
NBA_LEADER_CATEGORIES = (
    ("points", "得分"),
    ("rebounds", "篮板"),
    ("assists", "助攻"),
    ("steals", "抢断"),
    ("blocks", "盖帽"),
)


class MatchDetailError(Exception):
    """Upstream ESPN data could not be fetched or parsed."""


def get_match_detail(*, sport: str, event_id: str, league: str = "atp") -> dict[str, Any]:
    sport, event_id, league, tournament_id, competition_id = _validate_request(sport, event_id, league)
    if sport == "f1":
        return _delegate_f1_detail(event_id)
    cache_key = _cache_key(sport, event_id, league)
    cached = _cache_get(cache_key)
    if cached:
        age = cache_store.age_seconds(cached)
        if age <= float(cached.get("ttl", 0)):
            return {
                "sport": cached.get("sport", sport),
                "id": cached.get("id", event_id),
                "source": cached.get("source", "espn"),
                "fetchedAt": cached.get("fetchedAt"),
                "status": cached.get("status"),
                "data": cached.get("data") or {},
                "cacheStatus": "fresh",
                "cacheAge": round(max(age, 0.0), 3),
            }

    try:
        if sport == "nba":
            data, status, source = _fetch_nba_detail(event_id)
        else:
            data, status, source = _fetch_tennis_detail(tournament_id or "", competition_id or "", league)
    except MatchDetailError:
        raise
    except httpx.HTTPError as exc:
        raise MatchDetailError(f"upstream ESPN request failed for {event_id}: {exc}") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise MatchDetailError(f"failed to parse ESPN data for {event_id}: {exc}") from exc

    ttl = DETAIL_TTL.get(status, DETAIL_TTL["upcoming"])
    fetched_at = datetime.now(timezone.utc).isoformat()
    _cache_set(
        cache_key,
        {
            "sport": sport,
            "id": event_id,
            "source": source,
            "fetchedAt": fetched_at,
            "status": status,
            "ttl": ttl,
            "data": data,
        },
    )
    return {
        "sport": sport,
        "id": event_id,
        "source": source,
        "fetchedAt": fetched_at,
        "status": status,
        "data": data,
        "cacheStatus": "miss",
        "cacheAge": 0.0,
    }


def _validate_request(
    sport: str,
    event_id: str,
    league: str,
) -> tuple[str, str, str, str | None, str | None]:
    sport = str(sport or "").strip().lower()
    event_id = str(event_id or "").strip()
    league = str(league or "atp").strip().lower()
    if sport not in SUPPORTED_SPORTS:
        raise ValueError("sport must be one of: nba, tennis, f1")
    if not event_id:
        raise ValueError("id is required")
    if sport == "nba":
        raw_id = event_id[len("nba-"):] if event_id.startswith("nba-") else ""
        if not raw_id:
            raise ValueError("id must look like nba-<eventId>")
        return sport, event_id, league, None, None

    if sport == "f1":
        from f1_results import parse_f1_detail_id

        parse_f1_detail_id(event_id)
        return sport, event_id, league, None, None

    if not event_id.startswith("tennis-"):
        raise ValueError("id must look like tennis-<tournamentId>-<competitionId>")
    tournament_id, separator, competition_id = event_id[len("tennis-"):].rpartition("-")
    if not separator or not tournament_id or not competition_id:
        raise ValueError("id must look like tennis-<tournamentId>-<competitionId>")
    if league not in TENNIS_LEAGUES:
        raise ValueError("league must be one of: atp, wta")
    return sport, event_id, league, tournament_id, competition_id


def _delegate_f1_detail(event_id: str) -> dict[str, Any]:
    from f1_results import F1ResultsError, get_f1_detail

    try:
        return get_f1_detail(event_id)
    except F1ResultsError as exc:
        raise MatchDetailError(str(exc)) from exc


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT})


# ---------------------------------------------------------------- NBA details


def _fetch_nba_detail(event_id: str) -> tuple[dict[str, Any], str, str]:
    raw_event_id = event_id[len("nba-"):]
    url = f"{ESPN_NBA_SUMMARY_URL}?event={raw_event_id}"
    with _http_client() as client:
        summary = _get_json(client, url)
    status = _nba_status(summary)
    data = {
        "teams": _nba_teams(summary),
        "leaders": _nba_leaders(summary),
    }
    return data, status, "espn-summary"


def _nba_status(summary: dict[str, Any]) -> str:
    competitions = (summary.get("header") or {}).get("competitions") or []
    if not competitions:
        return "upcoming"
    return _normalize_status(competitions[0].get("status"))


def _nba_teams(summary: dict[str, Any]) -> list[dict[str, Any]]:
    competitions = (summary.get("header") or {}).get("competitions") or []
    header_competitors = (competitions[0].get("competitors") if competitions else None) or []
    header_by_team_id: dict[str, dict[str, Any]] = {}
    for competitor in header_competitors:
        team_id = (competitor.get("team") or {}).get("id")
        if team_id is not None:
            header_by_team_id[str(team_id)] = competitor

    boxscore = summary.get("boxscore") or {}
    team_groups = boxscore.get("teams") or []
    teams: list[dict[str, Any]] = []
    for group in team_groups:
        team = group.get("team") or {}
        header = header_by_team_id.get(str(team.get("id"))) or {}
        score = header.get("score")
        teams.append({
            "name": team.get("displayName"),
            "abbreviation": team.get("abbreviation"),
            "logo": _team_logo(team),
            "homeAway": group.get("homeAway") or header.get("homeAway"),
            "score": None if score is None else str(score),
            "teamStats": _nba_team_stats(group, score),
            "players": [],
        })

    if not teams:
        # Upcoming games sometimes carry no boxscore teams; fall back to header.
        for competitor in header_competitors:
            team = competitor.get("team") or {}
            teams.append({
                "name": team.get("displayName"),
                "abbreviation": team.get("abbreviation"),
                "logo": _team_logo(team),
                "homeAway": competitor.get("homeAway"),
                "score": None if competitor.get("score") is None else str(competitor.get("score")),
                "teamStats": [],
                "players": [],
            })
        return teams

    teams_by_team_id = {
        str(((group.get("team") or {}).get("id"))): team
        for group, team in zip(team_groups, teams)
    }
    for player_group in boxscore.get("players") or []:
        team_id = str((player_group.get("team") or {}).get("id"))
        target = teams_by_team_id.get(team_id)
        if target is None:
            continue
        target["players"] = _nba_players(player_group)
    return teams


def _nba_team_stats(team_group: dict[str, Any], score: Any) -> list[dict[str, Any]]:
    values: dict[str, Any] = {}
    for stat in team_group.get("statistics") or []:
        if not isinstance(stat, dict):
            continue
        key = stat.get("abbreviation") or stat.get("label")
        if key:
            values[str(key)] = stat.get("displayValue")
    chips: list[dict[str, Any]] = []
    for key, label in NBA_TEAM_STAT_ORDER:
        value = score if key == "PTS" else values.get(key)
        if value is None:
            continue
        chips.append({"label": label, "displayValue": str(value)})
    return chips


def _nba_players(player_group: dict[str, Any]) -> list[dict[str, Any]]:
    statistics = player_group.get("statistics") or []
    stats_block = statistics[0] if statistics else {}
    labels = [str(label) for label in (stats_block.get("labels") or [])]
    label_index = {label: index for index, label in enumerate(labels)}
    players: list[dict[str, Any]] = []
    for row in stats_block.get("athletes") or []:
        if not isinstance(row, dict):
            continue
        athlete = row.get("athlete") or {}
        stats = row.get("stats") or []
        player: dict[str, Any] = {
            "name": athlete.get("displayName"),
            "shortName": athlete.get("shortName"),
            "jersey": athlete.get("jersey"),
            "position": (athlete.get("position") or {}).get("abbreviation"),
            "starter": bool(row.get("starter")),
            "didNotPlay": bool(row.get("didNotPlay")),
        }
        for field, label in NBA_PLAYER_STAT_FIELDS.items():
            player[field] = _stat_value(stats, label_index.get(label))
        players.append(player)
    return players


def _stat_value(stats: list[Any], index: int | None) -> str | None:
    if index is None or index < 0 or index >= len(stats):
        return None
    value = stats[index]
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _nba_leaders(summary: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for team_leaders in summary.get("leaders") or []:
        team = team_leaders.get("team") or {}
        categories_by_name = {
            str(category.get("name") or ""): category
            for category in team_leaders.get("leaders") or []
            if isinstance(category, dict)
        }
        categories: list[dict[str, Any]] = []
        for key, label in NBA_LEADER_CATEGORIES:
            category = categories_by_name.get(key)
            if not category:
                continue
            entries = category.get("leaders") or []
            if not entries:
                continue
            top = entries[0] or {}
            athlete = top.get("athlete") or {}
            categories.append({
                "name": label,
                "players": [{
                    "name": athlete.get("displayName") or athlete.get("shortName"),
                    "value": top.get("displayValue"),
                }],
            })
        if categories:
            result.append({
                "team": team.get("displayName"),
                "teamAbbreviation": team.get("abbreviation"),
                "categories": categories,
            })
    return result


def _team_logo(team: dict[str, Any]) -> str | None:
    logo = team.get("logo")
    if logo:
        return str(logo)
    for item in team.get("logos") or []:
        href = item.get("href") if isinstance(item, dict) else None
        if href:
            return str(href)
    return None


# ------------------------------------------------------------- Tennis details


def _fetch_tennis_detail(
    tournament_id: str,
    competition_id: str,
    league: str,
) -> tuple[dict[str, Any], str, str]:
    with _http_client() as client:
        competition = _fetch_tennis_competition(client, tournament_id, competition_id, league)
        players = _fetch_tennis_players(client, competition.get("competitors") or [])
    status = _tennis_status(competition)
    return {"players": players}, status, "espn-core"


def _fetch_tennis_competition(
    client: httpx.Client,
    tournament_id: str,
    competition_id: str,
    league: str,
) -> dict[str, Any]:
    attempts = [league, *[item for item in TENNIS_LEAGUES if item != league]]
    last_error: Exception | None = None
    for index, candidate in enumerate(attempts):
        url = (
            f"{ESPN_CORE_TENNIS_BASE}/leagues/{candidate}/events/"
            f"{tournament_id}/competitions/{competition_id}"
        )
        try:
            return _get_json(client, url)
        except httpx.HTTPStatusError as exc:
            last_error = exc
            status_code = exc.response.status_code if exc.response is not None else None
            if status_code == 404 and index < len(attempts) - 1:
                continue
            raise
    raise MatchDetailError(f"competition not found for league {league}")

def _fetch_tennis_players(
    client: httpx.Client,
    competitors: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    ordered = sorted(competitors, key=lambda item: int(item.get("order") or 0))
    if not ordered:
        return []

    def build(competitor: dict[str, Any]) -> dict[str, Any]:
        athlete_id = _tennis_athlete_id(competitor)
        profile: dict[str, Any] = {}
        career: dict[str, Any] = {}
        if athlete_id:
            profile = _tennis_profile(_get_json(client, _athlete_url(athlete_id)))
            career = _tennis_career(_get_json(client, _athlete_statistics_url(athlete_id)))
        side = "home" if int(competitor.get("order") or 0) == 1 else "away"
        return {
            "side": side,
            "name": profile.get("name") or competitor.get("name"),
            "winner": bool(competitor.get("winner")) if competitor.get("winner") is not None else None,
            "profile": profile.get("profile"),
            "career": career,
        }

    if len(ordered) == 1:
        return [build(ordered[0])]
    with ThreadPoolExecutor(max_workers=len(ordered)) as executor:
        futures = [executor.submit(build, competitor) for competitor in ordered]
        return [future.result() for future in futures]


def _tennis_athlete_id(competitor: dict[str, Any]) -> str | None:
    competitor_id = competitor.get("id")
    if competitor_id:
        return str(competitor_id)
    ref = ((competitor.get("athlete") or {}).get("$ref")) or ""
    parsed = urlparse(str(ref))
    candidate = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    return candidate or None


def _athlete_url(athlete_id: str) -> str:
    return f"{ESPN_CORE_TENNIS_BASE}/athletes/{athlete_id}"


def _athlete_statistics_url(athlete_id: str) -> str:
    return f"{_athlete_url(athlete_id)}/statistics"


def _tennis_profile(athlete: dict[str, Any]) -> dict[str, Any]:
    flag = athlete.get("flag") or {}
    citizenship = athlete.get("citizenshipCountry") or {}
    birth_place = athlete.get("birthPlace") or {}
    hand = athlete.get("hand") or {}
    headshot = athlete.get("headshot") or {}
    hand_abbreviation = str(hand.get("abbreviation") or "").strip().upper()
    return {
        "name": athlete.get("displayName") or athlete.get("fullName"),
        "profile": {
            "country": flag.get("alt") or citizenship.get("name"),
            "age": _int_or_none(athlete.get("age")),
            "hand": TENNIS_HAND_LABELS.get(hand_abbreviation),
            "height": _inches_to_centimeters(athlete.get("height")),
            "weight": _pounds_to_kilograms(athlete.get("weight")),
            "birthPlace": birth_place.get("summary"),
            "debutYear": _int_or_none(athlete.get("debutYear")),
            "headshot": headshot.get("href"),
        },
    }


def _tennis_career(statistics: dict[str, Any]) -> dict[str, int | None]:
    categories = ((statistics.get("splits") or {}).get("categories")) or []
    general = next(
        (category for category in categories if category.get("name") == "general"),
        categories[0] if categories else None,
    )
    values: dict[str, Any] = {}
    for stat in (general or {}).get("stats") or []:
        if isinstance(stat, dict) and stat.get("name"):
            values[str(stat["name"])] = stat.get("value")
    return {
        "singlesWon": _int_or_none(values.get("singlesWon")),
        "singlesLost": _int_or_none(values.get("singlesLost")),
        "singlesTitles": _int_or_none(values.get("singlesTitles")),
    }


def _tennis_status(competition: dict[str, Any]) -> str:
    competitors = competition.get("competitors") or []
    if any(competitor.get("winner") for competitor in competitors):
        return "final"
    start_time = _parse_iso_datetime(competition.get("date"))
    if start_time and start_time > datetime.now(timezone.utc):
        return "upcoming"
    return "live"


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _inches_to_centimeters(value: Any) -> str | None:
    try:
        inches = float(value)
    except (TypeError, ValueError):
        return None
    return f"{round(inches * INCH_TO_CM):d} cm"


def _pounds_to_kilograms(value: Any) -> str | None:
    try:
        pounds = float(value)
    except (TypeError, ValueError):
        return None
    return f"{round(pounds * LB_TO_KG):d} kg"


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- File cache


def _cache_key(sport: str, event_id: str, league: str) -> str:
    return f"{MATCH_DETAIL_CACHE_VERSION}:{sport}:{event_id}:{league}"


def _cache_path(key: str):
    return cache_store.cache_path("match_detail", key)


def _cache_get(key: str) -> dict[str, Any] | None:
    return cache_store.read(_cache_path(key))


def _cache_set(key: str, payload: dict[str, Any]) -> None:
    cache_store.write(_cache_path(key), payload)
