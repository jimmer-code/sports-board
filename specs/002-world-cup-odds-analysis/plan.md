# Implementation Plan: World Cup Odds Analysis

**Branch**: `002-world-cup-odds-analysis` | **Date**: 2026-06-11 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/002-world-cup-odds-analysis/spec.md`

**Note**: This plan creates design artifacts only. No implementation code is included in this phase.

## Summary

Add an educational World Cup odds analysis layer to SportsBoard. The implementation path keeps the current Flask schedule service, React/Vite dashboard, local JSON caches, and Asia/Shanghai slate behavior. The v1 design extends World Cup schedule events with optional odds snapshots, implied probabilities, margin-adjusted market probabilities, movement labels, team/history context, explicit data-quality notices, and an on-demand AI explanation for the current match detail data.

The v1 data approach prioritizes no-key collection. The primary odds source is the existing ESPN soccer scoreboard JSON for `soccer/fifa.world`, because it is already compatible with SportsBoard's schedule fetch pattern and currently exposes moneyline odds for World Cup events without an API key. Formal API-key odds providers remain documented fallback options, not the default v1 path. Betting links from source payloads must be discarded and never surfaced.

AI analysis is an independent vertical slice layered on top of the existing detail data. The frontend shows an "AI Analysis" button inside the World Cup match detail panel, then calls a SportsBoard backend endpoint. The backend reads `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, and optional DeepSeek tuning settings from environment variables, assembles a trusted prompt from normalized match data, calls the DeepSeek API, validates the structured response, caches the result by match/data version, and returns only safe plain-language analysis.

## Technical Context

**Language/Version**: Python 3.11+ for backend normalization and `zoneinfo`; JavaScript/React 18 for frontend; Node.js/npm for Vite build.

**Primary Dependencies**: Flask 3.x, httpx, beautifulsoup4/lxml if HTML scraping fallback is needed, DeepSeek OpenAI-compatible Chat Completions over HTTP, React 18, React DOM 18, Vite 6, @vitejs/plugin-react.

**Storage**: Local JSON files under `cache/`, including existing schedule response caches plus new World Cup odds snapshots, source payload caches, ranking/profile snapshots, optional curated historical seed files, and AI analysis response caches. Cache files remain ignored by git and pruneable.

**Testing**: Existing baseline checks plus focused validation for odds parsing, probability math, stale states, API response contract, AI-analysis endpoint states, prompt safety boundaries, cached-result behavior, and frontend visual states. Baseline commands remain `python3 -m py_compile`, dependency import checks, `npm run build`, `/health`, `/api/schedule`, and static asset smoke checks.

**Target Platform**: Local web dashboard served by Flask on macOS/Linux-like environments; Vite dev server remains available for frontend-only development.

**Project Type**: Web application with local backend service and frontend dashboard.

**Performance Goals**: Schedule responses should stay quick from local cache. Odds extraction for World Cup events should not add more than 1 second to a cache miss under normal source availability. Cached live or near-start odds should refresh at most once per minute per schedule date unless the user forces a broader schedule refresh. AI analysis should be on-demand, show loading immediately, reuse cached results when the match data version has not changed, and avoid duplicate provider calls during repeated clicks.

**Constraints**: Preserve the current 1 to 7 day schedule query range, default 3 day dashboard view, default `Asia/Shanghai` timezone, and before-05:00 sports slate behavior. Use no credentialed odds API for v1 unless the no-key source fails and a later feature explicitly opts in. Keep `DEEPSEEK_API_KEY` backend-only. Make `DEEPSEEK_MODEL` configurable and default to `deepseek-v4-pro` when unset. Do not allow frontend-provided arbitrary prompts. Do not display sportsbook bet links, betting CTA, wager instructions, or guaranteed predictions.

**Scale/Scope**: Single local-user dashboard. V1 covers World Cup matches surfaced as `wc` events, primary three-way regulation-time outcome odds when available, optional source-provided open/close movement, local snapshot movement, FIFA ranking context, recent-form/history signals, user-facing data-quality labels, and one AI explanation endpoint per match.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The current `.specify/memory/constitution.md` is still the default placeholder template and contains no enforceable project-specific MUST or SHOULD statements. No constitution violations are identified for this plan.

