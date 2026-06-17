from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
import threading
import time
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from cache_maintenance import prune_cache_dir


CACHE_DIR = Path(__file__).resolve().parent / "cache"
SOURCE_KEY = "espn-scoreboard"
ODDS_API_SOURCE_KEY = "the-odds-api"
SNAPSHOT_VERSION = "wc_odds_snapshot_v1"
ODDS_API_CACHE_VERSION = "wc_odds_api_v1"
CONSENSUS_PROVIDER_KEY = "consensus"
EXPECTED_THREE_WAY = ("home", "draw", "away")
ONE_PROVIDER_NOTICE = {
    "code": "source_limited",
    "severity": "info",
    "message": "当前只观察到一个赔率来源。",
    "source": SOURCE_KEY,
}

ODDS_API_BASE_URL = "https://api.the-odds-api.com/v4"
ODDS_API_DEFAULT_SPORT_KEY = "soccer_fifa_world_cup"
ODDS_API_DEFAULT_REGIONS = "us"
ODDS_API_DEFAULT_MARKETS = "h2h,spreads,totals"
ODDS_API_DEFAULT_ODDS_FORMAT = "american"
ODDS_API_CACHE_TTL_SECONDS = 6 * 60 * 60
ODDS_API_STALE_GRACE_SECONDS = 15 * 60
COUNTRY_NAME_ALIASES = {
    "bosnia herzegovina": {"bosnia and herzegovina"},
    "congo dr": {
        "cod",
        "congo democratic republic",
        "congo dr",
        "congo, dr",
        "democratic republic of congo",
        "democratic republic of the congo",
        "dr congo",
        "d r congo",
    },
    "czechia": {"czech republic"},
    "ivory coast": {"cote d ivoire", "côte d ivoire"},
    "turkiye": {"turkey", "türkiye"},
    "united states": {"usa", "united states of america"},
}

_snapshot_lock = threading.Lock()


def odds_api_config() -> dict[str, Any]:
    odds_format = _normalize_odds_format(os.environ.get("ODDS_API_ODDS_FORMAT", ODDS_API_DEFAULT_ODDS_FORMAT))
    api_keys = _odds_api_keys()
    return {
        "apiKey": api_keys[0] if api_keys else "",
        "apiKeys": api_keys,
        "baseUrl": os.environ.get("ODDS_API_BASE_URL", ODDS_API_BASE_URL).strip().rstrip("/"),
        "sportKey": os.environ.get("ODDS_API_SPORT_KEY", ODDS_API_DEFAULT_SPORT_KEY).strip() or ODDS_API_DEFAULT_SPORT_KEY,
        "regions": os.environ.get("ODDS_API_REGIONS", ODDS_API_DEFAULT_REGIONS).strip() or ODDS_API_DEFAULT_REGIONS,
        "bookmakers": os.environ.get("ODDS_API_BOOKMAKERS", "").strip(),
        "markets": _csv(os.environ.get("ODDS_API_MARKETS", ODDS_API_DEFAULT_MARKETS), ODDS_API_DEFAULT_MARKETS),
        "oddsFormat": odds_format,
        "cacheTtlSeconds": _env_int("ODDS_API_CACHE_TTL_SECONDS", ODDS_API_CACHE_TTL_SECONDS, minimum=30),
        "timeoutSeconds": _env_int("ODDS_API_TIMEOUT_SECONDS", 10, minimum=3),
    }


