# Quickstart: World Cup Prediction Database and Score Forecasting

This guide is for validating the future implementation of this feature. It does not add implementation code and does not rely on reusable local World Cup sample data.

## Prerequisites

- Python 3.11+
- Node.js/npm for frontend build
- Existing SportsBoard dependencies installed
- Real provider access configured only in backend environment where required
- No provider key should be required or exposed in frontend code

## 1. Initialize And Inspect Database

Expected implementation behavior:

```bash
python3 - <<'PY'
from wc_database import initialize_database, get_connection
initialize_database()
with get_connection() as conn:
    rows = conn.execute("select version, applied_at from schema_migrations").fetchall()
    print(rows)
PY
```

Expected outcome:

- Database file is created in the configured untracked local app path.
- `schema_migrations` includes the applied World Cup migration chain, beginning with `001_foundation.sql`.
- No World Cup durable provider data JSON is created by initialization.

## 2. Validate Provider Status Without Fake Data

```bash
python3 -m py_compile server.py sports_sources.py wc_database.py wc_sync.py wc_team_profiles.py wc_bookmaker_odds.py wc_polymarket.py wc_predictions.py wc_ai_analysis.py wc_match_analysis.py
```

Then run the backend and inspect:

```bash
curl -s "http://127.0.0.1:5001/api/world-cup/status" | python3 -m json.tool
```

Expected outcome:

- If providers are configured and available, status shows real sync/freshness data.
- If credentials or quota are unavailable, status shows real unavailable/error/rate-limited state.
- The response does not substitute local sample World Cup data.

## 3. Sync Real World Cup Sources

Example scopes once implemented:

```bash
curl -s -X POST "http://127.0.0.1:5001/api/world-cup/sync" \
  -H "Content-Type: application/json" \
  -d '{"scope":"teams","force":false}' | python3 -m json.tool

curl -s -X POST "http://127.0.0.1:5001/api/world-cup/sync" \
  -H "Content-Type: application/json" \
  -d '{"scope":"schedule","force":false}' | python3 -m json.tool

curl -s -X POST "http://127.0.0.1:5001/api/world-cup/sync" \
  -H "Content-Type: application/json" \
  -d '{"scope":"bookmaker_odds","force":false}' | python3 -m json.tool

curl -s -X POST "http://127.0.0.1:5001/api/world-cup/sync" \
  -H "Content-Type: application/json" \
  -d '{"scope":"lineups","force":false}' | python3 -m json.tool
```

Expected outcome:

- Sync writes `SyncRun` audit rows.
- Provider failures are visible and sanitized.
- Source metadata is attached to normalized records.
- Bookmaker odds, when real provider data is available, are stored in the database and exposed separately from Polymarket signals.
- Injury, lineup, and tactical sync uses compliant provider APIs or explicitly reviewed public sources; daily sync may return unavailable/stale states when match-time data is not current.
- No provider credentials appear in API responses.

## 4. Validate Team Coverage

```bash
curl -s "http://127.0.0.1:5001/api/world-cup/teams" | python3 -m json.tool
```

Expected outcome:

- 48 World Cup team profile shells are reported when official provider data is available.
- Each team has identity, provider IDs when available, group/schedule relationship, and field-level coverage status.
- Missing injuries, lineups, or tactics appear as unknown/unavailable/stale instead of generated text.

## 5. Validate Match Detail Contract

```bash
curl -s "http://127.0.0.1:5001/api/world-cup/matches" | python3 -m json.tool
curl -s "http://127.0.0.1:5001/api/world-cup/matches/{matchId}" | python3 -m json.tool
```

Expected outcome:

- Match detail includes data health, bookmaker odds, availability, lineups, tactics, model inputs, AI comprehensive score judgement, deterministic baseline view, possible upset score, Polymarket signal status, and sources.
- P2 Polymarket signals appear under a separate prediction-market label after the official API integration is implemented and enabled.
- Every unavailable/stale source is labeled before model interpretation.
- Local database read p95 for team list, match list, match detail, and cached prediction endpoints is under 100ms for the 48-team/104-match data set.

## 6. Validate Prediction Safety

```bash
curl -s "http://127.0.0.1:5001/api/world-cup/matches/{matchId}/prediction" | python3 -m json.tool
```

Expected outcome:

- If sufficient data exists, response includes `aiStatus`, AI `primaryScore`, possible `upsetScore`, deterministic `baselineModel`, W/D/L probabilities, total-goals lean, bookmaker view, Polymarket view/status, impact notes, risk notes, warnings, model version, and input hash.
- AI judgement, when enabled, must cite backend-provided model, bookmaker, team, Polymarket, or warning signals; it must not invent injuries, lineups, tactics, odds, Polymarket facts, or probabilities.
- If AI is not configured or unsafe, response labels the AI status and falls back to the deterministic baseline.
- If data is insufficient, response status is `data_insufficient` and primary/upset score fields are null.
- No response includes betting calls to action, wager instructions, affiliate links, or guarantee language.

## 7. Validate P2 Polymarket Separation

Expected UI/API checks after the P2 integration is implemented and enabled:

- Polymarket appears under a prediction-market signal label in match detail and prediction responses.
- Binary Yes/No markets are not displayed as bookmaker three-way odds.
- Exact-score category appears only for real exact-score markets.
- Low-confidence mapping candidates remain unmerged.
- The prediction response reports Polymarket availability/mapping status even when no mapped match market exists.

## 8. Validate Frontend

```bash
npm run build
```

When UI implementation exists, open the local SportsBoard app and inspect desktop and mobile widths.

Expected outcome:

- Existing World Cup detail panel contains new sections.
- The first dashboard/list flow remains compatible with `/api/schedule`; match detail enrichment comes from `/api/world-cup/*`.
- Text wraps without overlap.
- `src/` and `public/` fallback behavior match while both are present.
- Browser network calls go only to SportsBoard backend routes for provider-backed data.

## 9. Run Tests

Expected future test commands:

```bash
python3 -m pytest tests/test_wc_database.py tests/test_wc_sync.py tests/test_wc_bookmaker_odds.py tests/test_wc_polymarket.py tests/test_wc_predictions.py tests/test_world_cup_api_contracts.py
npm run build
```

Test-only synthetic payloads may be inline inside tests and should use temporary databases. They must not create reusable World Cup provider data files in repository data, cache, or docs paths.
