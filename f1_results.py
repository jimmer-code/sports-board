from __future__ import annotations

import copy
import hashlib
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

import cache_store
from sports_sources import (
    ESPN_F1_SESSION_KEYS,
    HTTP_TIMEOUT,
    USER_AGENT,
    _fetch_espn_f1_season,
    _get_json,
    _normalize_status,
    _parse_espn_datetime,
)


F1_SEASON_CACHE_VERSION = "f1_season_response_v1"
F1_DETAIL_CACHE_VERSION = "f1_detail_v2"
SEASON_TTL = 1800
FINAL_TTL = 30 * 24 * 60 * 60
LIVE_TTL = 30
UPCOMING_TTL = 600
DEFAULT_TIMEZONE = "Asia/Shanghai"
MIN_YEAR = 2005
MAX_YEAR = 2100
WORKERS = 10

CORE_F1_BASE = "https://sports.core.api.espn.com/v2/sports/racing/leagues/f1"
STANDINGS_URL = "https://site.web.api.espn.com/apis/v2/sports/racing/f1/standings"
F1_DETAIL_ID_PATTERN = re.compile(
    r"^f1-(\d+)-(fp1|fp2|fp3|sprintQualy|sprintRace|qualy|race)$"
)
CIRCUIT_ID_PATTERN = re.compile(r"^[0-9]{1,6}$")
CIRCUIT_SVG_DIR = "f1_circuits"
CIRCUIT_SVG_MAX_AGE = 31536000
CIRCUIT_SVG_CACHE_CONTROL = f"public, max-age={CIRCUIT_SVG_MAX_AGE}, immutable"
SESSION_ABBR_TO_KEY = {
    "FP1": "fp1",
    "FP2": "fp2",
    "FP3": "fp3",
    "Qual": "qualy",
    "SS": "sprintQualy",
    "SR": "sprintRace",
    "Race": "race",
}
SESSION_BY_KEY = {
    session_key: {"abbr": abbreviation, "label": label}
    for abbreviation, (session_key, label) in ESPN_F1_SESSION_KEYS.items()
}

class F1ResultsError(Exception):
    """ESPN F1 data could not be fetched or parsed."""


# --------------------------------------------------------------------- Season


def get_f1_season(year: int | str | None = None, timezone_name: str = DEFAULT_TIMEZONE) -> dict[str, Any]:
    season_year = _normalize_year(year)
    tz = _normalize_timezone(timezone_name)
    cache_key = f"{F1_SEASON_CACHE_VERSION}:{season_year}:{tz.key}"
    cache_path = _json_cache_path("f1_season", cache_key)
    cached, age = _read_cache_entry(cache_path)
    if cached is not None:
        return _with_cache_meta(cached, "fresh", age)

    with _http_client() as client:
        season_result = _fetch_espn_f1_season(season_year, tz, client)
        if season_result["source"]["status"] == "error" and not season_result.get("events"):
            raise F1ResultsError(
                f"ESPN F1 season data unavailable: {season_result['source'].get('message', 'failed')}"
            )
        warnings = list(season_result.get("warnings") or [])
        weekends = _group_weekends(season_result.get("events") or [], tz)
        try:
            standings = _fetch_f1_standings(season_year, client)
        except Exception as exc:  # standings are optional; weekend data still useful
            standings = None
            warnings.append(f"f1 standings unavailable: {exc}")

    response = {
        "sport": "f1",
        "year": season_year,
        "source": "espn-f1",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "season": {"year": season_year, "label": f"{season_year} 赛季"},
        "weekends": weekends,
        "standings": standings,
        "warnings": warnings,
    }
    _write_cache(cache_path, response, SEASON_TTL)
    return _with_cache_meta(response, "miss", 0.0)


def _normalize_year(year: int | str | None) -> int:
    if year is None or str(year).strip() == "":
        return datetime.now(timezone.utc).year
    try:
        value = int(str(year).strip())
    except (TypeError, ValueError):
        raise ValueError(f"year must be an integer between {MIN_YEAR} and {MAX_YEAR}") from None
    if value < MIN_YEAR or value > MAX_YEAR:
        raise ValueError(f"year must be between {MIN_YEAR} and {MAX_YEAR}")
    return value


