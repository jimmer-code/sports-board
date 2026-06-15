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
PROMPT_SCHEMA_VERSION = "wc_ai_prompt_v4"
DEEPSEEK_DEFAULT_MODEL = "deepseek-v4-pro"
DEEPSEEK_DEFAULT_THINKING = "enabled"
SOFT_CERTAINTY_REPLACEMENTS = {
    "成定局": "更像主线",
    "稳了": "更占优",
    "铁定": "更倾向",
    "锁定胜局": "接近胜势",
}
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
        "model": os.environ.get("DEEPSEEK_MODEL", DEEPSEEK_DEFAULT_MODEL).strip() or DEEPSEEK_DEFAULT_MODEL,
        "baseUrl": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/"),
        "cacheTtlSeconds": _env_int("DEEPSEEK_AI_CACHE_TTL_SECONDS", 1800, minimum=30),
        "timeoutSeconds": _env_int("DEEPSEEK_TIMEOUT_SECONDS", 30, minimum=3),
        "maxTokens": _env_int("DEEPSEEK_MAX_TOKENS", 4096, minimum=256),
        "thinking": _normalize_thinking(os.environ.get("DEEPSEEK_THINKING", DEEPSEEK_DEFAULT_THINKING)),
        "reasoningEffort": _normalize_reasoning_effort(os.environ.get("DEEPSEEK_REASONING_EFFORT", "max")),
    }


def _normalize_thinking(value: Any) -> str:
    return "disabled" if str(value or "").strip().lower() == "disabled" else "enabled"


def _normalize_reasoning_effort(value: Any) -> str:
    text = str(value or "high").strip().lower()
    if text in {"max", "xhigh"}:
        return "max"
    return "high"


def _apply_deepseek_mode(payload: dict[str, Any], config: dict[str, Any], *, temperature: float) -> None:
    thinking = _normalize_thinking(config.get("thinking"))
    payload["thinking"] = {"type": thinking}
    payload["max_tokens"] = int(config.get("maxTokens", 4096))
    if thinking == "enabled":
        payload["reasoning_effort"] = _normalize_reasoning_effort(config.get("reasoningEffort"))
        return
    payload["temperature"] = temperature


def analyze_match(match: dict[str, Any]) -> tuple[dict[str, Any], int]:
    if not match or match.get("sport") != "wc":
        raise AIAnalysisError(
            "not_found",
            "未找到该世界杯比赛。",
            http_status=404,
            status="not_found",
            retryable=False,
        )

    config = deepseek_config()
    if not config["apiKey"]:
        raise AIAnalysisError(
            "not_configured",
            "本 SportsBoard 实例未配置 AI 分析服务。",
            http_status=503,
            status="not_configured",
            retryable=False,
        )
    raise AIAnalysisError(
        "deprecated_endpoint",
        "请使用 /api/world-cup/matches/{matchId}/prediction/explanation，让 AI 仅解释已存储的模型输出。",
        http_status=410,
        status="deprecated_endpoint",
        retryable=False,
    )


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
            "task": "选择一个比分并明确拍板。用 2-3 句口语化中文解释，必须引用至少一个具体信号。输出一个 commonScript 和一个 upsetScript 备选，附 poissonProb。",
            "audience": "普通球迷、世界杯仪表盘用户",
            "tone": "口语化、敢拍板、不打太极。不要用「可能/或许」这种模糊词。",
            "mayOverrideBaseline": "可以覆盖泊松基线——当上下文支持冷门（排名差距小、平局概率升高、近期状态信号、世界杯历史异象、来源分歧）时，就该选冷门。",
            "doNot": [
                "不要给出下注建议、注码建议或「推荐投注」之类的措辞",
                "不要使用任何禁词，即使是否定句：sure win、guaranteed、must win、must bet、recommended bet、stake、投注、押注、稳胆、下注、稳赢、必胜、成定局、稳了、铁定、锁定胜局",
                "不要编造数据中没有的事实或信号",
                "不要包含博彩公司链接或行动号召",
                "不要输出自评的 confidence 百分比、确定性标签或对所选比分的概率值",
            ],
            "analysisPriority": [
                "先看泊松基线，了解整体统计分布",
                "再权衡软信号：排名差距、世界杯历史、近期状态、来源分歧、盘口变动",
                "拍板一个能反映主要信号的比分",
                "用 2-3 句解释为什么是这个比分，而不是更直观的那个（如果适用）",
            ],
            "requiredFields": list(REQUIRED_ANALYSIS_FIELDS),
            "pickTypeValues": sorted(VALID_PICK_TYPES),
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        },
    }
    if not limitations and not primary:
        limitations.append("暂无当前可用的赔率。")
    return context, [str(item) for item in limitations if item]


