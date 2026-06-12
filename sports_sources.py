from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from cache_maintenance import prune_cache_dir
from wc_match_analysis import enrich_event_analysis
from wc_odds import enrich_events_with_the_odds_api, normalize_espn_odds
from wc_profiles import build_team_context


CACHE_DIR = Path(__file__).resolve().parent / "cache"
CACHE_GRACE_PERIOD = 600
CACHE_TTL = {
    "live": 30,
    "upcoming": 300,
    "f1_calendar": 3600 * 6,
}
ESPN_CACHE_VERSION = "espn_v10"

HTTP_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
USER_AGENT = "SportsBoard/1.0 (+local dashboard)"
SOURCE_FETCH_WORKERS = 6
ESPN_DAY_FETCH_WORKERS = 8
DEFAULT_SPORTS = ("nba", "mlb", "wc", "tennis", "f1")

ESPN_BASE_URL = "https://site.api.espn.com/apis/site/v2/sports"
ESPN_ENDPOINTS = {
    "nba": [("basketball", "nba")],
    "mlb": [("baseball", "mlb")],
    "nhl": [("hockey", "nhl")],
    "wc": [("soccer", "fifa.world")],
    "tennis": [("tennis", "atp"), ("tennis", "wta")],
}

F1_API_URL = "https://f1api.dev/api/{year}"
F1_FALLBACK_URLS = [
    "https://raw.githubusercontent.com/sportstimes/f1/refs/heads/main/f1-{year}.json",
    "https://f1calendar.com/zh/calendar/{year}.json",
]

WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
STATUS_RANK = {"live": 0, "upcoming": 1, "final": 2}
LIVE_STATUS_NAMES = {"STATUS_IN_PROGRESS", "STATUS_HALFTIME", "STATUS_END_OF_PERIOD"}
FINAL_STATUS_NAMES = {"STATUS_FINAL", "STATUS_FULL_TIME", "STATUS_FINAL_PEN"}
HERO_IMPORTANCE_THRESHOLD = 70


