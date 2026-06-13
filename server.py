import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, Response, jsonify, redirect, request, send_from_directory, stream_with_context


DEFAULT_SPORTS = ("nba", "mlb", "wc", "tennis", "f1")
MAX_DAYS = 7
ROOT_DIR = Path(__file__).resolve().parent
DIST_DIR = ROOT_DIR / "dist"
PUBLIC_DIR = ROOT_DIR / "public"


def _load_local_env() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


_load_local_env()

app = Flask(__name__, static_folder=None)


@app.route("/")
def index():
    return send_from_directory(_static_root(), "index.html")


@app.route("/sports-kanban/")
def legacy_redirect():
    return redirect("/", code=302)


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/schedule")
def api_schedule():
    from schedule_response_cache import get_schedule_response

    try:
        days = int(request.args.get("days", 3))
    except ValueError:
        return _error("days must be an integer between 1 and 7", 400)

    if days < 1 or days > MAX_DAYS:
        return _error("days must be between 1 and 7", 400)

    timezone_name = request.args.get("tz", "Asia/Shanghai").strip() or "Asia/Shanghai"
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return _error(f"unsupported timezone: {timezone_name}", 400)

    start = request.args.get("start")
    if start:
        try:
            datetime.strptime(start, "%Y-%m-%d")
        except ValueError:
            return _error("start must use YYYY-MM-DD format", 400)

    sports_arg = request.args.get("sports", ",".join(DEFAULT_SPORTS))
    sports = [item.strip().lower() for item in sports_arg.split(",") if item.strip()]
    if not sports:
        return _error("sports must include at least one sport key", 400)

    result = get_schedule_response(
        start=start,
        days=days,
        timezone_name=timezone_name,
        sports=sports,
    )
    if "wc" in sports and not result.get("error"):
        try:
            from wc_sync import record_schedule_response
            record_schedule_response(result)
        except Exception:
            result.setdefault("warnings", []).append("World Cup database sync could not persist the current schedule response.")

    if request.args.get("view") in {"dashboard", "compact"}:
        result = _dashboard_schedule_response(result)

    if result.get("error"):
        return jsonify(result), result.get("httpStatus", 502)
    return jsonify(result)


@app.route("/api/world-cup/status")
def api_world_cup_status():
    from wc_database import get_connection, initialize_database, status_payload

    try:
        initialize_database()
        with get_connection() as conn:
            return jsonify(_wc_contract_response(status_payload(conn)))
    except Exception as exc:
        return jsonify(_wc_contract_error("database_unavailable", str(exc), retryable=True)), 503


@app.route("/api/world-cup/sync", methods=["POST"])
def api_world_cup_sync():
    from wc_sync import sync_world_cup_scope

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    scope = str(body.get("scope") or "all_safe")
    force = bool(body.get("force") is True)
    result = sync_world_cup_scope(scope, force=force)
    if result.get("alreadyRunning"):
        return jsonify(_wc_contract_response({
            "syncRunId": result.get("syncRunId"),
            "status": "running",
            "scope": result.get("scope"),
        })), 409
    if result.get("status") == "failed":
        error = result.get("error") or {}
        status = 400 if error.get("code") == "invalid_scope" else 502
        return jsonify(_wc_contract_error(error.get("code") or "sync_failed", error.get("message") or "World Cup sync failed.", retryable=error.get("retryable", True))), status
    return jsonify(_wc_contract_response({
        "syncRunId": result.get("syncRunId"),
        "status": "running" if result.get("status") == "running" else result.get("status", "success"),
        "scope": result.get("scope"),
        "result": result.get("result"),
    })), 202


@app.route("/api/world-cup/sync/runs")
def api_world_cup_sync_runs():
    from wc_sync import recent_sync_runs

    try:
        limit = int(request.args.get("limit", 20))
    except ValueError:
        return jsonify(_wc_contract_error("invalid_request", "limit must be an integer.", retryable=False)), 400
    runs = recent_sync_runs(
        limit=limit,
        provider=request.args.get("provider"),
        scope=request.args.get("scope"),
    )
    return jsonify(_wc_contract_response({"runs": runs}))


@app.route("/api/world-cup/teams")
def api_world_cup_teams():
    from wc_database import get_connection, initialize_database, list_teams

    initialize_database()
    with get_connection() as conn:
        return jsonify(_wc_contract_response({"teams": list_teams(conn)}, expectedTeamCount=48))


