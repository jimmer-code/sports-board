"""OpenF1-backed F1 Pit Wall data and deterministic strategy calculations.

The module deliberately keeps the strategy engine independent from Flask.  The
HTTP layer only normalizes OpenF1's public JSON feeds, caches those responses,
and hands plain dictionaries to the engine.  Historical sessions are cached
for a long time while live feeds use a short TTL and stale-on-error fallback.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable

import httpx

import cache_store
from sports_sources import HTTP_TIMEOUT, USER_AGENT


OPENF1_BASE = "https://api.openf1.org/v1"
PITWALL_CACHE_VERSION = "f1_pitwall_v1"
PITWALL_CACHE_DIR = "f1_pitwall"
HISTORICAL_TTL = 30 * 24 * 60 * 60
SESSION_TTL = 300
LIVE_TTL = 8
TELEMETRY_TTL = 5
DEFAULT_PIT_LOSS_SECONDS = 22.0
MAX_SESSIONS = 40
MAX_TRACK_POINTS = 240
MAX_TELEMETRY_POINTS = 101
DRIVER_NUMBER_PATTERN = re.compile(r"^\d{1,3}$")
SESSION_KEY_PATTERN = re.compile(r"^\d{1,9}$")


class PitwallError(Exception):
    """OpenF1 or Pit Wall data could not be loaded."""


_FOCUS_LOCK = threading.Lock()
_FOCUS_STATE: dict[str, Any] = {
    "session_key": None,
    "lap": None,
    "focus_driver": None,
    "mode": "replay",
    "pit_loss_seconds": None,
    "updated_at": None,
}


# ---------------------------------------------------------------------------
# Transport and disk cache


def _http_client() -> httpx.Client:
    # httpx trust_env=True is intentional.  It honors HTTP_PROXY/HTTPS_PROXY
    # and lets local deployments use the same proxy setup as other sources.
    timeout = httpx.Timeout(
        connect=min(float(getattr(HTTP_TIMEOUT, "connect", 8.0) or 8.0), 8.0),
        read=min(float(getattr(HTTP_TIMEOUT, "read", 18.0) or 18.0), 18.0),
        write=min(float(getattr(HTTP_TIMEOUT, "write", 18.0) or 18.0), 18.0),
        pool=min(float(getattr(HTTP_TIMEOUT, "pool", 8.0) or 8.0), 8.0),
    )
    return httpx.Client(
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        trust_env=True,
    )


def _cache_directory() -> Path:
    directory = cache_store.CACHE_DIR / PITWALL_CACHE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _cache_file(resource: str, params: dict[str, Any]) -> Path:
    query = "&".join(f"{key}={params[key]}" for key in sorted(params))
    key = f"{PITWALL_CACHE_VERSION}:{resource}:{query}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:14]
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)[:160]
    return _cache_directory() / f"{safe}_{digest}.json"


def _read_cached(resource: str, params: dict[str, Any]) -> tuple[Any, float] | None:
    path = _cache_file(resource, params)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or "data" not in payload:
            return None
        created = float(payload.get("createdAt", 0))
        age = max(0.0, time.time() - created)
        return payload["data"], age
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _write_cached(resource: str, params: dict[str, Any], data: Any, ttl: float) -> None:
    path = _cache_file(resource, params)
    payload = {
        "version": PITWALL_CACHE_VERSION,
        "createdAt": time.time(),
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "ttl": ttl,
        "resource": resource,
        "params": params,
        "data": data,
    }
    temporary = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _query_params(params: dict[str, Any] | None) -> dict[str, Any]:
    return {key: value for key, value in (params or {}).items() if value not in (None, "")}


def _as_records(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "sessions", "drivers", "laps", "stints", "pit_stops"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        return [payload]
    return []


def _request_json(client: httpx.Client, resource: str, params: dict[str, Any]) -> Any:
    url = f"{OPENF1_BASE}/{resource.lstrip('/')}"
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            response = client.get(url, params=params)
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 2:
                    retry_after = response.headers.get("Retry-After")
                    try:
                        delay = min(2.0, max(0.15, float(retry_after or 0.3)))
                    except ValueError:
                        delay = 0.3 * (attempt + 1)
                    time.sleep(delay)
                    continue
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            if attempt < 2 and isinstance(exc, httpx.TransportError):
                time.sleep(0.25 * (attempt + 1))
                continue
            raise PitwallError(f"OpenF1 {resource} request failed: {exc}") from exc
    raise PitwallError(f"OpenF1 {resource} request failed: {last_error}")


def _fetch_resource(
    resource: str,
    params: dict[str, Any] | None = None,
    *,
    ttl: float,
    allow_stale: bool = True,
) -> tuple[Any, str, float]:
    query = _query_params(params)
    cached = _read_cached(resource, query)
    if cached is not None:
        data, age = cached
        if age <= ttl:
            return data, "cache", age

    try:
        with _http_client() as client:
            data = _request_json(client, resource, query)
        _write_cached(resource, query, data, ttl)
        return data, "openf1", 0.0
    except Exception as exc:
        if cached is not None and allow_stale:
            return cached[0], "cache", cached[1]
        if isinstance(exc, PitwallError):
            raise
        raise PitwallError(f"OpenF1 {resource} request failed: {exc}") from exc


def _fetch_many(
    resources: dict[str, tuple[str, dict[str, Any], float]],
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Fetch independent resources concurrently and preserve stale fallback."""

    data: dict[str, Any] = {}
    sources: list[str] = []
    warnings: list[str] = []

    def fetch(item: tuple[str, tuple[str, dict[str, Any], float]]) -> tuple[str, Any, str]:
        name, (resource, params, ttl) = item
        payload, source, _age = _fetch_resource(resource, params, ttl=ttl)
        return name, payload, source

    with ThreadPoolExecutor(max_workers=min(8, max(1, len(resources)))) as executor:
        futures = [executor.submit(fetch, item) for item in resources.items()]
        for future in as_completed(futures):
            try:
                name, payload, source = future.result()
            except Exception as exc:
                name = "unknown"
                warnings.append(str(exc))
                continue
            data[name] = payload
            sources.append(source)
    return data, sources, warnings


