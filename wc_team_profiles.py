from __future__ import annotations

from typing import Any


UNKNOWN_COVERAGE = {
    "identity": "unknown",
    "strength": "unknown",
    "availability": "unknown",
    "lineup": "unavailable",
    "tactics": "unknown",
}


def unavailable_profile_state(team_id: str | None = None) -> dict[str, Any]:
    return {
        "teamId": team_id,
        "coverage": dict(UNKNOWN_COVERAGE),
        "availability": {"status": "unknown", "items": []},
        "lineup": {"status": "unavailable", "items": []},
        "tactics": {"status": "unknown", "styleTags": [], "summary": None},
        "warnings": ["No compliant provider-backed profile data is available yet."],
    }


def normalize_provider_profile(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "teamId": payload.get("teamId"),
        "displayName": payload.get("displayName"),
        "coverage": payload.get("coverage") or dict(UNKNOWN_COVERAGE),
        "source": payload.get("source"),
    }
