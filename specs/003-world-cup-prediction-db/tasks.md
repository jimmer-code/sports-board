# Tasks: World Cup Prediction Database and Score Forecasting

**Input**: Design documents from `/specs/003-world-cup-prediction-db/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Tests are included because this feature touches persistence, provider safety, prediction correctness, API contracts, and UI safety boundaries.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Prepare database, migration files, configuration, and test scaffolding without changing product behavior.

- [X] T001 Create `migrations/world_cup/` and migration placeholders `001_foundation.sql`, `002_match_schedule.sql`, `003_team_profiles.sql`, `004_bookmaker_odds.sql`, `005_predictions_ai.sql`, `006_polymarket.sql`, and `007_indexes.sql` in `migrations/world_cup/`
- [X] T002 Create SQLite database helper skeleton in `wc_database.py`
- [X] T003 [P] Create sync orchestration skeleton in `wc_sync.py`
- [X] T004 [P] Create team profile, availability, lineup, and tactical sync skeleton in `wc_team_profiles.py`
- [X] T005 [P] Create bookmaker odds sync/normalization skeleton in `wc_bookmaker_odds.py`
- [X] T006 [P] Create Polymarket client skeleton in `wc_polymarket.py`
- [X] T007 [P] Create prediction model skeleton in `wc_predictions.py`
- [X] T008 [P] Add backend-only World Cup database configuration constants in `server.py`
- [X] T009 [P] Create temporary-database pytest helpers in `tests/test_wc_database.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core migration, repository, source metadata, and policy checks that block all stories.

**CRITICAL**: No user story work can begin until this phase is complete.

- [X] T010 Implement `schema_migrations`, `sync_runs`, and `source_records` tables in `migrations/world_cup/001_foundation.sql`
- [X] T011 Implement migration application and checksum validation for numbered migration files in `wc_database.py`
- [X] T012 Implement transaction helpers and row serialization helpers in `wc_database.py`
- [X] T013 [P] Add migration success/failure and checksum mismatch tests in `tests/test_wc_database.py`
- [X] T014 [P] Add source metadata validation tests for freshness, retrieval method, sync cadence, and reviewed public-source policy in `tests/test_wc_sync.py`
- [X] T015 Implement sanitized sync audit write helpers in `wc_sync.py`
- [X] T016 Add a repository policy test that generated code does not create reusable World Cup provider JSON under `data/` or `cache/` and does not implement scraping for sources with prohibited automated access in `tests/test_wc_sync.py`
- [X] T017 Add frontend credential-leak guard test for built/static assets in `tests/test_world_cup_api_contracts.py`

**Checkpoint**: Database foundation, source metadata, and audit behavior are ready for story work.

---

## Phase 3: User Story 1 - Trust The World Cup Data Store (Priority: P1) MVP

**Goal**: Initialize and expose database-backed World Cup status, sync audit, schedule/match shell data, and bookmaker odds source health.

**Independent Test**: Start with a missing local database, initialize it, call `/api/world-cup/status`, `/api/world-cup/matches`, and `/api/world-cup/matches/{matchId}`, and verify database readiness plus real provider success/error states without sample data.

### Tests for User Story 1

- [X] T018 [P] [US1] Add contract tests for `/api/world-cup/status` in `tests/test_world_cup_api_contracts.py`
- [X] T019 [P] [US1] Add contract tests for `/api/world-cup/sync` and `/api/world-cup/sync/runs` in `tests/test_world_cup_api_contracts.py`
- [X] T020 [P] [US1] Add contract tests for `/api/world-cup/matches` and `/api/world-cup/matches/{matchId}` in `tests/test_world_cup_api_contracts.py`
- [X] T021 [P] [US1] Add database repository tests for source freshness rollups in `tests/test_wc_database.py`
- [X] T022 [P] [US1] Add match schedule repository tests in `tests/test_wc_database.py`
- [X] T023 [P] [US1] Add bookmaker odds source metadata and sanitization tests in `tests/test_wc_bookmaker_odds.py`
- [ ] T024 [P] [US1] Add p95 local DB read performance tests for team list, match list, match detail, and cached prediction reads in `tests/test_world_cup_api_contracts.py`

