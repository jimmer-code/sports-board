from __future__ import annotations

import math
import re
from typing import Any


PROHIBITED_PATTERNS = [
    "sure win",
    "sure-win",
    "guaranteed",
    "guarantee",
    "lock",
    "must win",
    "must-win",
    "must bet",
    "must-bet",
    "recommended bet",
    "recommended wager",
    "betting pick",
    "bet on",
    "can't lose",
    "cannot lose",
    "free money",
    "wager",
    "stake",
    "稳赢",
    "必胜",
    "下注",
    "投注",
    "押注",
    "稳胆",
    "包赢",
    "保赢",
    "肯定赢",
    "成定局",
    "稳了",
    "铁定",
    "锁定胜局",
    "梭哈",
]

RESPONSIBLE_USE_TEXT = "赔率仅供参考，不构成操作建议。"
NO_GUARANTEE_TEXT = "足球结果有不确定性。"


def enrich_event_analysis(event: dict[str, Any]) -> dict[str, Any]:
    odds = event.get("odds")
    data_quality = list(event.get("dataQuality") or [])
    team_context = list(event.get("teamContext") or [])
    if odds:
        odds.update(_odds_labels(odds, event))
    notices = build_data_quality_notices(odds, team_context, data_quality)
    event["dataQuality"] = _dedupe_notices(notices)
    event["analysis"] = build_analysis_summary(event)
    event["aiAnalysisAvailable"] = event.get("sport") == "wc" and bool(event.get("home") and event.get("away"))
    return event


def build_analysis_summary(event: dict[str, Any]) -> dict[str, Any]:
    odds = event.get("odds") or {}
    primary = odds.get("primaryMarket") or {}
    outcomes = primary.get("outcomes") or []
    team_context = event.get("teamContext") or []
    confidence = odds.get("confidence") or "data_limited"
    freshness = (primary.get("freshness") or {}).get("state")
    if freshness == "stale":
        confidence = "stale"

    market_text = _market_probability_text(odds, primary, outcomes)
    context_text = _context_text(team_context)
    supporting = build_supporting_reasons(event)
    caution = build_caution_reasons(event)
    headline = odds.get("marketSummary") or "市场数据有限。"
    if not odds:
        headline = "暂无赔率。"

    return {
        "headline": sanitize_text(headline),
        "confidence": confidence,
        "marketProbabilityText": sanitize_text(market_text),
        "contextText": sanitize_text(context_text),
        "supportingReasons": supporting,
        "cautionReasons": caution,
        "responsibleUseText": RESPONSIBLE_USE_TEXT if odds else "",
        "noGuaranteeText": NO_GUARANTEE_TEXT,
        "poissonMatrix": build_poisson_matrix(event),
    }


def build_poisson_matrix(event: dict[str, Any]) -> dict[str, Any] | None:
    """Derive expected goals per team from spread + total markets, run a 5x5 Poisson simulation.

    Returns ``None`` when no usable odds inputs exist. Returns a coarse result
    (source='h2h_only') when only h2h is available, and a full result
    (source='spread_and_total') when both spread and total are available.
    The matrix is the statistical baseline that the score prediction reasoning
    can choose to follow or override.
    """
    odds = event.get("odds") or {}
    primary = odds.get("primaryMarket") or {}
    markets = odds.get("markets") or []

    spread_point = None
    total_point = None
    for market in markets:
        market_type = market.get("marketType")
        if market_type == "handicap" and spread_point is None:
            for outcome in market.get("outcomes") or []:
                if outcome.get("outcomeKey") == "home" and outcome.get("point") is not None:
                    spread_point = _safe_float(outcome["point"])
                    break
        elif market_type == "total_goals" and total_point is None:
            for outcome in market.get("outcomes") or []:
                if outcome.get("outcomeKey") == "over" and outcome.get("point") is not None:
                    total_point = _safe_float(outcome["point"])
                    break

    if spread_point is not None and total_point is not None:
        lam_home = (total_point + spread_point) / 2
        lam_away = (total_point - spread_point) / 2
        source = "spread_and_total"
    else:
        h2h_probs = _h2h_three_way_probabilities(primary)
        if not h2h_probs:
            return None
        home_prob, draw_prob, away_prob = h2h_probs
        # Heuristic map: when only h2h is available, the favorite edge and
        # the draw share jointly hint at the expected total goals.
        lam_total = 2.3 + (draw_prob - 0.25) * 0.6 + (max(home_prob, away_prob) - 0.5) * 0.4
        lam_total = max(1.6, min(3.4, lam_total))
        home_weight = home_prob / max(home_prob + away_prob, 0.01)
        lam_home = lam_total * home_weight
        lam_away = lam_total * (1.0 - home_weight)
        source = "h2h_only"

    matrix: dict[str, float] = {}
    for h in range(5):
        for a in range(5):
            matrix[f"{h}-{a}"] = _poisson_pmf(lam_home, h) * _poisson_pmf(lam_away, a)

    sorted_scores = sorted(matrix.items(), key=lambda item: -item[1])[:5]
    top5 = [
        {
            "score": score,
            "homeGoals": int(score.split("-")[0]),
            "awayGoals": int(score.split("-")[1]),
            "probability": round(prob, 6),
        }
        for score, prob in sorted_scores
    ]

    return {
        "available": True,
        "source": source,
        "lambdaHome": round(lam_home, 3),
        "lambdaAway": round(lam_away, 3),
        "spreadPoint": spread_point,
        "totalPoint": total_point,
        "matrix": {score: round(prob, 6) for score, prob in matrix.items()},
        "top5": top5,
    }


