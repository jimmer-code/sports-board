from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

from wc_database import (
    json_dumps,
    list_matches,
    list_teams,
    now_iso,
    transaction,
    upsert_lineup_snapshot,
    upsert_match_event_snapshot,
    upsert_match_provider_id,
    upsert_source_record,
    upsert_squad_snapshot,
    upsert_tactical_profile_for_match,
    upsert_team_provider_id,
)


FOTMOB_BASE_URL = "https://www.fotmob.com"
FOTMOB_LOCALE_PREFIX = "/en-GB"
FOTMOB_WORLD_CUP_PATH = "/en-GB/leagues/77/overview/world-cup"
FOTMOB_USER_AGENT = "SportsBoard/1.0 public page cache (local personal dashboard)"
FOTMOB_CACHE_TTL_SECONDS = 24 * 60 * 60
FOTMOB_MATCHDAY_REFRESH_TTL_SECONDS = 10 * 60
FOTMOB_PREMATCH_LINEUP_WINDOW_SECONDS = 60 * 60
FOTMOB_POSTMATCH_RECAP_WINDOW_SECONDS = 8 * 60 * 60


def sync_fotmob_public_cache(conn, run_id: str | None = None) -> dict[str, Any]:
    """Sync World Cup squads, lineups, and match recaps from FotMob public HTML."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=FOTMOB_CACHE_TTL_SECONDS)).isoformat()
    fixtures_props, index_source = fetch_fotmob_page_props(FOTMOB_WORLD_CUP_PATH)
    fixtures = normalize_world_cup_fixtures(fixtures_props)
    teams = list_teams(conn)
    matches = list_matches(conn)
    team_lookup = _team_lookup(teams)
    match_targets = _match_targets(fixtures, matches, team_lookup)
    fotmob_teams = _teams_from_fixtures(fixtures, team_lookup)

    seen = inserted = updated = unchanged = 0
    request_count = 1
    errors: list[str] = []
    payload_hashes = [index_source["payloadHash"]]

    with transaction(conn):
        upsert_source_record(
            conn,
            provider="fotmob",
            source="FotMob World Cup public page",
            sync_run_id=run_id,
            source_url=index_source["sourceUrl"],
            retrieval_method="public_html",
            sync_cadence="daily",
            fetched_at=fetched_at,
            expires_at=expires_at,
            freshness="fresh",
            confidence="medium",
            raw_payload_hash=index_source["payloadHash"],
            notes="Public FotMob HTML page discovery; no provider credentials and no API endpoint.",
        )
        for target in match_targets:
            upsert_match_provider_id(conn, target["matchId"], "fotmob", target["providerMatchId"])
        for target in fotmob_teams.values():
            upsert_team_provider_id(conn, target["teamId"], "fotmob", target["providerTeamId"])

    for target in fotmob_teams.values():
        seen += 1
        try:
            props, source = fetch_fotmob_page_props(_team_page_path(target["providerTeamId"], target["providerTeamName"]))
            request_count += 1
            payload_hashes.append(source["payloadHash"])
            snapshot = normalize_team_squad_snapshot(
                props,
                team_id=target["teamId"],
                provider_team_id=target["providerTeamId"],
                provider_team_name=target["providerTeamName"],
                fetched_at=fetched_at,
                expires_at=expires_at,
            )
            if not snapshot.get("players"):
                unchanged += 1
                continue
            with transaction(conn):
                source_id = upsert_source_record(
                    conn,
                    provider="fotmob",
                    source=f"FotMob public team page: {target['providerTeamName']}",
                    sync_run_id=run_id,
                    source_url=source["sourceUrl"],
                    retrieval_method="public_html",
                    sync_cadence="daily",
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    freshness="fresh",
                    confidence="medium",
                    raw_payload_hash=source["payloadHash"],
                    notes="Public team page squad/player pool with FotMob player image URLs.",
                )
                before = conn.execute(
                    "SELECT id FROM team_squad_snapshots WHERE id = ?",
                    (snapshot["id"],),
                ).fetchone()
                upsert_squad_snapshot(conn, snapshot, source_id=source_id)
            updated += 1 if before else 0
            inserted += 0 if before else 1
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{target['providerTeamName']}: {exc}")

    for target in match_targets:
        seen += 1
        try:
            props, source = fetch_fotmob_page_props(target["pageUrl"])
            request_count += 1
            payload_hashes.append(source["payloadHash"])
            lineups = normalize_match_lineups(props, target, fetched_at=fetched_at)
            tactics = normalize_match_tactics(props, target)
            recap = normalize_match_recap_snapshot(props, target, fetched_at=fetched_at)
            with transaction(conn):
                source_id = upsert_source_record(
                    conn,
                    provider="fotmob",
                    source=f"FotMob public match page: {target['homeName']} vs {target['awayName']}",
                    sync_run_id=run_id,
                    source_url=source["sourceUrl"],
                    retrieval_method="public_html",
                    sync_cadence="matchday",
                    fetched_at=fetched_at,
                    expires_at=expires_at,
                    freshness="fresh",
                    confidence="medium",
                    raw_payload_hash=source["payloadHash"],
                    notes="Public match page lineups, player ratings, timeline, goals, cards, substitutions, and top players.",
                )
                before = conn.execute(
                    "SELECT id FROM match_event_snapshots WHERE id = ?",
                    (recap["id"],),
                ).fetchone()
                for lineup in lineups:
                    upsert_lineup_snapshot(conn, lineup, source_id=source_id)
                for profile in tactics:
                    upsert_tactical_profile_for_match(conn, profile, source_id=source_id)
                upsert_match_event_snapshot(conn, recap, source_id=source_id)
            updated += 1 if before else 0
            inserted += 0 if before else 1
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{target['homeName']} vs {target['awayName']}: {exc}")

    return {
        "status": "success" if inserted or updated else "partial_success",
        "seen": seen,
        "inserted": inserted,
        "updated": updated,
        "unchanged": unchanged,
        "requestCount": request_count,
        "payloadHash": _combine_hashes(payload_hashes),
        "errorCode": "provider_partial" if errors and (inserted or updated) else ("provider_error" if errors else None),
        "errorMessage": "; ".join(errors[:10]) or None,
        "errors": errors[:10],
    }


def maybe_sync_fotmob_matchday_cache(
    conn,
    match_id: str,
    *,
    force: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Refresh one match page near kickoff so announced XIs reach predictions."""
    row = conn.execute(
        "SELECT id, start_time_utc, status FROM world_cup_matches WHERE id = ?",
        (match_id,),
    ).fetchone()
    if not row:
        return {"status": "skipped", "reason": "match_not_found", "matchId": match_id}
    now = now or datetime.now(timezone.utc)
    if not force and not _in_matchday_refresh_window(row, now):
        return {"status": "skipped", "reason": "outside_matchday_window", "matchId": match_id}
    if not force and not _matchday_cache_is_stale(conn, match_id, now):
        return {"status": "skipped", "reason": "cache_fresh", "matchId": match_id}
    try:
        return sync_fotmob_match_cache(conn, match_id)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        return {
            "status": "failed",
            "matchId": match_id,
            "errorCode": "provider_error",
            "errorMessage": str(exc),
        }


