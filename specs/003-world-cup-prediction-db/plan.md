# Implementation Plan: World Cup Prediction Database and Score Forecasting

**Branch**: `003-world-cup-prediction-db` | **Date**: 2026-06-12 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/003-world-cup-prediction-db/spec.md`

**Note**: This plan creates design artifacts only. No implementation code is included in this phase.

## Summary

Evolve the existing World Cup module from World Cup-specific local JSON/cache persistence into a small local database that can store tournament teams, schedule, bookmaker odds, Polymarket prediction-market signals, team profiles, injuries, lineups, tactics, model inputs, score prediction results, AI judgement cache, source metadata, and sync audit history. The first user-visible release includes the database, compliant provider sync, team/match APIs, bookmaker odds, availability/lineup/tactical status, deterministic baseline prediction, source-constrained AI score judgement, and existing detail-panel UI; Polymarket is now the P2 implementation slice for richer prediction-market signals. The plan keeps the current Flask service and React/Vite SportsBoard UI shape, adds database-backed World Cup API resources, and preserves the current schedule experience with visible provider error states when real provider data is missing.

The score forecast is source-constrained and AI-assisted. SportsBoard derives expected goals, scoreline matrix, outcome probabilities, and baseline score alternatives from stored model inputs such as no-vig bookmaker priors, xG-like goal-strength features when available, FIFA/Elo/SPI-like team ratings, recent form, injuries, lineup, tactical adjustments, and Polymarket signals when available. AI receives only the backend-assembled context and may choose the final primary score plus possible upset score, but it cannot invent probabilities, lineups, injuries, tactical facts, odds, or Polymarket facts. If the AI provider is unavailable or fails safety validation, the deterministic baseline remains the explicit fallback. Polymarket is integrated as a separate read-only prediction-market signal through official public APIs, not as bookmaker odds and not as a trading or betting product.

## Technical Context

**Language/Version**: Python 3.11+ for Flask backend, database access, sync, and model calculations; JavaScript/React 18 for frontend; Node.js/npm for Vite build.

**Primary Dependencies**: Flask 3.x, httpx, Python stdlib `sqlite3`, React 18, React DOM 18, Vite 6, @vitejs/plugin-react. Existing DeepSeek/OpenAI-compatible AI helper patterns may be reused for source-constrained score judgement and analyst narrative, never for unsupported facts or arbitrary frontend prompts.

**Storage**: SQLite database for World Cup module state, defaulting to a local untracked application/instance path such as `instance/sportsboard.sqlite3`. Use a migration metadata table and SQL migrations under repository source control; do not store reusable World Cup provider payload JSON in `data/`, `cache/`, or docs. Existing non-durable HTTP response caches may remain for other sports and transient provider behavior, but new World Cup durable state is database-backed.

**Testing**: Existing baseline checks plus focused pytest coverage for database migration, repositories, provider sync with synthetic test-only payloads, source/freshness metadata, sync audit, compliant provider/scraping policy, Polymarket normalization/mapping, prediction data sufficiency, score matrix math, source-constrained AI judgement and upset-watch safety, API contracts, frontend states, and `src/`/`public/` parity. Baseline commands remain `python3 -m py_compile`, pytest, `npm run build`, `/health`, and browser inspection when UI is implemented.

**Target Platform**: Local single-user SportsBoard dashboard served by Flask on macOS/Linux-like environments; Vite dev server remains available for frontend-only development.

**Project Type**: Web application with local backend service and frontend dashboard.

**Performance Goals**: World Cup API reads should be local database reads with p95 under 100ms on a local development machine for team list, match list, match detail, and cached prediction reads over the 48-team/104-match tournament data set. Provider sync should be explicit or freshness-gated, record audit metadata, and avoid duplicate concurrent syncs for the same provider scope. Prediction generation should reuse cached model input/result versions and avoid duplicate AI judgement/explanation calls.

**Constraints**: Preserve the current 1 to 7 day schedule query range, default 3 day dashboard view, default `Asia/Shanghai` timezone, and before-05:00 sports slate behavior from the existing SportsBoard schedule flow. Local runs must use real provider data only; if credentials are unavailable or quota-limited, show real provider error or unavailable states. Injury, lineup, and tactical data must come from compliant provider APIs or explicitly reviewed public sources; the first implementation may use a daily backend sync job plus manual refresh and must not include anti-detection or terms-bypassing scraping. Keep all provider keys backend-only. Do not display bet links, wager instructions, betting calls to action, affiliate links, or guaranteed prediction language. Polymarket integration is read-only market data and must not include trading flows.

**Scale/Scope**: Single local-user dashboard. Scope is World Cup module only: 48 teams, 104 tournament matches, compliant provider odds/markets where available, local model outputs, AI judgement/analyst cache, and detail-panel UI additions. Polymarket is P2. No account system, multi-user data sharing, hosted database, or cross-sport migration.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The current `.specify/memory/constitution.md` remains the default placeholder template and contains no enforceable project-specific MUST or SHOULD statements. No constitution violations are identified.

Post-design re-check: PASS. The design keeps the existing Flask and React project shape, limits persistence changes to the World Cup module, avoids new external service boundaries, preserves backend-only credentials, and treats gambling-adjacent data as educational market context only.

## Project Structure

### Documentation (this feature)

```text
specs/003-world-cup-prediction-db/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── api-world-cup-database.md
│   ├── api-world-cup-predictions.md
│   ├── provider-sync-contract.md
│   └── ui-world-cup-detail.md
└── tasks.md
```

### Source Code (repository root)

```text
server.py                         # Existing Flask entrypoint; add World Cup DB APIs
sports_sources.py                 # Existing schedule/provider normalization; keep real provider behavior
wc_database.py                    # Planned SQLite connection, migrations, metadata, transactions
wc_sync.py                        # Planned sync orchestration and audit records
wc_team_profiles.py               # Planned team/profile normalization and coverage validation
wc_bookmaker_odds.py               # Planned bookmaker odds sync, normalization, no-vig math, and DB writes
wc_polymarket.py                  # Planned official Polymarket public API client/normalizer
wc_predictions.py                 # Planned model input assembly and score forecast calculations
wc_ai_analysis.py                 # Existing/planned AI helper for source-constrained judgement, explanations, and cache
wc_match_analysis.py              # Existing analysis helpers to adapt to database-backed inputs
migrations/
└── world_cup/
    ├── 001_foundation.sql        # Schema migrations, sync runs, source records
    ├── 002_match_schedule.sql    # World Cup teams, aliases, matches, and team mapping
    ├── 003_team_profiles.sql     # Strength, availability, lineup, and tactics tables
    ├── 004_bookmaker_odds.sql    # Bookmaker odds snapshots and derived market prior tables
    ├── 005_predictions_ai.sql    # Model input, prediction result, and AI judgement/explanation cache tables
    ├── 006_polymarket.sql        # Initial Polymarket placeholders when already applied locally
    ├── 008_polymarket_p2.sql     # P2 Polymarket events, markets, token prices, and mapping candidates
    └── 007_indexes.sql           # Query indexes for p95 read targets
