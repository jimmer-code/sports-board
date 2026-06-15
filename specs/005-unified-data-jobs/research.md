# Research: Unified World Cup Data Jobs

## Decision: Use A Single Lightweight Module

**Decision**: Implement the registry, shared run entry point, result normalization, and CLI main in one root-level `wc_jobs.py` module.

**Rationale**: SportsBoard's World Cup backend already uses flat root-level modules such as `wc_sync.py`, `wc_predictions.py`, and `wc_database.py`. A single module is easiest for a future maintainer or AI agent to find, keeps imports direct, and avoids turning a local helper into a framework.

**Alternatives considered**:

- `jobs/` package: rejected for this feature because it suggests a broader framework and invites scheduler/config/operator modules that are out of scope.
- Extend `wc_sync.py` directly: rejected because prediction and backfill tasks are not sync scopes, and mixing all task concerns into sync orchestration would make discovery worse.
- Keep only scripts: rejected because scripts are the current fragmentation problem.

## Decision: Run Results Are Return Values, Not Durable Job Records

**Decision**: Represent each run as a compact return value from the shared runner and CLI/API wrappers. Do not add a `job_runs` table.

**Rationale**: The user explicitly wants a lightweight local solution. Existing `sync_runs`, score prediction results, score prediction archives, and logs already record durable state where it matters. A separate job history would add schema, migration, retention, and consistency work without solving the immediate discovery and invocation problem.

**Alternatives considered**:

- Durable `job_runs` table: rejected as too heavy and explicitly out of scope.
- In-memory history: rejected because it disappears between process runs and adds little value over direct command output.
- Reuse only raw downstream returns: rejected because sync, prediction, and backfill paths currently return different shapes; a normalized wrapper result is useful for tests and operators.

## Decision: Register Existing Behavior, Do Not Rewrite It

**Decision**: The registry delegates to existing World Cup functions:

- `sync:<scope>` calls the existing `sync_world_cup_scope()` behavior.
- request schedule persistence calls the existing schedule-response persistence helper.
- Polymarket refresh uses the existing freshness/async helper where current request behavior depends on it.
- upcoming prediction generation calls the existing prediction pipeline through the current candidate-selection behavior.
- archive backfill uses existing local durable state and real provider-derived historical inputs.

**Rationale**: The feature is about unifying invocation, not changing provider clients, provider normalization, prediction math, or AI judgement rules. Delegation keeps blast radius small and makes test comparisons straightforward.

**Alternatives considered**:

- Rewrite provider clients behind task abstractions: rejected because it risks provider behavior regressions and violates the feature constraints.
- Rewrite prediction math into a job runner: rejected because score forecasting is already implemented and validated elsewhere.
- Refetch schedule in request-triggered sync: rejected because `/api/schedule` already has a provider result and should persist that exact response when possible.

## Decision: Request Delegation Is In-Process And Non-Queued

**Decision**: Server request paths call the shared runner or runner-compatible functions directly. They may preserve existing inline or existing background-thread behavior, but the feature will not introduce a queue, worker, or scheduler daemon.

**Rationale**: The current app is local and single-user. A queue would require lifecycle, observability, retry, and shutdown semantics that are beyond the scoped need. Direct calls keep current API semantics and latency expectations intact.

**Alternatives considered**:

- Queue/enqueue abstraction: rejected because it implies workers and job lifecycle.
- Scheduler daemon: rejected because external timers already exist and this feature is only about a shared invocation surface.
- New `/api/jobs/status`: rejected because existing `/api/world-cup/sync/runs`, archives, and logs are sufficient for this lightweight phase.

## Decision: Legacy Scripts Become Thin Delegates

**Decision**: Keep the current script filenames callable, but move reusable behavior behind registered tasks where covered. Existing arguments such as dry run, window start/end, caps, and database path override should continue to map to the shared run request.

**Rationale**: Existing production or ops timers may still invoke script names. Thin delegates let those timers keep working while consolidating logic in one place.

**Alternatives considered**:

- Delete scripts immediately: rejected because it risks breaking existing timers and local muscle memory.
- Keep scripts independent forever: rejected because it preserves duplicate task logic.
- Add new scripts for every task: rejected because it multiplies entry points again.

## Decision: Backfill Is Provider-Backed By Default

**Decision**: The active `predict:backfill` task should find missing archives and fill them only when sufficient real historical provider-derived inputs exist. If inputs are missing, it returns a structured unavailable result.

**Rationale**: The project policy forbids demo/sample/reusable fixture data and the user requested real provider-only behavior. Historical one-off scripts that record user-reported or synthetic archive values should not become active recurring registry behavior.

**Alternatives considered**:

- Preserve synthetic no-odds archive generation as a registered task: rejected because it conflicts with this feature's provider-only direction.
- Delete all historical one-off scripts during this feature: rejected as a bigger cleanup than needed for the plan; tasks can later retire or guard them explicitly.
- Require provider calls for all finals before backfill: rejected because the existing database may already hold valid provider-derived snapshots that are sufficient.

## Decision: Safety Is Verified At Registry, CLI, Docs, And Tests

**Decision**: The registry must not expose active API-Football task keys or fixture-backed tasks. CLI/docs/scripts added by this feature must not set or recommend `ODDS_API_FIXTURE_PATH`. Tests should cover those safeguards directly.

**Rationale**: The strongest failure mode for a future agent is reintroducing a retired path or sample-data fallback while trying to make local runs pass. Direct safety tests make the boundary executable.

**Alternatives considered**:

- Rely on code review only: rejected because future automated agents need machine-checkable guardrails.
- Allow fixture fallback in local CLI: rejected by project policy.
- Keep retired task aliases for compatibility: rejected because API-Football is retired and active aliases would make it look supported.
