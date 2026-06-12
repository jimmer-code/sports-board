# Feature Specification: World Cup Odds Analysis

**Feature Branch**: `002-world-cup-odds-analysis`

**Created**: 2026-06-11

**Status**: Draft

**Input**: User description: "Research how football beginners can use odds analysis and historical data to judge two World Cup teams, then add a SportsBoard World Cup display that shows real-time odds and analysis. Extend the same feature with an AI analysis button that uses backend-only DeepSeek API access to explain the already available match data in plain language. Enhance the detail page with Multi-market Odds Intelligence: use as many bookmaker and market sources as can be configured safely, make source disagreement, mean/median, no-vig probabilities, movement, and AI market interpretation the core experience, and add a durable World Cup national-team profile data plan."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Understand The Match Favorite (Priority: P1)

As a casual World Cup viewer who does not understand football or betting odds, I want each World Cup match to show an easy explanation of which outcome the market currently favors, how confident that signal is, and why uncertainty remains, so that I can follow the match with context instead of guessing from team names.

**Why this priority**: This is the core user value. Without a beginner-readable favorite and uncertainty summary, live odds and historical data would remain confusing numbers.

**Independent Test**: Can be fully tested by opening a World Cup match detail view and confirming that a first-time viewer can identify the favored outcome, draw risk, and top reasons without external football knowledge.

**Acceptance Scenarios**:

1. **Given** a World Cup match with current odds, **When** the user opens the match, **Then** the system shows the market-favored outcome, the draw or upset risk, and a plain-language confidence label.
2. **Given** the market signal is close between teams, **When** the user views the analysis, **Then** the system describes the match as balanced rather than forcing a strong prediction.
3. **Given** the match is in a knockout round, **When** both regulation-time and advancement-style markets are available, **Then** the system clearly distinguishes "90-minute result" from "team to advance" context.

---

### User Story 2 - Read Odds As Probabilities (Priority: P1)

As a beginner, I want odds to be translated into percentages and explained in familiar terms, so that I can understand what odds imply without learning betting notation first.

**Why this priority**: Raw odds are not useful to the target user. The feature must turn odds into understandable probability ranges and explain bookmaker margin.

**Independent Test**: Can be tested by selecting any match with odds and verifying that every displayed market outcome includes a readable probability and a short explanation of what it means.

**Acceptance Scenarios**:

1. **Given** a match has odds for team A, draw, and team B, **When** the user views the odds panel, **Then** each outcome includes a market-implied probability percentage.
2. **Given** the odds include bookmaker margin, **When** probabilities are shown, **Then** the system presents a beginner-friendly "market view after margin adjustment" rather than treating raw odds as exact truth.
3. **Given** odds have changed since the previous snapshot, **When** the user views the panel, **Then** the system shows whether the market moved toward team A, draw, or team B.

---

### User Story 2A - Compare Bookmakers And Markets (Priority: P1)

As a viewer comparing a World Cup match, I want the detail page to show how multiple bookmakers and markets agree or disagree, so that I can understand the market consensus instead of trusting one displayed line.

**Why this priority**: The enhanced feature is explicitly about market intelligence. A single bookmaker row is not enough once a multi-bookmaker data source is available.

**Independent Test**: Can be tested by using a configured odds API response with at least two bookmakers and two markets, then confirming the match detail page shows consensus probability, mean/median, range, source disagreement, and market coverage.

**Acceptance Scenarios**:

1. **Given** at least two bookmakers provide the same three-way result market, **When** the user opens the match detail page, **Then** the system shows a consensus view with bookmaker count, mean and median no-vig probability, and best/worst available raw odds for each outcome.
2. **Given** multiple markets are available, **When** the detail page renders, **Then** the system separates 90-minute result, handicap/spread, total goals, and any additional soccer markets rather than mixing their meanings.
3. **Given** bookmaker prices disagree materially, **When** the user views the market intelligence panel, **Then** the system labels the disagreement and explains that the market signal is less clean.
4. **Given** only one bookmaker or one market is available, **When** the detail page renders, **Then** the system clearly marks the source as limited while keeping the rest of the match detail usable.

---

### User Story 3 - Compare Market Signal With Football Context (Priority: P2)

As a casual viewer, I want the odds summary to be compared with relevant historical and team-strength context, so that I can understand whether the market agrees with recent form and tournament history.

**Why this priority**: Historical data helps users learn the sport, but it should support the market explanation rather than pretending past results guarantee the future.

