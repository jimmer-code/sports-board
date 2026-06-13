from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from cache_maintenance import prune_cache_dir

CACHE_DIR = Path(__file__).resolve().parent / "cache"
ESPN_SUMMARY_CACHE_PREFIX = "wc_espn_summary"
ESPN_SUMMARY_CACHE_TTL_SECONDS = 24 * 60 * 60  # 1 day
ESPN_BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world"


def espn_summary_cache_key(event_id: str) -> str:
    safe_id = "".join(ch if ch.isalnum() else "_" for ch in str(event_id))
    return f"{ESPN_SUMMARY_CACHE_PREFIX}_{safe_id}.json"


def _read_cache(cache_key: str) -> dict[str, Any] | None:
    path = CACHE_DIR / cache_key
    try:
        if not path.is_file():
            return None
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except (OSError, json.JSONDecodeError):
        return None


def _write_cache(cache_key: str, data: dict[str, Any]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / cache_key
    tmp = path.with_suffix(".tmp")
    raw = json.dumps(data, ensure_ascii=False, indent=2)
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)
    prune_cache_dir(CACHE_DIR)


def _cache_age_seconds(cached: dict[str, Any]) -> float:
    fetched_at = cached.get("fetchedAt")
    if not fetched_at:
        return float("inf")
    try:
        dt = datetime.fromisoformat(fetched_at)
        return (datetime.now(timezone.utc) - dt).total_seconds()
    except (ValueError, TypeError):
        return float("inf")


