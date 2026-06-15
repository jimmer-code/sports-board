from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from wc_database import json_dumps, now_iso


GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
CLOB_BASE_URL = "https://clob.polymarket.com"
POLYMARKET_SPORTS_URL = "https://polymarket.com"
POLYMARKET_GAMES_PATH = "/zh/sports/world-cup/games"
HTTP_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
CLOB_HTTP_TIMEOUT = httpx.Timeout(4.0, connect=2.0)
USER_AGENT = "SportsBoard/1.0 (+local read-only market data)"
AUTO_MERGE_THRESHOLD = 0.86
WORLD_CUP_TERMS = ("world cup", "fifa", "2026 world cup", "fifa world cup")
TEAM_NAME_ALIASES = {
    "cape verde": {"cabo verde", "cvi", "cpv"},
    "cabo verde": {"cape verde", "cvi", "cpv"},
    "cod": {"cdr", "congo dr", "dr congo", "democratic republic of congo"},
    "congo dr": {"cod", "cdr", "dr congo", "democratic republic of congo"},
    "cro": {"hrv", "croatia"},
    "croatia": {"cro", "hrv"},
    "kor": {"kr", "south korea", "korea republic"},
    "south korea": {"kor", "kr", "korea republic"},
    "por": {"prt", "portugal"},
    "portugal": {"por", "prt"},
    "sui": {"che", "switzerland"},
    "switzerland": {"sui", "che"},
}
# Polymarket event slugs for FIFA World Cup match pages look like:
#   fifwc-usa-par-2026-06-12
#   fifwc-usa-par-2026-06-12-more-markets
#   fifwc-usa-par-2026-06-12-halftime-result
MATCH_EVENT_SLUG_RE = re.compile(
    r"^fifwc-(?P<home>[a-z]+)-(?P<away>[a-z]+)-(?P<date>\d{4}-\d{2}-\d{2})(?P<suffix>-[a-z0-9-]+)?$"
)
BUILD_ID_RE = re.compile(r'"buildId"\s*:\s*"(build-[^"]+)"')
BUILD_ID_CACHE: dict[str, Any] = {"value": None, "fetchedAt": 0.0}
BUILD_ID_CACHE_TTL = 3600  # 1 hour


class PolymarketProviderError(RuntimeError):
    pass


def polymarket_status() -> dict[str, Any]:
    return {
        "status": "available",
        "message": "Polymarket read-only public API integration is enabled when sync has discovered markets.",
        "signals": [],
    }


def fetch_world_cup_events(*, limit: int = 200, max_pages: int = 40) -> list[dict[str, Any]]:
    """Fetch World Cup match events from the Polymarket sports page Next.js API.

    The legacy Gamma API (gamma-api.polymarket.com) only exposes a single
    ``world-cup-winner`` event.  Individual match markets live on the
    Polymarket sports page at ``/zh/sports/world-cup/games`` and are served
    via the Next.js ``_next/data`` endpoint.  This function replaces the old
    Gamma pagination loop with a two-step fetch:

    1. Discover events via the list page (``games.json``).
    2. Fetch each eventʼs detail JSON to get the full market list.

    Results are returned in the same dict shape that the Gamma API used so
    downstream normalization (``normalize_gamma_events``) works unchanged.
    """
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        build_id = _get_build_id(client)
        list_data = _fetch_sports_page_games(client, build_id)
        schema_events = (
            list_data.get("pageProps", {})
            .get("collectionPageSchemaData", {})
            .get("events", [])
        )
        if not isinstance(schema_events, list) or not schema_events:
            return []

        events: list[dict[str, Any]] = []
        # Also fetch the tournament winner event from Gamma API (the only
        # World Cup event it reliably returns).
        gamma_events = _fetch_gamma_world_cup_events(client)
        events.extend(gamma_events)

        for schema_event in schema_events:
            if not isinstance(schema_event, dict):
                continue
            slug = str(schema_event.get("slug") or "").strip()
            if not slug:
                continue
            try:
                detail = _fetch_sports_page_event_detail(client, build_id, slug)
            except Exception:
                detail = None
            if detail and isinstance(detail, dict) and detail.get("markets"):
                events.append(detail)
            else:
                # Fall back to the schema-level event (has 1 market only).
                events.append(_schema_event_to_gamma_shape(schema_event))

    return events