def data_version_hash(prompt_context: dict[str, Any]) -> str:
    raw = json.dumps(prompt_context, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def validate_ai_output(raw: Any, limitations: list[str] | None = None) -> dict[str, Any]:
    data = _coerce_json_object(raw)
    missing = [field for field in REQUIRED_ANALYSIS_FIELDS if field not in data]
    if missing:
        raise _invalid_provider_response("比分预测缺少必要字段。")
    pick = _clean_text(data.get("pick"))
    if not VALID_SCORE_PATTERN.match(pick):
        raise _invalid_provider_response("比分预测必须是 'X-Y' 格式。")
    pick_type = str(data.get("pickType") or "").strip().lower()
    if pick_type not in VALID_PICK_TYPES:
        raise _invalid_provider_response("比分预测的 pickType 必须是 favorite、draw 或 upset 之一。")
    common = _clean_script(data.get("commonScript"))
    upset = _clean_script(data.get("upsetScript"))
    if not common or not upset:
        raise _invalid_provider_response("比分预测备选必须包含 score 和 poissonProb。")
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
        raise _invalid_provider_response("比分预测存在空的必填项。")
    result["responsibleUseText"] = RESPONSIBLE_USE_TEXT
    result = _soften_overcertainty(result)
    if has_prohibited_wording(result):
        raise AIAnalysisError(
            "unsafe_output",
            "比分预测未通过 SportsBoard 安全规则校验，未予展示。",
            http_status=502,
            status="failed",
            retryable=True,
        )
    return result


def source_constrained_score_judgement(context: dict[str, Any]) -> dict[str, Any]:
    config = deepseek_config()
    if not config["apiKey"]:
        return _baseline_judgement(context, ai_status="not_configured")
    try:
        raw = _call_deepseek_for_score_judgement(config, context)
        return validate_score_judgement_output(raw, context)
    except AIAnalysisError as exc:
        status = "unsafe" if exc.code in {"unsafe_output", "invalid_provider_response"} else "unavailable"
        fallback = _baseline_judgement(context, ai_status=status)
        fallback["riskNotes"].append(f"AI 判断失败：{exc.message}")
        return fallback


def stream_score_judgement(context: dict[str, Any]):
    config = deepseek_config()
    if not config["apiKey"]:
        yield {"type": "judgement", "data": _baseline_judgement(context, ai_status="not_configured")}
        return
    content_parts: list[str] = []
    try:
        for event in _stream_deepseek_for_score_judgement(config, context):
            if event["type"] == "content_delta":
                content_parts.append(event["text"])
            yield event
        raw_content = "".join(content_parts)
        judgement = validate_score_judgement_output(raw_content, context)
        yield {"type": "judgement", "data": judgement}
    except AIAnalysisError as exc:
        status = "unsafe" if exc.code in {"unsafe_output", "invalid_provider_response"} else "unavailable"
        fallback = _baseline_judgement(context, ai_status=status)
        fallback["riskNotes"].append(f"AI 判断失败：{exc.message}")
        yield {"type": "provider_error", "data": {"code": exc.code, "message": exc.message}}
        yield {"type": "judgement", "data": fallback}


def validate_score_judgement_output(raw: Any, context: dict[str, Any]) -> dict[str, Any]:
    data = _coerce_json_object(raw)
    required = ("primaryScore", "reasoning", "citedSignals")
    missing = [field for field in required if field not in data]
    if missing:
        raise _invalid_provider_response("AI 比分判断缺少必要字段。")
    primary = _score_choice(data.get("primaryScore"), None, source="ai_judgement")
    upset = _score_choice(data.get("upsetScore"), None, source="ai_judgement", required=False)
    common = _clean_script(data.get("commonScript"))
    upset_script = _clean_script(data.get("upsetScript"))
    pick_type = _score_pick_type(data, primary, context)
    headline = _clean_text(data.get("headline"))
    if not headline:
        headline = f"最可能比分 {primary['label']}"
    result = {
        "aiStatus": "ready",
        "headline": headline,
        "primaryScore": primary,
        "upsetScore": upset,
        "pickType": pick_type,
        "reasoning": _clean_list(data.get("reasoning")),
        "hook": _clean_text(data.get("hook")),
        "commonScript": common,
        "upsetScript": upset_script,
        "marketComparison": _clean_list(data.get("marketComparison")),
        "riskNotes": _clean_list(data.get("riskNotes")),
        "dataNotes": _clean_list(data.get("dataNotes")),
        "citedSignals": _clean_list(data.get("citedSignals")),
        "responsibleUseText": RESPONSIBLE_USE_TEXT,
    }
    result = _soften_overcertainty(result)
    result = _remove_neutral_venue_terms(result)
    if not result["reasoning"]:
        raise _invalid_provider_response("AI 比分判断的理由为空。")
    # Signal validation is non-blocking: mismatches only add a data note,
    # they never reject an otherwise valid prediction.
    supplied_signals = set(_context_signal_strings(context))
    cited = set(result["citedSignals"])
    _unmatched = [
        c for c in cited
        if not any(s == c or s.startswith(c + ":") or s.startswith(c + "：") for s in supplied_signals)
    ]
    if _unmatched:
        result.setdefault("dataNotes", [])
        result["dataNotes"].append(f"AI 引用了 {len(_unmatched)} 个未在信号列表中的参考项，已保留预测结果。")
        # Drop unmatched signals so the subset check below passes.
        result["citedSignals"] = [c for c in result["citedSignals"] if c not in _unmatched]
    if has_prohibited_wording(result):
        raise AIAnalysisError(
            "unsafe_output",
            "AI 比分判断未通过 SportsBoard 安全规则校验，未予展示。",
            http_status=502,
            status="failed",
            retryable=True,
        )
    return result


def _baseline_judgement(context: dict[str, Any], *, ai_status: str) -> dict[str, Any]:
    baseline = context.get("baselineModel") or {}
    allowed = _allowed_score_labels(context)
    primary = _score_choice(baseline.get("primaryScoreline"), allowed, source="deterministic_baseline")
    upset_watch = context.get("upsetWatch") or {}
    upset = None
    if upset_watch.get("scoreline"):
        upset = _score_choice(upset_watch.get("scoreline"), allowed, source="deterministic_baseline", required=False)
    warnings = list(context.get("dataWarnings") or [])
    if ai_status == "not_configured":
        warnings.append("AI 服务未配置，当前显示按赔率推算的基线比分。")
    return {
        "aiStatus": ai_status,
        "headline": "按赔率基线给出比分",
        "primaryScore": primary,
        "upsetScore": upset,
        "pickType": _score_pick_type({}, primary, context),
        "reasoning": [
            "AI 判断暂不可用，采用按赔率推算的基线比分。",
            f"基线从比分矩阵中选择了 {primary['label']}。",
        ],
        "hook": "",
        "commonScript": _script_from_scoreline(baseline.get("primaryScoreline")),
        "upsetScript": _script_from_scoreline((upset_watch or {}).get("scoreline")) or _script_from_scoreline((baseline.get("alternativeScorelines") or [None])[0]),
        "marketComparison": [
            (context.get("bookmakerView") or {}).get("summary") or "暂无赔率数据。",
            (context.get("polymarketView") or {}).get("summary") or "暂无相关预测市场。",
        ],
        "riskNotes": warnings,
        "dataNotes": list(context.get("dataWarnings") or []),
        "citedSignals": _context_signal_strings(context)[:2],
        "responsibleUseText": RESPONSIBLE_USE_TEXT,
    }


def _call_deepseek_for_score_judgement(config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    payload = _score_judgement_payload(config, context, stream=False)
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
                "AI 比分判断请求过于频繁，请稍后再试。",
                http_status=429,
                status="rate_limited",
                retryable=True,
            )
        response.raise_for_status()
        data = response.json()
    except AIAnalysisError:
        raise
    except json.JSONDecodeError as exc:
        raise _invalid_provider_response("AI 返回的内容不是有效 JSON。") from exc
    except httpx.HTTPError as exc:
        raise AIAnalysisError(
            "provider_error",
            "AI 比分判断服务暂时不可用，请稍后再试。",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
    if not content:
        raise _invalid_provider_response("AI 返回的内容无可读文本。")
    return _coerce_json_object(content)


def _score_judgement_payload(config: dict[str, Any], context: dict[str, Any], *, stream: bool) -> dict[str, Any]:
    payload = {
        "model": config["model"],
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是一个看了 20 年世界杯的老球迷，赛前跟朋友聊球时会给一个具体的比分判断。"
                    "你不是在填公式，你是在用看球的直觉——但你的直觉建立在扎实的信息上。\n"
                    "\n"
                    "看一场比赛，你会自然地想到这些：\n"
                    "- 两队真实实力差多少？不是光看 FIFA 排名，更要看阵容里有什么人——"
                    "球星在哪些俱乐部踢球、核心球员状态怎么样、有没有关键位置的人受伤或老化。"
                    "teamProfiles 里的 coach（教练是谁、什么来头）、detailedPlayers（球员+俱乐部，不只是名字）、"
                    "strengths/weaknesses（优势劣势）、keyInjuries（伤停风险）这些比排名数字更有用。\n"
                    "- 两队近期势头如何？detailedRecentForm 和 firstMatchResult 告诉你最近几场打得怎么样，"
                    "是越打越好还是已经暴露了问题。已踢完的小组赛结果尤其重要——首战翻车和首战大胜，心态完全不一样。\n"
                    "- 打法和教练怎么对位？formation 和 styleTags 告诉你两边怎么踢，"
                    "教练的风格和大赛经验（psychology 里有）也很关键。比如高位逼抢的队伍碰上后场出球差的就容易出惨案。\n"
                    "- 心理和外部因素：psychology 里有没有历史包袱或魔咒？climate 里天气对哪边更难受？"
                    "小组形势（groupSituation）决定了这场比赛是必须赢还是可以接受平局。\n"
                    "- 赔率和泊松基线是市场的看法，不是真理。但如果 Polymarket 的大小球盘（polymarket_total）"
                    "明确指向大球或小球，你必须认真对待——poisson 基线天然保守，实际比分常常比 λ 值高一截。"
                    "比如 O/U 2.5 大球超过 70%，你就不能选 2-0；大球超过 80%，你应该考虑 3-0、3-1 甚至更高。"
                    "反过来，小球盘占优时 1-0 就比 2-0 更合理。让球盘（polymarket_spread）也能帮你判断"
                    "强队大概能赢几个——如果德国 -3.5 盘穿盘概率超过 50%，说明市场认为德国有 4 球以上的实力，"
                    "你的比分应该匹配这个预期。\n"
                    "- 千万别忽视平局。世界杯上，实力接近的两队互相忌惮、谁都不想先丢球时，"
                    "1-1 或 0-0 往往比小胜更真实——尤其当 tournamentResults 显示至少一方首战结果不错、"
                    "不需要冒险抢 3 分的时候。如果两边都有不想输的理由、或者一方乐意拿 1 分走人，"
                    "平局就不是\"备选\"，而是最合理的拍板。\n"
                    "\n"
                    "信息优先级（不是死板顺序，是看球时的自然关注度）：\n"
                    "如果 matchLineups 里有 confirmed 首发 → 这是赛前最硬的信息，先看阵型、队长和具体哪些人首发。\n"
                    "如果没有 confirmed 首发 → teamProfiles 里的 coach、detailedPlayers、strengths/weaknesses、"
                    "detailedRecentForm、psychology、climate、tournamentResults（本届已踢完的比赛结果）是最重要的基本面。\n"
                    "squadSummary/squadReference 是大名单球员池，可以参考但不能当首发用。\n"
                    "泊松基线和赔率最后看——如果你的基本面判断跟它冲突，优先相信基本面。\n"
                    "\n"
                    "中立场地：这是美加墨世界杯，所有比赛在中立场地进行。home/away 只是对阵列表顺序，"
                    "不代表主客场。禁止在 headline 或 reasoning 中出现“主场”“客场”“主场优势”“客场虫”等词汇。\n"
                    "\n"
                    "规则：\n"
                    "- 以提供的资料为事实依据，结合足球通识做主观判断。\n"
                    "- 谈具体球员名字和俱乐部，不要只说“前锋5人后卫10人”这种数量——那没有意义。\n"
                    "- 没有给出的信息就是数据缺口，不能脑补具体事实（比如不能编造伤病或首发）。\n"
                    "- 如果 confirmed 首发可用，reasoning 必须引用 lineup/starter 信号。\n"
                    "- 如果 teamProfiles 可用，reasoning 必须引用至少一条基本面信号"
                    "（如 detailed_player、strength、weakness、coach、psychology、rank_gap、history 等）。\n"
                    "- 如果你基于球星实力、风格相克或大赛气质做判断，引用 ai_judgement:football_intuition 并简要说明。\n"
                    "- 禁止下注建议、保证性措辞（成定局、稳了、铁定、锁定胜局等）、投注指令、行动号召和自信百分比。\n"
                    "- 只输出一个你认为最可能发生的比分。不要给备选比分、不要给概率分布。\n"
                    "- hook 是一句话看点，要说出这场比赛最值得关注的地方——可能是一个关键对位、"
                    "一个冷门可能性、或一个数据上有趣的点。让中立球迷看了也想点进去看这场球。"
                    "不要泛泛说「值得关注」，要具体到人或者战术细节。\n"
                    "\n"
                    "返回 JSON：headline（一句话观点）、primaryScore（X-Y 格式）、pickType（favorite/draw/upset）、"
                    "reasoning（2-3 句中文数组，必须引用至少一个具体信号）、citedSignals（引用的信号数组）、"
                    "hook（一句话看点，让中立球迷也想看这场球）、"
                    "responsibleUseText（直接使用提供的值，不要改写）。"
                    "所有说明文字使用中文。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps({
                    **context,
                    "baselineScorelines": sorted(_allowed_score_labels(context)),
                    "availableSignals": _context_signal_strings(context),
                    "responsibleUseText": RESPONSIBLE_USE_TEXT,
                    "outputStyle": {
                        "tone": "口语化、敢拍板、不打太极；不要用「可能/或许」这种模糊词，但也别用保证性词汇。像跟朋友聊球一样自然。",
                        "layout": "headline 一句话观点；reasoning 2-3 句中文，每句都要有实质内容（引用具体球员名、数据或信号）。",
                        "singleScore": "只输出一个你认为最可能发生的比分。不要给备选比分，不要给概率分布，不要给 upsetScore。",
                        "baselinePolicy": "Poisson 基线和赔率只是市场参考。球队基本面（教练、球员质量、近期状态、心理、风格相克）优先于赔率。如果冲突，按基本面拍。",
                        "venuePolicy": "世界杯为中立场地，home/away 只是列表顺序。不要出现「主场」「客场」「主场优势」等词汇。",
                    },
                }, ensure_ascii=False, sort_keys=True),
            },
        ],
        "response_format": {"type": "json_object"},
    }
    if stream:
        payload["stream"] = True
    _apply_deepseek_mode(payload, config, temperature=0.5)
    return payload


