# Research: World Cup Prediction Database and Score Forecasting

**Date checked**: 2026-06-12

## Sources Checked

- Polymarket Documentation index: https://docs.polymarket.com/
- Polymarket market data overview: https://docs.polymarket.com/market-data/overview
- Polymarket fetching markets: https://docs.polymarket.com/market-data/fetching-markets
- Polymarket markets/events concept: https://docs.polymarket.com/concepts/markets-events
- Polymarket orderbook, price, midpoint, spread, and price history API pages: https://docs.polymarket.com/api-reference/market-data/get-order-book, https://docs.polymarket.com/api-reference/market-data/get-market-price, https://docs.polymarket.com/api-reference/data/get-midpoint-price, https://docs.polymarket.com/api-reference/market-data/get-spread, https://docs.polymarket.com/api-reference/markets/get-prices-history
- Polymarket rate limits: https://docs.polymarket.com/api-reference/rate-limits
- FIFA World Cup 2026 teams: https://www.fifa.com/en/tournaments/mens/worldcup/canadamexicousa2026/teams
- FIFA World Cup 2026 scores/fixtures: https://www.fifa.com/en/tournaments/mens/worldcup/canadamexicousa2026/scores-fixtures
- FIFA/Coca-Cola men's ranking: https://inside.fifa.com/fifa-world-ranking/men
- Dixon and Coles, "Modelling association football scores and inefficiencies in the football betting market": https://research.lancaster-university.uk/en/publications/modelling-association-football-scores-and-inefficiencies-in-the-f/
- Hudl StatsBomb xG explanation: https://www.hudl.com/blog/expected-goals-xg-explained
- Karlis and Ntzoufras bivariate Poisson reference: https://rss.onlinelibrary.wiley.com/doi/abs/10.1111/1467-9884.00366
- scikit-learn probability calibration guide: https://scikit-learn.org/stable/modules/calibration.html
- Sportmonks lineups and formations guide: https://docs.sportmonks.com/v3/tutorials-and-guides/tutorials/lineups-and-formations
- Sportmonks World Cup API page: https://www.sportmonks.com/football-api/world-cup-api/
- Sportmonks rate-limit guide: https://docs.sportmonks.com/v3/api/rate-limit
- API-Football / API-SPORTS World Cup 2026 guide: https://www.api-football.com/news/post/fifa-world-cup-2026-guide-to-using-data-with-api-sports
- API-Football terms: https://www.api-football.com/terms
- Sportradar soccer rosters, lineups, transfers, and missing players guide: https://developer.sportradar.com/soccer/docs/soccer-ig-rosters-lineups-transfers
- BALLDONTLIE FIFA World Cup API: https://fifa.balldontlie.io/
- FotMob FAQ / terms notice: https://www.fotmob.com/faq
- Sofascore terms and conditions: https://www.sofascore.com/terms-and-conditions
- Sports-Reference bot traffic guidance: https://www.sports-reference.com/bot-traffic.html

## Decision: Use SQLite For Local World Cup Persistence

**Decision**: Use SQLite through Python stdlib `sqlite3` for World Cup module state, with an application-local untracked database path and SQL migrations tracked in source.

**Rationale**: SportsBoard is a local single-user Flask app. SQLite is embedded, durable, easy to inspect, requires no separate service, supports transactions and indexes, and is sufficient for 48 teams, 104 matches, odds snapshots, Polymarket markets, sync audit history, and cached model results. A migration table can record applied migrations and make first-run initialization deterministic.

**Alternatives considered**:

- Keep JSON caches: rejected for this feature because durable World Cup state needs relational joins, sync audit, freshness queries, and source traceability.
- DuckDB: useful for analytics, but a heavier mental model for transactional app state and migrations.
- PostgreSQL: stronger for multi-user deployments, but unnecessary for a local single-user dashboard and adds operational setup.
- SQLAlchemy: useful if schema complexity grows, but the current app can start with a small explicit data-access layer and stdlib dependencies.

## Decision: Migration And Initialization Mechanism

**Decision**: Add `wc_database.py` with `get_connection()`, `initialize_database()`, `apply_migrations()`, transaction helpers, and `schema_migrations` metadata. Store SQL migrations under `migrations/world_cup/`.

**Rationale**: This keeps database setup automatic on first run and auditable in tests. Migrations should be idempotent at the migration level, not by silently ignoring arbitrary schema errors. Use transactions for each migration and rollback on failure.

**Alternatives considered**:

- Creating schema directly in Python strings: rejected because SQL migration files are easier to review and test.
- Running migrations only from a CLI command: rejected because local first use should work without manual setup.

