# SportsBoard

SportsBoard is a Flask + React dashboard for live, upcoming, and recent NBA,
MLB, tennis, and F1 schedules. Flask exposes normalized provider data through
`/api/schedule`; the production frontend is built with Vite and served from
`dist/`. The UI uses a hand-built "Pixel Forge" (像素工坊) 8-bit visual style with
a local Fusion Pixel font.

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

For frontend development, start Flask on port `4320` and run `npm run dev` in a
second terminal (`npm run dev` proxies `/api` and `/health` to
`BACKEND_PORT`, default `4320`). On macOS, when a SOCKS proxy is configured via
`ALL_PROXY`, httpx can choke on the `[::1]` entry in `no_proxy`; start Flask with
`env -u no_proxy -u NO_PROXY` in that case.

## API

```bash
curl "http://127.0.0.1:4311/api/schedule?days=3"
```

Supported query parameters:

- `start`: optional `YYYY-MM-DD`; defaults to today in the requested timezone
- `past`: `0` to `6`; number of days before today included in the window when
  `start` is omitted (`days=7&past=3` → today-3 … today+3). `start` wins if both
  are given.
- `days`: total window length, `1` to `7`; defaults to `3`
- `tz`: IANA timezone; defaults to `Asia/Shanghai`
- `sports`: comma-separated list; defaults to `nba,mlb,tennis,f1`
- `view=dashboard`: trim per-day payload for the frontend (keeps
  `eventsByDay`, drops the top-level `events` array)

The response includes `days` (each with a `today` flag), `events`,
`eventsByDay`, `sources`, `warnings`, `hasLive`, `requestContext`, and
stale-while-revalidate cache metadata (`cache`, `cacheAge`, `cacheStatus`,
`refreshing`). Unsupported sport keys are reported as source errors.

Each event carries `status` (`live` / `upcoming` / `final`) plus:

- `outcome`: `null` normally; for special results `walkover`, `retired`,
  `defaulted`, `postponed`, `canceled`, `suspended`, or `delayed`
- `statusDetail`: provider status text (e.g. `Walkover`, `Retired`, `Final`)
- `home` / `away` (`homeTeam` / `awayTeam` too unless trimmed by
  `view=dashboard`) include `winner: true | false | null`

Walkover/retired matches keep empty or partial set scores; consumers should use
`outcome` + `winner` rather than inferring a result from `setsWon` (which stays
`0-0` for a walkover).

### Match detail

```bash
curl "http://127.0.0.1:4311/api/match-detail?sport=nba&id=nba-401909936"
curl "http://127.0.0.1:4311/api/match-detail?sport=tennis&id=tennis-13-2026-186480&league=atp"
```

- `sport`: `nba` or `tennis` (MLB/F1 detail data is not implemented yet)
- `id`: the normalized event id from `/api/schedule`
- `league`: tennis only, `atp` or `wta`

NBA responses contain both teams with a per-player box score (`min`, `pts`,
`reb`, `ast`, `stl`, `blk`, `to`, `fg`, `threePt`, `ft`, `plusMinus`, starter /
DNP flags), team stat totals and game leaders. Tennis responses contain both
players' profile (age, hand, height/weight, birthplace, debut year) and career
singles W-L / titles. Errors are `400` for bad parameters and `502` when the
upstream provider fails. Responses are cached: live 20s, final 6h, upcoming
10min.

### NBA standings

```bash
curl "http://127.0.0.1:4311/api/standings?sport=nba"
```

Returns the current NBA regular-season Eastern and Western conference tables
(one row per team: seed, W-L, win %, games behind, last 10, streak, point
differential and more), with the season detected automatically (e.g.
`2026-27`) and a 10-minute cache. The frontend page lives at `/standings`
(linked from the trophy icon in the schedule header).

### Team logos

```bash
curl -I "http://127.0.0.1:4311/api/logo/nba/phi.png"
```

Team logos are proxied through the app and disk-cached under
`cache/logos/{sport}/{abbr}.png` (NBA/MLB/NHL), served with
`Cache-Control: public, max-age=31536000, immutable`. On startup a background
thread warms the full logo set from ESPN and only downloads missing files, so
the browser loads logos from the same origin instead of the (slow) ESPN CDN.

## Data Sources

- NBA, MLB, NHL, tennis, and F1 use ESPN JSON scoreboard endpoints.
- Tennis is limited to Grand Slam singles and ATP 1000 singles matches. ATP and
  WTA scoreboards ignore `dates`, so each refresh fetches one snapshot per tour
  and filters it by the requested window; TBD-vs-TBD bracket placeholders are
  skipped.
- F1 uses the ESPN season scoreboard (`racing/f1/scoreboard?dates=<year>`, one
  fetch per year, six-hour cache) and maps its session competitions to
  FP1/FP2/FP3/Qual/Race/Sprint events. The legacy `f1api.dev` calendar chain is
  kept only as a fallback (the public endpoints are currently unavailable).
- Cache TTLs: live day 30s, upcoming/today 300s, historical day 1800s, finished
  all-final response window 1800s, F1 season calendar 6h. Provider and
  whole-response caches live under ignored `cache/` storage and are pruned
  after seven days.

## Visual Style

- "Pixel Forge / 像素工坊": paper/ink palette, orange accent, square corners,
  hard offset shadows, CRT scanlines, and the bundled
  [Fusion Pixel Font](https://github.com/TakWolf/fusion-pixel-font)
  (`src/assets/fonts/fusion-pixel-12px-zh_hans.woff2`, SIL OFL 1.1 — license text
  in the same directory).
- Light (paper) is the default appearance; `?theme=dark` / the header toggle
  switches to the dark pixel palette (persisted in the `sk-theme-d` cookie).

## Verification

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py cache_store.py
python3 -m unittest discover -s tests
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=7&past=3&view=dashboard"
curl "http://127.0.0.1:4311/api/schedule?start=2026-11-05&days=1"
```

Pages: `/` is the live/upcoming/recent schedule board and `/standings` is the
NBA Eastern/Western conference table. The legacy route `/sports-kanban/`
redirects to `/`. The maintained frontend source lives under `src/`;
production and direct Flask runs require `npm run build` first.
