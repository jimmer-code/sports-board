from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from wc_database import (
    get_connection,
    get_match,
    initialize_database,
    json_dumps,
    json_loads,
    latest_market_prior,
    now_iso,
    transaction,
)
from wc_match_analysis import has_prohibited_wording


MODEL_VERSION = "wc_poisson_baseline_v1"
MIN_PRIOR_KEYS = {"home", "draw", "away"}


def prediction_for_match(match_id: str) -> dict[str, Any]:
    initialize_database()
    with get_connection() as conn:
        match = get_match(conn, match_id)
        if not match:
            return _error(match_id, "not_found", "World Cup match was not found.", status="not_found")
        prior = latest_market_prior(conn, match_id)
        inputs = build_model_inputs(match, prior)
        digest = input_hash(inputs)
        cached = _latest_valid_prediction(conn, match_id, digest)
        if cached:
            return cached
        result = calculate_prediction(inputs)
        with transaction(conn):
            input_id = persist_model_inputs(conn, match_id, inputs)
            persist_prediction_result(conn, match_id, input_id, result)
        return result


def _latest_valid_prediction(
    conn: sqlite3.Connection,
    match_id: str,
    digest: str,
) -> dict[str, Any] | None:
    rows = conn.execute(
        """
        SELECT result, expires_at
        FROM score_prediction_results
        WHERE match_id = ?
        ORDER BY created_at DESC
        LIMIT 20
        """,
        (match_id,),
    ).fetchall()
    now = now_iso()
    for row in rows:
        expires_at = row["expires_at"]
        if expires_at and expires_at < now:
            continue
        data = json_loads(row["result"], None)
        if isinstance(data, dict) and data.get("inputHash") == digest:
            return data
    return None


def build_model_inputs(match: dict[str, Any], prior: dict[str, Any] | None) -> dict[str, Any]:
    warnings = []
    if not prior:
        warnings.append("No complete bookmaker three-way market prior is available.")
    return {
        "modelVersion": MODEL_VERSION,
        "matchId": match["id"],
        "homeTeam": (match.get("homeTeam") or {}).get("displayName"),
        "awayTeam": (match.get("awayTeam") or {}).get("displayName"),
        "status": match.get("status"),
        "startTime": match.get("startTime"),
        "bookmakerMarketPrior": prior,
        "availability": match.get("availability") or {},
        "polymarketSignals": match.get("polymarketSignals") or {"status": "no_mapped_markets", "signals": [], "candidates": []},
        "warnings": warnings,
    }


def calculate_prediction(inputs: dict[str, Any]) -> dict[str, Any]:
    match_id = inputs.get("matchId")
    warnings = list(inputs.get("warnings") or [])
    prior = inputs.get("bookmakerMarketPrior") or {}
    probabilities = prior.get("probabilities") or {}
    if not MIN_PRIOR_KEYS.issubset(probabilities):
        return _data_insufficient(match_id, inputs, warnings)

    try:
        home_p = float(probabilities["home"])
        draw_p = float(probabilities["draw"])
        away_p = float(probabilities["away"])
    except (TypeError, ValueError):
        return _data_insufficient(match_id, inputs, warnings + ["Bookmaker prior probabilities are not numeric."])

    total = home_p + draw_p + away_p
    if total <= 0:
        return _data_insufficient(match_id, inputs, warnings + ["Bookmaker prior probabilities are empty."])
    home_p, draw_p, away_p = home_p / total, draw_p / total, away_p / total
    lam_home, lam_away = expected_goals_from_prior(home_p, draw_p, away_p)
    matrix = poisson_score_matrix(lam_home, lam_away, max_goals=5)
    ranked = sorted(matrix.items(), key=lambda item: item[1], reverse=True)
    primary_score, primary_prob = ranked[0]
    alternatives = [
        _scoreline_payload(score, prob)
        for score, prob in ranked[1:6]
    ]
    model_wdl = wdl_from_matrix(matrix)
    total_goals_lean = total_goals_from_matrix(matrix)
    market_agreement = market_agreement_label(
        {"home": home_p, "draw": draw_p, "away": away_p},
        model_wdl,
    )
    upset_watch = upset_watch_from_matrix(
        market={"home": home_p, "draw": draw_p, "away": away_p},
        alternatives=[_scoreline_payload(primary_score, primary_prob), *alternatives],
    )
    baseline_model = {
        "expectedGoals": {"home": round(lam_home, 3), "away": round(lam_away, 3)},
        "primaryScoreline": _scoreline_payload(primary_score, primary_prob),
        "alternativeScorelines": alternatives[:4],
        "scoreMatrixSummary": [
            _scoreline_payload(score, prob)
            for score, prob in ranked[:8]
        ],
    }
    bookmaker_view = bookmaker_view_from_prior(prior, market_agreement)
    polymarket_view = polymarket_view_from_inputs(inputs)
    judgement_context = {
        "matchId": match_id,
        "homeTeam": inputs.get("homeTeam"),
        "awayTeam": inputs.get("awayTeam"),
        "baselineModel": baseline_model,
        "winDrawLoss": {
            "home": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "away": round(model_wdl["away"], 6),
        },
        "bookmakerView": bookmaker_view,
        "polymarketView": polymarket_view,
        "availability": inputs.get("availability") or {},
        "dataWarnings": warnings,
        "upsetWatch": upset_watch,
    }
    from wc_ai_analysis import source_constrained_score_judgement

    ai_judgement = source_constrained_score_judgement(judgement_context)
    result = {
        "matchId": match_id,
        "status": "ok",
        "aiStatus": ai_judgement["aiStatus"],
        "modelVersion": MODEL_VERSION,
        "generatedAt": now_iso(),
        "inputHash": input_hash(inputs),
        "modelInputs": inputs,
        "expectedGoals": baseline_model["expectedGoals"],
        "baselineModel": baseline_model,
        "primaryScore": ai_judgement["primaryScore"],
        "upsetScore": ai_judgement.get("upsetScore"),
        "reasoning": ai_judgement.get("reasoning") or [],
        "riskNotes": ai_judgement.get("riskNotes") or [],
        "primaryScoreline": baseline_model["primaryScoreline"],
        "alternativeScorelines": baseline_model["alternativeScorelines"],
        "probabilities": {
            "homeWin": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "awayWin": round(model_wdl["away"], 6),
        },
        "winDrawLoss": {
            "home": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "away": round(model_wdl["away"], 6),
        },
        "totalGoalsLean": total_goals_lean,
        "marketAgreement": market_agreement,
        "marketComparison": ai_judgement.get("marketComparison") or [],
        "bookmakerView": bookmaker_view,
        "polymarketView": polymarket_view,
        "dataWarnings": warnings,
        "upsetWatch": upset_watch,
        "source": prior.get("source"),
    }
    if has_unsafe_wording(result):
        return _error(match_id, "unsafe_output", "Prediction wording did not pass safety validation.", status="failed")
    return result


