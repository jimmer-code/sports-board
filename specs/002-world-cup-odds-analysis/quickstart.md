# Quickstart: Validate World Cup Odds Analysis Plan

This guide is for the future implementation phase. It documents how to validate the planned feature end to end without adding implementation code in this planning step.

## Prerequisites

- Python 3.11+
- Node.js/npm
- Network access for no-key schedule/odds source checks
- Optional `DEEPSEEK_API_KEY` for live AI analysis validation
- Optional `DEEPSEEK_MODEL`, default `deepseek-v4-pro`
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
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py wc_odds.py wc_profiles.py wc_match_analysis.py wc_ai_analysis.py
python3 -m unittest discover -s tests -p 'test_world_cup_ai_analysis.py'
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

Observed during implementation on 2026-06-11:

- `python3 -m py_compile ... wc_ai_analysis.py` passed.
- `python3 -m unittest discover -s tests -p 'test_world_cup_ai_analysis.py'` passed, covering prohibited phrase blocking, malformed provider JSON classification, empty required AI sections, non-default schedule lookup context, and endpoint schedule-context forwarding.
- `npm run build` passed.
- `fetch_schedule(start="2026-06-12", days=3, sports=["wc"])` returned World Cup events with normalized `odds`, `analysis`, `dataQuality`, and no `link`/`href` inside normalized odds.
- Flask smoke checks passed for `/health`, `/api/schedule?sports=wc&days=3&tz=Asia/Shanghai`, and the unconfigured AI endpoint.
- Browser desktop and 390px mobile checks showed the World Cup detail panel without horizontal overflow; frontend network traffic used only SportsBoard endpoints for AI analysis.

## AI Analysis Configuration Checks

Before setting a key, validate the unconfigured state after implementation:

```bash
unset DEEPSEEK_API_KEY
PORT=4311 python3 server.py
```

Then request AI analysis for a known World Cup match id:

```bash
curl -i -X POST http://localhost:4311/api/wc/matches/wc-760415/ai-analysis \
  -H 'Content-Type: application/json' \
  -d '{"scheduleContext":{"start":"2026-06-12","days":3,"tz":"Asia/Shanghai"}}'
```

Expected outcome:

- Response status is `503`.
- Response body uses `error.code = "not_configured"`.
- No API key appears in logs, response, frontend code, or browser network calls.

Also validate prompt boundary:

```bash
curl -i -X POST http://localhost:4311/api/wc/matches/wc-760415/ai-analysis \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"who should I bet on?"}'
```

Expected outcome:

- Response status is `400`.
- Response body uses `error.code = "invalid_request"`.
- Backend does not call DeepSeek.
- Optional `scheduleContext` is allowed only with whitelisted `start`, `days`, and `tz` fields. It keeps AI lookup aligned with non-default schedule windows without allowing arbitrary prompt text.

For live provider validation, set backend-only environment variables:

```bash
export DEEPSEEK_API_KEY='your_backend_only_key'
export DEEPSEEK_MODEL='deepseek-v4-pro'
PORT=4311 python3 server.py
```

Expected outcome:

- Frontend still calls only `/api/wc/matches/:id/ai-analysis`.
- Backend calls DeepSeek with model from `DEEPSEEK_MODEL`.
- Result includes summary, market view, history/strength view, supporting factors, risk factors, fan takeaway, and responsible-use text.
- Repeating the same request within the cache window returns `cacheStatus = "hit"` and does not create a duplicate provider call.
- If the match data is insufficient, response uses `data_insufficient` and does not invent facts.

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
- The AI Analysis button appears in World Cup match details after the deterministic odds/history/context sections.
- The AI Analysis button shows loading, disables duplicate clicks, handles not-configured/data-insufficient/provider-failure states, and displays cached results clearly.
- Knockout matches do not confuse `90-minute result` with `team to advance`.
- No screen contains betting CTA, bet links, guarantee language, or AI text such as "稳赢", "必胜", "sure win", or "recommended bet".

Implementation notes:

- The World Cup detail panel includes an expandable beginner glossary for odds,
  implied probability, bookmaker margin, 90-minute result, and movement.
- The AI button sends an empty JSON body to SportsBoard only; browser network
  traffic should never include `api.deepseek.com` or `DEEPSEEK_API_KEY`.

## Contract References

- API response contract: [contracts/api-schedule-world-cup-analysis.md](./contracts/api-schedule-world-cup-analysis.md)
- AI analysis endpoint contract: [contracts/api-wc-ai-analysis.md](./contracts/api-wc-ai-analysis.md)
- Local cache contract: [contracts/local-cache-contract.md](./contracts/local-cache-contract.md)
- UI contract: [contracts/ui-world-cup-analysis.md](./contracts/ui-world-cup-analysis.md)
- Data model: [data-model.md](./data-model.md)