@app.route("/api/world-cup/teams/<team_id>")
def api_world_cup_team(team_id):
    from wc_database import get_connection, get_team, initialize_database

    initialize_database()
    with get_connection() as conn:
        team = get_team(conn, team_id)
    if not team:
        return jsonify(_wc_contract_error("not_found", "World Cup team was not found.", retryable=False)), 404
    return jsonify(_wc_contract_response({"team": team}))


@app.route("/api/world-cup/matches")
def api_world_cup_matches():
    from wc_database import get_connection, initialize_database, list_matches

    initialize_database()
    with get_connection() as conn:
        matches = list_matches(
            conn,
            from_date=request.args.get("from"),
            to_date=request.args.get("to"),
            team_id=request.args.get("teamId"),
        )
    return jsonify(_wc_contract_response({"matches": matches}))


@app.route("/api/world-cup/matches/<match_id>")
def api_world_cup_match(match_id):
    from wc_database import get_connection, get_match, initialize_database

    initialize_database()
    with get_connection() as conn:
        match = get_match(conn, match_id)
    if not match:
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404
    return jsonify(_wc_contract_response({"match": match}))


@app.route("/api/world-cup/matches/<match_id>/apifootball")
def api_world_cup_match_apifootball(match_id):
    from wc_database import get_connection, get_match, initialize_database, get_apifootball_player_stats
    from wc_sync import _find_apifootball_fixture_id
    from wc_apifootball import (
        fetch_fixture_detail,
        normalize_team_statistics,
        normalize_events,
        normalize_starting_lineups,
    )
    from wc_player_i18n import batch_resolve_zh

    initialize_database()
    with get_connection() as conn:
        match = get_match(conn, match_id)
    if not match:
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404

    fixture_id = _find_apifootball_fixture_id(match)
    if not fixture_id:
        return jsonify(_wc_contract_response({
            "matchId": match_id,
            "status": "not_available",
            "message": "No API-Football data found for this match.",
            "playerStats": [],
            "teamStats": [],
            "events": [],
            "lineups": [],
        }))

    with get_connection() as conn:
        stats = get_apifootball_player_stats(conn, fixture_id)

    # Pull richer fields out of the cached fixture detail (24h disk cache).
    # fetch_fixture_detail returns instantly when the cache is fresh, so
    # the only slow path is the very first call for a new fixture.
    fixture_detail, _ = fetch_fixture_detail(fixture_id)
    team_stats = normalize_team_statistics(fixture_detail) if fixture_detail else []
    events = normalize_events(fixture_detail) if fixture_detail else []
    lineups = normalize_starting_lineups(fixture_detail) if fixture_detail else []

    # Resolve Chinese display names for every player surfaced on this page.
    # We use playerStats as the authoritative full-name source — events
    # carry abbreviated forms ("F. Balogun") that Wikidata can't search by.
    full_names: dict[int, str] = {}
    for s in stats:
        pid = _safe_int(s.get("playerId"))
        if pid and s.get("playerName"):
            full_names.setdefault(pid, str(s["playerName"]))
    for team in lineups:
        for p in list(team.get("startXI") or []) + list(team.get("substitutes") or []):
            pid = _safe_int(p.get("playerId"))
            if pid and p.get("playerName"):
                full_names.setdefault(pid, str(p["playerName"]))
    for ev in events:
        pid = _safe_int(ev.get("playerId"))
        if pid and ev.get("playerName"):
            # Don't overwrite if playerStats already gave us the full name.
            full_names.setdefault(pid, str(ev["playerName"]))
        # Assists carry their own player_id — gather that too so we can
        # localize the "← assist" suffix in the timeline.
        aid = _safe_int(ev.get("assistId"))
        if aid and ev.get("assistName"):
            full_names.setdefault(aid, str(ev["assistName"]))

    with get_connection() as conn:
        zh_by_id = batch_resolve_zh(conn, list(full_names.items()))

    for s in stats:
        pid = _safe_int(s.get("playerId"))
        s["playerNameZh"] = zh_by_id.get(pid) if pid else None
    for team in lineups:
        for p in list(team.get("startXI") or []) + list(team.get("substitutes") or []):
            pid = _safe_int(p.get("playerId"))
            p["playerNameZh"] = zh_by_id.get(pid) if pid else None
    for ev in events:
        pid = _safe_int(ev.get("playerId"))
        ev["playerNameZh"] = zh_by_id.get(pid) if pid else None
        # Events carry abbreviated names ("D. Bobadilla"). Prefer the full
        # name from playerStats when available — gives users a readable
        # fallback when no Chinese translation exists.
        if pid and pid in full_names and full_names[pid] != ev.get("playerName"):
            ev["playerNameFull"] = full_names[pid]
        else:
            ev["playerNameFull"] = ev.get("playerName")
        aid = _safe_int(ev.get("assistId"))
        ev["assistNameZh"] = zh_by_id.get(aid) if aid else None
        if aid and aid in full_names and full_names[aid] != ev.get("assistName"):
            ev["assistNameFull"] = full_names[aid]
        else:
            ev["assistNameFull"] = ev.get("assistName")

    return jsonify(_wc_contract_response({
        "matchId": match_id,
        "apifootballFixtureId": fixture_id,
        "status": "available" if stats else "empty",
        "playerStats": stats,
        "teamStats": team_stats,
        "events": events,
        "lineups": lineups,
    }))