# ---------------------------------------------------------------------------
# Normalization helpers


def _float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    try:
        if value is None or value == "":
            return None
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _timestamp(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _iso(value: Any) -> str | None:
    timestamp = _timestamp(value)
    if timestamp is None:
        return str(value) if value else None
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def _session_status(raw: dict[str, Any]) -> str:
    status = str(raw.get("status") or raw.get("session_status") or "").lower()
    if "live" in status or "progress" in status:
        return "live"
    if "complete" in status or "finish" in status or "final" in status:
        return "final"
    start = _timestamp(raw.get("date_start"))
    end = _timestamp(raw.get("date_end"))
    now = time.time()
    if start is not None and now < start:
        return "upcoming"
    if end is not None and now > end:
        return "final"
    if start is not None and now >= start:
        fallback_duration = 2 * 60 * 60 if str(raw.get("session_name", "")).lower() == "race" else 90 * 60
        if now <= start + fallback_duration:
            return "live"
        return "final"
    return "upcoming"


def _normalize_session(raw: dict[str, Any]) -> dict[str, Any]:
    session_key = _int(raw.get("session_key")) or raw.get("session_key")
    name = str(raw.get("session_name") or raw.get("session_type") or "Session")
    return {
        "session_key": session_key,
        "meeting_key": _int(raw.get("meeting_key")) or raw.get("meeting_key"),
        "meeting_name": raw.get("meeting_name") or raw.get("meeting_official_name") or "",
        "session_name": name,
        "session_type": raw.get("session_type") or name,
        "circuit_short_name": raw.get("circuit_short_name") or "",
        "country_code": raw.get("country_code") or "",
        "year": _int(raw.get("year")),
        "date_start": _iso(raw.get("date_start")),
        "date_end": _iso(raw.get("date_end")),
        "status": _session_status(raw),
    }


def _enrich_session_meeting(session: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    meeting_key = session.get("meeting_key")
    if meeting_key in (None, ""):
        return session, None
    try:
        payload, source, _age = _fetch_resource("meetings", {"meeting_key": meeting_key}, ttl=HISTORICAL_TTL)
    except PitwallError:
        return session, None
    records = _as_records(payload)
    if not records:
        return session, source
    meeting = records[0]
    enriched = dict(session)
    enriched["meeting_name"] = meeting.get("meeting_name") or meeting.get("meeting_official_name") or enriched.get("meeting_name") or ""
    enriched["circuit_short_name"] = meeting.get("circuit_short_name") or enriched.get("circuit_short_name") or ""
    enriched["country_code"] = meeting.get("country_code") or enriched.get("country_code") or ""
    return enriched, source


def _driver_number(value: Any) -> int | None:
    return _int(value)


def _driver_key(value: Any) -> str:
    number = _driver_number(value)
    return str(number) if number is not None else str(value or "").strip().upper()


def _driver_lookup(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for raw in records:
        number = _driver_number(raw.get("driver_number"))
        if number is None:
            continue
        acronym = raw.get("name_acronym") or raw.get("name_acronym") or ""
        first = str(raw.get("first_name") or "").strip()
        last = str(raw.get("last_name") or "").strip()
        full_name = raw.get("full_name") or " ".join(part for part in (first, last) if part) or acronym or f"#{number}"
        result[str(number)] = {
            "driver_number": number,
            "acronym": str(acronym).upper(),
            "full_name": full_name,
            "team_name": raw.get("team_name") or "",
            "country_code": raw.get("country_code") or "",
            "headshot_url": raw.get("headshot_url"),
        }
    return result


def _latest_records(records: Iterable[dict[str, Any]], field: str = "date", cutoffs: dict[str, float] | None = None) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    latest_timestamp: dict[str, float] = {}
    for raw in records:
        number = _driver_number(raw.get("driver_number"))
        if number is None:
            continue
        key = str(number)
        stamp = _timestamp(raw.get(field)) or _timestamp(raw.get("date_start")) or 0.0
        cutoff = (cutoffs or {}).get(key)
        if cutoff is not None and stamp > cutoff:
            continue
        if key not in latest or stamp >= latest_timestamp.get(key, -1):
            latest[key] = raw
            latest_timestamp[key] = stamp
    return latest


def _lap_records(records: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for raw in records:
        number = _driver_number(raw.get("driver_number"))
        lap = _int(raw.get("lap_number"))
        if number is None or lap is None:
            continue
        grouped.setdefault(str(number), []).append(raw)
    for values in grouped.values():
        values.sort(key=lambda row: _int(row.get("lap_number")) or 0)
    return grouped


def _stint_for(records: list[dict[str, Any]], lap: int) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for raw in records:
        start = _int(raw.get("lap_start"))
        end = _int(raw.get("lap_end"))
        if start is not None and lap >= start and (end is None or lap <= end):
            candidates.append(raw)
    if not candidates:
        return None
    return max(candidates, key=lambda row: _int(row.get("lap_start")) or 0)


def _stints_by_driver(records: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for raw in records:
        number = _driver_number(raw.get("driver_number"))
        if number is None:
            continue
        grouped.setdefault(str(number), []).append(raw)
    return grouped


def _latest_position_map(records: Iterable[dict[str, Any]], cutoffs: dict[str, float] | None = None) -> dict[str, dict[str, Any]]:
    return _latest_records(records, cutoffs=cutoffs)


def _latest_interval_map(records: Iterable[dict[str, Any]], cutoffs: dict[str, float] | None = None) -> dict[str, dict[str, Any]]:
    return _latest_records(records, cutoffs=cutoffs)


def _lap_cutoffs(data: dict[str, Any], lap: int) -> dict[str, float]:
    cutoffs: dict[str, float] = {}
    for row in _as_records(data.get("laps")):
        number = _driver_number(row.get("driver_number"))
        lap_number = _int(row.get("lap_number"))
        if number is None or lap_number is None or lap_number > lap:
            continue
        start = _timestamp(row.get("date_start"))
        duration = _float(row.get("lap_duration"))
        if start is None:
            continue
        end = start + max(0.0, duration or 0.0)
        key = str(number)
        cutoffs[key] = max(cutoffs.get(key, 0.0), end)
    return cutoffs


def _last_lap_values(records: list[dict[str, Any]], current_lap: int) -> tuple[float | None, float | None, int | None]:
    available = [row for row in records if (_int(row.get("lap_number")) or 0) <= current_lap]
    durations = [_float(row.get("lap_duration")) for row in available]
    durations = [value for value in durations if value is not None and value > 0]
    last = durations[-1] if durations else None
    best = min(durations) if durations else None
    lap = _int(available[-1].get("lap_number")) if available else None
    return last, best, lap


def _lap_window(data: dict[str, Any], driver_number: Any, lap: int) -> tuple[str, str] | None:
    target = _driver_number(driver_number)
    if target is None or lap <= 0:
        return None
    records = [
        row for row in _as_records(data.get("laps"))
        if _driver_number(row.get("driver_number")) == target and _int(row.get("lap_number")) == lap
    ]
    if not records:
        return None
    start = _timestamp(records[0].get("date_start"))
    duration = _float(records[0].get("lap_duration"))
    if start is None:
        return None
    end = start + max(20.0, min(180.0, (duration or 100.0) + 2.0))
    return (
        datetime.fromtimestamp(start, timezone.utc).isoformat(),
        datetime.fromtimestamp(end, timezone.utc).isoformat(),
    )


def _latest_race_control(records: Iterable[dict[str, Any]]) -> str:
    values = list(records)
    if not values:
        return "GREEN"
    values.sort(key=lambda row: _timestamp(row.get("date")) or 0.0)
    latest = values[-1]
    flag = str(latest.get("flag") or latest.get("category") or "").strip().upper()
    message = str(latest.get("message") or "").strip().upper()
    if flag:
        return flag
    if "SAFETY CAR" in message:
        return "SC"
    if "VIRTUAL" in message:
        return "VSC"
    return "GREEN"


def _session_from_records(records: list[dict[str, Any]], session_key: str) -> dict[str, Any]:
    if records:
        return _normalize_session(records[0])
    return {
        "session_key": _int(session_key) or session_key,
        "meeting_key": None,
        "meeting_name": "",
        "session_name": "Race",
        "session_type": "Race",
        "circuit_short_name": "",
        "country_code": "",
        "year": None,
        "date_start": None,
        "date_end": None,
        "status": "final",
    }


# ---------------------------------------------------------------------------
# Session discovery and bundle loading


def get_sessions(year: int | str | None = None) -> dict[str, Any]:
    years: list[int] = []
    if year not in (None, ""):
        value = _int(year)
        if value is None or value < 2018 or value > 2100:
            raise ValueError("year must be an integer between 2018 and 2100")
        years = [value]
    else:
        current = datetime.now(timezone.utc).year
        years = [current, current - 1]

    all_sessions: list[dict[str, Any]] = []
    sources: list[str] = []
    warnings: list[str] = []
    for value in years:
        try:
            payload, source, _age = _fetch_resource("sessions", {"year": value}, ttl=SESSION_TTL)
        except PitwallError as exc:
            warnings.append(str(exc))
            continue
        sources.append(source)
        normalized = [_normalize_session(row) for row in _as_records(payload)]
        try:
            meetings_payload, meetings_source, _meetings_age = _fetch_resource("meetings", {"year": value}, ttl=HISTORICAL_TTL)
            meetings = {
                str(_int(row.get("meeting_key")) or row.get("meeting_key")): row
                for row in _as_records(meetings_payload)
            }
            for item in normalized:
                meeting = meetings.get(str(item.get("meeting_key")))
                if meeting:
                    item["meeting_name"] = meeting.get("meeting_name") or meeting.get("meeting_official_name") or item.get("meeting_name") or ""
                    item["circuit_short_name"] = meeting.get("circuit_short_name") or item.get("circuit_short_name") or ""
                    item["country_code"] = meeting.get("country_code") or item.get("country_code") or ""
            sources.append(meetings_source)
        except PitwallError as exc:
            warnings.append(str(exc))
        all_sessions.extend(normalized)

    unique: dict[str, dict[str, Any]] = {}
    for session in all_sessions:
        key = str(session.get("session_key") or "")
        if key:
            unique[key] = session
    sessions = sorted(
        unique.values(),
        key=lambda row: _timestamp(row.get("date_start")) or 0.0,
        reverse=True,
    )[:MAX_SESSIONS]
    if not sessions:
        raise PitwallError("OpenF1 sessions are unavailable")
    source = "cache" if sources and all(item == "cache" for item in sources) else "openf1"
    return {"ok": True, "source": source, "sessions": sessions, "warnings": warnings, "updated_at": datetime.now(timezone.utc).isoformat()}


def _find_session(session_key: str | int | None) -> tuple[dict[str, Any], str]:
    if session_key not in (None, ""):
        key = str(session_key).strip()
        if not SESSION_KEY_PATTERN.match(key):
            raise ValueError("session_key must be a numeric OpenF1 session key")
        payload, source, _age = _fetch_resource("sessions", {"session_key": key}, ttl=SESSION_TTL)
        records = _as_records(payload)
        if records:
            return _enrich_session_meeting(_normalize_session(records[0]))
        # Some OpenF1 mirrors do not expose session_key filtering.  Search the
        # season response as a fallback without making the caller know.
        sessions = get_sessions().get("sessions", [])
        for item in sessions:
            if str(item.get("session_key")) == key:
                return item, "cache"
        raise PitwallError(f"OpenF1 session {key} was not found")

    sessions = get_sessions().get("sessions", [])
    preferred = [item for item in sessions if str(item.get("session_name", "")).lower() in {"race", "sprint"}]
    pool = preferred or sessions
    live = [item for item in pool if item.get("status") == "live"]
    final = [item for item in pool if item.get("status") == "final"]
    upcoming = [item for item in pool if item.get("status") == "upcoming"]
    chosen = (live or final or upcoming or pool)[0]
    return chosen, "cache" if chosen else "openf1"


def _session_source(session: dict[str, Any], sources: list[str]) -> str:
    if sources and all(source == "cache" for source in sources):
        return "cache"
    return "openf1-live" if session.get("status") == "live" else "openf1-replay"


def _load_bundle(session: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    session_key = str(session.get("session_key"))
    ttl = LIVE_TTL if session.get("status") == "live" else HISTORICAL_TTL
    resources = {
        "drivers": ("drivers", {"session_key": session_key}, ttl),
        "laps": ("laps", {"session_key": session_key}, ttl),
        "stints": ("stints", {"session_key": session_key}, ttl),
        "pit": ("pit", {"session_key": session_key}, ttl),
        "intervals": ("intervals", {"session_key": session_key}, ttl),
        "position": ("position", {"session_key": session_key}, ttl),
        "race_control": ("race_control", {"session_key": session_key}, ttl),
    }
    data, sources, warnings = _fetch_many(resources)
    data["session"] = session
    return data, sources, warnings


def _current_lap(data: dict[str, Any]) -> int:
    laps = _as_records(data.get("laps"))
    current = max((_int(row.get("lap_number")) or 0 for row in laps), default=0)
    return current


def _total_laps(data: dict[str, Any], current_lap: int) -> int:
    session = data.get("session") or {}
    for key in ("total_laps", "laps"):
        value = _int(session.get(key))
        if value and value > 0:
            return value
    return current_lap


def _pit_loss_seconds(pit_records: Iterable[dict[str, Any]], override: Any = None) -> float:
    explicit = _float(override)
    if explicit is not None and 5.0 <= explicit <= 60.0:
        return round(explicit, 1)
    stationary = [
        value
        for value in (_float(row.get("pit_duration")) for row in pit_records)
        if value is not None and 1.0 <= value <= 60.0
    ]
    if stationary:
        # OpenF1's pit_duration is stationary time.  Add a conservative
        # pit-lane transit component to estimate total race-time loss.
        return round(max(14.0, min(35.0, median(stationary) + 16.0)), 1)
    return DEFAULT_PIT_LOSS_SECONDS


def _build_leaderboard(data: dict[str, Any], lap: int) -> list[dict[str, Any]]:
    drivers = _driver_lookup(_as_records(data.get("drivers")))
    laps_by_driver = _lap_records(_as_records(data.get("laps")))
    stints_by_driver = _stints_by_driver(_as_records(data.get("stints")))
    cutoffs = _lap_cutoffs(data, lap)
    positions = _latest_position_map(_as_records(data.get("position")), cutoffs=cutoffs)
    intervals = _latest_interval_map(_as_records(data.get("intervals")), cutoffs=cutoffs)
    numbers = set(drivers) | set(laps_by_driver) | set(positions) | set(intervals)
    rows: list[dict[str, Any]] = []
    for key in numbers:
        driver = drivers.get(key) or {
            "driver_number": _int(key),
            "acronym": f"#{key}",
            "full_name": f"Driver {key}",
            "team_name": "",
        }
        position_record = positions.get(key, {})
        interval_record = intervals.get(key, {})
        position = _int(position_record.get("position")) or _int(interval_record.get("position"))
        last_lap, best_lap, _last_lap_number = _last_lap_values(laps_by_driver.get(key, []), lap)
        stint = _stint_for(stints_by_driver.get(key, []), lap)
        tyre_age = _int(stint.get("tyre_age_at_start")) if stint else None
        stint_start = _int(stint.get("lap_start")) if stint else None
        if tyre_age is not None and stint_start is not None:
            tyre_age += max(0, lap - stint_start)
        row = {
            **driver,
            "position": position,
            "gap_to_leader_s": _float(interval_record.get("gap_to_leader")),
            "interval_s": _float(interval_record.get("interval")),
            "compound": (stint or {}).get("compound") or "—",
            "tyre_age_laps": tyre_age,
            "last_lap_s": round(last_lap, 3) if last_lap is not None else None,
            "best_lap_s": round(best_lap, 3) if best_lap is not None else None,
        }
        rows.append(row)
    rows.sort(key=lambda row: (row.get("position") is None, row.get("position") or 999, row.get("driver_number") or 999))
    assigned_positions: set[int] = set()
    next_position = 1
    for row in rows:
        provider_position = _int(row.get("position"))
        if provider_position is None or provider_position <= 0 or provider_position in assigned_positions:
            while next_position in assigned_positions:
                next_position += 1
            row["position"] = next_position
        assigned_positions.add(int(row["position"]))
        next_position = max(next_position, int(row["position"]) + 1)
    for index, row in enumerate(rows):
        ahead = rows[index - 1] if index > 0 else None
        behind = rows[index + 1] if index + 1 < len(rows) else None
        row["driver_ahead"] = ahead.get("driver_number") if ahead else None
        row["driver_behind"] = behind.get("driver_number") if behind else None
        row["interval_ahead_s"] = row.get("interval_s") if ahead else None
        if ahead and row.get("gap_to_leader_s") is not None and ahead.get("gap_to_leader_s") is not None:
            row["interval_ahead_s"] = round(max(0.0, row["gap_to_leader_s"] - ahead["gap_to_leader_s"]), 3)
        row["interval_behind_s"] = None
        if behind and row.get("gap_to_leader_s") is not None and behind.get("gap_to_leader_s") is not None:
            row["interval_behind_s"] = round(max(0.0, behind["gap_to_leader_s"] - row["gap_to_leader_s"]), 3)
    return rows


def _driver_matches(row: dict[str, Any], selector: Any) -> bool:
    if selector in (None, ""):
        return False
    value = str(selector).strip().upper()
    return value in {
        str(row.get("driver_number") or ""),
        str(row.get("acronym") or "").upper(),
        str(row.get("full_name") or "").upper(),
    }


def _select_driver(rows: list[dict[str, Any]], selector: Any) -> dict[str, Any]:
    for row in rows:
        if _driver_matches(row, selector):
            return row
    return rows[0] if rows else {
        "driver_number": None,
        "acronym": "—",
        "full_name": "暂无车手",
        "team_name": "",
        "position": None,
        "gap_to_leader_s": None,
        "interval_ahead_s": None,
        "driver_ahead": None,
        "interval_behind_s": None,
        "driver_behind": None,
        "compound": "—",
        "tyre_age_laps": None,
        "last_lap_s": None,
        "best_lap_s": None,
    }


def _strategy_simulation(
    rows: list[dict[str, Any]],
    focus: dict[str, Any],
    pit_loss: float,
    lap: int,
    total_laps: int,
) -> dict[str, Any]:
    if not rows or focus.get("position") is None:
        return {
            "if_pit_now_position": None,
            "rejoin_behind_driver": None,
            "rejoin_gap_to_behind_s": None,
            "rejoin_ahead_of_driver": None,
            "rejoin_gap_to_ahead_s": None,
            "undercut_viable": False,
            "overcut_viable": False,
            "recommended_call": "等待更多数据",
            "summary_zh": "暂无足够遥测，保持观察。",
        }
    current_position = int(focus["position"])
    current_gap = _float(focus.get("gap_to_leader_s")) or 0.0
    projected_gap = current_gap + pit_loss
    predicted = current_position
    for row in rows:
        if row.get("position", 999) <= current_position:
            continue
        gap = _float(row.get("gap_to_leader_s"))
        if gap is not None and gap <= projected_gap + 0.15:
            predicted += 1
    predicted = min(len(rows), predicted)
    ahead = rows[predicted - 2] if predicted >= 2 and predicted - 2 < len(rows) else None
    behind = rows[predicted] if predicted < len(rows) else None
    ahead_gap = _float(ahead.get("gap_to_leader_s")) if ahead else None
    behind_gap = _float(behind.get("gap_to_leader_s")) if behind else None
    gap_ahead = round(max(0.0, projected_gap - ahead_gap), 1) if ahead_gap is not None else None
    gap_behind = round(max(0.0, behind_gap - projected_gap), 1) if behind_gap is not None else None
    tyre_age = _int(focus.get("tyre_age_laps")) or 0
    interval_ahead = _float(focus.get("interval_ahead_s"))
    interval_behind = _float(focus.get("interval_behind_s"))
    undercut = bool(ahead and tyre_age >= 8 and interval_ahead is not None and interval_ahead <= pit_loss + 4.0)
    overcut = bool(behind and tyre_age <= 12 and interval_behind is not None and interval_behind >= pit_loss + 1.5)
    if undercut and predicted < current_position + 2:
        call = "本圈进站"
        summary = f"本圈进站，预计 P{predicted} 出站，前车差距 {gap_ahead or 0:.1f}s。"
    elif overcut and lap < max(1, total_laps - 3):
        call = "延后一圈"
        summary = f"延后一圈，保持赛道，后车窗口 {interval_behind or 0:.1f}s。"
    elif predicted > current_position:
        call = "暂缓进站"
        summary = f"暂缓进站，当前进站将落到 P{predicted}，先清理交通。"
    else:
        call = "保持策略"
        summary = f"保持策略，P{current_position} 进站窗口可接受。"
    return {
        "if_pit_now_position": predicted,
        "rejoin_behind_driver": behind.get("driver_number") if behind else None,
        "rejoin_gap_to_behind_s": gap_behind,
        "rejoin_ahead_of_driver": ahead.get("driver_number") if ahead else None,
        "rejoin_gap_to_ahead_s": gap_ahead,
        "undercut_viable": undercut,
        "overcut_viable": overcut,
        "recommended_call": call,
        "summary_zh": summary,
    }


def _focus_state() -> dict[str, Any]:
    with _FOCUS_LOCK:
        return dict(_FOCUS_STATE)


def set_focus(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("focus payload must be a JSON object")
    session_key = str(payload.get("session_key") or "").strip()
    if not session_key or not SESSION_KEY_PATTERN.match(session_key):
        raise ValueError("session_key must be a numeric OpenF1 session key")
    mode = str(payload.get("mode") or "replay").strip().lower()
    if mode not in {"live", "replay"}:
        raise ValueError("mode must be live or replay")
    lap = _int(payload.get("lap"))
    if lap is None or lap < 0:
        raise ValueError("lap must be a non-negative integer")
    focus_driver = payload.get("focus_driver")
    if focus_driver in (None, ""):
        raise ValueError("focus_driver is required")
    pit_loss = _float(payload.get("pit_loss_seconds"))
    if pit_loss is not None and not 5.0 <= pit_loss <= 60.0:
        raise ValueError("pit_loss_seconds must be between 5 and 60")
    with _FOCUS_LOCK:
        _FOCUS_STATE.update({
            "session_key": session_key,
            "lap": lap,
            "focus_driver": str(focus_driver),
            "mode": mode,
            "pit_loss_seconds": round(pit_loss, 1) if pit_loss is not None else None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        return dict(_FOCUS_STATE)


def _session_payload(session: dict[str, Any], current_lap: int, total_laps: int, track_status: str) -> dict[str, Any]:
    return {
        "session_key": session.get("session_key"),
        "meeting_name": session.get("meeting_name") or "",
        "session_name": session.get("session_name") or "",
        "circuit_short_name": session.get("circuit_short_name") or "",
        "year": session.get("year"),
        "status": session.get("status") or "upcoming",
        "current_lap": current_lap,
        "total_laps": total_laps,
        "track_status": track_status,
    }


# ---------------------------------------------------------------------------
# Public strategy, replay and telemetry APIs


def get_strategy(
    session_key: str | int | None = None,
    driver: str | int | None = None,
    lap: str | int | None = None,
    pit_loss_seconds: float | str | None = None,
) -> dict[str, Any]:
    session, session_source = _find_session(session_key)
    data, sources, warnings = _load_bundle(session)
    current_lap = _current_lap(data)
    total_laps = _total_laps(data, current_lap)
    requested_lap = _int(lap)
    if lap not in (None, "") and (requested_lap is None or requested_lap < 0):
        raise ValueError("lap must be a non-negative integer")
    if pit_loss_seconds not in (None, ""):
        explicit_pit_loss = _float(pit_loss_seconds)
        if explicit_pit_loss is None or not 5.0 <= explicit_pit_loss <= 60.0:
            raise ValueError("pit_loss_seconds must be between 5 and 60")
    selected_lap = max(0, min(requested_lap if requested_lap is not None else current_lap, total_laps or current_lap or 1))
    rows = _build_leaderboard(data, selected_lap or current_lap)
    state = _focus_state()
    focus_selector = driver if driver not in (None, "") else state.get("focus_driver")
    focus = _select_driver(rows, focus_selector)
    pit_loss = _pit_loss_seconds(_as_records(data.get("pit")), pit_loss_seconds if pit_loss_seconds is not None else state.get("pit_loss_seconds"))
    control = _latest_race_control(_as_records(data.get("race_control")))
    total = total_laps or current_lap
    simulation = _strategy_simulation(rows, focus, pit_loss, selected_lap or current_lap, total)
    source = _session_source(session, [session_source, *sources])
    result = {
        "ok": True,
        "source": source,
        "session": _session_payload(session, current_lap, total, control),
        "pit_loss_seconds": pit_loss,
        "focus_driver": {
            "driver_number": focus.get("driver_number"),
            "acronym": focus.get("acronym"),
            "full_name": focus.get("full_name"),
            "team_name": focus.get("team_name"),
            "position": focus.get("position"),
            "gap_to_leader_s": focus.get("gap_to_leader_s"),
            "interval_ahead_s": focus.get("interval_ahead_s"),
            "driver_ahead": focus.get("driver_ahead"),
            "interval_behind_s": focus.get("interval_behind_s"),
            "driver_behind": focus.get("driver_behind"),
            "compound": focus.get("compound"),
            "tyre_age_laps": focus.get("tyre_age_laps"),
            "last_lap_s": focus.get("last_lap_s"),
            "best_lap_s": focus.get("best_lap_s"),
        },
        "pit_rejoin_simulation": simulation,
        "leaderboard_top10": rows[:10],
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "warnings": warnings,
    }
    return result


def _downsample(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if len(records) <= limit:
        return records
    step = (len(records) - 1) / (limit - 1)
    return [records[round(index * step)] for index in range(limit)]


def _location_distance(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(records, key=lambda row: _timestamp(row.get("date")) or 0.0)
    if not ordered:
        return []
    total = 0.0
    previous: tuple[float, float] | None = None
    for row in ordered:
        x = _float(row.get("x"))
        y = _float(row.get("y"))
        if x is not None and y is not None and previous is not None:
            total += math.hypot(x - previous[0], y - previous[1])
        if x is not None and y is not None:
            previous = (x, y)
        row["_distance"] = total
    if total <= 0:
        total = max(1.0, float(len(ordered) - 1))
        for index, row in enumerate(ordered):
            row["_distance"] = float(index)
    for row in ordered:
        row["distance_pct"] = round(100.0 * float(row.get("_distance", 0.0)) / total, 2)
    return ordered


def _nearest_location(locations: list[dict[str, Any]], timestamp: float | None) -> dict[str, Any] | None:
    if not locations:
        return None
    if timestamp is None:
        return locations[-1]
    best = min(locations, key=lambda row: abs((_timestamp(row.get("date")) or timestamp) - timestamp))
    return best


def _telemetry_series(car_data: list[dict[str, Any]], locations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    locs = _location_distance(locations)
    points: list[dict[str, Any]] = []
    for raw in sorted(car_data, key=lambda row: _timestamp(row.get("date")) or 0.0):
        loc = _nearest_location(locs, _timestamp(raw.get("date")))
        points.append({
            "distance_pct": round(float(loc.get("distance_pct", 0.0)), 2) if loc else None,
            "speed_kph": _float(raw.get("speed")),
            "throttle_pct": _float(raw.get("throttle")),
            "brake_pct": _float(raw.get("brake")),
            "gear": _int(raw.get("gear", raw.get("n_gear"))),
            "drs": _int(raw.get("drs")),
        })
    points = [point for point in points if point["distance_pct"] is not None]
    if len(points) <= MAX_TELEMETRY_POINTS:
        return points
    bins: dict[int, dict[str, Any]] = {}
    for point in points:
        bucket = min(100, max(0, round(float(point["distance_pct"]))))
        bins[bucket] = point
    return [bins[key] for key in sorted(bins)]


def get_telemetry(
    session_key: str | int | None,
    driver_a: str | int | None = None,
    driver_b: str | int | None = None,
    lap: str | int | None = None,
) -> dict[str, Any]:
    requested_lap = _int(lap)
    if lap not in (None, "") and (requested_lap is None or requested_lap < 0):
        raise ValueError("lap must be a non-negative integer")
    session, session_source = _find_session(session_key)
    data, sources, warnings = _load_bundle(session)
    rows = _build_leaderboard(data, requested_lap or _current_lap(data))
    selected_a = _select_driver(rows, driver_a)
    selected_b = _select_driver(rows, driver_b if driver_b not in (None, "") else rows[1].get("driver_number") if len(rows) > 1 else None)
    numbers = {
        "a": selected_a.get("driver_number"),
        "b": selected_b.get("driver_number"),
    }
    resources: dict[str, tuple[str, dict[str, Any], float]] = {}
    ttl = LIVE_TTL if session.get("status") == "live" else HISTORICAL_TTL
    for label, number in numbers.items():
        if number is None:
            continue
        params = {"session_key": str(session["session_key"]), "driver_number": number}
        window = _lap_window(data, number, requested_lap or _current_lap(data))
        if window:
            # OpenF1's filter syntax is ``date>=`` / ``date<=``.  httpx
            # supplies the equals sign that separates the query key/value,
            # therefore the key itself contains only the encoded comparator.
            params["date>"] = window[0]
            params["date<"] = window[1]
        resources[f"car_{label}"] = ("car_data", params, ttl)
        resources[f"location_{label}"] = ("location", params, ttl)
    telemetry, telemetry_sources, telemetry_warnings = _fetch_many(resources)
    series_a = _telemetry_series(_as_records(telemetry.get("car_a")), _as_records(telemetry.get("location_a")))
    series_b = _telemetry_series(_as_records(telemetry.get("car_b")), _as_records(telemetry.get("location_b")))
    by_a = {round(float(point["distance_pct"] or 0)): point for point in series_a}
    by_b = {round(float(point["distance_pct"] or 0)): point for point in series_b}
    comparison: list[dict[str, Any]] = []
    for distance in sorted(set(by_a) | set(by_b)):
        a = by_a.get(distance, {})
        b = by_b.get(distance, {})
        speed_a = _float(a.get("speed_kph"))
        speed_b = _float(b.get("speed_kph"))
        comparison.append({
            "distance_pct": distance,
            "speed_delta_kph": round(speed_a - speed_b, 1) if speed_a is not None and speed_b is not None else None,
            "throttle_delta_pct": round((_float(a.get("throttle_pct")) or 0.0) - (_float(b.get("throttle_pct")) or 0.0), 1) if a and b else None,
        })
    source = _session_source(session, [session_source, *sources, *telemetry_sources])
    return {
        "ok": True,
        "source": source,
        "session": _session_payload(session, _current_lap(data), _total_laps(data, _current_lap(data)), _latest_race_control(_as_records(data.get("race_control")))),
        "lap": requested_lap or _current_lap(data),
        "driver_a": {**selected_a, "samples": series_a},
        "driver_b": {**selected_b, "samples": series_b},
        "comparison": comparison,
        "warnings": [*warnings, *telemetry_warnings],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def _track_payload(session: dict[str, Any], rows: list[dict[str, Any]], data: dict[str, Any], lap: int) -> tuple[dict[str, Any], list[str], list[str]]:
    numbers = [row.get("driver_number") for row in rows if row.get("driver_number") is not None][:20]
    ttl = LIVE_TTL if session.get("status") == "live" else HISTORICAL_TTL
    resources: dict[str, tuple[str, dict[str, Any], float]] = {}
    for number in numbers:
        params = {"session_key": str(session["session_key"]), "driver_number": number}
        window = _lap_window(data, number, lap)
        if window:
            params["date>"] = window[0]
            params["date<"] = window[1]
        resources[f"location_{number}"] = ("location", params, ttl)
    locations, sources, warnings = _fetch_many(resources)
    track_source = sources
    track_points: list[dict[str, Any]] = []
    car_points: list[dict[str, Any]] = []
    chosen_track: list[dict[str, Any]] = []
    for row in rows:
        number = row.get("driver_number")
        records = _location_distance(_as_records(locations.get(f"location_{number}")))
        if records and not chosen_track:
            chosen_track = records
        latest = records[-1] if records else None
        if latest:
            car_points.append({
                "driver_number": number,
                "acronym": row.get("acronym"),
                "position": row.get("position"),
                "x": _float(latest.get("x")),
                "y": _float(latest.get("y")),
                "distance_pct": latest.get("distance_pct"),
            })
    for point in _downsample(chosen_track, MAX_TRACK_POINTS):
        track_points.append({
            "x": _float(point.get("x")),
            "y": _float(point.get("y")),
            "distance_pct": point.get("distance_pct"),
        })
    return {"points": track_points, "cars": car_points, "lap": lap}, track_source, warnings


def get_replay(session_key: str | int | None = None) -> dict[str, Any]:
    session, session_source = _find_session(session_key)
    data, sources, warnings = _load_bundle(session)
    current_lap = _current_lap(data)
    total_laps = _total_laps(data, current_lap)
    rows = _build_leaderboard(data, current_lap)
    track, track_sources, track_warnings = _track_payload(session, rows, data, current_lap)
    source = _session_source(session, [session_source, *sources, *track_sources])
    return {
        "ok": True,
        "source": source,
        "session": _session_payload(session, current_lap, total_laps, _latest_race_control(_as_records(data.get("race_control")))),
        "drivers": _as_records(data.get("drivers")),
        "leaderboard": rows,
        "track": track,
        "race_control": _downsample(_as_records(data.get("race_control")), 80),
        "warnings": [*warnings, *track_warnings],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

