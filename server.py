import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Response, Flask, jsonify, redirect, request, send_file, send_from_directory, stream_with_context


DEFAULT_SPORTS = ("nba", "tennis", "f1")
MAX_DAYS = 7
MAX_PAST_DAYS = 6
ROOT_DIR = Path(__file__).resolve().parent
DIST_DIR = ROOT_DIR / "dist"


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


def _logo_warmer_enabled() -> bool:
    if os.environ.get("SPORTSBOARD_LOGO_WARM", "1").strip().lower() in {"0", "false", "no", "off"}:
        return False
    # Tests import this module; never start background downloads from a test run.
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return False
    return True


def _start_logo_warmer() -> None:
    try:
        from logo_cache import start_warm_thread

        start_warm_thread()
    except Exception as exc:  # warming is best-effort and must not break startup
        print(f"[logo-cache] warm thread failed to start: {exc}", flush=True)


if _logo_warmer_enabled():
    _start_logo_warmer()


def _start_live_score_worker() -> None:
    if "unittest" in sys.modules or "pytest" in sys.modules:
        return
    try:
        from live_scores import start_worker

        start_worker()
    except Exception as exc:  # live updates are best-effort at startup
        print(f"[live-scores] worker failed to start: {exc}", flush=True)


_start_live_score_worker()


@app.route("/")
def index():
    return send_from_directory(DIST_DIR, "index.html")


@app.route("/standings", strict_slashes=False)
def standings_page():
    return send_from_directory(DIST_DIR, "index.html")


@app.route("/f1", strict_slashes=False)
def f1_page():
    return send_from_directory(DIST_DIR, "index.html")


