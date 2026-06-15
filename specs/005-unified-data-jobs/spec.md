# Feature Specification: Unified World Cup Data Jobs

**Feature Branch**: `005-unified-data-jobs`

**Created**: 2026-06-15

**Status**: Draft

**Input**: User description: "简化并统一 SportsBoard 当前 World Cup 数据获取代码，让未来维护者和 AI 代理可以从一个轻量入口发现、运行、理解数据同步、预测生成和回填任务。请把 docs/unified-data-jobs-proposal.md 作为背景参考，用来理解当前代码路径、痛点和迁移目标，但本次功能要刻意收窄为个人本地项目适用的轻量方案。不要实现重型 job 系统、调度守护进程、队列、worker、复杂依赖图或完整管理后台。目标是引入一个轻量 registry 和共享运行入口/CLI，统一现有 World Cup sync、prediction、backfill 的调用方式，同时保留现有真实 provider 行为。不要重写现有 provider client，不要重写预测数学逻辑。现有脚本和 request-triggered sync 路径应逐步改为委托给这个共享入口，从而更容易维护。本功能必须继续只使用真实 provider 数据；不得加入 demo/sample/reusable fixture 数据；不得设置 ODDS_API_FIXTURE_PATH；必须保持 API-Football 退役状态，不得重新引入 API-Football 代码、环境变量、接口或 UI。"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Discover World Cup Data Tasks (Priority: P1)

As the local SportsBoard maintainer or an AI coding agent, I want one lightweight place to discover the available World Cup sync, prediction, and backfill tasks, so that I can understand what data work exists without searching across scripts, request handlers, and docs.

**Why this priority**: Discovery is the core maintenance problem. A shared runner is only useful if future maintainers can first see the task catalog, scope, inputs, safety policy, and expected provider behavior from one entry point.

**Independent Test**: Can be tested by listing or describing registered World Cup data tasks and confirming the catalog covers the current sync scopes, upcoming prediction generation, and archive backfill without referencing retired or forbidden data sources.

**Acceptance Scenarios**:

1. **Given** the maintainer has a local checkout, **When** they ask the shared entry point to list World Cup data tasks, **Then** they see each supported task key, a concise description, accepted options, default behavior, and whether it reads real provider data or only local durable state.
2. **Given** an AI agent needs to update data, **When** it inspects the task catalog, **Then** it can identify the correct sync, prediction, or backfill task without opening individual legacy scripts first.
3. **Given** a forbidden or retired data path is searched for in the catalog, **When** the maintainer reviews the task descriptions, **Then** no task advertises demo data, reusable fixtures, `ODDS_API_FIXTURE_PATH`, API-Football, API-Football credentials, API-Football endpoints, or API-Football UI behavior.

---

### User Story 2 - Run Data Tasks Through One Local Entry Point (Priority: P1)

As the local operator, I want to run World Cup provider sync, upcoming prediction generation, and archive backfill through one consistent command surface, so that routine data work uses the same options, output shape, and error handling.

**Why this priority**: Running tasks is the first practical payoff. The feature should reduce day-to-day command guessing while preserving existing data quality and provider constraints.

**Independent Test**: Can be tested by running a dry preview where available, then running one real sync task and one prediction or backfill task against local state, and confirming the results match the existing behavior for success, skipped, unavailable, and provider-error cases.

**Acceptance Scenarios**:

1. **Given** provider credentials are available and quota allows access, **When** the operator runs a supported World Cup sync task, **Then** the task uses the existing real provider path and reports the same data changes and provider metadata that the current path would produce.
2. **Given** provider credentials are missing, invalid, quota-limited, or the provider returns no data, **When** the operator runs a task that depends on that provider, **Then** the task reports the real provider error, unavailable state, or skipped state without substituting demo, sample, reusable fixture, or synthetic payload data.
3. **Given** the operator runs upcoming prediction generation, **When** eligible matches exist in the configured time window, **Then** predictions are generated using the existing prediction pipeline and existing AI/deterministic fallback rules without changing the prediction math.
4. **Given** the operator runs archive backfill, **When** historical real provider inputs are sufficient, **Then** missing archives can be filled from those real inputs; when inputs are insufficient, the task reports the gap instead of fabricating reusable fixture data or new synthetic provider substitutes.

