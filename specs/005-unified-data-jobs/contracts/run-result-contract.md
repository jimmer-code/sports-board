# Contract: Run Result

Run Result is the shared return structure for registry calls, CLI JSON output, server delegation tests, and legacy script wrappers. It is not persisted by this feature.

## Top-Level Shape

```json
{
  "taskKey": "sync:polymarket_events",
  "status": "success",
  "trigger": "cli",
  "startedAt": "2026-06-15T10:00:00+00:00",
  "finishedAt": "2026-06-15T10:00:03+00:00",
  "durationMs": 3120,
  "summary": {
    "seen": 4,
    "inserted": 1,
    "updated": 2,
    "unchanged": 1
  },
  "related": {
    "syncRunId": "sync_..."
  },
  "skipReason": null,
  "error": null
}
```

## Status Values

- `success`: The delegated task completed and any downstream success/partial-success state was represented without an unrecoverable error.
- `failed`: The request was invalid, provider access failed, prediction generation failed, or an unexpected exception occurred.
- `skipped`: The task did not run because it was fresh, already in progress, had no eligible candidates, exceeded a cap, or targeted unsupported inactive behavior.
- `running`: The delegated existing sync path reported an already-running sync and no force option was used.
- `dry_run`: The task previewed candidates/options and did not write data or call costly/limited provider paths.

## Error Shape

```json
{
  "code": "provider_error",
  "message": "World Cup provider returned no data for the requested window.",
  "retryable": true
}
```

Error codes SHOULD be stable enough for tests and operators. Initial codes SHOULD include:

- `invalid_task`
- `invalid_option`
- `unsupported_operation`
- `provider_error`
- `provider_unavailable`
- `data_unavailable`
- `prediction_failed`
- `already_running`
- `unexpected_error`

## Summary Shape

Summary is task-specific but SHOULD prefer compact counts and identifiers:

- Sync: `scope`, `seen`, `inserted`, `updated`, `unchanged`, `requestCount`
- Upcoming prediction: `candidates`, `selected`, `skipped`, `succeeded`, `failed`, `dryRun`
- Backfill: `candidates`, `backfilled`, `unavailable`, `skipped`, `dryRun`
- Request schedule response: `seen`, `inserted`, `updated`, `unchanged`
- Polymarket refresh request: existing freshness or scheduled/skipped information from the delegated helper

## Related Shape

Related identifiers refer to existing durable state only:

```json
{
  "syncRunId": "sync_...",
  "matchIds": ["wc-760425"],
  "archiveIds": ["archive_..."]
}
```

This feature MUST NOT create or reference a new job history table.

## Redaction And Safety

- Credential values MUST NOT appear in `summary`, `related`, `error`, or raw downstream data.
- If raw downstream results are included for debugging/tests, they MUST be scrubbed before returning.
- Fixture paths and reusable sample payload references MUST NOT be surfaced as success paths.
- API-Football must appear only in retired/unsupported messages, never as an active provider or task.

## Mapping Existing Sync Results

Existing `sync_world_cup_scope()` results map as follows:

- `alreadyRunning: true` maps to `status: running` or `status: skipped` with `error.code: already_running`, depending on caller compatibility needs.
- `status: failed` maps to `status: failed` and preserves downstream error code/message/retryability.
- `status: success` maps to `status: success` and includes `syncRunId` under `related`.
- Provider empty or unavailable states remain visible in `summary` or `error` and are not replaced by fallback sample data.
