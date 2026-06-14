from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

PROFILES_DIR = Path(__file__).resolve().parent / "data" / "world_cup_2026" / "team_profiles"

# FIFA three-letter code → markdown filename (without .md)
CODE_TO_FILE: dict[str, str] = {
    "ALG": "algeria",
    "ARG": "argentina",
    "AUS": "australia",
    "AUT": "austria",
    "BEL": "belgium",
    "BIH": "bosnia-herzegovina",
    "BRA": "brazil",
    "CAN": "canada",
    "CIV": "ivory-coast",
    "COD": "dr-congo",
    "COL": "colombia",
    "CPV": "cape-verde",
    "CRO": "croatia",
    "CUW": "curacao",
    "CZE": "czechia",
    "ECU": "ecuador",
    "EGY": "egypt",
    "ENG": "england",
    "ESP": "spain",
    "FRA": "france",
    "GER": "germany",
    "GHA": "ghana",
    "HAI": "haiti",
    "IRN": "iran",
    "IRQ": "iraq",
    "JOR": "jordan",
    "JPN": "japan",
    "KOR": "south-korea",
    "KSA": "saudi-arabia",
    "MAR": "morocco",
    "MEX": "mexico",
    "NED": "netherlands",
    "NOR": "norway",
    "NZL": "new-zealand",
    "PAN": "panama",
    "PAR": "paraguay",
    "POR": "portugal",
    "QAT": "qatar",
    "RSA": "south-africa",
    "SCO": "scotland",
    "SEN": "senegal",
    "SUI": "switzerland",
    "SWE": "sweden",
    "TUN": "tunisia",
    "TUR": "turkiye",
    "URU": "uruguay",
    "USA": "united-states",
    "UZB": "uzbekistan",
}

_SECTION_PATTERN = re.compile(r"^## (\d+\. .+?)$", re.MULTILINE)
_TABLE_ROW_PATTERN = re.compile(r"^\| (.+?) \| (.+?) \| (.+?) \|$", re.MULTILINE)
_BOLD_STRIP = re.compile(r"\*\*([^*]+)\*\*")


def load_markdown_profile(team_code: str) -> dict[str, Any] | None:
    """Parse a team's markdown profile into a compact AI-ready dict."""
    filename = CODE_TO_FILE.get(team_code.upper())
    if not filename:
        return None
    filepath = PROFILES_DIR / f"{filename}.md"
    if not filepath.exists():
        return None
    return _parse_profile(filepath.read_text(encoding="utf-8"), team_code.upper())


def _parse_profile(text: str, code: str) -> dict[str, Any]:
    sections = _split_sections(text)
    tldr = _parse_tldr_table(_section(sections, "关键事实摘要"))
    basic = _parse_basic_info(_section(sections, "1. 基本信息"))
    players = _parse_core_players(_section(sections, "2. 核心球员"))
    recent = _parse_recent_results(_section(sections, "3. 近 12 个月战绩"))
    swot = _parse_swot(_section(sections, "9. AI 推理用"))
    psycho = _parse_psychology(_section(sections, "8. 心理与气候适应"))
    group_info = _parse_group_situation(_section(sections, "7. 小组赛"))

    return {
        "code": code,
        "coach": _first(tldr.get("主帅"), basic.get("主教练")),
        "captain": _first(tldr.get("队长"), basic.get("队长")),
        "formation": _first(tldr.get("战术体系"), basic.get("常用阵型")),
        "fifaRank": _parse_int(tldr.get("FIFA 排名")),
        "worldCupBest": _first(tldr.get("世界杯历史最佳"), basic.get("历史荣誉")),
        "lastWorldCup": tldr.get("上一届（2022）", ""),
        "group": tldr.get("小组", ""),
        "groupOpponents": tldr.get("同组对手", ""),
        "firstMatchResult": tldr.get("首场结果", ""),
        "groupSituation": tldr.get(f"当前 {tldr.get('小组', '')} 形势".strip(), ""),
        "corePlayers": players,
        "recentForm": recent,
        "qualificationPath": tldr.get("世预赛路径", ""),
        "strengths": swot.get("strengths", []),
        "weaknesses": swot.get("weaknesses", []),
        "risks": swot.get("risks", []),
        "psychology": psycho.get("psychology", ""),
        "climate": psycho.get("climate", ""),
        "keyInjuries": tldr.get("关键伤停", ""),
    }


