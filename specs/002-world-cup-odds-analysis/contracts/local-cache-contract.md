# Contract: Local Cache Files For World Cup Odds Analysis

## Scope

World Cup odds analysis uses local JSON files under `cache/`, matching the current SportsBoard cache style. Cache files are runtime artifacts and remain ignored by git. Curated team-profile seed and coverage manifests live under `data/wc/` and are tracked.

## Odds Source Payload Cache

Purpose: Store fetched source payloads or normalized source event odds for a date so source requests are bounded.

**Suggested key shape**:

`wc_odds_source_{sourceKey}_{date-or-window}_{timezone-or-region}.json`

**Payload shape**:

```json
{
  "version": "wc_odds_source_v1",
  "sourceKey": "the-odds-api",
  "date": "2026-06-11",
  "timezone": "Asia/Shanghai",
  "sportKey": "soccer_fifa_world_cup",
  "regions": "us,eu",
  "markets": "h2h,spreads,totals",
  "createdAt": 1781160000.0,
  "fetchedAt": "2026-06-11T12:00:00Z",
  "ttl": 60,
  "quota": {
    "remaining": "490",
    "used": "10",
    "last": "3"
  },
  "data": {
    "events": []
  },
  "warnings": []
}
```

## Odds Snapshot Cache

Purpose: Preserve local movement baselines for event/provider/market/outcome comparisons.

**Suggested key shape**:

`wc_odds_snapshot_{eventId}_{providerKey}_{marketType}.json`

**Payload shape**:

```json
{
  "version": "wc_odds_snapshot_v1",
  "eventId": "wc-760415",
  "providerKey": "consensus",
  "providerName": "Consensus (4 bookmakers)",
  "sourceKey": "the-odds-api",
  "marketType": "three_way_result",
  "marketKey": "h2h",
  "snapshots": [
    {
      "capturedAt": "2026-06-11T12:00:00Z",
      "outcomes": [
        {
          "outcomeKey": "home",
          "americanOdds": -235,
          "decimalOdds": 1.4255,
          "rawImpliedProbability": 0.7015,
          "marginAdjustedProbability": 0.6605,
          "medianNoVigProbability": 0.6605,
          "meanNoVigProbability": 0.6572,
          "noVigProbabilityRange": 0.082
        }
      ],
      "overround": 0.062
    }
  ]
}
```

**Retention**:

- Keep at most 48 hours after event final for match-level snapshots.
- Keep at most 200 snapshots per event/provider/market.
- If a snapshot file is corrupt, ignore it and rebuild from the current source payload.

## Market Consensus Cache

Purpose: Preserve local movement baselines and diagnostics for cross-bookmaker market consensus.

**Suggested key shape**:

`wc_odds_consensus_{eventId}_{sourceKey}_{marketKey}.json`

**Payload shape**:

```json
{
  "version": "wc_odds_consensus_v1",
  "eventId": "wc-760415",
  "sourceKey": "the-odds-api",
  "marketKey": "h2h",
  "updatedAt": "2026-06-11T12:00:00Z",
  "snapshots": [
    {
      "capturedAt": "2026-06-11T12:00:00Z",
      "bookmakerCount": 4,
      "favoriteOutcomeKey": "home",
      "favoriteAgreement": 0.75,
      "outcomes": [
        {
          "outcomeKey": "home",
          "medianNoVigProbability": 0.6605,
          "meanNoVigProbability": 0.6572,
          "minNoVigProbability": 0.61,
          "maxNoVigProbability": 0.692
        }
      ],
      "disagreement": {
        "level": "medium",
        "maxProbabilityRange": 0.082
      }
    }
  ]
}
```

## Team Profile Cache

Purpose: Cache ranking/profile/history context separately from odds.

**Suggested key shape**:

`wc_profile_{teamId}.json`

**Payload shape**:

