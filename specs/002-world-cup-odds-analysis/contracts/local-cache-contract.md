# Contract: Local Cache Files For World Cup Odds Analysis

## Scope

V1 uses local JSON files under `cache/`, matching the current SportsBoard cache style. Cache files are runtime artifacts and remain ignored by git.

## Odds Source Payload Cache

Purpose: Store fetched source payloads or normalized source event odds for a date so source requests are bounded.

**Suggested key shape**:

`wc_odds_source_{sourceKey}_{date}_{timezone}.json`

**Payload shape**:

```json
{
  "version": "wc_odds_source_v1",
  "sourceKey": "espn-scoreboard",
  "date": "2026-06-11",
  "timezone": "Asia/Shanghai",
  "createdAt": 1781160000.0,
  "fetchedAt": "2026-06-11T12:00:00Z",
  "ttl": 60,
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
  "providerKey": "draftkings",
  "providerName": "DraftKings",
  "marketType": "three_way_result",
  "snapshots": [
    {
      "capturedAt": "2026-06-11T12:00:00Z",
      "outcomes": [
        {
          "outcomeKey": "home",
          "americanOdds": -235,
          "decimalOdds": 1.4255,
          "rawImpliedProbability": 0.7015,
          "marginAdjustedProbability": 0.6605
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

## Freshness Policy

- Live match or kickoff within 6 hours: odds fresh for 60 seconds; stale after 180 seconds; usable stale cache for 15 minutes.
- Kickoff 6 to 48 hours away: odds fresh for 5 minutes; stale after 15 minutes; usable stale cache for 6 hours.
- Kickoff more than 48 hours away: odds fresh for 30 minutes; stale after 2 hours; usable stale cache for 24 hours.
- Ranking/profile cache: fresh for 24 hours during the tournament.
- Curated historical seed: versioned manually and not refreshed automatically unless a source-refresh task updates it.

## Normalization Requirements

- Do not persist betting links, betslip links, affiliate campaign fields, or tracking payloads in normalized cache files.
- Do not persist raw source blobs longer than necessary for diagnostics.
- Cache entries must include `version`, `sourceKey`, `fetchedAt`, and either `ttl` or a documented retention rule.
