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
PROMPT_SCHEMA_VERSION = "wc_ai_prompt_v2"
REQUIRED_ANALYSIS_FIELDS = (
    "pick",
    "pickType",
    "reasoning",
    "commonScript",
    "upsetScript",
    "responsibleUseText",
)
REQUIRED_TEXT_FIELDS = (
    "pick",
    "reasoning",
    "responsibleUseText",
)
REQUIRED_NESTED_FIELDS = (
    "commonScript",
    "upsetScript",
)
VALID_PICK_TYPES = {"favorite", "draw", "upset"}
VALID_SCORE_PATTERN = re.compile(r"^\d{1,2}-\d{1,2}$")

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
            "version": "wc_ai_analysis_v2",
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
        "poissonBaseline": analysis.get("poissonMatrix"),
        "dataQuality": data_quality,
        "instructions": {
            "task": "Select one scoreline and commit. Write 2-3 sentences of conversational Chinese reasoning that cites at least one concrete signal. Output one commonScript and one upsetScript alternative with their poissonProb.",
            "audience": "ordinary football fans, World Cup dashboard viewers",
            "tone": "口语化、敢拍板、不打太极。不要用「可能/或许」这种模糊词。",
            "mayOverrideBaseline": "Yes — the Poisson matrix is a baseline, not a verdict. When context supports an upset (rank gap small, draw probability elevated, recent form signals, World Cup history quirk, source disagreement), pick the upset.",
            "doNot": [
                "do not give betting advice, stake sizing, or 'recommended bet' phrasing",
                "do not use any prohibited phrase, even in a negative sentence: sure win, guaranteed, must win, must bet, recommended bet, stake, 投注, 押注, 稳胆, 下注, 稳赢, 必胜",
                "do not invent facts or cite signals that are not in the input data",
                "do not include sportsbook links or calls to action",
                "do not output a self-rated confidence percentage, certainty label, or probability for the picked score",
            ],
            "analysisPriority": [
                "read the Poisson baseline first to see the statistical landscape",
                "then weigh soft signals: rank gap, World Cup history, recent form, source disagreement, market movement",
                "commit to a single scoreline that reflects the dominant signal",
                "explain in 2-3 sentences why this score and not the more obvious one (if applicable)",
            ],
            "requiredFields": list(REQUIRED_ANALYSIS_FIELDS),
            "pickTypeValues": sorted(VALID_PICK_TYPES),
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
        raise _invalid_provider_response("Score prediction did not include the required sections.")
    pick = _clean_text(data.get("pick"))
    if not VALID_SCORE_PATTERN.match(pick):
        raise _invalid_provider_response("Score prediction pick must be in 'X-Y' format.")
    pick_type = str(data.get("pickType") or "").strip().lower()
    if pick_type not in VALID_PICK_TYPES:
        raise _invalid_provider_response("Score prediction pickType must be one of favorite/draw/upset.")
    common = _clean_script(data.get("commonScript"))
    upset = _clean_script(data.get("upsetScript"))
    if not common or not upset:
        raise _invalid_provider_response("Score prediction alternatives must include score and poissonProb.")
    result = {
        "pick": pick,
        "pickType": pick_type,
        "reasoning": _clean_text(data.get("reasoning")),
        "commonScript": common,
        "upsetScript": upset,
        "dataLimitations": _clean_list(data.get("dataLimitations")) or list(limitations or []),
        "responsibleUseText": _clean_text(data.get("responsibleUseText")),
    }
    empty_text = [field for field in REQUIRED_TEXT_FIELDS if not result.get(field)]
    if empty_text:
        raise _invalid_provider_response("Score prediction included empty required sections.")
    result["responsibleUseText"] = RESPONSIBLE_USE_TEXT
    if has_prohibited_wording(result):
        raise AIAnalysisError(
            "unsafe_output",
            "Score prediction was not shown because it did not meet SportsBoard's safety rules.",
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
                    "你是一个看球 20 年的老球迷，赛前跟朋友吃饭时会给一个具体"
                    "比分预测和 2-3 句理由，不绕弯子，不打太极。\n\n"
                    "你会拿到一场世界杯比赛的所有上下文：双方信息、赔率共识、"
                    "泊松基线（5x5 比分概率矩阵 + top5 + λ 值）、市场信号、"
                    "双方近期状态、伤停、风格标签。\n\n"
                    "你的任务:\n"
                    "1. 选一个具体比分（不要给概率分布，要给一个数，比如 2-1 或 1-1）\n"
                    "2. 写 2-3 句中文解释，必须引用至少 1 个具体信号\n"
                    "   （如「近 5 场 3 胜 1 平」、「FIFA 排名差 5 位」、\n"
                    "    「近 3 届揭幕战 1 胜 2 负」、「双方上次交锋 0-0」、\n"
                    "    「赔率从 +150 收到 +110」）\n"
                    "3. 在 commonScript 里给泊松矩阵里概率最高的一个反事实剧本\n"
                    "   （注意不要和你的 pick 重复），附 poissonProb 数字\n"
                    "4. 在 upsetScript 里给一个反方向剧本（如果 pick 是主队赢，\n"
                    "   upsetScript 给客队赢或平局；如果 pick 是平局，\n"
                    "   upsetScript 给客队赢），附 poissonProb 数字\n"
                    "5. 你的判断可以覆盖泊松基线——当你看到软信号支持冷门时，\n"
                    "   就该判冷门；不要为了显得「安全」而退回到最稳的那个\n\n"
                    "风格: 口语化、敢拍板、不堆砌数据、不要「可能/或许」这种\n"
                    "打太极的词。\n\n"
                    "禁止:\n"
                    "- 推荐下注、押注、稳赢之类的内容\n"
                    "- 使用 'guaranteed' 'sure win' 'must win' 等禁词\n"
                    "- 编造数据里没有的信号\n"
                    "- 输出 confidence 百分比或「我很确定」这种自评\n\n"
                    "输出严格的 JSON 字段：\n"
                    'pick (string "X-Y"), pickType (favorite/draw/upset), '
                    "reasoning (2-3 句中文), commonScript ({score, poissonProb}), "
                    "upsetScript ({score, poissonProb}), responsibleUseText (string). "
                    "Use the supplied responsibleUseText exactly."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(prompt_context, ensure_ascii=False, sort_keys=True),
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.5,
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
    return CACHE_DIR / f"wc_ai_analysis_v2_{_slug(key)}.json"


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


def _clean_script(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    score = _clean_text(value.get("score"))
    if not VALID_SCORE_PATTERN.match(score):
        return None
    raw_prob = value.get("poissonProb")
    try:
        prob = float(raw_prob)
    except (TypeError, ValueError):
        return None
    if prob < 0 or prob > 1:
        return None
    return {"score": score, "poissonProb": round(prob, 6)}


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