def _split_sections(text: str) -> dict[str, str]:
    """Split markdown by ## section headings. Returns {heading_title: content}."""
    # Find ALL ## headings (numbered sections + TL;DR)
    all_headings: list[tuple[str, int, int]] = []  # (title, start, end_of_line)
    for m in re.finditer(r"^## (.+)$", text, re.MULTILINE):
        title = m.group(1).strip()
        all_headings.append((title, m.start(), m.end()))

    result: dict[str, str] = {}
    for i, (title, _, h_end) in enumerate(all_headings):
        content_start = h_end
        content_end = all_headings[i + 1][1] if i + 1 < len(all_headings) else len(text)
        result[title] = text[content_start:content_end].strip()

    return result


def _strip_bold(text: str) -> str:
    """Remove **bold** markers from text."""
    return _BOLD_STRIP.sub(r"\1", text)


def _parse_tldr_table(section: str) -> dict[str, str]:
    """Parse the TL;DR key-value table."""
    result: dict[str, str] = {}
    for line in section.split("\n"):
        line = line.strip()
        if not line.startswith("|") or "---" in line:
            continue
        parts = [p.strip() for p in line.split("|")[1:-1]]
        if len(parts) >= 3:
            key = _strip_bold(parts[0])
            value = _strip_bold(parts[1])
            if key and key not in ("字段", ""):
                result[key] = value
    return result


def _section(sections: dict[str, str], prefix: str) -> str:
    """Find a section by key prefix match."""
    for key, content in sections.items():
        if key.startswith(prefix):
            return content
    return ""


def _parse_basic_info(section: str) -> dict[str, str]:
    """Parse §1 基本信息 bullet list."""
    result: dict[str, str] = {}
    for line in section.split("\n"):
        line = line.strip()
        # Match: - **Key**：value  or  - **Key**: value
        match = re.match(r"^- \*?\*(.+?)\*?\*[：:]\s*(.+)$", line)
        if match:
            result[match.group(1).strip()] = _strip_bold(match.group(2).strip())
    return result


def _parse_core_players(section: str) -> list[dict[str, str]]:
    """Parse §2 核心球员 table."""
    players: list[dict[str, str]] = []
    in_table = False
    for line in section.split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            if in_table:
                break  # end of table
            continue
        if "---" in line:
            in_table = True
            continue
        if not in_table:
            continue
        parts = [_strip_bold(p.strip()) for p in line.split("|")[1:-1]]
        if len(parts) >= 6:
            players.append({
                "number": parts[0],
                "position": parts[1],
                "name": parts[2],
                "club": parts[3],
                "note": parts[4],
                "status": parts[5],
            })
    return players[:8]


def _parse_recent_results(section: str) -> str:
    """Parse §3 近12个月战绩 into a concise summary."""
    lines: list[str] = []
    in_table = False
    for line in section.split("\n"):
        line = line.strip()
        # Table rows
        if line.startswith("|"):
            if "---" in line:
                in_table = True
                continue
            if in_table:
                parts = [_strip_bold(p.strip()) for p in line.split("|")[1:-1]]
                if len(parts) >= 3:
                    lines.append(f"{parts[0]}：{parts[1]} {parts[2]}")
            continue
        # Reset table state
        if in_table and not line.startswith("|"):
            in_table = False
        # Key assessment line
        if "关键评估" in line:
            text = _strip_bold(line)
            text = re.sub(r"^[-*]\s*", "", text)
            if text:
                lines.append(text)
    return "；".join(lines[:6]) if lines else ""