def fetch_schedule(
    start: str | None = None,
    days: int = 3,
    timezone_name: str = "Asia/Shanghai",
    sports: list[str] | None = None,
) -> dict[str, Any]:
    normalized = normalize_schedule_request(start, days, timezone_name, sports)
    days = int(normalized["days"])
    timezone_name = normalized["timezone"]
    tz = ZoneInfo(timezone_name)
    slate_today = _sports_slate_date(datetime.now(tz))
    start_date = date.fromisoformat(normalized["start"])
    end_date = start_date + timedelta(days=days - 1)
    requested_sports = normalized["sports"]

    events: list[dict[str, Any]] = []
    sources: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    errors: dict[str, str] = {}

    sport_results: dict[int, tuple[str, dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=min(len(requested_sports), SOURCE_FETCH_WORKERS) or 1) as executor:
        futures = {
            executor.submit(_fetch_requested_sport, sport, start_date, end_date, tz): (index, sport)
            for index, sport in enumerate(requested_sports)
        }
        for future in as_completed(futures):
            index, sport = futures[future]
            try:
                sport_results[index] = (sport, future.result())
            except Exception as exc:
                message = f"{sport} source failed: {exc}"
                sport_results[index] = (sport, {
                    "events": [],
                    "warnings": [message],
                    "source": _source_info("source-worker", "error", message),
                })

    for index in range(len(requested_sports)):
        sport, result = sport_results[index]
        if result["source"]["status"] == "unsupported":
            message = result["source"].get("message", f"unsupported sport: {sport}")
            sources[sport] = result["source"]
            warnings.append(message)
            errors[sport] = message
            continue
        sources[sport] = result["source"]
        if sport == "wc" and result.get("oddsSource"):
            sources["wcOdds"] = result["oddsSource"]
        if sport == "wc" and result.get("extraSources"):
            sources.update(result["extraSources"])
        events.extend(result["events"])
        warnings.extend(result["warnings"])
        if result["source"]["status"] == "error":
            errors[sport] = result["source"].get("message", "source failed")


    events = _dedupe_events(events)
    events = [
        event for event in events
        if start_date <= _event_date(event, tz) <= end_date
    ]
    events.sort(key=_event_sort_key)

    day_meta = _build_days(start_date, days, slate_today)
    events_by_day: dict[str, list[dict[str, Any]]] = {item["key"]: [] for item in day_meta}
    for event in events:
        events_by_day.setdefault(event["dateKey"], []).append(event)

    for item in day_meta:
        day_events = events_by_day.get(item["key"], [])
        _mark_heroes(day_events)
        item["dateline"] = _build_dateline(day_events)

    ok_sources = [
        info for info in sources.values()
        if info.get("status") in {"ok", "empty", "stale"}
    ]
    if requested_sports and not ok_sources:
        return {
            "error": True,
            "message": "all requested sports data sources failed",
            "httpStatus": 502,
            "details": errors,
            "retryAfterMs": 30000,
            "sources": sources,
            "warnings": warnings,
        }

    has_live = any(event["status"] == "live" for event in events)
    return {
        "generatedAt": datetime.now(tz).isoformat(),
        "timezone": timezone_name,
        "requestContext": {
            "start": normalized["start"],
            "days": days,
            "tz": timezone_name,
        },
        "dayCount": days,
        "days": day_meta,
        "sources": sources,
        "warnings": warnings,
        "hasLive": has_live,
        "events": events,
        "eventsByDay": events_by_day,
    }


def normalize_schedule_request(
    start: str | None = None,
    days: int = 3,
    timezone_name: str = "Asia/Shanghai",
    sports: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    tz = ZoneInfo(timezone_name)
    slate_today = _sports_slate_date(datetime.now(tz))
    start_date = _parse_start_date(start, slate_today)
    normalized_sports = []
    seen: set[str] = set()
    for sport in sports or DEFAULT_SPORTS:
        key = str(sport).strip().lower()
        if key and key not in seen:
            normalized_sports.append(key)
            seen.add(key)
    return {
        "start": start_date.isoformat(),
        "days": int(days),
        "timezone": timezone_name,
        "sports": normalized_sports,
    }


def _fetch_requested_sport(
    sport: str,
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
) -> dict[str, Any]:
    if sport not in ESPN_ENDPOINTS and sport != "f1":
        message = f"unsupported sport: {sport}"
        return {
            "events": [],
            "warnings": [message],
            "source": _source_info("unsupported", "unsupported", message),
        }
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        if sport in ESPN_ENDPOINTS:
            return _fetch_espn_sport(sport, start_date, end_date, tz, client)
        return _fetch_f1_schedule(start_date, end_date, tz, client)


def _fetch_espn_sport(
    sport: str,
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> dict[str, Any]:
    all_events: list[dict[str, Any]] = []
    warnings: list[str] = []
    fetched_at: str | None = None
    ok_count = 0
    stale_count = 0
    error_messages: list[str] = []

    queries: list[tuple[str, str, date]] = []
    for sport_name, league in ESPN_ENDPOINTS[sport]:
        for query_date in _inclusive_dates(start_date - timedelta(days=1), end_date + timedelta(days=1)):
            queries.append((sport_name, league, query_date))

    day_results: dict[int, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=min(len(queries), ESPN_DAY_FETCH_WORKERS) or 1) as executor:
        futures = {
            executor.submit(_fetch_espn_day_for_worker, sport, sport_name, league, query_date, tz): (index, league, query_date)
            for index, (sport_name, league, query_date) in enumerate(queries)
        }
        for future in as_completed(futures):
            index, league, query_date = futures[future]
            try:
                day_results[index] = future.result()
            except Exception as exc:
                day_results[index] = {
                    "events": [],
                    "source": _source_info("espn-api", "error", str(exc)),
                }

    for index, (_, league, query_date) in enumerate(queries):
        day_result = day_results[index]
        source = day_result["source"]
        if source["status"] in {"ok", "empty"}:
            ok_count += 1
            fetched_at = source.get("fetchedAt") or fetched_at
        elif source["status"] == "stale":
            stale_count += 1
            fetched_at = source.get("fetchedAt") or fetched_at
            warnings.append(
                f"{sport}:{query_date.isoformat()} using stale ESPN cache: {source.get('message', '')}"
            )
        else:
            error_messages.append(f"{league} {query_date.isoformat()}: {source.get('message', 'failed')}")
        all_events.extend(day_result["events"])

    extra_sources: dict[str, dict[str, Any]] = {}
    if sport == "wc":
        odds_api_source = _apply_world_cup_multi_market_odds(all_events, start_date, end_date, tz, client)
        if odds_api_source and odds_api_source.get("status") != "disabled":
            extra_sources["wcOddsApi"] = odds_api_source

    if ok_count:
        status = "ok"
        message = None
    elif stale_count:
        status = "stale"
        message = "served from stale cache"
    else:
        status = "error"
        message = "; ".join(error_messages) or "ESPN source failed"

    return {
        "events": all_events,
        "warnings": warnings,
        "source": _source_info("espn-api", status, message, fetched_at=fetched_at),
        "oddsSource": _world_cup_odds_source(all_events, fetched_at) if sport == "wc" else None,
        "extraSources": extra_sources,
    }


def _apply_world_cup_multi_market_odds(
    events: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> dict[str, Any] | None:
    try:
        source = enrich_events_with_the_odds_api(events, start_date, end_date, tz, client)
        matched_ids = set(source.get("matchedEventIds") or [])
        if matched_ids:
            for event in events:
                if event.get("id") in matched_ids:
                    enrich_event_analysis(event)
                elif event.get("sport") == "wc":
                    _attach_world_cup_unmatched_notice(event, source)
                    enrich_event_analysis(event)
        else:
            _attach_world_cup_provider_notice(events, source)
        return source
    except Exception as exc:
        source = _source_info("the-odds-api", "error", f"multi-bookmaker odds enrichment failed: {exc}")
        source["code"] = "provider_error"
        _attach_world_cup_provider_notice(events, source)
        return source


def _attach_world_cup_provider_notice(events: list[dict[str, Any]], source: dict[str, Any] | None) -> None:
    if not source or source.get("status") == "disabled":
        return
    status = source.get("status")
    if status not in {"error", "empty"}:
        return
    code = source.get("code") or ("provider_empty" if status == "empty" else "provider_error")
    severity = "warning" if status == "error" else "info"
    message = _world_cup_provider_notice_message(code, source.get("message"))
    for event in events:
        if event.get("sport") != "wc":
            continue
        notices = event.setdefault("dataQuality", [])
        if not any(item.get("code") == code and item.get("source") == "the-odds-api" for item in notices):
            notices.append({
                "code": code,
                "severity": severity,
                "message": message,
                "source": "the-odds-api",
                "updatedAt": source.get("fetchedAt"),
            })
        enrich_event_analysis(event)


def _attach_world_cup_unmatched_notice(event: dict[str, Any], source: dict[str, Any] | None) -> None:
    if not source or source.get("status") not in {"ok", "stale"}:
        return
    notices = event.setdefault("dataQuality", [])
    code = "multi_market_unmatched"
    if any(item.get("code") == code and item.get("source") == "the-odds-api" for item in notices):
        return
    notices.append({
        "code": code,
        "severity": "info",
        "message": "多 bookmaker 赔率源没有覆盖本场可匹配盘口，本场仅显示 ESPN 备用赛果赔率或暂无赔率。",
        "source": "the-odds-api",
        "updatedAt": source.get("fetchedAt"),
    })


def _world_cup_provider_notice_message(code: str, fallback: Any) -> str:
    return {
        "provider_quota_limited": "配置的多 bookmaker 赔率来源达到额度限制，本场仅保留备用赔率或缺失状态。",
        "provider_auth_error": "配置的多 bookmaker 赔率来源认证失败，本场仅保留备用赔率或缺失状态。",
        "provider_empty": "配置的多 bookmaker 赔率来源当前没有返回本场可匹配盘口。",
        "provider_error": "配置的多 bookmaker 赔率来源暂时失败，本场仅保留备用赔率或缺失状态。",
    }.get(code, str(fallback or "多 bookmaker 赔率来源暂时不可用。"))


def _fetch_espn_day_for_worker(
    sport: str,
    sport_name: str,
    league: str,
    query_date: date,
    tz: ZoneInfo,
) -> dict[str, Any]:
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        return _fetch_espn_day(sport, sport_name, league, query_date, tz, client)


def _fetch_espn_day(
    sport: str,
    sport_name: str,
    league: str,
    query_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> dict[str, Any]:
    cache_key = f"{ESPN_CACHE_VERSION}_{sport}_{league}_{query_date.strftime('%Y%m%d')}_{tz.key}"
    cached = _cache_get(cache_key)
    if cached and _cache_age(cached) <= cached.get("ttl", CACHE_TTL["upcoming"]):
        return {
            "events": cached["data"],
            "source": _source_info("espn-api-cache", "ok", fetched_at=cached.get("fetchedAt")),
        }

    url = f"{ESPN_BASE_URL}/{sport_name}/{league}/scoreboard"
    try:
        raw = _get_json(client, url, params={"dates": query_date.strftime("%Y%m%d")})
        if "events" not in raw:
            raise ValueError("missing events[] in ESPN response")
        if sport == "tennis":
            events = _normalize_tennis_events(raw, league, tz)
        else:
            events = [_normalize_match_event(item, sport, raw, tz) for item in raw.get("events", [])]
        ttl = CACHE_TTL["live"] if any(item["status"] == "live" for item in events) else CACHE_TTL["upcoming"]
        fetched_at = datetime.now(timezone.utc).isoformat()
        _cache_set(cache_key, events, ttl=ttl, fetched_at=fetched_at)
        status = "ok" if events else "empty"
        return {
            "events": events,
            "source": _source_info("espn-api", status, fetched_at=fetched_at),
        }
    except Exception as exc:
        stale = _cache_get(cache_key)
        if stale and _cache_age(stale) <= CACHE_GRACE_PERIOD:
            return {
                "events": stale["data"],
                "source": _source_info(
                    "espn-api-cache",
                    "stale",
                    str(exc),
                    fetched_at=stale.get("fetchedAt"),
                ),
            }
        return {
            "events": [],
            "source": _source_info("espn-api", "error", str(exc)),
        }


def _fetch_f1_schedule(
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> dict[str, Any]:
    warnings: list[str] = []
    events: list[dict[str, Any]] = []
    source_name = "f1api-dev"
    fetched_at = None
    errors: list[str] = []

    for year in range(start_date.year, end_date.year + 1):
        calendar_result = _fetch_f1_calendar(year, client)
        source = calendar_result["source"]
        if source["status"] in {"ok", "stale"}:
            fetched_at = source.get("fetchedAt") or fetched_at
            source_name = source.get("source", source_name)
            events.extend(_normalize_f1_events(calendar_result["data"], start_date, end_date, tz))
            if source["status"] == "stale":
                warnings.append(f"f1:{year} using stale cache")
        else:
            errors.append(f"{year}: {source.get('message', 'failed')}")

    if events or fetched_at:
        return {
            "events": events,
            "warnings": warnings,
            "source": _source_info(source_name, "ok", fetched_at=fetched_at),
        }
    return {
        "events": [],
        "warnings": warnings,
        "source": _source_info("f1api-dev", "error", "; ".join(errors) or "F1 source failed"),
    }


def _fetch_f1_calendar(year: int, client: httpx.Client) -> dict[str, Any]:
    cache_key = f"f1_calendar_{year}"
    cached = _cache_get(cache_key)
    if cached and _cache_age(cached) <= CACHE_TTL["f1_calendar"]:
        return {
            "data": cached["data"],
            "source": _source_info(cached.get("source", "f1api-dev-cache"), "ok", fetched_at=cached.get("fetchedAt")),
        }

    urls = [F1_API_URL.format(year=year), *[url.format(year=year) for url in F1_FALLBACK_URLS]]
    errors: list[str] = []
    for url in urls:
        try:
            raw = _get_json(client, url)
            races = raw.get("races")
            if not isinstance(races, list):
                raise ValueError("missing races[] in F1 response")
            source_name = "f1api-dev" if "f1api.dev" in url else "f1calendar"
            fetched_at = datetime.now(timezone.utc).isoformat()
            _cache_set(cache_key, raw, ttl=CACHE_TTL["f1_calendar"], fetched_at=fetched_at, source=source_name)
            return {
                "data": raw,
                "source": _source_info(source_name, "ok", fetched_at=fetched_at),
            }
        except Exception as exc:
            errors.append(f"{url}: {exc}")

    stale = _cache_get(cache_key)
    if stale and _cache_age(stale) <= CACHE_GRACE_PERIOD:
        return {
            "data": stale["data"],
            "source": _source_info(
                stale.get("source", "f1api-dev-cache"),
                "stale",
                "; ".join(errors),
                fetched_at=stale.get("fetchedAt"),
            ),
        }
    return {
        "data": {},
        "source": _source_info("f1api-dev", "error", "; ".join(errors)),
    }


def _normalize_match_event(raw: dict[str, Any], sport: str, root: dict[str, Any], tz: ZoneInfo) -> dict[str, Any]:
    competition = _first(raw.get("competitions")) or {}
    start_dt = _parse_espn_datetime(raw.get("date") or competition.get("date"), tz)
    status = _normalize_status(competition.get("status") or raw.get("status"))
    competitors = competition.get("competitors") or []
    home = _find_competitor(competitors, "home") or _first(competitors) or {}
    away = _find_competitor(competitors, "away") or (competitors[1] if len(competitors) > 1 else {})
    home_team = _normalize_competitor(home, include_score=status != "upcoming")
    away_team = _normalize_competitor(away, include_score=status != "upcoming")
    league = (_first(root.get("leagues")) or {}).get("season", {})
    season_type = (league.get("type") or {}).get("name")
    stage = _title_for_stage(raw.get("season"), season_type)
    broadcast = _extract_broadcasts(competition)
    venue = _format_venue(competition.get("venue") or raw.get("venue"))
    clock = _display_clock(competition.get("status") or raw.get("status"), sport)
    period = (competition.get("status") or {}).get("period")
    score_prefix = " at " if " at " in raw.get("name", "") else " vs "

    event = {
        "id": f"{sport}-{raw.get('id') or competition.get('id')}",
        "sport": sport,
        "sourceEventId": raw.get("id") or competition.get("id"),
        "dateKey": start_dt.date().isoformat(),
        "stage": stage,
        "status": status,
        "startTime": start_dt.isoformat(),
        "time": start_dt.strftime("%H:%M"),
        "homeTeam": home_team,
        "awayTeam": away_team,
        "home": home_team,
        "away": away_team,
        "venue": venue,
        "broadcast": broadcast,
        "clock": clock,
        "period": period,
        "kicker": _event_kicker(sport, stage),
        "headline": raw.get("name") or f"{away_team['name']}{score_prefix}{home_team['name']}",
        "byline": "ESPN",
        "story": _extract_story(raw, competition),
    }
    event["importance"] = _match_importance(event, raw, competition)
    # Period/quarter/inning linescores for live & final games
    lines = _extract_linescores(home, away)
    if lines:
        event["linescores"] = lines
    if sport == "wc":
        event = _enrich_world_cup_event(event, raw, competition)
    return event


def _enrich_world_cup_event(
    event: dict[str, Any],
    raw: dict[str, Any],
    competition: dict[str, Any],
) -> dict[str, Any]:
    data_quality: list[dict[str, Any]] = []
    captured_at = datetime.now(timezone.utc).isoformat()
    try:
        odds, odds_notices = normalize_espn_odds(
            raw,
            competition,
            event,
            captured_at=captured_at,
        )
        if odds:
            event["odds"] = odds
        data_quality.extend(odds_notices)
    except Exception as exc:
        data_quality.append({
            "code": "source_error",
            "severity": "warning",
            "message": f"World Cup odds could not be normalized: {exc}",
            "source": "espn-scoreboard",
            "updatedAt": captured_at,
        })

    try:
        team_context, profile_notices = build_team_context(event)
        if team_context:
            event["teamContext"] = team_context
        data_quality.extend(profile_notices)
    except Exception as exc:
        data_quality.append({
            "code": "source_error",
            "severity": "warning",
            "message": f"World Cup team context could not be loaded: {exc}",
            "source": "curated-world-cup-seed",
            "updatedAt": captured_at,
        })

    if data_quality:
        event["dataQuality"] = data_quality
    return enrich_event_analysis(event)


def _world_cup_odds_source(events: list[dict[str, Any]], fetched_at: str | None) -> dict[str, Any]:
    wc_events = [event for event in events if event.get("sport") == "wc"]
    with_odds = [event for event in wc_events if event.get("odds")]
    if with_odds:
        status = "ok"
        message = f"odds available for {len(with_odds)} of {len(wc_events)} World Cup events"
    elif wc_events:
        status = "empty"
        message = "World Cup schedule available, but no odds are exposed by the source yet"
    else:
        status = "empty"
        message = "no World Cup events in this source window"
    return _source_info("espn-scoreboard", status, message, fetched_at=fetched_at)


def _extract_linescores(home: dict[str, Any], away: dict[str, Any]) -> dict[str, Any] | None:
    """Pull per-period point totals out of ESPN competitor data so the
    frontend can show a quarter-by-quarter / inning-by-inning board."""
    def values(raw: dict[str, Any]) -> list[int]:
        out: list[int] = []
        for line in (raw.get("linescores") or []):
            if not isinstance(line, dict):
                continue
            try:
                out.append(int(float(line.get("value", 0))))
            except (TypeError, ValueError):
                continue
        return out
    home_vals = values(home)
    away_vals = values(away)
    if not home_vals and not away_vals:
        return None
    return {"home": home_vals, "away": away_vals}


def _normalize_tennis_events(raw: dict[str, Any], league: str, tz: ZoneInfo) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for tournament in raw.get("events", []):
        tournament_name = tournament.get("name", "")
        category = _tennis_category(tournament_name, league)
        if not category:
            continue
        for grouping in tournament.get("groupings", []):
            for competition in grouping.get("competitions", []):
                competition_type = competition.get("type") or {}
                type_text = " ".join([
                    str(competition_type.get("text") or ""),
                    str(competition_type.get("slug") or ""),
                ]).lower()
                if "doubles" in type_text:
                    continue
                start_dt = _parse_espn_datetime(
                    competition.get("startDate") or competition.get("date") or tournament.get("date"),
                    tz,
                )
                status = _normalize_status(competition.get("status") or tournament.get("status"))
                competitors = competition.get("competitors") or []
                home = _find_competitor(competitors, "home") or _first(competitors) or {}
                away = _find_competitor(competitors, "away") or (competitors[1] if len(competitors) > 1 else {})
                home_player = _normalize_competitor(home, include_score=status != "upcoming", tennis=True)
                away_player = _normalize_competitor(away, include_score=status != "upcoming", tennis=True)
                venue = _format_venue(competition.get("venue") or tournament.get("venue"))
                round_name = ((competition.get("round") or {}).get("displayName")
                              or (competition.get("type") or {}).get("text")
                              or "Match")
                stage = f"{tournament.get('name', league.upper())} · {round_name}"
                # Set-by-set scores: parse each competitor's linescores
                away_sets = _tennis_set_scores(away)
                home_sets = _tennis_set_scores(home)
                sets_won = {
                    "away": sum(1 for s in away_sets if s.get("winner")),
                    "home": sum(1 for s in home_sets if s.get("winner")),
                }
                current_set = _tennis_current_set(away_sets, home_sets, status, competition)
                notes_text = _first(competition.get("notes"), {}).get("text") if competition.get("notes") else None
                event = {
                    "id": f"tennis-{tournament.get('id')}-{competition.get('id')}",
                    "sport": "tennis",
                    "tour": category.get("tour"),
                    "slam": category.get("slam"),
                    "tennisCategory": category["key"],
                    "dateKey": start_dt.date().isoformat(),
                    "stage": stage,
                    "status": status,
                    "startTime": start_dt.isoformat(),
                    "time": start_dt.strftime("%H:%M") if competition.get("timeValid", True) else "TBD",
                    "homeTeam": home_player,
                    "awayTeam": away_player,
                    "home": home_player,
                    "away": away_player,
                    "venue": venue,
                    "broadcast": _extract_broadcasts(competition),
                    "clock": _display_clock(competition.get("status"), "tennis"),
                    "period": (competition.get("status") or {}).get("period"),
                    "kicker": f"{tournament.get('name', league.upper())} · {category['label']}",
                    "headline": f"{away_player['name']} vs {home_player['name']}",
                    "byline": "ESPN Tennis",
                    "story": notes_text,
                    "importance": _tennis_importance(category, round_name),
                    "sets": {
                        "away": away_sets,
                        "home": home_sets,
                    },
                    "setsWon": sets_won,
                    "currentSet": current_set,
                }
                events.append(event)
    return events


def _tennis_set_scores(competitor: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert ESPN linescores (e.g. [{value:6, winner:true}, {value:4, winner:false}, ...])
    into a normalized set-by-set list. `winner` stays `None` for the in-progress
    set so the frontend can render the live set differently from finished ones."""
    raw_lines = competitor.get("linescores") or []
    result: list[dict[str, Any]] = []
    for line in raw_lines:
        if not isinstance(line, dict):
            continue
        try:
            value = int(float(line.get("value", 0)))
        except (TypeError, ValueError):
            continue
        if "winner" not in line:
            winner: bool | None = None
        else:
            winner = bool(line.get("winner"))
        result.append({
            "value": value,
            "winner": winner,
            "tiebreak": line.get("tiebreak"),
        })
    return result


def _tennis_current_set(
    away_sets: list[dict[str, Any]],
    home_sets: list[dict[str, Any]],
    status: str,
    competition: dict[str, Any],
) -> dict[str, Any] | None:
    """Identify the in-progress set. The 'period' field on a tennis status
    corresponds to the set number currently being played."""
    if status != "live":
        return None
    period = (competition.get("status") or {}).get("period")
    if not isinstance(period, int) or period < 1:
        return None
    set_index = period - 1
    if set_index >= len(away_sets) or set_index >= len(home_sets):
        return None
    return {
        "setNumber": period,
        "away": away_sets[set_index]["value"],
        "home": home_sets[set_index]["value"],
    }


def _normalize_f1_events(
    raw: dict[str, Any],
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
) -> list[dict[str, Any]]:
    session_labels = {
        "fp1": "自由练习 1",
        "fp2": "自由练习 2",
        "fp3": "自由练习 3",
        "sprintQualy": "冲刺排位",
        "sprintRace": "冲刺赛",
        "qualy": "排位赛",
        "race": "正赛",
        "gp": "正赛",
    }
    durations = {
        "race": timedelta(hours=3),
        "gp": timedelta(hours=3),
        "sprintRace": timedelta(hours=1, minutes=30),
    }
    now = datetime.now(tz)
    events: list[dict[str, Any]] = []

    for race in raw.get("races", []):
        schedule = race.get("schedule") or race.get("sessions") or {}
        circuit = race.get("circuit") or {}
        for session_key, label in session_labels.items():
            session = schedule.get(session_key)
            start_dt = _parse_f1_session(session, tz)
            if not start_dt or not (start_date <= start_dt.date() <= end_date):
                continue
            duration = durations.get(session_key, timedelta(hours=2))
            status = _status_from_time(start_dt, now, duration)
            circuit_name = circuit.get("circuitName") or race.get("circuit") or "Formula 1 Circuit"
            city = circuit.get("city")
            country = circuit.get("country")
            venue_parts = [item for item in [circuit_name, city or country] if item]
            event = {
                "id": f"f1-{race.get('raceId') or _slug(race.get('raceName', 'race'))}-{session_key}",
                "sport": "f1",
                "dateKey": start_dt.date().isoformat(),
                "stage": f"Round {race.get('round', '')} · {label}".strip(),
                "status": status,
                "startTime": start_dt.isoformat(),
                "time": start_dt.strftime("%H:%M"),
                "circuit": circuit_name,
                "circuitLen": _format_circuit_length(circuit.get("circuitLength")),
                "laps": race.get("laps"),
                "venue": " · ".join(venue_parts),
                "broadcast": ["F1 TV"],
                "clock": "LIVE" if status == "live" else None,
                "period": None,
                "kicker": race.get("raceName") or "Formula 1",
                "headline": f"{race.get('raceName', 'Formula 1')} · {label}",
                "byline": "f1api.dev",
                "story": _f1_story(race, label),
                "importance": _f1_importance(session_key),
            }
            events.append(event)
    return events


def _normalize_competitor(raw: dict[str, Any], include_score: bool, tennis: bool = False) -> dict[str, Any]:
    team = raw.get("team") or raw.get("athlete") or raw.get("roster") or {}
    name = team.get("displayName") or team.get("shortDisplayName") or team.get("name") or raw.get("displayName") or "TBD"
    code = (
        team.get("abbreviation")
        or team.get("shortName")
        or raw.get("abbreviation")
        or _initials(name)
    )
    record = _record_summary(raw)
    entity: dict[str, Any] = {
        "code": code,
        "name": _short_name(name),
        "city": team.get("location"),
        "record": record,
        "logo": team.get("logo") or _first(team.get("logos"), {}).get("href"),
    }
    rank = (raw.get("curatedRank") or {}).get("current")
    if rank:
        entity["rank"] = rank
    if tennis:
        entity["country"] = _tennis_country(team)
        entity["tour"] = "wta" if "wta" in (raw.get("uid") or "").lower() else "atp"
    if include_score:
        entity["score"] = _score(raw.get("score"))
    else:
        entity["score"] = None
    return entity


def _parse_start_date(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    return datetime.strptime(value, "%Y-%m-%d").date()


def _sports_slate_date(now: datetime) -> date:
    if now.hour < 5:
        return now.date() - timedelta(days=1)
    return now.date()


def _parse_espn_datetime(value: str | None, tz: ZoneInfo) -> datetime:
    if not value:
        return datetime.now(timezone.utc).astimezone(tz)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(tz)


def _parse_f1_session(session: Any, tz: ZoneInfo) -> datetime | None:
    if isinstance(session, str):
        if not session:
            return None
        return datetime.fromisoformat(session.replace("Z", "+00:00")).astimezone(tz)
    if not isinstance(session, dict):
        return None
    day = session.get("date")
    clock = session.get("time")
    if not day or not clock:
        return None
    return datetime.fromisoformat(f"{day}T{clock}".replace("Z", "+00:00")).astimezone(tz)


def _normalize_status(status: dict[str, Any] | None) -> str:
    status_type = (status or {}).get("type") or {}
    name = status_type.get("name")
    state = status_type.get("state")
    completed = status_type.get("completed")
    if name in FINAL_STATUS_NAMES or state == "post" or completed:
        return "final"
    if name in LIVE_STATUS_NAMES or state == "in":
        return "live"
    return "upcoming"


def _status_from_time(start_dt: datetime, now: datetime, duration: timedelta) -> str:
    if start_dt <= now <= start_dt + duration:
        return "live"
    if now > start_dt + duration:
        return "final"
    return "upcoming"


def _get_json(client: httpx.Client, url: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    response = client.get(url, params=params)
    response.raise_for_status()
    return response.json()


def _cache_path(key: str) -> Path:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
    return CACHE_DIR / f"{safe}_{digest}.json"


def _cache_get(key: str) -> dict[str, Any] | None:
    path = _cache_path(key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _cache_set(
    key: str,
    data: Any,
    ttl: int,
    fetched_at: str,
    source: str | None = None,
) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    prune_cache_dir(CACHE_DIR)
    payload = {
        "createdAt": time.time(),
        "fetchedAt": fetched_at,
        "ttl": ttl,
        "data": data,
    }
    if source:
        payload["source"] = source
    path = _cache_path(key)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _cache_age(cached: dict[str, Any]) -> float:
    return time.time() - float(cached.get("createdAt", 0))


def _source_info(
    source: str,
    status: str,
    message: str | None = None,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    info = {
        "source": source,
        "status": status,
        "fetchedAt": fetched_at or datetime.now(timezone.utc).isoformat(),
    }
    if message:
        info["message"] = message
    return info


def _build_days(start_date: date, days: int, today: date) -> list[dict[str, str]]:
    result = []
    for offset in range(days):
        current = start_date + timedelta(days=offset)
        delta = (current - today).days
        if delta == 0:
            label = "今天"
        elif delta == 1:
            label = "明天"
        elif delta == 2:
            label = "后天"
        elif delta == -1:
            label = "昨天"
        else:
            label = current.strftime("%m/%d")
        result.append({
            "key": current.isoformat(),
            "label": label,
            "date": current.strftime("%a"),
            "dayNum": current.strftime("%d"),
            "month": current.strftime("%b").upper(),
            "weekday": WEEKDAYS_ZH[current.weekday()],
            "dateline": "全球赛事",
        })
    return result


def _build_dateline(events: list[dict[str, Any]]) -> str:
    places: list[str] = []
    for event in events:
        venue = event.get("venue") or event.get("circuit")
        if not venue:
            continue
        place = str(venue).split("·")[-1].strip()
        if place and place not in places:
            places.append(place)
        if len(places) >= 3:
            break
    return " · ".join(places) if places else "全球赛事"


def _mark_heroes(events: list[dict[str, Any]]) -> None:
    if not events:
        return
    for event in events:
        event.pop("tier", None)
        event["heroEligible"] = False
    top_importance = max(int(event.get("importance") or 0) for event in events)
    if top_importance < HERO_IMPORTANCE_THRESHOLD:
        return
    hero_sports: set[str] = set()
    for event in events:
        sport = event.get("sport") or ""
        if sport in hero_sports:
            continue
        if int(event.get("importance") or 0) == top_importance:
            event["heroEligible"] = True
            event["tier"] = "hero"
            hero_sports.add(sport)


def _dedupe_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for event in events:
        event_id = event.get("id")
        if not event_id or event_id in seen:
            continue
        seen.add(event_id)
        result.append(event)
    return result


def _event_date(event: dict[str, Any], tz: ZoneInfo) -> date:
    value = event.get("startTime")
    if not value:
        return datetime.now(tz).date()
    return datetime.fromisoformat(value).astimezone(tz).date()


def _event_sort_key(event: dict[str, Any]) -> tuple[int, str, str]:
    return (
        STATUS_RANK.get(event.get("status"), 9),
        -int(event.get("importance") or 0),
        event.get("startTime", ""),
        event.get("id", ""),
    )


def _inclusive_dates(start_date: date, end_date: date) -> list[date]:
    return [start_date + timedelta(days=offset) for offset in range((end_date - start_date).days + 1)]


def _find_competitor(competitors: list[dict[str, Any]], home_away: str) -> dict[str, Any] | None:
    return next((item for item in competitors if item.get("homeAway") == home_away), None)


def _first(items: Any, default: Any = None) -> Any:
    if isinstance(items, list) and items:
        return items[0]
    return default


def _record_summary(competitor: dict[str, Any]) -> str | None:
    for record in competitor.get("records") or []:
        if record.get("summary"):
            return record["summary"]
    return None


def _score(value: Any) -> int | str | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return str(value)


def _display_clock(status: dict[str, Any] | None, sport: str) -> str | None:
    if not status:
        return None
    display = status.get("displayClock")
    if display and display not in {"0:00", "0'"}:
        return display
    detail = (status.get("type") or {}).get("shortDetail")
    if sport in {"mlb", "tennis"} and detail:
        return detail
    return display


def _extract_broadcasts(competition: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for item in competition.get("broadcasts") or []:
        for name in item.get("names") or []:
            if name and name not in names:
                names.append(name)
    if not names and competition.get("broadcast"):
        names.extend([item.strip() for item in str(competition["broadcast"]).split("/") if item.strip()])
    return names[:4]


def _format_venue(venue: Any) -> str | None:
    if not isinstance(venue, dict):
        return venue if isinstance(venue, str) else None
    name = venue.get("fullName") or venue.get("displayName")
    address = venue.get("address") or {}
    place = ", ".join([item for item in [address.get("city"), address.get("state") or address.get("country")] if item])
    court = venue.get("court")
    parts = [item for item in [name, court, place] if item]
    return " · ".join(parts) if parts else None


def _event_kicker(sport: str, stage: str | None) -> str:
    names = {
        "nba": "NBA",
        "mlb": "MLB",
        "nhl": "NHL",
        "wc": "FIFA World Cup",
    }
    base = names.get(sport, sport.upper())
    return f"{base} · {stage}" if stage else base


def _title_for_stage(season: dict[str, Any] | None, fallback: str | None) -> str:
    season = season or {}
    slug = season.get("slug")
    if slug:
        return slug.replace("-", " ").title()
    return fallback or "Schedule"


def _match_importance(event: dict[str, Any], raw: dict[str, Any], competition: dict[str, Any]) -> int:
    note_text = " ".join(
        str(note.get("headline") or note.get("text") or "")
        for note in competition.get("notes") or []
        if isinstance(note, dict)
    )
    sport = event.get("sport")
    text = " ".join([
        str(event.get("stage") or ""),
        str(event.get("headline") or ""),
        str(_extract_story(raw, competition) or ""),
        note_text,
    ]).lower()
    if sport == "nba":
        if "finals" in text:
            return 100
        if "post" in text or "playoff" in text or "play-in" in text:
            return 85
        return 35
    if sport == "mlb":
        if "world series" in text:
            return 100
        if "post" in text or "playoff" in text:
            return 80
        return 25
    if sport == "wc":
        if "final" in text:
            return 100
        if any(term in text for term in ["semifinal", "semi-final", "quarterfinal", "quarter-final", "knockout"]):
            return 90
        return 75
    if sport == "nhl":
        if "stanley cup" in text or "final" in text:
            return 95
        if "post" in text or "playoff" in text:
            return 80
        return 30
    return 20


def _extract_story(raw: dict[str, Any], competition: dict[str, Any]) -> str | None:
    headline = _first(raw.get("headlines")) or _first(competition.get("headlines"))
    if isinstance(headline, dict):
        return headline.get("description") or headline.get("shortLinkText")
    note = _first(competition.get("notes"))
    if isinstance(note, dict):
        return note.get("text")
    return None


def _short_name(name: str) -> str:
    if not name:
        return "TBD"
    return name.replace("  ", " ").strip()


def _initials(name: str) -> str:
    letters = re.findall(r"\b[A-Za-z]", name)
    if not letters:
        return "TBD"
    return "".join(letters[:3]).upper()


def _tennis_country(team: dict[str, Any]) -> str:
    flag = team.get("flag") or {}
    alt = flag.get("alt")
    if alt:
        return alt
    athletes = team.get("athletes") or []
    first_flag = (_first(athletes, {}).get("flag") or {}) if athletes else {}
    return first_flag.get("alt") or ""


def _tennis_slam_key(name: str) -> str | None:
    lower = name.lower()
    if "australian" in lower:
        return "ao"
    if "roland" in lower or "french" in lower:
        return "fo"
    if "wimbledon" in lower:
        return "wim"
    if "us open" in lower:
        return "uso"
    return None


ATP_1000_TOURNAMENTS = {
    "bnp paribas open",
    "indian wells",
    "miami open",
    "monte-carlo",
    "monte carlo",
    "mutua madrid open",
    "madrid open",
    "internazionali bnl d'italia",
    "italian open",
    "national bank open",
    "canadian open",
    "cincinnati open",
    "shanghai masters",
    "paris masters",
}

def _tennis_category(name: str, league: str) -> dict[str, Any] | None:
    slam = _tennis_slam_key(name)
    if slam:
        return {"key": "grand_slam", "label": "Grand Slam", "slam": slam, "tour": None}
    if league != "atp":
        return None
    lower = name.lower()
    if "1000" in lower or any(item in lower for item in ATP_1000_TOURNAMENTS):
        return {"key": "atp1000", "label": "ATP 1000", "slam": None, "tour": "atp1000"}
    return None


def _tennis_importance(category: dict[str, Any], round_name: str) -> int:
    base = {
        "grand_slam": 90,
        "atp1000": 80,
    }.get(category["key"], 30)
    lower = (round_name or "").lower()
    if "qualifying" in lower:
        return max(base - 10, 0)
    if category["key"] == "grand_slam" and "final" in lower:
        return 100
    if "final" in lower:
        return min(base + 10, 100)
    if "semifinal" in lower or "semi-final" in lower:
        return min(base + 4, 100)
    return base


def _f1_importance(session_key: str) -> int:
    if session_key in {"race", "gp"}:
        return 100
    if session_key == "sprintRace":
        return 60
    if session_key in {"qualy", "sprintQualy"}:
        return 55
    return 20


def _format_circuit_length(value: Any) -> str | None:
    if not value:
        return None
    text = str(value)
    if text.endswith("km") and "." not in text:
        digits = text[:-2]
        if digits.isdigit() and len(digits) > 1:
            return f"{digits[:-3]}.{digits[-3:]} km" if len(digits) > 3 else f"{digits} km"
    return text.replace("km", " km")


def _f1_story(race: dict[str, Any], label: str) -> str:
    winner = race.get("winner") or {}
    if winner:
        name = " ".join([winner.get("name", ""), winner.get("surname", "")]).strip()
        if name:
            return f"最近一次正赛胜者: {name}。"
    return f"{label} session for round {race.get('round', '')}."


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def find_world_cup_event_by_id(
    match_id: str,
    *,
    timezone_name: str = "Asia/Shanghai",
    start: str | None = None,
    days: int = 7,
) -> dict[str, Any] | None:
    wanted = str(match_id or "").strip()
    if not wanted:
        return None
    aliases = {wanted}
    if wanted.startswith("wc-"):
        aliases.add(wanted[3:])
    else:
        aliases.add(f"wc-{wanted}")

    data = fetch_schedule(
        start=start,
        days=days,
        timezone_name=timezone_name,
        sports=["wc"],
    )
    for event in data.get("events", []):
        if event.get("id") in aliases or str(event.get("sourceEventId") or "") in aliases:
            return event
    return None