### Implementation for User Story 1

- [X] T025 [US1] Add `world_cup_teams`, team alias, `world_cup_matches`, and `world_cup_match_teams` tables in `migrations/world_cup/002_match_schedule.sql`
- [X] T026 [US1] Add `bookmaker_odds_snapshots` and `bookmaker_market_priors` tables in `migrations/world_cup/004_bookmaker_odds.sql`
- [X] T027 [US1] Implement status repository queries in `wc_database.py`
- [X] T028 [US1] Implement match list and match detail repository queries in `wc_database.py`
- [X] T029 [US1] Implement bookmaker odds repository writes and reads in `wc_database.py`
- [X] T030 [US1] Implement sync state machine and duplicate-run guard in `wc_sync.py`
- [X] T031 [US1] Connect existing `/api/schedule` World Cup flow and `sports_sources.py` schedule normalization to database-backed sync writes instead of durable World Cup JSON state
- [X] T032 [US1] Implement bookmaker odds sync normalization, no-vig probability derivation, source metadata, quota/rate-limit capture, and bet-link stripping in `wc_bookmaker_odds.py`
- [X] T033 [US1] Add `/api/world-cup/status`, `/api/world-cup/sync`, and `/api/world-cup/sync/runs` routes in `server.py`
- [X] T034 [US1] Add `/api/world-cup/matches` and `/api/world-cup/matches/{matchId}` routes in `server.py`
- [X] T035 [US1] Add provider-error and database-not-ready response handling in `server.py`
- [ ] T036 [US1] Adapt `wc_match_analysis.py` to read database-backed match detail and bookmaker odds when available, with real provider unavailable/error states otherwise
- [X] T037 [US1] Document match and bookmaker odds validation commands in `specs/003-world-cup-prediction-db/quickstart.md`

**Checkpoint**: User Story 1 is functional and independently testable.

---

## Phase 4: User Story 2 - Maintain All 48 Team Profiles Safely (Priority: P1)

**Goal**: Store and expose all team identity, profile coverage, strength, availability, lineup, and tactics records with unknown/unavailable/stale states from compliant provider APIs or explicitly reviewed public sources.

**Independent Test**: Load `/api/world-cup/teams` and one team detail response after real provider sync or provider-error state, confirming 48 team shells when available, daily sync freshness labels, and no unsourced injury/lineup/tactical facts.

### Tests for User Story 2

- [X] T038 [P] [US2] Add team schema tests in `tests/test_wc_database.py`
- [X] T039 [P] [US2] Add team normalization, compliant provider coverage, and daily availability sync tests in `tests/test_wc_sync.py`
- [X] T040 [P] [US2] Add team API contract tests for `/api/world-cup/teams` and `/api/world-cup/teams/{teamId}` in `tests/test_world_cup_api_contracts.py`

### Implementation for User Story 2

- [X] T041 [US2] Add profile coverage, strength, availability, lineup, and tactical tables in `migrations/world_cup/003_team_profiles.sql`
- [X] T042 [US2] Implement team repository functions in `wc_database.py`
- [X] T043 [US2] Implement official team sync normalization in `wc_team_profiles.py`
- [X] T044 [US2] Implement strength profile normalization with source metadata in `wc_team_profiles.py`
- [X] T045 [US2] Implement injury, lineup, and tactical coverage normalization from compliant provider APIs or reviewed public sources, plus a daily backend sync cadence entrypoint with idempotent `SyncRun` audit behavior in `wc_team_profiles.py` and `wc_sync.py`
- [X] T046 [US2] Add `/api/world-cup/teams` and `/api/world-cup/teams/{teamId}` routes in `server.py`
- [X] T047 [US2] Add team coverage validation output to `/api/world-cup/status` in `server.py`

**Checkpoint**: User Story 2 is functional and independently testable.

---

## Phase 5: User Story 3 - Produce Source-Constrained AI Score Forecasts (Priority: P1)

