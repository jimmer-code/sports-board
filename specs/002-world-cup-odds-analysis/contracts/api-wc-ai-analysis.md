# Contract: World Cup AI Analysis Endpoint

## Endpoint

`POST /api/wc/matches/:id/ai-analysis`

The frontend uses this SportsBoard backend endpoint to request AI analysis for one World Cup match. The frontend never calls DeepSeek directly and never sends arbitrary prompt text.

## Backend Configuration

Required:

- `DEEPSEEK_API_KEY`: DeepSeek API key, backend only.

Optional:

- `DEEPSEEK_MODEL`: Model id. Default: `deepseek-v4-pro`.
- `DEEPSEEK_BASE_URL`: Default: `https://api.deepseek.com`.
- `DEEPSEEK_AI_CACHE_TTL_SECONDS`: Default: `1800`.
- `DEEPSEEK_TIMEOUT_SECONDS`: Default: `20`.
- `DEEPSEEK_THINKING`: `enabled` or `disabled`. Default: `disabled`.
- `DEEPSEEK_REASONING_EFFORT`: `high` or `max` when thinking mode is enabled. Default: `high`.

## Request

Path parameters:

- `id`: SportsBoard World Cup match id, for example `wc-760415`.

Body:

```json
{}
```

No user prompt is accepted in v1. The backend reconstructs the current match context from trusted schedule/detail data and cache state.

## Success Response: 200

```json
{
  "matchId": "wc-760415",
  "status": "ok",
  "provider": "deepseek",
  "model": "deepseek-v4-pro",
  "generatedAt": "2026-06-11T12:10:00Z",
  "cacheStatus": "miss",
  "dataVersionHash": "b42bb6c7f8f7",
  "analysis": {
    "summary": "The market leans toward Mexico, but the draw still matters.",
    "marketView": "The adjusted market probabilities make Mexico the favorite, while South Africa is the underdog and the draw remains a meaningful third outcome.",
    "historyAndStrengthView": "Ranking and World Cup experience support Mexico's stronger baseline, but historical data should be treated as context rather than a promise.",
    "supportingFactors": [
      "Mexico has the stronger current market signal.",
      "The ranking and tournament-context signals point in the same direction."
    ],
    "riskFactors": [
      "Only one odds provider is available.",
      "A 90-minute soccer market includes the draw, so the favorite does not need to lose for the market read to be wrong."
    ],
    "fanTakeaway": "For a casual viewer, this looks like a match where Mexico is expected to have more control, but the safest way to read it is 'favored, not guaranteed'.",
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
- Current odds and margin-adjusted probabilities.
- Odds movement and freshness.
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
- The response must be short enough for the match detail panel.
- The response must not contain betting calls to action, guarantee language, stake sizing, or "sure win" phrasing.
- If data is missing, stale, or contradictory, the response must mention limitations.
- Backend should return safe errors instead of showing malformed or unsafe provider output.