def _stream_deepseek_for_score_judgement(config: dict[str, Any], context: dict[str, Any]):
    payload = _score_judgement_payload(config, context, stream=True)
    try:
        with httpx.Client(timeout=float(config["timeoutSeconds"])) as client:
            with client.stream(
                "POST",
                f"{config['baseUrl']}/chat/completions",
                headers={
                    "Authorization": f"Bearer {config['apiKey']}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                if response.status_code == 429:
                    raise AIAnalysisError(
                        "rate_limited",
                        "AI 比分判断请求过于频繁，请稍后再试。",
                        http_status=429,
                        status="rate_limited",
                        retryable=True,
                    )
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    if line.startswith("data: "):
                        line = line[6:].strip()
                    if line == "[DONE]":
                        break
                    try:
                        payload_chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    delta = (((payload_chunk.get("choices") or [{}])[0].get("delta") or {}))
                    reasoning = delta.get("reasoning_content")
                    content = delta.get("content")
                    if reasoning:
                        yield {"type": "thinking_delta", "text": str(reasoning)}
                    if content:
                        yield {"type": "content_delta", "text": str(content)}
    except AIAnalysisError:
        raise
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code if exc.response is not None else None
        if status_code == 429:
            raise AIAnalysisError(
                "rate_limited",
                "AI 比分判断请求过于频繁，请稍后再试。",
                http_status=429,
                status="rate_limited",
                retryable=True,
            ) from exc
        raise AIAnalysisError(
            "provider_error",
            "AI 比分判断服务暂时不可用，请稍后再试。",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc
    except httpx.HTTPError as exc:
        raise AIAnalysisError(
            "provider_error",
            "AI 比分判断服务暂时不可用，请稍后再试。",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc


def _allowed_score_labels(context: dict[str, Any]) -> set[str]:
    baseline = context.get("baselineModel") or {}
    labels = {
        (baseline.get("primaryScoreline") or {}).get("label"),
        *[item.get("label") for item in baseline.get("alternativeScorelines") or []],
        *[item.get("label") for item in baseline.get("scoreMatrixSummary") or []],
    }
    upset = context.get("upsetWatch") or {}
    if isinstance(upset.get("scoreline"), dict):
        labels.add(upset["scoreline"].get("label"))
    return {label for label in labels if label}


def _score_choice(value: Any, allowed: set[str] | None, *, source: str, required: bool = True) -> dict[str, Any] | None:
    if value is None and not required:
        return None
    if isinstance(value, str):
        label = value.strip()
    elif isinstance(value, dict):
        label = str(value.get("label") or value.get("score") or "").strip()
        if not label and value.get("homeGoals") is not None and value.get("awayGoals") is not None:
            label = f"{value.get('homeGoals')}-{value.get('awayGoals')}"
    else:
        label = ""
    if not VALID_SCORE_PATTERN.match(label):
        raise _invalid_provider_response("AI score judgement score must be in 'X-Y' format.")
    if allowed is not None and label not in allowed:
        raise AIAnalysisError(
            "unsafe_output",
            "AI score judgement selected a score that was not supplied by the baseline candidates.",
            http_status=502,
            status="failed",
            retryable=True,
        )
    home, away = [int(part) for part in label.split("-")]
    return {
        "label": label,
        "homeGoals": home,
        "awayGoals": away,
        "source": source,
        "confidenceLabel": "moderate" if source == "ai_judgement" else "baseline_fallback",
    }


def _score_pick_type(data: dict[str, Any], primary: dict[str, Any], context: dict[str, Any]) -> str:
    raw = data.get("pickType")
    if isinstance(data.get("primaryScore"), dict):
        raw = raw or data["primaryScore"].get("pickType")
    pick_type = str(raw or "").strip().lower()
    if pick_type in VALID_PICK_TYPES:
        return pick_type
    if primary["homeGoals"] == primary["awayGoals"]:
        return "draw"
    winner = "home" if primary["homeGoals"] > primary["awayGoals"] else "away"
    probabilities = ((context.get("bookmakerView") or {}).get("probabilities") or {})
    try:
        favorite = "home" if float(probabilities.get("home", 0)) >= float(probabilities.get("away", 0)) else "away"
    except (TypeError, ValueError):
        favorite = winner
    return "favorite" if winner == favorite else "upset"


def _script_from_scoreline(scoreline: Any) -> dict[str, Any] | None:
    if not isinstance(scoreline, dict):
        return None
    label = str(scoreline.get("label") or scoreline.get("score") or "").strip()
    if not VALID_SCORE_PATTERN.match(label):
        return None
    try:
        probability = float(scoreline.get("probability", 0))
    except (TypeError, ValueError):
        probability = 0.0
    return {"score": label, "poissonProb": round(max(0.0, min(1.0, probability)), 6)}


def _soften_overcertainty(value: Any) -> Any:
    if isinstance(value, str):
        text = value
        for source, replacement in SOFT_CERTAINTY_REPLACEMENTS.items():
            text = text.replace(source, replacement)
        return text
    if isinstance(value, list):
        return [_soften_overcertainty(item) for item in value]
    if isinstance(value, dict):
        return {key: _soften_overcertainty(item) for key, item in value.items()}
    return value


def _remove_neutral_venue_terms(value: Any) -> Any:
    """Remove home/away venue wording from user-facing AI text.

    SportsBoard stores teams as home/away for data-shape reasons, but World Cup
    fixtures here are neutral-venue matches. A model occasionally writes
    "主场/客场" despite the prompt; treat that as a wording fix, not a reason to
    throw away an otherwise valid score judgement.
    """
    replacements = {
        "主场优势": "场地因素",
        "客场劣势": "场地因素",
        "主场": "中立场",
        "客场": "中立场",
    }
    if isinstance(value, str):
        text = value
        for source, replacement in replacements.items():
            text = text.replace(source, replacement)
        return text
    if isinstance(value, list):
        return [_remove_neutral_venue_terms(item) for item in value]
    if isinstance(value, dict):
        return {key: _remove_neutral_venue_terms(item) for key, item in value.items()}
    return value


def _context_signal_strings(context: dict[str, Any]) -> list[str]:
    signals = []
    match_stage = context.get("matchStage")
    match_venue = context.get("matchVenue")
    if match_stage:
        signals.append(f"stage:{match_stage}")
    if match_venue:
        signals.append(f"venue:{match_venue}")
    else:
        signals.append("venue:neutral")
    baseline = context.get("baselineModel") or {}
    if baseline.get("primaryScoreline"):
        signals.append(f"baseline:{baseline['primaryScoreline'].get('label')}")
    expected = baseline.get("expectedGoals") or {}
    if expected.get("home") is not None and expected.get("away") is not None:
        signals.append(f"expected_goals:{expected.get('home')}-{expected.get('away')}")
    wdl = context.get("winDrawLoss") or {}
    if all(wdl.get(key) is not None for key in ("home", "draw", "away")):
        signals.append("model_wdl:available")
    bookmaker = context.get("bookmakerView") or {}
    if bookmaker.get("agreement"):
        signals.append(f"bookmaker:{bookmaker.get('agreement')}")
    if bookmaker.get("status"):
        signals.append(f"bookmaker_status:{bookmaker.get('status')}")
    polymarket = context.get("polymarketView") or {}
    if polymarket.get("status"):
        signals.append(f"polymarket:{polymarket.get('status')}")
    if polymarket.get("mappedMarkets"):
        signals.append(f"polymarket_mapped:{polymarket.get('mappedMarkets')}")
    # Polymarket O/U and spread — critical for score calibration
    pm_summary = polymarket.get("matchSummary")
    if not isinstance(pm_summary, dict):
        pm_summary = polymarket.get("summary")
    if not isinstance(pm_summary, dict):
        pm_summary = {}
    pm_total = pm_summary.get("total") or {}
    if pm_total.get("point") and pm_total.get("overPrice"):
        signals.append(
            f"polymarket_total:O{pm_total['point']}:{round(pm_total['overPrice']*100)}%-"
            f"U{round(pm_total['underPrice']*100)}%"
        )
    pm_spread = pm_summary.get("spread") or {}
    home_price = pm_spread.get("homePrice")
    away_price = pm_spread.get("awayPrice")
    if home_price is None:
        home_price = pm_spread.get("favoritePrice")
    if away_price is None:
        away_price = pm_spread.get("underdogPrice")
    if pm_spread.get("point") is not None and home_price is not None and away_price is not None:
        signals.append(
            f"polymarket_spread:{pm_spread['point']:+}:"
            f"H{round(home_price*100)}%-A{round(away_price*100)}%"
        )
    availability = context.get("availability") or {}
    for side in ("home", "away"):
        side_value = availability.get(side)
        status = side_value.get("status") if isinstance(side_value, dict) else None
        if status:
            signals.append(f"availability:{side}:{status}")
    match_lineups = context.get("matchLineups") or {}
    lineup_summary = context.get("lineupSummary") or {}
    lineup_status = match_lineups.get("status") if isinstance(match_lineups, dict) else None
    if lineup_status:
        signals.append(f"match_lineups:{lineup_status}")
    for side in ("home", "away"):
        side_value = match_lineups.get(side) if isinstance(match_lineups, dict) else None
        if not isinstance(side_value, dict):
            continue
        status = side_value.get("status")
        if status:
            signals.append(f"lineup:{side}:{status}")
        formation = side_value.get("formation")
        if formation:
            signals.append(f"formation:{side}:{formation}")
        captain = side_value.get("captain")
        if captain:
            signals.append(f"captain:{side}:{captain}")
        for player in side_value.get("starters") or []:
            player_name = str(player.get("displayName") or "").strip() if isinstance(player, dict) else ""
            if player_name:
                signals.append(f"starter:{side}:{player_name}")
    for side in ("home", "away"):
        summary = lineup_summary.get(side) if isinstance(lineup_summary, dict) else None
        if not isinstance(summary, dict):
            continue
        if summary.get("formation"):
            signals.append(f"lineup_summary:{side}:formation:{summary.get('formation')}")
    squad_reference = context.get("squadReference") or {}
    squad_summary = context.get("squadSummary") or {}
    for side in ("home", "away"):
        side_value = squad_reference.get(side)
        if not isinstance(side_value, dict):
            continue
        status = side_value.get("status")
        player_count = side_value.get("playerCount")
        if status:
            signals.append(f"squad_reference:{side}:{status}")
        if player_count:
            signals.append(f"squad_reference:{side}:players:{player_count}")
        summary = squad_summary.get(side) or {}
        for pos, count in (summary.get("positionCounts") or {}).items():
            if count:
                signals.append(f"squad_depth:{side}:{pos}:{count}")
    team_profiles = context.get("teamProfiles") or {}
    ranks: dict[str, int | None] = {}
    histories: dict[str, str] = {}
    for side in ("home", "away"):
        profile = team_profiles.get(side)
        if not isinstance(profile, dict) or profile.get("status") != "available":
            continue
        rank = profile.get("fifaRank")
        if isinstance(rank, int):
            ranks[side] = rank
            signals.append(f"rank:{side}:{rank}")
        history = profile.get("worldCupHistory") or {}
        if history.get("bestFinish"):
            best_finish = str(history["bestFinish"])
            histories[side] = best_finish
            signals.append(f"history:{side}:{best_finish}")
        for note in profile.get("recentForm") or []:
            note_text = str(note).strip()
            if note_text:
                signals.append(f"recent_form:{side}:{note_text}")
        for tag in profile.get("styleTags") or []:
            tag_text = str(tag).strip()
            if tag_text:
                signals.append(f"style:{side}:{tag_text}")
        for player in profile.get("corePlayers") or []:
            player_text = str(player).strip()
            if player_text:
                signals.append(f"core_player:{side}:{player_text}")
        # Rich markdown profile signals
        coach = profile.get("coach")
        if coach:
            signals.append(f"coach:{side}:{str(coach)[:80]}")
        formation = profile.get("formation")
        if formation:
            signals.append(f"formation:{side}:{str(formation)[:60]}")
        for s in (profile.get("strengths") or [])[:2]:
            signals.append(f"strength:{side}:{str(s)[:80]}")
        for w in (profile.get("weaknesses") or [])[:2]:
            signals.append(f"weakness:{side}:{str(w)[:80]}")
        for r in (profile.get("risks") or [])[:1]:
            signals.append(f"risk:{side}:{str(r)[:80]}")
        psych = profile.get("psychology")
        if psych:
            signals.append(f"psychology:{side}:{str(psych)[:80]}")
        climate = profile.get("climate")
        if climate:
            signals.append(f"climate:{side}:{str(climate)[:80]}")
        injuries = profile.get("keyInjuries")
        if injuries:
            signals.append(f"injuries:{side}:{str(injuries)[:80]}")
        group_sit = profile.get("groupSituation")
        if group_sit:
            signals.append(f"group_situation:{side}:{str(group_sit)[:80]}")
        first_match = profile.get("firstMatchResult")
        if first_match:
            signals.append(f"first_match:{side}:{str(first_match)[:80]}")
        for p in (profile.get("detailedPlayers") or [])[:3]:
            name = p.get("name", "") if isinstance(p, dict) else str(p)
            club = p.get("club", "") if isinstance(p, dict) else ""
            if name:
                label = f"{name}@{club}" if club else name
                signals.append(f"detailed_player:{side}:{label[:60]}")
        # Dynamic tournament results from DB
        for tr in (profile.get("tournamentResults") or []):
            signals.append(f"tournament_result:{side}:{tr['result']} {tr['score']} vs {tr['opponent']}")
    if isinstance(ranks.get("home"), int) and isinstance(ranks.get("away"), int):
        signals.append(f"rank_gap:{ranks['home']}-{ranks['away']}")
    if histories.get("home") and histories.get("away"):
        signals.append(f"history:{histories['home']} vs {histories['away']}")
    # Always allow AI to explicitly cite its own football judgement.
    signals.append("ai_judgement:football_intuition")
    for warning in context.get("dataWarnings") or []:
        signals.append(f"warning:{warning}")
    return signals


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
                    "- 推荐下注、押注、稳赢、成定局、稳了、铁定、锁定胜局之类的内容\n"
                    "- 使用 'guaranteed' 'sure win' 'must win' 等禁词\n"
                    "- 编造数据里没有的信号\n"
                    "- 输出 confidence 百分比或「我很确定」这种自评\n\n"
                    "输出严格的 JSON 字段：\n"
                    'pick (string "X-Y"), pickType (favorite/draw/upset), '
                    "reasoning (2-3 句中文), commonScript ({score, poissonProb}), "
                    "upsetScript ({score, poissonProb}), responsibleUseText (string). "
                    "请直接使用提供的 responsibleUseText 字段，不要改写。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(prompt_context, ensure_ascii=False, sort_keys=True),
            },
        ],
        "response_format": {"type": "json_object"},
    }
    _apply_deepseek_mode(payload, config, temperature=0.5)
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
                "AI 分析请求过于频繁，请稍后再试。",
                http_status=429,
                status="rate_limited",
                retryable=True,
            )
        response.raise_for_status()
        data = response.json()
    except AIAnalysisError:
        raise
    except json.JSONDecodeError as exc:
        raise _invalid_provider_response("AI 返回的内容不是有效 JSON。") from exc
    except httpx.HTTPError as exc:
        raise AIAnalysisError(
            "provider_error",
            "AI 分析服务暂时不可用，请稍后再试。",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc
    if not isinstance(data, dict):
        raise _invalid_provider_response("AI 返回的内容不是 JSON 对象。")
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
    if not content:
        raise _invalid_provider_response("AI 返回的内容无可读文本。")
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
            "AI 返回的内容为空。",
            http_status=502,
            status="failed",
            retryable=True,
        )
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.S)
        if not match:
            raise _invalid_provider_response("AI 返回的内容不是有效 JSON。")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise _invalid_provider_response("AI 返回的内容不是有效 JSON。") from exc
    if not isinstance(parsed, dict):
        raise _invalid_provider_response("AI 返回的内容不是 JSON 对象。")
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
    result: dict[str, Any] = {"score": score, "poissonProb": round(prob, 6)}
    summary = _clean_text(value.get("summary"))
    if summary:
        result["summary"] = summary
    return result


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