## Decision: Source Metadata And Sync Audit Are First-Class Tables

**Decision**: Each provider-backed table stores or links to source metadata: `source`, `source_url`, `fetched_at`, `expires_at`, `freshness`, `confidence`, and `raw_payload_hash`. Every sync run writes a `sync_runs` row with provider, scope, status, error, records changed, duration, quota metadata, rate-limit metadata, and payload hashes.

**Rationale**: Data health is a core user-facing feature. Source traceability also prevents the model from treating stale or unavailable injuries, lineups, tactics, and market data as current facts.

**Alternatives considered**:

- Store source metadata only in logs: rejected because API and UI need queryable source status.
- Store one global freshness state per provider: rejected because teams, lineups, odds, and markets age at different speeds.

## Decision: Real Provider Data Only For Local Runs

**Decision**: Local World Cup runs must fetch real providers or show provider errors/unavailable states. Synthetic payloads are allowed only inside tests. No reusable World Cup sample payloads should be stored in `data/`, `cache/`, or docs.

**Rationale**: This follows the repository Local Data Policy and keeps UI validation honest. The database may store normalized records derived from real provider calls. Tests can create temporary in-memory databases and inline synthetic payloads.

**Alternatives considered**:

- Keep demo data for visual states: rejected because it can mask provider failures and violates the local data policy.

## Decision: First User-Visible Release Scope

**Decision**: The first user-visible release is not a database-only MVP. It should complete the database foundation, sync/status, match/team APIs, bookmaker odds, team coverage, compliant availability/lineup/tactical status, model-driven score prediction, AI analyst explanation, and existing detail-panel UI. Polymarket remains P2 and does not block this first release.

**Rationale**: A database-only release would satisfy architecture but not the product goal of professional score forecasting. A full first release still stays manageable if Polymarket is kept separate and later, and if advanced calibrated models remain extension points.

**Alternatives considered**:

- Database foundation only: rejected as too invisible for the product direction.
- Full data, prediction, UI, and Polymarket all as first release: rejected because Polymarket mapping and market discovery are useful but not required for the core score forecast.

## Decision: Official Team And Schedule Sources

**Decision**: Treat FIFA official World Cup team and fixture pages as the preferred authority for tournament team/schedule shape. ESPN remains useful for the existing SportsBoard schedule feed, IDs, live status, and fallback schedule behavior already present in the app.

**Rationale**: FIFA is the tournament authority for 48 teams, groups, fixtures, and official pages. ESPN is already compatible with SportsBoard's schedule pattern and provides practical event IDs/status for local dashboard use. Conflicts must be surfaced as data-quality warnings instead of silently overwriting.

**Alternatives considered**:

- One source only: rejected because official structure and live-dashboard provider IDs serve different needs.
- Manually curated team list: rejected for local runs because it becomes stale and can accidentally become sample data.

## Decision: Team Strength, Availability, Lineup, And Tactical Sources

**Decision**: Use FIFA rankings as a source-tracked team-strength input, and design the schema to support Elo or SPI-like ratings from configured reputable providers. For injuries, suspensions, lineups, formations, and tactics, prefer compliant provider APIs and first-party documentation over webpage scraping:

- **Primary practical candidate (HIGH)**: Sportmonks Football API. Its documentation covers formations, lineups, and sidelined injured/suspended players, and its World Cup 2026 product page describes fixtures, squads, player details, statistics, xG on higher plans, and bookmaker odds. Rate limits are documented per entity per hour and should be captured in sync audit metadata.
- **Secondary budget candidate (MEDIUM/HIGH)**: API-Football / API-SPORTS. Its World Cup 2026 guide documents `fixtures?league=1&season=2026` for 104 matches and `teams?league=1&season=2026` for 48 teams; search-visible official docs state lineups depend on competition coverage and arrive around match time, and an injuries endpoint exists for missing players. Terms prohibit data resale, so use must stay inside SportsBoard's local dashboard purpose.
- **Enterprise candidate (HIGH)**: Sportradar Soccer API. Its docs cover rosters, lineups, missing players and injuries, and emphasize checking the coverage matrix/season info before relying on a competition.
- **World Cup-specific supplemental candidate (MEDIUM)**: BALLDONTLIE FIFA World Cup API. Its docs list teams, rosters, match lineups, match events, player/team stats, shot maps, momentum, and odds behind API-key tiers. It should be evaluated against reliability, cost, terms, and overlap with existing odds providers before adoption.

