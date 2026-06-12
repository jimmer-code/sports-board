# Contract: World Cup Database APIs

## Scope

Database-driven read APIs for World Cup teams, matches, source health, and sync status. These endpoints are consumed by the existing SportsBoard frontend and must not expose provider credentials.

## Common Response Conventions

All responses use JSON and include source/freshness metadata for provider-backed records.

```json
{
  "data": {},
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "databaseReady": true,
    "warnings": []
  }
}
```

Error responses:

```json
{
  "error": {
    "code": "provider_unavailable",
    "message": "World Cup provider unavailable",
    "retryable": true
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

Provider secrets, provider request headers, and credential-bearing URLs must never appear in responses.

## GET `/api/world-cup/status`

Returns database readiness, migration version, sync freshness rollup, and provider health.

### Response 200

```json
{
  "data": {
    "database": {
      "ready": true,
      "schemaVersion": "007_indexes",
      "pathLabel": "local"
    },
    "coverage": {
      "teamsExpected": 48,
      "teamsPresent": 48,
      "matchesPresent": 104,
      "profilesComplete": 0,
      "profilesPartial": 48
    },
    "providers": [
      {
        "provider": "fifa",
        "scope": "teams",
        "status": "success",
        "freshness": "fresh",
        "fetchedAt": "2026-06-12T00:00:00Z",
        "expiresAt": "2026-06-13T00:00:00Z",
        "lastError": null
      }
    ],
    "lastSyncRuns": []
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "warnings": []
  }
}
```

### Required States

- `database.ready=false` when initialization failed.
- `providers[].status=not_configured`, `rate_limited`, `failed`, or `unavailable` when real providers cannot be used.
- No fallback sample data state is allowed.

## POST `/api/world-cup/sync`

Triggers a backend sync for a permitted provider scope.

### Request

```json
{
  "scope": "teams",
  "force": false
}
```

Allowed scopes: `teams`, `schedule`, `bookmaker_odds`, `polymarket_events`, `polymarket_prices`, `rankings`, `injuries`, `lineups`, `tactics`, `all_safe`.

The frontend cannot submit provider keys, raw provider URLs, or arbitrary provider payloads.

### Response 202

```json
{
  "data": {
    "syncRunId": "sync_123",
    "status": "running",
    "scope": "teams"
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

### Response 409

Returned when the same provider/scope sync is already running.

## GET `/api/world-cup/sync/runs`

Lists sync audit records.

### Query Parameters

- `provider`: Optional provider key.
- `scope`: Optional sync scope.
- `limit`: Optional integer, default 20, max 100.

### Response 200

```json
{
  "data": {
    "runs": [
      {
        "id": "sync_123",
        "provider": "fifa",
        "scope": "teams",
        "status": "success",
        "startedAt": "2026-06-12T00:00:00Z",
        "finishedAt": "2026-06-12T00:00:04Z",
        "recordsSeen": 25,
        "recordsInserted": 4,
        "recordsUpdated": 8,
        "recordsUnchanged": 13,
        "recordsDeleted": 0,
        "errorCode": null,
        "errorMessage": null,
        "quota": {
          "remaining": null,
          "resetAt": null
        },
        "rateLimit": {
          "policy": "provider documented public limit",
          "requestCount": 3
        }
      }
    ]
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

## GET `/api/world-cup/teams`

Returns the 48-team coverage list and profile status.

### Response 200

```json
{
  "data": {
    "teams": [
      {
        "id": "team_arg",
        "displayName": "Argentina",
        "shortName": "Argentina",
        "countryCode": "ARG",
        "aliases": ["Argentina"],
        "groupName": "Group C",
        "providerIds": {
          "fifa": "optional",
          "espn": "optional"
        },
        "coverage": {
          "identity": "fresh",
          "strength": "partial",
          "availability": "unknown",
          "lineup": "unavailable",
          "tactics": "partial"
        },
        "sources": [
          {
            "source": "FIFA",
            "sourceUrl": "https://www.fifa.com/en/tournaments/mens/worldcup/canadamexicousa2026/teams",
            "fetchedAt": "2026-06-12T00:00:00Z",
            "expiresAt": "2026-06-13T00:00:00Z",
            "freshness": "fresh",
            "confidence": "high"
          }
        ]
      }
    ]
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "expectedTeamCount": 48
  }
}
```

## GET `/api/world-cup/teams/{teamId}`

Returns a full team profile with strength, availability, lineup, and tactics.

### Response Requirements

- Missing injuries/lineups/tactics use `status=unknown`, `unavailable`, or `stale`.
- No unsourced player availability statement is allowed.
- Source metadata is attached at section level.

## GET `/api/world-cup/matches`

Returns database-backed matches.

### Query Parameters

- `from`: Optional ISO date.
- `to`: Optional ISO date.
- `teamId`: Optional team id.
- `stage`: Optional stage.
- `includeSignals`: Optional boolean, default false.

### Response 200

```json
{
  "data": {
    "matches": [
      {
        "id": "wc_match_001",
        "stage": "group",
        "groupName": "Group A",
        "startTime": "2026-06-12T00:00:00Z",
        "status": "scheduled",
        "homeTeam": {
          "id": "team_a",
          "displayName": "Team A"
        },
        "awayTeam": {
          "id": "team_b",
          "displayName": "Team B"
        },
        "dataHealth": {
          "freshness": "fresh",
          "warnings": []
        },
        "bookmakerOddsSummary": {
          "status": "available",
          "freshness": "fresh",
          "bookmakerCount": 6,
          "primaryMarket": "three_way_result"
        },
        "polymarketSignalSummary": {
          "status": "available",
          "mappedMarketCount": 2,
          "lowConfidenceCandidateCount": 1
        },
        "sources": []
      }
    ]
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z"
  }
}
```

## GET `/api/world-cup/matches/{matchId}`

Returns match detail data for the existing detail panel.

### Response 200

```json
{
  "data": {
    "match": {
      "id": "wc_match_001",
      "stage": "group",
      "groupName": "Group A",
      "startTime": "2026-06-12T00:00:00Z",
      "status": "scheduled",
      "homeTeam": {
        "id": "team_a",
        "displayName": "Team A"
      },
      "awayTeam": {
        "id": "team_b",
        "displayName": "Team B"
      }
    },
    "dataHealth": {
      "freshness": "partial",
      "warnings": [
        {
          "code": "lineups_unavailable",
          "severity": "info",
          "message": "Confirmed lineups are not available yet."
        }
      ]
    },
    "bookmakerOdds": {
      "status": "available",
      "markets": [
        {
          "marketType": "three_way_result",
          "bookmakerCount": 6,
          "outcomes": [
            {
              "key": "home",
              "label": "Team A",
              "noVigProbability": 0.43
            },
            {
              "key": "draw",
              "label": "Draw",
              "noVigProbability": 0.29
            },
            {
              "key": "away",
              "label": "Team B",
              "noVigProbability": 0.28
            }
          ],
          "freshness": "fresh",
          "sources": []
        }
      ]
    },
    "polymarketSignals": {
      "status": "available",
      "markets": []
    },
    "availability": {
      "home": {
        "status": "unknown",
        "reports": []
      },
      "away": {
        "status": "unknown",
        "reports": []
      }
    },
    "lineups": {
      "home": {
        "projected": null,
        "confirmed": null,
        "status": "unavailable"
      },
      "away": {
        "projected": null,
        "confirmed": null,
        "status": "unavailable"
      }
    },
    "tactics": {
      "home": {
        "status": "unknown",
        "tags": []
      },
      "away": {
        "status": "unknown",
        "tags": []
      }
    },
    "modelInputs": {
      "status": "limited",
      "inputVersionHash": "sha256:abc123",
      "bookmakerPrior": "available",
      "polymarketSignal": "separate_signal_available",
      "warnings": []
    },
    "predictionSummary": {
      "status": "limited",
      "predictionId": "prediction_123"
    },
    "sources": []
  },
  "meta": {
    "generatedAt": "2026-06-12T00:00:00Z",
    "databaseReadMs": 42
  }
}
```

### Required Sections

- `dataHealth`
- `teams`
- `schedule`
- `bookmakerOdds`
- `polymarketSignals`
- `availability`
- `lineups`
- `tactics`
- `modelInputs`
- `predictionSummary`
- `sources`

Each section must be allowed to return an unavailable or stale state.

### Performance Requirement

For the local 48-team/104-match data set, cached database reads for `/api/world-cup/matches`, `/api/world-cup/matches/{matchId}`, `/api/world-cup/teams`, and cached prediction detail should have p95 under 100ms on a local development machine, excluding explicit provider sync calls.
