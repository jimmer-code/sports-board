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
HTTP_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
CLOB_HTTP_TIMEOUT = httpx.Timeout(4.0, connect=2.0)
USER_AGENT = "SportsBoard/1.0 (+local read-only market data)"
AUTO_MERGE_THRESHOLD = 0.86
WORLD_CUP_TERMS = ("world cup", "fifa", "2026 world cup", "fifa world cup")
TEAM_NAME_ALIASES = {
    "cape verde": {"cabo verde", "cvi", "cpv"},
    "cabo verde": {"cape verde", "cvi", "cpv"},
}
# Polymarket event slugs for FIFA World Cup match pages look like:
#   fifwc-usa-par-2026-06-12
#   fifwc-usa-par-2026-06-12-more-markets
#   fifwc-usa-par-2026-06-12-halftime-result
MATCH_EVENT_SLUG_RE = re.compile(
    r"^fifwc-(?P<home>[a-z]+)-(?P<away>[a-z]+)-(?P<date>\d{4}-\d{2}-\d{2})(?P<suffix>-[a-z0-9-]+)?$"
)


class PolymarketProviderError(RuntimeError):
    pass


def polymarket_status() -> dict[str, Any]:
    return {
        "status": "available",
        "message": "Polymarket read-only public API integration is enabled when sync has discovered markets.",
        "signals": [],
    }


def fetch_world_cup_events(*, limit: int = 200, max_pages: int = 40) -> list[dict[str, Any]]:
    events_by_id: dict[str, dict[str, Any]] = {}
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        for page in range(max(1, max_pages)):
            params = {
                "limit": str(max(1, min(limit, 200))),
                "offset": str(page * limit),
                "active": "true",
                "closed": "false",
            }
            data = _get_json(client, f"{GAMMA_BASE_URL}/events", params=params)
            if not isinstance(data, list) or not data:
                break
            for event in data:
                if not isinstance(event, dict):
                    continue
                if _looks_world_cup_related(event):
                    events_by_id[str(event.get("id") or event.get("slug"))] = event
        existing_slugs = {str(event.get("slug") or "") for event in events_by_id.values()}
        base_slugs = {
            base_slug
            for event in events_by_id.values()
            for base_slug in [_base_match_slug_from_event_slug(str(event.get("slug") or ""))]
            if base_slug and base_slug not in existing_slugs
        }
        for slug in sorted(base_slugs):
            data = _get_json(client, f"{GAMMA_BASE_URL}/events", params={"slug": slug})
            if isinstance(data, list) and data and isinstance(data[0], dict):
                event = data[0]
                if _looks_world_cup_related(event):
                    events_by_id[str(event.get("id") or event.get("slug"))] = event
    return list(events_by_id.values())