def _poisson_pmf(lam: float, k: int) -> float:
    """Poisson probability mass: P(X=k) = e^(-λ) * λ^k / k!."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _h2h_three_way_probabilities(
    primary_market: dict[str, Any],
) -> tuple[float, float, float] | None:
    home_prob = draw_prob = away_prob = None
    for outcome in primary_market.get("outcomes") or []:
        prob = (
            outcome.get("marginAdjustedProbability")
            or outcome.get("medianNoVigProbability")
            or outcome.get("noVigProbability")
        )
        if prob is None:
            continue
        key = outcome.get("outcomeKey")
        value = float(prob)
        if key == "home":
            home_prob = value
        elif key == "draw":
            draw_prob = value
        elif key == "away":
            away_prob = value
    if home_prob is None or draw_prob is None or away_prob is None:
        return None
    return home_prob, draw_prob, away_prob


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_supporting_reasons(event: dict[str, Any]) -> list[dict[str, Any]]:
    reasons: list[dict[str, Any]] = []
    odds = event.get("odds") or {}
    favorite_key = odds.get("favoriteOutcomeKey")
    if favorite_key:
        multi = (odds.get("sourceSummary") or {}).get("mode") == "multi_bookmaker"
        reasons.append({
            "type": "market_consensus" if multi else "market_probability",
            "label": "市场共识" if multi else "市场概率",
            "summary": odds.get("marketSummary") or "当前市场有方向偏好。",
            "supports": favorite_key,
            "confidence": _signal_confidence(odds.get("confidence")),
            "source": ((odds.get("primaryMarket") or {}).get("sourceKey") or "market"),
        })
    for context in event.get("teamContext") or []:
        for signal in context.get("strengthSignals") or []:
            if signal.get("confidence") in {"high", "medium"}:
                reasons.append(_safe_signal(signal))
    return reasons[:5]


def build_caution_reasons(event: dict[str, Any]) -> list[dict[str, Any]]:
    reasons: list[dict[str, Any]] = []
    odds = event.get("odds") or {}
    primary = odds.get("primaryMarket") or {}
    if odds.get("drawRiskLabel"):
        reasons.append({
            "type": "market_probability",
            "label": "平局风险",
            "summary": odds["drawRiskLabel"],
            "supports": "caution",
            "confidence": "medium",
            "source": primary.get("sourceKey") or "market",
        })
    for notice in event.get("dataQuality") or []:
        if notice.get("severity") in {"warning", "error"}:
            reasons.append({
                "type": "data_quality",
                "label": _notice_label(notice.get("code")),
                "summary": notice.get("message") or "数据质量有限。",
                "supports": "caution",
                "confidence": "high",
                "source": notice.get("source") or "SportsBoard",
                "updatedAt": notice.get("updatedAt"),
            })
    for context in event.get("teamContext") or []:
        for limitation in context.get("limitations") or []:
            reasons.append({
                "type": "data_quality",
                "label": "背景数据限制",
                "summary": limitation,
                "supports": "caution",
                "confidence": "medium",
                "source": "curated-world-cup-seed",
            })
    return [_safe_signal(item) for item in reasons[:6]]


def build_data_quality_notices(
    odds: dict[str, Any] | None,
    team_context: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    notices = list(existing or [])
    if not odds:
        notices.append({
            "code": "odds_missing",
            "severity": "info",
            "message": "暂无当前赔率，可以临近开赛再刷新。",
            "source": "espn-scoreboard",
            "action": "check again closer to kickoff",
        })
    else:
        primary = odds.get("primaryMarket") or {}
        freshness = primary.get("freshness") or {}
        if freshness.get("state") == "stale":
            notices.append({
                "code": "odds_stale",
                "severity": "warning",
                "message": "赔率已经过期，市场解读需要更谨慎。",
                "source": primary.get("sourceKey") or "espn-scoreboard",
                "updatedAt": primary.get("capturedAt"),
            })
        outcomes = primary.get("outcomes") or []
        if primary.get("marketType") == "three_way_result" and len(outcomes) < 3:
            notices.append({
                "code": "odds_partial",
                "severity": "warning",
                "message": "三项赛果市场不完整，调整后概率有限。",
                "source": primary.get("sourceKey") or "espn-scoreboard",
            })
        summary = odds.get("sourceSummary") or {}
        if summary.get("mode") == "multi_bookmaker":
            if int(summary.get("bookmakerCount") or 0) < 2:
                notices.append({
                    "code": "source_limited",
                    "severity": "info",
                    "message": "当前主市场少于两个 bookmaker，不能形成真正多源共识。",
                    "source": primary.get("sourceKey") or "the-odds-api",
                })
            if int(summary.get("marketCount") or 0) < 2:
                notices.append({
                    "code": "market_limited",
                    "severity": "info",
                    "message": "当前只匹配到一个赔率市场，盘口解读范围有限。",
                    "source": primary.get("sourceKey") or "the-odds-api",
                })
            disagreement = primary.get("disagreement") or {}
            if disagreement.get("level") == "high":
                notices.append({
                    "code": "odds_conflict",
                    "severity": "warning",
                    "message": disagreement.get("message") or "不同 bookmaker 对主市场分歧偏大。",
                    "source": primary.get("sourceKey") or "the-odds-api",
                })
            elif disagreement.get("level") == "medium":
                notices.append({
                    "code": "odds_conflict",
                    "severity": "info",
                    "message": disagreement.get("message") or "不同 bookmaker 有可见价差。",
                    "source": primary.get("sourceKey") or "the-odds-api",
                })
    has_history_notice = any(item.get("code") == "history_missing" for item in notices)
    if len(team_context) < 2 and not has_history_notice:
        notices.append({
            "code": "history_missing",
            "severity": "info",
            "message": "部分球队历史或排名背景缺失。",
            "source": "curated-world-cup-seed",
        })
    return notices


def has_prohibited_wording(text: Any) -> bool:
    body = _stringify(text).lower()
    return any(_contains_prohibited_pattern(body, pattern) for pattern in PROHIBITED_PATTERNS)


def sanitize_text(text: Any) -> str:
    value = str(text or "").strip()
    for pattern in PROHIBITED_PATTERNS:
        value = _replace_prohibited_pattern(value, pattern)
    return value


def _contains_prohibited_pattern(body: str, pattern: str) -> bool:
    if _contains_cjk(pattern):
        return pattern in body
    return bool(_latin_phrase_regex(pattern).search(body))


def _replace_prohibited_pattern(value: str, pattern: str) -> str:
    if _contains_cjk(pattern):
        return value.replace(pattern, "[removed]")
    return _latin_phrase_regex(pattern).sub("[removed]", value)


def _latin_phrase_regex(pattern: str) -> re.Pattern[str]:
    parts = [re.escape(item) for item in re.split(r"[\s_-]+", pattern.strip().lower()) if item]
    phrase = r"[\s_-]+".join(parts)
    return re.compile(rf"(?<![a-z0-9]){phrase}(?![a-z0-9])", re.IGNORECASE)


def _contains_cjk(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _odds_labels(odds: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    primary = odds.get("primaryMarket") or {}
    outcomes = [
        item for item in primary.get("outcomes") or []
        if item.get("marginAdjustedProbability") is not None
    ]
    if not outcomes:
        return {
            "favoriteOutcomeKey": None,
            "favoriteLabel": "数据有限",
            "drawRiskLabel": "因为调整后概率不可用，暂时看不清平局风险。",
            "confidence": "data_limited",
            "marketSummary": "赔率数据存在但不完整，市场解读有限。",
        }
    sorted_outcomes = sorted(outcomes, key=lambda item: float(item["marginAdjustedProbability"]), reverse=True)
    favorite = sorted_outcomes[0]
    second = sorted_outcomes[1] if len(sorted_outcomes) > 1 else None
    favorite_key = favorite.get("outcomeKey")
    confidence = _confidence_from_probabilities(favorite, second, primary)
    favorite_label = _outcome_display_label(favorite, event)
    draw = next((item for item in outcomes if item.get("outcomeKey") == "draw"), None)
    draw_risk = "这个市场暂时没有平局概率。"
    if draw:
        draw_prob = float(draw.get("marginAdjustedProbability") or 0)
        if draw_prob >= 0.25:
            draw_risk = "平局在 90 分钟赛果里占比不低，需要认真看待。"
        elif draw_prob >= 0.18:
            draw_risk = "平局是一个真实存在、但排在其次的结果。"
        else:
            draw_risk = "平局存在，但当前市场给它的占比较小。"

    summary = _summary_for_confidence(favorite_label, confidence, primary)
    return {
        "favoriteOutcomeKey": favorite_key,
        "favoriteLabel": favorite_label,
        "drawRiskLabel": draw_risk,
        "confidence": confidence,
        "marketSummary": summary,
    }


def _confidence_from_probabilities(
    favorite: dict[str, Any],
    second: dict[str, Any] | None,
    primary: dict[str, Any],
) -> str:
    if (primary.get("freshness") or {}).get("state") == "stale":
        return "stale"
    if (primary.get("disagreement") or {}).get("level") == "high":
        return "data_limited"
    top = float(favorite.get("marginAdjustedProbability") or 0)
    gap = top - float((second or {}).get("marginAdjustedProbability") or 0)
    if gap <= 0.05:
        return "balanced"
    if top >= 0.62 and gap >= 0.18:
        return "strong"
    if top >= 0.50 or gap >= 0.12:
        return "moderate"
    return "slight"


def _summary_for_confidence(label: str, confidence: str, primary: dict[str, Any]) -> str:
    if confidence == "balanced":
        return "市场接近，无明显偏向。"
    if confidence == "stale":
        return f"上次赔率更看好 {label}，数据已过期。"
    if confidence == "data_limited":
        return "市场分歧较高，暂以盘口概率为主。"
    if primary.get("sourceKey") == "the-odds-api" and primary.get("bookmakerCount"):
        return f"{primary.get('bookmakerCount')} 家来源更看好 {label}。"
    return f"市场更看好 {label}。"


def _market_probability_text(
    odds: dict[str, Any],
    primary: dict[str, Any],
    outcomes: list[dict[str, Any]],
) -> str:
    if not odds or not outcomes:
        return "暂无赔率。"
    adjusted = [item for item in outcomes if item.get("marginAdjustedProbability") is not None]
    if not adjusted:
        return "数据不完整，仅可看原始隐含概率。"
    leader = max(adjusted, key=lambda item: float(item["marginAdjustedProbability"]))
    percent = float(leader["marginAdjustedProbability"]) * 100
    if primary.get("sourceKey") == "the-odds-api" and primary.get("bookmakerCount"):
        range_text = ""
        if leader.get("noVigProbabilityRange") is not None:
            range_text = f"，各来源范围 {float(leader['noVigProbabilityRange']) * 100:.1f}%"
        return f"{leader.get('label')} 共识概率 {percent:.1f}%（{primary.get('bookmakerCount')} 家来源）{range_text}。"
    return f"{leader.get('label')} 市场概率 {percent:.1f}%。"


def _context_text(team_context: list[dict[str, Any]]) -> str:
    if len(team_context) < 2:
        return "球队背景数据不完整。"
    bits = [f"{item.get('teamId')}: {item.get('rankLabel')}" for item in team_context[:2]]
    return "球队背景：" + "；".join(bits) + "。"


def _outcome_display_label(outcome: dict[str, Any], event: dict[str, Any]) -> str:
    key = outcome.get("outcomeKey")
    if key == "draw":
        return "平局"
    if key in {"home", "advance_home"}:
        team = event.get("home") or event.get("homeTeam") or {}
        return team.get("name") or outcome.get("label") or "主队"
    if key in {"away", "advance_away"}:
        team = event.get("away") or event.get("awayTeam") or {}
        return team.get("name") or outcome.get("label") or "客队"
    return outcome.get("label") or str(key or "Outcome")


def _safe_signal(signal: dict[str, Any]) -> dict[str, Any]:
    result = dict(signal)
    if result.get("summary"):
        result["summary"] = sanitize_text(result["summary"])
    return result


def _signal_confidence(confidence: str | None) -> str:
    return {
        "strong": "high",
        "moderate": "medium",
        "slight": "medium",
        "balanced": "low",
        "stale": "low",
    }.get(confidence or "", "low")


def _notice_label(code: str | None) -> str:
    return {
        "odds_missing": "暂无赔率",
        "odds_stale": "赔率过期",
        "odds_partial": "赔率不完整",
        "odds_conflict": "赔率分歧",
        "history_missing": "历史数据缺失",
        "market_ambiguous": "市场类型",
        "market_limited": "市场有限",
        "source_error": "数据源问题",
        "source_limited": "来源有限",
        "provider_quota_limited": "额度限制",
        "provider_auth_error": "来源认证失败",
        "provider_error": "来源异常",
        "provider_empty": "来源无盘口",
        "provider_not_configured": "来源未配置",
        "multi_market_unmatched": "多源未覆盖",
    }.get(code or "", "数据质量")


def _dedupe_notices(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, Any]] = set()
    result: list[dict[str, Any]] = []
    for notice in notices:
        key = (notice.get("code"), notice.get("message"))
        if key in seen:
            continue
        seen.add(key)
        result.append(notice)
    return result


def _stringify(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_stringify(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(_stringify(item) for item in value)
    return str(value or "")
