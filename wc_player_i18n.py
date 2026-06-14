"""Player name internationalization via Wikidata.

Resolve English/Latin player names to a Simplified Chinese display name.
Lookups are cached permanently in the player_name_i18n table — player
names don't change over time, and even "not found" is worth caching to
avoid retrying the same fruitless search.

The cache is provider-agnostic: the (provider, player_id) pair is the
key. Today we resolve FotMob names ("987654" → "梅西") but the same
mechanism will work for any future data source we bolt on.

Strategy per player:
  1. Try the DB cache — if we have a row (even with NULL zh_name), return it.
  2. Search Wikidata for the English name (wbsearchentities).
  3. Prefer a hit whose description contains "footballer" / "soccer".
  4. Fetch the Chinese label (zh / zh-cn / zh-hans) via wbgetentities.
  5. Run the result through zhconv to normalize traditional → simplified.
  6. Upsert the result (whether found or not) so we never repeat the work.

Callers fall back to the original English name when zh_name is None —
we do NOT run zhconv on the English side, since Chinese→English romanization
is lossy and worse than just keeping the source name.

Wikidata is rate-limit-light for unauthenticated requests; we still add a
short sleep between calls to be polite.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

import httpx

try:
    import zhconv  # type: ignore[import]
except ImportError:  # pragma: no cover
    zhconv = None  # gracefully degrade — we'll just return whatever Wikidata gave us

WIKIDATA_BASE = "https://www.wikidata.org/w/api.php"
WIKIDATA_HEADERS = {
    "User-Agent": "sports-board/0.1 (https://github.com/local; jimmy)",
    "Accept": "application/json",
}
WIKIDATA_TIMEOUT = 8.0
WIKIDATA_REQUEST_GAP = 0.15  # seconds between consecutive Wikidata hits
FOOTBALL_DESCRIPTION_KEYWORDS = ("footballer", "football", "soccer")
PREFERRED_LANG_ORDER = ("zh-cn", "zh-hans", "zh", "zh-sg", "zh-my", "zh-hk", "zh-tw")


# ── DB layer ──────────────────────────────────────────────────────────────


def get_cached_names(
    conn: sqlite3.Connection,
    provider: str,
    player_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """Return a {player_id: row_dict} map of cached i18n entries for one provider."""
    if not player_ids:
        return {}
    placeholders = ",".join("?" * len(player_ids))
    rows = conn.execute(
        f"SELECT player_id, english_name, zh_name, wikidata_qid, fetched_at "
        f"FROM player_name_i18n "
        f"WHERE provider = ? AND player_id IN ({placeholders})",
        [provider, *player_ids],
    ).fetchall()
    return {
        row["player_id"]: {
            "englishName": row["english_name"],
            "zhName": row["zh_name"],
            "wikidataQid": row["wikidata_qid"],
            "fetchedAt": row["fetched_at"],
        }
        for row in rows
    }


def upsert_player_name(
    conn: sqlite3.Connection,
    provider: str,
    player_id: str,
    english_name: str,
    zh_name: str | None,
    wikidata_qid: str | None,
) -> None:
    """Insert or replace one player name resolution.

    zh_name and wikidata_qid may be None — that's a 'we looked, nothing
    matched' record and is intentionally cached so we don't retry.
    """
    conn.execute(
        """
        INSERT INTO player_name_i18n(
            provider, player_id, english_name, zh_name, wikidata_qid, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(provider, player_id) DO UPDATE SET
            english_name = excluded.english_name,
            zh_name = excluded.zh_name,
            wikidata_qid = excluded.wikidata_qid,
            fetched_at = excluded.fetched_at
        """,
        (
            provider,
            player_id,
            english_name,
            zh_name,
            wikidata_qid,
            datetime.now(timezone.utc).isoformat(),
        ),
    )


# ── Wikidata client ───────────────────────────────────────────────────────


def _wikidata_search(client: httpx.Client, name: str) -> list[dict[str, Any]]:
    """Search Wikidata for entities matching an English name."""
    try:
        resp = client.get(
            WIKIDATA_BASE,
            params={
                "action": "wbsearchentities",
                "search": name,
                "language": "en",
                "format": "json",
                "type": "item",
                "limit": 5,
            },
            headers=WIKIDATA_HEADERS,
            timeout=WIKIDATA_TIMEOUT,
        )
        if resp.status_code != 200:
            return []
        return resp.json().get("search") or []
    except (httpx.HTTPError, ValueError):
        return []


def _wikidata_get_labels(client: httpx.Client, qids: list[str]) -> dict[str, dict[str, str]]:
    """Fetch Chinese-variant labels for one or more Wikidata QIDs.

    Returns {qid: {lang: label}}; missing entries omitted.
    """
    if not qids:
        return {}
    try:
        resp = client.get(
            WIKIDATA_BASE,
            params={
                "action": "wbgetentities",
                "ids": "|".join(qids),
                "languages": "|".join(PREFERRED_LANG_ORDER),
                "props": "labels",
                "format": "json",
            },
            headers=WIKIDATA_HEADERS,
            timeout=WIKIDATA_TIMEOUT,
        )
        if resp.status_code != 200:
            return {}
        entities = (resp.json().get("entities") or {})
    except (httpx.HTTPError, ValueError):
        return {}

    result: dict[str, dict[str, str]] = {}
    for qid, entity in entities.items():
        labels = entity.get("labels") or {}
        result[qid] = {
            lang: (info.get("value") or "")
            for lang, info in labels.items()
            if isinstance(info, dict)
        }
    return result


def _pick_best_hit(hits: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pick the most likely footballer match from a Wikidata search response."""
    if not hits:
        return None
    # Strong preference for description mentioning football/soccer.
    for h in hits:
        desc = (h.get("description") or "").lower()
        if any(kw in desc for kw in FOOTBALL_DESCRIPTION_KEYWORDS):
            return h
    # Fallback: first hit (search relevance order).
    return hits[0]


def _pick_best_label(labels: dict[str, str]) -> str | None:
    """Pick the Simplified-Chinese-leaning label from a multilingual set."""
    for lang in PREFERRED_LANG_ORDER:
        value = labels.get(lang)
        if value:
            return value
    return None


def _to_simplified(text: str | None) -> str | None:
    """Normalize Traditional Chinese → Simplified, if zhconv is available."""
    if not text:
        return None
    if zhconv is None:
        return text
    try:
        return zhconv.convert(text, "zh-cn")
    except (TypeError, ValueError):  # pragma: no cover — defensive
        return text


# ── Public API ────────────────────────────────────────────────────────────


def resolve_via_wikidata(english_name: str) -> tuple[str | None, str | None]:
    """Look one English name up on Wikidata. Returns (zh_name, qid).

    Returns (None, None) when the search yields nothing or no Chinese label
    is available. The caller is responsible for caching the result.
    """
    if not english_name or not english_name.strip():
        return None, None

    with httpx.Client() as client:
        hits = _wikidata_search(client, english_name.strip())
        time.sleep(WIKIDATA_REQUEST_GAP)
        pick = _pick_best_hit(hits)
        if not pick:
            return None, None
        qid = pick.get("id")
        if not qid:
            return None, None
        labels_by_qid = _wikidata_get_labels(client, [qid])
        time.sleep(WIKIDATA_REQUEST_GAP)
        labels = labels_by_qid.get(qid) or {}
        zh_raw = _pick_best_label(labels)
        zh_name = _to_simplified(zh_raw)
        return zh_name, qid


def batch_resolve_zh(
    conn: sqlite3.Connection,
    provider: str,
    players: list[tuple[str, str]],
) -> dict[str, str | None]:
    """Resolve Chinese names for many players, persisting new lookups.

    `players` is a list of (provider_player_id, english_name) tuples.
    Returns {player_id: zh_name_or_None}. Cached entries are returned
    immediately; missing ones are fetched from Wikidata sequentially
    (with a small inter-request sleep). The DB is updated in-place so
    subsequent calls are fast.
    """
    by_id: dict[str, str] = {}
    for pid, name in players:
        pid = str(pid) if pid is not None else ""
        if pid and name and pid not in by_id:
            by_id[pid] = name

    cached = get_cached_names(conn, provider, list(by_id.keys()))
    results: dict[str, str | None] = {}
    missing: list[tuple[str, str]] = []

    for pid, name in by_id.items():
        if pid in cached:
            results[pid] = cached[pid].get("zhName")
        else:
            missing.append((pid, name))

    if not missing:
        return results

    # Lazy fetch missing ones from Wikidata. Commit each resolved row right
    # away so SQLite does not keep a write transaction open while the next
    # network lookup is still running.
    with httpx.Client() as client:
        for pid, name in missing:
            zh_name: str | None = None
            qid: str | None = None

            hits = _wikidata_search(client, name.strip())
            time.sleep(WIKIDATA_REQUEST_GAP)
            pick = _pick_best_hit(hits)
            if pick and pick.get("id"):
                qid = pick["id"]
                labels_by_qid = _wikidata_get_labels(client, [qid])
                time.sleep(WIKIDATA_REQUEST_GAP)
                labels = labels_by_qid.get(qid) or {}
                zh_name = _to_simplified(_pick_best_label(labels))

            upsert_player_name(conn, provider, pid, name, zh_name, qid)
            conn.commit()
            results[pid] = zh_name
    return results