**Goal**: Generate source-constrained AI score judgements from traceable model inputs with deterministic baseline fallback and return `data_insufficient` when input quality is too low.

**Independent Test**: Call `/api/world-cup/matches/{matchId}/prediction` for sufficient and insufficient data cases and verify AI primary/upset scores are source-constrained, deterministic baseline output is present, source warnings and bookmaker/Polymarket views are included, and unsupported facts or unsafe wording are rejected.

### Tests for User Story 3

- [X] T048 [P] [US3] Add prediction input sufficiency tests in `tests/test_wc_predictions.py`
- [X] T049 [P] [US3] Add bookmaker prior to expected-goals input tests in `tests/test_wc_predictions.py`
- [X] T050 [P] [US3] Add Poisson score matrix and W/D/L probability tests in `tests/test_wc_predictions.py`
- [X] T051 [P] [US3] Add data-insufficient API contract tests in `tests/test_world_cup_api_contracts.py`
- [X] T052 [P] [US3] Add source-constrained AI judgement, explanation, and upset-watch boundary tests in `tests/test_world_cup_ai_analysis.py`

### Implementation for User Story 3

- [X] T053 [US3] Add `prediction_model_input_sets`, `score_prediction_results`, and `ai_analysis_cache_entries` tables in `migrations/world_cup/005_predictions_ai.sql`
- [X] T054 [US3] Implement model input assembly from database records and bookmaker market priors in `wc_predictions.py`
- [X] T055 [US3] Implement no-vig probability, expected-goals, and independent Poisson matrix calculations in `wc_predictions.py`
- [ ] T056 [US3] Implement deferred calibrated adjustment extension points for Dixon-Coles and bivariate Poisson in `wc_predictions.py`
- [X] T057 [US3] Implement data sufficiency gates and warning generation in `wc_predictions.py`
- [X] T058 [US3] Implement deterministic baseline scoreline selection, alternatives, W/D/L probabilities, total-goals lean, market comparison, and model-supported upset-watch candidates in `wc_predictions.py`
- [X] T059 [US3] Implement source-constrained AI primary/upset score judgement using backend-assembled context, deterministic fallback, and safety validation in `wc_ai_analysis.py` and `wc_predictions.py`
- [X] T060 [US3] Add prediction and explanation routes in `server.py`

**Checkpoint**: User Story 3 is functional and independently testable.

---

## Phase 6: User Story 4 - Use Polymarket As A Separate Prediction-Market Signal (Priority: P2)

**Goal**: Sync official Polymarket public API data, classify markets, store token prices/history, and map signals with confidence without merging low-confidence candidates.

**Independent Test**: Run Polymarket sync with official API access or test-only inline payloads, then verify stored events/markets/token snapshots and mapping confidence behavior.

### Tests for User Story 4

- [X] T061 [P] [US4] Add Gamma event/market normalization tests in `tests/test_wc_polymarket.py`
- [X] T062 [P] [US4] Add CLOB token price and history normalization tests in `tests/test_wc_polymarket.py`
- [X] T063 [P] [US4] Add mapping confidence tests for low-confidence non-merge behavior in `tests/test_wc_polymarket.py`

### Implementation for User Story 4

- [X] T064 [US4] Add `polymarket_events`, `polymarket_markets`, `polymarket_token_price_snapshots`, and `market_mapping_candidates` tables in a new post-foundation Polymarket migration such as `migrations/world_cup/008_polymarket_p2.sql` when earlier migrations may already be applied locally
- [X] T065 [US4] Implement Gamma discovery client using official public endpoints in `wc_polymarket.py`
- [X] T066 [US4] Implement CLOB price, midpoint, spread, and price-history clients in `wc_polymarket.py`
- [X] T067 [US4] Implement market taxonomy classification in `wc_polymarket.py`
- [X] T068 [US4] Implement team/match mapping confidence scoring in `wc_polymarket.py`
- [X] T069 [US4] Integrate Polymarket sync scopes into `wc_sync.py`
- [X] T070 [US4] Expose Polymarket signals through match detail and prediction APIs in `server.py`

