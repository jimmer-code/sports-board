import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, jsonify, redirect, request, send_from_directory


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
    if request.args.get("view") in {"dashboard", "compact"}:
        result = _dashboard_schedule_response(result)

    if result.get("error"):
        return jsonify(result), result.get("httpStatus", 502)
    return jsonify(result)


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