def _safe_int(value):
    """Coerce a value to int when possible. Returns None on failure."""
    try:
        return int(value) if value not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return None


@app.route("/api/world-cup/matches/<match_id>/prediction")
def api_world_cup_prediction(match_id):
    from wc_predictions import prediction_for_match

    result = prediction_for_match(match_id)
    status = result.get("status")
    if status == "not_found":
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404
    return jsonify(_wc_contract_response({"prediction": result})), 200 if status != "failed" else 502


@app.route("/api/world-cup/matches/<match_id>/prediction/archive")
def api_world_cup_prediction_archive(match_id):
    from wc_database import get_connection, initialize_database, prediction_archive_for_match

    initialize_database()
    with get_connection() as conn:
        payload = prediction_archive_for_match(conn, match_id)
    if payload.get("status") == "match_not_found":
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404
    return jsonify(_wc_contract_response({"predictionArchive": payload}))


@app.route("/api/world-cup/matches/<match_id>/prediction/stream")
def api_world_cup_prediction_stream(match_id):
    from wc_predictions import stream_prediction_for_match

    force = str(request.args.get("force") or "").strip().lower() in {"1", "true", "yes"}

    def emit(event_type: str, payload: dict[str, Any]) -> str:
        return f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

    @stream_with_context
    def generate():
        yield emit("status", {"message": "started"})
        for item in stream_prediction_for_match(match_id, force=force):
            item_type = item.get("type") or "message"
            if item_type == "thinking_delta":
                # Thinking content is not user-facing; do not forward it to avoid
                # leaking draft phrasing (e.g. neutral-venue home/away assumptions).
                continue
            if item_type == "content_delta":
                yield emit("content", {"text": item.get("text", "")})
                yield emit("provider_error", item.get("data") or {})
            elif item_type == "baseline":
                yield emit("baseline", item)
            elif item_type == "final":
                yield emit("final", {"prediction": item.get("prediction"), "cacheStatus": item.get("cacheStatus")})
            else:
                yield emit("message", item)
        yield emit("done", {"message": "done"})

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.route("/api/world-cup/matches/<match_id>/polymarket")
def api_world_cup_polymarket(match_id):
    from wc_database import get_connection, initialize_database, list_polymarket_signals

    initialize_database()
    with get_connection() as conn:
        payload = list_polymarket_signals(conn, match_id)
    if payload.get("status") == "match_not_found":
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404
    return jsonify(_wc_contract_response({"polymarket": payload}))


@app.route("/api/world-cup/matches/<match_id>/prediction/explanation")
def api_world_cup_prediction_explanation(match_id):
    from wc_ai_analysis import AIAnalysisError, error_response, explain_model_prediction

    try:
        payload, status = explain_model_prediction(match_id, force=False)
        return jsonify(_wc_contract_response(payload)), status
    except AIAnalysisError as exc:
        payload, status = error_response(match_id, exc)
        return jsonify(_wc_contract_response(payload)), status


@app.route("/api/world-cup/matches/<match_id>/prediction/explanation/refresh", methods=["POST"])
def api_world_cup_prediction_explanation_refresh(match_id):
    from wc_ai_analysis import AIAnalysisError, error_response, explain_model_prediction

    try:
        payload, status = explain_model_prediction(match_id, force=True)
        return jsonify(_wc_contract_response(payload)), status
    except AIAnalysisError as exc:
        payload, status = error_response(match_id, exc)
        return jsonify(_wc_contract_response(payload)), status


