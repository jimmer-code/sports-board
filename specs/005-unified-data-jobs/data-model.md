# Data Model: Unified World Cup Data Jobs

This feature introduces runtime command/runner entities only. It does not add database tables, migrations, durable job state, or a new database selection mechanism.

## Registered Task

Represents one discoverable World Cup data operation.

**Fields**:

- `key`: Stable task identifier, such as `sync:schedule`, `sync:polymarket_events`, `predict:upcoming`, or `predict:backfill`.
- `title`: Short human-readable name.
- `description`: Plain-language explanation of what the task does.
- `category`: One of `sync`, `predict`, `backfill`, or `request`.
- `provider_access`: `true` when the task may call external real providers; `false` when it only reads local durable state or adapts an already-fetched response.
- `accepted_options`: Supported option names, types, defaults, and whether they are required.
- `supports_dry_run`: Whether the task can safely preview candidates without writing or calling paid/limited providers.
- `safety_notes`: Constraints such as real-provider-only behavior, retired source exclusions, and credential redaction expectations.
- `handler`: Internal callable that performs the task by delegating to existing behavior.

**Validation Rules**:

- `key` must be unique.
- Active task keys must not reference API-Football or reusable fixture behavior.
- Sync task keys must map to currently allowed World Cup sync scopes or explicitly request-compatible helpers.
- Prediction task keys must delegate to existing prediction behavior.
- Backfill task keys must state how insufficient real provider data is reported.

## Run Request

Represents one local invocation of a registered task.

**Fields**:

- `task_key`: Registered task key.
- `trigger`: Invocation source, such as `cli`, `legacy_script`, `request`, `test`, or `manual`.
- `options`: Task-specific options such as `force`, `dry_run`, `timezone_name`, `window_start_min`, `window_end_min`, `max_per_run`, `match_id`, or database path override where legacy scripts already support it.
- `payload`: Optional in-process data for request-compatible tasks, such as an already-fetched schedule response.
- `started_at`: Timestamp captured by the shared runner.

**Validation Rules**:

- Unknown `task_key` values fail before calling provider or prediction code.
- Unsupported options fail with a structured invalid request result.
- `dry_run` is accepted only for tasks that declare support for it.
- Request payloads are allowed only for request-compatible tasks.

## Run Result

Represents the compact result returned to CLI callers, server wrappers, and tests.

**Fields**:

- `taskKey`: Registered task key.
- `status`: `success`, `failed`, `skipped`, `running`, or `dry_run`.
- `trigger`: Invocation source from the run request.
- `startedAt`: Runner start timestamp.
- `finishedAt`: Runner finish timestamp when available.
- `durationMs`: Elapsed milliseconds when available.
- `summary`: Compact task-specific counts and labels.
- `related`: Optional links to existing durable state, such as `syncRunId`, `archiveIds`, `matchIds`, or prediction result identifiers.
- `skipReason`: Present when `status` is `skipped`.
- `error`: Present when `status` is `failed`.
- `raw`: Optional downstream result for debugging and tests, scrubbed of secrets.

**Validation Rules**:

- Credential values must never appear in any field.
- Provider unavailable states must remain visible as unavailable/error/skipped results and must not be converted into successful fixture-backed results.
- `related` may reference existing `sync_runs` or archives, but this feature does not create separate job history.

## Provider State

Represents provider availability as reported by existing provider paths.

**Fields**:

- `provider`: Existing provider identifier from the delegated path.
- `status`: Existing status such as available, unavailable, failed, empty, skipped, or quota-limited.
- `message`: Human-readable explanation.
- `retryable`: Whether rerunning may help.
- `sourceRunId`: Existing `sync_runs` identifier when available.

**Validation Rules**:

- Provider state is passed through or summarized from existing provider behavior.
- Missing credentials, quota limits, and provider empty responses must be reported honestly.
- API-Football must not appear as an active provider state for new tasks.

## Legacy Adapter

Represents an old entry point that delegates to the shared runner.

**Fields**:

- `legacy_path`: Existing script or request path.
- `task_key`: Registered task key it delegates to.
- `argument_mapping`: Mapping from legacy arguments or request payload to run request options.
- `compatibility_behavior`: Output, exit-code, and response-shape compatibility expectations.
- `unsupported_behavior`: Message or failure behavior for legacy modes that are no longer active.

**Validation Rules**:

- Legacy adapters must preserve existing supported operator arguments where feasible.
- Unsupported or retired behavior must fail clearly rather than silently falling back.
- Adapters must not introduce new fixture, sample, API-Football, or credential-leaking paths.

## State Transitions

Run Result status is derived during a single invocation:

```text
requested
  -> dry_run      (preview completed without writes/provider side effects)
  -> success      (delegated task completed successfully)
  -> skipped      (fresh, already running, no candidates, over cap, or unsupported inactive path)
  -> running      (delegated existing sync reports already running)
  -> failed       (invalid request, provider failure, prediction failure, or unexpected exception)
```

The transition is not persisted by this feature. Existing downstream state, such as `sync_runs` and prediction archives, remains the durable source of truth.
