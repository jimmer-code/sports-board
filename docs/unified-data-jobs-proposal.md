# Unified Data Jobs Architecture Proposal

> **Historical background only.** This proposal describes the larger job framework that informed feature `005-unified-data-jobs`, but it is **not** the current implementation plan. The accepted 005 scope deliberately rejected a `jobs/` package, `job_runs` table, scheduler daemon, queue, worker, retry service, `/api/jobs/status`, admin UI, and new database selection mechanism. Current work should follow `specs/005-unified-data-jobs/plan.md`: root-level `wc_jobs.py`, lightweight registry/CLI, direct Run Result returns, existing persistence, and provider-backed World Cup data only.

> Scope: data generation, scheduled jobs, backfills, and prediction pipelines — with special focus on the World Cup module.

## 1. Current-state findings

### 1.1 What exists today

| Layer | Components | How they run |
|---|---|---|
| **Cache pruning** | `cache_maintenance.py` | Triggered inline during cache writes; no schedule. |
| **Schedule response** | `schedule_response_cache.py` | Request-driven stale-while-revalidate via `ThreadPoolExecutor`. |
| **World Cup sync** | `wc_sync.py` scopes: `teams`, `schedule`, `bookmaker_odds`, `polymarket_events`, `polymarket_prices`, `lineups`, `tactics`, `public_squads`, `fotmob_public`, `rankings`, `injuries`, `all_safe` | Triggered by `/api/schedule` side-effect, `POST /api/world-cup/sync`, or programmatic calls (`run_daily_availability_sync`, async Polymarket refresh). |
| **World Cup predictions** | `wc_predictions.py` + `wc_ai_analysis.py` | On-demand via API, or driven by `scripts/auto_predict_upcoming.py` (intended every 10 min via systemd timer in `ops-hub`). |
| **Backfills / seeds** | `scripts/backfill_missing_archives.py`, `scripts/seed_historical_score_predictions.py` | Run manually by operators; hard-coded match IDs. |
| **Frontend polling** | `public/variant-d.jsx` / `src/variant-d.jsx` | `setInterval` every 60–300 s. |

### 1.2 What works well

- `wc_database.py` is already the single persistence layer for World Cup durable state.
- `wc_sync.py` already introduced a **scope-based sync registry** with audit records (`sync_runs`).
- `wc_predictions.py` already has a clean pipeline: inputs → Poisson baseline → AI judgement → persist + archive.
- `cache_maintenance.prune_cache_dir` is a single reusable cache janitor.

### 1.3 Pain points

1. **No in-repo scheduler abstraction.** Timers live in `ops-hub` and call standalone scripts. It is hard to reason about cadence, dependencies, and failures from this repo.
2. **Scripts are narrow and hard-coded.** `backfill_missing_archives.py` knows about four match IDs; `seed_historical_score_predictions.py` knows about four matches. Adding a new tournament means editing scripts.
3. **Ad-hoc triggering.** World Cup DB writes happen as a side-effect of `/api/schedule`, inside an async daemon thread for Polymarket, and inside `wc_predictions` for match-day FotMob refreshes. There is no explicit job lifecycle.
4. **No unified job status / health surface.** Operators must query `sync_runs`, `score_prediction_archives`, and logs separately.
5. **Prediction backfill is not generalized.** The same “find finals without archives → run pipeline → write archive” logic is partly in a script and partly documented as a Python snippet.
6. **Extensibility is weak.** Adding a new data source today means: add a module, add a branch in `wc_sync.py`, maybe add a script, and manually wire a timer in `ops-hub`.

## 2. Proposed architecture: a single job framework

Introduce a small, in-repo **job framework** with three concepts:

- **Job** — a named, idempotent unit of work (e.g. `sync:polymarket_events`, `predict:upcoming`, `backfill:archives`).
- **Trigger** — what causes it to run: `request`, `timer`, `manual`, `dependency`.
- **Registry** — a declarative table where jobs are registered, discovered, and configured.

The existing `wc_sync.py` scope registry becomes the **sync subset** of this framework. Prediction and backfill become first-class jobs too.

### 2.1 Design principles

1. **One registry, one CLI, one API.** All recurring/operator data work goes through `sports_board_jobs.py` (or `jobs/` package). Standalone scripts become thin shims or are deleted.
2. **Jobs are configuration-driven, not hard-coded.** Match lists, windows, caps, and cadence are derived from config or DB state, not from constants in script files.
3. **Explicit lifecycle over side-effects.** `/api/schedule` may still *enqueue* a sync job, but it does not perform the sync inline. Prediction API calls may still compute on demand, but the periodic batch predictor is a job.
4. **Status is observable.** Each run writes a `job_runs` row with state (`pending`, `running`, `success`, `failed`), duration, records changed, and links to `sync_runs` / prediction archives where applicable.
5. **Extensible by registration.** Adding a new data source means: implement a function, decorate/register it, and optionally set a cadence in config.

