# SportsBoard

SportsBoard is a local Flask + React dashboard for a three-day sports schedule view.
It serves a prebuilt Vite frontend from `dist/` and exposes normalized live schedule
data through `/api/schedule`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
npm run build
python3 server.py
```

The default port is `4311`. If it is already in use:

```bash
PORT=4312 python3 server.py
```

Open `http://127.0.0.1:4311/` or the port you selected.

For frontend-only development, run Vite separately:

```bash
npm run dev
```

The Vite dev server proxies `/api` and `/health` to Flask on port `4312`, so start
Flask with `PORT=4312 python3 server.py` when using that mode.

## API

```bash
curl "http://127.0.0.1:4311/api/schedule?days=3"
```

Supported query parameters:

- `start`: optional `YYYY-MM-DD`; defaults to today in the requested timezone
- `days`: `1` to `7`; defaults to `3`
- `tz`: IANA timezone; defaults to `Asia/Shanghai`
- `sports`: comma-separated list; defaults to `nba,mlb,wc,tennis,f1`

The response includes `days`, `events`, `eventsByDay`, `sources`, `warnings`, and
`hasLive`. Events include both the public API names (`homeTeam`, `awayTeam`) and the
frontend card names (`home`, `away`). Schedule responses also include cache metadata:
`cacheStatus`, `cacheAge`, `refreshedAt`, and `refreshing`.

`/api/schedule` uses a whole-response stale-while-revalidate cache. Fresh cache hits
return immediately. Stale hits also return immediately with `cacheStatus: "stale"`
and trigger one per-key background refresh; duplicate requests for the same key share
that refresh instead of starting more external ESPN/F1 fetches.

## Data Sources

- NBA, MLB, NHL, FIFA World Cup, and tennis use ESPN's JSON scoreboard endpoints.
- Tennis includes Grand Slam singles plus ATP 1000 singles matches.
  Lower-tier ATP/WTA tour events are filtered out.
- F1 uses `f1api.dev` first. The original plan's `sportstimes/f1` and
  `f1calendar.com` JSON URLs are still documented as fallbacks, but the plan URL
  currently returns `404`.
- File cache lives under `cache/`, is ignored by git, and is pruned after 7 days.
- Whole schedule response cache also lives under `cache/` and follows the same
  7-day retention.
- Before 05:00 in the selected timezone, the dashboard still treats the previous
  calendar date as today's sports slate.

## Verification

Useful checks:

```bash
python3 -m py_compile server.py sports_sources.py
python3 -c "import flask, httpx, bs4, lxml; print('deps ok')"
npm install
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=1&sports=mlb,f1"
curl -s http://127.0.0.1:4311/ | grep -E "assets/.+\\.js"
```

The legacy route `/sports-kanban/` redirects to `/`.