def sync_fotmob_match_cache(conn, match_id: str, run_id: str | None = None) -> dict[str, Any]:
    """Sync one FotMob public match page without fetching every squad/team page."""
    fetched_at = datetime.now(timezone.utc).isoformat()
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=FOTMOB_CACHE_TTL_SECONDS)).isoformat()
    fixtures_props, index_source = fetch_fotmob_page_props(FOTMOB_WORLD_CUP_PATH)
    fixtures = normalize_world_cup_fixtures(fixtures_props)
    matches = list_matches(conn)
    teams = list_teams(conn)
    target = next(
        (item for item in _match_targets(fixtures, matches, _team_lookup(teams)) if item["matchId"] == match_id),
        None,
    )
    if not target:
        return {
            "status": "partial_success",
            "matchId": match_id,
            "seen": 0,
            "inserted": 0,
            "updated": 0,
            "unchanged": 0,
            "requestCount": 1,
            "payloadHash": index_source["payloadHash"],
            "errorCode": "match_not_found",
            "errorMessage": "FotMob public World Cup page did not include this match yet.",
        }

    props, source = fetch_fotmob_page_props(target["pageUrl"])
    lineups = normalize_match_lineups(props, target, fetched_at=fetched_at)
    tactics = normalize_match_tactics(props, target)
    recap = normalize_match_recap_snapshot(props, target, fetched_at=fetched_at)
    payload_hash = _combine_hashes([index_source["payloadHash"], source["payloadHash"]])

    with transaction(conn):
        upsert_source_record(
            conn,
            provider="fotmob",
            source="FotMob World Cup public page",
            sync_run_id=run_id,
            source_url=index_source["sourceUrl"],
            retrieval_method="public_html",
            sync_cadence="daily",
            fetched_at=fetched_at,
            expires_at=expires_at,
            freshness="fresh",
            confidence="medium",
            raw_payload_hash=index_source["payloadHash"],
            notes="Public FotMob HTML page discovery; no provider credentials and no API endpoint.",
        )
        upsert_match_provider_id(conn, target["matchId"], "fotmob", target["providerMatchId"])
        source_id = upsert_source_record(
            conn,
            provider="fotmob",
            source=f"FotMob public match page: {target['homeName']} vs {target['awayName']}",
            sync_run_id=run_id,
            source_url=source["sourceUrl"],
            retrieval_method="public_html",
            sync_cadence="matchday",
            fetched_at=fetched_at,
            expires_at=expires_at,
            freshness="fresh",
            confidence="medium",
            raw_payload_hash=source["payloadHash"],
            notes="Public match page lineups, player ratings, timeline, goals, cards, substitutions, and top players.",
        )
        before_recap = conn.execute(
            "SELECT id FROM match_event_snapshots WHERE id = ?",
            (recap["id"],),
        ).fetchone()
        for lineup in lineups:
            upsert_lineup_snapshot(conn, lineup, source_id=source_id)
        for profile in tactics:
            upsert_tactical_profile_for_match(conn, profile, source_id=source_id)
        upsert_match_event_snapshot(conn, recap, source_id=source_id)

    return {
        "status": "success",
        "matchId": match_id,
        "seen": 1,
        "inserted": 0 if before_recap else 1,
        "updated": 1 if before_recap else 0,
        "unchanged": 0,
        "requestCount": 2,
        "payloadHash": payload_hash,
        "lineups": len(lineups),
        "events": len(recap.get("events") or []),
    }