@app.route("/f1/pitwall", strict_slashes=False)
def f1_pitwall_page():
    return send_from_directory(DIST_DIR, "index.html")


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

    try:
        past = int(request.args.get("past", 0))
    except ValueError:
        return _error("past must be an integer between 0 and 6", 400)
    if past < 0 or past > MAX_PAST_DAYS:
        return _error("past must be an integer between 0 and 6", 400)

    sports_arg = request.args.get("sports", ",".join(DEFAULT_SPORTS))
    sports = [item.strip().lower() for item in sports_arg.split(",") if item.strip()]
    if not sports:
        return _error("sports must include at least one sport key", 400)

    try:
        result = get_schedule_response(
            start=start,
            days=days,
            timezone_name=timezone_name,
            sports=sports,
            past=past,
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    if request.args.get("view") in {"dashboard", "compact"}:
        result = _dashboard_schedule_response(result)
    if result.get("error"):
        return jsonify(result), result.get("httpStatus", 502)
    return jsonify(result)


@app.route("/api/live-score-stream")
def api_live_score_stream():
    from live_scores import current_revision, encode_sse, get_snapshot, wait_for_update

    @stream_with_context
    def stream():
        revision = current_revision()
        yield encode_sse(get_snapshot())
        while True:
            next_revision, snapshot = wait_for_update(revision)
            if next_revision == revision:
                yield ": heartbeat\n\n"
                continue
            revision = next_revision
            yield encode_sse(snapshot)

    response = Response(stream(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return response


@app.route("/api/match-detail")
def api_match_detail():
    from match_details import MatchDetailError, get_match_detail

    try:
        result = get_match_detail(
            sport=request.args.get("sport", ""),
            event_id=request.args.get("id", ""),
            league=request.args.get("league", "atp"),
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    except MatchDetailError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/api/standings")
def api_standings():
    from standings import StandingsError, get_standings

    try:
        result = get_standings(request.args.get("sport", "nba"))
    except ValueError as exc:
        return _error(str(exc), 400)
    except StandingsError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/api/logo/<sport>/<abbr>.png")
def api_logo(sport: str, abbr: str):
    from logo_cache import LOGO_CACHE_CONTROL, LOGO_MAX_AGE, LogoFetchError, get_logo_file

    try:
        path = get_logo_file(sport, abbr)
    except ValueError as exc:
        return _no_store_error(str(exc), 400)
    except LogoFetchError as exc:
        return _no_store_error(str(exc), 404)
    response = send_file(str(path), mimetype="image/png", conditional=True, max_age=LOGO_MAX_AGE)
    response.headers["Cache-Control"] = LOGO_CACHE_CONTROL
    return response


@app.route("/api/f1/season")
def api_f1_season():
    from f1_results import F1ResultsError, get_f1_season

    try:
        result = get_f1_season(
            year=request.args.get("year"),
            timezone_name=request.args.get("tz", "Asia/Shanghai"),
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    except F1ResultsError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/api/f1/circuit/<circuit_id>.svg")
def api_f1_circuit(circuit_id: str):
    from f1_results import CIRCUIT_SVG_CACHE_CONTROL, CIRCUIT_SVG_MAX_AGE, F1ResultsError, get_circuit_svg

    try:
        path = get_circuit_svg(circuit_id)
    except ValueError as exc:
        return _no_store_error(str(exc), 400)
    except F1ResultsError as exc:
        return _no_store_error(str(exc), 404)
    response = send_file(str(path), mimetype="image/svg+xml", conditional=True, max_age=CIRCUIT_SVG_MAX_AGE)
    response.headers["Cache-Control"] = CIRCUIT_SVG_CACHE_CONTROL
    return response


@app.route("/api/f1/pitwall/sessions")
def api_f1_pitwall_sessions():
    from f1_pitwall import PitwallError, get_sessions

    try:
        result = get_sessions(year=request.args.get("year"))
    except ValueError as exc:
        return _error(str(exc), 400)
    except PitwallError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/api/f1/pitwall/replay")
def api_f1_pitwall_replay():
    from f1_pitwall import PitwallError, get_replay

    try:
        result = get_replay(session_key=request.args.get("session_key"))
    except ValueError as exc:
        return _error(str(exc), 400)
    except PitwallError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/api/f1/pitwall/telemetry")
def api_f1_pitwall_telemetry():
    from f1_pitwall import PitwallError, get_telemetry

    try:
        result = get_telemetry(
            session_key=request.args.get("session_key"),
            driver_a=request.args.get("driver_a"),
            driver_b=request.args.get("driver_b"),
            lap=request.args.get("lap"),
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    except PitwallError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.post("/api/f1/pitwall/focus")
def api_f1_pitwall_focus():
    from f1_pitwall import set_focus

    try:
        result = set_focus(request.get_json(silent=True) or {})
    except ValueError as exc:
        return _error(str(exc), 400)
    return jsonify({"ok": True, **result})


@app.route("/api/f1/pitwall/strategy")
def api_f1_pitwall_strategy():
    from f1_pitwall import PitwallError, get_strategy

    try:
        result = get_strategy(
            session_key=request.args.get("session_key"),
            driver=request.args.get("driver"),
            lap=request.args.get("lap"),
            pit_loss_seconds=request.args.get("pit_loss_seconds"),
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    except PitwallError as exc:
        return _error(str(exc), 502)
    return jsonify(result)


@app.route("/<path:filename>")
def static_files(filename):
    response = send_from_directory(DIST_DIR, filename)
    if filename.startswith("assets/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


def _dashboard_schedule_response(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("error"):
        return result
    result.pop("events", None)
    result["view"] = "dashboard"
    for events in (result.get("eventsByDay") or {}).values():
        if not isinstance(events, list):
            continue
        for event in events:
            if isinstance(event, dict):
                event.pop("homeTeam", None)
                event.pop("awayTeam", None)
    return result


def _error(message: str, status: int):
    return jsonify({
        "error": True,
        "message": message,
        "httpStatus": status,
        "retryAfterMs": 30000,
    }), status


def _no_store_error(message: str, status: int):
    response, status_code = _error(message, status)
    response.headers["Cache-Control"] = "no-store"
    return response, status_code


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 4311))
    app.run(host="0.0.0.0", port=port, debug=True)
