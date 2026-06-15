import hashlib
import json
import os
import re
import threading
import time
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
            from wc_jobs import run_task

            record_result = run_task("request:record_schedule_response", trigger="request", payload=result)
            refresh_result = run_task("request:refresh_polymarket_events", trigger="request")
            if record_result.get("status") == "failed" or refresh_result.get("status") == "failed":
                result.setdefault("warnings", []).append("World Cup database sync could not persist the current schedule response.")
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
    from wc_jobs import run_task

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    scope = str(body.get("scope") or "").strip() or "all_safe"
    force = bool(body.get("force") is True)
    result = run_task(f"sync:{scope}", trigger="request", options={"force": force} if force else {})
    if result.get("status") == "running":
        return jsonify(_wc_contract_response({
            "syncRunId": (result.get("related") or {}).get("syncRunId"),
            "status": "running",
            "scope": scope,
        })), 409
    if result.get("status") == "failed":
        error = result.get("error") or {}
        error_code = "invalid_scope" if error.get("code") == "invalid_task" else (error.get("code") or "sync_failed")
        status = 400 if error_code == "invalid_scope" else 502
        return jsonify(_wc_contract_error(error_code, error.get("message") or "World Cup sync failed.", retryable=error.get("retryable", True))), status
    raw = result.get("raw") or {}
    return jsonify(_wc_contract_response({
        "syncRunId": (result.get("related") or {}).get("syncRunId"),
        "status": "running" if result.get("status") == "running" else result.get("status", "success"),
        "scope": scope,
        "result": raw.get("result") if isinstance(raw, dict) else result.get("summary"),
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
    from wc_fotmob import maybe_sync_fotmob_matchday_cache
    from wc_player_i18n import batch_resolve_zh

    initialize_database()
    with get_connection() as conn:
        maybe_sync_fotmob_matchday_cache(conn, match_id)
        match = get_match(conn, match_id)
    if not match:
        return jsonify(_wc_contract_error("not_found", "World Cup match was not found.", retryable=False)), 404

    # Resolve Chinese player names once per match so the lineup + goals
    # section can read displayNameZh. Cached in player_name_i18n.
    _attach_player_chinese_names(match, batch_resolve_zh=batch_resolve_zh)
    return jsonify(_wc_contract_response({"match": match}))


def _attach_player_chinese_names(match, *, batch_resolve_zh) -> None:
    """Walk the match payload and stamp `displayNameZh` onto every player.

    Operates in place on the dict returned by `get_match`. Players that
    already have a Chinese name (e.g. the lineup was synced from a source
    that provides native names) are left alone; the rest are resolved
    against the i18n cache and Wikidata on a cache miss.
    """
    pairs: list[tuple[str, str]] = []
    targets: list[tuple[dict, str]] = []

    def _enqueue(player):
        if not player or not player.get("displayName") or player.get("displayNameZh"):
            return
        pid = player.get("playerId")
        if not pid:
            return
        pid_text = str(pid)
        # De-dup: we still call batch_resolve_zh for missing, but the helper
        # de-dupes internally on the (id, name) pair.
        pairs.append((pid_text, str(player["displayName"])))
        targets.append((player, pid_text))

    for lineup in match.get("lineups") or []:
        for player in (lineup.get("starters") or []) + (lineup.get("bench") or []):
            _enqueue(player)

    recap = match.get("matchRecap") or {}
    for event in recap.get("events") or []:
        _enqueue(event.get("player"))
        _enqueue(event.get("assist"))
        sub = event.get("substitution") or {}
        _enqueue(sub.get("in"))
        _enqueue(sub.get("out"))
    for player in recap.get("topThreePlayers") or []:
        _enqueue(player)

    if not targets:
        return

    from wc_database import get_connection
    with get_connection() as conn:
        zh_by_id = batch_resolve_zh(conn, "fotmob", pairs)

    for player, pid in targets:
        zh = zh_by_id.get(pid)
        if zh:
            player["displayNameZh"] = zh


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


@app.route("/api/world-cup/prediction-archives")
def api_world_cup_prediction_archives():
    from wc_database import get_connection, initialize_database, list_score_prediction_archives

    try:
        limit = int(request.args.get("limit", 20))
    except ValueError:
        return jsonify(_wc_contract_error("invalid_request", "limit must be an integer.", retryable=False)), 400
    final_only = str(request.args.get("finalOnly") or request.args.get("actualOnly") or "").strip().lower() in {"1", "true", "yes"}
    initialize_database()
    with get_connection() as conn:
        payload = list_score_prediction_archives(conn, limit=limit, final_only=final_only)
    return jsonify(_wc_contract_response({"predictionArchives": payload}))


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
            elif item_type == "baseline":
                yield emit("baseline", item)
            elif item_type == "provider_error":
                yield emit("provider_error", item.get("data") or {})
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
    from wc_polymarket import (
        TEAM_NAME_ALIASES,
        POLYMARKET_GAMES_PATH,
        POLYMARKET_SPORTS_URL,
        build_match_signal_summary,
        fetch_world_cup_events,
        group_events_by_match,
    )
    from sports_sources import find_world_cup_event_by_id

    # ── 2-hour file cache ──
    cache_key = f"polymarket_summary_v4_{match_id}"
    POLY_CACHE_TTL = 2 * 3600
    cached = _read_poly_cache(cache_key)
    if cached and _cache_age_seconds(cached) <= POLY_CACHE_TTL:
        payload = cached["data"]
        payload.setdefault("_cache", {})["age"] = int(_cache_age_seconds(cached))
        return jsonify(_wc_contract_response({"polymarket": payload}))

    payload: dict[str, Any] = {
        "status": "no_data",
        "signals": [],
        "candidates": [],
        "summary": _polymarket_no_data_summary(POLYMARKET_SPORTS_URL + POLYMARKET_GAMES_PATH),
    }

    # Sports-page data is the only source for this endpoint. Do not fall back
    # to DB-mapped Gamma/CLOB data; stale derivative mappings are too easy to
    # mistake for 90-minute moneyline markets.
    try:
        raw_events = fetch_world_cup_events()
        groups = group_events_by_match(raw_events)
        espn_event = find_world_cup_event_by_id(match_id)
        match_slug = None
        if espn_event:
            home_tokens = _polymarket_match_tokens(espn_event.get("homeTeam") or {}, TEAM_NAME_ALIASES)
            away_tokens = _polymarket_match_tokens(espn_event.get("awayTeam") or {}, TEAM_NAME_ALIASES)
            for key in groups:
                if _any_token_in_text(home_tokens, key) and _any_token_in_text(away_tokens, key):
                    match_slug = key
                    break
            if not match_slug:
                for key, evts in groups.items():
                    title = _norm(evts[0].get("title", "")) if evts else ""
                    if _any_token_in_text(home_tokens, title) and _any_token_in_text(away_tokens, title):
                        match_slug = key
                        break

        if match_slug and match_slug in groups:
            summary = build_match_signal_summary(groups[match_slug])
            payload["summary"] = summary
            payload["status"] = "live_sports_page"
    except Exception:
        payload["status"] = "provider_error"

    # ── Write cache before returning ──
    if payload.get("summary") is not None:
        _write_poly_cache(cache_key, payload, POLY_CACHE_TTL)

    return jsonify(_wc_contract_response({"polymarket": payload}))


POLY_CACHE_DIR = Path(__file__).resolve().parent / "cache"


def _poly_cache_path(key: str) -> Path:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    safe = re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)
    return POLY_CACHE_DIR / f"poly_{safe}_{digest}.json"


def _read_poly_cache(key: str) -> dict[str, Any] | None:
    path = _poly_cache_path(key)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_poly_cache(key: str, data: Any, ttl: int) -> None:
    POLY_CACHE_DIR.mkdir(exist_ok=True)
    path = _poly_cache_path(key)
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(
        json.dumps({"createdAt": time.time(), "ttl": ttl, "data": data}, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _cache_age_seconds(payload: dict[str, Any]) -> float:
    return time.time() - float(payload.get("createdAt", 0))


def _norm(value: str) -> str:
    import re
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (value or "").lower())).strip()


def _polymarket_match_tokens(team: dict[str, Any], aliases: dict[str, set[str]]) -> set[str]:
    tokens: set[str] = set()
    values = [
        team.get("code"),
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