def fetch_fotmob_page_props(path_or_url: str) -> tuple[dict[str, Any], dict[str, Any]]:
    url = _fotmob_public_url(path_or_url)
    response = requests.get(url, headers={"User-Agent": FOTMOB_USER_AGENT}, timeout=20)
    response.raise_for_status()
    page_props = extract_next_page_props(response.text)
    payload_hash = "sha256:" + hashlib.sha256(json_dumps(page_props).encode("utf-8")).hexdigest()
    return page_props, {
        "sourceUrl": url,
        "payloadHash": payload_hash,
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
    }


def extract_next_page_props(html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    script = soup.find("script", id="__NEXT_DATA__")
    if not script or not script.string:
        raise ValueError("FotMob page did not contain __NEXT_DATA__")
    data = json.loads(script.string)
    page_props = ((data.get("props") or {}).get("pageProps") or {})
    if not isinstance(page_props, dict):
        raise ValueError("FotMob __NEXT_DATA__ pageProps was not an object")
    return page_props


def normalize_world_cup_fixtures(page_props: dict[str, Any]) -> list[dict[str, Any]]:
    fixtures = ((page_props.get("fixtures") or {}).get("allMatches") or [])
    if not isinstance(fixtures, list):
        fixtures = []
    normalized: list[dict[str, Any]] = []
    for item in fixtures:
        if not isinstance(item, dict):
            continue
        home = item.get("home") or {}
        away = item.get("away") or {}
        provider_match_id = _string(item.get("id"))
        if not provider_match_id or not home or not away:
            continue
        normalized.append({
            "providerMatchId": provider_match_id,
            "pageUrl": _fotmob_public_url(str(item.get("pageUrl") or f"/match/{provider_match_id}")),
            "group": _string(item.get("group")),
            "round": _string(item.get("round")),
            "startTime": ((item.get("status") or {}).get("utcTime") if isinstance(item.get("status"), dict) else None),
            "score": ((item.get("status") or {}).get("scoreStr") if isinstance(item.get("status"), dict) else None),
            "home": {
                "providerTeamId": _string(home.get("id")),
                "name": _string(home.get("name") or home.get("shortName")),
            },
            "away": {
                "providerTeamId": _string(away.get("id")),
                "name": _string(away.get("name") or away.get("shortName")),
            },
        })
    return normalized


def normalize_team_squad_snapshot(
    page_props: dict[str, Any],
    *,
    team_id: str,
    provider_team_id: str,
    provider_team_name: str,
    fetched_at: str,
    expires_at: str,
) -> dict[str, Any]:
    team_data = _team_data(page_props, provider_team_id)
    squad_groups = ((team_data.get("squad") or {}).get("squad") or (team_data.get("overview") or {}).get("squad") or [])
    players: list[dict[str, Any]] = []
    for group in squad_groups:
        if not isinstance(group, dict):
            continue
        title = str(group.get("title") or "").casefold()
        if title == "coach":
            continue
        for member in group.get("members") or []:
            if not isinstance(member, dict) or not member.get("id") or not member.get("name"):
                continue
            provider_player_id = str(member["id"])
            players.append({
                "playerId": provider_player_id,
                "displayName": str(member.get("name")),
                "position": _position_from_member(member, title),
                "number": _safe_int(member.get("shirtNumber")),
                "age": _safe_int(member.get("age")),
                "club": _string(member.get("cname")),
                "photo": _player_image_url(provider_player_id),
                "providerUrl": _player_page_url(provider_player_id, str(member.get("name"))),
                "height": _safe_int(member.get("height")),
                "rating": _safe_float(member.get("rating")),
            })
    return {
        "id": f"fotmob_squad_{team_id}",
        "team_id": team_id,
        "provider": "fotmob",
        "provider_team_id": provider_team_id,
        "provider_team_name": provider_team_name,
        "players": players[:30],
        "player_count": len(players[:30]),
        "fetched_at": fetched_at,
        "expires_at": expires_at,
        "freshness": "fresh",
        "confidence": "medium",
    }


def normalize_match_lineups(
    page_props: dict[str, Any],
    target: dict[str, Any],
    *,
    fetched_at: str,
) -> list[dict[str, Any]]:
    lineup = ((page_props.get("content") or {}).get("lineup") or {})
    if not isinstance(lineup, dict):
        return []
    general = page_props.get("general") or {}
    started = bool(general.get("started") or general.get("finished"))
    page_lineup_type = (_string(lineup.get("lineupType")) or "").casefold()
    lineup_source = _string(lineup.get("source"))
    results: list[dict[str, Any]] = []
    for fotmob_key, side in (("homeTeam", "home"), ("awayTeam", "away")):
        team = lineup.get(fotmob_key) or {}
        team_id = target.get(f"{side}TeamId")
        if not isinstance(team, dict) or not team_id:
            continue
        starters = [_lineup_player(player) for player in team.get("starters") or [] if isinstance(player, dict)]
        bench = [_lineup_player(player) for player in team.get("subs") or [] if isinstance(player, dict)]
        starters = [player for player in starters if player.get("displayName")]
        bench = [player for player in bench if player.get("displayName")]
        has_players = bool(starters or bench)
        has_full_starting_xi = len(starters) >= 11
        confirmed_before_kickoff = (
            has_full_starting_xi
            and bool(lineup_source)
            and page_lineup_type in {"standard", "confirmed", "actual", "official"}
        )
        lineup_type = "confirmed" if has_players and (started or confirmed_before_kickoff) else ("projected" if has_players else "unavailable")
        captain = next((player.get("displayName") for player in starters if player.get("isCaptain")), None)
        results.append({
            "id": f"fotmob_lineup_{target['matchId']}_{team_id}",
            "team_id": team_id,
            "match_id": target["matchId"],
            "lineup_type": lineup_type,
            "formation": _string(team.get("formation")),
            "starters": starters,
            "bench": bench,
            "captain": captain,
            "confidence": "high" if lineup_type == "confirmed" else ("medium" if lineup_type == "projected" else "unknown"),
            "published_at": fetched_at if has_players else None,
            "fetched_at": fetched_at,
        })
    return results


def normalize_match_tactics(page_props: dict[str, Any], target: dict[str, Any]) -> list[dict[str, Any]]:
    lineup = ((page_props.get("content") or {}).get("lineup") or {})
    if not isinstance(lineup, dict):
        return []
    results: list[dict[str, Any]] = []
    for fotmob_key, side in (("homeTeam", "home"), ("awayTeam", "away")):
        team = lineup.get(fotmob_key) or {}
        team_id = target.get(f"{side}TeamId")
        if not isinstance(team, dict) or not team_id:
            continue
        formation = _string(team.get("formation"))
        results.append({
            "id": f"fotmob_tactics_{target['matchId']}_{team_id}",
            "team_id": team_id,
            "match_id": target["matchId"],
            "formation_tendency": formation,
            "style_tags": [formation] if formation else [],
            "style_summary": f"FotMob listed formation: {formation}" if formation else None,
            "coverage_status": "partial" if formation else "unknown",
        })
    return results


def normalize_match_recap_snapshot(
    page_props: dict[str, Any],
    target: dict[str, Any],
    *,
    fetched_at: str,
) -> dict[str, Any]:
    match_facts = ((page_props.get("content") or {}).get("matchFacts") or {})
    events_payload = ((match_facts.get("events") or {}).get("events") or [])
    events = [
        _match_event(event, target)
        for event in events_payload
        if isinstance(event, dict)
    ]
    return {
        "id": f"fotmob_match_events_{target['matchId']}",
        "match_id": target["matchId"],
        "provider": "fotmob",
        "provider_match_id": target["providerMatchId"],
        "events": events,
        "top_players": _top_players(match_facts.get("topPlayers") or {}),
        "player_stats": _player_stats((page_props.get("content") or {}).get("playerStats") or {}),
        "metadata": _match_metadata(page_props, target),
        "fetched_at": fetched_at,
        "freshness": "fresh",
        "confidence": "medium",
    }


def _match_event(event: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    is_home = event.get("isHome")
    side = "home" if is_home is True else ("away" if is_home is False else "neutral")
    shot = event.get("shotmapEvent") if isinstance(event.get("shotmapEvent"), dict) else {}
    return {
        "eventId": _string(event.get("eventId") or event.get("reactKey")),
        "type": _string(event.get("type")),
        "minute": _safe_int(event.get("time")),
        "addedTime": _safe_int(event.get("overloadTime")),
        "timeLabel": _time_label(event),
        "side": side,
        "teamId": target.get(f"{side}TeamId") if side in {"home", "away"} else None,
        "player": _event_player(event),
        "assist": _event_assist(event),
        "substitution": _event_substitution(event),
        "card": _string(event.get("card")),
        "scoreBefore": {
            "home": _safe_int(event.get("homeScore")),
            "away": _safe_int(event.get("awayScore")),
        },
        "scoreAfter": _score_after(event.get("newScore")),
        "detail": _event_detail(event),
        "shot": _shot_detail(shot),
    }


def _event_player(event: dict[str, Any]) -> dict[str, Any] | None:
    player = event.get("player") if isinstance(event.get("player"), dict) else {}
    player_id = event.get("playerId") or player.get("id")
    name = event.get("fullName") or event.get("nameStr") or player.get("name")
    if not player_id and not name:
        return None
    player_id_text = _string(player_id)
    return {
        "playerId": player_id_text,
        "displayName": _string(name),
        "photo": _player_image_url(player_id_text) if player_id_text else None,
        "providerUrl": _absolute_player_url(player.get("profileUrl") or event.get("profileUrl")),
    }


def _event_assist(event: dict[str, Any]) -> dict[str, Any] | None:
    assist_id = _string(event.get("assistPlayerId"))
    assist_name = _string(event.get("assistInput"))
    if not assist_id and not assist_name:
        return None
    return {
        "playerId": assist_id,
        "displayName": assist_name,
        "photo": _player_image_url(assist_id) if assist_id else None,
        "providerUrl": _absolute_player_url(event.get("assistProfileUrl")),
    }


def _event_substitution(event: dict[str, Any]) -> dict[str, Any] | None:
    swap = event.get("swap")
    if not isinstance(swap, list) or len(swap) < 2:
        return None
    player_in = swap[0] if isinstance(swap[0], dict) else {}
    player_out = swap[1] if isinstance(swap[1], dict) else {}
    return {
        "in": _swap_player(player_in),
        "out": _swap_player(player_out),
        "injuredPlayerOut": bool(event.get("injuredPlayerOut")),
    }


def _swap_player(player: dict[str, Any]) -> dict[str, Any]:
    player_id = _string(player.get("id"))
    return {
        "playerId": player_id,
        "displayName": _string(player.get("name")),
        "photo": _player_image_url(player_id) if player_id else None,
        "providerUrl": _absolute_player_url(player.get("profileUrl")),
    }


def _event_detail(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "goalDescription": _string(event.get("goalDescription")),
        "cardDescription": _string(event.get("cardDescription")),
        "minutesAdded": _safe_int(event.get("minutesAddedInput")),
        "half": _string(event.get("halfStrShort")),
        "ownGoal": bool(event.get("ownGoal")) if event.get("ownGoal") is not None else None,
    }


def _shot_detail(shot: dict[str, Any]) -> dict[str, Any] | None:
    if not shot:
        return None
    return {
        "x": _safe_float(shot.get("x")),
        "y": _safe_float(shot.get("y")),
        "expectedGoals": _safe_float(shot.get("expectedGoals")),
        "expectedGoalsOnTarget": _safe_float(shot.get("expectedGoalsOnTarget")),
        "shotType": _string(shot.get("shotType")),
        "situation": _string(shot.get("situation")),
        "period": _string(shot.get("period")),
        "isOwnGoal": bool(shot.get("isOwnGoal")) if shot.get("isOwnGoal") is not None else None,
        "isFromInsideBox": bool(shot.get("isFromInsideBox")) if shot.get("isFromInsideBox") is not None else None,
    }


def _top_players(top_players: dict[str, Any]) -> dict[str, Any]:
    return {
        "home": [_top_player(player) for player in top_players.get("homeTopPlayers") or [] if isinstance(player, dict)],
        "away": [_top_player(player) for player in top_players.get("awayTopPlayers") or [] if isinstance(player, dict)],
    }


def _top_player(player: dict[str, Any]) -> dict[str, Any]:
    name = player.get("name") if isinstance(player.get("name"), dict) else {}
    player_id = _string(player.get("playerId"))
    return {
        "playerId": player_id,
        "displayName": _string(name.get("fullName") or player.get("name")),
        "rating": _safe_float(player.get("playerRating")),
        "ratingRounded": _string(player.get("playerRatingRounded")),
        "position": _string((player.get("positionLabel") or {}).get("label") if isinstance(player.get("positionLabel"), dict) else None),
        "teamId": _string(player.get("teamId")),
        "manOfTheMatch": bool(player.get("manOfTheMatch")),
        "photo": _player_image_url(player_id) if player_id else None,
    }


def _player_stats(player_stats: dict[str, Any]) -> dict[str, Any]:
    compact: dict[str, Any] = {}
    for player_id, payload in player_stats.items():
        if not isinstance(payload, dict):
            continue
        compact[str(player_id)] = {
            "playerId": str(player_id),
            "rating": _safe_float(payload.get("rating") or payload.get("playerRating")),
            "shotCount": len(payload.get("shotmap") or []) if isinstance(payload.get("shotmap"), list) else 0,
            "photo": _player_image_url(str(player_id)),
        }
    return compact


def _match_metadata(page_props: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    general = page_props.get("general") or {}
    header = page_props.get("header") or {}
    return {
        "providerMatchId": target["providerMatchId"],
        "home": {"teamId": target.get("homeTeamId"), "name": target.get("homeName")},
        "away": {"teamId": target.get("awayTeamId"), "name": target.get("awayName")},
        "leagueName": _string(general.get("leagueName")),
        "coverageLevel": _string(general.get("coverageLevel")),
        "matchTimeUTC": _string(general.get("matchTimeUTCDate") or general.get("matchTimeUTC")),
        "started": bool(general.get("started")),
        "finished": bool(general.get("finished")),
        "score": [
            {"name": team.get("name"), "score": team.get("score")}
            for team in header.get("teams") or []
            if isinstance(team, dict)
        ],
    }


def _lineup_player(player: dict[str, Any]) -> dict[str, Any]:
    player_id = _string(player.get("id"))
    performance = player.get("performance") if isinstance(player.get("performance"), dict) else {}
    return {
        "playerId": player_id,
        "displayName": _string(player.get("name")),
        "jersey": _string(player.get("shirtNumber")),
        "number": _safe_int(player.get("shirtNumber")),
        "position": _string(player.get("positionIdsDesc")),
        "isCaptain": bool(player.get("isCaptain")),
        "age": _safe_int(player.get("age")),
        "club": _string(player.get("primaryTeamName")),
        "country": _string(player.get("countryName")),
        "photo": _player_image_url(player_id) if player_id else None,
        "providerUrl": _player_page_url(player_id, _string(player.get("name"))) if player_id else None,
        "rating": _safe_float(performance.get("rating")),
        "layout": {
            "horizontal": player.get("horizontalLayout") if isinstance(player.get("horizontalLayout"), dict) else None,
            "vertical": player.get("verticalLayout") if isinstance(player.get("verticalLayout"), dict) else None,
        },
        "events": performance.get("events") if isinstance(performance.get("events"), list) else [],
    }


def _match_targets(
    fixtures: list[dict[str, Any]],
    matches: list[dict[str, Any]],
    team_lookup: dict[str, str],
) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    for fixture in fixtures:
        home = fixture.get("home") or {}
        away = fixture.get("away") or {}
        home_team_id = team_lookup.get(_canonical_team_key(home.get("name")))
        away_team_id = team_lookup.get(_canonical_team_key(away.get("name")))
        match = _find_match(fixture, matches, home_team_id, away_team_id)
        if not match:
            continue
        targets.append({
            "matchId": match["id"],
            "providerMatchId": fixture["providerMatchId"],
            "pageUrl": fixture["pageUrl"],
            "homeTeamId": home_team_id,
            "awayTeamId": away_team_id,
            "homeName": home.get("name"),
            "awayName": away.get("name"),
            "homeProviderTeamId": home.get("providerTeamId"),
            "awayProviderTeamId": away.get("providerTeamId"),
        })
    return targets


def _in_matchday_refresh_window(row: Any, now: datetime) -> bool:
    start = _parse_datetime(row["start_time_utc"])
    if not start:
        return False
    status = _string(row["status"]).casefold()
    seconds_to_kickoff = (start - now.astimezone(timezone.utc)).total_seconds()
    if status in {"live", "in", "in_progress", "halftime", "half_time"}:
        return True
    return (
        -FOTMOB_POSTMATCH_RECAP_WINDOW_SECONDS
        <= seconds_to_kickoff
        <= FOTMOB_PREMATCH_LINEUP_WINDOW_SECONDS
    )


def _matchday_cache_is_stale(conn, match_id: str, now: datetime) -> bool:
    row = conn.execute(
        """
        SELECT MAX(fetched_at) AS fetched_at
        FROM (
            SELECT fetched_at FROM team_lineup_snapshots WHERE match_id = ?
            UNION ALL
            SELECT fetched_at FROM match_event_snapshots WHERE match_id = ?
        )
        """,
        (match_id, match_id),
    ).fetchone()
    latest = _parse_datetime(row["fetched_at"]) if row and row["fetched_at"] else None
    if not latest:
        return True
    age = (now.astimezone(timezone.utc) - latest).total_seconds()
    return age >= FOTMOB_MATCHDAY_REFRESH_TTL_SECONDS


def _teams_from_fixtures(fixtures: list[dict[str, Any]], team_lookup: dict[str, str]) -> dict[str, dict[str, str]]:
    teams: dict[str, dict[str, str]] = {}
    for fixture in fixtures:
        for side in ("home", "away"):
            team = fixture.get(side) or {}
            team_id = team_lookup.get(_canonical_team_key(team.get("name")))
            provider_team_id = _string(team.get("providerTeamId"))
            if not team_id or not provider_team_id:
                continue
            teams[team_id] = {
                "teamId": team_id,
                "providerTeamId": provider_team_id,
                "providerTeamName": _string(team.get("name")) or team_id,
            }
    return teams


def _find_match(
    fixture: dict[str, Any],
    matches: list[dict[str, Any]],
    home_team_id: str | None,
    away_team_id: str | None,
) -> dict[str, Any] | None:
    fixture_start = _parse_datetime(fixture.get("startTime"))
    for match in matches:
        home = match.get("homeTeam") or {}
        away = match.get("awayTeam") or {}
        if home_team_id and home.get("id") != home_team_id:
            continue
        if away_team_id and away.get("id") != away_team_id:
            continue
        if fixture_start:
            match_start = _parse_datetime(match.get("startTime"))
            if match_start and abs((match_start - fixture_start).total_seconds()) > 3 * 60 * 60:
                continue
        return match
    return None


def _team_lookup(teams: list[dict[str, Any]]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for team in teams:
        team_id = str(team.get("id") or "")
        if not team_id:
            continue
        values = [
            team.get("displayName"),
            team.get("shortName"),
            team.get("countryCode"),
            *(team.get("aliases") or []),
        ]
        for value in values:
            key = _canonical_team_key(value)
            if key:
                lookup[key] = team_id
    return lookup


def _team_data(page_props: dict[str, Any], provider_team_id: str) -> dict[str, Any]:
    fallback = page_props.get("fallback") or {}
    if isinstance(fallback, dict):
        exact = fallback.get(f"team-{provider_team_id}")
        if isinstance(exact, dict):
            return exact
        for key, value in fallback.items():
            if str(key).startswith("team-") and isinstance(value, dict):
                return value
    raise ValueError(f"FotMob team page did not include team-{provider_team_id} data")


def _fotmob_public_url(path_or_url: str) -> str:
    raw = str(path_or_url or "").strip()
    if not raw:
        raise ValueError("missing FotMob URL")
    if raw.startswith("http://") or raw.startswith("https://"):
        url = raw
    else:
        path = raw
        if path.startswith("/matches/") or path.startswith("/teams/") or path.startswith("/players/") or path.startswith("/leagues/"):
            path = FOTMOB_LOCALE_PREFIX + path
        url = urljoin(FOTMOB_BASE_URL, path)
    parsed = urlparse(url)
    path = parsed.path or "/"
    if parsed.netloc != "www.fotmob.com":
        raise ValueError(f"unexpected FotMob host: {parsed.netloc}")
    if "/api/" in path:
        raise ValueError("FotMob public sync only accepts HTML page URLs")
    return urlunparse(("https", parsed.netloc, path, "", parsed.query, ""))


def _team_page_path(provider_team_id: str, name: str) -> str:
    return f"/teams/{provider_team_id}/overview/{_slug(name)}"


def _player_page_url(player_id: str, name: str) -> str:
    return _fotmob_public_url(f"/players/{player_id}/{_slug(name)}")


def _absolute_player_url(path: Any) -> str | None:
    if not path:
        return None
    return _fotmob_public_url(str(path))


def _player_image_url(player_id: str) -> str:
    return f"https://images.fotmob.com/image_resources/playerimages/{player_id}.png"


def _position_from_member(member: dict[str, Any], group_title: str) -> str | None:
    role = member.get("role") if isinstance(member.get("role"), dict) else {}
    fallback = _string(role.get("fallback"))
    if fallback:
        return fallback
    return {
        "keepers": "Keeper",
        "goalkeepers": "Keeper",
        "defenders": "Defender",
        "midfielders": "Midfielder",
        "attackers": "Attacker",
        "forwards": "Attacker",
    }.get(group_title, _string(member.get("positionIdsDesc")))


def _time_label(event: dict[str, Any]) -> str | None:
    time_str = event.get("timeStr")
    if time_str is None:
        return None
    added = event.get("overloadTime")
    time_text = str(time_str)
    return f"{time_text}+{added}" if added and "+" not in time_text else time_text


def _score_after(value: Any) -> dict[str, int | None] | None:
    if not isinstance(value, list) or len(value) < 2:
        return None
    return {"home": _safe_int(value[0]), "away": _safe_int(value[1])}


def _parse_datetime(value: Any) -> datetime | None:
    text = _string(value)
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _canonical_team_key(value: Any) -> str:
    text = _strip_accents(_string(value)).casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    aliases = {
        "usa": "united states",
        "u s a": "united states",
        "united states": "united states",
        "cote d ivoire": "cote d ivoire",
        "ivory coast": "cote d ivoire",
        "bosnia herzegovina": "bosnia and herzegovina",
        "bosnia and herzegovina": "bosnia and herzegovina",
        "cabo verde": "cape verde",
        "cape verde": "cape verde",
        "czech republic": "czechia",
        "czechia": "czechia",
        "dr congo": "congo dr",
        "d r congo": "congo dr",
        "congo dr": "congo dr",
        "korea republic": "south korea",
        "south korea": "south korea",
        "turkey": "turkiye",
        "turkiye": "turkiye",
    }
    return aliases.get(text, text)


def _slug(value: Any) -> str:
    text = _strip_accents(_string(value)).casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "team"


def _strip_accents(value: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", value)
        if not unicodedata.combining(ch)
    )


def _string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _safe_int(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _combine_hashes(hashes: list[str]) -> str | None:
    clean = [item for item in hashes if item]
    if not clean:
        return None
    return "sha256:" + hashlib.sha256("|".join(sorted(clean)).encode("utf-8")).hexdigest()
