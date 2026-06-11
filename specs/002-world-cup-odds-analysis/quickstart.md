# Quickstart: Validate World Cup Odds Analysis Plan

This guide is for the future implementation phase. It documents how to validate the planned feature end to end without adding implementation code in this planning step.

## Prerequisites

- Python 3.11+
- Node.js/npm
- Network access for no-key schedule/odds source checks
- Current branch: `002-world-cup-odds-analysis`

## Source Probe

Confirm the no-key World Cup source still returns schedule events:

```bash
python3 - <<'PY'
import httpx

url = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard"
response = httpx.get(url, timeout=10, params={"dates": "20260611"})
response.raise_for_status()
data = response.json()
print("events", len(data.get("events", [])))
for event in data.get("events", [])[:2]:
    comp = (event.get("competitions") or [{}])[0]
    odds = comp.get("odds") or []
    print(event.get("id"), event.get("name"), "odds", bool(odds and odds[0]))
PY
```

Expected outcome:

- The command returns at least one event during World Cup dates.
- Odds may be present or absent depending on source availability.
- Absence of odds should be treated as a valid degraded state, not a hard failure.

## Backend Validation Scenarios

Run existing baseline checks:

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py
python3 - <<'PY'
import flask, httpx, bs4, lxml
print("imports ok")
PY
npm run build
```

After implementation, validate:

- `/health` returns `{"status":"ok"}`.
- `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai` returns World Cup events.
- World Cup events still render when odds are missing.
- World Cup events with complete odds include `odds.primaryMarket.outcomes` for home, draw, and away.
- Normalized responses contain no betting links or sportsbook deep links.
- Stale odds produce `dataQuality` warnings and avoid strong confidence.

## Probability Math Checks

Use a known sample such as:

- Home: `-235`
- Draw: `+340`
- Away: `+750`

Expected validation:

- Negative American odds convert to decimal as `1 + 100 / abs(odds)`.
- Positive American odds convert to decimal as `1 + odds / 100`.
- Raw implied probabilities are `1 / decimalOdds`.
- Margin-adjusted probabilities are raw probabilities divided by the market total.
- Margin-adjusted probabilities sum to approximately 1.0 for complete markets.

## Frontend Validation Scenarios

After implementation, run the app and inspect:

```bash
npm run build
PORT=4311 python3 server.py
```

Open:

- `http://localhost:4311/`
- `http://localhost:4311/api/schedule?sports=wc&days=3&tz=Asia/Shanghai`

Expected UI states:

- A World Cup match with odds shows market probability, favorite/balanced label, movement when available, and responsible-use text.
- A World Cup match without odds shows a clear unavailable state and still shows schedule/team context.
- Stale odds show a stale badge before the analysis summary.
- Knockout matches do not confuse `90-minute result` with `team to advance`.
- No screen contains betting CTA, bet links, or guarantee language.

## Contract References

- API response contract: [contracts/api-schedule-world-cup-analysis.md](./contracts/api-schedule-world-cup-analysis.md)
- Local cache contract: [contracts/local-cache-contract.md](./contracts/local-cache-contract.md)
- UI contract: [contracts/ui-world-cup-analysis.md](./contracts/ui-world-cup-analysis.md)
- Data model: [data-model.md](./data-model.md)