@app.route("/api/wc/matches/<match_id>/ai-analysis", methods=["POST"])
def api_wc_ai_analysis(match_id):
    from sports_sources import find_world_cup_event_by_id
    from wc_ai_analysis import AIAnalysisError, analyze_match, error_response

    body = request.get_json(silent=True)
    schedule_context: dict[str, object] = {}
    if body in (None, {}):
        schedule_context = {}
    elif (
        isinstance(body, dict)
        and set(body.keys()) == {"scheduleContext"}
        and isinstance(body.get("scheduleContext"), dict)
    ):
        schedule_context = body["scheduleContext"]
        allowed_context_keys = {"start", "days", "tz", "timezone"}
        if any(key not in allowed_context_keys for key in schedule_context.keys()):
            return _wc_error(
                match_id,
                "invalid_request",
                "AI analysis only accepts a controlled scheduleContext.",
                400,
                status="invalid_request",
                retryable=False,
            )
    else:
        return _wc_error(
            match_id,
            "invalid_request",
            "AI analysis does not accept frontend prompts or custom instructions.",
            400,
            status="invalid_request",
            retryable=False,
        )

    timezone_name = (
        request.args.get("tz")
        or schedule_context.get("tz")
        or schedule_context.get("timezone")
        or "Asia/Shanghai"
    )
    timezone_name = str(timezone_name).strip() or "Asia/Shanghai"
    try:
        ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        return _wc_error(
            match_id,
            "invalid_timezone",
            f"unsupported timezone: {timezone_name}",
            400,
            status="invalid_request",
            retryable=False,
        )

    start = request.args.get("start") or schedule_context.get("start")
    if start is not None:
        start = str(start).strip()
        try:
            datetime.strptime(start, "%Y-%m-%d")
        except ValueError:
            return _wc_error(
                match_id,
                "invalid_request",
                "start must use YYYY-MM-DD format.",
                400,
                status="invalid_request",
                retryable=False,
            )

    days_raw = request.args.get("days") or schedule_context.get("days") or 7
    try:
        days = int(days_raw)
    except (TypeError, ValueError):
        return _wc_error(
            match_id,
            "invalid_request",
            "days must be an integer between 1 and 7.",
            400,
            status="invalid_request",
            retryable=False,
        )
    if days < 1 or days > MAX_DAYS:
        return _wc_error(
            match_id,
            "invalid_request",
            "days must be between 1 and 7.",
            400,
            status="invalid_request",
            retryable=False,
        )

    try:
        match = find_world_cup_event_by_id(
            match_id,
            timezone_name=timezone_name,
            start=start,
            days=days,
        )
        if not match:
            return _wc_error(
                match_id,
                "not_found",
                "World Cup match was not found.",
                404,
                status="not_found",
                retryable=False,
            )
        payload, status_code = analyze_match(match)
        return jsonify(payload), status_code
    except AIAnalysisError as exc:
        payload, status_code = error_response(match_id, exc)
        return jsonify(payload), status_code
    except Exception:
        return _wc_error(
            match_id,
            "provider_error",
            "AI analysis could not be generated right now. Please try again later.",
            502,
            status="failed",
            retryable=True,
        )


@app.route("/<path:filename>")
def static_files(filename):
    root = _static_root()
    if (root / filename).is_file():
        return _send_static(root, filename)
    if (PUBLIC_DIR / filename).is_file():
        return _send_static(PUBLIC_DIR, filename)
    return _send_static(root, filename)


def _static_root():
    if (DIST_DIR / "index.html").is_file():
        return DIST_DIR
    return PUBLIC_DIR