### 2.2 High-level flow

```
┌─────────────────────────────────────────────────────────────────┐
│  Triggers                                                        │
│  ├── Frontend poll → /api/schedule                               │
│  ├── ops-hub systemd timer → python3 -m jobs run <job>           │
│  ├── Operator → python3 -m jobs run <job> --dry-run              │
│  └── Internal → jobs.enqueue(<job>, when=...)                   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  Job registry (sports_board_jobs.REGISTRY)                       │
│  ├── sync:schedule       → wc_sync.sync_world_cup_scope("schedule")│
│  ├── sync:polymarket_events                                      │
│  ├── sync:fotmob_public                                          │
│  ├── predict:upcoming    → auto_predict logic                    │
│  ├── predict:backfill    → generalized backfill                  │
│  ├── maintenance:prune_cache                                     │
│  └── ...                                                         │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│  job_runs table + existing sync_runs / archives                  │
│  (single place to ask "what ran, when, did it work?")            │
└─────────────────────────────────────────────────────────────────┘
```

## 3. Concrete changes

### 3.1 New module: `jobs/` package

```text
jobs/
├── __init__.py              # registry + run helpers
├── __main__.py              # python3 -m jobs run <job> [--dry-run] [--force]
├── registry.py              # @job decorator, REGISTRY dict, config resolution
├── scheduler_config.py      # default cadences, TTLs, caps (overridable by env)
├── runners/
│   ├── __init__.py
│   ├── sync_runner.py       # wraps wc_sync.sync_world_cup_scope
│   ├── predict_runner.py    # upcoming + backfill logic, extracted from scripts
│   └── maintenance_runner.py # cache prune, future cleanup jobs
└── operators.py             # CLI helpers: list, status, retry, inspect
```

### 3.2 Unify the three current scripts

| Current file | New home | Notes |
|---|---|---|
| `scripts/auto_predict_upcoming.py` | `jobs/runners/predict_runner.py::run_upcoming_predictions()` | Keep CLI compatibility via `python3 -m jobs run predict:upcoming`. |
| `scripts/backfill_missing_archives.py` | `jobs/runners/predict_runner.py::run_archive_backfill()` | Generalize to scan finals without archives; accept `--match-id`, `--source-filter`. |
| `scripts/seed_historical_score_predictions.py` | `jobs/runners/predict_runner.py::seed_historical_predictions()` or a one-off migration | Mark as run-once; keep for reproducibility but not in daily path. |

### 3.3 Unify sync triggers

Replace the inline side-effects in `server.py` with **job enqueueing**:

- `/api/schedule` with `wc` still records the schedule response, but the heavy lifting (Polymarket async refresh) becomes `jobs.enqueue("sync:polymarket_events", when="async")`.
- `run_daily_availability_sync()` becomes `jobs.run_multi(["sync:injuries", "sync:fotmob_public", "sync:polymarket_events"])`.
- `POST /api/world-cup/sync` becomes a thin wrapper over `jobs.run("sync:{scope}")`.

### 3.4 New table: `job_runs`

```sql
CREATE TABLE job_runs (
    id TEXT PRIMARY KEY,
    job_key TEXT NOT NULL,            -- e.g. "sync:polymarket_events"
    trigger TEXT NOT NULL,            -- "timer" | "manual" | "request" | "dependency"
    status TEXT NOT NULL,             -- "pending" | "running" | "success" | "failed" | "skipped"
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    config_json TEXT,                 -- resolved config for this run
    result_json TEXT,                 -- summary dict
    error_code TEXT,
    error_message TEXT,
    related_sync_run_id TEXT,         -- FK-ish to sync_runs
    related_archives_count INTEGER DEFAULT 0,
    created_records INTEGER DEFAULT 0,
    updated_records INTEGER DEFAULT 0,
    UNIQUE(job_key, started_at) ON CONFLICT REPLACE
);
CREATE INDEX idx_job_runs_job_status ON job_runs(job_key, status, started_at DESC);
```

This becomes the single pane of glass for operators.

### 3.5 Configuration-driven cadence

Move TTLs/caps from scattered constants into `jobs/scheduler_config.py`:

```python
DEFAULT_CONFIG = {
    "sync:schedule":         {"ttl_seconds": 300,  "trigger": "request"},
    "sync:polymarket_events":{"ttl_seconds": 3600, "trigger": "timer", "cron": "0 * * * *"},
    "sync:fotmob_public":    {"ttl_seconds": 86400,"trigger": "timer", "cron": "0 6 * * *"},
    "predict:upcoming":      {"window_start_min": 30, "window_end_min": 360, "max_per_run": 8, "trigger": "timer", "cron": "*/10 * * * *"},
    "maintenance:prune_cache":{"ttl_seconds": 3600, "trigger": "request"},
}
```

Environment variables override these values (e.g. `JOB_PREDICT_UPCOMING_MAX_PER_RUN=4`).

