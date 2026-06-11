# Research: World Cup Odds Analysis

**Date**: 2026-06-11

## Decision: Use The Odds API as the optional multi-bookmaker primary source and ESPN as the no-key fallback

**Rationale**: The enhanced feature requires more than one bookmaker and more than one market when possible. The Odds API official v4 docs expose `GET /v4/sports/{sport}/odds` for upcoming/live games with bookmaker odds, support multiple `regions` or explicit `bookmakers`, accept comma-delimited market lists, return bookmaker/market timestamps, and expose quota headers. Its sports list includes `soccer_fifa_world_cup` with scores/results support. Its market list defines `h2h` as head-to-head/moneyline that includes draw for soccer, plus `spreads`, `totals`, `outrights`, and selected soccer markets such as `btts`, `draw_no_bet`, and `h2h_3_way`.

Use The Odds API only when `ODDS_API_KEY` or a local validation fixture is configured on the Flask backend. Keep ESPN `soccer/fifa.world` as the default no-key fallback so local schedule display and the existing AI button do not depend on credentials. Do not expose The Odds API request URL or key to the frontend.

**Alternatives considered**:

- ESPN only: Rejected for the enhancement because observed payloads expose one sportsbook-style provider and mostly one main market, so it cannot satisfy source disagreement, mean/median, or multi-market goals.
- Direct sportsbook or odds-comparison HTML scraping: Rejected because it is fragile, more likely to break from bot defenses or layout changes, and often carries betting-product affordances.
- API-Football/Sportmonks/OddsPapi/OpticOdds: Viable paid or key-based alternatives, but The Odds API has the simplest documented v4 contract for this codebase's needs and explicit World Cup sport-key coverage.

**Source notes**:

- The Odds API V4 docs: `GET /v4/sports/{sport}/odds/?apiKey={apiKey}&regions={regions}&markets={markets}` with `regions`, `markets`, `oddsFormat`, `commenceTimeFrom`, `commenceTimeTo`, `bookmakers`, and quota headers.
- The Odds API sports list includes `soccer_fifa_world_cup`.
- The Odds API betting markets page states soccer `h2h` includes the draw and documents `spreads`, `totals`, `btts`, `draw_no_bet`, and `h2h_3_way`.

## Decision: Keep no-key ESPN World Cup scoreboard odds as fallback and source cross-check

**Rationale**: SportsBoard already uses ESPN scoreboard JSON for `wc` schedule events through `https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard`. A planning probe on 2026-06-11 showed World Cup events returning a `competitions[].odds[]` list with a provider, moneyline open/close odds for home, away, and draw, and totals metadata. This keeps v1 aligned with the existing no-key `httpx` source-fetch pattern and avoids requiring users to configure an API key.

**Alternatives considered**:

- The Odds API as mandatory source: Rejected because local users should still see schedule and degraded odds states without credentials.
- Direct sportsbook or odds-comparison HTML scraping: Rejected for v1 because it is fragile, more likely to break from bot defenses or layout changes, and often carries stronger betting-product affordances.
- Football-Data.co.uk upcoming fixture/odds files: Useful as a research and historical odds reference, but not appropriate as the live primary source because update cadence is fixture-batch oriented rather than near real time.

**Source notes**:

- The Odds API documents `apiKey` as required for sports and odds requests and lists `soccer_fifa_world_cup` as a supported sport key.
- The Odds API market docs confirm `h2h` as the head-to-head/moneyline market; soccer requires draw handling.
- The ESPN scoreboard source is treated as observed, no-key, and opportunistic rather than a formally contracted API.

## Decision: Cache provider responses and surface quota/fallback state

**Rationale**: Multi-market odds requests can cost quota by market and region. The backend should cache The Odds API responses by sport key, regions/bookmakers, markets, odds format, and requested time window. It should attach quota headers such as `x-requests-remaining`, `x-requests-used`, and `x-requests-last` when available, then fall back to stale local provider cache or ESPN odds if live provider access fails. Empty provider data should be represented as a source state, not as a schedule failure.

**Alternatives considered**:

- No provider cache: Rejected because it wastes quota and creates sluggish detail loads.
- Cache only the final schedule response: Rejected because provider payload freshness and schedule freshness need separate metadata and stale states.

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

## Decision: Convert odds to implied probabilities, remove bookmaker margin per bookmaker, then aggregate consensus

