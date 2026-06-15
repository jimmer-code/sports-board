# Tasks: Unified World Cup Data Jobs

**Input**: Design documents from `/specs/005-unified-data-jobs/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md)

**Tests**: Required by this task breakdown. Write failing tests before implementation in each phase.

**Organization**: Tasks are grouped by user story and implementation slice so the MVP lands first: registry/list/describe/run and Run Result, then sync wrappers, `predict:upcoming`, provider-backed `predict:backfill`, legacy scripts, and request-triggered delegation.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel because it touches different files or depends only on completed earlier phases
- **[Story]**: Maps to user stories from [spec.md](./spec.md)
- Every task includes explicit file paths

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Create the lightweight entry point and test files without adding a package, migration, worker, or new persistence.

- [X] T001 Create root module stub and public API placeholders in `wc_jobs.py`
- [X] T002 [P] Create shared pytest helper skeleton for registry and runner tests in `tests/test_wc_jobs.py`
- [X] T003 [P] Create CLI subprocess/helper skeleton for `python3 -m wc_jobs` tests in `tests/test_wc_jobs_cli.py`
- [X] T004 [P] Create safety-policy test skeleton for forbidden active paths in `tests/test_wc_jobs_safety.py`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Establish Run Result, dispatch, CLI parsing, and safety guardrails that every story uses.

**Critical**: No story implementation should start until the shared result and dispatch contract exists.

- [X] T005 [P] Add failing Run Result shape/status/error/redaction tests in `tests/test_wc_jobs.py`
- [X] T006 [P] Add failing CLI `--json`, invalid task, invalid option, and exit-code tests in `tests/test_wc_jobs_cli.py`
- [X] T007 [P] Add failing safety tests that no `jobs/` package, database migration, `job_runs` table, scheduler, queue, worker, retry service, or `/api/jobs/status` path is introduced in `tests/test_wc_jobs_safety.py`
- [X] T008 [P] Add failing safety tests that active registry data excludes `ODDS_API_FIXTURE_PATH`, reusable fixture paths, and active API-Football names in `tests/test_wc_jobs_safety.py`
- [X] T009 Implement registered task, run request, run result, and error helper structures in `wc_jobs.py`
- [X] T010 Implement credential/path redaction for Run Result summaries, errors, and raw downstream data in `wc_jobs.py`
- [X] T011 Implement `run_task()` validation, option checking, handler dispatch, timing, and exception normalization in `wc_jobs.py`
- [X] T012 Implement `python3 -m wc_jobs` CLI parser with `list`, `describe`, `run`, `--json`, and non-zero invalid-input exits in `wc_jobs.py`

**Checkpoint**: `wc_jobs.py` can normalize Run Results and reject invalid CLI calls, but task-specific handlers may still be unimplemented.

---

## Phase 3: User Story 1 - Discover World Cup Data Tasks (Priority: P1) MVP

**Goal**: A maintainer or AI agent can discover the task catalog from one local entry point.

**Independent Test**: `python3 -m wc_jobs list --json` and `python3 -m wc_jobs describe predict:upcoming --json` return metadata for supported tasks and no active retired/fixture-backed paths.

### Tests for User Story 1

- [X] T013 [P] [US1] Add failing registry catalog tests for all required task keys and task metadata fields in `tests/test_wc_jobs.py`
- [X] T014 [P] [US1] Add failing registry tests that no active task key/description/safety note exposes API-Football, reusable fixtures, or `ODDS_API_FIXTURE_PATH` in `tests/test_wc_jobs_safety.py`
- [X] T015 [P] [US1] Add failing CLI list/describe human and JSON output tests in `tests/test_wc_jobs_cli.py`

### Implementation for User Story 1

- [X] T016 [US1] Implement task registry metadata for sync scopes, request helpers, `predict:upcoming`, and provider-backed `predict:backfill` in `wc_jobs.py`
- [X] T017 [US1] Implement `list_tasks()` and `describe_task()` in `wc_jobs.py`
- [X] T018 [US1] Wire CLI `list` and `describe` commands to registry metadata in `wc_jobs.py`
- [X] T019 [US1] Update task catalog examples if command spelling changes in `specs/005-unified-data-jobs/quickstart.md`

**Checkpoint**: User Story 1 is independently usable as the MVP catalog.

---

## Phase 4: User Story 2A - Run Sync Tasks Through One Entry Point (Priority: P1)

**Goal**: `sync:*` tasks delegate to existing `wc_sync.py` scope behavior and return normalized Run Results.

**Independent Test**: A mocked `sync:polymarket_events` run calls `wc_sync.sync_world_cup_scope("polymarket_events")`, maps success/failure/already-running results, and does not touch provider clients directly.

### Tests for User Story 2A

- [X] T020 [P] [US2] Add failing sync scope delegation tests for `sync:*` task keys, force option, timezone option, and invalid scope behavior in `tests/test_wc_jobs.py`
- [X] T021 [P] [US2] Add failing sync Run Result mapping tests for success, failed provider error, partial/unavailable state, and already-running state in `tests/test_wc_jobs.py`
- [X] T022 [P] [US2] Add failing CLI run tests for `python3 -m wc_jobs run sync:polymarket_events --json` with mocked sync behavior in `tests/test_wc_jobs_cli.py`

### Implementation for User Story 2A

- [X] T023 [US2] Implement sync handler registration from `wc_sync.ALLOWED_SCOPES` to `sync:<scope>` tasks in `wc_jobs.py`
- [X] T024 [US2] Implement sync option mapping for `force` and `timezone_name` without changing provider clients in `wc_jobs.py`
- [X] T025 [US2] Implement downstream `sync_world_cup_scope()` result-to-Run-Result mapping in `wc_jobs.py`

**Checkpoint**: Sync scopes are runnable through `wc_jobs.py` and still use existing real provider behavior.

---

## Phase 5: User Story 2B - Run Upcoming Prediction Generation (Priority: P1)

**Goal**: `predict:upcoming` runs through the shared entry point while preserving existing candidate, cache, prediction, and AI fallback behavior.

**Independent Test**: `predict:upcoming --dry-run` lists candidates without prediction calls; a mocked non-dry run calls `wc_predictions.prediction_for_match()` for selected matches only.

### Tests for User Story 2B

- [X] T026 [P] [US2] Add failing `predict:upcoming` candidate window, cap, existing archive, live-ok skip, and dry-run tests in `tests/test_wc_jobs.py`
- [X] T027 [P] [US2] Add failing `predict:upcoming` CLI option tests for `--dry-run`, `--window-start-min`, `--window-end-min`, `--max-per-run`, `--db`, and `--json` in `tests/test_wc_jobs_cli.py`
- [X] T028 [P] [US2] Add failing tests that `predict:upcoming` delegates to `wc_predictions.prediction_for_match()` without changing score math or AI fallback fields in `tests/test_wc_jobs.py`

### Implementation for User Story 2B

- [X] T029 [US2] Extract/move reusable upcoming prediction candidate selection into `wc_jobs.py`, and make `scripts/auto_predict_upcoming.py` delegate to it; do not maintain duplicate selection logic
- [X] T030 [US2] Implement `predict:upcoming` dry-run and non-dry-run execution with normalized summaries in `wc_jobs.py`
- [X] T031 [US2] Preserve database path override behavior for `predict:upcoming` in `wc_jobs.py`

**Checkpoint**: Upcoming predictions are runnable through the shared entry point and the old script can later become a thin wrapper.

---

## Phase 6: User Story 2C - Run Provider-Backed Prediction Backfill (Priority: P1)

**Goal**: `predict:backfill` fills missing prediction archives only when real historical provider-derived inputs exist, and reports unavailable/skipped results otherwise.

**Independent Test**: A match with a valid pre-match provider-derived prior can be backfilled; a match without sufficient real historical inputs returns `data_unavailable` or skipped/unavailable and does not create a synthetic archive.

### Tests for User Story 2C

- [X] T032 [P] [US2] Add failing provider-backed backfill candidate discovery tests for final matches missing archives in `tests/test_wc_jobs.py`
- [X] T033 [P] [US2] Add failing backfill execution tests using existing bookmaker prior/model-input paths and mocked prediction calculation in `tests/test_wc_jobs.py`
- [X] T034 [P] [US2] Add failing tests that missing real historical provider-derived inputs return `data_unavailable` or skipped/unavailable without calling archive creation in `tests/test_wc_jobs.py`
- [X] T035 [P] [US2] Add failing safety tests that `NO_ODDS_CASES`, `_synthesized_poisson_result`, `no_odds_synthetic_backfill`, and user-reported historical seed behavior are not registered as active tasks in `tests/test_wc_jobs_safety.py`
- [X] T036 [P] [US2] Add failing CLI tests for `predict:backfill --dry-run`, `--match-id`, `--db`, and JSON unavailable output in `tests/test_wc_jobs_cli.py`

### Implementation for User Story 2C

- [X] T037 [US2] Implement provider-backed missing-archive candidate discovery in `wc_jobs.py`
- [X] T038 [US2] Implement real historical provider-derived prior lookup for `predict:backfill` without hard-coded synthetic/no-odds match lists in `wc_jobs.py`
- [X] T039 [US2] Implement provider-backed backfill execution using existing model input, prediction calculation, persistence, and archive paths in `wc_jobs.py`
- [X] T040 [US2] Implement `data_unavailable` or skipped/unavailable Run Result handling for matches without sufficient real inputs in `wc_jobs.py`
- [X] T041 [US2] Ensure `predict:backfill` task metadata explicitly marks synthetic/no-odds archive generation as inactive/unsupported in `wc_jobs.py`

**Checkpoint**: Provider-backed backfill is active; synthetic/no-odds backfill is not an active registry task.

---

## Phase 7: User Story 3A - Preserve Legacy Script Entry Points (Priority: P2)

**Goal**: Existing operator script filenames remain callable but delegate to the shared runner.

**Independent Test**: Running legacy scripts with existing supported options produces behavior equivalent to the matching `wc_jobs.py` task.

### Tests for User Story 3A

- [X] T042 [P] [US3] Update failing legacy delegation tests for `scripts/auto_predict_upcoming.py` in `tests/test_auto_predict_upcoming.py`
- [X] T043 [P] [US3] Add failing legacy delegation tests for provider-backed `scripts/backfill_missing_archives.py` behavior in `tests/test_backfill_missing_archives.py`
- [X] T044 [P] [US3] Add failing tests that the legacy backfill script does not expose the synthetic/no-odds path as the default active registry behavior in `tests/test_backfill_missing_archives.py`

### Implementation for User Story 3A

- [X] T045 [US3] Replace core logic in `scripts/auto_predict_upcoming.py` with a thin delegate to `wc_jobs.run_task("predict:upcoming")` while preserving CLI arguments and printed summary
- [X] T046 [US3] Replace active provider-backed path in `scripts/backfill_missing_archives.py` with a delegate to `wc_jobs.run_task("predict:backfill")` while preserving supported CLI arguments
- [X] T047 [US3] Guard or retire the synthetic/no-odds branch in `scripts/backfill_missing_archives.py` so it cannot be invoked as an active default path
- [X] T048 [US3] Confirm `scripts/seed_historical_score_predictions.py` remains unregistered and outside the active registry in `wc_jobs.py`

**Checkpoint**: Existing script names work as wrappers, and the synthetic backfill branch is not exposed as active registry behavior.

---

## Phase 8: User Story 3B - Delegate Request-Triggered Sync Paths (Priority: P2)

**Goal**: Existing request-triggered World Cup sync behavior delegates through shared runner-compatible tasks without adding new admin/status APIs.

**Independent Test**: `/api/world-cup/sync` maps scope to `sync:<scope>` through `wc_jobs.run_task()`, and `/api/schedule` calls request helper tasks while preserving current response and warning behavior.

### Tests for User Story 3B

- [X] T049 [P] [US3] Add failing request task tests for `request:record_schedule_response` and `request:refresh_polymarket_events` in `tests/test_wc_jobs.py`
- [X] T050 [P] [US3] Add failing API contract tests for `/api/world-cup/sync` delegation and response compatibility in `tests/test_world_cup_api_contracts.py`
- [X] T051 [P] [US3] Add failing API contract tests for `/api/schedule` schedule-persistence and Polymarket-refresh delegation warnings in `tests/test_world_cup_api_contracts.py`
- [X] T052 [P] [US3] Add failing safety tests that no `/api/jobs/status`, job admin UI, queue inspection endpoint, or job-run history endpoint is added in `tests/test_wc_jobs_safety.py`

### Implementation for User Story 3B

- [X] T053 [US3] Implement `request:record_schedule_response` task handler that delegates to existing schedule-response persistence without refetching providers in `wc_jobs.py`
- [X] T054 [US3] Implement `request:refresh_polymarket_events` task handler that delegates to existing freshness/background refresh behavior in `wc_jobs.py`
- [X] T055 [US3] Update `/api/world-cup/sync` in `server.py` to call `wc_jobs.run_task()` while preserving current response envelope and HTTP status behavior
- [X] T056 [US3] Update `/api/schedule` in `server.py` to call request task handlers while preserving current schedule response and warning behavior

**Checkpoint**: Request-triggered sync paths delegate through the shared runner-compatible surface without new job infrastructure.

---

## Phase 9: User Story 4 - Understand Results And Next Action (Priority: P2)

**Goal**: Operators and AI agents receive compact, consistent, actionable run results across success, skipped, unavailable, and failed states.

**Independent Test**: CLI and importable runner results include stable status, error codes, retryability, summaries, related existing IDs, redacted errors, and useful next-action messages.

### Tests for User Story 4

- [X] T057 [P] [US4] Add failing tests for stable error codes, retryability hints, skip reasons, and next-action messages in `tests/test_wc_jobs.py`
- [X] T058 [P] [US4] Add failing credential redaction tests for CLI JSON and downstream raw results in `tests/test_wc_jobs_cli.py`
- [X] T059 [P] [US4] Add failing tests that Run Results only reference existing `syncRunId`, match IDs, archive IDs, or prediction IDs and never a new job history ID in `tests/test_wc_jobs.py`

### Implementation for User Story 4

- [X] T060 [US4] Add stable next-action text and retryability mapping for invalid, skipped, provider unavailable, and prediction failure results in `wc_jobs.py`
- [X] T061 [US4] Add related existing identifier extraction for sync runs, prediction matches, and archive IDs in `wc_jobs.py`
- [X] T062 [US4] Update CLI human output to show concise status, summary, skip reason, and next action without leaking secrets in `wc_jobs.py`

**Checkpoint**: Run Result output is consistent enough for humans, AI agents, tests, and request wrappers.

---

## Phase 10: Polish & Cross-Cutting Concerns

**Purpose**: Documentation, safety scans, and final validation across all stories.

- [X] T063 [P] Update World Cup prediction archive docs to point routine prediction/backfill commands at `python3 -m wc_jobs` and mark synthetic historical paths as non-active/legacy in `docs/score-prediction-archive.md`
- [X] T064 [P] Update validation examples if final command spelling differs from plan in `specs/005-unified-data-jobs/quickstart.md`
- [X] T065 [P] Run `python3 -m py_compile wc_jobs.py wc_sync.py wc_predictions.py server.py scripts/auto_predict_upcoming.py scripts/backfill_missing_archives.py` and fix issues in those files
- [X] T066 [P] Run `python3 -m pytest tests/test_wc_jobs.py tests/test_wc_jobs_cli.py tests/test_wc_jobs_safety.py tests/test_auto_predict_upcoming.py tests/test_backfill_missing_archives.py tests/test_world_cup_api_contracts.py` and fix issues in those files
- [X] T067 [P] Run source scan for forbidden active paths and fix matches in `wc_jobs.py`, `server.py`, `wc_sync.py`, `scripts/`, and `tests/`
- [X] T068 Verify no `jobs/` package, database migration, `job_runs` table, scheduler daemon, queue, worker, retry service, `/api/jobs/status`, admin UI, or new database selection mechanism was added in repository root, `migrations/`, `server.py`, and `specs/005-unified-data-jobs/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 Setup**: No dependencies.
- **Phase 2 Foundational**: Depends on Phase 1 and blocks all user stories.
- **Phase 3 US1 MVP**: Depends on Phase 2.
- **Phase 4 US2A Sync**: Depends on Phase 3 registry and dispatch.
- **Phase 5 US2B Upcoming Prediction**: Depends on Phase 3 registry and Phase 2 Run Result; can start after Phase 4 tests are drafted if implementation capacity allows.
- **Phase 6 US2C Provider-Backed Backfill**: Depends on Phase 3 registry and Phase 2 Run Result; should follow Phase 5 for shared prediction summary patterns.
- **Phase 7 US3A Legacy Scripts**: Depends on Phases 5 and 6 so scripts can delegate to completed handlers.
- **Phase 8 US3B Request Delegation**: Depends on Phase 4 sync handlers and request helper task registration.
- **Phase 9 US4 Result Clarity**: Depends on representative handlers from Phases 4-8.
- **Phase 10 Polish**: Depends on all desired user stories.

