<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan
at specs/003-world-cup-prediction-db/plan.md
<!-- SPECKIT END -->

## Local Data Policy

- Local SportsBoard runs must use real provider data only. Do not use, add, or restore demo/sample/fixture data for World Cup odds, AI analysis, schedule responses, or UI validation.
- Do not set `ODDS_API_FIXTURE_PATH` in local runs, docs, scripts, or environment examples. If The Odds API credentials are unavailable or quota-limited, show the real provider error/fallback state instead of substituting sample data.
- Test-only synthetic payloads may live inside test code, but reusable local JSON fixtures or demo cache files must not be committed or kept under `data/`, `cache/`, or project docs.

## Retired Dependencies

- **API-Football is retired** (commit `d7629ef`). `wc_apifootball.py` is deleted, the `/api/world-cup/matches/<id>/apifootball` endpoint returns 404, and the per-player technical-stats UI is gone. `squadReference` (from public squad pages) is the replacement for pre-match squad data. Do **not** reintroduce API-Football code, env vars, or UI sections. See `docs/score-prediction-archive.md` for the full picture.

## Secrets and Production Deploy

API credentials and the production deploy pipeline are documented in [`specs/004-secrets-and-deploy/`](specs/004-secrets-and-deploy/):

- [`spec.md`](specs/004-secrets-and-deploy/spec.md) — operator scenarios: add / rotate / cold-recover / inspect.
- [`plan.md`](specs/004-secrets-and-deploy/plan.md) — technical layout: which files live where, why two repos, why bash 3.2.
- [`quickstart.md`](specs/004-secrets-and-deploy/quickstart.md) — copy-paste cookbook for the everyday flows.
- [`contracts/secrets-pipeline.md`](specs/004-secrets-and-deploy/contracts/secrets-pipeline.md) — the binding contract: naming, lifecycle, forbidden locations.

Never hand-edit `/opt/sports-board/.env` on the production VM. Never commit a credential value to this repo. The source of truth is `ops-hub/secrets/secrets.age`.