**Independent Test**: Can be tested by viewing a match where both teams have historical records and confirming that the analysis lists supporting and cautionary signals separately.

**Acceptance Scenarios**:

1. **Given** current odds and historical context are both available, **When** the user opens the analysis, **Then** the system shows the main factors supporting each side, including recent form, relative team strength, tournament record, and head-to-head context when meaningful.
2. **Given** historical signals disagree with the odds, **When** the analysis is displayed, **Then** the system highlights the disagreement and explains that the market may be pricing newer information.
3. **Given** head-to-head history is sparse, old, or not representative, **When** it appears in the analysis, **Then** the system labels it as low-confidence context.

---

### User Story 4 - Handle Missing Or Stale Data Safely (Priority: P2)

As a user, I want the World Cup page to clearly show when odds or historical inputs are missing, stale, or unavailable, so that I do not mistake incomplete data for a confident prediction.

**Why this priority**: Odds feeds and match data can be delayed, region-limited, or unavailable. Trust depends on visible freshness and graceful fallbacks.

**Independent Test**: Can be tested by simulating missing odds, stale odds, missing team history, and partial market coverage for a World Cup match.

**Acceptance Scenarios**:

1. **Given** odds are unavailable for a match, **When** the user views the match, **Then** the system shows historical and schedule context while clearly saying live odds are unavailable.
2. **Given** odds are older than the accepted freshness window, **When** the user views the match, **Then** the odds are marked stale and excluded from any confident current-market summary.
3. **Given** only one team has enough historical context, **When** analysis is shown, **Then** the system explains the limitation and avoids overstating a prediction.

---

### User Story 5 - Read A Single Score Prediction With Reasoning (Priority: P2)

As a casual viewer who has already opened a World Cup match detail page and seen the odds panel, FIFA ranking, World Cup history, recent form, and movement signals, I want the page to show a single picked scoreline with a short explanation of why that score is the call, so that I can walk away with a confident pre-match take without having to read a long report or translate betting terminology.

**Why this priority**: This is the headline editorial element of the World Cup detail page. It turns the structured odds and team context into a single concrete prediction with reasoning, while keeping the no-betting-advice boundary and showing the supporting market data alongside the pick so the user can sanity-check it.

**Independent Test**: Can be tested by opening a World Cup match detail page with at least h2h odds and team context, requesting the score prediction, and verifying that the result contains one picked scoreline, a 2-3 sentence reasoning citing at least one concrete signal, one common alternative and one upset alternative, a market comparison line, and that the API call flows only through the backend, handles loading/error/data-limited states, and reuses the cache for repeated views.

**Acceptance Scenarios**:

1. **Given** a match has current h2h odds plus at least one of spread or total markets, plus team context, **When** the user opens the detail page, **Then** the system displays a single picked score (e.g., 1-1), the Poisson baseline inputs that produced the candidate matrix, a 2-3 sentence reasoning that cites at least one concrete signal (recent form, rank, history, movement, or disagreement), one "common script" alternative, one "upset script" alternative, and a "market view" line that compares the pick to the h2h three-way probability.
2. **Given** only h2h odds are available and no spread or total, **When** the page renders, **Then** the system shows a coarse score pick with an explicit "only h2h available" notice, uses h2h-derived rates as the only input, and labels the prediction as having limited basis.
3. **Given** the pick materially disagrees with the market h2h three-way probability (e.g., the AI calls a draw while the market gives the favorite 60%+), **When** the page renders, **Then** the system shows a top-of-card "we disagree with the market" reminder and includes a one-sentence reason explaining the disagreement using the same data the AI cited.
4. **Given** current match data is incomplete, stale, or contradictory, **When** the user requests a score prediction, **Then** the system explicitly states the limitation, does not invent a scoreline, and falls back to a "data insufficient" state.
5. **Given** the AI service is unavailable, the API key is not configured, or the request fails, **When** the user requests a score prediction, **Then** the interface shows a clear failure state with a retry option, and does not display a fabricated pick.
6. **Given** a request is already in progress or a fresh cached result exists for the current data version, **When** the user triggers the prediction again, **Then** the system prevents duplicate provider calls and reuses the cached result.

---

### User Story 6 - Keep The Experience Educational And Responsible (Priority: P3)

As a product owner, I want the feature to educate viewers without encouraging betting behavior, so that SportsBoard remains a sports context dashboard rather than a gambling product.