---

### User Story 3 - Preserve Existing Trigger Behavior While Delegating (Priority: P2)

As a maintainer, I want existing scripts and request-triggered World Cup sync paths to delegate to the shared runner over time, so that old entry points keep working while the code becomes easier to reason about.

**Why this priority**: Backward compatibility avoids breaking local habits and existing production timers, while still moving the maintenance burden toward the shared task catalog.

**Independent Test**: Can be tested by invoking the current public sync request path and legacy scripts, then confirming their task selection, output status, provider behavior, and safety constraints match the shared runner.

**Acceptance Scenarios**:

1. **Given** a current request path triggers World Cup schedule persistence or market refresh, **When** that path is exercised, **Then** it delegates through the shared runner or a shared runner-compatible function while preserving the current response behavior and warning states.
2. **Given** a legacy operator script still exists, **When** it is run with supported arguments, **Then** it routes to the same underlying registered task and communicates any renamed command clearly.
3. **Given** an unsupported legacy path would require retired API-Football behavior or reusable fixture data, **When** it is requested, **Then** it remains unavailable or fails with a clear retired/unsupported message.

---

### User Story 4 - Understand Results And Next Action (Priority: P2)

As the maintainer or AI agent, I want each task run to return a compact, consistent result that explains what happened and what to do next, so that failures and skipped runs are easy to triage without adding a full management dashboard.

**Why this priority**: A lightweight registry still needs readable outcomes. The feature should improve local operability without introducing a durable job system or admin UI.

**Independent Test**: Can be tested by running tasks in success, skipped, invalid input, missing credential, provider unavailable, and dry preview states and verifying the result shape is consistent enough for humans and agents to parse.

**Acceptance Scenarios**:

1. **Given** a task completes successfully, **When** the run ends, **Then** the result includes task key, status, trigger, started/finished times, a concise summary, and relevant existing run or archive identifiers when available.
2. **Given** a task is skipped because it is fresh, already running, over a cap, or has no eligible matches, **When** the run ends, **Then** the result states the skip reason and does not present it as a provider failure.
3. **Given** a task fails because of invalid input or provider unavailability, **When** the run ends, **Then** the result includes a stable error code, human-readable message, retryability hint, and no leaked credential values.

### Edge Cases

- Provider credentials are absent, expired, or quota-limited during a local sync run.
- A provider returns no World Cup data for the requested window.
- The operator requests an unknown task key, retired source, retired API-Football path, or unsupported sync scope.
- A sync scope is already running and the operator did not explicitly force a run.
- A prediction run finds no eligible upcoming matches, all eligible matches already have usable predictions, or the requested cap is reached.
- A backfill run finds a final match without enough real historical provider inputs.
- A legacy script is called with options that do not map cleanly to the shared task entry.
- A task error includes provider details that must be reported without leaking backend credentials.
- Local docs, scripts, or environment examples are reviewed for forbidden fixture settings.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a lightweight registry of World Cup data tasks that is discoverable from one local entry point.
- **FR-002**: The registry MUST include the currently supported World Cup sync scopes, upcoming prediction generation, and prediction archive backfill tasks.
- **FR-003**: Each registered task MUST expose a stable task key, plain-language description, accepted inputs, defaults, safety notes, and whether it performs provider access or local-only work.
- **FR-004**: The shared entry point MUST support listing tasks, describing a single task, and running a single registered task.
- **FR-005**: The shared entry point MUST support dry preview behavior for tasks where previewing candidates is meaningful and safe.
- **FR-006**: Task run results MUST use a compact, consistent structure for status, timing, trigger/source of invocation, summary counts, related existing run/archive identifiers, skip reasons, and errors.
- **FR-007**: World Cup sync tasks MUST delegate to the existing real provider sync behavior rather than replacing provider clients or changing provider normalization.
- **FR-008**: Prediction tasks MUST delegate to the existing prediction pipeline and MUST NOT rewrite deterministic score math, AI judgement rules, cache rules, or archive persistence semantics except where needed to call them through the shared entry point.
- **FR-009**: Archive backfill tasks MUST use existing local durable state and real historical provider-derived inputs when available; when real inputs are insufficient, they MUST report the missing data instead of adding reusable fixtures, demo data, or new synthetic provider substitutes.
- **FR-010**: Existing local scripts for World Cup prediction generation and backfill SHOULD remain callable during migration and SHOULD delegate to registered tasks once their behavior is covered by the shared entry point.
- **FR-011**: Existing request-triggered World Cup sync paths SHOULD delegate to the shared entry point or a shared runner-compatible function without changing user-facing API response semantics.
- **FR-012**: The feature MUST NOT add a scheduler daemon, queue, worker pool, complex dependency graph, durable job database, retry service, or full management/admin UI.
- **FR-013**: The feature MUST NOT add, restore, or document demo/sample/reusable fixture payloads for World Cup odds, AI analysis, schedule responses, predictions, backfills, or UI validation.
- **FR-014**: The feature MUST NOT set or document `ODDS_API_FIXTURE_PATH` in local runs, scripts, docs, examples, or environment guidance.
- **FR-015**: The feature MUST preserve real provider error and unavailable states when credentials are missing, quota is exhausted, providers return empty responses, or data is not yet available.
- **FR-016**: The feature MUST keep API-Football retired and MUST NOT reintroduce API-Football code, environment variables, endpoints, UI sections, provider keys, task names, or documentation as an active path.
- **FR-017**: Task outputs and logs MUST NOT reveal credential values or secrets.
- **FR-018**: The registry and shared entry point MUST be documented enough that a future maintainer or AI agent can choose and run the correct World Cup sync, prediction, or backfill task without consulting the original architecture proposal.

