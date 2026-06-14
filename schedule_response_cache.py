from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cache_maintenance import prune_cache_dir
from sports_sources import fetch_schedule, normalize_schedule_request
from wc_odds import refresh_world_cup_freshness


CACHE_DIR = Path(__file__).resolve().parent / "cache"
SCHEDULE_CACHE_VERSION = "schedule_response_v10"  # bump when "暂无赔率/无赔率" copy or other payload shape changes
SCHEDULE_FRESH_TTL = {
    "live": 30,
    "upcoming": 300,
}
REFRESH_WORKERS = 2

_refresh_executor = ThreadPoolExecutor(max_workers=REFRESH_WORKERS, thread_name_prefix="schedule-refresh")
_refresh_lock = threading.Lock()
_inflight_refreshes: dict[str, Future] = {}


def get_schedule_response(
    *,
    start: str | None,
    days: int,
    timezone_name: str,
    sports: list[str],
) -> dict[str, Any]:
    params = normalize_schedule_request(start, days, timezone_name, sports)
    key = _cache_key(params)
    cached = _cache_get(key)
    if cached:
        age = _cache_age(cached)
        ttl = int(cached.get("ttl", SCHEDULE_FRESH_TTL["upcoming"]))
        if age <= ttl:
            return _with_cache_meta(cached["data"], key, "fresh", age, cached.get("refreshedAt"), False)
        refreshing = _ensure_background_refresh(key, params)
        return _with_cache_meta(cached["data"], key, "stale", age, cached.get("refreshedAt"), refreshing)

    data, refreshed_at, _ = _ensure_refresh_future(key, params).result()
    return _with_cache_meta(data, key, "miss", 0.0, refreshed_at, False)


def refresh_is_inflight(start: str | None, days: int, timezone_name: str, sports: list[str]) -> bool:
    params = normalize_schedule_request(start, days, timezone_name, sports)
    key = _cache_key(params)
    with _refresh_lock:
        future = _inflight_refreshes.get(key)
        return bool(future and not future.done())


def _ensure_background_refresh(key: str, params: dict[str, Any]) -> bool:
    _ensure_refresh_future(key, params)
    return True


def _ensure_refresh_future(key: str, params: dict[str, Any]) -> Future:
    with _refresh_lock:
        current = _inflight_refreshes.get(key)
        if current and not current.done():
            return current
        future = _refresh_executor.submit(_refresh_key, key, copy.deepcopy(params))
        _inflight_refreshes[key] = future
        future.add_done_callback(lambda done: _clear_inflight_refresh(key, done))
        return future


def _clear_inflight_refresh(key: str, future: Future) -> None:
    with _refresh_lock:
        if _inflight_refreshes.get(key) is future:
            _inflight_refreshes.pop(key, None)


def _refresh_key(key: str, params: dict[str, Any]) -> tuple[dict[str, Any], str, int]:
    try:
        data, refreshed_at, ttl = _build_schedule(params)
        if not data.get("error"):
            _cache_set(key, data, ttl=ttl, refreshed_at=refreshed_at)
        return data, refreshed_at, ttl
    except Exception as exc:
        print(f"[schedule-cache] background refresh failed for {key}: {exc}", flush=True)
        return {
            "error": True,
            "message": f"schedule refresh failed: {exc}",
            "httpStatus": 502,
            "retryAfterMs": 30000,
            "sources": {},
            "warnings": [],
        }, datetime.now(timezone.utc).isoformat(), SCHEDULE_FRESH_TTL["upcoming"]


def _build_schedule(params: dict[str, Any]) -> tuple[dict[str, Any], str, int]:
    data = fetch_schedule(
        start=params["start"],
        days=int(params["days"]),
        timezone_name=params["timezone"],
        sports=list(params["sports"]),
    )
    refreshed_at = datetime.now(timezone.utc).isoformat()
    ttl = _schedule_ttl(data)
    return data, refreshed_at, ttl


def _schedule_ttl(data: dict[str, Any]) -> int:
    ttl = SCHEDULE_FRESH_TTL["live"] if data.get("hasLive") else SCHEDULE_FRESH_TTL["upcoming"]
    for event in data.get("events", []):
        if event.get("sport") == "wc":
            freshness = (((event.get("odds") or {}).get("primaryMarket") or {}).get("freshness") or {})
            if freshness.get("freshForSeconds"):
                ttl = min(ttl, int(freshness["freshForSeconds"]))
    now = datetime.now(timezone.utc)
    for event in data.get("events", []):
        if event.get("sport") != "f1" or event.get("status") != "upcoming":
            continue
        start_time = event.get("startTime")
        if not start_time:
            continue
        try:
            start_at = datetime.fromisoformat(str(start_time)).astimezone(timezone.utc)
        except ValueError:
            continue
        seconds_until_start = (start_at - now).total_seconds()
        if 0 < seconds_until_start < ttl:
            ttl = max(1, int(seconds_until_start))
    return ttl


def _with_cache_meta(
    data: dict[str, Any],
    key: str,
    status: str,
    age: float,
    refreshed_at: str | None,
    refreshing: bool,
) -> dict[str, Any]:
    result = copy.deepcopy(data)
    refresh_world_cup_freshness(result)
    rounded_age = round(max(age, 0.0), 3)
    result["cacheStatus"] = status
    result["cacheAge"] = rounded_age
    result["refreshedAt"] = refreshed_at
    result["refreshing"] = refreshing
    result["cache"] = {
        "key": key,
        "status": status,
        "age": rounded_age,
        "refreshedAt": refreshed_at,
        "refreshing": refreshing,
    }
    return result


def _cache_key(params: dict[str, Any]) -> str:
    raw = json.dumps({"version": SCHEDULE_CACHE_VERSION, **params}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _cache_path(key: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
    return CACHE_DIR / f"schedule_response_{safe}.json"


def _cache_get(key: str) -> dict[str, Any] | None:
    path = _cache_path(key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _cache_set(key: str, data: dict[str, Any], ttl: int, refreshed_at: str) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    prune_cache_dir(CACHE_DIR)
    payload = {
        "createdAt": time.time(),
        "refreshedAt": refreshed_at,
        "ttl": ttl,
        "data": data,
    }
    path = _cache_path(key)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _cache_age(cached: dict[str, Any]) -> float:
    return time.time() - float(cached.get("createdAt", 0))