def _get_build_id(client: httpx.Client) -> str:
    """Extract the current Next.js build ID from the games page HTML.

    The build ID is cached for *BUILD_ID_CACHE_TTL* seconds so repeated
    calls inside a single sync window do not re-fetch the page.
    """
    now_sec = datetime.now(timezone.utc).timestamp()
    cached = BUILD_ID_CACHE["value"]
    if cached and (now_sec - BUILD_ID_CACHE["fetchedAt"]) < BUILD_ID_CACHE_TTL:
        return cached
    response = client.get(f"{POLYMARKET_SPORTS_URL}{POLYMARKET_GAMES_PATH}")
    response.raise_for_status()
    match = BUILD_ID_RE.search(response.text)
    if not match:
        raise PolymarketProviderError(
            "Could not extract Next.js build ID from Polymarket sports page"
        )
    build_id = match.group(1)
    BUILD_ID_CACHE["value"] = build_id
    BUILD_ID_CACHE["fetchedAt"] = now_sec
    return build_id


def _fetch_sports_page_games(
    client: httpx.Client,
    build_id: str,
) -> dict[str, Any]:
    """Fetch the games list JSON from the Polymarket Next.js data endpoint."""
    url = f"{POLYMARKET_SPORTS_URL}/_next/data/{build_id}/zh/sports/world-cup/games.json"
    return _get_json(client, url, params={"locale": "zh", "league": "world-cup"})


def _fetch_sports_page_event_detail(
    client: httpx.Client,
    build_id: str,
    slug: str,
) -> dict[str, Any] | None:
    """Fetch a single eventʼs full market list from its Next.js detail JSON."""
    url = f"{POLYMARKET_SPORTS_URL}/_next/data/{build_id}/zh/sports/world-cup/{slug}.json"
    data = _get_json(client, url, params={
        "locale": "zh",
        "league": "world-cup",
        "event": slug,
    })
    sports_event = data.get("pageProps", {}).get("sportsEvent")
    return sports_event if isinstance(sports_event, dict) else None


def _fetch_gamma_world_cup_events(
    client: httpx.Client,
) -> list[dict[str, Any]]:
    """Fall back to the Gamma API for non-match events (e.g. tournament winner)."""
    try:
        data = _get_json(
            client,
            f"{GAMMA_BASE_URL}/events",
            params={
                "limit": "50",
                "active": "true",
                "closed": "false",
                "tag": "worldcup",
            },
        )
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [
        event for event in data
        if isinstance(event, dict) and _looks_world_cup_related(event)
    ]


def _schema_event_to_gamma_shape(schema_event: dict[str, Any]) -> dict[str, Any]:
    """Convert a ``collectionPageSchemaData`` event stub into the shape that
    ``normalize_gamma_events`` expects."""
    markets = schema_event.get("markets") or []
    return {
        "id": str(schema_event.get("slug") or ""),
        "slug": str(schema_event.get("slug") or ""),
        "title": str(schema_event.get("title") or ""),
        "description": "",
        "category": "sports",
        "startDate": str(schema_event.get("startDate") or ""),
        "endDate": str(schema_event.get("startDate") or ""),
        "active": True,
        "closed": False,
        "archived": False,
        "liquidity": 0,
        "volume": 0,
        "openInterest": 0,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "image": str(schema_event.get("image") or ""),
        "markets": [
            {
                "id": str(m.get("question") or ""),
                "question": str(m.get("question") or ""),
                "slug": str(schema_event.get("slug") or ""),
                "conditionId": "",
                "endDate": str(schema_event.get("startDate") or ""),
                "outcomes": list(m.get("outcomes") or []),
                "outcomePrices": [str(p) for p in (m.get("outcomePrices") or [])],
                "clobTokenIds": list(m.get("clobTokenIds") or []),
                "active": True,
                "closed": False,
                "liquidity": 0,
                "volume": 0,
            }
            for m in (markets if isinstance(markets, list) else [])
            if isinstance(m, dict)
        ],
    }


def fetch_event_by_slug(slug: str) -> dict[str, Any] | None:
    """Fetch a single Polymarket event by slug.

    Tries the sports-page Next.js API first (which carries the full market
    list for World Cup matches), then falls back to the legacy Gamma API.
    """
    # Derivative slugs (-more-markets, -halftime-result, etc.) are not
    # separate pages on the sports site — the base event already bundles
    # all markets.  Skip them early.
    base = _base_match_slug_from_event_slug(str(slug or ""))
    lookup_slug = base if base else str(slug or "").strip()
    if not lookup_slug:
        return None

    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        # 1) Try the sports-page detail endpoint
        try:
            build_id = _get_build_id(client)
            detail = _fetch_sports_page_event_detail(client, build_id, lookup_slug)
            if detail:
                return detail
        except Exception:
            pass

        # 2) Fall back to Gamma API
        try:
            data = _get_json(client, f"{GAMMA_BASE_URL}/events", params={"slug": lookup_slug})
        except Exception:
            data = _get_json(client, f"{GAMMA_BASE_URL}/events", params={"slug": str(slug or "")})

    if isinstance(data, list) and data:
        event = data[0]
        return event if isinstance(event, dict) else None
    return None


