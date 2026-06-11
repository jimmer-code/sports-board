# Contract: /api/schedule World Cup Analysis Extension

## Endpoint

`GET /api/schedule`

The existing schedule endpoint remains the only runtime endpoint required for v1. The response is extended additively for `wc` events. Existing clients that ignore unknown fields should continue to work.

AI analysis is not generated as part of the default schedule response. It is requested on demand through [api-wc-ai-analysis.md](./api-wc-ai-analysis.md) after the user opens a World Cup match detail page.

## Request Parameters

Existing parameters remain unchanged:

- `start`: Optional `YYYY-MM-DD` local slate start date.
- `days`: Integer from 1 to 7.
- `tz`: Timezone string, default `Asia/Shanghai`.
- `sports`: Comma-separated sport keys. Include `wc` to receive World Cup events.

No API key or user credential is required for v1 odds analysis.

## Response Additions

Each `events[]` item with `sport = "wc"` may include:

```json
{
  "id": "wc-760415",
  "sport": "wc",
  "status": "upcoming",
  "startTime": "2026-06-12T03:00:00+08:00",
  "odds": {
    "primaryMarket": {
      "snapshotId": "3123e130b7a70c61",
      "eventId": "wc-760415",
      "providerName": "DraftKings",
      "sourceKey": "espn-scoreboard",
      "marketType": "three_way_result",
      "marketLabel": "90-minute result",
      "capturedAt": "2026-06-11T12:00:00Z",
      "freshness": {
        "state": "fresh",
        "ageSeconds": 42,
        "freshForSeconds": 60,
        "staleAfterSeconds": 180
      },
      "overround": 0.062,
      "outcomes": [
        {
          "outcomeKey": "home",
          "label": "Mexico win",
          "americanOdds": -235,
          "decimalOdds": 1.4255,
          "rawImpliedProbability": 0.7015,
          "marginAdjustedProbability": 0.6605,
          "movement": {
            "baseline": "source_open",
            "deltaProbabilityPoints": 4.8,
            "direction": "toward",
            "favoriteChanged": false,
            "label": "Market moved toward Mexico since open"
          }
        },
        {
          "outcomeKey": "draw",
          "label": "Draw",
          "americanOdds": 340,
          "decimalOdds": 4.4,
          "rawImpliedProbability": 0.2273,
          "marginAdjustedProbability": 0.2139
        },
        {
          "outcomeKey": "away",
          "label": "South Africa win",
          "americanOdds": 750,
          "decimalOdds": 8.5,
          "rawImpliedProbability": 0.1176,
          "marginAdjustedProbability": 0.1107
        }
      ]
    },
    "beginnerHelp": [
      {
        "term": "American odds",
        "summary": "A minus number means the market favorite; a plus number means the payout is larger because the outcome is less expected."
      }
    ],
    "favoriteOutcomeKey": "home",
    "favoriteLabel": "Mexico",
    "drawRiskLabel": "Draw is a real but secondary outcome",
    "confidence": "moderate",
    "marketSummary": "The market currently favors Mexico, but the draw still matters in a 90-minute soccer market."
  },
  "teamContext": [
    {
      "side": "home",
      "teamId": "MEX",
      "rankLabel": "Higher current FIFA ranking",
      "formLabel": "Recent form available",
      "historyLabel": "World Cup regular",
      "limitations": [],
      "profile": {
        "displayName": "Mexico",
        "fifaRank": 11,
        "worldCupHistory": {}
      }
    }
  ],
  "analysis": {
    "headline": "Market favors Mexico, with draw risk still visible",
    "confidence": "moderate",
    "marketProbabilityText": "After margin adjustment, Mexico is the market favorite.",
    "contextText": "Ranking and tournament history support the favorite signal, but history is context, not a guarantee.",
    "supportingReasons": [],
    "cautionReasons": [],
    "responsibleUseText": "Odds are market signals for context, not betting advice.",
    "noGuaranteeText": "Football outcomes are uncertain; market probabilities are not promises."
  },
  "aiAnalysisAvailable": true,
  "dataQuality": [
    {
      "code": "source_limited",
      "severity": "info",
      "message": "Odds are available from one observed provider.",
      "source": "espn-scoreboard"
    }
  ]
}
```

## Required Behavior

- If odds are unavailable, the `odds` field may be omitted or present with `freshness.state = "unavailable"`.
- If odds are stale, the stale state must be visible in `odds.primaryMarket.freshness` and repeated in `dataQuality`.
- If a three-way market is incomplete, `marginAdjustedProbability` must be omitted for all outcomes in that market.
- Betting links, affiliate links, betslip links, and tracking payloads must not appear in this response.
- Analysis text must not include betting advice or guarantee language.
- `aiAnalysisAvailable` may be true for World Cup events with enough normalized detail data to attempt backend AI analysis; it does not imply that DeepSeek is configured.

## Source Metadata

The top-level `sources` object may be extended with a World Cup odds entry:

```json
{
  "sources": {
    "wc": {
      "source": "espn-api",
      "status": "ok",
      "fetchedAt": "2026-06-11T12:00:00Z"
    },
    "wcOdds": {
      "source": "espn-scoreboard",
      "status": "ok",
      "fetchedAt": "2026-06-11T12:00:00Z",
      "message": "odds available for 2 of 2 World Cup events"
    }
  }
}
```

## Error and Degradation Rules

- Failure to fetch odds must not fail the entire schedule response if schedule events are available.
- Failure to fetch profiles/rankings must not fail odds display.
- If all World Cup schedule sources fail, preserve the existing `/api/schedule` error behavior.
- If analysis cannot be generated safely, return schedule and odds with a `dataQuality` warning rather than a speculative summary.
- AI analysis failures must not affect `/api/schedule`; they are isolated to the dedicated AI endpoint.
