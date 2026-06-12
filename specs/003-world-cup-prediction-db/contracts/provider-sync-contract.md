# Contract: Provider Sync, Source Metadata, And Audit

## Scope

Defines how World Cup provider sync jobs fetch real provider data, normalize it, store source metadata, and record audit history. This contract applies to FIFA, ESPN, configured bookmaker odds providers, Polymarket Gamma, Polymarket CLOB, rankings, injuries, lineups, tactics, and AI explanation providers.

## Provider Sync Rules

- Local SportsBoard runs use real provider responses only.
- If a provider is unavailable, unconfigured, quota-limited, or unauthorized, sync records the real status and the UI shows unavailable/error state.
- Reusable World Cup sample payloads must not be stored under repository data, cache, or docs paths.
- Synthetic payloads are allowed only inside test code or temporary test databases.
- Provider keys and secret request headers are backend-only and never persisted in normalized records, audit rows, frontend state, or docs.
- Sync writes normalized records and `SourceRecord` metadata in the same transaction when possible.
- Scheduled provider sync is allowed for the first implementation as a daily backend job plus manual/forced refresh, but only for compliant provider APIs or explicitly reviewed public sources.
- Scraping from sources whose terms, robots policy, or rate limits prohibit automated access is out of scope; do not add anti-detection, credential sharing, or page-bypass behavior.

## Sync Input

```json
{
  "provider": "polymarket_gamma",
  "scope": "polymarket_events",
  "force": false,
  "requestedAt": "2026-06-12T00:00:00Z"
}
```

## SyncRun Output

```json
{
  "id": "sync_123",
  "provider": "polymarket_gamma",
  "scope": "polymarket_events",
  "status": "success",
  "startedAt": "2026-06-12T00:00:00Z",
  "finishedAt": "2026-06-12T00:00:04Z",
  "recordsSeen": 25,
  "recordsInserted": 4,
  "recordsUpdated": 8,
  "recordsDeleted": 0,
  "recordsUnchanged": 13,
  "errorCode": null,
  "errorMessage": null,
  "quotaRemaining": null,
  "quotaResetAt": null,
  "rateLimitPolicy": "Gamma /events documented public limit",
  "requestCount": 3,
  "payloadHashes": ["sha256:abc123"]
}
```

## SourceRecord Contract

Every provider-backed normalized record references this source shape:

```json
{
  "provider": "polymarket_gamma",
  "source": "Polymarket Gamma API",
  "sourceUrl": "https://gamma-api.polymarket.com/events",
  "retrievalMethod": "official_api",
  "syncCadence": "minutes",
  "fetchedAt": "2026-06-12T00:00:00Z",
  "sourceUpdatedAt": "2026-06-12T00:00:00Z",
  "expiresAt": "2026-06-12T00:05:00Z",
  "freshness": "fresh",
  "confidence": "high",
  "rawPayloadHash": "sha256:abc123",
  "syncRunId": "sync_123"
}
```

## Provider-Specific Notes

### FIFA

- Preferred for official teams, groups, schedule, and tournament pages.
- Use source URL and fetched time for every team/schedule update.
- If pages are unavailable or client-rendered, record provider failure/unavailable rather than injecting local static team data.

### ESPN

- May continue to support existing schedule event IDs, live status, score, and current SportsBoard schedule behavior.
- If ESPN conflicts with FIFA official schedule/team metadata, record a data-quality warning.

### Bookmaker Odds Provider

- Use backend-only credentials.
- Store quota headers and rate-limit headers when available.
- Strip bet links, betslip fields, tracking fields, and credential-bearing URLs before normalization.
- Normalize provider markets into `BookmakerOddsSnapshot` rows with `SourceRecord` metadata in the same transaction.
- Derive `BookmakerMarketPrior` rows only from complete, comparable bookmaker odds snapshots.
- Expose bookmaker odds in match detail APIs separately from Polymarket signals.
- Record source metadata tests for odds payload hash, freshness, expiry, quota/rate-limit metadata, and sanitized provider errors.

Expected normalized bookmaker odds shape:

```json
{
  "matchId": "wc_match_001",
  "provider": "odds_api",
  "bookmakerKey": "bookmaker_a",
  "bookmakerName": "Bookmaker A",
  "marketType": "three_way_result",
  "marketKey": "h2h",
  "outcomes": [
    {
      "key": "home",
      "label": "Team A",
      "priceAmerican": 140,
      "rawImpliedProbability": 0.4167,
      "noVigProbability": 0.40
    }
  ],
  "sourceRecord": {
    "freshness": "fresh",
    "confidence": "high",
    "rawPayloadHash": "sha256:abc123"
  }
}
```

### Polymarket Gamma

- Use official public endpoints for discovery.
- Store events and binary markets separately.
- Store slug, condition ID, token IDs, question, outcomes, outcome prices, liquidity, volume, active/closed state, end date, and update times when available.

### Polymarket CLOB

- Use public token endpoints for orderbook, price, midpoint, spread, and price history.
- Store token-level snapshots and price-history summary.
- Treat closed/inactive/illiquid markets as limited or historical signals.

### Injury, Lineup, And Tactical Providers

- Store only sourced facts.
- If unavailable, write coverage status as `unknown`, `unavailable`, or `stale`.
- Do not promote projected lineups to confirmed lineups.
- Preferred provider class: documented football data APIs with coverage for World Cup teams, squads, injuries/missing players, lineups, formations, and match statistics, such as Sportmonks, API-Football/API-SPORTS, Sportradar, or a reviewed World Cup-specific API.
- Each configured provider must record coverage capability per domain: `injuries`, `suspensions`, `projected_lineups`, `confirmed_lineups`, `formations`, `tactical_tags`, `xg`, and `match_stats`.
- Daily sync may populate availability and tactical state, but confirmed-lineup freshness must show when a daily cadence is too stale for match-time confidence.
- If a public webpage source is proposed, implementation must first document source URL, terms/robots review, allowed cadence, rate limit, and fallback behavior in this feature's research or implementation notes.

### AI Provider

- Used only for explanation cache.
- Store model identifier, safety status, and source metadata.
- Do not store provider secrets or allow frontend prompts.

## Freshness Defaults

Implementation may refine these windows, but initial planning defaults are:

- Live match status: minutes.
- Bookmaker odds and CLOB prices: minutes.
- Polymarket event metadata: hours, unless market closes sooner.
- Rankings and historical profiles: days to weeks.
- Injuries and projected lineups: daily by default in the first implementation; shorter freshness windows may be used when provider terms and quota support it.
- Confirmed lineups: minutes and match-specific; daily jobs should mark them unavailable/stale unless the provider confirms current match lineups.
- Tactical profiles: days unless match-specific.
- AI explanations: expire when prediction input hash changes.

## Failure Handling

Provider failures produce:

- `SyncRun.status=failed` or `rate_limited`.
- A sanitized error code/message.
- No replacement with local sample data.
- UI data-health warning.
- Existing fresh records may remain visible until expiry; stale records must be labeled.