**Why this priority**: Showing odds introduces user-safety and trust concerns. The feature should inform, not push wagering.

**Independent Test**: Can be tested by reviewing all World Cup odds screens for wording, calls to action, and safety notices.

**Acceptance Scenarios**:

1. **Given** odds are shown anywhere in the World Cup experience, **When** the user views that screen, **Then** the system includes a concise educational disclaimer that odds are not guarantees or betting advice.
2. **Given** the user sees a prediction-style summary, **When** the summary appears, **Then** it uses probabilistic language and does not tell the user to place a bet.
3. **Given** responsible gambling resources are required for the deployment audience, **When** odds are visible, **Then** a help/resource link or notice can be presented without disrupting the sports dashboard.

### Edge Cases

- Odds are available for one bookmaker or source only, making the market signal less robust.
- Odds differ sharply across sources, indicating a possible stale source or unusual market movement.
- The match market is ambiguous: regulation-time result, team to advance, draw-no-bet, both teams to score, outright tournament winner, handicap, or totals.
- A credentialed odds API is not configured, is out of quota, returns a 401/403/429, or returns no World Cup events for the requested window.
- Multiple bookmakers expose different handicap or total-goals lines, so the UI must show line ranges instead of pretending there is one universal number.
- A match is postponed, abandoned, moved to a different venue, or starts earlier than expected.
- A team has very limited World Cup history or changed substantially since prior tournaments.
- Head-to-head results are old, from friendlies, or from non-comparable squads.
- The draw is a valid outcome in group-stage or 90-minute markets but not in "to advance" markets.
- Live odds are suspended during major match events or shortly before kickoff.
- Historical context and odds point in opposite directions.
- The user views the page on a small screen where tables may become hard to read.
- The AI provider API key is not configured on the backend.
- The AI provider returns an error, times out, or rate limits the request.
- The user repeatedly triggers the score prediction while a request is already running.
- The available match data is incomplete, stale, or contradictory.
- The AI output includes prohibited betting or guarantee wording and must be rejected or replaced with a safe error state.
- The match has h2h only (no spread or total) and the Poisson baseline is therefore coarse.
- The AI's pick disagrees materially with the market h2h three-way probability.
- Team profiles are missing current injuries, core-player notes, or style tags for a qualified nation; the UI must label the profile coverage gap rather than inventing facts.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a World Cup match analysis panel for upcoming and live World Cup matches.
- **FR-002**: The system MUST show current odds for the primary match outcome market when available, including each outcome, source name, and last updated time.
- **FR-003**: The system MUST translate odds into beginner-readable implied probabilities for team A, draw when applicable, and team B.
- **FR-004**: The system MUST explain that displayed probabilities are market signals, not guaranteed outcomes.
- **FR-005**: The system MUST show an adjusted market view that accounts for bookmaker margin whenever enough outcomes are available.
- **FR-006**: The system MUST distinguish market types that can produce different interpretations, especially "90-minute result" versus "team to advance" in knockout matches.
- **FR-007**: The system MUST show odds movement when a prior odds snapshot exists, including the direction of movement and whether the favorite changed.
- **FR-008**: The system MUST summarize the likely match outlook in plain language, including favorite, underdog, draw or upset risk, and confidence level.
- **FR-009**: The system MUST compare the current market signal with football context, including recent form, relative team strength, World Cup history, and head-to-head history when available.
- **FR-010**: The system MUST label weak or limited historical evidence as low-confidence context.
- **FR-011**: The system MUST identify the top supporting reasons and top caution reasons for each match analysis.
- **FR-012**: The system MUST show data freshness and source attribution for odds and historical inputs.
- **FR-013**: The system MUST provide a graceful unavailable state when odds, historical data, or analysis inputs cannot be loaded.
- **FR-014**: The system MUST avoid presenting any outcome as certain or guaranteed.
- **FR-015**: The system MUST avoid betting calls to action, affiliate-style prompts, or instructions to wager.
- **FR-016**: The system MUST include concise responsible-use language anywhere odds are displayed.
- **FR-017**: Users MUST be able to expand a beginner explanation that defines odds, implied probability, bookmaker margin, favorite, underdog, draw, and market movement.
- **FR-018**: Users MUST be able to scan World Cup matches and identify which matches have current odds, stale odds, missing odds, or close/balanced markets.
- **FR-019**: Users MUST be able to request a score prediction from the World Cup match detail page after the structured odds and context data is available.
- **FR-020**: The frontend MUST call only a SportsBoard backend endpoint for the score prediction and MUST NOT call DeepSeek directly.
- **FR-021**: The DeepSeek API key MUST be read only from backend environment configuration and MUST NOT be sent to or stored in the frontend.
- **FR-022**: The DeepSeek model identifier MUST be backend-configurable, with a sensible default that can be changed without frontend changes.
- **FR-023**: The backend MUST assemble the AI prompt from trusted current match detail data (match info, odds consensus, team context, data-quality notices, and the Poisson baseline matrix when available) and MUST NOT accept arbitrary user-provided prompt text.
- **FR-024**: The score prediction output MUST include a single picked scoreline, a 2-3 sentence reasoning that cites at least one concrete signal from the input data, one "common script" alternative score, one "upset script" alternative score, and a responsible-use text. The score prediction output MUST NOT expose a self-rated confidence percentage, certainty label, or probability for the picked score.
- **FR-025**: The score prediction output MUST avoid "sure win", "must win", "guaranteed", betting recommendations, wager instructions, and similar language, even when phrased as a warning.
- **FR-026**: The system MUST show loading, success, failure, API-key-not-configured, data-insufficient, cached-result, and duplicate-click prevention states for the score prediction.
- **FR-027**: The backend MUST cache score prediction results for the same match and source-data version (including the Poisson baseline inputs) to reduce repeat provider calls.
- **FR-028**: If match data is incomplete, stale, or contradictory, the score prediction MUST explicitly describe the limitation and avoid inventing a scoreline.
- **FR-029**: If the AI provider response is malformed or violates safety wording rules, the system MUST avoid displaying unsafe text and show a safe failure message.
- **FR-030**: The score prediction card MUST reuse the existing World Cup match detail layout and visual language rather than introducing a separate page or unrelated design system.
- **FR-031**: When a configured multi-bookmaker odds source is available, the system MUST ingest multiple bookmakers for World Cup matches and preserve bookmaker key, display name, market key, last update time, raw odds, and line/point values when present.
- **FR-032**: The system MUST support multiple market types for a match, at minimum three-way result/head-to-head, handicap/spread, and total goals when supplied by the source, while keeping unknown or soccer-specific markets separate and labeled.
- **FR-033**: For each complete comparable market, the system MUST compute raw implied probability, bookmaker margin, no-vig probability per bookmaker, and consensus mean, median, minimum, maximum, and range across bookmakers.
- **FR-034**: The system MUST identify source and bookmaker disagreement using probability range, favorite agreement, and market coverage counts, and show a data-quality notice when disagreement is material.
- **FR-035**: The system MUST keep all odds-provider API keys backend-only and MUST NOT expose credential values, direct provider requests, or provider query strings in frontend code.
- **FR-036**: The system MUST cache multi-bookmaker odds responses locally, record source quota headers when available, and gracefully fall back to ESPN single-provider odds or missing-odds states when the configured provider is unavailable.
- **FR-037**: The system MUST include a World Cup team-profile data store or coverage manifest that can represent all qualified national teams, including ranking, recent form, World Cup history, core players, injuries/availability, style tags, source freshness, and missing-field status.
- **FR-038**: The score prediction reasoning MUST prioritize market consensus, bookmaker disagreement, market-type meaning, movement, and data limitations before historical or team context, MUST cite at least one concrete signal, and MUST NOT merely repeat displayed fields.

