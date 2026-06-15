# Contract: Request-Triggered Delegation

This contract describes how existing server/request paths move toward the shared runner without adding an admin UI or changing public API semantics.

## Existing World Cup Sync Endpoint

`POST /api/world-cup/sync` remains the public operator endpoint for World Cup sync.

Current request body compatibility must be preserved:

```json
{
  "scope": "polymarket_events",
  "force": true
}
```

Delegation behavior:

- The endpoint maps `scope` to `sync:<scope>`.
- The endpoint calls the shared runner with `trigger: "request"`.
- Existing HTTP response status behavior remains compatible:
  - invalid scope remains a client error
  - already-running sync remains conflict-like behavior
  - provider failure remains upstream/provider error behavior
  - accepted/successful sync retains current response envelope
- The endpoint must not expose a generic job admin/status surface.

## Existing Schedule Endpoint Side Effects

`GET /api/schedule` currently persists World Cup schedule response data and may refresh Polymarket events after a successful schedule fetch.

Delegation behavior:

- Schedule response persistence maps to `request:record_schedule_response`.
- The task receives the already-fetched schedule response as an in-process payload and must not refetch the provider just to persist it.
- Polymarket event refresh maps to `request:refresh_polymarket_events` and preserves the existing freshness-gated/background behavior already provided by the current helper.
- If delegation fails, the schedule response should preserve current warning behavior rather than replacing the whole schedule response with a job error.

## Match Detail And Prediction Endpoints

The existing match detail and prediction endpoints are not part of this feature's primary migration unless they already trigger World Cup data refreshes.

Rules:

- `wc_predictions.py` score math and AI judgement behavior must stay unchanged.
- Match-day data refresh helpers may later delegate to registered request tasks, but this plan does not require a new endpoint or UI section.
- Streaming prediction behavior should not be routed through a batch task unless a later plan explicitly covers streaming compatibility.

## No New Admin Surface

This feature MUST NOT add:

- `/api/jobs/status`
- job run history endpoints
- admin dashboard sections
- retry endpoints
- queue inspection endpoints

If status is needed during validation or operation, use existing `sync_runs`, prediction result/archive data, and logs.

## Error Compatibility

Request-triggered delegation must keep current user-facing behavior:

- Missing credentials or quota exhaustion remains a provider unavailable/error state.
- Empty provider responses remain visible and honest.
- Unsupported retired paths return clear unsupported/retired messages.
- Credential values are never included in HTTP response JSON.
