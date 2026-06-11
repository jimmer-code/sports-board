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

import httpx

from cache_maintenance import prune_cache_dir
from wc_match_analysis import RESPONSIBLE_USE_TEXT, has_prohibited_wording


CACHE_DIR = Path(__file__).resolve().parent / "cache"
PROMPT_SCHEMA_VERSION = "wc_ai_prompt_v1"
REQUIRED_ANALYSIS_FIELDS = (
    "summary",
    "marketView",
    "historyAndStrengthView",
    "supportingFactors",
    "riskFactors",
    "fanTakeaway",
    "responsibleUseText",
)
REQUIRED_TEXT_FIELDS = (
    "summary",
    "marketView",
    "historyAndStrengthView",
    "fanTakeaway",
    "responsibleUseText",
)
REQUIRED_LIST_FIELDS = (
    "supportingFactors",
    "riskFactors",
)

_inflight_lock = threading.Lock()
_inflight_keys: set[str] = set()


class AIAnalysisError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int,
        status: str | None = None,
        retryable: bool = True,
        data_limitations: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.status = status or ("failed" if http_status >= 500 else code)
        self.retryable = retryable
        self.data_limitations = data_limitations or []


def deepseek_config() -> dict[str, Any]:
    return {
        "apiKey": os.environ.get("DEEPSEEK_API_KEY", "").strip(),
        "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat").strip() or "deepseek-chat",
        "baseUrl": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/"),
        "cacheTtlSeconds": _env_int("DEEPSEEK_AI_CACHE_TTL_SECONDS", 1800, minimum=30),
        "timeoutSeconds": _env_int("DEEPSEEK_TIMEOUT_SECONDS", 30, minimum=3),
        "thinking": os.environ.get("DEEPSEEK_THINKING", "disabled").strip().lower(),
        "reasoningEffort": os.environ.get("DEEPSEEK_REASONING_EFFORT", "high").strip().lower() or "high",
    }


