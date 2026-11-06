from __future__ import annotations

import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx

import cache_store
from sports_sources import USER_AGENT, _get_json

try:  # fcntl is POSIX-only; warming still works (unlocked) where it is missing.
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]


SUPPORTED_SPORTS = ("nba", "mlb", "nhl")
SPORT_ENDPOINTS = {
    "nba": "basketball/nba",
    "mlb": "baseball/mlb",
    "nhl": "hockey/nhl",
}
ESPN_TEAMS_URL = "https://site.api.espn.com/apis/site/v2/sports/{endpoint}/teams"
ESPN_LOGO_BASE_URL = "https://a.espncdn.com/i/teamlogos"
LOGO_TIMEOUT = 8.0
LOGO_MAX_AGE = 31536000
LOGO_CACHE_CONTROL = f"public, max-age={LOGO_MAX_AGE}, immutable"
LOGO_DOWNLOAD_WORKERS = 8
ABBR_PATTERN = re.compile(r"^[A-Za-z0-9]{2,5}$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
WARM_LOCK_NAME = ".warm.lock"

_logo_locks: dict[str, threading.Lock] = {}
_logo_locks_guard = threading.Lock()
_warm_thread: threading.Thread | None = None
_warm_start_guard = threading.Lock()


class LogoFetchError(Exception):
    """Upstream logo could not be fetched (or returned a non-image payload)."""


# -------------------------------------------------------------------- Public API


def get_logo_file(sport: str, abbr: str) -> Path:
    """Return the on-disk logo, downloading it first if the cache is cold."""
    normalized_sport, normalized_abbr = validate_logo_request(sport, abbr)
    path = logo_path(normalized_sport, normalized_abbr)
    if _is_cached(path):
        return path
    with _logo_lock(normalized_sport, normalized_abbr):
        if _is_cached(path):
            return path
        _download_logo(normalized_sport, normalized_abbr, path, source_url(normalized_sport, normalized_abbr))
    return path


def validate_logo_request(sport: str, abbr: str) -> tuple[str, str]:
    normalized_sport = str(sport or "").strip().lower()
    if normalized_sport not in SUPPORTED_SPORTS:
        raise ValueError("sport must be one of: nba, mlb, nhl")
    candidate = str(abbr or "").strip()
    if candidate.lower().endswith(".png"):
        candidate = candidate[:-4]
    if not ABBR_PATTERN.match(candidate):
        raise ValueError("abbr must be 2-5 letters or digits")
    return normalized_sport, candidate.lower()


def source_url(sport: str, abbr: str) -> str:
    return f"{ESPN_LOGO_BASE_URL}/{sport}/500/{abbr.lower()}.png"


def cache_root() -> Path:
    return cache_store.CACHE_DIR / "logos"


def logo_path(sport: str, abbr: str) -> Path:
    return cache_root() / sport / f"{abbr.lower()}.png"


# ------------------------------------------------------------------- Warm-up


def start_warm_thread(sports: tuple[str, ...] | None = None) -> threading.Thread:
    """Start the daemon warm-up thread once per process."""
    global _warm_thread
    with _warm_start_guard:
        if _warm_thread is not None and _warm_thread.is_alive():
            return _warm_thread
        thread = threading.Thread(
            target=_run_warm,
            args=(sports,),
            name="logo-cache-warm",
            daemon=True,
        )
        _warm_thread = thread
        thread.start()
        return thread


def warm_logo_cache(sports: tuple[str, ...] | None = None) -> dict[str, Any]:
    """Download every missing team logo. Safe to call from several processes."""
    selected = tuple(sports or SUPPORTED_SPORTS)
    root = cache_root()
    root.mkdir(parents=True, exist_ok=True)
    lock_handle = _acquire_warm_lock(root)
    if lock_handle is None:
        return {"skipped": True, "total": 0, "ready": 0, "downloaded": 0, "existing": 0, "failed": 0, "elapsed": 0.0}

    started = time.monotonic()
    total = ready = downloaded = existing = failed = 0
    try:
        targets = _discover_logo_targets(selected)
        total = len(targets)
        missing: list[tuple[str, str, str]] = []
        for sport, abbr, url in targets:
            if _is_cached(logo_path(sport, abbr)):
                existing += 1
            else:
                missing.append((sport, abbr, url))
        if missing:
            with ThreadPoolExecutor(max_workers=min(LOGO_DOWNLOAD_WORKERS, len(missing))) as executor:
                futures = {
                    executor.submit(_warm_one, sport, abbr, url): (sport, abbr)
                    for sport, abbr, url in missing
                }
                for future in as_completed(futures):
                    if future.result():
                        downloaded += 1
                    else:
                        failed += 1
        ready = existing + downloaded
    finally:
        elapsed = time.monotonic() - started
        _release_warm_lock(lock_handle)

    print(
        f"[logo-cache] warmed {ready}/{total} in {elapsed:.1f}s ({downloaded} new, {failed} failed)",
        flush=True,
    )
    return {
        "skipped": False,
        "total": total,
        "ready": ready,
        "downloaded": downloaded,
        "existing": existing,
        "failed": failed,
        "elapsed": round(elapsed, 1),
    }


def _run_warm(sports: tuple[str, ...] | None) -> None:
    try:
        warm_logo_cache(sports)
    except Exception as exc:  # warming must never take the server down
        print(f"[logo-cache] warm thread failed: {exc}", flush=True)


def _discover_logo_targets(sports: tuple[str, ...]) -> list[tuple[str, str, str]]:
    targets: list[tuple[str, str, str]] = []
    with _http_client() as client:
        for sport in sports:
            if sport not in SPORT_ENDPOINTS:
                continue
            url = ESPN_TEAMS_URL.format(endpoint=SPORT_ENDPOINTS[sport])
            try:
                payload = _get_json(client, url)
            except Exception as exc:
                print(f"[logo-cache] warm: {sport} teams list failed: {exc}", flush=True)
                continue
            targets.extend(_targets_from_teams_payload(sport, payload))
    return targets


def _targets_from_teams_payload(sport: str, payload: dict[str, Any]) -> list[tuple[str, str, str]]:
    sports = payload.get("sports") or []
    leagues = (sports[0].get("leagues") or []) if sports else []
    entries = (leagues[0].get("teams") or []) if leagues else []
    targets: list[tuple[str, str, str]] = []
    for entry in entries:
        team = entry.get("team") or {}
        abbr = str(team.get("abbreviation") or "").strip()
        if not ABBR_PATTERN.match(abbr):
            continue
        logo_url = _team_logo_href(team)
        if not logo_url:
            logo_url = source_url(sport, abbr)
        targets.append((sport, abbr.lower(), logo_url))
    return targets


def _team_logo_href(team: dict[str, Any]) -> str | None:
    for logo in team.get("logos") or []:
        if isinstance(logo, dict) and logo.get("href"):
            return str(logo["href"])
    return None


def _warm_one(sport: str, abbr: str, url: str) -> bool:
    try:
        path = logo_path(sport, abbr)
        with _logo_lock(sport, abbr):
            if _is_cached(path):
                return True
            _download_logo(sport, abbr, path, url)
        return True
    except LogoFetchError as exc:
        print(f"[logo-cache] warm {sport}/{abbr} failed: {exc}", flush=True)
        return False
    except OSError as exc:
        print(f"[logo-cache] warm {sport}/{abbr} write failed: {exc}", flush=True)
        return False


def _acquire_warm_lock(root: Path) -> Any:
    lock_path = root / WARM_LOCK_NAME
    try:
        handle = open(lock_path, "w")
    except OSError as exc:
        print(f"[logo-cache] warm lock unavailable ({exc}); warming unlocked", flush=True)
        return _NO_LOCK
    if fcntl is None:
        return handle
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        print("[logo-cache] warm skipped (another process is warming)", flush=True)
        return None
    return handle


def _release_warm_lock(handle: Any) -> None:
    if handle is None or handle is _NO_LOCK:
        return
    try:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


_NO_LOCK = object()


# ----------------------------------------------------------------- Download


def _download_logo(sport: str, abbr: str, path: Path, url: str) -> None:
    content = _fetch_logo_bytes(url)
    if not content or not content.startswith(PNG_SIGNATURE):
        raise LogoFetchError(f"upstream returned a non-PNG payload for {sport}/{abbr}")
    _write_atomic(path, content)


def _fetch_logo_bytes(url: str) -> bytes:
    try:
        with _http_client() as client:
            response = client.get(url)
            response.raise_for_status()
            return response.content
    except httpx.HTTPError as exc:
        raise LogoFetchError(f"upstream logo request failed: {exc}") from exc


def _write_atomic(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def _is_cached(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _logo_lock(sport: str, abbr: str) -> threading.Lock:
    key = f"{sport}/{abbr}"
    with _logo_locks_guard:
        lock = _logo_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _logo_locks[key] = lock
        return lock


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=LOGO_TIMEOUT, headers={"User-Agent": USER_AGENT})
