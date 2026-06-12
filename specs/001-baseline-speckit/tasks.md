# Tasks: SportsBoard Baseline Migration

**Input**: Design documents from `/specs/001-baseline-speckit/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: This baseline migration does not add a new automated test suite. Tasks use existing build, syntax, endpoint, and smoke validation commands from quickstart.md.

**Organization**: Tasks are grouped by user story to enable independent validation of the existing implementation.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on incomplete tasks)
- **[Story]**: Which user story this task validates
- Include exact file paths in descriptions

## Phase 1: Setup (Shared Baseline Documentation)

**Purpose**: Establish the Spec Kit baseline artifacts and command references without rebuilding the app.

- [ ] T001 [P] Confirm setup and baseline validation commands in README.md match specs/001-baseline-speckit/quickstart.md
- [ ] T002 [P] Confirm the active feature pointer in .specify/feature.json and plan reference in AGENTS.md target specs/001-baseline-speckit/plan.md
- [ ] T003 [P] Confirm cache ignore and retention expectations across .gitignore, cache_maintenance.py, and specs/001-baseline-speckit/plan.md cover FR-014

---

## Phase 2: Foundational (Blocking Validation)

**Purpose**: Prove the current application can be built and started before validating user stories.

**CRITICAL**: Complete these checks before treating any user story as baseline-ready.

- [ ] T004 [P] Run Python syntax validation for server.py, sports_sources.py, schedule_response_cache.py, and cache_maintenance.py covering SC-007
- [ ] T005 [P] Run frontend build validation for package.json, vite.config.js, src/main.jsx, and src/variant-d.jsx covering SC-001 and SC-007
- [ ] T006 [P] Validate the health route and static serving behavior in server.py covering FR-015, SC-001, and SC-006

**Checkpoint**: Baseline runtime is buildable and service routes are reachable.

---

## Phase 3: User Story 1 - View the Three-Day Sports Slate (Priority: P1) MVP

**Goal**: Verify the dashboard renders the default three-day sports schedule with day grouping, status visibility, and hero emphasis.

**Independent Test**: Start the local service, open `/`, and call `/api/schedule?days=3`.

### Baseline Validation for User Story 1

- [ ] T007 [US1] Validate the default schedule response path in server.py, schedule_response_cache.py, and sports_sources.py covers FR-001, FR-002, FR-010, SC-001, and SC-002
- [ ] T008 [P] [US1] Validate day tabs, day labels, and event counts in src/variant-d.jsx cover FR-003
- [ ] T009 [P] [US1] Validate live/upcoming/final indicators, live count, and auto-refresh behavior in src/variant-d.jsx cover FR-004
- [ ] T010 [P] [US1] Validate hero event selection and rest-of-day preservation across sports_sources.py and src/variant-d.jsx cover FR-006

**Checkpoint**: User Story 1 is documented and independently smoke-testable.

---

## Phase 4: User Story 2 - Explore and Inspect Events (Priority: P2)

**Goal**: Verify the dashboard supports filtering, event details, theme persistence, and recovery states.

**Independent Test**: Use a populated schedule to toggle filters, clear filters, open details, reload after a theme change, and trigger retry from an error state when available.

### Baseline Validation for User Story 2

- [ ] T011 [P] [US2] Validate sport/status filtering and clear-all behavior in src/variant-d.jsx cover FR-005
- [ ] T012 [P] [US2] Validate event detail panels for matchup, tennis, and F1 variants in src/variant-d.jsx cover FR-007
- [ ] T013 [P] [US2] Validate theme cookie read/write behavior in src/main.jsx and src/variant-d.jsx covers FR-008 and SC-005
- [ ] T014 [P] [US2] Validate loading, empty, error, and retry states in src/variant-d.jsx cover FR-009

**Checkpoint**: User Story 2 is documented and independently smoke-testable.

---

## Phase 5: User Story 3 - Operate a Reliable Local Schedule Service (Priority: P3)

**Goal**: Verify the local service contract, input validation, source warnings, cache behavior, and cache pruning.

**Independent Test**: Call `/api/schedule` with valid and invalid query parameters, inspect cache metadata, and verify warning/error behavior.

### Baseline Validation for User Story 3

- [ ] T015 [P] [US3] Validate request parameter handling in server.py covers FR-011 and SC-003
- [ ] T016 [P] [US3] Validate source warning and partial failure behavior in sports_sources.py covers FR-013
- [ ] T017 [P] [US3] Validate whole-response stale-while-revalidate and inflight refresh de-duplication in schedule_response_cache.py cover FR-012 and SC-004
- [ ] T018 [P] [US3] Validate source cache writes and pruning behavior in sports_sources.py and cache_maintenance.py cover FR-012 and FR-014

**Checkpoint**: User Story 3 is documented and independently smoke-testable.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Keep the Spec Kit baseline aligned with the completed project and identify low-risk follow-up cleanup.

- [ ] T019 [P] Confirm specs/001-baseline-speckit/contracts/api-schedule.md matches server.py and schedule_response_cache.py
- [ ] T020 [P] Run all commands in specs/001-baseline-speckit/quickstart.md and update README.md if any command has drifted
- [ ] T021 [P] Decide whether public/variant-d.jsx, public/variant-d.css, public/metadata.jsx, and public/theme.css remain intentional fallback sources or should be retired in a future cleanup task

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup completion and blocks story validation
- **User Story 1 (Phase 3)**: Depends on Foundational completion
- **User Story 2 (Phase 4)**: Depends on Foundational completion and can be validated independently of User Story 1 when live or cached provider data exists
- **User Story 3 (Phase 5)**: Depends on Foundational completion and can be validated independently through endpoint calls
- **Polish (Phase 6)**: Depends on the desired story validations

### User Story Dependencies

- **User Story 1 (P1)**: No dependency on other stories after Foundational
- **User Story 2 (P2)**: No dependency on User Story 3 after Foundational; needs schedule data to demonstrate UI filtering/detail states
- **User Story 3 (P3)**: No dependency on frontend story validation after Foundational

### Parallel Opportunities

- T001, T002, and T003 can run in parallel.
- T004, T005, and T006 can run in parallel once dependencies are installed.
- T008, T009, and T010 can run in parallel after T007.
- T011, T012, T013, and T014 can run in parallel.
- T015, T016, T017, and T018 can run in parallel.
- T019, T020, and T021 can run in parallel after story validation.

---

## Parallel Example: User Story 2

```bash
Task: "Validate sport/status filtering and clear-all behavior in src/variant-d.jsx"
Task: "Validate event detail panels for matchup, tennis, and F1 variants in src/variant-d.jsx"
Task: "Validate theme cookie read/write behavior in src/main.jsx and src/variant-d.jsx"
Task: "Validate loading, empty, error, and retry states in src/variant-d.jsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational validation
3. Complete Phase 3: User Story 1 validation
4. Stop and confirm the baseline dashboard can be demonstrated

### Incremental Delivery

1. Confirm baseline build and service health
2. Validate schedule viewing
3. Validate filtering, detail, theme, and recovery states
4. Validate service resilience and cache behavior
5. Complete polish tasks and use this baseline for future Spec Kit features

### Future Feature Strategy

After this migration, new product changes should create a new feature spec instead of expanding this baseline feature beyond documentation and validation.