def analyze_match(match: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if not match or match.get("sport") != "wc":
        raise AIAnalysisError(
            "not_found",
            "World Cup match was not found.",
            http_status=404,
            status="not_found",
            retryable=False,
        )

    config = deepseek_config()
    if not config["apiKey"]:
        raise AIAnalysisError(
            "not_configured",
            "AI analysis is not configured on this SportsBoard instance.",
            http_status=503,
            status="not_configured",
            retryable=False,
        )

    prompt_context, limitations = build_prompt_context(match)
    if _insufficient_for_ai(prompt_context):
        raise AIAnalysisError(
            "data_insufficient",
            "There is not enough match context to generate a useful AI analysis yet.",
            http_status=422,
            status="data_insufficient",
            retryable=True,
            data_limitations=limitations or ["No current odds or team context is available."],
        )

    data_hash = data_version_hash(prompt_context)
    cache_key = _cache_key(match["id"], data_hash, config["model"])
    cached = _read_cache(cache_key, config["cacheTtlSeconds"])
    if cached:
        return _response(match["id"], config["model"], data_hash, cached["result"], "hit", cached.get("generatedAt")), 200

    with _inflight_lock:
        if cache_key in _inflight_keys:
            raise AIAnalysisError(
                "in_progress",
                "AI analysis is already running for this match.",
                http_status=202,
                status="in_progress",
                retryable=True,
            )
        _inflight_keys.add(cache_key)

    try:
        result = _call_deepseek(config, prompt_context)
        validated = validate_ai_output(result, limitations)
        generated_at = _now_iso()
        _write_cache(cache_key, {
            "version": "wc_ai_analysis_v1",
            "matchId": match["id"],
            "dataVersionHash": data_hash,
            "provider": "deepseek",
            "model": config["model"],
            "promptSchemaVersion": PROMPT_SCHEMA_VERSION,
            "createdAt": time.time(),
            "generatedAt": generated_at,
            "ttl": config["cacheTtlSeconds"],
            "result": validated,
        })
        return _response(match["id"], config["model"], data_hash, validated, "miss", generated_at), 200
    finally:
        with _inflight_lock:
            _inflight_keys.discard(cache_key)


def build_prompt_context(match: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    odds = match.get("odds") or {}
    primary = odds.get("primaryMarket") or {}
    analysis = match.get("analysis") or {}
    data_quality = match.get("dataQuality") or []
    limitations = [
        item.get("message")
        for item in data_quality
        if item.get("message") and item.get("code") in {
            "odds_missing",
            "odds_stale",
            "odds_partial",
            "history_missing",
            "profile_gap",
            "source_limited",
            "market_limited",
            "odds_conflict",
            "provider_quota_limited",
            "provider_auth_error",
            "provider_error",
            "provider_empty",
        }
    ]
    context = {
        "promptSchemaVersion": PROMPT_SCHEMA_VERSION,
        "match": {
            "id": match.get("id"),
            "status": match.get("status"),
            "stage": match.get("stage"),
            "startTime": match.get("startTime"),
            "venue": match.get("venue"),
            "home": _team_summary(match.get("home") or match.get("homeTeam") or {}),
            "away": _team_summary(match.get("away") or match.get("awayTeam") or {}),
        },
        "odds": {
            "sourceSummary": odds.get("sourceSummary"),
            "marketType": primary.get("marketType"),
            "marketKey": primary.get("marketKey"),
            "marketLabel": primary.get("marketLabel"),
            "providerName": primary.get("providerName"),
            "bookmakerCount": primary.get("bookmakerCount"),
            "sourceCount": primary.get("sourceCount"),
            "capturedAt": primary.get("capturedAt"),
            "freshness": primary.get("freshness"),
            "disagreement": primary.get("disagreement"),
            "favoriteLabel": odds.get("favoriteLabel"),
            "confidence": odds.get("confidence"),
            "marketSummary": odds.get("marketSummary"),
            "outcomes": [
                {
                    "outcomeKey": item.get("outcomeKey"),
                    "label": item.get("label"),
                    "americanOdds": item.get("americanOdds"),
                    "rawImpliedProbability": item.get("rawImpliedProbability"),
                    "marginAdjustedProbability": item.get("marginAdjustedProbability"),
                    "medianNoVigProbability": item.get("medianNoVigProbability"),
                    "meanNoVigProbability": item.get("meanNoVigProbability"),
                    "noVigProbabilityRange": item.get("noVigProbabilityRange"),
                    "bestAmericanOdds": item.get("bestAmericanOdds"),
                    "worstAmericanOdds": item.get("worstAmericanOdds"),
                    "bookmakerCount": item.get("bookmakerCount"),
                    "movement": item.get("movement"),
                }
                for item in primary.get("outcomes") or []
            ],
            "markets": [
                {
                    "marketKey": market.get("marketKey"),
                    "marketId": market.get("marketId"),
                    "lineSignature": market.get("lineSignature"),
                    "marketType": market.get("marketType"),
                    "marketLabel": market.get("marketLabel"),
                    "bookmakerCount": market.get("bookmakerCount"),
                    "favoriteOutcomeKey": market.get("favoriteOutcomeKey"),
                    "favoriteAgreement": market.get("favoriteAgreement"),
                    "disagreement": market.get("disagreement"),
                    "lineSummary": market.get("lineSummary"),
                    "outcomes": [
                        {
                            "outcomeKey": outcome.get("outcomeKey"),
                            "label": outcome.get("label"),
                            "medianNoVigProbability": outcome.get("medianNoVigProbability"),
                            "meanNoVigProbability": outcome.get("meanNoVigProbability"),
                            "noVigProbabilityRange": outcome.get("noVigProbabilityRange"),
                            "medianAmericanOdds": outcome.get("medianAmericanOdds"),
                            "bestAmericanOdds": outcome.get("bestAmericanOdds"),
                            "worstAmericanOdds": outcome.get("worstAmericanOdds"),
                            "bookmakerCount": outcome.get("bookmakerCount"),
                            "point": outcome.get("point"),
                            "pointRange": outcome.get("pointRange"),
                        }
                        for outcome in (market.get("outcomes") or [])[:6]
                    ],
                }
                for market in (odds.get("markets") or [])[:5]
            ],
        },
        "teamContext": [
            {
                "side": item.get("side"),
                "teamId": item.get("teamId"),
                "rankLabel": item.get("rankLabel"),
                "historyLabel": item.get("historyLabel"),
            }
            for item in match.get("teamContext") or []
        ],
        "deterministicAnalysis": {
            "headline": analysis.get("headline"),
            "marketProbabilityText": analysis.get("marketProbabilityText"),
            "contextText": analysis.get("contextText"),
            "supportingReasons": _signal_summaries(analysis.get("supportingReasons")),
            "cautionReasons": _signal_summaries(analysis.get("cautionReasons")),
        },
        "dataQuality": data_quality,
        "instructions": {
            "audience": "ordinary football fans",
            "tone": "editorial, concise, direct — like a sports data product, not a tutorial",
            "doNot": [
                "do not give betting advice",
                "do not use any prohibited phrase, even in a negative sentence: sure win, guaranteed, must win, must bet, recommended bet, stake, 投注, 押注, 稳胆, 下注, 稳赢, 必胜",
                "do not invent facts when data is missing",
                "do not include sportsbook links or calls to action",
            ],
            "analysisPriority": [
                "explain bookmaker consensus and disagreement first",
                "separate 90-minute result, handicap/spread, total goals, and other market meanings",
                "call out stale, partial, single-bookmaker, or conflicting source states",
                "use team history and strength only as supporting context after the market read",
            ],
            "requiredSections": list(REQUIRED_ANALYSIS_FIELDS),
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        },
    }
    if not limitations and not primary:
        limitations.append("No current odds are available.")
    return context, [str(item) for item in limitations if item]


def data_version_hash(prompt_context: dict[str, Any]) -> str:
    raw = json.dumps(prompt_context, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def validate_ai_output(raw: Any, limitations: list[str] | None = None) -> dict[str, Any]:
    data = _coerce_json_object(raw)
    missing = [field for field in REQUIRED_ANALYSIS_FIELDS if field not in data]
    if missing:
        raise _invalid_provider_response("AI analysis did not include the required sections.")
    result = {
        "summary": _clean_text(data.get("summary")),
        "marketView": _clean_text(data.get("marketView")),
        "historyAndStrengthView": _clean_text(data.get("historyAndStrengthView")),
        "supportingFactors": _clean_list(data.get("supportingFactors")),
        "riskFactors": _clean_list(data.get("riskFactors")),
        "fanTakeaway": _clean_text(data.get("fanTakeaway")),
        "dataLimitations": _clean_list(data.get("dataLimitations")) or list(limitations or []),
        "responsibleUseText": _clean_text(data.get("responsibleUseText")),
    }
    empty_text = [field for field in REQUIRED_TEXT_FIELDS if not result.get(field)]
    empty_lists = [field for field in REQUIRED_LIST_FIELDS if not result.get(field)]
    if empty_text or empty_lists:
        raise _invalid_provider_response("AI analysis included empty required sections.")
    result["responsibleUseText"] = RESPONSIBLE_USE_TEXT
    if has_prohibited_wording(result):
        raise AIAnalysisError(
            "unsafe_output",
            "AI analysis was not shown because it did not meet SportsBoard's safety rules.",
            http_status=502,
            status="failed",
            retryable=True,
        )
    return result


def error_response(match_id: str, exc: AIAnalysisError) -> tuple[dict[str, Any], int]:
    body: dict[str, Any] = {
        "matchId": match_id,
        "status": exc.status,
        "error": {
            "code": exc.code,
            "message": exc.message,
            "retryable": exc.retryable,
        },
    }
    if exc.data_limitations:
        body["dataLimitations"] = exc.data_limitations
    return body, exc.http_status


def _call_deepseek(config: dict[str, Any], prompt_context: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": config["model"],
        "messages": [
            {
                "role": "system",
                "content": (
                    "You explain football match odds and team context in Simplified Chinese "
                    "for ordinary football fans. Return only a compact JSON object with the "
                    "requested English field names and Chinese field values. "
                    "Write like a sports editor giving a pre-match briefing: state the market "
                    "lean, the key disagreement point, and notable risks. Do NOT repeat raw "
                    "numbers already shown on the page — instead interpret them. In marketView, "
                    "lead with bookmaker consensus direction, disagreement level, market type "
                    "differences, and movement/data limitations before mentioning team history. "
                    "Avoid action advice, stake sizing, sure-win language, guaranteed predictions, "
                    "and prohibited betting phrases even when phrased as a warning. "
                    "Keep sentences short and direct. Avoid filler phrases like '值得关注', "
                    "'需要注意', '首先/其次/总体来看'. Use the supplied responsibleUseText exactly."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(prompt_context, ensure_ascii=False, sort_keys=True),
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    if config.get("thinking") == "enabled":
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = config.get("reasoningEffort") or "high"
    try:
        with httpx.Client(timeout=float(config["timeoutSeconds"])) as client:
            response = client.post(
                f"{config['baseUrl']}/chat/completions",
                headers={
                    "Authorization": f"Bearer {config['apiKey']}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        if response.status_code == 429:
            raise AIAnalysisError(
                "rate_limited",
                "AI analysis is temporarily rate limited. Please try again later.",
                http_status=429,
                status="rate_limited",
                retryable=True,
            )
        response.raise_for_status()
        data = response.json()
    except AIAnalysisError:
        raise
    except json.JSONDecodeError as exc:
        raise _invalid_provider_response("AI provider response was not valid JSON.") from exc
    except httpx.HTTPError as exc:
        raise AIAnalysisError(
            "provider_error",
            "AI analysis could not be generated right now. Please try again later.",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc
    if not isinstance(data, dict):
        raise _invalid_provider_response("AI provider response was not a JSON object.")
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
    if not content:
        raise _invalid_provider_response("AI analysis did not include readable content.")
    return _coerce_json_object(content)


def _response(
    match_id: str,
    model: str,
    data_hash: str,
    analysis: dict[str, Any],
    cache_status: str,
    generated_at: str | None,
) -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": "ok",
        "provider": "deepseek",
        "model": model,
        "generatedAt": generated_at or _now_iso(),
        "cacheStatus": cache_status,
        "dataVersionHash": data_hash,
        "analysis": analysis,
    }


def _insufficient_for_ai(prompt_context: dict[str, Any]) -> bool:
    odds = prompt_context.get("odds") or {}
    outcomes = odds.get("outcomes") or []
    team_context = prompt_context.get("teamContext") or []
    return not outcomes and not team_context


def _read_cache(key: str, ttl: int) -> dict[str, Any] | None:
    path = _cache_path(key)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    age = time.time() - float(payload.get("createdAt", 0))
    if age > int(payload.get("ttl", ttl)):
        return None
    if payload.get("result"):
        return payload
    return None


def _write_cache(key: str, payload: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(exist_ok=True)
    prune_cache_dir(CACHE_DIR)
    path = _cache_path(key)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _cache_key(match_id: str, data_hash: str, model: str) -> str:
    return f"{match_id}_{data_hash}_{_slug(model)}"


def _cache_path(key: str) -> Path:
    return CACHE_DIR / f"wc_ai_analysis_{_slug(key)}.json"


def _coerce_json_object(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    if not text:
        raise AIAnalysisError(
            "invalid_provider_response",
            "AI analysis response was empty.",
            http_status=502,
            status="failed",
            retryable=True,
        )
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            raise _invalid_provider_response("AI analysis response was not valid JSON.")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise _invalid_provider_response("AI analysis response was not valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise _invalid_provider_response("AI analysis response was not a JSON object.")
    return parsed


def _invalid_provider_response(message: str) -> AIAnalysisError:
    return AIAnalysisError(
        "invalid_provider_response",
        message,
        http_status=502,
        status="failed",
        retryable=True,
    )


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())[:900]


def _clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [_clean_text(item) for item in value if _clean_text(item)][:6]


def _team_summary(team: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": team.get("code"),
        "name": team.get("name"),
        "record": team.get("record"),
        "rank": team.get("rank"),
    }


def _signal_summaries(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        str(item.get("summary") or item.get("label") or "").strip()
        for item in value
        if isinstance(item, dict) and (item.get("summary") or item.get("label"))
    ][:6]


def _env_int(name: str, default: int, *, minimum: int) -> int:
    try:
        return max(minimum, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(value: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(value or "")).strip("_") or "unknown"