def fetch_the_odds_api_events(
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch or load multi-bookmaker World Cup odds.

    This function is safe to call without a provider key. It returns a disabled
    source state rather than raising so the schedule can continue with ESPN.
    """
    config = odds_api_config()
    api_keys = list(config.get("apiKeys") or [])
    if not api_keys:
        return [], _odds_source_info(
            ODDS_API_SOURCE_KEY,
            "disabled",
            "ODDS_API_KEY or ODDS_API_KEYS not configured; using ESPN odds fallback when available",
        )

    window_from, window_to = _odds_api_window(start_date, end_date, tz)
    cache_key = _odds_api_cache_key(config, window_from, window_to)
    cached = _read_odds_api_cache(cache_key)
    if cached and _cache_age_seconds(cached) <= int(cached.get("ttl", config["cacheTtlSeconds"])):
        cached_status = cached.get("status") or ("ok" if cached.get("data") else "empty")
        if cached_status in {"error", "empty"}:
            source = _odds_source_info(
                f"{ODDS_API_SOURCE_KEY}-cache",
                cached_status,
                cached.get("message"),
                fetched_at=cached.get("fetchedAt"),
                quota=cached.get("quota"),
                code=cached.get("code"),
                credential_count=cached.get("credentialCount"),
            )
            if cached.get("providerError"):
                source["providerError"] = cached["providerError"]
            if cached.get("credentialFailures"):
                source["credentialFailures"] = cached["credentialFailures"]
            return list(cached.get("data") or []), source
        return list(cached.get("data") or []), _odds_source_info(
            f"{ODDS_API_SOURCE_KEY}-cache",
            "ok",
            "served cached multi-bookmaker odds",
            fetched_at=cached.get("fetchedAt"),
            quota=cached.get("quota"),
            credential_count=len(api_keys),
        )

    params = {
        "markets": ",".join(config["markets"]),
        "oddsFormat": config["oddsFormat"],
        "dateFormat": "iso",
        "commenceTimeFrom": window_from,
        "commenceTimeTo": window_to,
        "includeLinks": "false",
        "includeSids": "false",
        "includeBetLimits": "false",
    }
    if config.get("bookmakers"):
        params["bookmakers"] = config["bookmakers"]
    else:
        params["regions"] = config["regions"]

    url = f"{config['baseUrl']}/sports/{config['sportKey']}/odds"
    key_failures: list[dict[str, Any]] = []
    last_error: Exception | None = None
    retryable_key_errors = {"provider_quota_limited", "provider_auth_error"}
    for index, api_key in enumerate(api_keys, start=1):
        request_params = {**params, "apiKey": api_key}
        try:
            response = client.get(url, params=request_params, timeout=float(config["timeoutSeconds"]))
            quota = _quota_headers(response)
            provider_error = _odds_api_error_context(response)
            if response.status_code == 429:
                raise OddsProviderError(
                    "provider_quota_limited",
                    "The Odds API rate limit or quota was reached.",
                    quota,
                    key_index=index,
                    provider_error=provider_error,
                )
            if response.status_code in {401, 403}:
                error_code = _odds_api_provider_code(provider_error)
                is_usage_credit_error = error_code in {"OUT_OF_USAGE_CREDITS", "QUOTA_EXCEEDED", "USAGE_QUOTA_REACHED"}
                raise OddsProviderError(
                    "provider_quota_limited" if is_usage_credit_error else "provider_auth_error",
                    "The Odds API usage quota was reached." if is_usage_credit_error else "The Odds API rejected the backend key or subscription.",
                    quota,
                    key_index=index,
                    provider_error=provider_error,
                )
            if response.status_code >= 400:
                raise OddsProviderError(
                    "provider_error",
                    f"The Odds API returned HTTP {response.status_code}.",
                    quota,
                    key_index=index,
                    provider_error=provider_error,
                )
            payload = response.json()
            if not isinstance(payload, list):
                raise OddsProviderError("provider_error", "The Odds API response was not a list.", quota, key_index=index)
            events = strip_betting_links(payload)
            fetched_at = _now_iso()
            status = "ok" if events else "empty"
            _write_odds_api_cache(
                cache_key,
                events,
                config["cacheTtlSeconds"],
                fetched_at,
                quota,
                status=status,
                code="provider_empty" if not events else None,
                credential_count=len(api_keys),
            )
            source = _odds_source_info(
                ODDS_API_SOURCE_KEY,
                status,
                f"fetched {len(events)} multi-bookmaker World Cup odds events",
                fetched_at=fetched_at,
                quota=quota,
                code="provider_empty" if not events else None,
                credential_index=index,
                credential_count=len(api_keys),
            )
            if key_failures:
                source["credentialFailures"] = key_failures
            return events, source
        except OddsProviderError as exc:
            last_error = exc
            key_failures.append(_credential_failure(exc, index))
            if exc.code in retryable_key_errors and index < len(api_keys):
                continue
            break
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            last_error = exc
            break

    cached = _read_odds_api_cache(cache_key)
    if cached and _cache_age_seconds(cached) <= ODDS_API_STALE_GRACE_SECONDS:
        source = _odds_source_info(
            f"{ODDS_API_SOURCE_KEY}-cache",
            "stale",
            _provider_error_message(last_error, "using stale multi-bookmaker odds cache"),
            fetched_at=cached.get("fetchedAt"),
            quota=(getattr(last_error, "quota", None) or cached.get("quota")),
            credential_count=len(api_keys),
        )
        _attach_provider_error(source, last_error)
        if key_failures:
            source["credentialFailures"] = key_failures
        return list(cached.get("data") or []), source
    source = _odds_source_info(
        ODDS_API_SOURCE_KEY,
        "error",
        _provider_error_message(last_error, "multi-bookmaker odds source failed"),
        quota=getattr(last_error, "quota", None),
        code=getattr(last_error, "code", "provider_error"),
        credential_count=len(api_keys),
    )
    _attach_provider_error(source, last_error)
    if key_failures:
        source["credentialFailures"] = key_failures
    if isinstance(last_error, OddsProviderError) and last_error.code in {"provider_quota_limited", "provider_auth_error"}:
        _write_odds_api_cache(
            cache_key,
            [],
            config["cacheTtlSeconds"],
            source.get("fetchedAt") or _now_iso(),
            getattr(last_error, "quota", None),
            status="error",
            message=source.get("message"),
            code=source.get("code"),
            credential_count=len(api_keys),
            provider_error=source.get("providerError"),
            credential_failures=key_failures,
        )
    return [], source


def enrich_events_with_the_odds_api(
    events: list[dict[str, Any]],
    start_date: date,
    end_date: date,
    tz: ZoneInfo,
    client: httpx.Client,
) -> dict[str, Any]:
    config = odds_api_config()
    raw_events, source = fetch_the_odds_api_events(start_date, end_date, tz, client)
    if source.get("status") == "disabled":
        return source
    if not raw_events:
        if source.get("status") == "ok":
            source["status"] = "empty"
            source["message"] = "The Odds API returned no World Cup odds events for this window"
            source["code"] = "provider_empty"
        return source

    captured_at = _now_iso()
    matched = 0
    matched_ids: list[str] = []
    for event in events:
        if event.get("sport") != "wc":
            continue
        raw_event = _match_odds_api_event(event, raw_events)
        if not raw_event:
            continue
        odds, notices = normalize_the_odds_api_odds(
            raw_event,
            event,
            captured_at=captured_at,
            odds_format=config.get("oddsFormat"),
            source_config=config,
        )
        if not odds:
            continue
        fallback = event.get("odds") or {}
        if fallback.get("primaryMarket"):
            odds["fallbackPrimaryMarket"] = fallback["primaryMarket"]
            odds.setdefault("sourceSummary", {}).setdefault("fallbackSources", []).append(SOURCE_KEY)
        event["odds"] = odds
        existing_notices = [
            item for item in event.get("dataQuality") or []
            if item.get("code") not in {"source_limited", "odds_missing", "odds_partial"}
        ]
        event["dataQuality"] = existing_notices + notices
        matched += 1
        matched_ids.append(str(event.get("id")))

    status = source.get("status")
    if status == "ok" and matched == 0:
        source["status"] = "empty"
        source["message"] = "multi-bookmaker source returned odds, but none matched ESPN World Cup events"
    elif status in {"ok", "stale"}:
        source["message"] = f"multi-bookmaker odds matched for {matched} World Cup events"
    source["matchedEventIds"] = matched_ids
    return source


class OddsProviderError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        quota: dict[str, str] | None = None,
        *,
        key_index: int | None = None,
        provider_error: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.quota = quota or {}
        self.key_index = key_index
        self.provider_error = provider_error or {}


def normalize_the_odds_api_odds(
    raw_event: dict[str, Any],
    normalized_event: dict[str, Any],
    *,
    captured_at: str | None = None,
    odds_format: str | None = None,
    source_config: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    captured_at = captured_at or _now_iso()
    odds_format = _normalize_odds_format(odds_format)
    bookmakers = [item for item in raw_event.get("bookmakers") or [] if isinstance(item, dict)]
    notices: list[dict[str, Any]] = []
    if not bookmakers:
        return None, [_notice(
            "odds_missing",
            "info",
            "多来源赔率暂时没有可用 bookmaker。",
            source=ODDS_API_SOURCE_KEY,
            updated_at=captured_at,
        )]

    markets_by_group: dict[str, list[dict[str, Any]]] = {}
    for bookmaker in bookmakers:
        for market in bookmaker.get("markets") or []:
            if not isinstance(market, dict):
                continue
            snapshot = _normalize_odds_api_bookmaker_market(raw_event, normalized_event, bookmaker, market, captured_at, odds_format)
            if snapshot:
                markets_by_group.setdefault(snapshot["marketGroupKey"], []).append(snapshot)

    consensus_markets = [
        _build_market_consensus(normalized_event, market_group_key, snapshots, captured_at, source_config, odds_format)
        for market_group_key, snapshots in markets_by_group.items()
        if snapshots
    ]
    consensus_markets = [item for item in consensus_markets if item]
    if not consensus_markets:
        return None, [_notice(
            "odds_missing",
            "info",
            "多来源赔率返回了 bookmaker，但没有可比较的市场。",
            source=ODDS_API_SOURCE_KEY,
            updated_at=captured_at,
        )]

    consensus_markets.sort(key=_market_sort_key)
    primary_consensus = _select_primary_consensus(consensus_markets)
    primary_market = _primary_market_from_consensus(primary_consensus, normalized_event, raw_event, captured_at)
    _apply_movement_and_persist(primary_market)

    source_summary = {
        "mode": "multi_bookmaker",
        "sourceKey": ODDS_API_SOURCE_KEY,
        "sourceEventId": raw_event.get("id"),
        "bookmakerCount": len({snap.get("bookmakerKey") for market in consensus_markets for snap in market.get("bookmakerMarkets", []) if snap.get("bookmakerKey")}),
        "marketCount": len(consensus_markets),
        "markets": [market.get("marketKey") for market in consensus_markets],
        "marketIds": [market.get("marketId") for market in consensus_markets],
        "oddsFormat": odds_format,
        "capturedAt": captured_at,
        "lastUpdatedAt": _latest_update([market.get("lastUpdatedAt") for market in consensus_markets]),
        "fallbackSources": [],
    }
    if primary_consensus.get("bookmakerCount", 0) < 2:
        notices.append(_notice(
            "source_limited",
            "info",
            "当前多来源赔率只有一个 bookmaker，可参考但不算真正共识。",
            source=ODDS_API_SOURCE_KEY,
            updated_at=captured_at,
        ))
    if len(consensus_markets) < 2:
        notices.append(_notice(
            "market_limited",
            "info",
            "当前只匹配到一个可展示市场，其他盘口可能尚未开出。",
            source=ODDS_API_SOURCE_KEY,
            updated_at=captured_at,
        ))
    disagreement = primary_consensus.get("disagreement") or {}
    if disagreement.get("level") == "high":
        notices.append(_notice(
            "odds_conflict",
            "warning",
            "不同 bookmaker 对主市场的分歧偏大，市场信号需要更谨慎解读。",
            source=ODDS_API_SOURCE_KEY,
            updated_at=captured_at,
        ))

    odds_analysis = {
        "primaryMarket": primary_market,
        "secondaryMarkets": [market for market in consensus_markets if market is not primary_consensus],
        "markets": consensus_markets,
        "sourceSummary": source_summary,
        "beginnerHelp": beginner_help(),
    }
    return odds_analysis, notices


def _normalize_odds_api_bookmaker_market(
    raw_event: dict[str, Any],
    event: dict[str, Any],
    bookmaker: dict[str, Any],
    market: dict[str, Any],
    captured_at: str,
    odds_format: str,
) -> dict[str, Any] | None:
    market_key = str(market.get("key") or "unknown").strip().lower()
    market_type = _market_type_from_key(market_key)
    outcomes: list[dict[str, Any]] = []
    for raw_outcome in market.get("outcomes") or []:
        if not isinstance(raw_outcome, dict):
            continue
        parsed_price = parse_odds_price(raw_outcome.get("price"), odds_format)
        identity = _odds_api_outcome_identity(raw_outcome, event, market_key)
        if not identity or not parsed_price:
            continue
        outcome = {
            "outcomeKey": identity["outcomeKey"],
            "label": identity["label"],
            "teamId": identity.get("teamId"),
            "americanOdds": parsed_price["americanOdds"],
            "decimalOdds": round(parsed_price["decimalOdds"], 6),
            "rawImpliedProbability": round(parsed_price["rawImpliedProbability"], 6),
            "sourceOddsFormat": odds_format,
        }
        if raw_outcome.get("point") is not None:
            outcome["point"] = _safe_float(raw_outcome.get("point"))
        outcomes.append(outcome)

    if not outcomes:
        return None

    complete = _expected_market_outcomes_present(outcomes, market_type)
    overround = None
    if complete:
        total_probability = sum(float(item.get("rawImpliedProbability") or 0) for item in outcomes)
        if total_probability > 0:
            overround = total_probability - 1
            for outcome in outcomes:
                no_vig = float(outcome["rawImpliedProbability"]) / total_probability
                outcome["marginAdjustedProbability"] = no_vig
                outcome["noVigProbability"] = no_vig

    bookmaker_key = _slug(bookmaker.get("key") or bookmaker.get("title") or "bookmaker")
    last_update = market.get("last_update") or bookmaker.get("last_update")
    line_signature = _line_signature(market_key, market_type, outcomes)
    market_group_key = f"{market_key}:{line_signature}" if line_signature else market_key
    snapshot = {
        "snapshotId": _snapshot_id(event.get("id"), bookmaker_key, market_group_key, captured_at),
        "eventId": event.get("id"),
        "providerKey": bookmaker_key,
        "providerName": bookmaker.get("title") or bookmaker_key,
        "bookmakerKey": bookmaker_key,
        "bookmakerName": bookmaker.get("title") or bookmaker_key,
        "sourceKey": ODDS_API_SOURCE_KEY,
        "marketKey": market_key,
        "marketGroupKey": market_group_key,
        "marketType": market_type,
        "marketLabel": _market_label_from_key(market_key),
        "lineSignature": line_signature,
        "oddsFormat": odds_format,
        "capturedAt": captured_at,
        "sourceUpdatedAt": last_update,
        "startsAt": event.get("startTime") or raw_event.get("commence_time"),
        "outcomes": outcomes,
        "freshness": freshness_state(event.get("startTime"), event.get("status"), captured_at=captured_at),
        "rawSourceRef": f"{ODDS_API_SOURCE_KEY}:{raw_event.get('id')}:{bookmaker_key}:{market_group_key}",
    }
    if overround is not None:
        snapshot["overround"] = overround
    return snapshot


def _build_market_consensus(
    event: dict[str, Any],
    market_group_key: str,
    snapshots: list[dict[str, Any]],
    captured_at: str,
    source_config: dict[str, Any] | None,
    odds_format: str,
) -> dict[str, Any]:
    first_snapshot = snapshots[0]
    market_key = str(first_snapshot.get("marketKey") or market_group_key)
    line_signature = first_snapshot.get("lineSignature")
    market_id = market_group_key
    by_outcome: dict[str, list[dict[str, Any]]] = {}
    for snapshot in snapshots:
        for outcome in snapshot.get("outcomes") or []:
            price = {
                "bookmakerKey": snapshot.get("bookmakerKey"),
                "bookmakerName": snapshot.get("bookmakerName"),
                "americanOdds": outcome.get("americanOdds"),
                "rawImpliedProbability": outcome.get("rawImpliedProbability"),
                "noVigProbability": outcome.get("noVigProbability") or outcome.get("marginAdjustedProbability"),
                "point": outcome.get("point"),
                "lastUpdatedAt": snapshot.get("sourceUpdatedAt"),
            }
            by_outcome.setdefault(str(outcome.get("outcomeKey")), []).append({**outcome, **price})

    outcomes = [
        _consensus_outcome(event, outcome_key, prices)
        for outcome_key, prices in by_outcome.items()
        if prices
    ]
    outcomes.sort(key=_outcome_sort_key)
    favorite_key = _favorite_key_from_consensus(outcomes)
    favorite_agreement = _favorite_agreement(snapshots, favorite_key)
    disagreement = _market_disagreement(outcomes, favorite_agreement, len(snapshots))
    line_summary = _line_summary(outcomes)
    last_updated = _latest_update([snap.get("sourceUpdatedAt") for snap in snapshots])
    market_type = _market_type_from_key(market_key)
    bookmaker_keys = sorted({str(snap.get("bookmakerKey")) for snap in snapshots if snap.get("bookmakerKey")})
    comparability_key = _comparability_key({
        "sourceKey": ODDS_API_SOURCE_KEY,
        "marketKey": market_key,
        "marketId": market_id,
        "marketType": market_type,
        "lineSignature": line_signature,
        "bookmakerKeys": bookmaker_keys,
        "sourceConfig": _snapshot_source_config(source_config, odds_format),
    })
    return {
        "eventId": event.get("id"),
        "marketId": market_id,
        "marketKey": market_key,
        "marketGroupKey": market_group_key,
        "marketType": market_type,
        "marketLabel": _market_label_from_key(market_key),
        "sourceKey": ODDS_API_SOURCE_KEY,
        "capturedAt": captured_at,
        "lastUpdatedAt": last_updated,
        "bookmakerCount": len({snap.get("bookmakerKey") for snap in snapshots}),
        "bookmakerKeys": bookmaker_keys,
        "sourceCount": 1,
        "outcomeCount": len(outcomes),
        "outcomes": outcomes,
        "bookmakerMarkets": [_compact_bookmaker_market(snap) for snap in snapshots],
        "favoriteOutcomeKey": favorite_key,
        "favoriteAgreement": favorite_agreement,
        "disagreement": disagreement,
        "lineSummary": line_summary,
        "lineSignature": line_signature,
        "oddsFormat": odds_format,
        "comparabilityKey": comparability_key,
        "freshness": freshness_state(event.get("startTime"), event.get("status"), captured_at=captured_at),
    }


def _consensus_outcome(event: dict[str, Any], outcome_key: str, prices: list[dict[str, Any]]) -> dict[str, Any]:
    american_values = [int(item["americanOdds"]) for item in prices if item.get("americanOdds") is not None]
    raw_probs = [float(item["rawImpliedProbability"]) for item in prices if item.get("rawImpliedProbability") is not None]
    no_vig_probs = [float(item["noVigProbability"]) for item in prices if item.get("noVigProbability") is not None]
    points = [float(item["point"]) for item in prices if item.get("point") is not None]
    label = _label_for_consensus_outcome(event, outcome_key, prices[0].get("label"))
    result: dict[str, Any] = {
        "outcomeKey": outcome_key,
        "label": label,
        "teamId": prices[0].get("teamId"),
        "bookmakerCount": len({item.get("bookmakerKey") for item in prices}),
        "prices": [
            {
                key: price.get(key)
                for key in ("bookmakerKey", "bookmakerName", "americanOdds", "rawImpliedProbability", "noVigProbability", "point", "lastUpdatedAt")
                if price.get(key) is not None
            }
            for price in prices
        ],
    }
    if american_values:
        result.update({
            "meanAmericanOdds": round(statistics.fmean(american_values)),
            "medianAmericanOdds": _observed_median_int(american_values),
            "bestAmericanOdds": max(american_values),
            "worstAmericanOdds": min(american_values),
        })
        result["americanOdds"] = result["medianAmericanOdds"]
        result["decimalOdds"] = round(american_to_decimal(result["americanOdds"]) or 0, 6)
    if raw_probs:
        result["meanRawImpliedProbability"] = round(statistics.fmean(raw_probs), 6)
        result["medianRawImpliedProbability"] = round(statistics.median(raw_probs), 6)
        result["rawImpliedProbability"] = result["medianRawImpliedProbability"]
    if no_vig_probs:
        result["meanNoVigProbability"] = round(statistics.fmean(no_vig_probs), 6)
        result["medianNoVigProbability"] = round(statistics.median(no_vig_probs), 6)
        result["minNoVigProbability"] = round(min(no_vig_probs), 6)
        result["maxNoVigProbability"] = round(max(no_vig_probs), 6)
        result["noVigProbabilityRange"] = round(max(no_vig_probs) - min(no_vig_probs), 6)
        result["marginAdjustedProbability"] = result["medianNoVigProbability"]
        result["noVigProbability"] = result["medianNoVigProbability"]
    if points:
        result["point"] = round(statistics.median(points), 3)
        result["pointRange"] = {"min": min(points), "max": max(points)}
    return result


def _primary_market_from_consensus(
    consensus: dict[str, Any],
    event: dict[str, Any],
    raw_event: dict[str, Any],
    captured_at: str,
) -> dict[str, Any]:
    outcomes = []
    for outcome in consensus.get("outcomes") or []:
        primary_outcome = {
            key: outcome.get(key)
            for key in (
                "outcomeKey",
                "label",
                "teamId",
                "americanOdds",
                "decimalOdds",
                "rawImpliedProbability",
                "marginAdjustedProbability",
                "noVigProbability",
                "medianNoVigProbability",
                "meanNoVigProbability",
                "minNoVigProbability",
                "maxNoVigProbability",
                "noVigProbabilityRange",
                "medianAmericanOdds",
                "bestAmericanOdds",
                "worstAmericanOdds",
                "bookmakerCount",
                "prices",
                "point",
                "pointRange",
            )
            if outcome.get(key) is not None
        }
        outcomes.append(primary_outcome)
    primary = {
        "snapshotId": _snapshot_id(event.get("id"), CONSENSUS_PROVIDER_KEY, consensus.get("marketId") or consensus.get("marketKey") or "market", captured_at),
        "eventId": event.get("id"),
        "providerKey": CONSENSUS_PROVIDER_KEY,
        "providerName": f"Consensus ({consensus.get('bookmakerCount', 0)} bookmakers)",
        "sourceKey": ODDS_API_SOURCE_KEY,
        "marketId": consensus.get("marketId"),
        "marketKey": consensus.get("marketKey"),
        "marketGroupKey": consensus.get("marketGroupKey"),
        "marketType": consensus.get("marketType"),
        "marketLabel": consensus.get("marketLabel"),
        "capturedAt": captured_at,
        "sourceUpdatedAt": consensus.get("lastUpdatedAt"),
        "startsAt": event.get("startTime") or raw_event.get("commence_time"),
        "bookmakerCount": consensus.get("bookmakerCount", 0),
        "bookmakerKeys": consensus.get("bookmakerKeys") or [],
        "sourceCount": consensus.get("sourceCount", 1),
        "outcomes": outcomes,
        "freshness": consensus.get("freshness") or freshness_state(event.get("startTime"), event.get("status"), captured_at=captured_at),
        "disagreement": consensus.get("disagreement"),
        "favoriteAgreement": consensus.get("favoriteAgreement"),
        "lineSignature": consensus.get("lineSignature"),
        "oddsFormat": consensus.get("oddsFormat"),
        "comparabilityKey": consensus.get("comparabilityKey"),
        "rawSourceRef": f"{ODDS_API_SOURCE_KEY}:{raw_event.get('id')}:{consensus.get('marketId') or consensus.get('marketKey')}",
    }
    overrounds = [
        float(item.get("overround"))
        for item in consensus.get("bookmakerMarkets") or []
        if item.get("overround") is not None
    ]
    if overrounds:
        primary["overround"] = round(statistics.median(overrounds), 6)
    return primary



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
    return odds_analysis, notices


def american_to_decimal(value: Any) -> float | None:
    odds = _parse_american(value)
    if odds is None or odds == 0:
        return None
    if odds > 0:
        return 1 + odds / 100
    return 1 + 100 / abs(odds)


def decimal_to_american(value: Any) -> int | None:
    decimal = _parse_decimal(value)
    if decimal is None or decimal <= 1:
        return None
    if decimal >= 2:
        return round((decimal - 1) * 100)
    return round(-100 / (decimal - 1))


def implied_probability_from_american(value: Any) -> float | None:
    decimal = american_to_decimal(value)
    if not decimal:
        return None
    return 1 / decimal


def parse_odds_price(value: Any, odds_format: str | None = None) -> dict[str, float | int] | None:
    normalized_format = _normalize_odds_format(odds_format)
    if normalized_format == "decimal":
        decimal = _parse_decimal(value)
        if decimal is None or decimal <= 1:
            return None
        american = decimal_to_american(decimal)
        if american is None:
            return None
        return {
            "americanOdds": american,
            "decimalOdds": decimal,
            "rawImpliedProbability": 1 / decimal,
        }
    american = _parse_american(value)
    decimal = american_to_decimal(american)
    if american is None or decimal is None:
        return None
    return {
        "americanOdds": american,
        "decimalOdds": decimal,
        "rawImpliedProbability": 1 / decimal,
    }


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
            "term": "Consensus probability",
            "summary": "A cross-bookmaker view after removing each bookmaker's margin, usually shown as a median to reduce one-book noise.",
        },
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
        {
            "term": "Source disagreement",
            "summary": "How far bookmakers differ after margin adjustment; a larger range means the market signal is less clean.",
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


def _match_odds_api_event(event: dict[str, Any], raw_events: list[dict[str, Any]]) -> dict[str, Any] | None:
    event_start = _parse_datetime(event.get("startTime"))
    best: tuple[int, float, dict[str, Any]] | None = None
    for raw in raw_events:
        if not isinstance(raw, dict):
            continue
        raw_start = _parse_datetime(raw.get("commence_time"))
        if event_start and raw_start:
            diff_seconds = abs((event_start - raw_start).total_seconds())
            if diff_seconds > 12 * 3600:
                continue
        else:
            diff_seconds = 12 * 3600
        home_score = _team_match_score(raw.get("home_team"), event.get("home") or event.get("homeTeam") or {})
        away_score = _team_match_score(raw.get("away_team"), event.get("away") or event.get("awayTeam") or {})
        direct_score = home_score + away_score
        swapped_score = _team_match_score(raw.get("home_team"), event.get("away") or event.get("awayTeam") or {}) + _team_match_score(raw.get("away_team"), event.get("home") or event.get("homeTeam") or {})
        score = max(direct_score, swapped_score)
        if score < 2:
            continue
        if best is None or score > best[0] or (score == best[0] and diff_seconds < best[1]):
            best = (score, diff_seconds, raw)
    return best[2] if best else None


def _team_match_score(source_name: Any, team: dict[str, Any]) -> int:
    source = _norm_name(source_name)
    if not source:
        return 0
    aliases = {
        _norm_name(team.get("name")),
        _norm_name(team.get("city")),
        _norm_name(team.get("code")),
    }
    aliases.update(_norm_name(item) for item in team.get("aliases") or [])
    aliases = _expand_country_aliases(aliases)
    aliases.discard("")
    if source in aliases:
        return 2
    if any(source in alias or alias in source for alias in aliases if len(alias) >= 4):
        return 1
    return 0


def _expand_country_aliases(names: set[str]) -> set[str]:
    expanded = set(names)
    for canonical, aliases in COUNTRY_NAME_ALIASES.items():
        normalized_aliases = {_norm_name(canonical), *(_norm_name(alias) for alias in aliases)}
        if expanded & normalized_aliases:
            expanded.update(normalized_aliases)
    return expanded


def _odds_api_outcome_identity(raw_outcome: dict[str, Any], event: dict[str, Any], market_key: str) -> dict[str, Any] | None:
    name = str(raw_outcome.get("name") or "").strip()
    norm = _norm_name(name)
    point = raw_outcome.get("point")
    home = event.get("home") or event.get("homeTeam") or {}
    away = event.get("away") or event.get("awayTeam") or {}
    if norm in {"draw", "tie"}:
        return {"outcomeKey": "draw", "label": "Draw"}
    if norm in {"over", "o"}:
        label = f"Over {point:g} goals" if isinstance(point, (int, float)) else "Over"
        return {"outcomeKey": "over", "label": label}
    if norm in {"under", "u"}:
        label = f"Under {point:g} goals" if isinstance(point, (int, float)) else "Under"
        return {"outcomeKey": "under", "label": label}
    if norm in {"yes", "y"}:
        return {"outcomeKey": "yes", "label": "Yes"}
    if norm in {"no", "n"}:
        return {"outcomeKey": "no", "label": "No"}
    if _team_match_score(name, home) > 0:
        suffix = "win"
        if market_key == "draw_no_bet":
            suffix = "draw no bet"
        return {"outcomeKey": "home", "label": f"{home.get('name') or name} {suffix}", "teamId": home.get("code")}
    if _team_match_score(name, away) > 0:
        suffix = "win"
        if market_key == "draw_no_bet":
            suffix = "draw no bet"
        return {"outcomeKey": "away", "label": f"{away.get('name') or name} {suffix}", "teamId": away.get("code")}
    return {"outcomeKey": _slug(name), "label": name or "Outcome"}


def _market_type_from_key(market_key: str) -> str:
    if market_key in {"h2h", "h2h_3_way"}:
        return "three_way_result"
    if market_key in {"spreads", "alternate_spreads"}:
        return "handicap"
    if market_key in {"totals", "alternate_totals"}:
        return "total_goals"
    if market_key == "draw_no_bet":
        return "draw_no_bet"
    if market_key == "btts":
        return "both_teams_to_score"
    if market_key == "outrights":
        return "outright"
    return "unknown"


def _market_label_from_key(market_key: str) -> str:
    return {
        "h2h": "90-minute result",
        "h2h_3_way": "90-minute result",
        "spreads": "Handicap",
        "alternate_spreads": "Alternate handicap",
        "totals": "Total goals",
        "alternate_totals": "Alternate total goals",
        "draw_no_bet": "Draw no bet",
        "btts": "Both teams to score",
        "outrights": "Tournament outright",
    }.get(market_key, market_key.replace("_", " ").title())


def _expected_market_outcomes_present(outcomes: list[dict[str, Any]], market_type: str) -> bool:
    expected_by_type = {
        "three_way_result": {"home", "draw", "away"},
        "handicap": {"home", "away"},
        "total_goals": {"over", "under"},
        "draw_no_bet": {"home", "away"},
        "both_teams_to_score": {"yes", "no"},
    }
    expected = expected_by_type.get(market_type)
    if not expected:
        return False
    keys = {item.get("outcomeKey") for item in outcomes}
    return expected.issubset(keys)


def _select_primary_consensus(markets: list[dict[str, Any]]) -> dict[str, Any]:
    for market in markets:
        if market.get("marketType") == "three_way_result":
            return market
    return markets[0]


def _market_sort_key(market: dict[str, Any]) -> tuple[int, str]:
    order = {
        "three_way_result": 0,
        "team_to_advance": 1,
        "draw_no_bet": 2,
        "handicap": 3,
        "total_goals": 4,
        "both_teams_to_score": 5,
    }
    return (order.get(market.get("marketType"), 9), str(market.get("marketKey") or ""))


def _outcome_sort_key(outcome: dict[str, Any]) -> tuple[int, str]:
    order = {
        "home": 0,
        "draw": 1,
        "away": 2,
        "advance_home": 0,
        "advance_away": 1,
        "over": 0,
        "under": 1,
        "yes": 0,
        "no": 1,
    }
    return (order.get(outcome.get("outcomeKey"), 9), str(outcome.get("outcomeKey") or ""))


def _favorite_key_from_consensus(outcomes: list[dict[str, Any]]) -> str | None:
    scored = [
        outcome for outcome in outcomes
        if outcome.get("medianNoVigProbability") is not None or outcome.get("meanNoVigProbability") is not None
    ]
    if not scored:
        return None
    return max(
        scored,
        key=lambda item: float(item.get("medianNoVigProbability") or item.get("meanNoVigProbability") or 0),
    ).get("outcomeKey")


def _favorite_agreement(snapshots: list[dict[str, Any]], favorite_key: str | None) -> float | None:
    if not favorite_key:
        return None
    favorites: list[str] = []
    for snapshot in snapshots:
        outcomes = [
            outcome for outcome in snapshot.get("outcomes") or []
            if outcome.get("noVigProbability") is not None or outcome.get("marginAdjustedProbability") is not None
        ]
        if not outcomes:
            continue
        favorites.append(max(outcomes, key=lambda item: float(item.get("noVigProbability") or item.get("marginAdjustedProbability") or 0)).get("outcomeKey"))
    if not favorites:
        return None
    return round(sum(1 for key in favorites if key == favorite_key) / len(favorites), 3)


def _market_disagreement(
    outcomes: list[dict[str, Any]],
    favorite_agreement: float | None,
    bookmaker_count: int,
) -> dict[str, Any]:
    ranges = [
        float(outcome.get("noVigProbabilityRange") or 0)
        for outcome in outcomes
        if outcome.get("noVigProbabilityRange") is not None
    ]
    max_range = max(ranges) if ranges else None
    if bookmaker_count < 2:
        level = "unknown"
        message = "Only one bookmaker is available, so there is no real cross-book consensus yet."
    elif (max_range is not None and max_range >= 0.10) or (favorite_agreement is not None and favorite_agreement < 0.67):
        level = "high"
        message = "Bookmakers disagree materially, so read the consensus with caution."
    elif (max_range is not None and max_range >= 0.05) or (favorite_agreement is not None and favorite_agreement < 1):
        level = "medium"
        message = "Bookmakers mostly agree, but the price range is visible."
    else:
        level = "low"
        message = "Bookmakers are closely aligned on this market."
    return {
        "level": level,
        "maxProbabilityRange": round(max_range, 6) if max_range is not None else None,
        "favoriteAgreement": favorite_agreement,
        "bookmakerCount": bookmaker_count,
        "message": message,
    }


def _line_summary(outcomes: list[dict[str, Any]]) -> dict[str, Any] | None:
    points = [
        float(price["point"])
        for outcome in outcomes
        for price in outcome.get("prices") or []
        if price.get("point") is not None
    ]
    if not points:
        return None
    point_min = min(points)
    point_max = max(points)
    point_median = statistics.median(points)
    point_range = point_max - point_min
    if abs(point_range) < 0.001:
        message = f"Most books are aligned around {point_median:g}."
    else:
        message = f"Lines range from {point_min:g} to {point_max:g}; compare prices only after noting the line."
    return {
        "pointMedian": point_median,
        "pointMin": point_min,
        "pointMax": point_max,
        "pointRange": point_range,
        "message": message,
    }


def _line_signature(market_key: str, market_type: str, outcomes: list[dict[str, Any]]) -> str | None:
    if market_type not in {"handicap", "total_goals"}:
        return None
    by_key = {str(item.get("outcomeKey")): item for item in outcomes if item.get("point") is not None}
    if market_type == "handicap":
        home = by_key.get("home", {}).get("point")
        away = by_key.get("away", {}).get("point")
        if home is None or away is None:
            return f"{market_key}:line_unknown"
        return f"{market_key}:home={_format_line_point(home)}:away={_format_line_point(away)}"
    over = by_key.get("over", {}).get("point")
    under = by_key.get("under", {}).get("point")
    if over is None or under is None:
        return f"{market_key}:line_unknown"
    if abs(float(over) - float(under)) < 0.001:
        return f"{market_key}:total={_format_line_point(over)}"
    return f"{market_key}:over={_format_line_point(over)}:under={_format_line_point(under)}"


def _format_line_point(value: Any) -> str:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if abs(numeric) < 0.001:
        numeric = 0.0
    return f"{numeric:.3f}".rstrip("0").rstrip(".")


def _observed_median_int(values: list[int]) -> int:
    ordered = sorted(values)
    if len(ordered) % 2 == 1:
        return ordered[len(ordered) // 2]
    raw_median = statistics.median(ordered)
    return max(ordered, key=lambda item: (-abs(item - raw_median), item))


def _compact_bookmaker_market(snapshot: dict[str, Any]) -> dict[str, Any]:
    result = {
        "bookmakerKey": snapshot.get("bookmakerKey"),
        "bookmakerName": snapshot.get("bookmakerName"),
        "marketKey": snapshot.get("marketKey"),
        "marketGroupKey": snapshot.get("marketGroupKey"),
        "marketType": snapshot.get("marketType"),
        "lineSignature": snapshot.get("lineSignature"),
        "oddsFormat": snapshot.get("oddsFormat"),
        "sourceUpdatedAt": snapshot.get("sourceUpdatedAt"),
        "overround": snapshot.get("overround"),
    }
    return {key: value for key, value in result.items() if value is not None}


def _label_for_consensus_outcome(event: dict[str, Any], outcome_key: str, fallback: Any) -> str:
    if outcome_key == "home":
        return f"{(event.get('home') or event.get('homeTeam') or {}).get('name') or 'Home'} win"
    if outcome_key == "away":
        return f"{(event.get('away') or event.get('awayTeam') or {}).get('name') or 'Away'} win"
    if outcome_key == "draw":
        return "Draw"
    if outcome_key == "over":
        return str(fallback or "Over")
    if outcome_key == "under":
        return str(fallback or "Under")
    if outcome_key == "yes":
        return "Yes"
    if outcome_key == "no":
        return "No"
    return str(fallback or outcome_key)


def _latest_update(values: list[Any]) -> str | None:
    parsed = [_parse_datetime(str(value)) for value in values if value]
    parsed = [value for value in parsed if value]
    if not parsed:
        return None
    return max(parsed).isoformat()


def _odds_api_window(start_date: date, end_date: date, tz: ZoneInfo) -> tuple[str, str]:
    start_dt = datetime.combine(start_date - timedelta(days=1), datetime_time.min, tzinfo=tz).astimezone(timezone.utc)
    end_dt = datetime.combine(end_date + timedelta(days=1), datetime_time(23, 59, 59), tzinfo=tz).astimezone(timezone.utc)
    return start_dt.isoformat().replace("+00:00", "Z"), end_dt.isoformat().replace("+00:00", "Z")


def _odds_api_cache_key(config: dict[str, Any], window_from: str, window_to: str) -> str:
    raw = json.dumps({
        "version": ODDS_API_CACHE_VERSION,
        "sportKey": config.get("sportKey"),
        "regions": config.get("regions"),
        "bookmakers": config.get("bookmakers"),
        "markets": config.get("markets"),
        "oddsFormat": config.get("oddsFormat"),
        "from": window_from,
        "to": window_to,
    }, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _read_odds_api_cache(key: str) -> dict[str, Any] | None:
    path = _odds_api_cache_path(key)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_odds_api_cache(
    key: str,
    data: list[dict[str, Any]],
    ttl: int,
    fetched_at: str,
    quota: dict[str, str] | None,
    *,
    status: str = "ok",
    message: str | None = None,
    code: str | None = None,
    credential_count: int | None = None,
    provider_error: dict[str, Any] | None = None,
    credential_failures: list[dict[str, Any]] | None = None,
) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    prune_cache_dir(CACHE_DIR)
    path = _odds_api_cache_path(key)
    payload = {
        "version": ODDS_API_CACHE_VERSION,
        "sourceKey": ODDS_API_SOURCE_KEY,
        "status": status,
        "createdAt": time.time(),
        "fetchedAt": fetched_at,
        "ttl": ttl,
        "quota": quota or {},
        "data": strip_betting_links(data),
    }
    if message:
        payload["message"] = message
    if code:
        payload["code"] = code
    if credential_count is not None:
        payload["credentialCount"] = credential_count
    if provider_error:
        payload["providerError"] = provider_error
    if credential_failures:
        payload["credentialFailures"] = credential_failures
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _odds_api_cache_path(key: str) -> Path:
    return CACHE_DIR / f"wc_odds_api_{_slug(key)}.json"


def _cache_age_seconds(payload: dict[str, Any]) -> float:
    return time.time() - float(payload.get("createdAt", 0))


def _quota_headers(response: httpx.Response) -> dict[str, str]:
    headers = response.headers
    quota = {
        "remaining": headers.get("x-requests-remaining"),
        "used": headers.get("x-requests-used"),
        "last": headers.get("x-requests-last"),
    }
    return {key: value for key, value in quota.items() if value is not None}


def _odds_api_provider_code(provider_error: dict[str, Any] | None) -> str:
    return str((provider_error or {}).get("providerErrorCode") or "").strip().upper()


def _odds_source_info(
    source: str,
    status: str,
    message: str | None = None,
    *,
    fetched_at: str | None = None,
    quota: dict[str, str] | None = None,
    code: str | None = None,
    credential_index: int | None = None,
    credential_count: int | None = None,
) -> dict[str, Any]:
    info = {
        "source": source,
        "status": status,
        "fetchedAt": fetched_at or _now_iso(),
    }
    if message:
        info["message"] = message
    if quota:
        info["quota"] = quota
    if code:
        info["code"] = code
    if credential_index is not None:
        info["credentialIndex"] = credential_index
    if credential_count is not None:
        info["credentialCount"] = credential_count
    return info


def _provider_error_message(exc: Exception, fallback: str) -> str:
    if isinstance(exc, OddsProviderError):
        provider_code = exc.provider_error.get("providerErrorCode")
        if provider_code:
            return f"{exc.message} ({provider_code})"
        return exc.message
    return fallback


def _credential_failure(exc: OddsProviderError, index: int) -> dict[str, Any]:
    failure: dict[str, Any] = {
        "credentialIndex": index,
        "code": exc.code,
    }
    if exc.quota:
        failure["quota"] = exc.quota
    if exc.provider_error:
        failure["providerError"] = exc.provider_error
    return failure


def _attach_provider_error(info: dict[str, Any], exc: Exception | None) -> None:
    if isinstance(exc, OddsProviderError) and exc.provider_error:
        info["providerError"] = exc.provider_error


def _odds_api_error_context(response: Any) -> dict[str, str]:
    if getattr(response, "status_code", 200) < 400:
        return {}
    try:
        payload = response.json()
    except (TypeError, ValueError, json.JSONDecodeError):
        payload = None

    provider_code = None
    provider_message = None
    if isinstance(payload, dict):
        provider_code = (
            payload.get("error_code")
            or payload.get("errorCode")
            or payload.get("code")
            or payload.get("error")
        )
        provider_message = (
            payload.get("message")
            or payload.get("detail")
            or payload.get("error_description")
        )
    elif isinstance(payload, str):
        provider_message = payload

    context: dict[str, str] = {}
    if provider_code:
        context["providerErrorCode"] = _truncate_error_text(provider_code, 80)
    if provider_message:
        context["providerErrorMessage"] = _truncate_error_text(provider_message, 240)
    return context


def _truncate_error_text(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _odds_api_keys() -> list[str]:
    keys: list[str] = []
    for value in (os.environ.get("ODDS_API_KEY"), os.environ.get("ODDS_API_KEYS")):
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


def _csv(value: str | None, default: str) -> list[str]:
    raw = value if value is not None else default
    items = [item.strip() for item in str(raw).split(",") if item.strip()]
    return items or [item.strip() for item in default.split(",") if item.strip()]


def _env_int(name: str, default: int, *, minimum: int) -> int:
    try:
        return max(minimum, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _norm_name(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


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
    comparability_key = str(primary_market.get("comparabilityKey") or _comparability_key({
        "sourceKey": primary_market.get("sourceKey"),
        "marketKey": primary_market.get("marketKey"),
        "marketType": market_type,
        "lineSignature": primary_market.get("lineSignature"),
        "providerKey": provider_key,
    }))
    primary_market["comparabilityKey"] = comparability_key
    path = _snapshot_path(event_id, provider_key, market_type, comparability_key)
    current = _snapshot_payload(primary_market)
    previous = None
    with _snapshot_lock:
        cached = _read_snapshot(path)
        snapshots = list(cached.get("snapshots") or []) if cached else []
        if snapshots:
            previous = snapshots[-1]
        if previous and previous.get("comparabilityKey") != current.get("comparabilityKey"):
            previous = None
        _attach_movement(primary_market, previous)
        snapshots.append(current)
        snapshots = snapshots[-200:]
        payload = {
            "version": SNAPSHOT_VERSION,
            "eventId": event_id,
            "providerKey": provider_key,
            "providerName": primary_market.get("providerName"),
            "marketType": market_type,
            "comparabilityKey": comparability_key,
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
        "sourceKey": primary_market.get("sourceKey"),
        "marketKey": primary_market.get("marketKey"),
        "marketGroupKey": primary_market.get("marketGroupKey"),
        "marketType": primary_market.get("marketType"),
        "lineSignature": primary_market.get("lineSignature"),
        "bookmakerKeys": primary_market.get("bookmakerKeys") or [],
        "oddsFormat": primary_market.get("oddsFormat"),
        "comparabilityKey": primary_market.get("comparabilityKey"),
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


def _snapshot_path(event_id: str, provider_key: str, market_type: str, comparability_key: str | None = None) -> Path:
    safe = _slug(f"{event_id}_{provider_key}_{market_type}_{comparability_key or 'default'}")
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


def _parse_decimal(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _normalize_odds_format(value: str | None) -> str:
    text = str(value or ODDS_API_DEFAULT_ODDS_FORMAT).strip().lower()
    if text in {"american", "us"}:
        return "american"
    if text in {"decimal", "eu", "european"}:
        return "decimal"
    return ODDS_API_DEFAULT_ODDS_FORMAT


def _snapshot_source_config(source_config: dict[str, Any] | None, odds_format: str) -> dict[str, Any]:
    config = source_config or {}
    return {
        "sportKey": config.get("sportKey"),
        "regions": config.get("regions"),
        "bookmakers": config.get("bookmakers"),
        "markets": config.get("markets"),
        "oddsFormat": _normalize_odds_format(config.get("oddsFormat") or odds_format),
    }


def _comparability_key(value: dict[str, Any]) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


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