### User Story Dependencies

- **US1 (P1)**: First MVP; no dependency beyond foundational runner.
- **US2 (P1)**: Builds on US1 registry/run machinery; sync, upcoming prediction, and backfill are independently testable slices.
- **US3 (P2)**: Depends on the relevant US2 handlers before legacy/request paths delegate.
- **US4 (P2)**: Cross-cuts completed handlers and should be finalized after representative result types exist.

### Synthetic Backfill Boundary

- `predict:backfill` MUST NOT register or call synthetic/no-odds archive creation.
- Matches lacking real historical provider-derived inputs MUST return `data_unavailable` or skipped/unavailable.
- `scripts/backfill_missing_archives.py` may keep its filename for compatibility, but its active default path MUST delegate to provider-backed `predict:backfill`.

---

## Parallel Execution Examples

### User Story 1

```bash
# Tests can be drafted in parallel:
Task T013: tests/test_wc_jobs.py
Task T014: tests/test_wc_jobs_safety.py
Task T015: tests/test_wc_jobs_cli.py
```

### User Story 2A

```bash
# Sync tests can be drafted before implementation:
Task T020: tests/test_wc_jobs.py
Task T022: tests/test_wc_jobs_cli.py
```

### User Story 2C

```bash
# Backfill behavior and safety tests can be drafted together:
Task T032: tests/test_wc_jobs.py
Task T035: tests/test_wc_jobs_safety.py
Task T036: tests/test_wc_jobs_cli.py
```

