<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at specs/002-world-cup-odds-analysis/plan.md
<!-- SPECKIT END -->

## Local Data Policy

- Local SportsBoard runs must use real provider data only. Do not use, add, or restore demo/sample/fixture data for World Cup odds, AI analysis, schedule responses, or UI validation.
- Do not set `ODDS_API_FIXTURE_PATH` in local runs, docs, scripts, or environment examples. If The Odds API credentials are unavailable or quota-limited, show the real provider error/fallback state instead of substituting sample data.
- Test-only synthetic payloads may live inside test code, but reusable local JSON fixtures or demo cache files must not be committed or kept under `data/`, `cache/`, or project docs.
