import os
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, jsonify, redirect, request, send_from_directory


DEFAULT_SPORTS = ("nba", "mlb", "wc", "tennis", "f1", "nhl")
MAX_DAYS = 7

app = Flask(__name__, static_folder="public", static_url_path="")


@app.route("/")
def index():
    return send_from_directory("public", "index.html")


@app.route("/sports-kanban/")
def legacy_redirect():
    return redirect("/", code=302)


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/schedule")
def api_schedule():
    from sports_sources import fetch_schedule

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

    result = fetch_schedule(
        start=start,
        days=days,
        timezone_name=timezone_name,
        sports=sports,
    )
    if result.get("error"):
        return jsonify(result), result.get("httpStatus", 502)
    return jsonify(result)


@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory("public", filename)


def _error(message, status):
    return jsonify({
        "error": True,
        "message": message,
        "httpStatus": status,
        "retryAfterMs": 30000,
    }), status


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 4311))
    app.run(host="0.0.0.0", port=port, debug=True)