tests/
├── test_wc_database.py
├── test_wc_sync.py
├── test_wc_polymarket.py
├── test_wc_predictions.py
├── test_world_cup_ai_analysis.py
└── test_world_cup_api_contracts.py
src/
├── variant-d.jsx                 # Existing dashboard/detail panel
├── variant-d.css
└── metadata.jsx
public/
├── variant-d.jsx                 # Existing fallback copy, kept in sync while required
├── variant-d.css
└── metadata.jsx
```

**Structure Decision**: Keep the repository-root Flask service and existing Vite/React dashboard. Add small Python modules beside existing World Cup helpers rather than creating a separate backend package. Use SQLite through a thin local data-access layer, because the app is local and single-user. Keep `src/` and `public/` synchronized until the fallback frontend is intentionally retired. Migration checksums are applied after each migration file is committed to the local database, so later story slices use new numbered migration files rather than editing a previously applied migration.

**Existing World Cup Path Integration**: Preserve `sports_sources.py` as the real-provider schedule fetch/normalization boundary for ESPN/FIFA-derived schedule data, and keep `/api/schedule` as the first-release dashboard/list source. Route World Cup durable detail reads through the database-backed `/api/world-cup/*` APIs. During implementation, `sports_sources.py` should write normalized World Cup schedule updates through the World Cup sync/repository layer instead of creating durable World Cup JSON state. Keep `wc_match_analysis.py` as a compatibility adapter while existing detail-panel logic is migrated: it should read database-backed match detail, bookmaker odds, source health, and model summaries when present, and only fall back to real provider unavailable/error states when database-backed World Cup data is absent. This is a gradual bypass strategy for durable reads, not a second persistence path.

## Complexity Tracking

No constitution violations require justification.

## Phase 0 Research Tasks

- Resolve local database choice, migration/init mechanism, DB path, and how to avoid durable World Cup JSON state.
- Resolve source metadata and sync audit schema for source, source URL, fetched/expiry times, freshness, confidence, payload hash, status, error, changed records, and quota/rate-limit metadata.
- Resolve 48-team coverage sources for official teams/schedule, FIFA rankings, Elo/SPI-like ratings, recent form, attack/defense strength, World Cup history, injuries, lineups, and tactics; prefer Sportmonks/API-Football/Sportradar-like compliant APIs and document any scraping risk before implementation.
- Resolve professional score forecasting approach: Poisson baseline, AI source-constrained primary/upset judgement, Dixon-Coles and bivariate Poisson extension points, xG-based expected goals when available, team-strength ratings, bookmaker no-vig market prior, Polymarket signal separation, injury/lineup/tactical adjustments, calibration, backtesting, Brier score, log loss, and calibration curves.
- Resolve data-insufficient policy and model minimum-input thresholds.
- Resolve Polymarket official API discovery and CLOB data usage, market taxonomy, mapping confidence, and no-scraping default.
- Resolve API contracts and UI detail-panel sections for data health, model inputs, Polymarket signals, injuries/lineups/tactics, and score forecast.
- Resolve responsible-use boundary and provider-key leak checks.

## Phase 1 Design Outputs

- [research.md](./research.md): decisions and alternatives for database, providers, score model, Polymarket API, missing data, and safety boundary.
- [data-model.md](./data-model.md): database-backed entities, relationships, validation rules, and state transitions.
- [contracts/api-world-cup-database.md](./contracts/api-world-cup-database.md): database-driven team, match, and sync/status API contract.
- [contracts/api-world-cup-predictions.md](./contracts/api-world-cup-predictions.md): score prediction and AI judgement/explanation contract.
- [contracts/provider-sync-contract.md](./contracts/provider-sync-contract.md): provider sync, source metadata, audit, and no local reusable JSON state contract.
- [contracts/ui-world-cup-detail.md](./contracts/ui-world-cup-detail.md): existing detail-panel UI contract for data health, inputs, Polymarket, availability, and forecasts.
- [quickstart.md](./quickstart.md): validation guide for implementation handoff.