```json
{
  "version": "wc_profile_v1",
  "teamId": "MEX",
  "createdAt": 1781160000.0,
  "fetchedAt": "2026-06-11T12:00:00Z",
  "ttl": 86400,
  "data": {
    "displayName": "Mexico",
    "fifaRank": 11,
    "fifaPoints": 1650.0,
    "worldCupHistory": {
      "appearances": 18,
      "bestFinish": "Quarter-finals",
      "confidence": "medium"
    }
  },
  "sources": [
    "fifa-ranking",
    "curated-world-cup-history"
  ]
}
```

## Team Profile Coverage Manifest

Purpose: Track all expected or qualified World Cup participants and make missing profile facts explicit.

**Tracked file**:

`data/wc/team_profile_coverage.json`

**Payload shape**:

```json
{
  "version": "wc_team_profile_coverage_v1",
  "updatedAt": "2026-06-12T00:00:00+08:00",
  "expectedTeamCount": 48,
  "coverageFields": [
    "fifaRank",
    "recentForm",
    "worldCupHistory",
    "corePlayers",
    "injuries",
    "styleTags"
  ],
  "teams": [
    {
      "teamId": "MEX",
      "displayName": "Mexico",
      "qualifiedStatus": "qualified",
      "rankingStatus": "fresh",
      "recentFormStatus": "partial",
      "historyStatus": "complete",
      "corePlayersStatus": "partial",
      "injuryStatus": "planned",
      "styleStatus": "partial",
      "missingFields": ["injuries"],
      "lastReviewedAt": "2026-06-12T00:00:00+08:00"
    }
  ]
}
```

## Freshness Policy

- Live match or kickoff within 6 hours: odds fresh for 60 seconds; stale after 180 seconds; usable stale cache for 15 minutes.
- Kickoff 6 to 48 hours away: odds fresh for 5 minutes; stale after 15 minutes; usable stale cache for 6 hours.
- Kickoff more than 48 hours away: odds fresh for 30 minutes; stale after 2 hours; usable stale cache for 24 hours.
- Ranking/profile cache: fresh for 24 hours during the tournament.
- Injury/availability notes: stale after 12 hours during active match days unless the source says otherwise.
- Curated historical seed: versioned manually and not refreshed automatically unless a source-refresh task updates it.

## AI Analysis Cache

Purpose: Avoid repeated DeepSeek calls for the same match when the underlying match data has not changed.

**Suggested key shape**:

`wc_ai_analysis_{matchId}_{dataVersionHash}_{model}.json`

**Payload shape**:

```json
{
  "version": "wc_ai_analysis_v1",
  "matchId": "wc-760415",
  "dataVersionHash": "b42bb6c7f8f7",
  "provider": "deepseek",
  "model": "deepseek-chat",
  "promptSchemaVersion": "wc_ai_prompt_v1",
  "createdAt": 1781160600.0,
  "expiresAt": "2026-06-11T12:40:00Z",
  "ttl": 1800,
  "result": {
    "summary": "The market leans toward Mexico, but the draw still matters.",
    "marketView": "The adjusted market probabilities make Mexico the favorite.",
    "historyAndStrengthView": "Ranking and tournament context support the favorite signal.",
    "supportingFactors": [],
    "riskFactors": [],
    "fanTakeaway": "Favored, not a promise.",
    "dataLimitations": [],
    "responsibleUseText": "This is context, not betting advice."
  }
}
```

**Retention**:

- Default TTL is 30 minutes.
- Cache expires immediately when `dataVersionHash` changes.
- Cache expires no later than 48 hours after event final.
- Cache must not store `DEEPSEEK_API_KEY`, raw provider error bodies, or hidden prompt internals beyond safe diagnostics.

## Normalization Requirements

- Do not persist betting links, betslip links, affiliate campaign fields, or tracking payloads in normalized cache files.
- Do not persist `ODDS_API_KEY`, `ODDS_API_KEYS`, `DEEPSEEK_API_KEY`, or provider URLs with credential query strings.
- Do not persist raw source blobs longer than necessary for diagnostics.
- Cache entries must include `version`, `sourceKey`, `fetchedAt`, and either `ttl` or a documented retention rule.
- AI cache entries must include `provider`, `model`, `promptSchemaVersion`, and `dataVersionHash`.