def _normalize_timezone(timezone_name: str) -> ZoneInfo:
    name = str(timezone_name or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        raise ValueError(f"unsupported timezone: {name}") from None


def _group_weekends(events: list[dict[str, Any]], tz: ZoneInfo) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        event_id = str(event.get("f1EventId") or _event_id_from_legacy(event) or "")
        if not event_id:
            continue
        grouped.setdefault(event_id, []).append(event)

    weekends: list[dict[str, Any]] = []
    for event_id, sessions in grouped.items():
        sessions = [session for session in sessions if session.get("sessionKey") or _session_key_from_legacy(session)]
        if not sessions:
            continue
        sessions.sort(key=lambda item: item.get("startTime") or "")
        first = sessions[0]
        round_number = _int_or_none(first.get("round")) or _round_from_legacy(first) or 0
        status = _weekend_status(sessions)
        race = next((item for item in sessions if _session_key(item) == "race"), None)
        weekends.append({
            "id": event_id,
            "round": round_number,
            "name": first.get("f1EventName") or _event_name_from_legacy(first),
            "shortName": first.get("f1EventShortName") or _event_short_name_from_legacy(first),
            "circuit": first.get("circuit"),
            "venue": _weekend_venue(first),
            "dateKey": first.get("dateKey"),
            "startTime": first.get("startTime"),
            "endTime": _normalize_end_time(first.get("f1EventEndTime") or sessions[-1].get("startTime"), tz),
            "status": status,
            "winner": race.get("winner") if race else None,
            "podium": race.get("podium") if race else [],
            "sessions": [_session_summary(session) for session in sessions],
        })
    weekends.sort(key=lambda item: (item.get("round") or 0, item.get("startTime") or ""))
    return weekends


def _session_key(event: dict[str, Any]) -> str | None:
    key = event.get("sessionKey")
    if key:
        return str(key)
    return _session_key_from_legacy(event)


def _session_key_from_legacy(event: dict[str, Any]) -> str | None:
    event_id = str(event.get("id") or "")
    match = re.match(r"^f1-\d+-(\w+)$", event_id)
    return match.group(1) if match else None


def _event_id_from_legacy(event: dict[str, Any]) -> str | None:
    event_id = str(event.get("id") or "")
    match = re.match(r"^f1-(\d+)-\w+$", event_id)
    return match.group(1) if match else None


def _round_from_legacy(event: dict[str, Any]) -> int | None:
    match = re.match(r"^Round\s+(\d+)", str(event.get("stage") or ""))
    return int(match.group(1)) if match else None


def _event_name_from_legacy(event: dict[str, Any]) -> str:
    headline = str(event.get("headline") or "")
    return headline.split(" · ")[0] if headline else "Formula 1"


def _event_short_name_from_legacy(event: dict[str, Any]) -> str:
    return str(event.get("kicker") or _event_name_from_legacy(event))


def _normalize_end_time(value: Any, tz: ZoneInfo) -> str | None:
    if not value:
        return None
    try:
        return _parse_espn_datetime(str(value), tz).isoformat()
    except (TypeError, ValueError):
        return str(value)


def _weekend_venue(event: dict[str, Any]) -> str | None:
    circuit = event.get("circuit")
    city = event.get("f1CircuitCity")
    country = event.get("f1CircuitCountry")
    place = ", ".join(item for item in (city, country) if item) or None
    parts = [item for item in (circuit, place) if item]
    if parts:
        return " · ".join(parts)
    return event.get("venue")


def _weekend_status(sessions: list[dict[str, Any]]) -> str:
    statuses = {session.get("status") for session in sessions}
    if "live" in statuses:
        return "live"
    if statuses == {"final"}:
        return "final"
    return "upcoming"


def _session_summary(event: dict[str, Any]) -> dict[str, Any]:
    session_key = _session_key(event) or ""
    meta = SESSION_BY_KEY.get(session_key, {"abbr": str(event.get("sessionAbbr") or ""), "label": ""})
    return {
        "key": session_key,
        "abbr": meta["abbr"],
        "label": meta["label"],
        "status": event.get("status"),
        "startTime": event.get("startTime"),
        "dateKey": event.get("dateKey"),
        "time": event.get("time"),
        "winner": event.get("winner"),
        "resultsAvailable": bool(event.get("resultsAvailable")),
    }


def _fetch_f1_standings(year: int, client: httpx.Client) -> dict[str, Any]:
    url = f"{STANDINGS_URL}?season={year}"
    raw = _get_json(client, url)
    drivers: list[dict[str, Any]] = []
    constructors: list[dict[str, Any]] = []
    for child in raw.get("children") or []:
        abbreviation = str(child.get("abbreviation") or "").lower()
        entries = ((child.get("standings") or {}).get("entries")) or []
        if "driver" in abbreviation:
            for entry in entries:
                athlete = entry.get("athlete") or {}
                stats = _stat_list_map(entry.get("stats"))
                drivers.append({
                    "rank": _int_or_none(_stat_value(stats, "rank")),
                    "name": athlete.get("displayName"),
                    "shortName": athlete.get("shortName"),
                    "abbreviation": athlete.get("abbreviation"),
                    "country": (athlete.get("flag") or {}).get("alt"),
                    "points": _int_or_none(_stat_value(stats, "championshipPts")),
                })
        elif "constructor" in abbreviation:
            for entry in entries:
                team = entry.get("team") or {}
                stats = _stat_list_map(entry.get("stats"))
                constructors.append({
                    "rank": _int_or_none(_stat_value(stats, "rank")),
                    "name": team.get("displayName") or team.get("name"),
                    "shortName": team.get("shortDisplayName") or team.get("name"),
                    "points": _int_or_none(_stat_value(stats, "points")),
                    "color": team.get("color"),
                })
    drivers.sort(key=lambda item: (item["rank"] is None, item["rank"] or 0))
    constructors.sort(key=lambda item: (item["rank"] is None, item["rank"] or 0))
    return {
        "drivers": [item for item in drivers if item["rank"] is not None][:10],
        "constructors": [item for item in constructors if item["rank"] is not None][:10],
    }


# --------------------------------------------------------------------- Detail


def parse_f1_detail_id(event_id: str) -> tuple[int, str]:
    match = F1_DETAIL_ID_PATTERN.match(str(event_id or "").strip())
    if not match:
        raise ValueError("id must look like f1-<eventId>-<sessionKey>")
    return int(match.group(1)), match.group(2)


def get_f1_detail(event_id: str) -> dict[str, Any]:
    event_number, session_key = parse_f1_detail_id(event_id)
    cache_key = f"{F1_DETAIL_CACHE_VERSION}:{event_number}:{session_key}"
    cache_path = _json_cache_path("f1_results", cache_key)
    cached, age = _read_cache_entry(cache_path)
    if cached is not None:
        return _with_cache_meta(cached, "fresh", age)

    tz = ZoneInfo(DEFAULT_TIMEZONE)
    with _http_client() as client:
        core_event = _load_core_event(client, event_number)
        competition = _find_session_competition(core_event, session_key)
        if competition is None:
            raise F1ResultsError(f"session {session_key} not found for F1 event {event_number}")
        status = _load_session_status(client, competition)
        circuit = _load_circuit(client, core_event)
        session_meta = _build_session_meta(competition, session_key, tz)

        if status == "final" and competition.get("competitors"):
            summary, results = _build_final_session(client, competition)
        else:
            summary, results = None, []

    ttl = _ttl_for_status(status)
    _write_cache(_event_cache_path(event_number), core_event, ttl)
    response = {
        "sport": "f1",
        "id": str(event_id),
        "source": "espn-core",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "session": session_meta,
        "event": {
            "id": str(core_event.get("id") or event_number),
            "name": core_event.get("name"),
            "circuit": circuit.get("fullName") if circuit else None,
            "city": (circuit.get("address") or {}).get("city") if circuit else None,
            "country": (circuit.get("address") or {}).get("country") if circuit else None,
            **circuit_metadata(circuit),
        },
        "summary": summary,
        "results": results,
    }
    _write_cache(cache_path, response, ttl)
    return _with_cache_meta(response, "miss", 0.0)


def _find_session_competition(core_event: dict[str, Any], session_key: str) -> dict[str, Any] | None:
    for competition in core_event.get("competitions") or []:
        abbreviation = str((competition.get("type") or {}).get("abbreviation") or "").strip()
        if SESSION_ABBR_TO_KEY.get(abbreviation) == session_key:
            return competition
    return None


def _build_session_meta(competition: dict[str, Any], session_key: str, tz: ZoneInfo) -> dict[str, Any]:
    start_dt = _parse_espn_datetime(competition.get("date"), tz)
    abbreviation = str((competition.get("type") or {}).get("abbreviation") or "")
    meta = SESSION_BY_KEY.get(session_key, {"abbr": abbreviation, "label": ""})
    return {
        "key": session_key,
        "abbr": meta["abbr"],
        "label": meta["label"],
        "startTime": start_dt.isoformat(),
        "dateKey": start_dt.date().isoformat(),
        "time": start_dt.strftime("%H:%M"),
    }


def _build_final_session(
    client: httpx.Client,
    competition: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    competition_stats = _load_competition_statistics(client, competition)
    competitors = competition.get("competitors") or []

    def fetch_row(competitor: dict[str, Any]) -> dict[str, Any]:
        try:
            return _build_result_row(client, competition, competitor)
        except Exception:
            return _build_result_row(client, competition, competitor, allow_network=False)

    if competitors:
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(competitors))) as executor:
            rows = list(executor.map(fetch_row, competitors))
    else:
        rows = []

    rows.sort(key=lambda row: (row.get("position") is None, row.get("position") or 0))
    _attach_gaps(rows)

    stats_map = {str(stat.get("name")): stat for stat in ((competition_stats or {}).get("stats") or [])}
    winner = next((row for row in rows if row.get("position") == 1), None)
    summary = {
        "laps": _int_or_none(_stat_value(stats_map, "laps")) or None,
        "length": _int_or_none(_stat_value(stats_map, "length")) or None,
        "classified": sum(1 for row in rows if row.get("status") == "Classified"),
        "winner": winner.get("driver") if winner else None,
        "winnerTeam": winner.get("team") if winner else None,
    }
    cleaned = [{key: value for key, value in row.items() if not key.startswith("_")} for row in rows]
    return summary, cleaned


