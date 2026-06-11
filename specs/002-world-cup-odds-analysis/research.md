# Research: World Cup Odds Analysis

**Date**: 2026-06-11

## Decision: Use no-key ESPN World Cup scoreboard odds as the v1 primary odds source

**Rationale**: SportsBoard already uses ESPN scoreboard JSON for `wc` schedule events through `https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard`. A planning probe on 2026-06-11 showed World Cup events returning a `competitions[].odds[]` list with a provider, moneyline open/close odds for home, away, and draw, and totals metadata. This keeps v1 aligned with the existing no-key `httpx` source-fetch pattern and avoids requiring users to configure an API key.

**Alternatives considered**:

- The Odds API: Rejected as v1 default because official docs require an API key for odds endpoints and use quota-managed requests. It remains the best structured fallback if a future feature accepts credentials.
- Direct sportsbook or odds-comparison HTML scraping: Rejected for v1 because it is fragile, more likely to break from bot defenses or layout changes, and often carries stronger betting-product affordances.
- Football-Data.co.uk upcoming fixture/odds files: Useful as a research and historical odds reference, but not appropriate as the live primary source because update cadence is fixture-batch oriented rather than near real time.

**Source notes**:

- The Odds API documents `apiKey` as required for sports and odds requests and lists `soccer_fifa_world_cup` as a supported sport key.
- The Odds API market docs confirm `h2h` as the head-to-head/moneyline market; soccer requires draw handling.
- The ESPN scoreboard source is treated as observed, no-key, and opportunistic rather than a formally contracted API.

## Decision: Keep The Odds API as a documented fallback, not a v1 requirement

**Rationale**: The Odds API has the cleanest formal contract for bookmaker markets, timestamps, regions, and historical odds, and it lists FIFA World Cup coverage. However, the user explicitly prefers scraping/no-key data. The plan therefore keeps API-key integration out of v1 while documenting a future fallback if ESPN odds availability becomes insufficient.

**Alternatives considered**:

- Build both ESPN and The Odds API in v1: Rejected because it expands configuration, secrets, quota handling, and support burden.
- Ignore structured paid APIs completely: Rejected because future reliability may require a formal data source, and planning should leave a clean upgrade path.

## Decision: Strip betting links and preserve only educational odds fields

**Rationale**: ESPN odds payloads can include sportsbook links and betslip deep links. The product requirement explicitly excludes betting CTA and betting instructions. V1 must discard links, tracking metadata, and betslip text before the event reaches the frontend. The UI may show source/provider names and timestamps but must not link to wager flows.

**Alternatives considered**:

- Display source links for transparency: Rejected because the available links point to betslips rather than neutral source documentation.
- Hide provider names entirely: Rejected because source attribution is required for trust and data-quality review.

## Decision: Refresh odds using tiered TTLs and explicit stale states

**Rationale**: Live odds change faster near kickoff and during matches, while long-range upcoming matches should not be polled aggressively. V1 should use a separate odds freshness policy inside the existing schedule-cache flow:

- Live match or kickoff within 6 hours: fresh for 60 seconds; stale warning after 180 seconds; stale cache usable for 15 minutes.
- Kickoff 6 to 48 hours away: fresh for 5 minutes; stale warning after 15 minutes; stale cache usable for 6 hours.
- Kickoff more than 48 hours away: fresh for 30 minutes; stale warning after 2 hours; stale cache usable for 24 hours.
- If the upstream source returns no odds for a match, cache that absence for 10 minutes near kickoff and 60 minutes outside 48 hours.

**Alternatives considered**:

- Reuse the existing schedule TTL exactly: Rejected because odds need a different freshness signal than schedules.
- Refresh every 15 to 30 seconds: Rejected for a local dashboard because it increases source pressure and still cannot guarantee true real-time accuracy from a no-key source.
- Never show stale odds: Rejected because stale-but-labeled context is better than a blank panel when the user wants match context.

## Decision: Use ESPN schedule as the machine-readable primary schedule, with FIFA as the official reference

**Rationale**: Existing SportsBoard code already normalizes ESPN `fifa.world` schedule events. ESPN provides machine-readable event IDs, teams, venues, broadcasts, statuses, and in some cases odds. FIFA pages are the official tournament reference for schedule, fixtures, groups, and standings, but their public site is less convenient as a local no-key machine source. V1 should keep ESPN as the runtime source and use FIFA pages for source validation and fallback research.

**Alternatives considered**:

- Switch World Cup schedule runtime to FIFA pages: Rejected for v1 because it would duplicate an existing working source and require new parsing.
- Maintain a fully manual schedule file: Rejected because live status and match changes would be stale without frequent manual updates.

## Decision: Use FIFA ranking/procedure pages for team strength context

**Rationale**: FIFA's men's ranking procedure explains the post-2018 SUM model, which adds or subtracts points from prior totals based partly on relative opponent strength. This makes ranking points a suitable beginner-readable strength indicator. V1 should scrape/cache ranking snapshots no more than daily, attach rank/rating context to teams, and label ranking as one signal rather than a prediction.

**Alternatives considered**:

- Build a custom Elo model from scratch: Rejected for v1 because it requires broader match history ingestion and validation.
- Use only current tournament records: Rejected because early tournament matches lack enough data.
- Use community Elo rankings: Useful for future comparison, but v1 should prefer official FIFA ranking context.

## Decision: Use a local curated historical profile seed plus optional no-key source refresh

**Rationale**: Historical World Cup context is useful but easy to overstate. V1 should support a local JSON profile seed for stable facts, such as World Cup appearances, best finish, recent World Cup finishes, and head-to-head notes. The seed can be built from FIFA tournament pages and optional free downloadable football datasets during implementation. Runtime should not block odds analysis on historical enrichment.

**Alternatives considered**:

- Scrape all historical data live on every dashboard load: Rejected because it is slow, brittle, and unnecessary.
- Skip historical context entirely: Rejected because the feature promise includes historical/strength explanation for beginners.
- Depend on paid xG/stat providers: Rejected for v1 because source licensing and metric consistency are not yet established.

## Decision: Convert odds to implied probabilities and remove bookmaker margin by normalization

**Rationale**: Beginner users understand percentages better than American odds. For each complete three-way market, v1 should convert source odds to decimal odds, compute raw implied probability, sum the raw probabilities, and divide each raw probability by that sum. The excess over 100 percent is the bookmaker margin/overround. When one of home, draw, or away is missing, the system may show raw implied probabilities but must not show margin-adjusted probabilities.

**Rules**:

- Positive American odds: `decimal = 1 + odds / 100`.
- Negative American odds: `decimal = 1 + 100 / abs(odds)`.
- Raw implied probability: `1 / decimal`.
- Market total: sum of raw implied probabilities for all expected outcomes.
- Bookmaker margin: `market_total - 1`.
- Margin-adjusted probability: `raw_probability / market_total`.

**Alternatives considered**:

- Display raw odds only: Rejected because it fails the beginner-readability goal.
- Average multiple bookmakers in v1: Rejected because the chosen no-key source currently exposes one provider in observed World Cup payloads. The data model supports multiple sources later.
- Build an independent predictive model: Rejected because v1 is an educational market/context display, not a forecasting engine.

## Decision: Define movement from local snapshots, with source open/close as secondary context

**Rationale**: Odds movement needs a baseline. V1 should prefer comparing the latest normalized probability against the previous local snapshot for the same event, market, provider, and outcome. If no previous local snapshot exists but the source provides open and close odds, the UI may show "since open" movement with that label. It must not mix the two baselines silently.

**Alternatives considered**:

- Use only source open/close movement: Rejected because source open time is not necessarily the user's previous view.
- Use only local snapshots: Rejected because the first local observation would have no movement even when the source exposes meaningful open/close odds.

## Decision: Present a three-layer World Cup analysis panel

**Rationale**: The target user is a football beginner. The UI should not lead with a dense odds table. V1 should use:

1. Market probability summary: favorite, draw/upset risk, confidence label, and movement.
2. Explanation cards: supporting reasons and caution reasons from rankings, recent form, history, and odds movement.
3. Data quality strip: source, last updated, stale/missing/partial labels, and responsible-use notice.

**Alternatives considered**:

- Odds table first: Rejected because it is not beginner-friendly.
- Single prediction sentence only: Rejected because it overstates certainty and hides data-quality limitations.
- Separate World Cup analytics route: Rejected for v1 because the existing match detail panel is the natural entry point.

## Decision: Do not add betting advice, guarantee language, or betting CTA

**Rationale**: Responsible-use sources warn that sports betting can cause harm, and the feature specification requires educational framing. V1 must use probabilistic language, explain data limits, and avoid action verbs such as "bet", "wager", "pick", or "lock". It may say "market favors Mexico" but not "bet Mexico".

**Alternatives considered**:

- Add sportsbook links for convenience: Rejected by product scope.
- Add "recommended pick" labels: Rejected because they are too close to betting advice.

## References

- ESPN no-key scoreboard source used by current SportsBoard: `https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard`
- The Odds API V4 docs: https://the-odds-api.com/liveapi/guides/v4/
- The Odds API betting markets: https://the-odds-api.com/sports-odds-data/betting-markets.html
- The Odds API sports list: https://the-odds-api.com/sports-odds-data/sports-apis.html
- FIFA World Cup schedule page: https://www.fifa.com/en/tournaments/mens/worldcup/canadamexicousa2026/articles/match-schedule-fixtures-results-teams-stadiums
- FIFA World Cup scores and fixtures: https://www.fifa.com/en/tournaments/mens/worldcup/canadamexicousa2026/scores-fixtures
- FIFA men's ranking procedure: https://inside.fifa.com/fifa-world-ranking/procedure-men
- FIFA men's ranking page: https://inside.fifa.com/fifa-world-ranking/men
- Football-Data.co.uk data overview: https://www.football-data.co.uk/data.php
- Football-Data.co.uk notes: https://www.football-data.co.uk/notes.txt
- National Council on Problem Gambling safer sports betting resources: https://www.ncpgambling.org/responsible-gambling/safer-sports-betting/