def _send_static(root: Path, filename: str):
    response = send_from_directory(root, filename)
    if root == DIST_DIR and filename.startswith("assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


def _dashboard_schedule_response(result: dict[str, Any]) -> dict[str, Any]:
    """Trim bulky data that the dashboard does not read on initial load."""
    if result.get("error"):
        return result

    result.pop("events", None)
    result["view"] = "dashboard"
    for events in (result.get("eventsByDay") or {}).values():
        if not isinstance(events, list):
            continue
        for event in events:
            if isinstance(event, dict):
                _trim_dashboard_event(event)
    return result


def _trim_dashboard_event(event: dict[str, Any]) -> None:
    event.pop("homeTeam", None)
    event.pop("awayTeam", None)
    if event.get("sport") != "wc":
        return
    _trim_world_cup_odds(event.get("odds"))
    _trim_world_cup_context(event.get("teamContext"))


def _trim_world_cup_odds(odds: Any) -> None:
    if not isinstance(odds, dict):
        return

    odds.pop("fallbackPrimaryMarket", None)
    odds.pop("secondaryMarkets", None)
    source_summary = odds.get("sourceSummary")
    if isinstance(source_summary, dict):
        _keep_keys(source_summary, {
            "mode",
            "sourceKey",
            "bookmakerCount",
            "marketCount",
            "markets",
            "oddsFormat",
            "capturedAt",
            "lastUpdatedAt",
            "fallbackSources",
        })

    _trim_world_cup_market(odds.get("primaryMarket"))
    for market in odds.get("markets") or []:
        _trim_world_cup_market(market)


def _trim_world_cup_market(market: Any) -> None:
    if not isinstance(market, dict):
        return
    _keep_keys(market, {
        "eventId",
        "marketId",
        "marketKey",
        "marketGroupKey",
        "marketType",
        "marketLabel",
        "providerName",
        "sourceKey",
        "capturedAt",
        "lastUpdatedAt",
        "sourceUpdatedAt",
        "bookmakerCount",
        "outcomeCount",
        "outcomes",
        "favoriteOutcomeKey",
        "favoriteAgreement",
        "disagreement",
        "lineSummary",
        "lineSignature",
        "oddsFormat",
        "freshness",
        "overround",
    })
    for outcome in market.get("outcomes") or []:
        _trim_world_cup_outcome(outcome)


def _trim_world_cup_outcome(outcome: Any) -> None:
    if not isinstance(outcome, dict):
        return
    _keep_keys(outcome, {
        "outcomeKey",
        "label",
        "americanOdds",
        "decimalOdds",
        "rawImpliedProbability",
        "marginAdjustedProbability",
        "noVigProbability",
        "medianNoVigProbability",
        "medianAmericanOdds",
        "bestAmericanOdds",
        "worstAmericanOdds",
        "bookmakerCount",
        "point",
        "pointRange",
        "movement",
    })


def _trim_world_cup_context(contexts: Any) -> None:
    if not isinstance(contexts, list):
        return
    for context in contexts:
        if not isinstance(context, dict):
            continue
        profile = context.get("profile")
        if isinstance(profile, dict):
            compact_profile = {
                "displayName": profile.get("displayName"),
                "fifaRank": profile.get("fifaRank"),
            }
            history = profile.get("worldCupHistory")
            if isinstance(history, dict):
                compact_profile["worldCupHistory"] = {
                    "bestFinish": history.get("bestFinish"),
                }
            context["profile"] = {
                key: value for key, value in compact_profile.items()
                if value not in (None, {}, [])
            }
        context.pop("strengthSignals", None)
        context.pop("profileCoverage", None)


def _keep_keys(target: dict[str, Any], allowed: set[str]) -> None:
    for key in list(target.keys()):
        if key not in allowed:
            target.pop(key, None)


def _wc_contract_response(data: dict[str, Any], **meta) -> dict[str, Any]:
    safe_meta = {
        "generatedAt": datetime.now(ZoneInfo("UTC")).isoformat(),
        "warnings": [],
    }
    safe_meta.update(meta)
    return {"data": data, "meta": safe_meta}


def _wc_contract_error(code: str, message: str, *, retryable: bool) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "retryable": retryable,
        },
        "meta": {
            "generatedAt": datetime.now(ZoneInfo("UTC")).isoformat(),
        },
    }


def _error(message, status):
    return jsonify({
        "error": True,
        "message": message,
        "httpStatus": status,
        "retryAfterMs": 30000,
    }), status


def _wc_error(
    match_id,
    code,
    message,
    http_status,
    *,
    status="failed",
    retryable=True,
    data_limitations=None,
):
    body = {
        "matchId": match_id,
        "status": status,
        "error": {
            "code": code,
            "message": message,
            "retryable": retryable,
        },
    }
    if data_limitations:
        body["dataLimitations"] = data_limitations
    return jsonify(body), http_status


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 4311))
    app.run(host="0.0.0.0", port=port, debug=True)