def _build_result_row(
    client: httpx.Client,
    competition: dict[str, Any],
    competitor: dict[str, Any],
    allow_network: bool = True,
) -> dict[str, Any]:
    competition_id = str(competition.get("id") or "")
    driver_id = str(competitor.get("id") or "")
    stats: dict[str, Any] = {}
    status_payload: dict[str, Any] = {}
    athlete: dict[str, Any] = {}
    if allow_network and driver_id:
        stats = _load_ref_json(
            client,
            _competitor_ref(competitor, "statistics"),
            f"driver_stats:{competition_id}:{driver_id}",
            FINAL_TTL,
        )
        athlete = _load_ref_json(
            client,
            _competitor_ref(competitor, "athlete"),
            f"athlete:{driver_id}",
            FINAL_TTL,
        )
    stats_map = _stats_map(stats)
    vehicle = competitor.get("vehicle") or {}
    flag = athlete.get("flag") or {}
    position = _int_or_none(competitor.get("order"))
    if position is None:
        position = _int_or_none(_stat_value(stats_map, "place"))
    total_ms = _float_or_none(_stat_value(stats_map, "totalTime"))
    if total_ms is not None and total_ms > 0:
        # A finishing time means the driver was classified; skip the per-driver
        # status request entirely (saves one request for every classified car).
        status_text: str | None = "Classified"
    else:
        # Only DNFs, lapped cars and drivers without a time need their status.
        if allow_network and driver_id:
            status_payload = _load_ref_json(
                client,
                _competitor_ref(competitor, "status"),
                f"driver_status:{competition_id}:{driver_id}",
                FINAL_TTL,
            )
        status_text = status_payload.get("displayValue")
        if status_text is None:
            status_text = ((status_payload.get("type") or {}).get("shortDetail")) if status_payload else None
    return {
        "position": position,
        "startPosition": _int_or_none(competitor.get("startOrder")),
        "driver": athlete.get("displayName"),
        "shortName": athlete.get("shortName"),
        "country": flag.get("alt"),
        "team": vehicle.get("manufacturer"),
        "number": vehicle.get("number"),
        "status": status_text,
        "laps": _int_or_none(_stat_value(stats_map, "lapsCompleted")),
        "time": _display_stat(stats_map, "totalTime"),
        "points": _int_or_none(_stat_value(stats_map, "championshipPts")) or None,
        "_total_ms": total_ms,
        "_behind_ms": _float_or_none(_stat_value(stats_map, "behindTime")),
    }


