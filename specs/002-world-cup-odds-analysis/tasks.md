# Tasks: World Cup Odds Analysis

**Input**: Design documents from `/specs/002-world-cup-odds-analysis/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: No formal TDD request was made. Tasks include validation and smoke-check work where the plan requires it.

**Organization**: Tasks are grouped by user story so each slice can be implemented and validated independently.

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Prepare repository structure, runtime configuration documentation, and shared fixtures for World Cup odds and AI analysis work.

- [X] T001 Create `data/wc/` directory with placeholder seed files `data/wc/team_profiles.json` and `data/wc/ai_analysis_samples.json`
- [X] T002 Update `README.md` with `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL`, `DEEPSEEK_BASE_URL`, `DEEPSEEK_AI_CACHE_TTL_SECONDS`, `DEEPSEEK_TIMEOUT_SECONDS`, `DEEPSEEK_THINKING`, and `DEEPSEEK_REASONING_EFFORT` backend environment variables
- [X] T003 [P] Confirm `httpx` remains listed for backend odds and DeepSeek HTTP calls in `requirements.txt`
- [X] T004 [P] Add sample World Cup odds/profile fixture payloads for local validation in `data/wc/ai_analysis_samples.json`
- [X] T005 Update `README.md` with the no-betting-advice product boundary for World Cup odds and AI analysis

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core backend helpers and data contracts that all user stories depend on.

**CRITICAL**: No user story work should begin until this phase is complete.

- [X] T006 Create `wc_odds.py` with normalized odds, probability, overround, freshness, data-quality, and movement helper function stubs
- [X] T007 [P] Create `wc_profiles.py` with team profile seed loading, ranking/history normalization, and profile freshness helper stubs
- [X] T008 [P] Create `wc_match_analysis.py` with deterministic market/context summary and prohibited-word helper stubs
- [X] T009 [P] Create `wc_ai_analysis.py` with DeepSeek config, prompt context, response validation, cache, and in-flight request helper stubs
- [X] T010 Add World Cup cache key namespace helpers for odds, profiles, and AI analysis in `cache_maintenance.py`
- [X] T011 Add backend match lookup helper for World Cup events by id in `sports_sources.py`
- [X] T012 Add safe JSON error response shape for World Cup feature errors in `server.py`
- [X] T013 Ensure `public/variant-d.jsx` and `public/variant-d.css` remain documented as fallback mirrors in `README.md`

**Checkpoint**: Shared helpers and paths exist; user story implementation can proceed.

---

## Phase 3: User Story 1 - Understand The Match Favorite (Priority: P1) MVP

**Goal**: Let a casual viewer open a World Cup match and immediately understand the market-favored outcome, confidence, draw/upset risk, and uncertainty.

**Independent Test**: Open a World Cup match detail view with odds data and verify that the user can identify the favored outcome and uncertainty within 30 seconds.

### Implementation for User Story 1

- [X] T014 [US1] Extract ESPN World Cup moneyline odds into normalized home/draw/away outcomes in `sports_sources.py`
- [X] T015 [US1] Implement provider/source attribution and betting-link stripping for odds payloads in `wc_odds.py`
- [X] T016 [US1] Build favorite, draw-risk, and confidence labels from normalized odds in `wc_match_analysis.py`
- [X] T017 [US1] Attach `odds`, `analysis`, `dataQuality`, and `aiAnalysisAvailable` fields to `wc` events in `sports_sources.py`
- [X] T018 [US1] Render World Cup favorite summary and balanced-market states in `src/variant-d.jsx`
- [X] T019 [US1] Style World Cup favorite and uncertainty badges in `src/variant-d.css`
- [X] T020 [US1] Mirror the User Story 1 UI changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T021 [US1] Validate `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai` returns usable World Cup events with optional odds in `quickstart.md`

**Checkpoint**: User Story 1 works independently as the MVP.

---

## Phase 4: User Story 2 - Read Odds As Probabilities (Priority: P1)

**Goal**: Translate raw odds into beginner-readable probabilities, margin-adjusted market view, and odds movement.

**Independent Test**: Select a World Cup match with odds and verify every displayed market outcome includes a readable probability and explanation.

### Implementation for User Story 2

- [X] T022 [US2] Implement American-to-decimal odds conversion in `wc_odds.py`
- [X] T023 [US2] Implement raw implied probability and bookmaker-margin normalization in `wc_odds.py`
- [X] T024 [US2] Implement local odds snapshot persistence and previous-snapshot movement calculation in `wc_odds.py`
- [X] T025 [US2] Surface raw, adjusted, and movement fields in World Cup event payloads from `sports_sources.py`
- [X] T026 [US2] Render the home/draw/away probability row and market type label in `src/variant-d.jsx`
- [X] T027 [US2] Style probability rows, movement labels, and mobile wrapping behavior in `src/variant-d.css`
- [X] T028 [US2] Mirror the User Story 2 UI changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T029 [US2] Validate probability math against the `-235`, `+340`, `+750` sample in `quickstart.md`

**Checkpoint**: User Story 2 works independently and can be demoed with a known odds sample.

---

## Phase 5: User Story 3 - Compare Market Signal With Football Context (Priority: P2)

**Goal**: Compare the market signal with ranking, recent form, World Cup history, and head-to-head context without overstating weak evidence.

**Independent Test**: View a match with both teams in the profile seed and confirm supporting and cautionary signals are listed separately.

### Implementation for User Story 3

- [X] T030 [P] [US3] Populate initial team profile seed data in `data/wc/team_profiles.json`
- [X] T031 [US3] Implement team profile loader and validation in `wc_profiles.py`
- [X] T032 [US3] Implement ranking/history/head-to-head confidence labels in `wc_profiles.py`
- [X] T033 [US3] Merge team context into `wc` event payloads in `sports_sources.py`
- [X] T034 [US3] Build supporting and caution reason lists in `wc_match_analysis.py`
- [X] T035 [US3] Render history, ranking, form, and limitation explanation cards in `src/variant-d.jsx`
- [X] T036 [US3] Style context explanation cards and low-confidence labels in `src/variant-d.css`
- [X] T037 [US3] Mirror the User Story 3 UI changes in `public/variant-d.jsx` and `public/variant-d.css`

**Checkpoint**: User Story 3 works independently with seeded team profiles.

---

## Phase 6: User Story 4 - Handle Missing Or Stale Data Safely (Priority: P2)

**Goal**: Clearly show missing, stale, partial, conflicting, and data-limited states without turning incomplete data into a confident prediction.

**Independent Test**: Simulate missing odds, stale odds, missing team history, and partial market coverage and confirm safe UI states.

### Implementation for User Story 4

- [X] T038 [US4] Implement tiered World Cup odds freshness and stale thresholds in `wc_odds.py`
- [X] T039 [US4] Add missing, stale, partial, ambiguous, and source-limited `DataQualityNotice` creation in `wc_match_analysis.py`
- [X] T040 [US4] Integrate World Cup odds/profile cache TTL behavior with existing response caching in `schedule_response_cache.py`
- [X] T041 [US4] Preserve schedule response success when odds/profile enrichment fails in `sports_sources.py`
- [X] T042 [US4] Render missing, stale, partial, and data-limited World Cup states in `src/variant-d.jsx`
- [X] T043 [US4] Style World Cup data-quality strips and empty states in `src/variant-d.css`
- [X] T044 [US4] Mirror the User Story 4 UI changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T045 [US4] Add data-quality validation scenarios to `quickstart.md`

**Checkpoint**: User Story 4 works independently and prevents misleading confidence.

---

## Phase 7: User Story 5 - Request AI Plain-Language Analysis (Priority: P2)

**Goal**: Add an on-demand AI Analysis button that asks the backend to use DeepSeek to explain the current match data in plain, non-betting language.

**Independent Test**: Open a World Cup match detail page, click AI Analysis, and verify loading, success, cached, not-configured, data-insufficient, provider-failure, and unsafe-output states.

### Implementation for User Story 5

- [X] T046 [P] [US5] Implement backend-only DeepSeek environment configuration in `wc_ai_analysis.py`
- [X] T047 [P] [US5] Implement AI prompt context builder from normalized match data in `wc_ai_analysis.py`
- [X] T048 [US5] Implement DeepSeek Chat Completions HTTP call with configurable model/base URL/timeout in `wc_ai_analysis.py`
- [X] T049 [US5] Implement structured JSON output parsing and required-section validation in `wc_ai_analysis.py`
- [X] T050 [US5] Implement prohibited betting/guarantee wording validation for AI output in `wc_ai_analysis.py`
- [X] T051 [US5] Implement AI analysis cache keyed by match id, data-version hash, model, and prompt schema version in `wc_ai_analysis.py`
- [X] T052 [US5] Implement duplicate-click/in-flight request handling in `wc_ai_analysis.py`
- [X] T053 [US5] Add `POST /api/wc/matches/<id>/ai-analysis` route in `server.py`
- [X] T054 [US5] Return `not_configured`, `data_insufficient`, `provider_error`, `rate_limited`, `invalid_provider_response`, `unsafe_output`, and `in_progress` responses from `server.py`
- [X] T055 [US5] Add AI Analysis button, request state, cache labels, and result rendering to the World Cup detail panel in `src/variant-d.jsx`
- [X] T056 [US5] Style AI Analysis button, loading state, failure states, and result sections in `src/variant-d.css`
- [X] T057 [US5] Mirror the User Story 5 UI changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T058 [US5] Validate DeepSeek configured and unconfigured flows using `quickstart.md`

**Checkpoint**: User Story 5 works as an independent vertical slice using current match detail data.

---

## Phase 8: User Story 6 - Keep The Experience Educational And Responsible (Priority: P3)

**Goal**: Ensure odds and AI explanations educate viewers without encouraging betting behavior.

**Independent Test**: Review all World Cup odds and AI analysis screens for wording, calls to action, links, and safety notices.

### Implementation for User Story 6

- [X] T059 [US6] Centralize prohibited betting and guarantee wording checks in `wc_match_analysis.py`
- [X] T060 [US6] Apply the same responsible-use wording rules to AI output validation in `wc_ai_analysis.py`
- [X] T061 [US6] Ensure sportsbook, affiliate, betslip, and tracking links are stripped before cache or response storage in `wc_odds.py`
- [X] T062 [US6] Render responsible-use text near odds and AI analysis sections in `src/variant-d.jsx`
- [X] T063 [US6] Style responsible-use and safety notices in `src/variant-d.css`
- [X] T064 [US6] Mirror the User Story 6 UI changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T065 [US6] Validate no betting CTA or guarantee wording remains using `quickstart.md`

**Checkpoint**: User Story 6 safety review passes across deterministic and AI-generated content.

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Final validation, documentation, and consistency work across all stories.

- [X] T066 [P] Update `specs/002-world-cup-odds-analysis/quickstart.md` with final observed validation results
- [X] T067 [P] Update `specs/002-world-cup-odds-analysis/contracts/api-schedule-world-cup-analysis.md` if the final response shape differs during implementation
- [X] T068 [P] Update `specs/002-world-cup-odds-analysis/contracts/api-wc-ai-analysis.md` if final AI endpoint status codes or response fields differ during implementation
- [X] T069 Run `python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py wc_odds.py wc_profiles.py wc_match_analysis.py wc_ai_analysis.py`
- [X] T070 Run dependency import smoke check for `flask`, `httpx`, `bs4`, and `lxml` using `requirements.txt`
- [X] T071 Run `npm run build` for the React/Vite frontend in `package.json`
- [X] T072 Start `PORT=4311 python3 server.py` and smoke check `/health`, `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai`, and `/api/wc/matches/<id>/ai-analysis`
- [X] T073 Use the Browser tool to inspect the World Cup match detail panel implemented by `src/variant-d.jsx` and `src/variant-d.css` on desktop and mobile viewports
- [X] T074 Confirm `src/variant-d.jsx` and `public/variant-d.jsx` remain intentionally synchronized for all World Cup analysis UI paths
- [X] T075 Confirm `src/variant-d.css` and `public/variant-d.css` remain intentionally synchronized for all World Cup analysis styles
- [X] T076 Review browser network calls from `src/variant-d.jsx` AI analysis flow to confirm no DeepSeek API key or direct DeepSeek request appears in frontend traffic

---

## Phase 10: Multi-Market Odds Intelligence Enhancement (Priority: P1)

**Goal**: Upgrade the existing single-provider World Cup odds slice into a market-intelligence view centered on multi-bookmaker consensus, multiple market types, source disagreement, and AI interpretation.

**Independent Test**: Use a configured The Odds API response or `data/wc/odds_api_sample.json` fixture with at least two bookmakers and two markets; confirm `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai` returns `odds.markets[]`, consensus mean/median no-vig probabilities, disagreement metadata, and fallback-safe ESPN fields.

- [X] T077 [US2A] Update Spec Kit docs for multi-bookmaker source, multi-market data model, cache contract, UI contract, and AI prompt emphasis in `specs/002-world-cup-odds-analysis/`
- [X] T078 [US2A] [FR-031] [FR-035] [FR-036] Add backend-only The Odds API configuration, cache, fixture fallback, quota metadata, and safe link stripping in `wc_odds.py`
- [X] T079 [US2A] [FR-032] [FR-033] Normalize The Odds API bookmaker markets into `MarketConsensus` objects with h2h, spreads, totals, no-vig probability, mean/median/min/max/range, favorite agreement, and disagreement labels in `wc_odds.py`
- [X] T080 [US2A] [FR-031] [FR-036] Match The Odds API events to ESPN World Cup events by team names and kickoff time, then merge multi-market odds while preserving ESPN fallback in `sports_sources.py`
- [X] T081 [US2A] [FR-034] Add source disagreement, market-limited, provider-quota, and multi-bookmaker data-quality notices plus confidence adjustments in `wc_match_analysis.py`
- [X] T082 [US2A] [FR-038] Expand AI prompt context and output guidance so DeepSeek focuses on market consensus, disagreement, market types, movement, and limitations before team history in `wc_ai_analysis.py`
- [X] T083 [US3] [FR-037] Extend World Cup team profile seed and add coverage manifest for qualified/expected countries, ranking, recent form, history, core players, injuries, and style tags in `data/wc/team_profiles.json` and `data/wc/team_profile_coverage.json`
- [X] T084 [US3] Update profile loading and match context to expose profile coverage, core-player, injury, and style limitations without inventing missing facts in `wc_profiles.py`
- [X] T085 [US2A] Update the detail page to make market intelligence the main content, including consensus summary, mean/median/range, bookmaker count, market cards, and disagreement labels in `src/variant-d.jsx`
- [X] T086 [US2A] Style the multi-market intelligence panel, consensus stats, market cards, and mobile wrapping in `src/variant-d.css`
- [X] T087 [US2A] Mirror the multi-market JSX and CSS changes in `public/variant-d.jsx` and `public/variant-d.css`
- [X] T088 [US2A] Add unit coverage for multi-bookmaker aggregation, no-vig math, event matching, prompt context, and profile coverage in `tests/test_world_cup_ai_analysis.py`
- [X] T089 Run `python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py wc_odds.py wc_profiles.py wc_match_analysis.py wc_ai_analysis.py`
- [X] T090 Run `python3 -m unittest discover -s tests`
- [X] T091 Run `npm run build`
- [X] T092 Start Flask and smoke check `/health`, `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai`, and `/api/wc/matches/<id>/ai-analysis`
- [X] T093 Use Browser to inspect a World Cup detail panel on desktop and mobile with multi-market fixture data
- [X] T094 [FR-035] Confirm built frontend assets and browser network traffic do not contain `DEEPSEEK_API_KEY`, `ODDS_API_KEY`, `api.deepseek.com`, or direct The Odds API requests
- [X] T095 Update `quickstart.md` and checkpoints with observed validation results in `specs/002-world-cup-odds-analysis/`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies.
- **Foundational (Phase 2)**: Depends on Setup and blocks all user stories.
- **User Story 1 (Phase 3)**: Depends on Foundational; recommended MVP.
- **User Story 2 (Phase 4)**: Depends on Foundational and complements US1.
- **User Story 3 (Phase 5)**: Depends on Foundational; can run after or alongside US1/US2 with seeded data.
- **User Story 4 (Phase 6)**: Depends on Foundational; should be completed before broad release.
- **User Story 5 (Phase 7)**: Depends on Foundational and can use fixture/current match detail data as an independent AI vertical slice; full usefulness improves after US1-US4.
- **User Story 6 (Phase 8)**: Depends on the content surfaces it reviews, especially US1, US2, and US5.
- **Polish (Phase 9)**: Depends on all desired stories.
- **Multi-Market Enhancement (Phase 10)**: Depends on the completed base odds/AI slice and must be validated as a new P1 vertical slice before final completion.

### User Story Dependencies

- **US1**: No dependency on other user stories after foundation.
- **US2**: No dependency on other user stories after foundation, but shares `wc_odds.py` with US1.
- **US3**: No dependency on other user stories after foundation, but enriches explanations used by US1 and US5.
- **US4**: No dependency on other user stories after foundation, but should wrap US1-US3 data states.
- **US5**: Can be implemented as an independent vertical slice using existing normalized detail data or fixtures; integrates best after US1-US4.
- **US6**: Cross-checks deterministic and AI content safety.

---

## Parallel Opportunities

- T003 and T004 can run in parallel with T002/T005 because they touch different files.
- T007, T008, and T009 can run in parallel after T006 because they create separate modules.
- T030 can run in parallel with US1/US2 backend work because it touches seed data only.
- T046 and T047 can run in parallel because one handles environment configuration and the other handles prompt context construction in separate sections of `wc_ai_analysis.py`.
- Contract/doc update tasks T066, T067, and T068 can run in parallel after implementation stabilizes.
- T083/T084 can run in parallel with T078/T079 because profile coverage and odds aggregation touch separate backend modules.
- T085/T086 can begin after a stable fixture shape exists from T079.

## Parallel Example: AI Analysis Vertical Slice

```text
Task: "T046 [P] [US5] Implement backend-only DeepSeek environment configuration in wc_ai_analysis.py"
Task: "T047 [P] [US5] Implement AI prompt context builder from normalized match data in wc_ai_analysis.py"
Task: "T056 [US5] Style AI Analysis button, loading state, failure states, and result sections in src/variant-d.css"
```

## Implementation Strategy

### MVP First

1. Complete Phase 1 and Phase 2.
2. Complete User Story 1 to show a beginner-readable favorite and uncertainty summary.
3. Validate `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai` and the match detail panel.

### Incremental Delivery

1. Add US2 probability and movement explanation.
2. Add US3 history/strength context.
3. Add US4 stale/missing/data-limited states.
4. Add US5 AI Analysis as a standalone on-demand slice.
5. Add US6 final responsible-use review and wording hardening.

### AI Slice Strategy

1. Implement `wc_ai_analysis.py` with env config, prompt context, provider call, validation, cache, and in-flight handling.
2. Add `POST /api/wc/matches/<id>/ai-analysis` in `server.py`.
3. Add the detail-panel button and result states in `src/variant-d.jsx` and `src/variant-d.css`.
4. Mirror the fallback UI in `public/variant-d.jsx` and `public/variant-d.css`.
5. Validate no frontend DeepSeek calls or keys are visible.

## Notes

- Every task includes a concrete file path for implementation.
- Tasks touching `src/` usually require a corresponding `public/` fallback mirror task.
- Do not expose `DEEPSEEK_API_KEY` outside backend environment variables.
- Do not allow frontend-supplied arbitrary prompt text.
- Do not display betting links, betting CTA, or guarantee language.