First implementation may run a daily backend sync job for these data areas plus manual/forced refresh. Confirmed lineups are often close-to-kickoff data, so daily cadence must expose freshness clearly and may show `unavailable` or `stale` until a provider returns current data.

**Rationale**: FIFA's ranking page states the ranking uses an Elo-style method, making it a reasonable baseline strength input. Elo/SPI-like ratings, form, attack/defense strength, lineups, and availability information improve forecasting, but only when reliable and fresh. Official/authorized APIs give stable JSON, documented rate limits, and clear credential boundaries. Unknown is better than fabricated detail.

**Alternatives considered**:

- AI-generated team profiles: rejected. AI can summarize sourced facts but must not create injuries, lineups, tactics, or player availability.
- Static local team profile files: rejected as durable sample-like local data for this feature.
- Default scraping of FotMob, Sofascore, FBref, or similar public pages: rejected unless a later explicit review confirms terms, robots policy, rate limits, and permitted use. FotMob explicitly prohibits automated/systematic access, Sofascore should be treated as unapproved unless a source-specific terms review confirms permission, and Sports-Reference documents bot-traffic constraints.

## Decision: Score Forecasting Model Architecture

**Decision**: Implement a deterministic baseline pipeline with a source-constrained AI judgement layer:

1. Build a versioned `PredictionModelInputSet`.
2. Convert bookmaker odds to raw implied probabilities and no-vig market probabilities.
3. Estimate expected goals from market priors, totals/spreads when available, xG-like team strength, and rating/form features.
4. Build an independent Poisson score matrix as the minimum baseline.
5. Keep Dixon-Coles-style low-score adjustment and bivariate Poisson as extension points until calibrated historical data is available.
6. Track enough model outcome history for later backtesting, log loss, Brier score, and calibration curves.
7. Apply bounded injury, lineup, and tactical adjustments only from source-backed facts.
8. Select the deterministic baseline scoreline and alternatives from the score matrix, then attach warnings and market agreement/disagreement.
9. Provide stored model outputs, alternatives, bookmaker disagreement, source freshness, Polymarket signals, and excluded-data warnings to AI so it can produce a final primary score judgement, possible upset score, reasoning, market comparison, and risk notes. AI must not change deterministic probabilities or invent factual inputs.

**Rationale**: Dixon and Coles describe a Poisson regression approach complicated by dynamic team performance and low-score dependence. Bivariate Poisson models address dependence between team goal counts and can improve draw modeling. xG is a framework for estimating chance quality and underlying team performance, but unavailable xG should not be invented. Bookmaker odds provide a market prior, while prediction-market prices are a separate signal and must not be mixed with bookmaker odds without explicit feature design.

**Alternatives considered**:

- Ask AI to freely predict the score from an open prompt: rejected by requirement and safety boundary. AI can make the final primary/upset judgement only from backend-assembled source-backed context and deterministic baseline candidates.
- Use only bookmaker favorite probabilities: rejected because exact scorelines need goal-rate and score-matrix reasoning.
- Require Dixon-Coles, bivariate Poisson, and full backtesting in the first release: rejected until enough backtest data, features, and calibration evidence exist.

## Decision: Data Sufficiency Gates

**Decision**: The prediction service returns `data_insufficient` unless it has a current mapped match, both teams, source freshness, at least one reliable market prior or calibrated team-strength input, and enough information to produce expected goals without fabricating features.

**Rationale**: A forecast that appears precise but is built from stale or missing data is worse than an unavailable state. The model can be useful with partial input, but only if limitations are visible and minimum thresholds are met.

**Alternatives considered**:

- Always return a best-effort score: rejected because it encourages false certainty and hides data gaps.

## Decision: Calibration And Backtesting

**Decision**: Track model version and prediction outcomes so later backtests can compute multiclass log loss for W/D/L, Brier score for probability calibration, scoreline hit/top-k metrics, total-goals calibration, and reliability/calibration curves.

**Rationale**: Probability calibration matters because the UI will show W/D/L probabilities. The scikit-learn calibration guide emphasizes that classifiers can have poor probability estimates and calibration helps evaluate probability quality. Brier score and log loss are appropriate review metrics for probabilistic forecasts.

**Alternatives considered**:

- Validate only exact score hit rate: rejected because exact scores are sparse and high variance.
- Validate only whether the picked winner was right: rejected because the model outputs probabilities and score distributions.

## Decision: Polymarket API Usage

**Decision**: Use Polymarket official public APIs:

- Gamma API for event/market discovery: `/events`, `/events/{id}`, `/events?slug=...`, `/markets`, `/markets/{id}`, `/markets?slug=...`, `/public-search`, `/sports`, `/tags`, and related pagination/filtering.
- CLOB public endpoints for token data: `/book`, `/price`, `/midpoint`, `/spread`, `/prices-history`, plus batch variants where useful.

**Current findings**:

- Polymarket market data docs state public market data is available without API key, authentication, or wallet.
- Events are containers; markets are the fundamental tradable binary Yes/No units.
- Gamma event responses include market fields such as `slug`, `question`, `conditionId`, `outcomes`, `outcomePrices`, `liquidity`, `volume`, `active`, `closed`, `endDate`, `updatedAt`, `enableOrderBook`, and `clobTokenIds`.
- CLOB price history uses `GET https://clob.polymarket.com/prices-history` with required `market` asset ID and optional `startTs`, `endTs`, `interval`, and `fidelity`.
- CLOB orderbook, price, midpoint, and spread use token IDs and expose bids/asks, best bid/ask-derived price, midpoint, and spread.
- Rate limits are enforced by Cloudflare throttling. Docs list Gamma `/events` at 500 requests per 10 seconds, `/markets` at 300 requests per 10 seconds, CLOB `/book`, `/price`, and `/midpoint` at 1,500 requests per 10 seconds, and `/prices-history` at 1,000 requests per 10 seconds.

**Rationale**: The official APIs provide the required discovery and price primitives without scraping. This keeps the integration stable and compliant for a local read-only dashboard.

**Alternatives considered**:

- Scrape Polymarket pages: rejected for this feature. If official APIs cannot expose a needed field, a later plan must first study Terms of Service, robots.txt, rate limits, and legal/compliance risk.
- Treat Polymarket prices as bookmaker odds: rejected because Polymarket markets are binary prediction markets and event structures may aggregate multiple binary questions.

## Decision: Polymarket Market Taxonomy And Mapping

**Decision**: Classify Polymarket markets into:

- `world_cup_group_winner`
- `reach_round_of_16` or `advance`
- `match_winner` or `will_x_beat_y`
- `tournament_winner`
- `exact_score` only when a real correct-score market exists
- `other_world_cup`

Each mapping to a SportsBoard team or match stores evidence and confidence. Low-confidence mappings remain candidates and do not auto-merge.

**Rationale**: Polymarket event structures may represent tournament outrights, team advancement, or grouped markets. Exact-score assumptions would be unsafe unless the market question truly says correct score/exact score.

**Alternatives considered**:

- Match by team names only: rejected because aliases, countries, group markets, and similar questions can collide.
- Auto-merge every World Cup market into a match: rejected because many markets are tournament or group-level, not match-level.

## Decision: API Shape

**Decision**: Add database-backed World Cup resources under `/api/world-cup/*` while preserving existing `/api/schedule` behavior. The first UI integration keeps `/api/schedule` for the dashboard/list flow and calls `/api/world-cup/matches/{matchId}`, prediction, team, and sync/status endpoints for detail-panel enrichment.

**Rationale**: Existing dashboard routes can keep working while the World Cup module gains deeper data. Dedicated endpoints are easier to test and prevent the schedule response from becoming too large.

**Alternatives considered**:

- Put every new field into `/api/schedule`: rejected because sync status, team profile coverage, Polymarket discovery, and prediction model details are too broad for the schedule response.
- Replace `/api/schedule` immediately for the World Cup list: deferred to reduce migration risk in the existing SportsBoard flow.

## Decision: UI Integration

**Decision**: Extend the existing World Cup detail panel with sections for data health, model inputs, bookmaker odds, injuries/lineups/tactics, score prediction, and AI analyst explanation. Polymarket signal UI is P2 and appears only when official API sync and mapping are available. Keep SportsBoard visual language and keep `src/` and `public/` behavior aligned while fallback assets exist.

**Rationale**: The user asked not to create an unrelated page. Users should inspect the model and data in the same match-detail workflow already present.

**Alternatives considered**:

- Add a standalone forecasting page: rejected because it fragments the current SportsBoard workflow.

## Decision: Responsible-Use And Credential Boundary

**Decision**: Keep all provider keys backend-only, reject unsafe forecast/AI wording, and avoid betting-product affordances. The UI can show market signals and probabilistic forecasts, but no wager instructions, bet links, affiliate links, or guaranteed predictions.

**Rationale**: This is an educational sports context dashboard. Odds and prediction-market prices are informative signals, not calls to action.

**Alternatives considered**:

- Link users to external market pages: rejected in the default plan to avoid trading/betting product behavior.