def fetch_clob_snapshot(token_id: str) -> dict[str, Any]:
    with httpx.Client(timeout=CLOB_HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        buy = _get_json_or_empty(client, f"{CLOB_BASE_URL}/price", params={"token_id": token_id, "side": "BUY"})
        sell = _get_json_or_empty(client, f"{CLOB_BASE_URL}/price", params={"token_id": token_id, "side": "SELL"})
        midpoint = _get_json_or_empty(client, f"{CLOB_BASE_URL}/midpoint", params={"token_id": token_id})
        spread = _get_json_or_empty(client, f"{CLOB_BASE_URL}/spread", params={"token_id": token_id})
        history = _get_json_or_empty(
            client,
            f"{CLOB_BASE_URL}/prices-history",
            params={"market": token_id, "interval": "1d"},
        )
    return {
        "buy": buy,
        "sell": sell,
        "midpoint": midpoint,
        "spread": spread,
        "history": history,
    }


def normalize_gamma_events(raw_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for event in raw_events:
        event_id = _safe_id("poly_event", event.get("id") or event.get("slug") or event.get("ticker"))
        markets = []
        for raw_market in event.get("markets") or []:
            if not isinstance(raw_market, dict):
                continue
            market = normalize_gamma_market(raw_market, event_id=event_id)
            if market:
                markets.append(market)
        normalized.append({
            "id": event_id,
            "polymarketEventId": _string_or_none(event.get("id")),
            "slug": _string_or_none(event.get("slug")),
            "title": _string_or_none(event.get("title")),
            "description": _string_or_none(event.get("description")),
            "category": _string_or_none(event.get("category")),
            "startDate": _string_or_none(event.get("startDate")),
            "endDate": _string_or_none(event.get("endDate")),
            "active": bool(event.get("active")),
            "closed": bool(event.get("closed")),
            "archived": bool(event.get("archived")),
            "liquidity": _float_or_none(event.get("liquidity") or event.get("liquidityNum")),
            "volume": _float_or_none(event.get("volume") or event.get("volumeNum")),
            "openInterest": _float_or_none(event.get("openInterest")),
            "updatedAtSource": _string_or_none(event.get("updatedAt") or event.get("published_at")),
            "rawEventHash": _hash_payload(event),
            "markets": markets,
        })
    return normalized


def normalize_gamma_market(raw_market: dict[str, Any], *, event_id: str) -> dict[str, Any] | None:
    market_id_raw = raw_market.get("id") or raw_market.get("slug") or raw_market.get("conditionId")
    if not market_id_raw:
        return None
    outcomes = _parse_array(raw_market.get("outcomes"))
    token_ids = [str(item) for item in _parse_array(raw_market.get("clobTokenIds") or raw_market.get("tokens")) if item]
    outcome_prices = [_float_or_none(item) for item in _parse_array(raw_market.get("outcomePrices"))]
    question = _string_or_none(raw_market.get("question")) or _string_or_none(raw_market.get("title")) or ""
    sports_market_type = _string_or_none(raw_market.get("sportsMarketType") or raw_market.get("marketType"))
    return {
        "id": _safe_id("poly_market", market_id_raw),
        "polymarketMarketId": _string_or_none(raw_market.get("id")),
        "eventId": event_id,
        "slug": _string_or_none(raw_market.get("slug")),
        "conditionId": _string_or_none(raw_market.get("conditionId")),
        "questionId": _string_or_none(raw_market.get("questionID") or raw_market.get("questionId")),
        "question": question,
        "clobTokenIds": token_ids,
        "outcomes": [str(item) for item in outcomes],
        "outcomePrices": outcome_prices,
        "marketCategory": _category_from_sports_market_type(sports_market_type) or classify_market_category(question or raw_market.get("slug") or ""),
        "sportsMarketType": sports_market_type,
        "liquidity": _float_or_none(raw_market.get("liquidity") or raw_market.get("liquidityNum")),
        "volume": _float_or_none(raw_market.get("volume") or raw_market.get("volumeNum")),
        "active": bool(raw_market.get("active")),
        "closed": bool(raw_market.get("closed")),
        "acceptingOrders": _bool_or_none(raw_market.get("acceptingOrders") or raw_market.get("enableOrderBook")),
        "endDate": _string_or_none(raw_market.get("endDate") or raw_market.get("endDateIso")),
        "lastUpdate": _string_or_none(raw_market.get("updatedAt")),
        "rawMarketHash": _hash_payload(raw_market),
    }


def _category_from_sports_market_type(sports_market_type: str | None) -> str | None:
    if not sports_market_type:
        return None
    value = str(sports_market_type).lower().strip()
    mapping = {
        "moneyline": "match_winner",
        "spreads": "spread",
        "totals": "total",
        "first_half_totals": "total",
        "second_half_totals": "total",
        "soccer_team_totals": "total",
        "soccer_first_half_team_totals": "total",
        "soccer_second_half_team_totals": "total",
        "both_teams_to_score": "both_teams_to_score",
        "both_teams_to_score_first_half": "both_teams_to_score",
        "both_teams_to_score_second_half": "both_teams_to_score",
    }
    return mapping.get(value)


def classify_market_category(text: str) -> str:
    value = _normalize_text(text)
    if not value:
        return "other"
    if re.search(r"\b(exact|correct)\s+score\b|\bscoreline\b", value):
        return "exact_score"
    if re.search(r"\bo[ /]*u\b|\bover[ /]*under\b|\btotal\b|\btotal corners\b", value):
        return "total"
    if re.search(r"\bspread\s*:?\b|\(\s*[+-]?\d+(?:\.5)?\s*\)", value):
        return "spread"
    if re.search(r"\bboth teams to score\b", value):
        return "both_teams_to_score"
    if "world cup" in value and re.search(r"\b(winner|champion|win(?:\s+the)?(?:\s+2026)?(?:\s+fifa)?\s+world cup)\b", value):
        return "tournament_winner"
    if re.search(r"\b(win|winner|top)\s+(the\s+)?group\b|\bgroup winner\b", value):
        return "group_winner"
    if re.search(r"\b(round of 16|last 16|knockout|advance|qualify|reach)\b", value):
        return "advance_round_of_16"
    if re.search(r"\b(beat|defeat|match winner|moneyline|win against|will\s+\w+\s+win)\b", value):
        return "match_winner"
    if re.search(r"\bdraw\b|\btie\b", value):
        return "match_winner"
    return "other"


def build_mapping_candidates(
    market: dict[str, Any],
    *,
    teams: list[dict[str, Any]],
    matches: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    text = _normalize_text(" ".join(str(market.get(key) or "") for key in ("question", "slug")))
    candidates: list[dict[str, Any]] = []
    matched_teams = []
    for team in teams:
        score, evidence = _team_match_score(text, team)
        if score:
            matched_teams.append((team, score, evidence))
            candidates.append(_candidate(
                market,
                target_type="team",
                target_id=team.get("id"),
                confidence=score,
                evidence=evidence,
            ))
    for match in matches:
        home = match.get("homeTeam") or {}
        away = match.get("awayTeam") or {}
        home_score, home_evidence = _team_match_score(text, home)
        away_score, away_evidence = _team_match_score(text, away)
        if home_score and away_score:
            confidence = min(0.98, 0.76 + ((home_score + away_score) / 8))
            if market.get("marketCategory") == "match_winner":
                confidence += 0.04
            candidates.append(_candidate(
                market,
                target_type="match",
                target_id=match.get("id"),
                confidence=min(confidence, 0.99),
                evidence=home_evidence + away_evidence + ["both_match_teams_named"],
            ))
    candidates.sort(key=lambda item: item["confidence"], reverse=True)
    return candidates


def normalize_clob_price_snapshot(
    *,
    market_id: str,
    token_id: str,
    outcome_label: str | None,
    buy_price: dict[str, Any] | None,
    sell_price: dict[str, Any] | None,
    midpoint: dict[str, Any] | None,
    spread: dict[str, Any] | None,
    history: dict[str, Any] | None,
) -> dict[str, Any]:
    history_summary = _summarize_history((history or {}).get("history") or [])
    payload = {
        "market_id": market_id,
        "token_id": token_id,
        "buy": buy_price or {},
        "sell": sell_price or {},
        "midpoint": midpoint or {},
        "spread": spread or {},
        "history": history_summary,
    }
    return {
        "id": "poly_price_" + hashlib.sha1(json_dumps(payload).encode("utf-8")).hexdigest()[:20],
        "marketId": market_id,
        "tokenId": token_id,
        "outcomeLabel": outcome_label,
        "bestAsk": _float_or_none((buy_price or {}).get("price")),
        "bestBid": _float_or_none((sell_price or {}).get("price")),
        "midpoint": _float_or_none((midpoint or {}).get("mid")),
        "spread": _float_or_none((spread or {}).get("spread")),
        "lastTradePrice": None,
        "orderbookHash": None,
        "priceHistorySummary": history_summary,
        "capturedAt": now_iso(),
        "status": "ok" if any([buy_price, sell_price, midpoint, spread, history_summary]) else "unavailable",
    }


def token_snapshots_for_market(market: dict[str, Any], *, max_tokens: int = 4) -> list[dict[str, Any]]:
    snapshots = []
    outcomes = market.get("outcomes") or []
    for index, token_id in enumerate((market.get("clobTokenIds") or [])[:max_tokens]):
        try:
            raw = fetch_clob_snapshot(str(token_id))
        except Exception:
            raw = {}
        snapshots.append(normalize_clob_price_snapshot(
            market_id=market["id"],
            token_id=str(token_id),
            outcome_label=str(outcomes[index]) if index < len(outcomes) else None,
            buy_price=raw.get("buy"),
            sell_price=raw.get("sell"),
            midpoint=raw.get("midpoint"),
            spread=raw.get("spread"),
            history=raw.get("history"),
        ))
    return snapshots


def _get_json(client: httpx.Client, url: str, *, params: dict[str, str] | None = None) -> Any:
    try:
        response = client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise PolymarketProviderError(f"Polymarket request timed out: {exc}")
    except httpx.HTTPError as exc:
        raise PolymarketProviderError(f"Polymarket request failed: {exc}")
    if response.status_code >= 400:
        raise PolymarketProviderError(f"Polymarket provider returned HTTP {response.status_code}.")
    return response.json()


def _get_json_or_empty(client: httpx.Client, url: str, *, params: dict[str, str] | None = None) -> dict[str, Any]:
    try:
        data = _get_json(client, url, params=params)
    except PolymarketProviderError as exc:
        message = str(exc)
        if "HTTP 5" in message or "timed out" in message.lower():
            raise
        return {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _looks_world_cup_related(event: dict[str, Any]) -> bool:
    text = _normalize_text(" ".join(str(event.get(key) or "") for key in ("title", "slug", "ticker", "description", "category")))
    if any(term in text for term in ("nba", "nfl", "cricket", "lol:", "league of legends", "esports world cup", "dota", "cs2", "valorant")):
        return False
    return any(term in text for term in WORLD_CUP_TERMS)


def _base_match_slug_from_event_slug(slug: str) -> str | None:
    match = MATCH_EVENT_SLUG_RE.match(str(slug or ""))
    if not match:
        return None
    base = f"fifwc-{match.group('home')}-{match.group('away')}-{match.group('date')}"
    return base if base != slug else None


def _parse_array(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _summarize_history(history: list[Any]) -> dict[str, Any]:
    points = []
    for item in history:
        if not isinstance(item, dict):
            continue
        price = _float_or_none(item.get("p"))
        timestamp = item.get("t")
        if price is not None:
            points.append({"t": timestamp, "p": price})
    if not points:
        return {}
    prices = [point["p"] for point in points]
    return {
        "points": len(points),
        "first": prices[0],
        "last": prices[-1],
        "min": min(prices),
        "max": max(prices),
        "change": round(prices[-1] - prices[0], 6),
        "startTs": points[0]["t"],
        "endTs": points[-1]["t"],
    }


def _candidate(
    market: dict[str, Any],
    *,
    target_type: str,
    target_id: str | None,
    confidence: float,
    evidence: list[str],
) -> dict[str, Any]:
    confidence = round(max(0.0, min(confidence, 0.99)), 3)
    return {
        "id": "poly_map_" + hashlib.sha1(
            f"{market.get('id')}|{target_type}|{target_id}|{confidence}|{','.join(evidence)}".encode("utf-8")
        ).hexdigest()[:18],
        "sourceType": "polymarket_market",
        "sourceId": market.get("id"),
        "targetType": target_type,
        "targetId": target_id,
        "confidence": confidence,
        "evidence": evidence,
        "marketCategory": market.get("marketCategory"),
        "status": "auto_merged" if confidence >= AUTO_MERGE_THRESHOLD else "needs_review",
        "autoMerged": confidence >= AUTO_MERGE_THRESHOLD,
        "createdAt": now_iso(),
    }


def _team_match_score(text: str, team: dict[str, Any]) -> tuple[float, list[str]]:
    evidence = []
    names = [team.get("displayName"), team.get("shortName"), team.get("countryCode")]
    names.extend(team.get("aliases") or [])
    expanded_names = list(names)
    for name in names:
        normalized_name = _normalize_text(str(name or ""))
        expanded_names.extend(TEAM_NAME_ALIASES.get(normalized_name, set()))
    for name in expanded_names:
        normalized = _normalize_text(str(name or ""))
        if not normalized:
            continue
        if re.search(rf"\b{re.escape(normalized)}\b", text):
            evidence.append(f"alias:{normalized}")
    if not evidence:
        return 0.0, []
    confidence = 0.58 + min(len(evidence), 3) * 0.08
    return min(confidence, 0.84), evidence


def _safe_id(prefix: str, value: Any) -> str:
    raw = re.sub(r"[^a-z0-9]+", "_", str(value).lower()).strip("_") or "unknown"
    return f"{prefix}_{raw[:80]}"


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value.lower())).strip()


def _team_names_from_title(title: str) -> tuple[str, str] | None:
    """Extract (home, away) normalized team names from a match title.

    Supports both English ("Germany vs. Curaçao") and Chinese ("瑞典vs突尼斯")
    formats.
    """
    text = str(title or "").strip()
    if not text:
        return None
    # Try " vs. " / " vs " / "vs." / "vs" split first (English).
    for sep in (" vs. ", " vs ", " vs.", "vs."):
        parts = text.split(sep, 1)
        if len(parts) == 2:
            return _normalize_text(parts[0]), _normalize_text(parts[1])
    # Try Chinese "vs" (no spaces, with or without dot).
    # "瑞典vs突尼斯" → split on "vs" that is surrounded by non-space chars.
    match = re.match(r"(.+?)vs\.?(.+)", text)
    if match:
        return _normalize_text(match.group(1)), _normalize_text(match.group(2))
    return None


def extract_match_probabilities(event: dict[str, Any]) -> dict[str, Any] | None:
    """Derive 1X2 (home / draw / away) probabilities from the three moneyline markets.

    Polymarket lists each match outcome as a separate binary Yes/No market.
    When all three are present we can read their Yes prices directly; otherwise
    we fall back to the best available partial set.
    """
    markets = event.get("markets") or []
    if not markets:
        return None

    home_win = draw = away_win = None
    home_market = draw_market = away_market = None

    # Try to get team names from the eventʼs ``teams`` field (Gamma API) or
    # from the event title (sports page API: "Germany vs. Curaçao").
    teams = event.get("teams") or []
    home_team = next((t for t in teams if t.get("ordering") == "home"), None)
    away_team = next((t for t in teams if t.get("ordering") == "away"), None)
    home_name = _normalize_text(str(home_team.get("name") or home_team.get("abbreviation") or "")) if home_team else ""
    away_name = _normalize_text(str(away_team.get("name") or away_team.get("abbreviation") or "")) if away_team else ""

    if not home_name or not away_name:
        # Fall back to the event title / slug
        title_names = _team_names_from_title(
            str(event.get("title") or event.get("slug") or "")
        )
        if title_names:
            home_name = home_name or title_names[0]
            away_name = away_name or title_names[1]

    # Collect ALL match-winner candidates; prefer the ones that carry a
    # date (the real moneyline) over derived / exotic winners.
    candidates: list[dict[str, Any]] = []
    derivative_terms = (
        "half",
        "halftime",
        "second half",
        "1st half",
        "2nd half",
        "first half",
        "team to score",
        "corners",
        "cards",
        "bookings",
    )
    for market in markets:
        raw_question = str(market.get("question") or "")
        raw_group_title = str(market.get("groupItemTitle") or "")
        question = _normalize_text(raw_question)
        slug = _normalize_text(str(market.get("slug") or ""))
        group_title = _normalize_text(raw_group_title)
        haystack = " ".join(part for part in (question, slug, group_title) if part)
        raw_haystack = " ".join((raw_question, raw_group_title)).lower()
        if any(term in haystack or term in raw_haystack for term in derivative_terms):
            continue
        sports_market_type = _string_or_none(market.get("sportsMarketType"))
        category = _category_from_sports_market_type(sports_market_type) or classify_market_category(question)
        if category not in {"match_winner", "draw_no_bet"}:
            continue
        outcomes = _parse_array(market.get("outcomes"))
        prices = [_float_or_none(p) for p in _parse_array(market.get("outcomePrices"))]
        yes_price = prices[0] if prices else _float_or_none(market.get("lastTradePrice"))
        if yes_price is None:
            continue
        # Is this a "true" moneyline (contains a date)?
        has_date = bool(re.search(r"\d{4}-\d{2}-\d{2}", str(market.get("question") or "")))
        candidates.append({
            "question": question,
            "raw_question": str(market.get("question") or ""),
            "haystack": haystack,
            "raw_haystack": raw_haystack,
            "yes_price": yes_price,
            "has_date": has_date,
            "market": market,
        })

    # Sort: prefer date-carrying (real moneyline) markets first.
    candidates.sort(key=lambda c: (not c["has_date"], c["yes_price"]))

    for c in candidates:
        question = c["haystack"]
        raw_haystack = c["raw_haystack"]
        yes_price = c["yes_price"]
        # Heuristic: the draw market explicitly mentions "draw".
        if "draw" in question or "tie" in question or "平局" in raw_haystack or "打平" in raw_haystack:
            if draw is None:
                draw = yes_price
                draw_market = c["market"]
            continue
        # Assign to home/away by team name presence.
        if home_name and home_name in question:
            if home_win is None:
                home_win = yes_price
                home_market = c["market"]
        elif away_name and away_name in question:
            if away_win is None:
                away_win = yes_price
                away_market = c["market"]
        elif home_win is None:
            home_win = yes_price
            home_market = c["market"]
        elif away_win is None:
            away_win = yes_price
            away_market = c["market"]

    if home_win is None and draw is None and away_win is None:
        return None

    if home_win is None or draw is None or away_win is None:
        return None

    probs = {"home": home_win, "draw": draw, "away": away_win}
    defined = {k: v for k, v in probs.items() if v is not None}
    return {
        "home": defined.get("home"),
        "draw": defined.get("draw"),
        "away": defined.get("away"),
        "source": "polymarket_moneyline",
        "markets": {
            "home": home_market,
            "draw": draw_market,
            "away": away_market,
        },
        "event": event,
    }


def group_events_by_match(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group Polymarket events that refer to the same FIFA World Cup match.

    The base match key is derived from the event slug pattern
    ``fifwc-<home>-<away>-<YYYY-MM-DD>``. Related events add suffixes such as
    ``-more-markets``, ``-halftime-result`` or ``-exact-score``.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        slug = str(event.get("slug") or "")
        match = MATCH_EVENT_SLUG_RE.match(slug)
        if not match:
            continue
        key = f"fifwc-{match.group('home')}-{match.group('away')}-{match.group('date')}"
        groups.setdefault(key, []).append(event)
    return groups


def build_match_signal_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a concise match-level summary from one or more Polymarket events.

    The summary includes 1X2 probabilities, the most liquid spread line, and the
    closest standard total (O/U 2.5 when available). This is the payload shown
    in the detail panel next to bookmaker odds.
    """
    if not events:
        return {"status": "no_data"}

    base_event = next((e for e in events if not str(e.get("slug") or "").endswith(("-more-markets", "-halftime-result", "-exact-score", "-player-props"))), events[0])
    probabilities = extract_match_probabilities(base_event)

    all_markets: list[dict[str, Any]] = []
    for event in events:
        all_markets.extend(event.get("markets") or [])

    # Spreads: collect all lines, pair home/away at the same absolute point,
    # rank by combined volume, and expose the top 3.
    spread_markets = [
        m for m in all_markets
        if (_category_from_sports_market_type(m.get("sportsMarketType"))
            or classify_market_category(str(m.get("question") or ""))) == "spread"
    ]
    top_spreads: list[dict[str, Any]] = []
    if spread_markets:
        # Group by absolute point value (e.g. 1.5, 2.5, 3.5).
        by_point: dict[float, list[dict[str, Any]]] = {}
        for m in spread_markets:
            title = str(m.get("groupItemTitle") or m.get("question") or "")
            pm = re.search(r"\(\s*([+-]?\d+(?:\.5)?)\s*\)", title)
            point = abs(_float_or_none(pm.group(1)) or 0) if pm else None
            if point is None:
                continue
            by_point.setdefault(point, []).append(m)

        def _market_volume(m: dict[str, Any]) -> float:
            return _float_or_none(m.get("volume")) or _float_or_none(m.get("liquidityNum") or m.get("liquidity")) or 0.0

        ranked_lines: list[tuple[float, float, list[dict[str, Any]]]] = []
        for point, markets in by_point.items():
            combined_vol = sum(_market_volume(m) for m in markets)
            ranked_lines.append((combined_vol, point, markets))
        ranked_lines.sort(reverse=True)

        for combined_vol, point, markets in ranked_lines[:3]:
            # Find the market where the named team gives the goals (negative point).
            # This is the "favorite" side for this line.
            fav_market = None
            for m in markets:
                title = str(m.get("groupItemTitle") or m.get("question") or "")
                pm = re.search(r"\(\s*([+-]?\d+(?:\.5)?)\s*\)", title)
                m_point = _float_or_none(pm.group(1)) if pm else None
                if m_point is not None and m_point < 0:
                    fav_market = m
                    break
            if fav_market is None:
                fav_market = markets[0]

            fav_title = str(fav_market.get("groupItemTitle") or fav_market.get("question") or "")
            fav_outcomes = _parse_array(fav_market.get("outcomes"))
            fav_prices = [_float_or_none(p) for p in _parse_array(fav_market.get("outcomePrices"))]

            favorite_team = str(fav_outcomes[0]) if fav_outcomes else "Favorite"
            underdog_team = str(fav_outcomes[1]) if len(fav_outcomes) > 1 else "Underdog"
            favorite_price = fav_prices[0] if fav_prices else None
            # The underdog covering +X ≈ 1 − favorite covering −X (the "No" side).
            underdog_price = fav_prices[1] if len(fav_prices) > 1 else (
                round(1 - favorite_price, 4) if favorite_price is not None else None
            )

            top_spreads.append({
                "point": -point,
                "pointDisplay": f"±{point:g}",
                "favoriteOutcome": favorite_team,
                "favoritePrice": favorite_price,
                "underdogOutcome": underdog_team,
                "underdogPrice": underdog_price,
                "combinedVolume": combined_vol,
                "label": f"Spread ±{point:g}",
            })

    # Primary spread = the highest-volume line.
    spread = top_spreads[0] if top_spreads else None
    # Remove primary from the list (secondary spreads).
    secondary_spreads = top_spreads[1:] if len(top_spreads) > 1 else []

    # Totals: rank by volume (no 2.5 preference), expose top 3.
    _NON_GOALS_TOTAL_WORDS = {"corner", "corners", "card", "cards", "booking", "bookings", "shot", "shots", "tackle", "tackles", "foul", "fouls", "offsides", "throw", "goal kick", "save", "saves"}
    def _is_goals_total(m: dict[str, Any]) -> bool:
        title = _normalize_text(str(m.get("groupItemTitle") or m.get("question") or ""))
        return not any(w in title for w in _NON_GOALS_TOTAL_WORDS)

    total_markets = [
        m for m in all_markets
        if (_category_from_sports_market_type(m.get("sportsMarketType"))
            or classify_market_category(str(m.get("question") or ""))) == "total"
        and _is_goals_total(m)
    ]
    top_totals: list[dict[str, Any]] = []
    if total_markets:
        def _market_volume_total(m: dict[str, Any]) -> float:
            return _float_or_none(m.get("volume")) or _float_or_none(m.get("liquidityNum") or m.get("liquidity")) or 0.0

        # Deduplicate by point line — keep the highest-volume market per line.
        by_total_point: dict[float, dict[str, Any]] = {}
        for m in total_markets:
            title = str(m.get("groupItemTitle") or m.get("question") or "")
            pm = re.search(r"o\s*/\s*u\s*(\d+(?:\.\d+)?)", title, re.IGNORECASE)
            point = _float_or_none(pm.group(1)) if pm else None
            if point is None:
                continue
            if point not in by_total_point or _market_volume_total(m) > _market_volume_total(by_total_point[point]):
                by_total_point[point] = m

        ranked_totals = sorted(by_total_point.items(), key=lambda kv: _market_volume_total(kv[1]), reverse=True)

        for point, m in ranked_totals[:3]:
            outcomes = _parse_array(m.get("outcomes"))
            prices = [_float_or_none(p) for p in _parse_array(m.get("outcomePrices"))]
            top_totals.append({
                "point": point,
                "overPrice": prices[0] if len(prices) > 0 else None,
                "underPrice": prices[1] if len(prices) > 1 else None,
                "volume": _market_volume_total(m),
                "label": str(m.get("groupItemTitle") or m.get("question") or ""),
            })

    total = top_totals[0] if top_totals else None
    secondary_totals = top_totals[1:] if len(top_totals) > 1 else []

    has_spread = spread is not None
    has_total = total is not None
    return {
        "status": "available" if probabilities or has_spread or has_total else "no_data",
        "eventSlug": base_event.get("slug"),
        "eventTitle": base_event.get("title"),
        "updatedAt": base_event.get("updatedAt"),
        "marketStatuses": {
            "moneyline": "available" if probabilities else "no_data",
            "spread": "available" if has_spread else "no_data",
            "total": "available" if has_total else "no_data",
        },
        "probabilities": {
            "home": probabilities["home"] if probabilities else None,
            "draw": probabilities["draw"] if probabilities else None,
            "away": probabilities["away"] if probabilities else None,
        } if probabilities else None,
        "spread": spread,
        "total": total,
        "secondarySpreads": secondary_spreads,
        "secondaryTotals": secondary_totals,
        "sourceUrl": f"https://polymarket.com/event/{base_event.get('slug')}",
    }


def _hash_payload(value: Any) -> str:
    return "sha256:" + hashlib.sha256(json_dumps(value).encode("utf-8")).hexdigest()


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _bool_or_none(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