**Checkpoint**: User Story 4 is functional and independently testable.

---

## Phase 7: User Story 5 - Inspect Data Health, Inputs, And Forecasts In The Existing Detail Panel (Priority: P1)

**Goal**: Add data health, model inputs, bookmaker odds, availability, lineups, tactics, AI comprehensive score judgement, deterministic baseline view, and analyst sections to the existing detail panel; Polymarket signal UI is P2 when the Polymarket integration is available.

**Independent Test**: Open a World Cup match detail panel on desktop and mobile widths and verify all first-release sections render with source/freshness states and no text overlap.

### Tests for User Story 5

- [ ] T071 [P] [US5] Add frontend render-state tests or snapshot checks for World Cup detail data, schedule-list compatibility, and World Cup detail enrichment in `tests/test_world_cup_api_contracts.py`
- [ ] T072 [P] [US5] Add `src/` and `public/` fallback parity checks in `tests/test_world_cup_api_contracts.py`

### Implementation for User Story 5

- [X] T073 [US5] Add World Cup data health UI section in `src/variant-d.jsx`
- [X] T074 [US5] Add bookmaker odds UI section with source/freshness labels in `src/variant-d.jsx`
- [X] T075 [US5] Add model inputs, AI comprehensive score judgement, deterministic baseline, bookmaker view, Polymarket view/status, AI analyst, and upset-watch UI sections in `src/variant-d.jsx`
- [X] T077 [US5] Add injury, lineup, and tactical UI section in `src/variant-d.jsx`
- [X] T078 [US5] Add responsive styling for new sections in `src/variant-d.css`
- [X] T079 [US5] Mirror World Cup detail UI changes in `public/variant-d.jsx`
- [X] T080 [US5] Mirror responsive styles in `public/variant-d.css`
- [ ] T081 [US5] Update World Cup metadata handling in `src/metadata.jsx` and `public/metadata.jsx`

**Checkpoint**: User Story 5 is functional and independently testable.

### P2 Follow-Up UI for User Story 5

- [X] T076 [US5-P2] Add Polymarket signal UI section in `src/variant-d.jsx` and mirror it in `public/variant-d.jsx` only after US4 data contracts are implemented and enabled

---

## Phase 8: User Story 6 - Keep SportsBoard Educational And Credential-Safe (Priority: P3)

**Goal**: Enforce backend-only credentials and safe copy across APIs, model output, AI judgement/explanation, and UI.

**Independent Test**: Build frontend assets and scan responses/UI text for provider keys, direct credentialed provider calls, betting calls to action, guaranteed prediction language, affiliate links, and wager instructions.

### Tests for User Story 6

- [ ] T082 [P] [US6] Add backend API secret redaction tests in `tests/test_world_cup_api_contracts.py`
- [X] T083 [P] [US6] Add unsafe forecast wording rejection tests in `tests/test_wc_predictions.py`
- [X] T084 [P] [US6] Add AI unsafe wording and unsupported-fact rejection tests in `tests/test_world_cup_ai_analysis.py`

### Implementation for User Story 6

- [ ] T085 [US6] Implement provider key redaction and response sanitization helpers in `server.py`
- [X] T086 [US6] Implement forecast wording safety validator in `wc_predictions.py`
- [X] T087 [US6] Implement AI judgement, explanation, unsupported-fact, and upset-watch safety validator integration in `wc_ai_analysis.py`
- [X] T088 [US6] Review and revise World Cup UI copy in `src/variant-d.jsx` and `public/variant-d.jsx`
- [ ] T089 [US6] Add build-output credential scan command documentation in `specs/003-world-cup-prediction-db/quickstart.md`

**Checkpoint**: User Story 6 is functional and independently testable.

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Verification, performance, and documentation cleanup across all stories.