def expected_goals_from_prior(home_p: float, draw_p: float, away_p: float) -> tuple[float, float]:
    favorite_edge = home_p - away_p
    expected_total = 2.35 + (0.25 - draw_p) * 1.0
    expected_total = max(1.6, min(3.8, expected_total))
    home_share = 0.5 + favorite_edge * 0.45
    home_share = max(0.28, min(0.72, home_share))
    return expected_total * home_share, expected_total * (1 - home_share)


def poisson_score_matrix(lam_home: float, lam_away: float, *, max_goals: int = 5) -> dict[str, float]:
    matrix = {}
    for home in range(max_goals + 1):
        for away in range(max_goals + 1):
            matrix[f"{home}-{away}"] = _poisson(lam_home, home) * _poisson(lam_away, away)
    total = sum(matrix.values()) or 1.0
    return {score: prob / total for score, prob in matrix.items()}


def wdl_from_matrix(matrix: dict[str, float]) -> dict[str, float]:
    home = draw = away = 0.0
    for score, prob in matrix.items():
        h, a = [int(part) for part in score.split("-")]
        if h > a:
            home += prob
        elif h == a:
            draw += prob
        else:
            away += prob
    return {"home": home, "draw": draw, "away": away}


def total_goals_from_matrix(matrix: dict[str, float]) -> dict[str, Any]:
    over = 0.0
    expected = 0.0
    for score, prob in matrix.items():
        h, a = [int(part) for part in score.split("-")]
        goals = h + a
        expected += goals * prob
        if goals > 2.5:
            over += prob
    lean = "over_2_5" if over >= 0.5 else "under_2_5"
    return {"lean": lean, "over25Probability": round(over, 6), "expectedTotal": round(expected, 3)}


def market_agreement_label(market: dict[str, float], model: dict[str, float]) -> dict[str, Any]:
    diffs = {key: abs(float(market[key]) - float(model[key])) for key in ("home", "draw", "away")}
    max_diff = max(diffs.values())
    if max_diff < 0.07:
        level = "aligned"
    elif max_diff < 0.14:
        level = "moderate_difference"
    else:
        level = "model_disagreement"
    return {"level": level, "maxProbabilityDelta": round(max_diff, 6)}


def bookmaker_view_from_prior(prior: dict[str, Any], market_agreement: dict[str, Any]) -> dict[str, Any]:
    probabilities = (prior or {}).get("probabilities") or {}
    return {
        "status": "available" if probabilities else "unavailable",
        "agreement": market_agreement.get("level") if market_agreement else "unknown",
        "disagreementLevel": _disagreement_label(market_agreement.get("maxProbabilityDelta") if market_agreement else None),
        "probabilities": probabilities,
        "summary": "Bookmaker no-vig prior is available." if probabilities else "No bookmaker prior is available.",
        "source": (prior or {}).get("source"),
    }