### User Story 3

```bash
# Legacy script and API contract work can proceed in separate files after handlers exist:
Task T042: tests/test_auto_predict_upcoming.py
Task T043: tests/test_backfill_missing_archives.py
Task T050: tests/test_world_cup_api_contracts.py
```

---

## Implementation Strategy

### MVP First

1. Complete Phase 1 and Phase 2.
2. Complete Phase 3 US1 so `wc_jobs.py` can list, describe, validate, and expose safe task metadata.
3. Stop and validate the catalog with CLI list/describe and safety tests.

### Incremental Delivery

1. Add Phase 4 sync delegation and validate against existing `wc_sync.py` behavior.
2. Add Phase 5 `predict:upcoming` and validate dry-run/non-dry-run behavior with mocks.
3. Add Phase 6 provider-backed `predict:backfill` and prove synthetic/no-odds backfill is not active.
4. Add Phase 7 legacy script wrappers.
5. Add Phase 8 request-triggered delegation.
6. Finish Phase 9 result clarity and Phase 10 validation.

### Guardrails

- Do not create a `jobs/` package.
- Do not add migrations or a `job_runs` table.
- Do not implement a scheduler daemon, queue, worker, complex dependency graph, retry service, `/api/jobs/status`, admin UI, or new database selection mechanism.
- Do not set or document `ODDS_API_FIXTURE_PATH` as a run path.
- Do not add reusable local provider fixtures.
- Do not reintroduce API-Football as active code, env var, endpoint, task, provider, or UI behavior.
