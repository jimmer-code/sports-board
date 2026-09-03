from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from cache_maintenance import prune_cache_dir

CACHE_DIR = Path(__file__).resolve().parent / "cache"


def cache_path(prefix: str, key: str, *, hash_key: bool = True) -> Path:
    if hash_key:
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
        return CACHE_DIR / f"{prefix}_{safe}_{digest}.json"
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
    return CACHE_DIR / f"{prefix}_{safe}.json"


def read(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write(path: Path, data: dict[str, Any], *, indent: int | None = None) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
    os.replace(tmp, path)
    prune_cache_dir(CACHE_DIR)


def age_seconds(payload: dict[str, Any]) -> float:
    created = payload.get("createdAt")
    if created is None:
        fetched = payload.get("fetchedAt")
        if fetched:
            from datetime import datetime, timezone
            try:
                dt = datetime.fromisoformat(fetched)
                return (datetime.now(timezone.utc) - dt).total_seconds()
            except (ValueError, TypeError):
                return float("inf")
        return float("inf")
    try:
        return time.time() - float(created)
    except (TypeError, ValueError):
        return float("inf")


def get(prefix: str, key: str, *, ttl: float | None = None, hash_key: bool = True) -> dict[str, Any] | None:
    path = cache_path(prefix, key, hash_key=hash_key)
    cached = read(path)
    if cached is None:
        return None
    if ttl is not None:
        elapsed = age_seconds(cached)
        if elapsed > ttl:
            return None
    return cached


def set(prefix: str, key: str, data: dict[str, Any], *, hash_key: bool = True, indent: int | None = None) -> Path:
    path = cache_path(prefix, key, hash_key=hash_key)
    payload = dict(data)
    if "createdAt" not in payload:
        payload["createdAt"] = time.time()
    write(path, payload, indent=indent)
    return path