def polymarket_view_from_inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    signals = inputs.get("polymarketSignals") or {}
    match_summary = signals.get("summary") or {}
    return {
        "status": signals.get("status") or "no_mapped_markets",
        "mappedMarkets": len(signals.get("signals") or []),
        "lowConfidenceCandidates": len(signals.get("candidates") or []),
        "signals": signals.get("signals") or [],
        "candidates": signals.get("candidates") or [],
        "summary": _polymarket_summary(signals),
        "matchSummary": match_summary,
    }


def upset_watch_from_matrix(market: dict[str, float], alternatives: list[dict[str, Any]]) -> dict[str, Any] | None:
    favorite = "home" if market["home"] >= market["away"] else "away"
    underdog = "away" if favorite == "home" else "home"
    underdog_scores = []
    for item in alternatives:
        home = item["homeGoals"]
        away = item["awayGoals"]
        if (underdog == "home" and home > away) or (underdog == "away" and away > home):
            underdog_scores.append(item)
    if not underdog_scores:
        return None
    top = underdog_scores[0]
    if top["probability"] < 0.045:
        return None
    return {
        "side": underdog,
        "scoreline": top,
        "basis": "Model alternative scoreline has enough probability mass to monitor as an upset-watch scenario.",
    }


def persist_model_inputs(conn, match_id: str, inputs: dict[str, Any]) -> str:
    digest = input_hash(inputs)
    input_id = f"input_{match_id}_{digest}"
    conn.execute(
        """
        INSERT OR REPLACE INTO prediction_model_input_sets(
            id, match_id, model_version, input_hash, inputs, source_record_ids, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (input_id, match_id, MODEL_VERSION, digest, json_dumps(inputs), json_dumps([]), now_iso()),
    )
    return input_id


def persist_prediction_result(conn, match_id: str, input_id: str, result: dict[str, Any]) -> str:
    result_id = f"pred_{match_id}_{result.get('inputHash') or input_hash(result)}"
    conn.execute(
        """
        INSERT OR REPLACE INTO score_prediction_results(
            id, match_id, input_set_id, status, result, warnings, created_at, expires_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            result_id,
            match_id,
            input_id,
            result.get("status", "failed"),
            json_dumps(result),
            json_dumps(result.get("dataWarnings") or []),
            now_iso(),
            (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        ),
    )
    return result_id


def input_hash(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def has_unsafe_wording(value: Any) -> bool:
    return has_prohibited_wording(value)


def _poisson(lam: float, k: int) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _scoreline_payload(score: str, probability: float) -> dict[str, Any]:
    home, away = [int(part) for part in score.split("-")]
    return {
        "label": score,
        "homeGoals": home,
        "awayGoals": away,
        "probability": round(probability, 6),
    }


def _data_insufficient(match_id: str, inputs: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": "data_insufficient",
        "aiStatus": "not_requested",
        "modelVersion": MODEL_VERSION,
        "generatedAt": now_iso(),
        "inputHash": input_hash(inputs),
        "primaryScore": None,
        "upsetScore": None,
        "baselineModel": None,
        "primaryScoreline": None,
        "alternativeScorelines": [],
        "probabilities": None,
        "winDrawLoss": None,
        "totalGoalsLean": None,
        "marketAgreement": None,
        "bookmakerView": {"status": "unavailable"},
        "polymarketView": {"status": "not_evaluated"},
        "marketComparison": [],
        "riskNotes": warnings or ["Minimum model inputs are unavailable."],
        "dataWarnings": warnings or ["Minimum model inputs are unavailable."],
        "upsetWatch": None,
    }


def _error(match_id: str, code: str, message: str, *, status: str = "failed") -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": status,
        "error": {"code": code, "message": message, "retryable": status != "not_found"},
    }


def _disagreement_label(delta: Any) -> str:
    try:
        value = float(delta)
    except (TypeError, ValueError):
        return "unknown"
    if value < 0.07:
        return "low"
    if value < 0.14:
        return "medium"
    return "high"


def _polymarket_summary(signals: dict[str, Any]) -> str:
    status = signals.get("status")
    mapped = len(signals.get("signals") or [])
    candidates = len(signals.get("candidates") or [])
    if mapped:
        return f"{mapped} mapped Polymarket signal(s) are available as separate prediction-market context."
    if candidates:
        return f"{candidates} low-confidence Polymarket candidate(s) are visible but not auto-merged."
    if status == "no_mapped_markets":
        return "No mapped Polymarket market is available for this match."
    return "Polymarket signal is unavailable."
