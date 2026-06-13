from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from wc_database import json_dumps, transaction, upsert_source_record, upsert_squad_snapshot

PUBLIC_SQUAD_CACHE_TTL_SECONDS = 2 * 30 * 24 * 60 * 60
WIKIPEDIA_USER_AGENT = "SportsBoard/1.0 public squad sync (local personal dashboard)"

WIKIPEDIA_SQUAD_PAGES = {
    "Cabo Verde": "https://en.wikipedia.org/wiki/Cape_Verde_national_football_team",
    "DR Congo": "https://en.wikipedia.org/wiki/DR_Congo_national_football_team",
    "England": "https://en.wikipedia.org/wiki/England_national_football_team",
    "France": "https://en.wikipedia.org/wiki/France_national_football_team",
    "Panama": "https://en.wikipedia.org/wiki/Panama_national_football_team",
    "Portugal": "https://en.wikipedia.org/wiki/Portugal_national_football_team",
    "Saudi Arabia": "https://en.wikipedia.org/wiki/Saudi_Arabia_national_football_team",
    "Sweden": "https://en.wikipedia.org/wiki/Sweden_men%27s_national_football_team",
    "Tunisia": "https://en.wikipedia.org/wiki/Tunisia_national_football_team",
    "Uruguay": "https://en.wikipedia.org/wiki/Uruguay_national_football_team",
    "Uzbekistan": "https://en.wikipedia.org/wiki/Uzbekistan_national_football_team",
}


def sync_public_squad_references(conn, teams: list[dict[str, Any]], run_id: str | None = None) -> dict[str, Any]:
    """Fill missing squadReference snapshots from reviewed public squad pages."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=PUBLIC_SQUAD_CACHE_TTL_SECONDS)).isoformat()
    seen = inserted = updated = unchanged = 0
    errors: list[str] = []
    payload_hashes: list[str] = []

    for team in teams:
        team_id = str(team.get("id") or "")
        display_name = str(team.get("displayName") or "")
        source_url = WIKIPEDIA_SQUAD_PAGES.get(display_name)
        if not team_id or not source_url:
            continue
        seen += 1
        try:
            players = fetch_wikipedia_current_squad(source_url)
        except (requests.RequestException, ValueError) as exc:
            errors.append(f"{display_name}: {exc}")
            continue
        if not players:
            errors.append(f"{display_name}: no current squad table found")
            continue

        payload_hash = "sha256:" + hashlib.sha256(json_dumps(players).encode("utf-8")).hexdigest()
        payload_hashes.append(payload_hash)
        snapshot = {
            "id": f"wikipedia_squad_{team_id}",
            "team_id": team_id,
            "provider": "wikipedia",
            "provider_team_id": display_name,
            "provider_team_name": display_name,
            "players": players,
            "player_count": len(players),
            "fetched_at": fetched_at,
            "expires_at": expires_at,
            "freshness": "fresh",
            "confidence": "medium",
        }
        with transaction(conn):
            source_id = upsert_source_record(
                conn,
                provider="wikipedia",
                source=f"Wikipedia current squad: {display_name}",
                sync_run_id=run_id,
                source_url=source_url,
                retrieval_method="reviewed_public_page",
                sync_cadence="2_months",
                fetched_at=fetched_at,
                expires_at=expires_at,
                freshness="fresh",
                confidence="medium",
                raw_payload_hash=payload_hash,
                notes="Public current squad table used as squad/player-pool reference only; not projected or confirmed starting XI.",
            )
            before = conn.execute(
                "SELECT id FROM team_squad_snapshots WHERE id = ?",
                (snapshot["id"],),
            ).fetchone()
            upsert_squad_snapshot(conn, snapshot, source_id=source_id)
        if before:
            updated += 1
        else:
            inserted += 1

    return {
        "status": "success" if inserted or updated or unchanged else "partial_success",
        "seen": seen,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "payloadHash": _combine_hashes(payload_hashes),
        "errorMessage": "; ".join(errors[:10]) or None,
        "errors": errors[:10],
    }


def fetch_wikipedia_current_squad(url: str) -> list[dict[str, Any]]:
    response = requests.get(url, headers={"User-Agent": WIKIPEDIA_USER_AGENT}, timeout=20)
    response.raise_for_status()
    return parse_wikipedia_current_squad(response.text)


def parse_wikipedia_current_squad(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    anchor = soup.find(id="Current_squad") or soup.find(id="Current_squads")
    if not anchor:
        return []
    heading = anchor if anchor.name in {"h2", "h3", "h4"} else anchor.find_parent(["h2", "h3", "h4"])
    if not heading:
        return []
    container = heading.find_parent("div", class_=lambda classes: classes and "mw-heading" in classes) or heading
    table = _first_wikitable_after(container)
    if not table:
        return []
    return _players_from_wikitable(table)


def _first_wikitable_after(container) -> Any:
    node = container
    while node:
        node = node.find_next_sibling()
        if not node:
            return None
        classes = node.get("class") or []
        if node.name == "div" and any(str(item).startswith("mw-heading") for item in classes):
            return None
        if node.name == "table" and "wikitable" in classes:
            return node
    return None


def _players_from_wikitable(table) -> list[dict[str, Any]]:
    header_row = table.find("tr")
    if not header_row:
        return []
    headers = [_clean_cell(cell.get_text(" ", strip=True)) for cell in header_row.find_all(["th", "td"])]
    players: list[dict[str, Any]] = []
    for row in table.find_all("tr")[1:]:
        cells = [_clean_cell(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"])]
        if len(cells) != len(headers) or "Player" not in headers:
            continue
        item = dict(zip(headers, cells))
        name = _clean_player_name(item.get("Player"))
        if not name:
            continue
        players.append({
            "playerId": _public_player_id(name, item.get("Date of birth (age)")),
            "displayName": name,
            "position": _normalize_position(item.get("Pos.")),
            "number": _safe_int(item.get("No.")),
            "age": _age_from_birth_cell(item.get("Date of birth (age)")),
            "club": item.get("Club") or None,
        })
    return players[:30]


def _clean_cell(value: Any) -> str:
    return " ".join(str(value or "").replace("\xa0", " ").split())


def _clean_player_name(value: Any) -> str:
    text = _clean_cell(value)
    text = re.sub(r"\s*\([^)]*(?:captain|vice-captain|withdrew|injury|replaced)[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"\s*\[[^\]]+\]", "", text)
    return text.strip()


def _normalize_position(value: Any) -> str | None:
    text = _clean_cell(value).upper()
    match = re.search(r"\b(GK|DF|MF|FW)\b", text)
    if not match:
        return text or None
    return {
        "GK": "Goalkeeper",
        "DF": "Defender",
        "MF": "Midfielder",
        "FW": "Attacker",
    }[match.group(1)]


def _age_from_birth_cell(value: Any) -> int | None:
    match = re.search(r"age\s+(\d+)", _clean_cell(value), flags=re.I)
    return _safe_int(match.group(1)) if match else None


def _safe_int(value: Any) -> int | None:
    try:
        return int(str(value or "").strip())
    except (TypeError, ValueError):
        return None


def _public_player_id(name: str, birth_cell: Any) -> str:
    digest = hashlib.sha1(f"{name}|{_clean_cell(birth_cell)}".encode("utf-8")).hexdigest()[:12]
    return f"wiki:{digest}"


def _combine_hashes(hashes: list[str]) -> str | None:
    if not hashes:
        return None
    return "sha256:" + hashlib.sha256("|".join(sorted(hashes)).encode("utf-8")).hexdigest()