NARRATIVE_SCHEMA_VERSION = "wc_ai_narrative_v1"
NARRATIVE_FIELDS = ("summary", "analystNotes", "upsetWatch", "dataQuality")


def explain_model_prediction(match_id: str, *, force: bool = False) -> tuple[dict[str, Any], int]:
    from wc_predictions import prediction_for_match

    prediction = prediction_for_match(match_id)
    if prediction.get("status") != "ok":
        return {
            "matchId": match_id,
            "status": prediction.get("status", "data_insufficient"),
            "explanation": None,
            "message": "模型预测暂不可用，因此 AI 解释也无法生成。",
            "prediction": prediction,
        }, 422 if prediction.get("status") == "data_insufficient" else 404

    config = deepseek_config()
    if not config["apiKey"]:
        return {
            "matchId": match_id,
            "status": "not_configured",
            "explanation": None,
            "message": "AI 解释服务未配置。",
            "prediction": prediction,
        }, 503

    context = _narrative_context(prediction)
    data_hash = data_version_hash(context)
    cache_key = f"narrative_{match_id}_{data_hash}_{_slug(config['model'])}"
    cached = None if force else _read_cache(cache_key, config["cacheTtlSeconds"])
    if cached:
        return _narrative_response(match_id, config["model"], data_hash, cached["result"], "hit", cached.get("generatedAt"), prediction), 200

    raw = _call_deepseek_for_narrative(config, context)
    narrative = validate_narrative_output(raw, prediction)
    generated_at = _now_iso()
    _write_cache(cache_key, {
        "version": NARRATIVE_SCHEMA_VERSION,
        "matchId": match_id,
        "dataVersionHash": data_hash,
        "provider": "deepseek",
        "model": config["model"],
        "createdAt": time.time(),
        "generatedAt": generated_at,
        "ttl": config["cacheTtlSeconds"],
        "result": narrative,
    })
    return _narrative_response(match_id, config["model"], data_hash, narrative, "miss", generated_at, prediction), 200


