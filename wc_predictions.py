from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from wc_database import (
    archive_score_prediction,
    get_connection,
    get_match,
    initialize_database,
    json_dumps,
    json_loads,
    latest_market_prior,
    now_iso,
    transaction,
)
from wc_match_analysis import has_prohibited_wording
from wc_profile_loader import get_team_profile_for_ai
from wc_profiles import find_team_profile


MODEL_VERSION = "wc_poisson_baseline_v9_match_lineups"
MIN_PRIOR_KEYS = {"home", "draw", "away"}
PREDICTION_IN_PROGRESS_TTL_SECONDS = 180
PREDICTION_SHARED_WAIT_SECONDS = 2.0
VOLATILE_HASH_KEYS = {
    "capturedAt",
    "candidateId",
    "createdAt",
    "event",
    "expiresAt",
    "fetchedAt",
    "lastReviewedAt",
    "lastUpdate",
    "marketId",
    "publishedAt",
    "rankingFetchedAt",
    "rawPayloadHash",
    "slug",
    "source",
    "sourceUpdatedAt",
    "sourceUrl",
    "sources",
    "syncRunId",
    "updatedAt",
}


def prediction_for_match(match_id: str) -> dict[str, Any]:
    initialize_database()
    with get_connection() as conn:
        _refresh_matchday_public_data(conn, match_id)
        match = get_match(conn, match_id)
        if not match:
            return _error(match_id, "not_found", "未找到该世界杯比赛。", status="not_found")
        prior = latest_market_prior(conn, match_id)
        inputs = build_model_inputs(match, prior, conn=conn)
        digest = input_hash(inputs)
        cached = _latest_valid_prediction(conn, match_id, digest)
        if cached:
            return cached
        with transaction(conn):
            input_id = persist_model_inputs(conn, match_id, inputs)
            owns_generation = _claim_prediction_generation(conn, match_id, input_id, digest)
        if not owns_generation:
            return _wait_for_valid_prediction(conn, match_id, digest)
        result = calculate_prediction(inputs, conn=conn)
        with transaction(conn):
            persist_prediction_result(conn, match_id, input_id, result)
        return result


def stream_prediction_for_match(match_id: str, *, force: bool = False):
    initialize_database()
    with get_connection() as conn:
        _refresh_matchday_public_data(conn, match_id, force=force)
        match = get_match(conn, match_id)
        if not match:
            yield {"type": "final", "prediction": _error(match_id, "not_found", "未找到该世界杯比赛。", status="not_found")}
            return
        prior = latest_market_prior(conn, match_id)
        inputs = build_model_inputs(match, prior, conn=conn)
        digest = input_hash(inputs)
        cached = None if force else _latest_valid_prediction(conn, match_id, digest)
        if cached:
            yield {"type": "final", "prediction": cached, "cacheStatus": "hit"}
            return
        input_id = None
        if not force:
            with transaction(conn):
                input_id = persist_model_inputs(conn, match_id, inputs)
                owns_generation = _claim_prediction_generation(conn, match_id, input_id, digest)
            if not owns_generation:
                shared = _wait_for_valid_prediction(conn, match_id, digest)
                yield {
                    "type": "final",
                    "prediction": shared,
                    "cacheStatus": "hit" if shared.get("status") != "in_progress" else "pending",
                }
                return
        prepared = _prepare_prediction(inputs)
        if prepared.get("status") != "ok":
            if input_id:
                with transaction(conn):
                    persist_prediction_result(conn, match_id, input_id, prepared)
            yield {"type": "final", "prediction": prepared}
            return
        yield {
            "type": "baseline",
            "baseline": {
                "expectedGoals": prepared["baselineModel"].get("expectedGoals"),
                "primaryScoreline": prepared["baselineModel"].get("primaryScoreline"),
            },
            "bookmakerView": {
                "status": prepared["bookmakerView"].get("status"),
                "agreement": prepared["bookmakerView"].get("agreement"),
                "summary": prepared["bookmakerView"].get("summary"),
            },
            "polymarketView": {
                "status": prepared["polymarketView"].get("status"),
                "mappedMarkets": prepared["polymarketView"].get("mappedMarkets"),
                "summary": prepared["polymarketView"].get("summary"),
            },
        }
        from wc_ai_analysis import stream_score_judgement

        ai_judgement = None
        for event in stream_score_judgement(prepared["judgementContext"]):
            if event.get("type") == "judgement":
                ai_judgement = event["data"]
                continue
            yield event
        if ai_judgement is None:
            from wc_ai_analysis import source_constrained_score_judgement

            ai_judgement = source_constrained_score_judgement(prepared["judgementContext"])
        result = _prediction_result_from_judgement(inputs, prepared, ai_judgement)
        with transaction(conn):
            input_id = input_id or persist_model_inputs(conn, match_id, inputs)
            persist_prediction_result(conn, match_id, input_id, result)
        yield {"type": "final", "prediction": result, "cacheStatus": "miss"}