def _parse_swot(section: str) -> dict[str, list[str]]:
    """Parse §9 优势/劣势/风险点."""
    result: dict[str, list[str]] = {"strengths": [], "weaknesses": [], "risks": []}
    current_key = ""
    for line in section.split("\n"):
        line = _strip_bold(line.strip())
        if line.startswith("优势"):
            current_key = "strengths"
            continue
        if line.startswith("劣势"):
            current_key = "weaknesses"
            continue
        if line.startswith("风险"):
            current_key = "risks"
            continue
        if line.startswith("- ") and current_key:
            item = line[2:].strip()
            if item and len(item) > 3:
                result[current_key].append(item)
    return result


def _parse_psychology(section: str) -> dict[str, str]:
    """Parse §8 心理与气候适应."""
    result: dict[str, str] = {"psychology": "", "climate": ""}
    psycho_parts: list[str] = []
    climate_parts: list[str] = []

    for line in section.split("\n"):
        line = line.strip()
        if not line.startswith("- "):
            continue
        content = _strip_bold(line[2:].strip())
        if any(w in content for w in ("气候", "°C", "温度", "湿热", "温暖", "高原")):
            climate_parts.append(content)
        elif any(w in content for w in ("心理", "魔咒", "压力", "包袱", "稳定", "首战", "历史")):
            psycho_parts.append(content)

    result["psychology"] = "；".join(psycho_parts[:3])
    result["climate"] = "；".join(climate_parts[:3])
    return result


def _parse_group_situation(section: str) -> dict[str, str]:
    """Parse §7 小组赛及对手难度 for key group dynamics."""
    result: dict[str, str] = {}
    # Extract 同组竞争态势
    for line in section.split("\n"):
        line = line.strip()
        if "同组竞争态势" in line or "首战" in line and "后果" in line:
            text = re.sub(r"^[-*]\s*\*?\*?", "", line)
            text = re.sub(r"\*?\*?[：:]?\s*", "", text)
            if text:
                result["groupDynamic"] = text
    return result


def _parse_int(value: str) -> int | None:
    """Extract the first integer from a string like '1（卫冕冠军 + 榜首）'."""
    if not value:
        return None
    match = re.search(r"(\d+)", _strip_bold(str(value)))
    return int(match.group(1)) if match else None


def _first(*values: Any) -> str:
    """Return the first non-empty string value."""
    for v in values:
        if v and str(v).strip():
            return str(v).strip()
    return ""


@lru_cache(maxsize=48)
def load_all_markdown_profiles() -> dict[str, dict[str, Any]]:
    """Load and cache all 48 markdown profiles, keyed by FIFA code."""
    result: dict[str, dict[str, Any]] = {}
    for code in CODE_TO_FILE:
        profile = load_markdown_profile(code)
        if profile:
            result[code] = profile
    return result


def get_team_profile_for_ai(team_code: str) -> dict[str, Any] | None:
    """Return a compact AI-ready profile dict for a given FIFA code.

    This is the main entry point for the prediction pipeline.
    Returns None if no markdown profile exists for this team.
    """
    profile = load_markdown_profile(team_code)
    if not profile:
        return None
    return {
        "code": profile["code"],
        "coach": profile["coach"],
        "captain": profile["captain"],
        "formation": profile["formation"],
        "fifaRank": profile["fifaRank"],
        "worldCupBest": profile["worldCupBest"],
        "lastWorldCup": profile["lastWorldCup"],
        "groupSituation": profile["groupSituation"],
        "firstMatchResult": profile["firstMatchResult"],
        "corePlayers": [
            {
                "name": p["name"],
                "position": p["position"],
                "club": p["club"],
                "note": p["note"],
                "status": p["status"],
            }
            for p in profile["corePlayers"][:6]
        ],
        "recentForm": profile["recentForm"],
        "qualificationPath": profile["qualificationPath"],
        "strengths": profile["strengths"][:4],
        "weaknesses": profile["weaknesses"][:4],
        "risks": profile["risks"][:3],
        "psychology": profile["psychology"],
        "climate": profile["climate"],
        "keyInjuries": profile["keyInjuries"],
    }