## 4. Example: what the new code looks like

### 4.1 Registering a job

```python
# jobs/runners/sync_runner.py
from jobs.registry import job
import wc_sync

@job("sync:schedule", ttl_seconds=300)
def run_schedule(ctx):
    return wc_sync.sync_world_cup_scope("schedule", timezone_name=ctx.timezone_name)

@job("sync:polymarket_events", ttl_seconds=3600)
def run_polymarket_events(ctx):
    return wc_sync.sync_world_cup_scope("polymarket_events", force=ctx.force)
```

### 4.2 Running a job

```bash
# Operator CLI
python3 -m jobs run sync:polymarket_events --force
python3 -m jobs run predict:upcoming --dry-run --window-end-min 1440
python3 -m jobs run predict:backfill --match-id wc-760425
python3 -m jobs list
python3 -m jobs status --last 24h
```

### 4.3 Server integration

```python
# server.py (conceptual)
from jobs import enqueue, run as run_job

@app.route("/api/schedule")
def api_schedule():
    ...
    if "wc" in sports:
        # side-effect becomes explicit async job enqueue
        enqueue("sync:schedule", trigger="request")
        enqueue("sync:polymarket_events", trigger="request", when="async")
    return response

@app.route("/api/world-cup/sync", methods=["POST"])
def api_wc_sync():
    payload = request.get_json(force=True) or {}
    scope = payload.get("scope", "all_safe")
    result = run_job(f"sync:{scope}", trigger="manual", force=payload.get("force"))
    return jsonify(result)

@app.route("/api/jobs/status")
def api_jobs_status():
    return jsonify(jobs.recent_status())
```

## 5. Extensibility roadmap

This framework makes the following additions trivial:

| Future need | How it fits |
|---|---|
| New World Cup data source (e.g. Opta injuries) | Add module, register `sync:injuries` runner, set cadence in config. |
| Post-match summary ingestion | Register `sync:match_recaps` runner. |
| Periodic model retraining / calibration | Register `compute:recalibrate` runner. |
| General-sports cache warming | Register `sync:cache_warm:{sport}` runners; no wc-specific code needed. |
| Alerting on repeated failures | Query `job_runs` where `status = 'failed'` and `trigger = 'timer'`. |

## 6. Migration plan (phased)

### Phase 1 — Add the framework (no behavior change)

1. Create `jobs/` package with registry, config, and CLI.
2. Add `job_runs` migration.
3. Register existing sync scopes as `sync:*` jobs that delegate to `wc_sync.py`.
4. Keep `server.py` and scripts untouched.

### Phase 2 — Migrate scripts into runners

1. Move `auto_predict_upcoming.py` logic into `predict:upcoming` runner.
2. Generalize `backfill_missing_archives.py` into `predict:backfill` runner.
3. Convert `seed_historical_score_predictions.py` into a run-once job or migration.
4. Replace script bodies with thin shims that call `python3 -m jobs run ...` for backward compatibility.

### Phase 3 — Replace inline side-effects with job enqueueing

1. In `server.py`: replace `record_schedule_response()` inline sync and async Polymarket thread with `enqueue()` calls.
2. In `wc_predictions.py`: replace match-day FotMob refresh side-effect with `enqueue("sync:fotmob_public", ...)` or a direct runner call gated by freshness.
3. Update `ops-hub` timer units to call `python3 -m jobs run <job>`.

### Phase 4 — Add observability

1. Add `/api/jobs/status` endpoint.
2. Add a small admin UI section (or expose via `/api/world-cup/status`).
3. Add tests under `tests/test_jobs_*.py`.

## 7. What NOT to change

- Keep `wc_database.py` as the single persistence layer.
- Keep the prediction pipeline math in `wc_predictions.py`.
- Keep provider clients (`wc_polymarket.py`, `wc_fotmob.py`, etc.) unchanged; only their *calling* layer moves.
- Keep `cache_maintenance.prune_cache_dir()` as the implementation; just wrap it in a job.

## 8. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Moving sync out of request path delays DB updates | `enqueue("sync:schedule", when="inline")` can still run inline for request-critical paths; the framework decides, not the caller. |
| Adds abstraction overhead | Registry + decorator is ~150 lines. The win is observability and extensibility. |
| Breaks existing ops-hub timers | Phase 3 updates timers; until then keep old script shims. |
| Async enqueue needs a worker | Start with a simple in-process executor; only add a background worker if timers cannot cover the load. |

## 9. Historical Recommendation And 005 Decision

The original recommendation was to implement the full `jobs/` framework. Feature `005-unified-data-jobs` narrowed that recommendation for this personal local project: implement only a root-level `wc_jobs.py` registry, shared runner, CLI wrapper, legacy-script delegation, and request-triggered delegation.

Do not use this document as approval to add the heavier framework pieces. If the project later needs durable job history or background execution, write a new spec that explicitly re-opens those rejected items.