Post-design re-check: PASS. The design keeps the current project shape, adds no new service boundary, keeps file-based caching, and preserves the product safety boundary from the specification.

## Project Structure

### Documentation (this feature)

```text
specs/002-world-cup-odds-analysis/
├── spec.md
├── research-notes.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api-schedule-world-cup-analysis.md
│   ├── api-wc-ai-analysis.md
│   ├── local-cache-contract.md
│   └── ui-world-cup-analysis.md
└── tasks.md             # Future output from /speckit-tasks
```

### Source Code (repository root)

```text
server.py                    # Existing Flask entrypoint and /api/schedule route
sports_sources.py            # Existing source fetching and event normalization
schedule_response_cache.py   # Existing whole-response stale-while-revalidate cache
wc_ai_analysis.py            # Planned backend AI prompt, DeepSeek call, validation, and cache helpers
cache_maintenance.py         # Existing local cache pruning
requirements.txt             # Python dependencies
package.json                 # npm scripts and frontend dependencies
vite.config.js               # Vite build and dev proxy
index.html                   # Vite HTML entry
src/
├── main.jsx                 # React bootstrap and initial theme setup
├── metadata.jsx             # Sport/team metadata used by UI rendering
├── theme.css                # Theme variables
├── variant-d.css            # Dashboard styles
└── variant-d.jsx            # Dashboard UI and detail panel
public/
├── index.html               # Static fallback entry when dist/ is absent
├── app.jsx                  # Legacy/fallback React bootstrap
├── metadata.jsx             # Legacy/fallback metadata
├── theme.css                # Legacy/fallback theme variables
├── variant-d.css            # Legacy/fallback dashboard styles
└── variant-d.jsx            # Legacy/fallback dashboard UI
cache/
├── schedule_response_*.json # Existing response caches
├── espn_*.json              # Existing per-source caches
├── wc_odds_*.json           # Planned odds source/snapshot caches
├── wc_profile_*.json        # Planned ranking/history/profile caches
└── wc_ai_analysis_*.json    # Planned AI analysis caches by match/data version
```

**Structure Decision**: Keep the current repository-root Flask service and Vite frontend under `src/`. Implement future odds/profile work by extending the existing schedule source and cache modules. Implement AI analysis as a small backend helper module plus a Flask route rather than a separate service. Keep `public/` synchronized with `src/` until the fallback is intentionally retired.

## Complexity Tracking

No constitution violations require justification.

## Phase 0 Research Tasks

- Resolve no-key odds source choice, fallback rules, refresh frequency, and stale labeling.
- Resolve World Cup schedule, team profile, ranking, and historical data sources.
- Resolve odds-to-probability, bookmaker margin removal, and movement calculations.
- Resolve how the World Cup UI presents market probability, context explanation, and data quality.
- Resolve DeepSeek API integration defaults, environment-variable configuration, prompt assembly, output schema, cache behavior, and failure states.
- Resolve responsible-use boundary: no betting advice, no guaranteed prediction, no betting CTA.

## Phase 1 Design Outputs

- [research.md](./research.md): decisions and alternatives for sources, cache, probability math, UI, and safety boundary.
- [data-model.md](./data-model.md): event, odds, probability, movement, analysis, and data quality entities.
- [contracts/api-schedule-world-cup-analysis.md](./contracts/api-schedule-world-cup-analysis.md): additive `/api/schedule` response contract.
- [contracts/api-wc-ai-analysis.md](./contracts/api-wc-ai-analysis.md): backend-only DeepSeek analysis endpoint contract.
- [contracts/local-cache-contract.md](./contracts/local-cache-contract.md): local JSON/cache contracts for odds snapshots and profile data.
- [contracts/ui-world-cup-analysis.md](./contracts/ui-world-cup-analysis.md): World Cup page and detail-panel display contract.
- [quickstart.md](./quickstart.md): validation guide for planning-to-implementation handoff.