def fetch_event_summary(
    event_id: str,
    *,
    ttl: int = ESPN_SUMMARY_CACHE_TTL_SECONDS,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Fetch ESPN event summary (rosters, formation, key events).

    Returns (summary_dict, source_info). summary_dict is None on failure.
    Results are cached to CACHE_DIR for the configured TTL.
    """
    cache_key = espn_summary_cache_key(event_id)
    cached = _read_cache(cache_key)

    if cached and _cache_age_seconds(cached) <= ttl:
        summary = cached.get("summary")
        if isinstance(summary, dict):
            return summary, {
                "source": "espn-summary-cache",
                "status": "ok",
                "message": "served cached ESPN event summary",
                "fetchedAt": cached.get("fetchedAt"),
            }
        # Cached error/empty
        return None, {
            "source": "espn-summary-cache",
            "status": cached.get("status", "empty"),
            "message": cached.get("message", "cached empty ESPN summary"),
            "fetchedAt": cached.get("fetchedAt"),
        }

    url = f"{ESPN_BASE_URL}/summary?event={event_id}"
    fetched_at = datetime.now(timezone.utc).isoformat()

    try:
        response = httpx.get(url, timeout=15.0)
        if response.status_code >= 400:
            error_data = {
                "summary": None,
                "status": "error",
                "message": f"ESPN returned HTTP {response.status_code} for event {event_id}",
                "fetchedAt": fetched_at,
            }
            _write_cache(cache_key, error_data)
            return None, {
                "source": "espn-summary",
                "status": "error",
                "message": error_data["message"],
                "fetchedAt": fetched_at,
            }

        payload = response.json()
        if not isinstance(payload, dict):
            error_data = {
                "summary": None,
                "status": "error",
                "message": "ESPN summary response was not a JSON object",
                "fetchedAt": fetched_at,
            }
            _write_cache(cache_key, error_data)
            return None, {
                "source": "espn-summary",
                "status": "error",
                "message": error_data["message"],
                "fetchedAt": fetched_at,
            }

        _write_cache(cache_key, {
            "summary": payload,
            "status": "ok",
            "message": "fetched ESPN event summary",
            "fetchedAt": fetched_at,
        })
        return payload, {
            "source": "espn-summary",
            "status": "ok",
            "message": "fetched ESPN event summary",
            "fetchedAt": fetched_at,
        }

    except (httpx.HTTPError, json.JSONDecodeError, OSError) as exc:
        # Try stale cache as fallback
        if cached and _cache_age_seconds(cached) <= ttl * 3:
            summary = cached.get("summary")
            if isinstance(summary, dict):
                return summary, {
                    "source": "espn-summary-cache",
                    "status": "stale",
                    "message": f"using stale ESPN summary cache after fetch error: {exc}",
                    "fetchedAt": cached.get("fetchedAt"),
                }
        error_data = {
            "summary": None,
            "status": "error",
            "message": f"ESPN summary fetch failed: {exc}",
            "fetchedAt": fetched_at,
        }
        _write_cache(cache_key, error_data)
        return None, {
            "source": "espn-summary",
            "status": "error",
            "message": error_data["message"],
            "fetchedAt": fetched_at,
        }


def normalize_lineups(
    summary: dict[str, Any],
    match_id: str,
    home_team_id: str,
    away_team_id: str,
    *,
    fetched_at: str | None = None,
) -> list[dict[str, Any]]:
    """Extract lineup snapshots from an ESPN summary payload.

    Returns a list of lineup dicts (one per team) ready for database upsert.
    Each dict has keys matching team_lineup_snapshots columns.
    """
    rosters = summary.get("rosters") or []
    if not isinstance(rosters, list):
        return []

    fetched_at = fetched_at or datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []

    for roster in rosters:
        if not isinstance(roster, dict):
            continue

        home_away = str(roster.get("homeAway") or "").lower()
        team_id = home_team_id if home_away == "home" else away_team_id
        if not team_id:
            continue

        formation = roster.get("formation")
        players = roster.get("roster") or []

        starters: list[dict[str, Any]] = []
        bench: list[dict[str, Any]] = []

        for player in players:
            if not isinstance(player, dict):
                continue
            athlete = player.get("athlete") or {}
            entry = {
                "playerId": str(athlete.get("id", "")),
                "displayName": str(athlete.get("displayName") or athlete.get("fullName") or ""),
                "jersey": str(player.get("jersey") or ""),
                "position": player.get("position", {}).get("displayName") if isinstance(player.get("position"), dict) else str(player.get("position") or ""),
                "isCaptain": False,  # ESPN doesn't clearly mark captains in roster
            }
            if player.get("starter"):
                starters.append(entry)
            else:
                bench.append(entry)

        has_lineup = len(starters) > 0 or len(bench) > 0
        lineup_type = "confirmed" if has_lineup else "unavailable"
        confidence = "high" if has_lineup and formation else ("low" if has_lineup else "unknown")

        # Use published_at from the summary if available
        published_at = None
        header = summary.get("header") or {}
        competitions = header.get("competitions") or []
        for comp in competitions:
            if isinstance(comp, dict) and comp.get("status", {}).get("type", {}).get("name") in (
                "STATUS_FINAL", "STATUS_IN_PROGRESS", "STATUS_HALFTIME",
            ):
                published_at = fetched_at
                break

        snapshot_id = f"lineup_{match_id}_{team_id}"
        results.append({
            "id": snapshot_id,
            "team_id": team_id,
            "match_id": match_id,
            "lineup_type": lineup_type,
            "formation": formation,
            "starters": starters,
            "bench": bench,
            "captain": None,
            "source_record_id": None,  # Set by caller
            "confidence": confidence,
            "published_at": published_at,
            "fetched_at": fetched_at,
        })

    return results


def normalize_tactics(
    summary: dict[str, Any],
    match_id: str,
    home_team_id: str,
    away_team_id: str,
) -> list[dict[str, Any]]:
    """Extract tactical profile updates from an ESPN summary payload.

    Returns a list of tactical dicts (one per team) ready for database upsert.
    """
    rosters = summary.get("rosters") or []
    if not isinstance(rosters, list):
        return []

    results: list[dict[str, Any]] = []

    for roster in rosters:
        if not isinstance(roster, dict):
            continue

        home_away = str(roster.get("homeAway") or "").lower()
        team_id = home_team_id if home_away == "home" else away_team_id
        if not team_id:
            continue

        formation = roster.get("formation")
        players = roster.get("roster") or []

        if not formation and not players:
            continue

        # Build style tags from formation and player positions
        style_tags: list[str] = []
        if formation:
            style_tags.append(f"formation:{formation}")
            # Derive basic style from formation structure
            parts = formation.split("-")
            if len(parts) >= 3:
                defenders = sum(int(p) for p in parts[:-2] if p.isdigit())
                if defenders >= 5:
                    style_tags.append("defensive")
                elif defenders <= 3:
                    style_tags.append("attacking")
                else:
                    style_tags.append("balanced")

        # Count positions for style hints
        positions: dict[str, int] = {}
        for player in players:
            if not isinstance(player, dict):
                continue
            pos = player.get("position", {}).get("name") if isinstance(player.get("position"), dict) else ""
            if pos:
                positions[pos] = positions.get(pos, 0) + 1

        # Build summary text
        summary_parts = []
        if formation:
            summary_parts.append(f"Formation: {formation}")
        starter_count = sum(1 for p in players if isinstance(p, dict) and p.get("starter"))
        if starter_count:
            summary_parts.append(f"{starter_count} starters identified")

        profile_id = f"tactics_{match_id}_{team_id}"
        results.append({
            "id": profile_id,
            "team_id": team_id,
            "match_id": match_id,
            "formation_tendency": formation,
            "style_tags": style_tags,
            "style_summary": "; ".join(summary_parts) if summary_parts else None,
            "source_record_id": None,  # Set by caller
            "coverage_status": "complete" if formation and starter_count >= 11 else "partial",
        })

    return results