def _attach_gaps(rows: list[dict[str, Any]]) -> None:
    winner_ms = None
    for row in rows:
        if row.get("position") == 1 and row.get("_total_ms"):
            winner_ms = row["_total_ms"]
            break
    if winner_ms is None:
        totals = [row["_total_ms"] for row in rows if row.get("_total_ms")]
        winner_ms = min(totals) if totals else None
    for row in rows:
        if row.get("position") == 1:
            row["gap"] = "-"
            continue
        behind = row.get("_behind_ms")
        if behind is not None and behind > 0:
            row["gap"] = _format_gap(behind)
            continue
        total = row.get("_total_ms")
        if total is not None and winner_ms is not None and total >= winner_ms:
            row["gap"] = _format_gap(total - winner_ms)
        else:
            row["gap"] = None


def _format_gap(gap_ms: float) -> str:
    seconds = gap_ms / 1000
    if seconds < 60:
        return f"+{seconds:.3f}"
    minutes = int(seconds // 60)
    remainder = seconds - minutes * 60
    return f"+{minutes}:{remainder:06.3f}"


# ----------------------------------------------------------- core API loaders


def _competitor_ref(competitor: dict[str, Any], field: str) -> str | None:
    value = competitor.get(field)
    if isinstance(value, dict):
        ref = value.get("$ref")
        return str(ref) if ref else None
    return None


def _load_core_event(client: httpx.Client, event_number: int) -> dict[str, Any]:
    cache_path = _event_cache_path(event_number)
    payload = cache_store.read(cache_path)
    if payload:
        age = cache_store.age_seconds(payload)
        if age <= float(payload.get("ttl", UPCOMING_TTL)):
            data = payload.get("data")
            if isinstance(data, dict):
                return data
    url = f"{CORE_F1_BASE}/events/{event_number}"
    try:
        return _get_json(client, url)
    except httpx.HTTPError as exc:
        raise F1ResultsError(f"upstream F1 event request failed: {exc}") from exc


def _load_session_status(client: httpx.Client, competition: dict[str, Any]) -> str:
    competition_id = str(competition.get("id") or "")
    cache_path = _json_cache_path("f1_results", f"session_status:{competition_id}")
    payload = cache_store.read(cache_path)
    if payload:
        age = cache_store.age_seconds(payload)
        if age <= float(payload.get("ttl", UPCOMING_TTL)):
            status = payload.get("status")
            if status in {"final", "live", "upcoming"}:
                return status
    status_ref = (competition.get("status") or {}).get("$ref")
    if not status_ref:
        return "upcoming"
    try:
        raw_status = _get_json(client, status_ref)
    except httpx.HTTPError as exc:
        raise F1ResultsError(f"upstream F1 session status request failed: {exc}") from exc
    status = _normalize_status(raw_status)
    _write_cache(cache_path, {"status": status}, _ttl_for_status(status))
    return status


def _load_circuit(client: httpx.Client, core_event: dict[str, Any]) -> dict[str, Any]:
    circuit_ref = (core_event.get("circuit") or {}).get("$ref")
    if not circuit_ref:
        circuit = core_event.get("circuit")
        return circuit if isinstance(circuit, dict) else {}
    return _load_circuit_by_id(client, _ref_id(circuit_ref))


def _load_circuit_by_id(client: httpx.Client, circuit_id: str) -> dict[str, Any]:
    """Load the ESPN core circuit JSON (30d cache, stale fallback on failure)."""
    cache_path = _json_cache_path("f1_results", f"circuit:{circuit_id}")
    payload = cache_store.read(cache_path)
    stale_data: dict[str, Any] | None = None
    if payload:
        data = payload.get("data")
        if isinstance(data, dict):
            age = cache_store.age_seconds(payload)
            if age <= float(payload.get("ttl", FINAL_TTL)):
                return data
            stale_data = data
    url = f"{CORE_F1_BASE}/circuits/{circuit_id}"
    try:
        circuit = _get_json(client, url)
    except httpx.HTTPError as exc:
        if stale_data is not None:
            return stale_data
        raise F1ResultsError(f"upstream F1 circuit request failed: {exc}") from exc
    if not isinstance(circuit, dict):
        raise F1ResultsError(f"invalid F1 circuit payload for {circuit_id}")
    _write_cache(cache_path, circuit, FINAL_TTL)
    return circuit


def circuit_metadata(circuit: dict[str, Any] | None) -> dict[str, Any]:
    """Derive the K1 circuit fields from an already-cached circuit payload."""
    circuit = circuit if isinstance(circuit, dict) else {}
    circuit_id = str(circuit.get("id") or "")
    return {
        "circuitId": circuit_id or None,
        "circuitLength": circuit.get("length"),
        "circuitDistance": circuit.get("distance"),
        "circuitLaps": _int_or_none(circuit.get("laps")),
        "circuitTurns": _int_or_none(circuit.get("turns")),
        "circuitDirection": circuit.get("direction"),
        "circuitType": circuit.get("type"),
        "circuitMapUrl": f"/api/f1/circuit/{circuit_id}.svg" if CIRCUIT_ID_PATTERN.match(circuit_id) else None,
    }


def validate_circuit_id(circuit_id: str) -> str:
    value = str(circuit_id or "").strip()
    if not CIRCUIT_ID_PATTERN.match(value):
        raise ValueError("circuitId must be 1-6 digits")
    return value


def get_circuit_svg(circuit_id: str) -> Path:
    """Return the cached circuit SVG, downloading it once from the ESPN diagram."""
    value = validate_circuit_id(circuit_id)
    path = circuit_svg_path(value)
    if path.is_file() and path.stat().st_size > 0:
        return path
    with _http_client() as client:
        circuit = _load_circuit_by_id(client, value)
        svg_url = _circuit_svg_href(circuit)
        if not svg_url:
            raise F1ResultsError(f"no circuit diagram available for circuit {value}")
        content = _fetch_circuit_svg(client, svg_url)
    _write_atomic(path, content)
    return path


def circuit_svg_path(circuit_id: str) -> Path:
    directory = cache_store.CACHE_DIR / CIRCUIT_SVG_DIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{circuit_id}.svg"


def _circuit_svg_href(circuit: dict[str, Any]) -> str | None:
    candidates: list[str] = []
    for diagram in circuit.get("diagrams") or []:
        if not isinstance(diagram, dict):
            continue
        href = str(diagram.get("href") or "").strip()
        if not href:
            continue
        rel = {str(item).lower() for item in diagram.get("rel") or []}
        if "circuit" not in rel or "circuit-info" in rel or "day" in rel:
            continue
        candidates.append(href)
    for href in candidates:
        if href.split("?")[0].lower().endswith(".svg"):
            return href
    return candidates[0] if candidates else None


def _fetch_circuit_svg(client: httpx.Client, url: str) -> bytes:
    try:
        response = client.get(url)
        response.raise_for_status()
        content = response.content
    except httpx.HTTPError as exc:
        raise F1ResultsError(f"upstream circuit map request failed: {exc}") from exc
    if not content:
        raise F1ResultsError("upstream circuit map is empty")
    head = content.lstrip(b"\xef\xbb\xbf \t\r\n")[:1024].decode("utf-8", "ignore").lower()
    if not (head.startswith("<?xml") or head.startswith("<svg") or "<svg" in head):
        raise F1ResultsError("upstream circuit map is not an SVG")
    return content


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def _load_competition_statistics(client: httpx.Client, competition: dict[str, Any]) -> dict[str, Any]:
    stats_ref = (competition.get("statistics") or {}).get("$ref")
    if not stats_ref:
        return {}
    competition_id = str(competition.get("id") or _ref_id(stats_ref))
    raw = _load_ref_json(client, stats_ref, f"session_stats:{competition_id}", FINAL_TTL)
    categories = raw.get("categories") or []
    return next((item for item in categories if item.get("name") == "general"), {})


def _load_ref_json(client: httpx.Client, ref: str | None, cache_key: str, ttl: int) -> dict[str, Any]:
    if not ref:
        return {}
    cache_path = _json_cache_path("f1_results", cache_key)
    payload = cache_store.read(cache_path)
    if payload:
        age = cache_store.age_seconds(payload)
        if age <= float(payload.get("ttl", ttl)) and isinstance(payload.get("data"), dict):
            return payload["data"]
    try:
        data = _get_json(client, ref)
    except httpx.HTTPError:
        return {}
    if isinstance(data, dict):
        _write_cache(cache_path, data, ttl)
        return data
    return {}


def _ref_id(ref: str) -> str:
    path = str(ref).split("?")[0].rstrip("/")
    return path.rsplit("/", 1)[-1]


# --------------------------------------------------------------------- utils


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT})


