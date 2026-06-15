# Contract: Registry And CLI

The registry and CLI provide one lightweight local entry point for World Cup data work. The implementation should support both importable runner functions and command-line usage, without adding a daemon, queue, worker, scheduler, or persistent job table.

## Registered Task Catalog

The registry MUST expose a list of task metadata records with these fields:

```json
{
  "key": "predict:upcoming",
  "title": "Generate Upcoming Predictions",
  "category": "predict",
  "description": "Generate score predictions for eligible upcoming World Cup matches.",
  "providerAccess": false,
  "supportsDryRun": true,
  "acceptedOptions": [
    {"name": "window_start_min", "type": "integer", "default": 30},
    {"name": "window_end_min", "type": "integer", "default": 360},
    {"name": "max_per_run", "type": "integer", "default": 8}
  ],
  "safetyNotes": [
    "Delegates to the existing prediction pipeline.",
    "Does not change prediction math or AI fallback behavior."
  ]
}
```

## Required Initial Task Keys

The initial registry MUST include:

- `sync:teams`
- `sync:schedule`
- `sync:bookmaker_odds`
- `sync:polymarket_events`
- `sync:polymarket_prices`
- `sync:rankings`
- `sync:injuries`
- `sync:lineups`
- `sync:tactics`
- `sync:public_squads`
- `sync:fotmob_public`
- `sync:all_safe`
- `request:record_schedule_response`
- `request:refresh_polymarket_events`
- `predict:upcoming`
- `predict:backfill`

The registry MUST NOT include active API-Football task keys, fixture-backed task keys, or aliases that make retired paths look supported.

## Importable Runner Contract

The shared module MUST expose importable functions equivalent to:

```text
list_tasks() -> list[TaskMetadata]
describe_task(task_key) -> TaskMetadata | error
run_task(task_key, *, trigger, options=None, payload=None) -> RunResult
```

The exact internal names may vary during implementation, but tests and wrappers must be able to exercise these three capabilities.

## CLI Commands

The CLI SHOULD be available through the same module used by the registry, for example:

```bash
python3 -m wc_jobs list
python3 -m wc_jobs describe predict:upcoming
python3 -m wc_jobs run sync:polymarket_events --force
python3 -m wc_jobs run predict:upcoming --dry-run --window-end-min 1440
python3 -m wc_jobs run predict:backfill --match-id wc-760425
```

The final command spelling can be adjusted during implementation, but it MUST support list, describe, and run operations from one local entry point.

## CLI Output

- Human-readable output is acceptable by default.
- A machine-readable JSON mode SHOULD be available for AI agents and tests.
- CLI failures MUST return a non-zero exit status for invalid task keys, invalid options, provider failures, and unexpected exceptions.
- Skipped and dry-run outcomes SHOULD return zero exit status unless the skip indicates invalid input.

## Option Mapping

Sync tasks MUST support:

- `force`
- `timezone_name` where the underlying sync scope already supports it

Upcoming prediction MUST support:

- `dry_run`
- `window_start_min`
- `window_end_min`
- `max_per_run`
- existing database path override where the legacy script already supports it

Backfill MUST support:

- `dry_run`
- optional `match_id`
- existing database path override where the legacy script already supports it

## Safety Contract

- CLI and registry docs MUST NOT instruct operators to set `ODDS_API_FIXTURE_PATH`.
- CLI and registry docs MUST NOT point to reusable provider fixture files.
- CLI and registry docs MUST NOT expose API-Football as an active provider path.
- CLI output MUST redact credential values.