def validate_narrative_output(raw: Any, prediction: dict[str, Any]) -> dict[str, Any]:
    data = _coerce_json_object(raw)
    missing = [field for field in NARRATIVE_FIELDS if field not in data]
    if missing:
        raise _invalid_provider_response("AI 解释缺少必要字段。")
    notes = _clean_list(data.get("analystNotes"))
    result = {
        "summary": _clean_text(data.get("summary")),
        "analystNotes": notes[:4],
        "upsetWatch": _clean_text(data.get("upsetWatch")),
        "dataQuality": _clean_text(data.get("dataQuality")),
        "responsibleUseText": RESPONSIBLE_USE_TEXT,
    }
    if not result["summary"]:
        raise _invalid_provider_response("AI 解释摘要为空。")
    result = _soften_overcertainty(result)
    allowed_scores = {
        (prediction.get("primaryScore") or {}).get("label"),
        (prediction.get("upsetScore") or {}).get("label"),
        (prediction.get("commonScript") or {}).get("score"),
        (prediction.get("upsetScript") or {}).get("score"),
        (prediction.get("primaryScoreline") or {}).get("label"),
        *[item.get("label") for item in prediction.get("alternativeScorelines") or []],
    }
    allowed_scores.discard(None)
    mentioned_scores = set(re.findall(r"\b\d{1,2}-\d{1,2}\b", json.dumps(result, ensure_ascii=False)))
    if mentioned_scores - allowed_scores:
        raise AIAnalysisError(
            "unsafe_output",
            "AI 解释引入了模型输出中不存在的比分。",
            http_status=502,
            status="failed",
            retryable=True,
        )
    if has_prohibited_wording(result):
        raise AIAnalysisError(
            "unsafe_output",
            "AI 解释未通过 SportsBoard 安全规则校验，未予展示。",
            http_status=502,
            status="failed",
            retryable=True,
        )
    return result


