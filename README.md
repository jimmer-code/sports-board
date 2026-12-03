# 看球啦 · SportsBoard

[![Live](https://img.shields.io/badge/live-sport.lemonation.cloud-d9622b)](https://sport.lemonation.cloud) [![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

[![看球啦](.github/assets/screenshot.jpg)](https://sport.lemonation.cloud)

像素风的体育看板：NBA、网球、F1 的赛程、直播比分和赛果放在一页里。点开每场比赛能看 NBA 技术统计、网球选手档案、F1 各节成绩；另有 NBA 东西部排名、F1 赛季档案，以及基于 OpenF1 的 F1 实时 Pit Wall（计时塔、赛道位置、双车遥测、进站回场模拟）。

**线上：<https://sport.lemonation.cloud>**

- Flask 后端统一整理 ESPN、OpenF1 等数据源，带磁盘缓存和失败降级；NBA 直播比分用 SSE 推送。
- React + Vite 前端，手绘「像素工坊」8-bit 风格，内置 Fusion Pixel 字体。
- 详细的页面说明、API 和部署方式见下方英文文档。

---

## English

SportsBoard is a Flask + React dashboard for live, upcoming and recent NBA,
tennis and F1 schedules. It also shows per-game detail stats (NBA box scores,
tennis profiles, F1 session results), an NBA conference standings page, and a
full F1 season results archive. Production: <https://sport.lemonation.cloud>.

Flask exposes normalized provider data through the API and serves the Vite
build from `dist/`. The UI uses a hand-built "Pixel Forge" (像素工坊) 8-bit style
with a bundled Fusion Pixel font.

## Pages

- `/` — schedule board. Seven-day window (today−3 … today+3) with date tabs
  (前天/昨天/今天/明天/后天/MM-DD), live/upcoming/final states,
  walkover/retired/postponed outcomes, sport/status/division filters, search,
  grid/list views and a detail modal (NBA box score, tennis profile/career,
  F1 session info). Deep links: `?start=YYYY-MM-DD`, `?detail=<event-id>`,
  `?sport=`, `?q=`, `?mode=list`, `?theme=dark`.
- `/standings` — NBA Eastern/Western conference tables for the current season
  (seed, W-L, win %, games behind, last 10, streak, point differential) with
  playoff / play-in / lottery zones. Refreshes every five minutes.
- `/f1` — F1 season archive: all race weekends with session chips (FP1/FP2/FP3/
  Sprint Quali/Sprint/Quali/Race), winners and podiums, plus driver and
  constructor championship standings. Every completed session's classification
  is kept readable anytime (results are cached on disk for 30 days); clicking a
  session opens the same detail modal as the schedule page.
- `/f1/pitwall` — OpenF1-backed F1 Pit Wall for live sessions and historical
  replay. It includes the 20-car timing tower, location map, dual-driver
  telemetry, deterministic pit-rejoin simulation and the VP398 focus link.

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

### `GET /api/schedule`

```bash
curl "http://127.0.0.1:4311/api/schedule?days=3"
```

Supported query parameters:

- `start`: optional `YYYY-MM-DD`; defaults to today in the requested timezone
- `past`: `0` to `6`; days before today included in the window when `start` is
  omitted (`days=7&past=3` → today−3 … today+3). `start` wins if both are given.
- `days`: total window length, `1` to `7`; defaults to `3`
- `tz`: IANA timezone; defaults to `Asia/Shanghai`
- `sports`: comma-separated list; defaults to `nba,tennis,f1`
- `view=dashboard`: trim per-day payload for the frontend (keeps
  `eventsByDay`, drops the top-level `events` array)

The response includes `days` (each with a `today` flag), `events`,
`eventsByDay`, `sources`, `warnings`, `hasLive`, `requestContext`, and
stale-while-revalidate cache metadata (`cache`, `cacheAge`, `cacheStatus`,
`refreshing`). Unsupported sport keys are reported as source errors.

### `GET /api/live-score-stream`

The schedule page opens an SSE connection for low-latency NBA updates. A
background worker refreshes the current-day ESPN scoreboard every 10 seconds
while games are live and every 30 seconds when idle. The stream sends normalized
same-day events and the browser overlays those updates onto the cached schedule.
If the stream is unavailable, the frontend falls back to a 30-second schedule
request.

Each event carries `status` (`live` / `upcoming` / `final`) plus:

- `outcome`: `null` normally; for special results `walkover`, `retired`,
  `defaulted`, `postponed`, `canceled`, `suspended`, or `delayed`
- `statusDetail`: provider status text (e.g. `Walkover`, `Retired`, `Final`)
- `home` / `away` (`homeTeam` / `awayTeam` too unless trimmed by
  `view=dashboard`) include `winner: true | false | null`

Walkover/retired matches keep empty or partial set scores; consumers should use
`outcome` + `winner` rather than inferring a result from `setsWon` (which stays
`0-0` for a walkover).

### `GET /api/f1/season`

```bash
curl "http://127.0.0.1:4311/api/f1/season?year=2026"
```

Returns all race weekends for the season (round, event id, name, circuit,
venue, weekend + per-session status), race winners and podiums, and the current
driver/constructor championship standings (top 10 each). Season data comes
from the ESPN season scoreboard; the response is cached for 30 minutes and the
underlying results survive restarts because they are stored in the cache dir.

### `GET /api/match-detail`

```bash
curl "http://127.0.0.1:4311/api/match-detail?sport=nba&id=nba-401909936"
curl "http://127.0.0.1:4311/api/match-detail?sport=tennis&id=tennis-13-2026-186480&league=atp"
```

- `sport`: `nba`, `tennis` or `f1`
- `id`: the normalized event id from `/api/schedule` (F1 ids look like
  `f1-<eventId>-<sessionKey>`)
- `league`: tennis only, `atp` or `wta`

NBA responses contain both teams with a per-player box score (`min`, `pts`,
`reb`, `ast`, `stl`, `blk`, `to`, `fg`, `threePt`, `ft`, `plusMinus`, starter /
DNP flags), team stat totals and game leaders. Tennis responses contain both
players' profile (age, hand, height/weight, birthplace, debut year) and career
singles W-L / titles. F1 responses contain the session classification
(position, grid, driver, team, laps, time/gap, points, status) plus circuit and
race summary for practice, qualifying, sprint and race sessions. Errors are
`400` for bad parameters and `502` when the upstream provider fails. Responses
are cached: live 20s, final 6h (F1 final sessions 30 days), upcoming 10min.

### `GET /api/standings`

```bash
curl "http://127.0.0.1:4311/api/standings?sport=nba"
```

Returns the current NBA regular-season Eastern and Western conference tables
(one row per team: seed, W-L, win %, games behind, last 10, streak, point
differential and more), with the season detected automatically (e.g.
`2026-27`, falling back to the previous season when the new one has no games
yet) and a 10-minute cache. Only `sport=nba` is supported for now.

### `GET /api/f1/circuit/<circuitId>.svg`

```bash
curl -I "http://127.0.0.1:4311/api/f1/circuit/601.svg"
```

F1 circuit layout diagrams (SVG) from the ESPN core circuit feed, cached on disk
under `cache/f1_circuits/{circuitId}.svg` and served with a one-year immutable
cache + ETag/304. The F1 session detail response includes `event.circuitId`,
`circuitLength`, `circuitTurns`, `circuitLaps`, `circuitDirection`,
`circuitType` and `circuitMapUrl` so the modal can show the track map.

### F1 Pit Wall APIs

The Pit Wall uses the public OpenF1 JSON API and keeps normalized responses in
`cache/f1_pitwall/`. Historical sessions use a 30-day TTL. Live feeds use an
8-second TTL for race data and a 5-second TTL for car telemetry, with stale
cache fallback during upstream errors.

```bash
curl "http://127.0.0.1:4311/api/f1/pitwall/sessions"
SESSION_KEY=11420  # replace with a key returned by /sessions
curl "http://127.0.0.1:4311/api/f1/pitwall/replay?session_key=${SESSION_KEY}"
curl "http://127.0.0.1:4311/api/f1/pitwall/strategy?session_key=${SESSION_KEY}&driver=1"
curl "http://127.0.0.1:4311/api/f1/pitwall/telemetry?session_key=${SESSION_KEY}&driver_a=1&driver_b=11&lap=42"
curl -X POST http://127.0.0.1:4311/api/f1/pitwall/focus \
  -H 'Content-Type: application/json' \
  -d '{"session_key":"'"${SESSION_KEY}"'","lap":42,"focus_driver":1,"mode":"replay"}'
```

`GET /api/f1/pitwall/strategy` returns the VP398 contract with `ok`, source
(`openf1-live`, `openf1-replay` or `cache`), session state, pit loss estimate,
focused driver, pit-rejoin simulation, top-ten leaderboard and `updated_at`.
`POST /api/f1/pitwall/focus` stores the current session, lap, focused driver,
mode and optional pit-loss override in process memory so the strategy endpoint
and the web console share the same focus.

### `GET /api/logo/<sport>/<abbr>.png`

```bash
curl -I "http://127.0.0.1:4311/api/logo/nba/phi.png"
```

Team logos (`nba`, `nhl`) are proxied through the app and disk-cached
under `cache/logos/{sport}/{abbr}.png`, served with
`Cache-Control: public, max-age=31536000, immutable` and ETag/304 support. On
startup a background thread warms the full ~92-logo set from ESPN and only
downloads missing files, so browsers load logos from this origin instead of the
slow ESPN CDN.

## Data sources & caching

All schedule, detail, standings, F1 results and logo data comes from public ESPN
**JSON APIs** (scoreboard / summary / core / standings). Nothing is scraped from
HTML pages; JSON payloads are normalized server-side and cached.

- NBA, NHL and tennis use ESPN JSON scoreboard endpoints; the season F1 page uses the ESPN
  season scoreboard (`racing/f1/scoreboard?dates=<year>`) plus the F1 core event
  API for session classifications and the F1 standings feed for championships;
  match detail uses the ESPN summary/core APIs; NBA standings use the ESPN
  standings feed.
- F1 Pit Wall uses the free OpenF1 JSON feeds for sessions, drivers, laps,
  stints, pit stops, intervals, positions, race control, car data and location.
- Tennis is limited to Grand Slam singles and ATP 1000 singles matches. ATP and
  WTA scoreboards ignore `dates`, so each refresh fetches one snapshot per tour
  and filters it by the requested window; TBD-vs-TBD bracket placeholders are
  skipped.
- F1 maps ESPN session competitions to FP1/FP2/FP3/Qual/Race/Sprint events. The
  legacy `f1api.dev` calendar chain is kept only as a fallback (public endpoints
  are currently unavailable).
- Caches live under ignored `cache/` storage (production:
  `/var/lib/sports-board/cache`, symlinked as `cache/`) and are pruned after
  seven days, except `cache/logos/` which is treated as static:

  | Data | TTL |
  | --- | --- |
  | Provider day cache | live 30s / within 30 min of tip-off 30s / within 2 min 10s / today+future 300s / past 1800s |
  | `/api/schedule` response | live 30s / upcoming 300s / all-final 1800s |
  | `/api/match-detail` | live 20s / final 6h / upcoming 10min |
  | `/api/standings` | 10min |
  | F1 season calendar | 6h |
  | `/api/f1/season` view | 30min |
  | F1 session results | final 30 days / live 30s / upcoming 10min |
  | F1 Pit Wall historical bundle | 30 days |
  | F1 Pit Wall live bundle | 8s / telemetry 5s |
  | Team logos | disk cache + browser immutable 1 year |

- Cache versions (`ESPN_CACHE_VERSION`, `SCHEDULE_CACHE_VERSION`,
  `MATCH_DETAIL_CACHE_VERSION`, …) must be bumped when cached payload shapes
  change.

## Visual style

- "Pixel Forge / 像素工坊": paper/ink palette, orange accent, square corners,
  hard offset shadows, CRT scanlines, and the bundled
  [Fusion Pixel Font](https://github.com/TakWolf/fusion-pixel-font)
  (`src/assets/fonts/fusion-pixel-12px-zh_hans.woff2`, SIL OFL 1.1 — license text
  in the same directory).
- Light (paper) is the default appearance; `?theme=dark` / the header toggle
  switches to the dark pixel palette (persisted in the `sk-theme-d` cookie).

## Verification

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py \
  cache_maintenance.py cache_store.py match_details.py standings.py logo_cache.py \
  f1_results.py f1_pitwall.py
python3 -m unittest discover -s tests    # 110 offline tests (synthetic payloads)
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=7&past=3&view=dashboard"
curl "http://127.0.0.1:4311/api/schedule?start=2026-11-05&days=1"
curl "http://127.0.0.1:4311/api/standings?sport=nba"
curl "http://127.0.0.1:4311/api/f1/season?year=2026"
curl "http://127.0.0.1:4311/api/match-detail?sport=f1&id=f1-600057427-race"
curl -I "http://127.0.0.1:4311/api/logo/nba/phi.png"
```

The legacy route `/sports-kanban/` redirects to `/`. The maintained frontend
source lives under `src/`; production and direct Flask runs require
`npm run build` first.

## Deployment

Deploy assets (systemd unit, Caddyfile, `deploy.sh`) and credentials live in the
private `ops-hub` repository. Run
`bash ~/ops-hub/deploy/sports-board/deploy.sh`; after the service restarts the
logo warmer logs `[logo-cache] warmed 92/92 ...` within a few seconds. See
`AGENTS.md` for repository rules and `~/ops-hub/deploy/sports-board/SOURCE.md`
for the operational details.

## License

Code: [MIT](LICENSE). The bundled Fusion Pixel font is under the SIL Open Font License.
