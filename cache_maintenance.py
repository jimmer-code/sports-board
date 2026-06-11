from __future__ import annotations

import time
from pathlib import Path


CACHE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
CACHE_PRUNE_INTERVAL_SECONDS = 60 * 60
WC_CACHE_PREFIXES = {
    "odds_source": "wc_odds_source",
    "odds_snapshot": "wc_odds_snapshot",
    "profile": "wc_profile",
    "ai_analysis": "wc_ai_analysis",
}

_last_prune_at = 0.0


def prune_cache_dir(cache_dir: Path, *, now: float | None = None, force: bool = False) -> int:
    global _last_prune_at

    current = time.time() if now is None else now
    if not force and current - _last_prune_at < CACHE_PRUNE_INTERVAL_SECONDS:
        return 0

    _last_prune_at = current
    cutoff = current - CACHE_MAX_AGE_SECONDS
    deleted = 0

    try:
        files = list(cache_dir.iterdir())
    except FileNotFoundError:
        return 0
    except OSError:
        return 0

    for path in files:
        if not path.is_file():
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                deleted += 1
        except OSError:
            continue

    return deleted


def world_cup_cache_prefix(kind: str) -> str:
    return WC_CACHE_PREFIXES.get(kind, f"wc_{kind}")


def world_cup_cache_key(kind: str, *parts: object) -> str:
    safe_parts = [
        "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in str(part))
        for part in parts
        if part not in (None, "")
    ]
    return "_".join([world_cup_cache_prefix(kind), *safe_parts])
