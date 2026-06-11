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

## World Cup Odds And AI Configuration

World Cup odds analysis uses the existing no-key ESPN World Cup scoreboard data
when odds are present. It converts odds into market probabilities for educational
context only. SportsBoard does not show sportsbook links, betting CTAs, stake
suggestions, "sure win" language, or guaranteed predictions.

The optional AI analysis button is backend-only. Configure these environment
variables on the Flask process, never in frontend code:

- `DEEPSEEK_API_KEY`: required for live AI analysis
- `DEEPSEEK_MODEL`: optional model id, defaults to `deepseek-v4-pro`
- `DEEPSEEK_BASE_URL`: optional, defaults to `https://api.deepseek.com`
- `DEEPSEEK_AI_CACHE_TTL_SECONDS`: optional, defaults to `1800`
- `DEEPSEEK_TIMEOUT_SECONDS`: optional, defaults to `30`
- `DEEPSEEK_THINKING`: optional, `enabled` or `disabled`, defaults to `disabled`
- `DEEPSEEK_REASONING_EFFORT`: optional, defaults to `high`

The frontend calls only SportsBoard endpoints such as
`/api/wc/matches/<id>/ai-analysis`. It never sends arbitrary prompts and never
receives the DeepSeek API key.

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
- World Cup odds, when ESPN exposes them, are normalized into probabilities and
  cached locally under `cache/`. Missing or stale odds are shown as data-quality
  states instead of confident predictions.
- World Cup team context starts from curated local seeds in `data/wc/` and can be
  refreshed or expanded later without blocking schedule display.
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

`src/variant-d.jsx` and `src/variant-d.css` are the Vite dashboard sources.
`public/variant-d.jsx` and `public/variant-d.css` remain intentional static
fallback mirrors for running the app before `dist/` exists, so World Cup UI
changes should be kept in sync across both locations.
