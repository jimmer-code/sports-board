# Contract: World Cup AI Analysis Endpoint

## Endpoint

`POST /api/wc/matches/:id/ai-analysis`

The frontend uses this SportsBoard backend endpoint to request AI analysis for one World Cup match. The frontend never calls DeepSeek directly and never sends arbitrary prompt text.

## Backend Configuration

Required:

- `DEEPSEEK_API_KEY`: DeepSeek API key, backend only.

Optional:

- `DEEPSEEK_MODEL`: Model id. Default: `deepseek-chat`.
- `DEEPSEEK_BASE_URL`: Default: `https://api.deepseek.com`.
- `DEEPSEEK_AI_CACHE_TTL_SECONDS`: Default: `1800`.
- `DEEPSEEK_TIMEOUT_SECONDS`: Default: `30`.
- `DEEPSEEK_THINKING`: `enabled` or `disabled`. Default: `disabled`.
- `DEEPSEEK_REASONING_EFFORT`: `high` or `max` when thinking mode is enabled. Default: `high`.

## Request

Path parameters:

- `id`: SportsBoard World Cup match id, for example `wc-760415`.

Body:

```json
{
  "scheduleContext": {
    "start": "2026-06-12",
    "days": 3,
    "tz": "Asia/Shanghai"
  }
}
```

The body may also be `{}` when no schedule context is available. `scheduleContext` is optional but recommended because it keeps the AI lookup aligned with the schedule window currently shown in the UI.

Accepted `scheduleContext` fields:

- `start`: optional `YYYY-MM-DD` schedule start date.
- `days`: optional integer from `1` to `7`.
- `tz`: optional IANA timezone, for example `Asia/Shanghai`.

No user prompt is accepted in v1. The backend reconstructs the current match context from trusted schedule/detail data and cache state. Any body keys other than `scheduleContext` are rejected.

## Success Response: 200

```json
{
  "matchId": "wc-760415",
  "status": "ok",
  "provider": "deepseek",
  "model": "deepseek-chat",
  "generatedAt": "2026-06-11T12:10:00Z",
  "cacheStatus": "miss",
  "dataVersionHash": "b42bb6c7f8f7",
  "analysis": {
    "summary": "The market leans toward Mexico, but the draw still matters.",
    "marketView": "The median no-vig consensus from four books makes Mexico the favorite, but one book is materially less aggressive and totals markets are not fully aligned.",
    "historyAndStrengthView": "Ranking and World Cup experience support Mexico's stronger baseline, but this is secondary to the current market signal.",
    "supportingFactors": [
      "Most bookmakers agree Mexico is the favorite in the 90-minute market.",
      "The median no-vig probability and ranking context point in the same direction."
    ],
    "riskFactors": [
      "Bookmaker prices are not identical, so the consensus is useful but not perfectly clean.",
      "A 90-minute soccer market includes the draw, and totals/spread markets describe different questions."
    ],
    "fanTakeaway": "For a casual viewer, this looks like a match where Mexico is expected to have more control, but the safest way to read it is 'favored, not a promise'.",
    "dataLimitations": [
      "Odds are from one observed provider."
    ],
    "responsibleUseText": "This is a plain-language explanation of market and match context, not betting advice."
  }
}
```

## Cached Response: 200

Same shape as success response, with:

```json
{
  "cacheStatus": "hit"
}
```

## In-Progress Response: 202

Used when the same match/data-version request is already running and the backend does not join the existing request.

```json
{
  "matchId": "wc-760415",
  "status": "in_progress",
  "error": {
    "code": "in_progress",
    "message": "AI analysis is already running for this match.",
    "retryable": true
  }
}
```

## Error Responses

### Invalid Request: 400

Used when the browser or another caller sends a custom prompt, hidden
instructions, unsupported schedule-context fields, or invalid `start/days/tz`.
V1 accepts only `{}` or a whitelisted `scheduleContext` because the backend
reconstructs trusted match context.

```json
{
  "matchId": "wc-760415",
  "status": "invalid_request",
  "error": {
    "code": "invalid_request",
    "message": "AI analysis does not accept frontend prompts or custom instructions.",
    "retryable": false
  }
}
```

### Match Not Found: 404

```json
{
  "matchId": "wc-missing",
  "status": "not_found",
  "error": {
    "code": "not_found",
    "message": "World Cup match was not found.",
    "retryable": false
  }
}
```

### API Key Not Configured: 503

```json
{
  "matchId": "wc-760415",
  "status": "not_configured",
  "error": {
    "code": "not_configured",
    "message": "AI analysis is not configured on this SportsBoard instance.",
    "retryable": false
  }
}
```

### Data Insufficient: 422

```json
{
  "matchId": "wc-760415",
  "status": "data_insufficient",
  "error": {
    "code": "data_insufficient",
    "message": "There is not enough match context to generate a useful AI analysis yet.",
    "retryable": true
  },
  "dataLimitations": [
    "No current odds are available.",
    "Team ranking context is missing."
  ]
}
```

### Provider Failure: 502

```json
{
  "matchId": "wc-760415",
  "status": "failed",
  "error": {
    "code": "provider_error",
    "message": "AI analysis could not be generated right now. Please try again later.",
    "retryable": true
  }
}
```

### Rate Limited: 429

```json
{
  "matchId": "wc-760415",
  "status": "rate_limited",
  "error": {
    "code": "rate_limited",
    "message": "AI analysis is temporarily rate limited. Please try again later.",
    "retryable": true
  }
}
```

### Unsafe Or Invalid Output: 502

```json
{
  "matchId": "wc-760415",
  "status": "failed",
  "error": {
    "code": "unsafe_output",
    "message": "AI analysis was not shown because it did not meet SportsBoard's safety rules.",
    "retryable": true
  }
}
```

## Prompt Boundary

Backend prompt inputs:

- Match teams, kickoff, stage, status, venue.
- Current odds, bookmaker count, market count, consensus mean/median no-vig probabilities, probability ranges, and source disagreement labels.
- Odds movement and freshness.
- Secondary market context such as handicap/spread, total goals, draw-no-bet, or both-teams-to-score when available.
- Team ranking, recent form, World Cup history, and head-to-head context when available.
- Existing deterministic analysis summary and data-quality notices.
- Explicit instructions to be plain-language, non-professional, non-betting, and honest about missing data.

Inputs not allowed:

- User-provided free-form prompt.
- Frontend-provided hidden instructions.
- API keys.
- Sportsbook links or betslip links.

## Output Validation Rules

- All required analysis sections must exist.
- Required text sections must be non-empty after whitespace cleanup.
- `supportingFactors` and `riskFactors` must each include at least one non-empty item.
- The response must be short enough for the match detail panel.
- The response must not contain betting calls to action, guarantee language, stake sizing, or phrases such as "sure win", "must win", "recommended bet", "投注", "押注", or "稳胆".
- If data is missing, stale, or contradictory, the response must mention limitations.
- The market/odds interpretation should discuss consensus and disagreement directly instead of restating one bookmaker's raw odds.
- Backend should return safe errors instead of showing malformed or unsafe provider output.
