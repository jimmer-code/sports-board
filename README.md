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

World Cup odds analysis uses optional multi-bookmaker data from The Odds API when
`ODDS_API_KEY` or `ODDS_API_KEYS` is configured on the Flask backend. It falls back to the existing
no-key ESPN World Cup scoreboard data, or to clear missing-odds states when no
odds are available. SportsBoard converts odds into market probabilities for
educational context only. It does not show sportsbook links, betting CTAs, stake
suggestions, "sure win" language, or guaranteed predictions.

Optional backend-only odds environment variables:

- `ODDS_API_KEY`: enables The Odds API as the primary multi-bookmaker source
- `ODDS_API_KEYS`: optional comma/space-separated fallback keys; quota/auth failures try the next key
- `ODDS_API_SPORT_KEY`: optional, defaults to `soccer_fifa_world_cup`
- `ODDS_API_REGIONS`: optional, defaults to `us`
- `ODDS_API_BOOKMAKERS`: optional comma-separated provider filter; overrides regions
- `ODDS_API_MARKETS`: optional, defaults to `h2h,spreads,totals`
- `ODDS_API_ODDS_FORMAT`: optional, defaults to `american`
- `ODDS_API_CACHE_TTL_SECONDS`: optional, defaults to `21600`; shared backend cache duration for live odds payloads
- `ODDS_API_TIMEOUT_SECONDS`: optional, defaults to `10`

For local development, `python3 server.py` reads `.env` from the repository root.
Keep provider keys in `.env` only; the file is ignored by git.
Local development uses real provider responses only. Do not configure
demo odds payloads; if The Odds API is unavailable, SportsBoard should display
the real fallback/error state.

When multi-bookmaker odds are available, World Cup match details show bookmaker
count, market count, median and mean no-vig probabilities, source ranges,
favorite agreement, disagreement labels, and separate market cards for result,
spread/handicap, and total-goals markets.

World Cup database-backed detail and prediction APIs initialize a local SQLite
database at `instance/sportsboard.sqlite3` by default. The `instance/` directory
is ignored by git. Useful local checks:

```bash
curl "http://127.0.0.1:4311/api/world-cup/status"
curl -X POST "http://127.0.0.1:4311/api/world-cup/sync" \
  -H "Content-Type: application/json" \
  -d '{"scope":"all_safe","force":false}'
```

The optional AI explanation endpoint is backend-only. Configure these
environment variables on the Flask process, never in frontend code:

- `DEEPSEEK_API_KEY`: required for live AI analysis
- `DEEPSEEK_MODEL`: optional model id, defaults to `deepseek-v4-pro`
- `DEEPSEEK_BASE_URL`: optional, defaults to `https://api.deepseek.com`
- `DEEPSEEK_AI_CACHE_TTL_SECONDS`: optional, defaults to `1800`
- `DEEPSEEK_TIMEOUT_SECONDS`: optional, defaults to `30`
- `DEEPSEEK_THINKING`: optional, `enabled` or `disabled`, defaults to `enabled`
- `DEEPSEEK_REASONING_EFFORT`: optional, defaults to `high`

The frontend calls only SportsBoard endpoints such as
`/api/world-cup/matches/<id>/prediction/explanation`. It never sends arbitrary
prompts and never receives the DeepSeek API key. Scorelines and probabilities
come from the local model output, not from AI.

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
- World Cup odds use The Odds API when `ODDS_API_KEY` is configured; provider
  responses are cached locally under `cache/wc_odds_api_*.json` and quota metadata
  is surfaced in the backend source summary when available.
- ESPN World Cup odds remain the fallback source. Missing, stale, partial, limited,
  or conflicting odds are shown as data-quality states instead of confident
  predictions.
- World Cup team context starts from curated local seeds in `data/wc/`. The
  `team_profile_coverage.json` manifest tracks all 48 qualified teams and their
  ranking, recent-form, history, core-player, injury, and style-tag coverage gaps.
- Tennis includes Grand Slam singles plus ATP 1000 singles matches.
  Lower-tier ATP/WTA tour events are filtered out.
- F1 uses `f1api.dev` first. The original plan's `sportstimes/f1` and
  `f1calendar.com` JSON URLs are still documented as fallbacks, but the plan URL
  currently returns `404`.
- File cache lives under `cache/`, is ignored by git, and is pruned after 7 days.
- Whole schedule response cache also lives under `cache/` and follows the same
  7-day retention.
- The dashboard uses the selected timezone's calendar day as today; after 00:00,
  the next date becomes today.

## Verification

Useful checks:

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py wc_odds.py wc_profiles.py wc_match_analysis.py wc_ai_analysis.py
python3 -c "import flask, httpx, bs4, lxml; print('deps ok')"
python3 -m unittest discover -s tests
npm install
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=1&sports=mlb,f1"
curl -s http://127.0.0.1:4311/ | grep -E "assets/.+\\.js"
```

For local multi-market odds validation, start Flask with real backend keys in
`.env`:

```bash
PORT=4311 python3 server.py
curl "http://127.0.0.1:4311/api/schedule?sports=wc&days=3&tz=Asia/Shanghai"
```

The legacy route `/sports-kanban/` redirects to `/`.

`src/variant-d.jsx` and `src/variant-d.css` are the Vite dashboard sources.
`public/variant-d.jsx` and `public/variant-d.css` remain intentional static
fallback mirrors for running the app before `dist/` exists, so World Cup UI
changes should be kept in sync across both locations.

## Documentation

- [`docs/score-prediction-archive.md`](docs/score-prediction-archive.md) — how the score prediction pipeline works end-to-end, why the gold trophy card sometimes shows 0% accuracy, and how to recover missing archives. Read this before touching anything in `wc_predictions.py` or `scripts/auto_predict_upcoming.py`.
- [`AGENTS.md`](AGENTS.md) — operator rules (local data policy, retired dependencies, deploy workflow links).