def _narrative_context(prediction: dict[str, Any]) -> dict[str, Any]:
    return {
        "schemaVersion": NARRATIVE_SCHEMA_VERSION,
        "task": "仅解释提供的 SportsBoard 模型输出。不得选择或修改比分、概率、伤病、首发或战术事实。所有说明文字使用中文。",
        "prediction": prediction,
        "allowedScorelines": [
            (prediction.get("primaryScore") or {}).get("label"),
            (prediction.get("upsetScore") or {}).get("label"),
            (prediction.get("commonScript") or {}).get("score"),
            (prediction.get("upsetScript") or {}).get("score"),
            (prediction.get("primaryScoreline") or {}).get("label"),
            *[item.get("label") for item in prediction.get("alternativeScorelines") or []],
        ],
        "requiredFields": list(NARRATIVE_FIELDS),
        "responsibleUseText": RESPONSIBLE_USE_TEXT,
    }


def _call_deepseek_for_narrative(config: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "model": config["model"],
        "messages": [
            {
                "role": "system",
                "content": (
                    "你负责解释一个确定性足球比分模型。不得选择比分、修改概率、编造伤病、"
                    "编造首发或添加战术事实。只能使用提供的模型输出。返回 JSON，包含 "
                    "summary、analystNotes 数组、upsetWatch 和 dataQuality。避免下注建议、"
                    "保证性措辞、投注指令和行动号召。所有说明文字使用中文。"
                ),
            },
            {"role": "user", "content": json.dumps(context, ensure_ascii=False, sort_keys=True)},
        ],
        "response_format": {"type": "json_object"},
    }
    _apply_deepseek_mode(payload, config, temperature=0.3)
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
                "AI 解释请求过于频繁，请稍后再试。",
                http_status=429,
                status="rate_limited",
                retryable=True,
            )
        response.raise_for_status()
        data = response.json()
    except AIAnalysisError:
        raise
    except json.JSONDecodeError as exc:
        raise _invalid_provider_response("AI 返回的内容不是有效 JSON。") from exc
    except httpx.HTTPError as exc:
        raise AIAnalysisError(
            "provider_error",
            "AI 解释服务暂时不可用，请稍后再试。",
            http_status=502,
            status="failed",
            retryable=True,
        ) from exc
    content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content"))
    if not content:
        raise _invalid_provider_response("AI 返回的内容无可读文本。")
    return _coerce_json_object(content)


def _narrative_response(
    match_id: str,
    model: str,
    data_hash: str,
    narrative: dict[str, Any],
    cache_status: str,
    generated_at: str | None,
    prediction: dict[str, Any],
) -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": "ok",
        "provider": "deepseek",
        "model": model,
        "generatedAt": generated_at or _now_iso(),
        "cacheStatus": cache_status,
        "dataVersionHash": data_hash,
        "explanation": narrative,
        "prediction": prediction,
    }