### Key Entities *(include if feature involves data)*

- **World Cup Match**: A scheduled or live World Cup match with teams, start time, round/stage, venue, status, and available market context.
- **Team Profile**: A national team with display name, ranking or strength context, recent form, tournament history, and optional head-to-head history against the opponent.
- **Odds Snapshot**: A time-stamped set of odds for one match, source, market type, and outcomes.
- **Bookmaker Market Snapshot**: A single bookmaker's market for one match, including raw outcomes, points/lines, last update, implied probabilities, and no-vig probabilities when complete.
- **Market Consensus**: A cross-bookmaker aggregate for one match and market, including source count, bookmaker count, mean/median probabilities, min/max range, favorite agreement, and disagreement label.
- **Market Outcome**: A possible result within a market, such as team A win, draw, team B win, team to advance, over/under, or handicap side.
- **Implied Probability**: A user-facing probability derived from odds, including raw and margin-adjusted forms when possible.
- **Analysis Signal**: A single evidence item used in the explanation, such as market movement, recent form, team strength, World Cup record, head-to-head, goals trend, or expected chance quality.
- **Analysis Summary**: The beginner-readable match outlook, confidence level, supporting reasons, caution reasons, and data limitations.
- **Data Quality Notice**: A visible warning or note for stale, missing, partial, conflicting, or ambiguous data.
- **Team Profile Coverage Entry**: A national-team profile record with current coverage status for ranking, recent form, tournament history, core-player notes, injuries, style tags, and source freshness.
- **AI Analysis Request**: A backend-created request for one match, based on the current normalized match, odds, team context, data-quality notices, and analysis summary.
- **AI Analysis Result**: A structured single-scoreline prediction returned by the backend after provider validation and safety checks, containing the picked score, 2-3 sentence reasoning, common and upset alternatives, and a responsible-use text.
- **AI Analysis Cache Entry**: A cached result keyed by match id and source-data version (including the Poisson baseline inputs) so repeated triggers can reuse a recent prediction.
- **Poisson Baseline Matrix**: A 5x5 grid of score probabilities derived from a market-derived expected-goal rate per team, used as the statistical reference for the score prediction. The matrix itself does not pick a score; the AI does.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: At least 90% of first-time test users can identify the market-favored outcome and the main uncertainty for a match within 30 seconds.
- **SC-002**: 100% of displayed odds include source attribution and last updated time.
- **SC-003**: 100% of stale or missing odds states are visibly labeled before any match outlook is shown.
- **SC-004**: At least 85% of first-time test users correctly understand that the analysis is probabilistic and not a guaranteed prediction.
- **SC-005**: At least 80% of first-time test users can explain the difference between raw odds and implied probability after using the beginner explanation.
- **SC-006**: For matches with complete odds and historical inputs, users can compare the market signal and historical context without opening another page.
- **SC-007**: No odds display includes betting calls to action, wager instructions, or guaranteed-outcome language during content review.
- **SC-008**: The World Cup match list remains usable on mobile and desktop, with no odds or analysis text overlapping controls or match details.
- **SC-009**: At least 85% of first-time test users can state the picked scoreline and the main reason in their own words after viewing the score prediction card.
- **SC-010**: 100% of score prediction requests are served through backend endpoints and no DeepSeek credential or provider request is visible in frontend code or browser network calls.
- **SC-011**: Repeated triggers within the cache window do not create duplicate provider calls for the same match and source-data version.
- **SC-012**: 100% of score prediction outputs reviewed during validation avoid betting recommendations, wager instructions, guaranteed-outcome wording, and any self-rated confidence percentage or certainty label.
- **SC-013**: When a configured provider response includes at least two bookmakers, the detail page shows bookmaker count, at least one consensus mean/median probability, and at least one range/disagreement indicator without horizontal overflow on desktop or mobile.
- **SC-014**: 100% of frontend network calls for odds and AI analysis go to SportsBoard backend routes only; no DeepSeek key, odds-provider key, or direct provider URL appears in built frontend assets or browser traffic.
- **SC-015**: Team profile validation can report coverage for every expected World Cup participant and explicitly list missing ranking, form, history, player, injury, and style fields before those gaps reach user-facing copy.

## Assumptions

- The first version is educational and informational; it does not support placing bets.
- The primary market for match-level analysis is the soccer three-way result market for regulation time when available; other markets support the interpretation but must not be merged into the primary probability.
- Knockout matches may also show a separate advancement-style interpretation when such a market is available.
- The Odds API is the preferred configurable multi-bookmaker source because it exposes World Cup sport keys, multiple bookmakers, multiple markets, timestamps, and quota headers; ESPN remains the no-key fallback.
- Historical data is used as context and explanation, not as a promise that past patterns will repeat.
- Head-to-head history is treated cautiously because national-team samples are often small and squads change.
- Data source availability, freshness, and licensing will be confirmed during planning before implementation.
- Existing SportsBoard World Cup schedule cards and match detail patterns will remain the entry point for this feature.
- The dashboard continues to use the project's existing default timezone behavior unless a later planning decision changes it.
- AI analysis is generated on demand, not precomputed for every match.
- DeepSeek access is configured on the backend via environment variables, with no frontend exposure of credentials.
- The AI provider may be unavailable or rate-limited, so cached and graceful failure states are part of v1.
