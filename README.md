# SportsBoard

SportsBoard is a Flask + React dashboard for live and upcoming NBA, MLB, tennis,
F1, and optional NHL schedules. Flask exposes normalized provider data through
`/api/schedule`; the production frontend is built with Vite and served from
`dist/`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
npm run build
python3 server.py
```

The default port is `4311`. Open `http://127.0.0.1:4311/` after the frontend
build completes. To use another port:

```bash
PORT=4312 python3 server.py
```

For frontend development, start Flask on port `4312` and run `npm run dev` in a
second terminal. Vite proxies `/api` and `/health` to Flask.

## API

```bash
curl "http://127.0.0.1:4311/api/schedule?days=3"
```

Supported query parameters:

- `start`: optional `YYYY-MM-DD`; defaults to today in the requested timezone
- `days`: `1` to `7`; defaults to `3`
- `tz`: IANA timezone; defaults to `Asia/Shanghai`
- `sports`: comma-separated list; defaults to `nba,mlb,tennis,f1`

The response includes `days`, `events`, `eventsByDay`, `sources`, `warnings`,
`hasLive`, and stale-while-revalidate cache metadata. Unsupported sport keys are
reported as source errors.

## Data Sources

- NBA, MLB, NHL, and tennis use ESPN JSON scoreboard endpoints.
- Tennis is limited to Grand Slam singles and ATP 1000 singles matches.
- F1 uses `f1api.dev`, with the existing static calendar URLs as fallbacks.
- Provider and whole-response caches live under ignored `cache/` storage and are
  pruned after seven days.

## Verification

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py cache_store.py
python3 -m unittest discover -s tests
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=1&sports=mlb,f1"
```

The legacy route `/sports-kanban/` redirects to `/`. The maintained frontend
source lives under `src/`; production and direct Flask runs require `npm run
build` first.