**Rationale**: Beginner users understand percentages better than American odds. For each complete bookmaker market, SportsBoard should convert source odds to decimal odds, compute raw implied probability, sum the raw probabilities for comparable outcomes, and divide each raw probability by that sum. The excess over 100 percent is that bookmaker's overround. For a cross-bookmaker consensus, aggregate each comparable outcome's no-vig probabilities using mean, median, min, max, and range. When a market is incomplete or line points differ sharply, show raw lines and data-quality notices rather than forcing a false consensus.

**Rules**:

- Positive American odds: `decimal = 1 + odds / 100`.
- Negative American odds: `decimal = 1 + 100 / abs(odds)`.
- Raw implied probability: `1 / decimal`.
- Market total: sum of raw implied probabilities for all expected outcomes.
- Bookmaker margin: `market_total - 1`.
- No-vig probability: `raw_probability / market_total`.
- Consensus mean: arithmetic mean of no-vig probabilities for the same outcome.
- Consensus median: median no-vig probability for the same outcome; this is the preferred headline probability because it is less sensitive to one stale or unusual book.
- Disagreement range: `max(no-vig_probability) - min(no-vig_probability)` for an outcome.

**Alternatives considered**:

- Display raw odds only: Rejected because it fails the beginner-readability goal.
- Use raw average odds only: Rejected because raw odds include bookmaker margin and can mislead beginners.
- Build an independent predictive model: Rejected because v1 is an educational market/context display, not a forecasting engine.

## Decision: Label source disagreement with probability range and favorite agreement

**Rationale**: Multiple bookmakers can disagree because of stale updates, regional differences, or different risk management. SportsBoard should compute favorite agreement as the share of complete bookmaker markets whose top no-vig outcome matches the consensus favorite. It should label disagreement as low, medium, or high using the maximum outcome probability range and favorite agreement. High disagreement should create an `odds_conflict` notice and reduce confidence.

**Alternatives considered**:

- Hide disagreement and show only the consensus number: Rejected because the feature promise is market intelligence.
- Treat any disagreement as an error: Rejected because normal markets always vary slightly.

## Decision: Define movement from local snapshots, with source open/close as secondary context

**Rationale**: Odds movement needs a baseline. V1 should prefer comparing the latest normalized probability against the previous local snapshot for the same event, market, provider, and outcome. If no previous local snapshot exists but the source provides open and close odds, the UI may show "since open" movement with that label. It must not mix the two baselines silently.

**Alternatives considered**:

- Use only source open/close movement: Rejected because source open time is not necessarily the user's previous view.
- Use only local snapshots: Rejected because the first local observation would have no movement even when the source exposes meaningful open/close odds.

## Decision: Present a three-layer World Cup analysis panel

**Rationale**: The target user is a football beginner. The UI should not lead with a dense odds table. V1 should use:

1. Market intelligence summary: consensus favorite, bookmaker count, median no-vig probabilities, disagreement label, draw/upset risk, confidence label, and movement.
2. Market cards: separate 90-minute result, handicap/spread, total goals, and any soccer-specific markets with clear labels and line ranges.
3. Explanation cards: supporting reasons and caution reasons from source disagreement, rankings, recent form, history, and odds movement.
4. Data quality strip: source, last updated, stale/missing/partial/conflict labels, quota/fallback state, and responsible-use notice.

**Alternatives considered**:

- Odds table first: Rejected because it is not beginner-friendly.
- Single prediction sentence only: Rejected because it overstates certainty and hides data-quality limitations.
- Separate World Cup analytics route: Rejected for v1 because the existing match detail panel is the natural entry point.

## Decision: Track World Cup team-profile coverage separately from user-facing facts

**Rationale**: The 2026 field is broad and live roster/injury facts change quickly. The local profile store should represent every expected participant with stable identifiers and coverage status fields for FIFA rank, recent form, World Cup history, core players, injuries/availability, and style tags. Runtime team context should use only fields that are present and fresh enough; missing fields should become profile limitations instead of invented analysis.

**Alternatives considered**:

- Populate only teams in the current three-day schedule: Rejected because the feature needs a durable World Cup database plan.
- Require perfect real-time roster and injury coverage before shipping: Rejected because it would block market intelligence and still need external editorial upkeep.

## Decision: Do not add betting advice, guarantee language, or betting CTA

**Rationale**: Responsible-use sources warn that sports betting can cause harm, and the feature specification requires educational framing. V1 must use probabilistic language, explain data limits, and avoid action verbs such as "bet", "wager", "pick", or "lock". It may say "market favors Mexico" but not "bet Mexico".