def fetch_event_by_slug(slug: str) -> dict[str, Any] | None:
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        data = _get_json(client, f"{GAMMA_BASE_URL}/events", params={"slug": slug})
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
    if re.search(r"\bo/u\b|\bover/under\b|\btotal\b|\btotal corners\b", value):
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
    teams = event.get("teams") or []
    home_team = next((t for t in teams if t.get("ordering") == "home"), None)
    away_team = next((t for t in teams if t.get("ordering") == "away"), None)
    home_name = _normalize_text(str(home_team.get("name") or home_team.get("abbreviation") or "")) if home_team else ""
    away_name = _normalize_text(str(away_team.get("name") or away_team.get("abbreviation") or "")) if away_team else ""

    for market in markets:
        question = _normalize_text(str(market.get("question") or ""))
        sports_market_type = _string_or_none(market.get("sportsMarketType"))
        category = _category_from_sports_market_type(sports_market_type) or classify_market_category(question)
        if category != "match_winner":
            continue
        outcomes = _parse_array(market.get("outcomes"))
        prices = [_float_or_none(p) for p in _parse_array(market.get("outcomePrices"))]
        yes_price = prices[0] if prices else _float_or_none(market.get("lastTradePrice"))
        if yes_price is None:
            continue
        # Heuristic: the draw market explicitly mentions "draw".
        if "draw" in question:
            draw = yes_price
            draw_market = market
            continue
        # Assign to home/away by team name presence.
        if home_name and home_name in question:
            home_win = yes_price
            home_market = market
        elif away_name and away_name in question:
            away_win = yes_price
            away_market = market
        elif home_win is None:
            home_win = yes_price
            home_market = market
        elif away_win is None:
            away_win = yes_price
            away_market = market

    if home_win is None and draw is None and away_win is None:
        return None

    # Normalize to a proper 1X2 distribution when all three are present.
    probs = {"home": home_win, "draw": draw, "away": away_win}
    defined = {k: v for k, v in probs.items() if v is not None}
    total = sum(defined.values())
    if total > 0 and len(defined) == 3:
        defined = {k: round(v / total, 6) for k, v in defined.items()}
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

    # Spreads: pick the main line with the highest combined liquidity.
    spread_markets = [m for m in all_markets if (m.get("sportsMarketType") or classify_market_category(str(m.get("question") or ""))) == "spread"]
    spread = None
    if spread_markets:
        def spread_liquidity(m: dict[str, Any]) -> float:
            return _float_or_none(m.get("liquidityNum") or m.get("liquidity")) or 0.0
        main = max(spread_markets, key=spread_liquidity)
        title = str(main.get("groupItemTitle") or main.get("question") or "")
        point_match = re.search(r"\(\s*([+-]?\d+(?:\.5)?)\s*\)", title)
        point = _float_or_none(point_match.group(1)) if point_match else None
        outcomes = _parse_array(main.get("outcomes"))
        prices = [_float_or_none(p) for p in _parse_array(main.get("outcomePrices"))]
        spread = {
            "point": point,
            "label": title,
            "homePrice": prices[0] if len(prices) > 0 else None,
            "awayPrice": prices[1] if len(prices) > 1 else None,
            "homeOutcome": str(outcomes[0]) if len(outcomes) > 0 else None,
            "awayOutcome": str(outcomes[1]) if len(outcomes) > 1 else None,
            "liquidity": _float_or_none(main.get("liquidityNum") or main.get("liquidity")),
        }

    # Totals: prefer O/U 2.5 goals, otherwise the most liquid goals total.
    # Exclude non-goals markets (corners, cards, bookings, shots, tackles etc.)
    _NON_GOALS_TOTAL_WORDS = {"corner", "corners", "card", "cards", "booking", "bookings", "shot", "shots", "tackle", "tackles", "foul", "fouls", "offsides", "throw", "goal kick", "save", "saves"}
    def _is_goals_total(m: dict[str, Any]) -> bool:
        title = _normalize_text(str(m.get("groupItemTitle") or m.get("question") or ""))
        return not any(w in title for w in _NON_GOALS_TOTAL_WORDS)
    total_markets = [
        m for m in all_markets
        if (m.get("sportsMarketType") or classify_market_category(str(m.get("question") or ""))) == "total"
        and _is_goals_total(m)
    ]
    total = None
    if total_markets:
        def total_key(m: dict[str, Any]) -> tuple[float, float]:
            title = str(m.get("groupItemTitle") or m.get("question") or "")
            point_match = re.search(r"o/u\s*(\d+(?:\.5)?)", _normalize_text(title))
            point = _float_or_none(point_match.group(1)) if point_match else 99.0
            # Prefer 2.5, then by liquidity.
            return (abs(point - 2.5), -(_float_or_none(m.get("liquidityNum") or m.get("liquidity")) or 0.0))
        main = min(total_markets, key=total_key)
        title = str(main.get("groupItemTitle") or main.get("question") or "")
        point_match = re.search(r"o/u\s*(\d+(?:\.5)?)", _normalize_text(title))
        point = _float_or_none(point_match.group(1)) if point_match else None
        outcomes = _parse_array(main.get("outcomes"))
        prices = [_float_or_none(p) for p in _parse_array(main.get("outcomePrices"))]
        total = {
            "point": point,
            "label": title,
            "overPrice": prices[0] if len(prices) > 0 else None,
            "underPrice": prices[1] if len(prices) > 1 else None,
            "liquidity": _float_or_none(main.get("liquidityNum") or main.get("liquidity")),
        }

    return {
        "status": "available" if probabilities else "no_moneyline",
        "eventSlug": base_event.get("slug"),
        "eventTitle": base_event.get("title"),
        "updatedAt": base_event.get("updatedAt"),
        "probabilities": {
            "home": probabilities["home"] if probabilities else None,
            "draw": probabilities["draw"] if probabilities else None,
            "away": probabilities["away"] if probabilities else None,
        } if probabilities else None,
        "spread": spread,
        "total": total,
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
