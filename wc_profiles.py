from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any


DATA_PATH = Path(__file__).resolve().parent / "data" / "wc" / "team_profiles.json"


def build_team_context(event: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    contexts: list[dict[str, Any]] = []
    notices: list[dict[str, Any]] = []
    for side in ("home", "away"):
        team = event.get(side) or event.get(f"{side}Team") or {}
        profile = find_team_profile(team)
        if not profile:
            notices.append({
                "code": "history_missing",
                "severity": "info",
                "message": f"{team.get('name') or team.get('code') or side} 的球队背景暂时不可用。",
                "source": "curated-world-cup-seed",
            })
            continue
        contexts.append(_context_from_profile(side, team, profile))
    if len(contexts) == 1:
        notices.append({
            "code": "history_missing",
            "severity": "info",
            "message": "目前只找到一方球队的历史背景。",
            "source": "curated-world-cup-seed",
        })
    return contexts, notices


def find_team_profile(team: dict[str, Any] | None) -> dict[str, Any] | None:
    if not team:
        return None
    code = _norm(team.get("code"))
    name = _norm(team.get("name"))
    city = _norm(team.get("city"))
    for profile in load_team_profiles():
        keys = {_norm(profile.get("teamId")), _norm(profile.get("displayName")), _norm(profile.get("shortName"))}
        keys.update(_norm(alias) for alias in profile.get("aliases") or [])
        if code in keys or name in keys or city in keys:
            return profile
    return None


@lru_cache(maxsize=1)
def load_team_profiles() -> list[dict[str, Any]]:
    try:
        payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    profiles = payload.get("profiles")
    if not isinstance(profiles, list):
        return []
    return [item for item in profiles if isinstance(item, dict) and item.get("teamId")]


def ranking_confidence(profile: dict[str, Any]) -> str:
    fetched = _parse_datetime(profile.get("rankingFetchedAt"))
    if not fetched:
        return "low"
    age_days = (datetime.now(timezone.utc) - fetched).total_seconds() / 86400
    if age_days <= 14:
        return "high"
    if age_days <= 90:
        return "medium"
    return "low"


def history_confidence(profile: dict[str, Any]) -> str:
    history = profile.get("worldCupHistory") or {}
    confidence = history.get("confidence")
    if confidence in {"high", "medium", "low"}:
        return confidence
    appearances = history.get("appearances") or 0
    if appearances >= 10:
        return "high"
    if appearances >= 4:
        return "medium"
    return "low"


def _context_from_profile(side: str, team: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    history = profile.get("worldCupHistory") or {}
    rank = profile.get("fifaRank")
    rank_label = "暂无 FIFA 排名背景"
    if isinstance(rank, int):
        if rank <= 10:
            rank_label = f"FIFA 排名很靠前：第 {rank}"
        elif rank <= 25:
            rank_label = f"FIFA 排名较强：第 {rank}"
        else:
            rank_label = f"FIFA 排名：第 {rank}"

    recent_form = profile.get("recentForm") or []
    form_label = _translate_seed_note(recent_form[0]) if recent_form else "近期状态种子数据有限"
    best_finish = history.get("bestFinish")
    history_label = f"世界杯最好成绩：{_translate_finish(best_finish)}" if best_finish else "暂无世界杯历史背景"
    limitations = []
    if ranking_confidence(profile) != "high":
        limitations.append("排名种子需要刷新后再当作当前实力信号。")
    if history_confidence(profile) == "low":
        limitations.append("世界杯历史样本较少。")

    return {
        "side": side,
        "teamId": profile.get("teamId") or team.get("code"),
        "rankLabel": rank_label,
        "formLabel": form_label,
        "historyLabel": history_label,
        "profile": {
            "displayName": profile.get("displayName"),
            "shortName": profile.get("shortName"),
            "fifaRank": profile.get("fifaRank"),
            "fifaPoints": profile.get("fifaPoints"),
            "rankingFetchedAt": profile.get("rankingFetchedAt"),
            "worldCupHistory": history,
            "sources": profile.get("sources") or [],
        },
        "strengthSignals": [
            {
                "type": "ranking",
                "label": "FIFA 排名",
                "summary": rank_label,
                "supports": side,
                "confidence": ranking_confidence(profile),
                "source": "fifa-ranking-seed",
                "updatedAt": profile.get("rankingFetchedAt"),
            },
            {
                "type": "world_cup_history",
                "label": "世界杯历史",
                "summary": history_label,
                "supports": side,
                "confidence": history_confidence(profile),
                "source": "curated-world-cup-history",
            },
        ],
        "limitations": limitations,
    }


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _translate_finish(value: Any) -> str:
    text = str(value or "")
    replacements = {
        "Champion": "冠军",
        "Runner-up": "亚军",
        "Quarter-finals": "八强",
        "Round of 16": "十六强",
        "Group stage": "小组赛",
        "Third place": "季军",
        "Fourth place": "第四名",
    }
    return replacements.get(text, text)


def _translate_seed_note(value: Any) -> str:
    text = str(value or "")
    replacements = {
        "Qualified as co-host": "以东道主身份参赛",
        "Strong home-tournament familiarity": "主场环境熟悉度更高",
        "Tournament profile seed available": "已有基础赛事背景",
        "Recent competitive context should be refreshed": "近期正式比赛状态需要刷新",
        "Young core with tournament experience": "年轻核心已有大赛经验",
        "Recent World Cup experience is limited": "近期世界杯经验有限",
        "Elite tournament pedigree": "大赛底蕴很强",
        "Ranking seed should be refreshed before live use": "实时使用前需要刷新排名种子",
        "Defending World Cup champion": "卫冕冠军背景",
        "Elite ranking seed": "排名种子很强",
        "Recent finalist": "上届决赛级别背景",
        "Elite squad-strength signal": "阵容实力信号很强",
        "Deep recent tournament runs": "近年大赛走得较远",
        "Strong ranking seed": "排名种子较强",
        "Strong technical baseline": "技术能力基线较强",
        "Tournament seed should be refreshed": "赛事种子需要刷新",
        "Regular knockout challenger": "经常具备淘汰赛竞争力",
        "Strong regional profile": "区域竞争力较强",
        "Strong African tournament profile": "非洲赛事背景较强",
        "World Cup sample is smaller": "世界杯样本较少",
    }
    return replacements.get(text, text)