**Alternatives considered**:

- Add sportsbook links for convenience: Rejected by product scope.
- Add "recommended pick" labels: Rejected because they are too close to betting advice.

## Decision: Use backend-only DeepSeek Chat Completions for on-demand AI analysis

**Rationale**: DeepSeek's official API docs state that the API is compatible with OpenAI/Anthropic formats, uses `https://api.deepseek.com` as the OpenAI-format base URL, and currently lists `deepseek-chat` as a valid model id. The AI analysis feature should call this provider only from Flask so the API key never reaches browser code. The frontend will call a SportsBoard endpoint, and the backend will assemble the prompt from already-normalized match details.

**Alternatives considered**:

- Frontend calls DeepSeek directly: Rejected because it exposes credentials and allows users to inspect or replay provider calls.
- Frontend sends free-form prompt text to the backend: Rejected because it creates an abuse vector and weakens product safety controls.
- Add a separate AI microservice: Rejected for v1 because SportsBoard is a single local dashboard and a Flask helper module is sufficient.

## Decision: Make DeepSeek model and behavior configurable with safe defaults

**Rationale**: Official docs currently list `deepseek-chat` and `deepseek-v4-flash`, but model availability can change. V1 should read `DEEPSEEK_MODEL` with a default of `deepseek-chat`, and should read `DEEPSEEK_API_KEY` from backend environment only. Optional backend environment variables may control timeout, cache TTL, thinking mode, and reasoning effort without frontend changes.

**Defaults**:

- `DEEPSEEK_API_KEY`: required for live AI analysis.
- `DEEPSEEK_MODEL`: default `deepseek-chat`.
- `DEEPSEEK_BASE_URL`: default `https://api.deepseek.com`.
- `DEEPSEEK_AI_CACHE_TTL_SECONDS`: default 1800.
- `DEEPSEEK_TIMEOUT_SECONDS`: default 30.
- `DEEPSEEK_THINKING`: default `disabled` for a shorter fan-facing answer unless later validation shows better quality with thinking enabled.

**Alternatives considered**:

- Hard-code the model id: Rejected because the user explicitly requested configurability and model ids are versioned provider details.
- Require model selection in the frontend: Rejected because the target user is a sports fan, not a model operator.

## Decision: Request structured JSON output, then validate and sanitize before display

**Rationale**: The AI output needs stable sections: one-sentence summary, market/odds interpretation, history/strength interpretation, supporting factors, risks/uncertainties, and plain-language fan takeaway. DeepSeek's chat completion docs support JSON output. The backend should request a JSON object, validate required fields, reject prohibited wording, and return a safe error if validation fails.

**Alternatives considered**:

- Free-form text response: Rejected because it is harder to render consistently and harder to check for missing sections.
- Let the frontend parse AI text: Rejected because validation and safety filtering should stay on the backend.

## Decision: Cache AI analysis by match id and source-data version

**Rationale**: AI analysis is on-demand and provider-backed. The backend should hash the normalized match inputs that feed the prompt, then cache the validated response by `matchId + dataVersionHash + model`. If the same user clicks again while the data version is unchanged, the backend can return `cacheStatus = "hit"` and avoid another provider call. If a request for the same key is already in progress, the backend should either join the in-flight result or return a duplicate/in-progress state.

**Alternatives considered**:

- No cache: Rejected because repeated clicks would waste provider calls and create sluggish UI.
- Cache only by match id: Rejected because odds and data-quality context can change before kickoff.

## Decision: Keep AI analysis explanatory, not predictive or advisory

**Rationale**: The AI prompt must instruct the model to explain what the multi-bookmaker market data means for ordinary fans and to avoid betting recommendations. The backend should pass only normalized data plus explicit uncertainty and responsible-use instructions. It should emphasize consensus, disagreement, market type, movement, and data limitations first; team history/strength comes second. It should not ask the model for betting picks, staking, expected value, or guaranteed result language.

**Alternatives considered**:

- Ask the model for "who to bet on": Rejected by the feature scope and safety requirements.
- Ask for a professional scouting report: Rejected because the target output should be simple and fan-friendly.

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
- DeepSeek API first call docs: https://api-docs.deepseek.com/
- DeepSeek create chat completion docs: https://api-docs.deepseek.com/api/create-chat-completion
- DeepSeek models and pricing docs: https://api-docs.deepseek.com/quick_start/pricing
- DeepSeek list models docs: https://api-docs.deepseek.com/api/list-models
