from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cache_maintenance import prune_cache_dir


CACHE_DIR = Path(__file__).resolve().parent / "cache"
SOURCE_KEY = "espn-scoreboard"
SNAPSHOT_VERSION = "wc_odds_snapshot_v1"
EXPECTED_THREE_WAY = ("home", "draw", "away")
ONE_PROVIDER_NOTICE = {
    "code": "source_limited",
    "severity": "info",
    "message": "当前只观察到一个赔率来源。",
    "source": SOURCE_KEY,
}

_snapshot_lock = threading.Lock()


def normalize_espn_odds(
    raw_event: dict[str, Any],
    competition: dict[str, Any],
    normalized_event: dict[str, Any],
    *,
    captured_at: str | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Normalize ESPN soccer moneyline odds into the public World Cup contract."""
    captured_at = captured_at or _now_iso()
    notices: list[dict[str, Any]] = []
    odds_items = competition.get("odds") or raw_event.get("odds") or []
    if not isinstance(odds_items, list) or not odds_items:
        notices.append(_notice(
            "odds_missing",
            "info",
            "数据源暂时没有提供当前赔率。",
            updated_at=captured_at,
        ))
        return None, notices

    raw_odds = next((item for item in odds_items if isinstance(item, dict)), None)
    if not raw_odds:
        notices.append(_notice(
            "odds_missing",
            "info",
            "数据源返回了赔率字段，但暂时无法安全读取。",
            updated_at=captured_at,
        ))
        return None, notices

    provider = raw_odds.get("provider") or {}
    provider_key = _slug(provider.get("displayName") or provider.get("name") or provider.get("id") or "espn-provider")
    provider_name = provider.get("displayName") or provider.get("name") or "Observed ESPN provider"
    market_type = _detect_market_type(normalized_event, raw_odds)
    market_label = "90-minute result" if market_type == "three_way_result" else "team to advance"

    outcomes = _build_moneyline_outcomes(raw_odds, normalized_event, market_type)
    complete = _expected_outcomes_present(outcomes, market_type)
    overround = None
    if complete:
        total_probability = sum(
            float(item.get("rawImpliedProbability") or 0)
            for item in outcomes
        )
        if total_probability > 0:
            overround = total_probability - 1
            for outcome in outcomes:
                outcome["marginAdjustedProbability"] = (
                    float(outcome["rawImpliedProbability"]) / total_probability
                )
    elif outcomes:
        notices.append(_notice(
            "odds_partial",
            "warning",
            "这个市场缺少至少一个结果，暂时不能计算调整后概率。",
            updated_at=captured_at,
        ))
    else:
        notices.append(_notice(
            "odds_missing",
            "info",
            "暂时没有可读取的主胜/平局/客胜赔率。",
            updated_at=captured_at,
        ))
        return None, notices

    primary_market = {
        "snapshotId": _snapshot_id(normalized_event.get("id"), provider_key, market_type, captured_at),
        "eventId": normalized_event.get("id"),
        "providerKey": provider_key,
        "providerName": provider_name,
        "sourceKey": SOURCE_KEY,
        "marketType": market_type,
        "marketLabel": market_label,
        "capturedAt": captured_at,
        "sourceUpdatedAt": raw_odds.get("lastUpdated") or raw_odds.get("updatedAt"),
        "startsAt": normalized_event.get("startTime"),
        "outcomes": outcomes,
        "freshness": freshness_state(
            normalized_event.get("startTime"),
            normalized_event.get("status"),
            captured_at=captured_at,
        ),
        "rawSourceRef": f"{SOURCE_KEY}:{raw_event.get('id') or competition.get('id')}",
    }
    if overround is not None:
        primary_market["overround"] = overround

    if market_type == "team_to_advance":
        notices.append(_notice(
            "market_ambiguous",
            "warning",
            "这看起来像晋级市场，不是普通 90 分钟赛果市场。",
            updated_at=captured_at,
        ))

    odds_analysis = {
        "primaryMarket": primary_market,
        "secondaryMarkets": [],
        "beginnerHelp": beginner_help(),
    }
    _apply_movement_and_persist(primary_market)
    notices.append({**ONE_PROVIDER_NOTICE, "updatedAt": captured_at})
    return odds_analysis, notices


def american_to_decimal(value: Any) -> float | None:
    odds = _parse_american(value)
    if odds is None or odds == 0:
        return None
    if odds > 0:
        return 1 + odds / 100
    return 1 + 100 / abs(odds)


def implied_probability_from_american(value: Any) -> float | None:
    decimal = american_to_decimal(value)
    if not decimal:
        return None
    return 1 / decimal


def refresh_world_cup_freshness(data: dict[str, Any]) -> dict[str, Any]:
    """Recompute freshness for cached schedule responses before returning them."""
    for event in data.get("events", []):
        if event.get("sport") != "wc":
            continue
        _refresh_event_freshness(event)
    for events in (data.get("eventsByDay") or {}).values():
        if not isinstance(events, list):
            continue
        for event in events:
            if event.get("sport") == "wc":
                _refresh_event_freshness(event)
    return data


def freshness_state(
    starts_at: str | None,
    status: str | None,
    *,
    captured_at: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now_dt = now or datetime.now(timezone.utc)
    captured_dt = _parse_datetime(captured_at) or now_dt
    start_dt = _parse_datetime(starts_at)
    age = max(0, int((now_dt - captured_dt).total_seconds()))
    fresh_for, stale_after, usable_until = freshness_thresholds(start_dt, status, now_dt)
    state = "fresh"
    if age > stale_after:
        state = "stale"
    return {
        "state": state,
        "capturedAt": captured_dt.isoformat(),
        "ageSeconds": age,
        "freshForSeconds": fresh_for,
        "staleAfterSeconds": stale_after,
        "usableUntilSeconds": usable_until,
    }


def freshness_thresholds(
    starts_at: datetime | None,
    status: str | None,
    now: datetime | None = None,
) -> tuple[int, int, int]:
    if status == "live":
        return 60, 180, 15 * 60
    now_dt = now or datetime.now(timezone.utc)
    if starts_at:
        seconds_until_start = (starts_at.astimezone(timezone.utc) - now_dt).total_seconds()
        if seconds_until_start <= 6 * 3600:
            return 60, 180, 15 * 60
        if seconds_until_start <= 48 * 3600:
            return 5 * 60, 15 * 60, 6 * 3600
    return 30 * 60, 2 * 3600, 24 * 3600


def beginner_help() -> list[dict[str, str]]:
    return [
        {
            "term": "American odds",
            "summary": "A minus number means the market favorite; a plus number means the payout is larger because the outcome is less expected.",
        },
        {
            "term": "Implied probability",
            "summary": "The odds converted into a rough percentage before removing the bookmaker margin.",
        },
        {
            "term": "Bookmaker margin",
            "summary": "The extra percentage built into the market; adjusted probabilities remove it so outcomes are easier to compare.",
        },
        {
            "term": "90-minute result",
            "summary": "Soccer's normal market for regulation time: home win, draw, or away win.",
        },
        {
            "term": "Movement",
            "summary": "How the market probability changed compared with a previous local snapshot or the opening number.",
        },
    ]


def strip_betting_links(value: Any) -> Any:
    if isinstance(value, list):
        return [strip_betting_links(item) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            lower = str(key).lower()
            if lower in {"link", "links", "href", "tracking", "betslip", "preurl"}:
                continue
            cleaned[key] = strip_betting_links(item)
        return cleaned
    return value


def _build_moneyline_outcomes(
    raw_odds: dict[str, Any],
    event: dict[str, Any],
    market_type: str,
) -> list[dict[str, Any]]:
    moneyline = raw_odds.get("moneyline") or {}
    mapping = (
        ("home", event.get("home") or event.get("homeTeam") or {}, moneyline.get("home")),
        ("draw", {"name": "Draw", "code": "DRAW"}, moneyline.get("draw") or raw_odds.get("drawOdds")),
        ("away", event.get("away") or event.get("awayTeam") or {}, moneyline.get("away")),
    )
    if market_type == "team_to_advance":
        mapping = (
            ("advance_home", event.get("home") or event.get("homeTeam") or {}, moneyline.get("home")),
            ("advance_away", event.get("away") or event.get("awayTeam") or {}, moneyline.get("away")),
        )

    outcomes: list[dict[str, Any]] = []
    for outcome_key, team, raw_market in mapping:
        current = _extract_current_odds(raw_market)
        decimal = american_to_decimal(current)
        raw_probability = implied_probability_from_american(current)
        if current is None or decimal is None or raw_probability is None:
            continue
        label = "Draw" if outcome_key == "draw" else f"{team.get('name') or team.get('code') or outcome_key} win"
        if outcome_key.startswith("advance_"):
            label = f"{team.get('name') or team.get('code') or outcome_key} advance"
        outcome: dict[str, Any] = {
            "outcomeKey": outcome_key,
            "label": label,
            "teamId": None if outcome_key == "draw" else team.get("code"),
            "americanOdds": current,
            "decimalOdds": round(decimal, 6),
            "rawImpliedProbability": round(raw_probability, 6),
        }
        open_odds = _extract_open_odds(raw_market)
        if open_odds is not None:
            outcome["openOdds"] = open_odds
        outcomes.append(outcome)
    return outcomes


def _expected_outcomes_present(outcomes: list[dict[str, Any]], market_type: str) -> bool:
    expected = ("advance_home", "advance_away") if market_type == "team_to_advance" else EXPECTED_THREE_WAY
    keys = {item.get("outcomeKey") for item in outcomes}
    return all(item in keys for item in expected)


def _detect_market_type(event: dict[str, Any], raw_odds: dict[str, Any]) -> str:
    text = " ".join([
        str(event.get("stage") or ""),
        str(event.get("headline") or ""),
        str(raw_odds.get("details") or ""),
    ]).lower()
    if "advance" in text or "to qualify" in text:
        return "team_to_advance"
    return "three_way_result"


def _apply_movement_and_persist(primary_market: dict[str, Any]) -> None:
    event_id = str(primary_market.get("eventId") or "unknown")
    provider_key = str(primary_market.get("providerKey") or "provider")
    market_type = str(primary_market.get("marketType") or "market")
    path = _snapshot_path(event_id, provider_key, market_type)
    current = _snapshot_payload(primary_market)
    previous = None
    with _snapshot_lock:
        cached = _read_snapshot(path)
        snapshots = list(cached.get("snapshots") or []) if cached else []
        if snapshots:
            previous = snapshots[-1]
        _attach_movement(primary_market, previous)
        snapshots.append(current)
        snapshots = snapshots[-200:]
        payload = {
            "version": SNAPSHOT_VERSION,
            "eventId": event_id,
            "providerKey": provider_key,
            "providerName": primary_market.get("providerName"),
            "marketType": market_type,
            "updatedAt": _now_iso(),
            "snapshots": snapshots,
        }
        CACHE_DIR.mkdir(exist_ok=True)
        prune_cache_dir(CACHE_DIR)
        tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def _attach_movement(primary_market: dict[str, Any], previous: dict[str, Any] | None) -> None:
    previous_by_key = {
        item.get("outcomeKey"): item
        for item in (previous or {}).get("outcomes", [])
        if isinstance(item, dict)
    }
    source_open = _open_baseline(primary_market)
    for outcome in primary_market.get("outcomes") or []:
        current_probability = outcome.get("marginAdjustedProbability")
        if current_probability is None:
            continue
        baseline = previous_by_key.get(outcome.get("outcomeKey"))
        baseline_name = "previous_snapshot"
        baseline_captured_at = (previous or {}).get("capturedAt")
        if not baseline or baseline.get("marginAdjustedProbability") is None:
            baseline = source_open.get(outcome.get("outcomeKey"))
            baseline_name = "source_open"
            baseline_captured_at = "source open"
        if not baseline or baseline.get("marginAdjustedProbability") is None:
            continue
        baseline_probability = float(baseline["marginAdjustedProbability"])
        delta_points = (float(current_probability) - baseline_probability) * 100
        if abs(delta_points) < 0.25:
            direction = "flat"
        elif delta_points > 0:
            direction = "toward"
        else:
            direction = "away"
        outcome["movement"] = {
            "baseline": baseline_name,
            "baselineCapturedAt": baseline_captured_at,
            "currentProbability": round(float(current_probability), 6),
            "baselineProbability": round(baseline_probability, 6),
            "deltaProbabilityPoints": round(delta_points, 2),
            "direction": direction,
            "favoriteChanged": _favorite_changed(primary_market, previous),
            "label": _movement_label(outcome.get("label"), direction, delta_points, baseline_name),
        }
        if baseline_name == "previous_snapshot":
            outcome["previousOdds"] = baseline.get("americanOdds")


def _open_baseline(primary_market: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    for outcome in primary_market.get("outcomes") or []:
        if "openOdds" not in outcome:
            continue
        probability = implied_probability_from_american(outcome["openOdds"])
        if probability is None:
            continue
        raw.append({
            "outcomeKey": outcome.get("outcomeKey"),
            "americanOdds": outcome["openOdds"],
            "rawImpliedProbability": probability,
        })
    if not raw or len(raw) != len(primary_market.get("outcomes") or []):
        return {}
    total = sum(item["rawImpliedProbability"] for item in raw)
    if total <= 0:
        return {}
    return {
        item["outcomeKey"]: {
            **item,
            "marginAdjustedProbability": item["rawImpliedProbability"] / total,
        }
        for item in raw
    }


def _favorite_changed(primary_market: dict[str, Any], previous: dict[str, Any] | None) -> bool:
    if not previous:
        return False
    return _favorite_key(primary_market.get("outcomes") or []) != _favorite_key(previous.get("outcomes") or [])


def _favorite_key(outcomes: list[dict[str, Any]]) -> str | None:
    scored = [
        item for item in outcomes
        if item.get("marginAdjustedProbability") is not None
    ]
    if not scored:
        return None
    return max(scored, key=lambda item: float(item["marginAdjustedProbability"])).get("outcomeKey")


def _movement_label(label: str | None, direction: str, delta_points: float, baseline: str) -> str:
    base = "since last snapshot" if baseline == "previous_snapshot" else "since open"
    if direction == "flat":
        return f"{label or 'This outcome'} is mostly unchanged {base}"
    word = "toward" if direction == "toward" else "away from"
    return f"Market moved {word} {label or 'this outcome'} by {abs(delta_points):.1f} pts {base}"


def _snapshot_payload(primary_market: dict[str, Any]) -> dict[str, Any]:
    return {
        "capturedAt": primary_market.get("capturedAt"),
        "outcomes": [
            {
                key: outcome.get(key)
                for key in (
                    "outcomeKey",
                    "americanOdds",
                    "decimalOdds",
                    "rawImpliedProbability",
                    "marginAdjustedProbability",
                )
                if outcome.get(key) is not None
            }
            for outcome in primary_market.get("outcomes") or []
        ],
        "overround": primary_market.get("overround"),
    }


def _read_snapshot(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _snapshot_path(event_id: str, provider_key: str, market_type: str) -> Path:
    safe = _slug(f"{event_id}_{provider_key}_{market_type}")
    return CACHE_DIR / f"wc_odds_snapshot_{safe}.json"


def _snapshot_id(event_id: Any, provider_key: str, market_type: str, captured_at: str) -> str:
    raw = json.dumps([event_id, provider_key, market_type, captured_at], sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _refresh_event_freshness(event: dict[str, Any]) -> None:
    primary = ((event.get("odds") or {}).get("primaryMarket") or {})
    if not primary:
        return
    primary["freshness"] = freshness_state(
        event.get("startTime") or primary.get("startsAt"),
        event.get("status"),
        captured_at=primary.get("capturedAt"),
    )
    if primary["freshness"].get("state") == "stale":
        notices = event.setdefault("dataQuality", [])
        if not any(item.get("code") == "odds_stale" for item in notices):
            notices.append(_notice(
                "odds_stale",
                "warning",
                "赔率已经过期，市场解读需要更谨慎。",
                updated_at=primary.get("capturedAt"),
            ))
        if event.get("analysis"):
            event["analysis"]["confidence"] = "stale"


def _extract_current_odds(raw_market: Any) -> int | None:
    if isinstance(raw_market, dict):
        for path in (
            ("close", "odds"),
            ("current", "odds"),
            ("odds",),
            ("moneyLine",),
            ("moneyline",),
        ):
            value = raw_market
            for key in path:
                if not isinstance(value, dict):
                    value = None
                    break
                value = value.get(key)
            parsed = _parse_american(value)
            if parsed is not None:
                return parsed
    return _parse_american(raw_market)


def _extract_open_odds(raw_market: Any) -> int | None:
    if isinstance(raw_market, dict):
        open_value = raw_market.get("open")
        if isinstance(open_value, dict):
            parsed = _parse_american(open_value.get("odds") or open_value.get("moneyLine"))
            if parsed is not None:
                return parsed
        parsed = _parse_american(raw_market.get("openOdds") or raw_market.get("openingOdds"))
        if parsed is not None:
            return parsed
    return None


def _parse_american(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace("−", "-")
    match = re.search(r"[-+]?\d+", text)
    if not match:
        return None
    try:
        return int(match.group(0))
    except ValueError:
        return None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _notice(
    code: str,
    severity: str,
    message: str,
    *,
    source: str = SOURCE_KEY,
    updated_at: str | None = None,
) -> dict[str, Any]:
    result = {
        "code": code,
        "severity": severity,
        "message": message,
        "source": source,
    }
    if updated_at:
        result["updatedAt"] = updated_at
    return result


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(value: Any) -> str:
    text = str(value or "").lower()
    return re.sub(r"[^a-z0-9_.-]+", "_", text).strip("_") or "unknown"