def _latest_valid_prediction(
    conn: sqlite3.Connection,
    match_id: str,
    digest: str,
) -> dict[str, Any] | None:
    rows = conn.execute(
        """
        SELECT result, expires_at
        FROM score_prediction_results
        WHERE match_id = ?
        ORDER BY created_at DESC
        LIMIT 20
        """,
        (match_id,),
    ).fetchall()
    now = now_iso()
    for row in rows:
        expires_at = row["expires_at"]
        if expires_at and expires_at < now:
            continue
        data = json_loads(row["result"], None)
        if isinstance(data, dict) and data.get("status") == "in_progress":
            continue
        if isinstance(data, dict) and data.get("inputHash") == digest:
            return data
    return None


def build_model_inputs(match: dict[str, Any], prior: dict[str, Any] | None, *, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    warnings = []
    if not prior:
        warnings.append("暂无完整的胜平负赔率数据。")
    squad_reference = _squad_reference_for_model(match.get("squadReference") or {})
    match_lineups = _lineups_for_model(match.get("lineups") or [], match)
    if _has_confirmed_lineups(match_lineups):
        warnings.append("赛前首发阵容已公布，AI 应优先参考 matchLineups，而不是完整大名单。")
    elif _has_projected_lineups(match_lineups):
        warnings.append("当前只有预计首发阵容，AI 不能当作确认首发。")
    if _has_squad_reference(squad_reference):
        warnings.append("squadReference 仅代表球队大名单/球员池，不是预计首发或确认首发。")
    team_profiles = _team_profiles_for_model(match, conn=conn)
    polymarket_signals = _live_polymarket_signals_for_match(match)
    return {
        "modelVersion": MODEL_VERSION,
        "matchId": match["id"],
        "homeTeam": (match.get("homeTeam") or {}).get("displayName"),
        "awayTeam": (match.get("awayTeam") or {}).get("displayName"),
        "status": match.get("status"),
        "startTime": match.get("startTime"),
        "matchVenue": match.get("venue"),
        "matchStage": match.get("stage"),
        "bookmakerMarketPrior": prior,
        "availability": match.get("availability") or {},
        "squadReference": squad_reference,
        "matchLineups": match_lineups,
        "teamProfiles": team_profiles,
        "polymarketSignals": polymarket_signals,
        "warnings": warnings,
    }


def calculate_prediction(inputs: dict[str, Any], *, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    prepared = _prepare_prediction(inputs)
    if prepared.get("status") != "ok":
        return prepared
    from wc_ai_analysis import source_constrained_score_judgement

    ai_judgement = source_constrained_score_judgement(prepared["judgementContext"])
    return _prediction_result_from_judgement(inputs, prepared, ai_judgement)


def _prepare_prediction(inputs: dict[str, Any]) -> dict[str, Any]:
    match_id = inputs.get("matchId")
    warnings = list(inputs.get("warnings") or [])
    prior = inputs.get("bookmakerMarketPrior") or {}
    probabilities = prior.get("probabilities") or {}
    if not MIN_PRIOR_KEYS.issubset(probabilities):
        return _data_insufficient(match_id, inputs, warnings)

    try:
        home_p = float(probabilities["home"])
        draw_p = float(probabilities["draw"])
        away_p = float(probabilities["away"])
    except (TypeError, ValueError):
        return _data_insufficient(match_id, inputs, warnings + ["赔率概率数据不是数字。"])

    total = home_p + draw_p + away_p
    if total <= 0:
        return _data_insufficient(match_id, inputs, warnings + ["赔率概率数据为空。"])
    home_p, draw_p, away_p = home_p / total, draw_p / total, away_p / total
    lam_home, lam_away = expected_goals_from_prior(home_p, draw_p, away_p)
    matrix = poisson_score_matrix(lam_home, lam_away, max_goals=5)
    ranked = sorted(matrix.items(), key=lambda item: item[1], reverse=True)
    primary_score, primary_prob = ranked[0]
    alternatives = [
        _scoreline_payload(score, prob)
        for score, prob in ranked[1:6]
    ]
    model_wdl = wdl_from_matrix(matrix)
    total_goals_lean = total_goals_from_matrix(matrix)
    market_agreement = market_agreement_label(
        {"home": home_p, "draw": draw_p, "away": away_p},
        model_wdl,
    )
    upset_watch = upset_watch_from_matrix(
        market={"home": home_p, "draw": draw_p, "away": away_p},
        alternatives=[_scoreline_payload(primary_score, primary_prob), *alternatives],
    )
    baseline_model = {
        "expectedGoals": {"home": round(lam_home, 3), "away": round(lam_away, 3)},
        "primaryScoreline": _scoreline_payload(primary_score, primary_prob),
        "alternativeScorelines": alternatives[:4],
        "scoreMatrixSummary": [
            _scoreline_payload(score, prob)
            for score, prob in ranked[:8]
        ],
    }
    bookmaker_view = bookmaker_view_from_prior(prior, market_agreement)
    polymarket_view = polymarket_view_from_inputs(inputs)
    squad_reference = inputs.get("squadReference") or {}
    match_lineups = inputs.get("matchLineups") or {}
    judgement_context = {
        "matchId": match_id,
        "homeTeam": inputs.get("homeTeam"),
        "awayTeam": inputs.get("awayTeam"),
        "matchVenue": inputs.get("matchVenue"),
        "matchStage": inputs.get("matchStage"),
        "startTime": inputs.get("startTime"),
        "baselineModel": baseline_model,
        "winDrawLoss": {
            "home": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "away": round(model_wdl["away"], 6),
        },
        "bookmakerView": bookmaker_view,
        "polymarketView": polymarket_view,
        "availability": inputs.get("availability") or {},
        "squadReference": squad_reference,
        "squadSummary": _squad_summary(squad_reference),
        "matchLineups": match_lineups,
        "lineupSummary": _lineup_summary(match_lineups),
        "teamProfiles": inputs.get("teamProfiles") or {},
        "dataWarnings": warnings,
        "upsetWatch": upset_watch,
    }
    return {
        "status": "ok",
        "matchId": match_id,
        "warnings": warnings,
        "prior": prior,
        "baselineModel": baseline_model,
        "modelWdl": model_wdl,
        "totalGoalsLean": total_goals_lean,
        "marketAgreement": market_agreement,
        "bookmakerView": bookmaker_view,
        "polymarketView": polymarket_view,
        "upsetWatch": upset_watch,
        "judgementContext": judgement_context,
    }


def _squad_reference_for_model(raw: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for side in ("home", "away"):
        item = raw.get(side) if isinstance(raw, dict) else None
        if not isinstance(item, dict):
            result[side] = {"status": "unavailable", "playerCount": 0, "corePlayerPool": [], "positions": {}}
            continue
        result[side] = {
            "status": item.get("status") or "unknown",
            "provider": item.get("provider"),
            "playerCount": item.get("playerCount") or 0,
            "positions": item.get("positions") or {},
            "corePlayerPool": item.get("corePlayerPool") or [],
            "expiresAt": item.get("expiresAt"),
            "usageNote": item.get("usageNote") or "Squad reference is not a projected or confirmed starting XI.",
        }
    return result


def _lineups_for_model(raw_lineups: list[dict[str, Any]], match: dict[str, Any]) -> dict[str, Any]:
    home_id = ((match.get("homeTeam") or {}).get("id") or (match.get("home") or {}).get("id"))
    away_id = ((match.get("awayTeam") or {}).get("id") or (match.get("away") or {}).get("id"))
    side_by_team_id = {home_id: "home", away_id: "away"}
    result: dict[str, Any] = {
        "status": "unavailable",
        "home": {"status": "unavailable", "starters": [], "bench": []},
        "away": {"status": "unavailable", "starters": [], "bench": []},
        "usageNote": "matchLineups contains confirmed or projected match-specific XIs when a public page has published them.",
    }
    if not isinstance(raw_lineups, list):
        return result
    for item in raw_lineups:
        if not isinstance(item, dict):
            continue
        side = side_by_team_id.get(item.get("teamId"))
        if side not in {"home", "away"}:
            continue
        source = item.get("source") if isinstance(item.get("source"), dict) else {}
        result[side] = {
            "status": item.get("lineupType") or "unknown",
            "provider": source.get("provider"),
            "formation": item.get("formation"),
            "starters": _compact_lineup_players(item.get("starters") or []),
            "bench": _compact_lineup_players(item.get("bench") or []),
            "captain": item.get("captain"),
            "confidence": item.get("confidence"),
            "publishedAt": item.get("publishedAt"),
            "usageNote": _lineup_usage_note(item.get("lineupType")),
        }
    statuses = [
        result[side].get("status")
        for side in ("home", "away")
        if result[side].get("status") not in {None, "unavailable"}
    ]
    if statuses and all(status == "confirmed" for status in statuses) and len(statuses) == 2:
        result["status"] = "confirmed"
    elif "confirmed" in statuses:
        result["status"] = "partial_confirmed"
    elif statuses:
        result["status"] = "projected"
    return result


def _compact_lineup_players(players: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compact: list[dict[str, Any]] = []
    for player in players:
        if not isinstance(player, dict):
            continue
        name = str(player.get("displayName") or "").strip()
        if not name:
            continue
        compact.append({
            "playerId": player.get("playerId"),
            "displayName": name,
            "jersey": player.get("jersey"),
            "number": player.get("number"),
            "position": player.get("position"),
            "age": player.get("age"),
            "club": player.get("club"),
            "country": player.get("country"),
            "isCaptain": bool(player.get("isCaptain")),
        })
    return compact[:26]


def _lineup_usage_note(lineup_type: Any) -> str:
    if lineup_type == "confirmed":
        return "Confirmed match-specific starting XI from the public match page; use ahead of squadReference."
    if lineup_type == "projected":
        return "Projected lineup only; do not treat it as confirmed."
    return "No usable match-specific lineup is available."


def _has_confirmed_lineups(match_lineups: dict[str, Any]) -> bool:
    return any(
        isinstance(match_lineups.get(side), dict) and match_lineups[side].get("status") == "confirmed"
        for side in ("home", "away")
    )


def _has_projected_lineups(match_lineups: dict[str, Any]) -> bool:
    return any(
        isinstance(match_lineups.get(side), dict) and match_lineups[side].get("status") == "projected"
        for side in ("home", "away")
    )


def _has_squad_reference(squad_reference: dict[str, Any]) -> bool:
    for side in ("home", "away"):
        item = squad_reference.get(side)
        if isinstance(item, dict) and item.get("status") in {"fresh", "available"} and int(item.get("playerCount") or 0) > 0:
            return True
    return False


def _lineup_summary(match_lineups: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {"status": match_lineups.get("status") if isinstance(match_lineups, dict) else "unavailable"}
    for side in ("home", "away"):
        item = match_lineups.get(side) if isinstance(match_lineups, dict) else None
        if not isinstance(item, dict):
            result[side] = {"status": "unavailable", "starters": []}
            continue
        starters = item.get("starters") or []
        result[side] = {
            "status": item.get("status"),
            "formation": item.get("formation"),
            "captain": item.get("captain"),
            "starters": [player.get("displayName") for player in starters if player.get("displayName")][:11],
            "benchCount": len(item.get("bench") or []),
            "usageNote": item.get("usageNote"),
        }
    return result


def _team_profiles_for_model(match: dict[str, Any], *, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for side in ("home", "away"):
        team = match.get(side) or match.get(f"{side}Team") or {}
        code = team.get("code", "")
        lookup_team = {
            "name": team.get("displayName") or team.get("name"),
            "code": code,
        }
        profile = find_team_profile(lookup_team)
        if not profile:
            result[side] = {"status": "unavailable"}
            continue
        history = profile.get("worldCupHistory") or {}

        # Load markdown profile for rich AI context
        md = get_team_profile_for_ai(code) if code else None

        # Query tournament match history from DB (dynamic, updates after each match)
        tournament_results = _query_tournament_results(conn, code) if conn and code else []

        result[side] = {
            "status": "available",
            "teamId": profile.get("teamId"),
            "displayName": profile.get("displayName"),
            "fifaRank": profile.get("fifaRank"),
            "fifaPoints": profile.get("fifaPoints"),
            "worldCupHistory": {
                "appearances": history.get("appearances"),
                "bestFinish": history.get("bestFinish"),
                "lastAppearance": history.get("lastAppearance"),
                "notes": history.get("notes"),
                "confidence": history.get("confidence"),
            },
            "recentForm": profile.get("recentForm") or [],
            "corePlayers": profile.get("corePlayers") or [],
            "injuries": profile.get("injuries") or [],
            "styleTags": profile.get("styleTags") or [],
            "rankingFetchedAt": profile.get("rankingFetchedAt"),
            # Rich markdown profile data (AI reasoning context)
            "coach": md.get("coach", "") if md else "",
            "captain": md.get("captain", "") if md else "",
            "formation": md.get("formation", "") if md else "",
            "worldCupBest": md.get("worldCupBest", "") if md else "",
            "lastWorldCup": md.get("lastWorldCup", "") if md else "",
            "groupSituation": md.get("groupSituation", "") if md else "",
            "firstMatchResult": md.get("firstMatchResult", "") if md else "",
            "detailedPlayers": md.get("corePlayers", []) if md else [],
            "detailedRecentForm": md.get("recentForm", "") if md else "",
            "qualificationPath": md.get("qualificationPath", "") if md else "",
            "strengths": md.get("strengths", []) if md else [],
            "weaknesses": md.get("weaknesses", []) if md else [],
            "risks": md.get("risks", []) if md else [],
            "psychology": md.get("psychology", "") if md else "",
            "climate": md.get("climate", "") if md else "",
            "keyInjuries": md.get("keyInjuries", "") if md else "",
            # Dynamic: tournament match history from database
            "tournamentResults": tournament_results,
        }
    return result


def _query_tournament_results(conn: sqlite3.Connection, team_code: str) -> list[dict[str, Any]]:
    """Query completed tournament matches for a team, returning compact result summaries."""
    if not conn or not team_code:
        return []
    rows = conn.execute(
        """
        SELECT wm.home_score, wm.away_score, wm.start_time_utc, wm.stage,
               ht.country_code as home_code, at.country_code as away_code,
               ht.display_name as home_name, at.display_name as away_name
        FROM world_cup_matches wm
        JOIN world_cup_teams ht ON wm.home_team_id = ht.id
        JOIN world_cup_teams at ON wm.away_team_id = at.id
        WHERE wm.status = 'final'
          AND wm.home_score IS NOT NULL
          AND (ht.country_code = ? OR at.country_code = ?)
        ORDER BY wm.start_time_utc
        """,
        (team_code, team_code),
    ).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        is_home = row["home_code"] == team_code
        opponent = row["away_name"] if is_home else row["home_name"]
        scored = row["home_score"] if is_home else row["away_score"]
        conceded = row["away_score"] if is_home else row["home_score"]
        result_label = "胜" if scored > conceded else ("平" if scored == conceded else "负")
        results.append({
            "opponent": opponent,
            "score": f"{scored}-{conceded}",
            "result": result_label,
            "stage": row["stage"],
        })
    return results


def _refresh_matchday_public_data(conn, match_id: str, *, force: bool = False) -> dict[str, Any] | None:
    try:
        from wc_fotmob import maybe_sync_fotmob_matchday_cache

        return maybe_sync_fotmob_matchday_cache(conn, match_id, force=force)
    except Exception as exc:
        # Prediction should still work from cached data if the public page refresh fails.
        return {"status": "failed", "errorCode": "matchday_refresh_failed", "errorMessage": str(exc)}


def _live_polymarket_signals_for_match(match: dict[str, Any]) -> dict[str, Any]:
    """Return strict sports-page Polymarket data for the prediction prompt.

    This intentionally does not fall back to DB-mapped Polymarket signals. The
    `/zh/sports/world-cup/games` page is the source of truth for match 1X2,
    spread, and total markets; if a match is absent there, the AI prompt should
    see no_data instead of a stale or derivative mapping.
    """
    source_url = "https://polymarket.com/zh/sports/world-cup/games"
    try:
        from wc_polymarket import (
            TEAM_NAME_ALIASES,
            build_match_signal_summary,
            fetch_world_cup_events,
            group_events_by_match,
        )

        groups = group_events_by_match(fetch_world_cup_events())
        match_slug = _live_polymarket_match_slug(match, groups, TEAM_NAME_ALIASES)
        if not match_slug:
            return _polymarket_no_data_signals(source_url)
        summary = build_match_signal_summary(groups[match_slug])
        return {
            "status": "live_sports_page",
            "signals": [],
            "candidates": [],
            "summary": summary,
        }
    except Exception as exc:
        return {
            "status": "provider_error",
            "signals": [],
            "candidates": [],
            "summary": _polymarket_no_data_summary(source_url),
            "error": {"code": "polymarket_provider_error", "message": str(exc), "retryable": True},
        }


def _live_polymarket_match_slug(
    match: dict[str, Any],
    groups: dict[str, list[dict[str, Any]]],
    aliases: dict[str, set[str]],
) -> str | None:
    home_tokens = _polymarket_team_tokens(match.get("homeTeam") or match.get("home") or {}, aliases)
    away_tokens = _polymarket_team_tokens(match.get("awayTeam") or match.get("away") or {}, aliases)
    for key in groups:
        if _any_token_in_text(home_tokens, key) and _any_token_in_text(away_tokens, key):
            return key
    for key, events in groups.items():
        title = _norm(events[0].get("title", "")) if events else ""
        if _any_token_in_text(home_tokens, title) and _any_token_in_text(away_tokens, title):
            return key
    return None


def _polymarket_team_tokens(team: dict[str, Any], aliases: dict[str, set[str]]) -> set[str]:
    tokens: set[str] = set()
    values = [
        team.get("code"),
        team.get("countryCode"),
        team.get("name"),
        team.get("displayName"),
        team.get("shortName"),
        team.get("city"),
        *(team.get("aliases") or []),
    ]
    for value in values:
        token = _norm(str(value or ""))
        if not token:
            continue
        tokens.add(token)
        tokens.update(_norm(alias) for alias in aliases.get(token, set()) if _norm(alias))
    return tokens


def _any_token_in_text(tokens: set[str], text: str) -> bool:
    normalized = _norm(text)
    return any(token and re.search(rf"\b{re.escape(token)}\b", normalized) for token in tokens)


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (value or "").lower())).strip()


def _polymarket_no_data_signals(source_url: str) -> dict[str, Any]:
    return {
        "status": "no_data",
        "signals": [],
        "candidates": [],
        "summary": _polymarket_no_data_summary(source_url),
    }


def _polymarket_no_data_summary(source_url: str) -> dict[str, Any]:
    return {
        "status": "no_data",
        "eventSlug": None,
        "eventTitle": None,
        "updatedAt": None,
        "marketStatuses": {
            "moneyline": "no_data",
            "spread": "no_data",
            "total": "no_data",
        },
        "probabilities": None,
        "spread": None,
        "total": None,
        "secondarySpreads": [],
        "secondaryTotals": [],
        "sourceUrl": source_url,
    }


def _squad_summary(squad_reference: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for side in ("home", "away"):
        item = squad_reference.get(side)
        if not isinstance(item, dict) or not item.get("corePlayerPool"):
            result[side] = {"status": item.get("status") if isinstance(item, dict) else "unavailable", "playerCount": 0}
            continue
        players = item.get("corePlayerPool") or []
        counts: dict[str, int] = {"GK": 0, "DF": 0, "MF": 0, "FW": 0, "Unknown": 0}
        groups: dict[str, list[str]] = {"GK": [], "DF": [], "MF": [], "FW": [], "Unknown": []}
        ages: list[int] = []
        for player in players:
            name = str(player.get("displayName") or "").strip()
            pos = _normalize_squad_position(player.get("position"))
            counts[pos] = counts.get(pos, 0) + 1
            if name:
                groups[pos].append(name)
            age = player.get("age")
            if isinstance(age, int):
                ages.append(age)
        notable = [str(p.get("displayName") or "") for p in players if p.get("displayName")][:6]
        result[side] = {
            "status": item.get("status"),
            "playerCount": item.get("playerCount") or len(players),
            "positionCounts": counts,
            "positionGroups": {k: v[:8] for k, v in groups.items() if v},
            "averageAge": round(sum(ages) / len(ages), 1) if ages else None,
            "notableNames": notable,
            "usageNote": item.get("usageNote") or "Squad reference is a player pool, not a projected or confirmed starting XI.",
        }
    return result


def _normalize_squad_position(position: Any) -> str:
    text = str(position or "").strip().lower()
    if text in {"goalkeeper", "keeper", "gk"}:
        return "GK"
    if text in {"defender", "defence", "df", "defenders"}:
        return "DF"
    if text in {"midfielder", "midfield", "mf", "midfielders"}:
        return "MF"
    if text in {"attacker", "forward", "striker", "fw", "forwards", "attackers", "strikers"}:
        return "FW"
    return "Unknown"


def _prediction_result_from_judgement(
    inputs: dict[str, Any],
    prepared: dict[str, Any],
    ai_judgement: dict[str, Any],
) -> dict[str, Any]:
    match_id = prepared["matchId"]
    warnings = prepared["warnings"]
    prior = prepared["prior"]
    baseline_model = prepared["baselineModel"]
    model_wdl = prepared["modelWdl"]
    total_goals_lean = prepared["totalGoalsLean"]
    market_agreement = prepared["marketAgreement"]
    bookmaker_view = prepared["bookmakerView"]
    polymarket_view = prepared["polymarketView"]
    upset_watch = prepared["upsetWatch"]
    # AI 只负责给出一个比分和理由；备选剧本由后端从基线矩阵填充，仅作为统计参考。
    common_script = ai_judgement.get("commonScript") or _script_from_scoreline(baseline_model["primaryScoreline"])
    alternatives = baseline_model.get("alternativeScorelines") or []
    upset_script = ai_judgement.get("upsetScript") or (_script_from_scoreline(alternatives[0]) if alternatives else None)
    result = {
        "matchId": match_id,
        "status": "ok",
        "aiStatus": ai_judgement["aiStatus"],
        "modelVersion": MODEL_VERSION,
        "generatedAt": now_iso(),
        "inputHash": input_hash(inputs),
        "modelInputs": inputs,
        "expectedGoals": baseline_model["expectedGoals"],
        "baselineModel": baseline_model,
        "headline": ai_judgement.get("headline"),
        "primaryScore": ai_judgement["primaryScore"],
        "pickType": ai_judgement.get("pickType"),
        "reasoning": ai_judgement.get("reasoning") or [],
        "hook": ai_judgement.get("hook") or "",
        "commonScript": common_script,
        "upsetScript": upset_script,
        "riskNotes": ai_judgement.get("riskNotes") or [],
        "dataNotes": ai_judgement.get("dataNotes") or [],
        "citedSignals": ai_judgement.get("citedSignals") or [],
        "responsibleUseText": ai_judgement.get("responsibleUseText"),
        "primaryScoreline": baseline_model["primaryScoreline"],
        "alternativeScorelines": baseline_model["alternativeScorelines"],
        "probabilities": {
            "homeWin": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "awayWin": round(model_wdl["away"], 6),
        },
        "winDrawLoss": {
            "home": round(model_wdl["home"], 6),
            "draw": round(model_wdl["draw"], 6),
            "away": round(model_wdl["away"], 6),
        },
        "totalGoalsLean": total_goals_lean,
        "marketAgreement": market_agreement,
        "marketComparison": ai_judgement.get("marketComparison") or [],
        "bookmakerView": bookmaker_view,
        "polymarketView": polymarket_view,
        "dataWarnings": warnings,
        "upsetWatch": upset_watch,
        "source": prior.get("source"),
    }
    if has_unsafe_wording(result):
        return _error(match_id, "unsafe_output", "预测文案未通过 SportsBoard 安全规则校验，未予展示。", status="failed")
    return result


def expected_goals_from_prior(home_p: float, draw_p: float, away_p: float) -> tuple[float, float]:
    favorite_edge = home_p - away_p
    expected_total = 2.35 + (0.25 - draw_p) * 1.0
    expected_total = max(1.6, min(3.8, expected_total))
    home_share = 0.5 + favorite_edge * 0.45
    home_share = max(0.28, min(0.72, home_share))
    return expected_total * home_share, expected_total * (1 - home_share)


def poisson_score_matrix(lam_home: float, lam_away: float, *, max_goals: int = 5) -> dict[str, float]:
    matrix = {}
    for home in range(max_goals + 1):
        for away in range(max_goals + 1):
            matrix[f"{home}-{away}"] = _poisson(lam_home, home) * _poisson(lam_away, away)
    total = sum(matrix.values()) or 1.0
    return {score: prob / total for score, prob in matrix.items()}


def wdl_from_matrix(matrix: dict[str, float]) -> dict[str, float]:
    home = draw = away = 0.0
    for score, prob in matrix.items():
        h, a = [int(part) for part in score.split("-")]
        if h > a:
            home += prob
        elif h == a:
            draw += prob
        else:
            away += prob
    return {"home": home, "draw": draw, "away": away}


def total_goals_from_matrix(matrix: dict[str, float]) -> dict[str, Any]:
    over = 0.0
    expected = 0.0
    for score, prob in matrix.items():
        h, a = [int(part) for part in score.split("-")]
        goals = h + a
        expected += goals * prob
        if goals > 2.5:
            over += prob
    lean = "over_2_5" if over >= 0.5 else "under_2_5"
    return {"lean": lean, "over25Probability": round(over, 6), "expectedTotal": round(expected, 3)}


def market_agreement_label(market: dict[str, float], model: dict[str, float]) -> dict[str, Any]:
    diffs = {key: abs(float(market[key]) - float(model[key])) for key in ("home", "draw", "away")}
    max_diff = max(diffs.values())
    if max_diff < 0.07:
        level = "aligned"
    elif max_diff < 0.14:
        level = "moderate_difference"
    else:
        level = "model_disagreement"
    return {"level": level, "maxProbabilityDelta": round(max_diff, 6)}


def bookmaker_view_from_prior(prior: dict[str, Any], market_agreement: dict[str, Any]) -> dict[str, Any]:
    probabilities = (prior or {}).get("probabilities") or {}
    return {
        "status": "available" if probabilities else "unavailable",
        "agreement": market_agreement.get("level") if market_agreement else "unknown",
        "disagreementLevel": _disagreement_label(market_agreement.get("maxProbabilityDelta") if market_agreement else None),
        "probabilities": probabilities,
        "summary": "已获取去除平台利润后的赔率概率。" if probabilities else "暂无赔率数据。",
        "source": (prior or {}).get("source"),
    }


def polymarket_view_from_inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    signals = inputs.get("polymarketSignals") or {}
    match_summary = signals.get("summary") or {}
    return {
        "status": signals.get("status") or "no_mapped_markets",
        "mappedMarkets": len(signals.get("signals") or []),
        "lowConfidenceCandidates": len(signals.get("candidates") or []),
        "signals": signals.get("signals") or [],
        "candidates": signals.get("candidates") or [],
        "summary": _polymarket_summary(signals),
        "matchSummary": match_summary,
    }


def upset_watch_from_matrix(market: dict[str, float], alternatives: list[dict[str, Any]]) -> dict[str, Any] | None:
    favorite = "home" if market["home"] >= market["away"] else "away"
    underdog = "away" if favorite == "home" else "home"
    underdog_scores = []
    for item in alternatives:
        home = item["homeGoals"]
        away = item["awayGoals"]
        if (underdog == "home" and home > away) or (underdog == "away" and away > home):
            underdog_scores.append(item)
    if not underdog_scores:
        return None
    top = underdog_scores[0]
    if top["probability"] < 0.045:
        return None
    return {
        "side": underdog,
        "scoreline": top,
        "basis": "模型备选比分中有足够概率，值得关注为冷门场景。"
    }


def persist_model_inputs(conn, match_id: str, inputs: dict[str, Any]) -> str:
    digest = input_hash(inputs)
    input_id = f"input_{match_id}_{digest}"
    conn.execute(
        """
        INSERT INTO prediction_model_input_sets(
            id, match_id, model_version, input_hash, inputs, source_record_ids, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            model_version = excluded.model_version,
            input_hash = excluded.input_hash,
            inputs = excluded.inputs,
            source_record_ids = excluded.source_record_ids,
            created_at = excluded.created_at
        """,
        (input_id, match_id, MODEL_VERSION, digest, json_dumps(inputs), json_dumps([]), now_iso()),
    )
    return input_id


def _prediction_result_id(match_id: str, digest: str) -> str:
    return f"pred_{match_id}_{digest}"


def _claim_prediction_generation(conn, match_id: str, input_id: str, digest: str) -> bool:
    result_id = _prediction_result_id(match_id, digest)
    now = now_iso()
    placeholder = {
        "matchId": match_id,
        "status": "in_progress",
        "aiStatus": "queued",
        "modelVersion": MODEL_VERSION,
        "generatedAt": now,
        "inputHash": digest,
    }
    in_progress_expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=PREDICTION_IN_PROGRESS_TTL_SECONDS)
    ).isoformat()
    cursor = conn.execute(
        """
        UPDATE score_prediction_results
        SET input_set_id = ?,
            status = 'in_progress',
            result = ?,
            warnings = '[]',
            created_at = ?,
            expires_at = ?
        WHERE id = ?
          AND expires_at IS NOT NULL
          AND expires_at < ?
        """,
        (input_id, json_dumps(placeholder), now, in_progress_expires_at, result_id, now),
    )
    if cursor.rowcount == 1:
        return True
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO score_prediction_results(
            id, match_id, input_set_id, status, result, warnings, created_at, expires_at
        ) VALUES (?, ?, ?, 'in_progress', ?, '[]', ?, ?)
        """,
        (
            result_id,
            match_id,
            input_id,
            json_dumps(placeholder),
            now,
            in_progress_expires_at,
        ),
    )
    return cursor.rowcount == 1


def _wait_for_valid_prediction(
    conn: sqlite3.Connection,
    match_id: str,
    digest: str,
    *,
    timeout_seconds: float = PREDICTION_SHARED_WAIT_SECONDS,
) -> dict[str, Any]:
    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while time.monotonic() < deadline:
        cached = _latest_valid_prediction(conn, match_id, digest)
        if cached:
            return cached
        time.sleep(0.2)
    return {
        "matchId": match_id,
        "status": "in_progress",
        "aiStatus": "queued",
        "modelVersion": MODEL_VERSION,
        "generatedAt": now_iso(),
        "inputHash": digest,
        "message": "AI 正在生成这场比赛的预测，请稍等片刻。",
    }


def persist_prediction_result(conn, match_id: str, input_id: str, result: dict[str, Any]) -> str:
    result_id = _prediction_result_id(match_id, result.get("inputHash") or input_hash(result))
    conn.execute(
        """
        INSERT INTO score_prediction_results(
            id, match_id, input_set_id, status, result, warnings, created_at, expires_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            input_set_id = excluded.input_set_id,
            status = excluded.status,
            result = excluded.result,
            warnings = excluded.warnings,
            created_at = excluded.created_at,
            expires_at = excluded.expires_at
        """,
        (
            result_id,
            match_id,
            input_id,
            result.get("status", "failed"),
            json_dumps(result),
            json_dumps(result.get("dataWarnings") or []),
            now_iso(),
            (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        ),
    )
    archive_score_prediction(conn, match_id, result_id, result)
    return result_id


def input_hash(inputs: dict[str, Any]) -> str:
    stable_inputs = _stable_prediction_hash_payload(inputs)
    return hashlib.sha256(json.dumps(stable_inputs, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _stable_prediction_hash_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _stable_prediction_hash_payload(item)
            for key, item in sorted(value.items())
            if key not in VOLATILE_HASH_KEYS
        }
    if isinstance(value, list):
        return [_stable_prediction_hash_payload(item) for item in value]
    return value


def has_unsafe_wording(value: Any) -> bool:
    return has_prohibited_wording(value)


def _poisson(lam: float, k: int) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def _scoreline_payload(score: str, probability: float) -> dict[str, Any]:
    home, away = [int(part) for part in score.split("-")]
    return {
        "label": score,
        "homeGoals": home,
        "awayGoals": away,
        "probability": round(probability, 6),
    }


def _script_from_scoreline(scoreline: Any) -> dict[str, Any] | None:
    if not isinstance(scoreline, dict):
        return None
    label = str(scoreline.get("label") or "").strip()
    if not re.fullmatch(r"\d{1,2}-\d{1,2}", label):
        return None
    try:
        probability = float(scoreline.get("probability", 0))
    except (TypeError, ValueError):
        probability = 0.0
    return {"score": label, "poissonProb": round(max(0.0, min(1.0, probability)), 6)}


def _data_insufficient(match_id: str, inputs: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": "data_insufficient",
        "aiStatus": "not_requested",
        "modelVersion": MODEL_VERSION,
        "generatedAt": now_iso(),
        "inputHash": input_hash(inputs),
        "primaryScore": None,
        "upsetScore": None,
        "baselineModel": None,
        "primaryScoreline": None,
        "alternativeScorelines": [],
        "probabilities": None,
        "winDrawLoss": None,
        "totalGoalsLean": None,
        "marketAgreement": None,
        "bookmakerView": {"status": "unavailable"},
        "polymarketView": {"status": "not_evaluated"},
        "marketComparison": [],
        "riskNotes": warnings or ["模型所需最低输入暂不可用。"],
        "dataWarnings": warnings or ["模型所需最低输入暂不可用。"],
        "upsetWatch": None,
    }


def _error(match_id: str, code: str, message: str, *, status: str = "failed") -> dict[str, Any]:
    return {
        "matchId": match_id,
        "status": status,
        "error": {"code": code, "message": message, "retryable": status != "not_found"},
    }


def _disagreement_label(delta: Any) -> str:
    try:
        value = float(delta)
    except (TypeError, ValueError):
        return "unknown"
    if value < 0.07:
        return "low"
    if value < 0.14:
        return "medium"
    return "high"


def _polymarket_summary(signals: dict[str, Any]) -> str:
    status = signals.get("status")
    mapped = len(signals.get("signals") or [])
    candidates = len(signals.get("candidates") or [])
    match_summary = signals.get("summary") or {}
    if status == "live_sports_page" and isinstance(match_summary, dict):
        market_statuses = match_summary.get("marketStatuses") or {}
        available = [
            label
            for key, label in (
                ("moneyline", "胜平负"),
                ("spread", "让球盘"),
                ("total", "大小球"),
            )
            if market_statuses.get(key) == "available"
        ]
        if available:
            return f"已获取 Polymarket sports page 数据：{', '.join(available)}。"
        return "Polymarket sports page 当前无这场比赛的可用市场。"
    if status == "no_data":
        return "Polymarket sports page 当前无这场比赛数据。"
    if mapped:
        return f"已映射 {mapped} 个 Polymarket 信号，作为独立的预测市场参考。"
    if candidates:
        return f"发现 {candidates} 个低置信度 Polymarket 候选，但未自动合并。"
    if status == "no_mapped_markets":
        return "暂无这场比赛的映射 Polymarket 市场。"
    return "Polymarket 信号暂不可用。"
