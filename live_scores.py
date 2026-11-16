"""Low-latency NBA score snapshots shared by the API and SSE clients."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from sports_sources import (
    ESPN_BASE_URL,
    ESPN_TIMEZONE,
    HTTP_TIMEOUT,
    USER_AGENT,
    _get_json,
    _normalize_match_event,
    _espn_query_dates,
)


LIVE_TZ = ZoneInfo("Asia/Shanghai")
LIVE_POLL_SECONDS = 10
IDLE_POLL_SECONDS = 30

_condition = threading.Condition()
_state: dict = {
    "events": [],
    "updatedAt": None,
    "providerFetchedAt": None,
    "error": None,
    "revision": 0,
}
_started = False


def get_snapshot() -> dict:
    with _condition:
        snapshot = dict(_state)
        snapshot["events"] = list(_state["events"])
        snapshot.pop("revision", None)
        return snapshot


def wait_for_update(revision: int, timeout: float = 15.0) -> tuple[int, dict]:
    with _condition:
        _condition.wait_for(lambda: _state["revision"] > revision, timeout=timeout)
        snapshot = dict(_state)
        snapshot["events"] = list(_state["events"])
        return _state["revision"], snapshot


def current_revision() -> int:
    with _condition:
        return int(_state["revision"])


def start_worker() -> None:
    global _started
    with _condition:
        if _started:
            return
        _started = True
    thread = threading.Thread(target=_worker, name="nba-live-scores", daemon=True)
    thread.start()


def _worker() -> None:
    while True:
        started = time.monotonic()
        try:
            events = _fetch_snapshot()
            _publish(events, None)
            has_live = any(event.get("status") == "live" for event in events)
            delay = LIVE_POLL_SECONDS if has_live else IDLE_POLL_SECONDS
        except Exception as exc:
            _publish([], str(exc))
            delay = IDLE_POLL_SECONDS
        elapsed = time.monotonic() - started
        time.sleep(max(1.0, delay - elapsed))


def _fetch_snapshot() -> list[dict]:
    today = datetime.now(LIVE_TZ).date()
    dates = _espn_query_dates(today, today, LIVE_TZ)
    events: list[dict] = []
    seen: set[str] = set()
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        for query_date in dates:
            url = f"{ESPN_BASE_URL}/basketball/nba/scoreboard"
            raw = _get_json(client, url, params={"dates": query_date.strftime("%Y%m%d")})
            for item in raw.get("events") or []:
                event = _normalize_match_event(item, "nba", raw, LIVE_TZ)
                if event["dateKey"] != today.isoformat() or event["id"] in seen:
                    continue
                seen.add(event["id"])
                events.append(event)
    events.sort(key=lambda event: event.get("startTime", ""))
    return events


def _publish(events: list[dict], error: str | None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _condition:
        if events == _state["events"] and error == _state["error"]:
            _state["providerFetchedAt"] = now
            return
        _state["events"] = events
        _state["updatedAt"] = now
        _state["providerFetchedAt"] = now
        _state["error"] = error
        _state["revision"] += 1
        _condition.notify_all()


def encode_sse(snapshot: dict) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    return f"data: {payload}\n\n"
