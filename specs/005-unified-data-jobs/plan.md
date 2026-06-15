# Implementation Plan: Unified World Cup Data Jobs

**Branch**: `005-unified-data-jobs` | **Date**: 2026-06-15 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/005-unified-data-jobs/spec.md`

**Note**: This plan creates design artifacts only. No implementation code is included in this phase.

## Summary

Introduce a lightweight World Cup data task registry and shared run entry point for SportsBoard's existing local data work. The registry makes current World Cup sync scopes, upcoming score prediction generation, and provider-backed archive backfill discoverable from one place, while a small CLI wrapper and in-process runner give operators and AI agents a consistent way to list, describe, dry-preview, and run those tasks.

This is deliberately not the full job framework proposed in `docs/unified-data-jobs-proposal.md`. The plan adopts the proposal's current-state findings and phased migration shape, but narrows the implementation to a local single-operator helper: no scheduler daemon, no queue, no worker, no dependency graph, no durable `job_runs` table, no retry service, no new status/admin UI, and no new database selection mechanism. Run results are returned directly to callers and tests. Persistent status remains in existing `sync_runs`, prediction archives/results, and logs.

The implementation preserves existing provider clients, `wc_sync.py` scope behavior, `wc_predictions.py` prediction math, AI fallback semantics, and real-provider-only policy. It must not set `ODDS_API_FIXTURE_PATH`, add reusable fixtures, or reintroduce API-Football as an active code, environment, endpoint, task, or UI path.

## Technical Context

**Language/Version**: Python 3.11+ for the backend, CLI wrapper, sync orchestration, and prediction task calls; JavaScript/React remains unchanged except for any existing API consumers.

**Primary Dependencies**: Existing Flask 3.x backend and existing World Cup modules (`wc_sync.py`, `wc_predictions.py`, `wc_database.py`, provider clients). No new runtime dependency is required for the registry or CLI.

**Storage**: Reuse the existing SQLite-backed World Cup state and existing audit/status tables such as `sync_runs`, score prediction results, and score prediction archives. Do not add a `job_runs` table or introduce another database/configuration storage mechanism.

**Testing**: Focused pytest coverage for the registry catalog, task runner result normalization, CLI argument handling, legacy script delegation, request-triggered delegation, no-fixture/no-API-Football safeguards, and preservation of current sync/prediction behavior through mocks or test-only inline payloads. Baseline checks remain `python3 -m py_compile`, pytest, and existing API smoke paths when relevant.

**Target Platform**: Local single-user SportsBoard checkout on macOS/Linux-like environments, plus existing production timers that may continue calling legacy script names during migration.

**Project Type**: Local Flask web application with Python operator scripts and a small CLI surface.

**Performance Goals**: Listing/describing tasks should complete immediately from in-process metadata. Runner overhead should be negligible compared with provider sync or prediction calls. Delegated request-triggered paths should preserve current user-facing response latency and warning behavior.

**Constraints**: Keep local runs on real provider data only. If credentials are absent, quota is exhausted, or providers return no data, show the real unavailable/error/skipped state. Keep provider keys backend-only and out of task outputs/logs. Do not change `wc_sync.py` provider normalization, provider clients, `wc_predictions.py` deterministic math, AI judgement constraints, schedule range/timezone behavior, or existing World Cup API contracts except where they call the shared runner internally.

**Scale/Scope**: World Cup module only. Cover the current sync scopes, upcoming prediction generation, and provider-backed prediction archive backfill. Exclude cache maintenance, cross-sport jobs, retraining/calibration jobs, scheduled orchestration, alerting, admin UI, and generalized multi-service operations.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The current `.specify/memory/constitution.md` is still the default placeholder template and contains no enforceable project-specific MUST or SHOULD statements. No constitution violations are identified.

Post-design re-check: PASS. The design keeps the existing local Flask/Python shape, adds no new service boundary or persistence layer, preserves backend-only credentials, and keeps gambling-adjacent prediction outputs tied to existing source-constrained behavior.

## Project Structure

### Documentation (this feature)

```text
specs/005-unified-data-jobs/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── registry-cli-contract.md
│   ├── run-result-contract.md
│   └── request-delegation-contract.md
└── tasks.md
```

### Source Code (repository root)

```text
wc_jobs.py                         # New lightweight registry, run entry, result normalization, CLI main
wc_sync.py                         # Existing sync scopes and request-triggered helpers; delegate calls through registry where appropriate
wc_predictions.py                  # Existing prediction pipeline; keep math and AI rules unchanged
server.py                          # Existing Flask routes; route sync/request side-effects through shared runner-compatible calls
scripts/
├── auto_predict_upcoming.py        # Legacy wrapper delegates to predict:upcoming while preserving compatible args
├── backfill_missing_archives.py    # Legacy wrapper delegates provider-backed backfill behavior; insufficient data is reported
└── seed_historical_score_predictions.py
                                    # Legacy one-off remains outside active recurring registry unless explicitly retired/guarded
tests/
├── test_wc_jobs.py                 # New registry, run result, CLI, and safety policy tests
├── test_wc_sync.py                 # Existing sync tests updated for delegated request-triggered paths
├── test_auto_predict_upcoming.py   # Existing script tests updated for wrapper delegation
└── test_world_cup_api_contracts.py # Existing API contract tests updated only where sync route delegates
```

**Structure Decision**: Use one repository-root module, `wc_jobs.py`, to match the existing flat `wc_*` module style and keep the feature lightweight. Do not create a `jobs/` package, scheduler configuration module, background service, queue, or database migration. Keep implementation near the existing World Cup helpers so future maintainers and AI agents can discover the active path quickly.

**Existing World Cup Path Integration**: Register existing `wc_sync.ALLOWED_SCOPES` as `sync:<scope>` tasks that call `sync_world_cup_scope()` unchanged. Add request-compatible tasks for current `/api/schedule` side effects, because `record_schedule_response()` persists an already-fetched schedule response and should not refetch providers. Register `predict:upcoming` by reusing the current candidate selection and `prediction_for_match()` behavior. Register `predict:backfill` as a provider-backed archive fill task; matches without sufficient real historical provider inputs should report `data_unavailable` instead of creating new synthetic archives.

## Complexity Tracking

No constitution violations require justification.

## Phase 0 Research Tasks

- Resolve whether to use a single module or package for the registry and CLI.
- Resolve how run results should be represented without adding durable job persistence.
- Resolve how request-triggered sync paths can delegate without adding queues/workers or changing API semantics.
- Resolve how legacy scripts delegate while keeping backward-compatible arguments.
- Resolve archive backfill scope under the real-provider-only policy.
- Resolve safety checks for forbidden fixture settings and retired API-Football paths.

## Phase 1 Design Outputs

- [research.md](./research.md): decisions and alternatives for module shape, run results, request delegation, legacy scripts, backfill policy, and safety safeguards.
- [data-model.md](./data-model.md): runtime-only entities for registered tasks, run requests, run results, provider state, and legacy adapters.
- [contracts/registry-cli-contract.md](./contracts/registry-cli-contract.md): registry and CLI command contract.
- [contracts/run-result-contract.md](./contracts/run-result-contract.md): compact run result shape, statuses, summaries, and errors.
- [contracts/request-delegation-contract.md](./contracts/request-delegation-contract.md): server/request-triggered delegation contract without new admin/status APIs.
- [quickstart.md](./quickstart.md): validation guide for listing, dry previews, delegated scripts, request-triggered sync, and safety checks.
