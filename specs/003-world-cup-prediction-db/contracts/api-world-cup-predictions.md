# Contract: World Cup Prediction APIs

## Scope

Prediction APIs expose source-constrained AI score judgements for World Cup matches. The deterministic model baseline remains auditable context and fallback; AI may choose the final primary score and possible upset score only from backend-assembled model, bookmaker, team, Polymarket, and warning signals. AI must not invent facts or alter deterministic probabilities.

## GET `/api/world-cup/matches/{matchId}/prediction`

Returns the current prediction result if available, generating deterministic baseline output and source-constrained AI judgement when input versions require it.

### Response 200: Ready

```json
{
  "data": {
    "matchId": "wc_match_001",
    "status": "ready",
    "aiStatus": "ready",
    "modelVersion": "wc_score_v1",
    "inputVersionHash": "sha256:abc123",
    "primaryScore": {
      "homeGoals": 1,
      "awayGoals": 0,
      "source": "ai_judgement",
      "confidenceLabel": "moderate"
    },
    "upsetScore": {
      "homeGoals": 1,
      "awayGoals": 2,
      "source": "ai_judgement",
      "confidenceLabel": "watch_only"
    },
    "reasoning": [
      "Baseline expected goals lean home by 0.34.",
      "Bookmaker no-vig prior is mixed rather than decisive.",
      "Polymarket match signal is low liquidity, so it is treated as secondary."
    ],
    "baselineModel": {
      "expectedGoals": {
        "home": 1.42,
        "away": 1.08
      },
      "primaryScoreline": {
        "homeGoals": 1,
        "awayGoals": 0,
        "probability": 0.109
      },
      "alternativeScorelines": [
        {
          "homeGoals": 1,
          "awayGoals": 1,
          "probability": 0.118,
          "label": "draw alternative"
        },
        {
          "homeGoals": 2,
          "awayGoals": 1,
          "probability": 0.083,
          "label": "home win alternative"
        }
      ]
    },
    "winDrawLoss": {
      "home": 0.43,
      "draw": 0.29,
      "away": 0.28
    },
    "totalGoalsLean": {
      "line": 2.5,
      "lean": "under",
      "probability": 0.54
    },
    "bookmakerView": {
      "agreement": "mixed",
      "disagreementLevel": "medium",
      "summary": "Model and bookmaker prior are close."
    },
    "polymarketView": {
      "status": "separate_signal_available",
      "mappedMarkets": 1,
      "lowConfidenceCandidates": 2,
      "summary": "Prediction-market liquidity is limited and is not treated as bookmaker odds."
    },
    "upsetWatch": {
      "status": "model_supported",
      "candidate": "away_win",
      "modelProbability": 0.28,
      "whyItMatters": [
        "Away win remains a material model alternative.",
        "Bookmaker prior and team-strength rating disagree."
      ],
      "aiNarrativeAllowed": true
    },
    "impact": {
      "injury": [
        "No current source-backed injury adjustment available."
      ],
      "lineup": [
        "Projected lineup unavailable."
      ],
      "tactics": [
        "No source-backed tactical adjustment applied."
      ]
    },
    "riskNotes": [
      "Confirmed lineups are unavailable.",
      "Prediction-market signal is secondary because mapping confidence is below the auto-merge threshold."
    ],
    "warnings": [
      {
        "code": "lineup_unavailable",
        "severity": "info",
        "message": "Confirmed lineups are not available yet."
      }
    ],
    "sources": []
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "educationalUseOnly": true
  }
}
```

### Response 200: Data Insufficient

```json
{
  "data": {
    "matchId": "wc_match_001",
    "status": "data_insufficient",
    "aiStatus": "not_requested",
    "primaryScore": null,
    "upsetScore": null,
    "reasons": [
      {
        "code": "market_prior_missing",
        "message": "No fresh bookmaker market prior is available."
      },
      {
        "code": "team_mapping_low_confidence",
        "message": "A team mapping is below the automatic prediction threshold."
      }
    ],
    "sources": []
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "educationalUseOnly": true
  }
}
```

### Validation Rules

- `data_insufficient` must not include a picked scoreline.
- A ready response must reference a model version and input version hash.
- A ready response must include AI primary/upset score fields, baseline model expected goals, W/D/L probabilities, and top scoreline alternatives.
- Probability values are model outputs, not guarantee language.
- `upsetWatch` must be derived from model alternatives, market disagreement, or source-backed scenario inputs.
- AI may choose an upset score only from backend-provided score candidates and concrete market/team signals.
- AI must cite concrete backend-provided signals and cannot invent injuries, lineups, tactics, odds, Polymarket markets, or probabilities.
- If AI is not configured, unavailable, or unsafe, `aiStatus` must reflect the reason and `primaryScore.source` must indicate deterministic baseline fallback.
- The response must not include bet links, wager instructions, affiliate links, or provider secrets.

## POST `/api/world-cup/matches/{matchId}/prediction/refresh`

Invalidates and recalculates a prediction if source input versions changed or `force=true`.

### Request

```json
{
  "force": false,
  "includeAiJudgement": true
}
```

### Response 202

```json
{
  "data": {
    "matchId": "wc_match_001",
    "status": "refresh_started",
    "predictionRunId": "pred_run_123"
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

### Response 409

Returned when a prediction refresh for the same match/input version is already running.

## GET `/api/world-cup/matches/{matchId}/prediction/explanation`

Returns the AI reasoning/explanation for an existing prediction result, if configured and safe.

### Response 200

```json
{
  "data": {
    "matchId": "wc_match_001",
    "predictionId": "prediction_123",
    "status": "ready",
    "cached": true,
      "explanation": {
        "summary": "AI keeps the primary judgement at 1-0 because the baseline home edge is small but consistent with the bookmaker prior.",
        "upsetWatch": "The 1-2 away-upset score is watch-only because the model keeps away win material and the market signals are mixed.",
        "modelInputs": [
          "No-vig market prior",
          "Team-strength rating gap",
        "Total-goals estimate"
      ],
      "limitations": [
        "Confirmed lineups are unavailable."
      ]
    },
    "safetyStatus": "passed",
    "sources": []
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "educationalUseOnly": true
  }
}
```

### Response 200: Not Configured Or Unsafe

```json
{
  "data": {
    "matchId": "wc_match_001",
    "status": "not_configured",
    "explanation": null,
    "message": "AI explanation is unavailable."
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

### Validation Rules

- AI request inputs are assembled by the backend from stored model data.
- The frontend cannot submit arbitrary prompt text.
- AI judgement cannot alter deterministic probabilities, source facts, or model warnings.
- AI explanation can emphasize upset scenarios only when those scenarios are present in backend-provided prediction context or source-backed market/team signals.
- Unsafe wording is rejected and replaced by an unavailable/failure state.
- Provider credentials remain backend-only.
