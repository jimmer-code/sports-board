# Quickstart: Unified World Cup Data Jobs

This guide validates the lightweight registry, CLI wrapper, legacy delegation, request-triggered delegation, and real-provider-only safety boundaries.

## Prerequisites

- Local checkout on branch `005-unified-data-jobs`.
- Existing SportsBoard Python environment.
- Existing provider credentials only if you want real provider sync success; missing credentials should produce honest unavailable/error states.
- No local fixture-provider override should be configured.

## 1. Inspect The Task Catalog

```bash
python3 -m wc_jobs list
python3 -m wc_jobs describe sync:polymarket_events
python3 -m wc_jobs describe predict:upcoming
python3 -m wc_jobs describe predict:backfill
```

Expected:

- Sync scopes from `wc_sync.py` are visible as `sync:*` tasks.
- Upcoming prediction and provider-backed backfill are visible.
- API-Football is not listed as an active provider/task.
- Fixture-backed or demo-data tasks are not listed.

## 2. Preview Upcoming Predictions

```bash
python3 -m wc_jobs run predict:upcoming --dry-run --window-end-min 1440
```

Expected:

- Command returns a Run Result with `status` of `dry_run`, `success`, or `skipped` depending on current local data.
- No prediction math changes are implied.
- No provider fixture path is required.

## 3. Run One Real Sync Task

```bash
python3 -m wc_jobs run sync:polymarket_events
```

Expected:

- With available provider access, result includes existing sync metadata and `related.syncRunId`.
- With missing/quota-limited provider access, result reports the real provider unavailable/error state.
- No sample payload is substituted.

## 4. Validate Legacy Prediction Script Delegation

```bash
python3 scripts/auto_predict_upcoming.py --dry-run --window-end-min 1440
```

Expected:

- Script remains callable.
- Output corresponds to the same task behavior as `predict:upcoming`.
- Existing options such as dry run, window bounds, max per run, and database override remain compatible.

## 5. Validate Backfill Behavior

```bash
python3 -m wc_jobs run predict:backfill --dry-run
python3 -m wc_jobs run predict:backfill --match-id wc-760425 --dry-run
```

Expected:

- Provider-backed candidates are reported when real historical provider-derived inputs are available.
- Matches without sufficient real historical inputs return a structured unavailable result.
- The active backfill task does not create new synthetic no-odds archive substitutes.

## 6. Validate Request-Triggered Delegation

Start the existing Flask app, then run:

```bash
curl -sS 'http://127.0.0.1:5000/api/schedule?sports=wc&days=3' >/tmp/sportsboard-wc-schedule.json
curl -sS -X POST 'http://127.0.0.1:5000/api/world-cup/sync' \
  -H 'Content-Type: application/json' \
  -d '{"scope":"polymarket_events"}'
```

Expected:

- `/api/schedule` keeps current schedule response behavior and adds only existing-style warnings if schedule persistence or refresh delegation fails.
- `/api/world-cup/sync` keeps current response envelope and status behavior while internally calling the shared runner.
- No generic job status/admin endpoint is required.

## 7. Run Focused Tests

```bash
python3 -m py_compile wc_jobs.py wc_sync.py wc_predictions.py server.py scripts/auto_predict_upcoming.py scripts/backfill_missing_archives.py
python3 -m pytest tests/test_wc_jobs.py tests/test_wc_jobs_cli.py tests/test_wc_jobs_safety.py tests/test_auto_predict_upcoming.py tests/test_backfill_missing_archives.py tests/test_world_cup_api_contracts.py
```

Expected:

- Registry, Run Result, CLI, legacy delegation, and request-triggered delegation tests pass.
- Existing sync and prediction behavior remains compatible.

## 8. Safety Checks

```bash
rg -n 'ODDS_API_''FIXTURE_PATH|APIFOOTBALL|apifootball' wc_jobs.py server.py wc_sync.py scripts tests
```

Expected:

- No new active fixture override path is introduced.
- API-Football references, if any remain in tests, assert retired/unsupported behavior only.
- No active task, environment variable, endpoint, or UI path reintroduces API-Football.

## Completion Evidence

The feature is ready for task breakdown when:

- Task catalog covers the current World Cup sync scopes, upcoming prediction, and provider-backed backfill.
- CLI list/describe/run works from one entry point.
- Legacy scripts delegate instead of duplicating core behavior.
- Request-triggered sync paths delegate without changing current API semantics.
- Run Result shape is stable and test-covered.
- Heavy job-system features remain absent.