- [X] T090 [P] Add database index migration for match/team/provider/prediction queries in `migrations/world_cup/007_indexes.sql`
- [ ] T091 [P] Add sync concurrency, retry, and daily job idempotency tests in `tests/test_wc_sync.py`
- [ ] T092 [P] Add prediction invalidation tests when odds, lineup, or match status changes in `tests/test_wc_predictions.py`
- [ ] T093 [P] Add local DB read performance benchmark assertion for p95 under 100ms in `tests/test_world_cup_api_contracts.py`
- [X] T094 Run `python3 -m py_compile server.py sports_sources.py wc_database.py wc_sync.py wc_team_profiles.py wc_bookmaker_odds.py wc_polymarket.py wc_predictions.py wc_ai_analysis.py wc_match_analysis.py`
- [X] T095 Run `python3 -m pytest tests/test_wc_database.py tests/test_wc_sync.py tests/test_wc_bookmaker_odds.py tests/test_wc_polymarket.py tests/test_wc_predictions.py tests/test_world_cup_ai_analysis.py tests/test_world_cup_api_contracts.py`
- [X] T096 Run `npm run build`
- [X] T097 Inspect local UI in browser for desktop and mobile World Cup detail panel states
- [X] T098 Update `README.md` only with real-provider setup and database initialization notes, avoiding reusable sample World Cup data
- [X] T099 Verify no new reusable World Cup provider JSON was added under repository data, cache, or docs paths
- [X] T100 Verify no betting calls to action, guarantee wording, affiliate links, or provider keys appear in frontend assets or API responses

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies.
- **Foundational (Phase 2)**: Depends on Setup completion and blocks all user stories.
- **User Story 1 (P1 MVP)**: Depends on Foundational and creates match schedule, sync/status, bookmaker odds storage, and match APIs needed by later stories.
- **User Story 2 (P1)**: Depends on Foundational and can proceed after the team/match schema contract from US1 is stable.
- **User Story 3 (P1)**: Depends on US1 bookmaker market priors and US2 team profile inputs.
- **User Story 4 (P2)**: Depends on US1 match/team repository basics and proceeds independently of bookmaker odds; it does not block the first database-backed prediction UI release.
- **User Story 5 (P1)**: Depends on API outputs from US1 through US3 for the first release; its Polymarket UI task depends on US4.
- **User Story 6 (P3)**: Can begin after Foundational, but final validation depends on API/UI work.
- **Polish**: Depends on desired stories being complete.

### Parallel Opportunities

- T003, T004, T005, T006, T007, T008, and T009 can run in parallel.
- Tests within each user story marked `[P]` can be written in parallel.
- US2 provider/profile work and US4 Polymarket work can proceed in parallel after US1 match/team repository contracts stabilize, but US4 remains a P2 enhancement.
- UI work in US5 can proceed section-by-section after corresponding API shapes stabilize.

## Implementation Strategy

### MVP First

1. Complete Setup and Foundational phases.
2. Complete US1 to initialize the database, expose sync/status and match APIs, connect existing World Cup schedule paths, and store bookmaker odds.
3. Complete US2 and US3 to add compliant provider-backed team coverage, daily availability sync, deterministic baseline forecasts, and source-constrained AI primary/upset judgements.
4. Complete US4 and US5 P2 so the existing detail panel and prediction API can show separate Polymarket signals alongside bookmaker and baseline views.
5. Validate no reusable sample World Cup data, no prohibited scraping, no credential exposure, and no betting-product copy.

### Incremental Delivery

1. US1: database, sync audit, match APIs, schedule bridge, and bookmaker odds.
2. US2: team coverage and unknown/unavailable states.
3. US3: model-driven score forecast with data-insufficient gates.
4. US5 core: existing detail panel integration for data health, bookmaker odds, availability, AI comprehensive prediction, deterministic baseline, and AI analyst output.
5. US4: Polymarket separate signal as P2.
6. US5 P2: Polymarket signal UI after US4.
7. US6: safety hardening and copy validation.

## Task Counts

- Total tasks: 100
- US1: 20 tasks
- US2: 10 tasks
- US3: 13 tasks
- US4: 10 tasks
- US5: 11 tasks
- US6: 8 tasks
- Setup/Foundation/Polish: 28 tasks