def _json_cache_path(prefix: str, key: str):
    if prefix != "f1_results":
        return cache_store.cache_path(prefix, key)
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
    directory = cache_store.CACHE_DIR / "f1_results"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{safe}_{digest}.json"


def _event_cache_path(event_number: int):
    path = cache_store.CACHE_DIR / "f1_events"
    path.mkdir(parents=True, exist_ok=True)
    return path / f"{event_number}.json"


def _read_cache_entry(path) -> tuple[dict[str, Any] | None, float]:
    payload = cache_store.read(path)
    if not payload:
        return None, 0.0
    age = cache_store.age_seconds(payload)
    if age > float(payload.get("ttl", 0)):
        return None, age
    data = payload.get("data")
    return (data, age) if isinstance(data, dict) else (None, age)


def _write_cache(path, data: dict[str, Any], ttl: int) -> None:
    cache_store.write(path, {"createdAt": time.time(), "ttl": ttl, "data": data})


def _with_cache_meta(data: dict[str, Any], status: str, age: float) -> dict[str, Any]:
    result = copy.deepcopy(data)
    result["cacheStatus"] = status
    result["cacheAge"] = round(max(age, 0.0), 3)
    return result


def _ttl_for_status(status: str) -> int:
    if status == "final":
        return FINAL_TTL
    if status == "live":
        return LIVE_TTL
    return UPCOMING_TTL


def _stat_list_map(stats: Any) -> dict[str, Any]:
    """ESPN standings entries carry a flat list of stat dicts."""
    if isinstance(stats, dict):
        return stats
    return {
        str(stat["name"]): stat
        for stat in stats or []
        if isinstance(stat, dict) and stat.get("name")
    }


def _stats_map(stats: Any) -> dict[str, Any]:
    """Flatten ESPN driver statistics (``splits.categories[].stats``) into a
    stat-name map; a plain name map is returned as-is."""
    if not isinstance(stats, dict):
        return {}
    splits = stats.get("splits")
    if not isinstance(splits, dict):
        return stats
    result: dict[str, Any] = {}
    for category in splits.get("categories") or []:
        for stat in category.get("stats") or []:
            if isinstance(stat, dict) and stat.get("name"):
                result[str(stat["name"])] = stat
    return result


def _stat_value(stats: dict[str, Any], name: str) -> Any:
    stat = stats.get(name)
    return stat.get("value") if isinstance(stat, dict) else None


def _display_stat(stats: dict[str, Any], name: str) -> str | None:
    stat = stats.get(name)
    if not isinstance(stat, dict):
        return None
    value = stat.get("displayValue")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