### Key Entities

- **Data Task**: A registered unit of World Cup data work, such as a provider sync scope, upcoming prediction generation, or archive backfill. It has a stable key, description, accepted inputs, defaults, safety notes, and run behavior.
- **Task Registry**: The lightweight catalog that lets humans and AI agents discover supported data tasks from one place.
- **Run Request**: A local invocation of one task, including task key, trigger source, options, dry preview flag where applicable, force flag where applicable, and local database selection when supported.
- **Run Result**: The compact outcome of a task invocation, including status, timing, summary counts, related existing run/archive identifiers, skip reason, and structured error information.
- **Legacy Entry Point**: An existing script or request-triggered path that remains callable during migration but delegates to the shared runner once covered.
- **Provider State**: The real-world data availability, credential, quota, freshness, or provider-error condition reported by the existing provider path.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A maintainer can list all supported World Cup sync, prediction, and backfill tasks and identify the correct task for each routine operation in under 2 minutes.
- **SC-002**: 100% of currently supported World Cup sync scopes, upcoming prediction generation, and archive backfill flows are represented in the shared task catalog or explicitly marked out of scope/retired.
- **SC-003**: Running a migrated task through the shared entry point produces the same success, skipped, unavailable, and provider-error outcomes as the current direct path for equivalent local state and provider responses.
- **SC-004**: At least the current prediction-generation script and one current backfill path can be invoked through the shared entry point without changing prediction results for equivalent inputs.
- **SC-005**: No new local run path, documentation example, or environment guidance introduced by this feature contains `ODDS_API_FIXTURE_PATH`, reusable World Cup fixture payloads, or active API-Football behavior.
- **SC-006**: A failed provider-dependent run gives the maintainer a stable error code and human-readable next action in one command result, without requiring inspection of more than one additional log or status source.
- **SC-007**: The feature adds no always-on process, queue, worker, durable job-run table, dependency graph manager, or admin dashboard.

## Assumptions

- SportsBoard remains a personal local project with one operator and no multi-user job administration needs.
- The existing World Cup database, provider clients, provider sync behavior, prediction pipeline, AI fallback rules, and request API contracts remain the source of truth.
- The shared entry point is intended for local operator commands, AI-agent discovery, and lightweight delegation from existing paths; it is not intended to become a production scheduler.
- Existing production or ops timers may continue calling legacy script names until those scripts are replaced with thin delegates.
- Provider access may be unavailable during local development; unavailable/provider-error states are acceptable outcomes and must not be hidden behind sample data.
- Test-only synthetic payloads may exist inside test code, but this feature will not introduce reusable local JSON fixtures, demo caches, or sample provider payloads under data, cache, docs, or runtime examples.
