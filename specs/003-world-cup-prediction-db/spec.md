# Feature Specification: World Cup Prediction Database and Score Forecasting

**Feature Branch**: `003-world-cup-prediction-db`

**Created**: 2026-06-12

**Status**: Draft

**Input**: User description: "World Cup Prediction Database & Professional Score Forecasting. Create a new Spec Kit feature that moves World Cup data from local JSON/cache files into a small local database, covers all 48 World Cup teams, schedule, odds, Polymarket markets, team profiles, injuries, lineups, tactics, model inputs, score predictions, AI analysis cache, source freshness, and sync audit status. Use real provider data only, keep provider keys backend-only, avoid betting-product behavior, research professional score models and Polymarket APIs, and generate spec, plan, research, data model, contracts, quickstart, and tasks without large-scale implementation."

## Clarifications

### Session 2026-06-12

- Q: MVP first release scope? -> A: Deliver the full database, provider sync, team coverage, baseline prediction, and detail-panel UI before the first user-visible release; Polymarket remains a P2 enhancement.
- Q: Injury, lineup, and tactical source strategy when no reliable provider exists? -> A: Research and use reliable compliant providers, with a daily backend sync job; no unsupported or prohibited scraping.
- Q: Prediction model first-version complexity and AI role? -> A: Keep deterministic model output as the auditable baseline and fallback, but allow AI to make the final primary/upset score judgement only from stored source-backed context, baseline alternatives, bookmaker priors, Polymarket signals, and explicit data warnings.
- Q: Existing `/api/schedule` and new `/api/world-cup/*` relationship? -> A: Keep `/api/schedule` for the first list/dashboard flow and use `/api/world-cup/*` for World Cup detail, sync, team, and prediction resources.
- Q: Polymarket first-version priority? -> A: Treat Polymarket as a P2 enhancement, not a blocker for the first database and prediction UI release.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Trust The World Cup Data Store (Priority: P1)

As a SportsBoard user opening World Cup match details, I want the page to load World Cup teams, matches, odds, model inputs, and analysis from a durable local data store with visible source and freshness status, so that I can tell whether the information is current enough to trust.

**Why this priority**: This is the foundation for the whole feature. Forecasting and Polymarket signals are only useful if users can see what data exists, where it came from, and whether it is fresh.

**Independent Test**: Can be tested by starting SportsBoard with no existing World Cup database, triggering the World Cup sync/status flow, and confirming the system initializes the data store, reports provider success or provider errors, and returns database-backed World Cup API responses without creating reusable local sample data.

**Acceptance Scenarios**:

1. **Given** the local World Cup data store does not exist, **When** SportsBoard starts or the World Cup module is first accessed, **Then** the system can initialize the required schema and expose a sync/status response.
2. **Given** a provider returns current World Cup data, **When** a sync runs, **Then** source, source URL, fetched time, expiry time, freshness, confidence, payload hash, and changed-record counts are persisted with the normalized records.
3. **Given** a provider key is unavailable, expired, or quota-limited, **When** the user views the World Cup panel, **Then** the UI shows the real provider error or unavailable state rather than substituting sample data.
4. **Given** a sync fails after partially updating one provider area, **When** the user opens sync history, **Then** the failed provider, error message, rate-limit or quota metadata when available, and changed-record count are auditable.

---

### User Story 2 - Maintain All 48 Team Profiles Safely (Priority: P1)

As a World Cup viewer, I want every tournament team to have a profile shell with official identifiers, group and schedule links, ratings, recent form, history, players, injuries, lineups, and tactics marked by availability, so that missing information is visible instead of invented.

**Why this priority**: The prediction model and UI need complete coverage over the 48-team tournament field, but the feature must never fabricate injuries, lineups, or tactical claims.

**Independent Test**: Can be tested by loading the team API and verifying that every expected World Cup team has a profile record, source coverage status for each profile domain, and explicit `unknown`, `unavailable`, or `stale` values where reliable sources are missing.

**Acceptance Scenarios**:

1. **Given** official team and schedule sources are available, **When** the team sync runs, **Then** each World Cup team has stable internal IDs, aliases, FIFA/ESPN/provider IDs when available, group assignment, and schedule relationships.
2. **Given** team strength sources are available, **When** a profile is viewed, **Then** FIFA ranking, Elo or SPI-like rating, recent results, attack/defense strength, and World Cup history show source attribution and freshness.
3. **Given** player, injury, lineup, or tactical information lacks a reliable source, **When** a match detail is rendered, **Then** the UI shows unknown or unavailable state and excludes that field from confident prediction adjustments.
4. **Given** a confirmed lineup arrives close to kickoff, **When** the lineup sync updates the database, **Then** the match detail distinguishes projected lineup from confirmed lineup and records the source and fetched time.

---

### User Story 3 - Produce Source-Constrained AI Score Forecasts (Priority: P1)

As a viewer comparing a match, I want SportsBoard to show a traceable AI score judgement constrained by statistical model inputs and source-backed market/team context, so that I can see the primary score, possible upset score, baseline model view, outcome probabilities, and data quality warnings.

**Why this priority**: Professional score forecasting is the headline value of this version, and it must be grounded in auditable inputs instead of free-form unsupported prediction.

**Independent Test**: Can be tested by selecting a match with sufficient current odds, team strength, freshness metadata, and optional Polymarket signals, requesting the prediction, and confirming the response contains AI primary/upset scores, baseline model inputs, expected goals, score matrix alternatives, probabilities, market comparison, risk notes, source citations, and no guarantee or betting advice wording.

**Acceptance Scenarios**:

1. **Given** sufficient current odds, team strength, and freshness metadata, **When** the prediction API runs, **Then** it returns an AI primary score judgement, possible upset score, deterministic baseline scoreline and alternatives, win/draw/loss probabilities, total-goals lean, market agreement/disagreement, risk notes, source citations, and data quality warnings.
2. **Given** only partial model inputs are available, **When** the prediction API runs, **Then** the output labels the forecast as limited and excludes unavailable features from adjustments.
3. **Given** required minimum data is stale, missing, contradictory, or unmapped, **When** the prediction API runs, **Then** it returns `data_insufficient` and does not invent a scoreline.
4. **Given** AI analysis is enabled, **When** the prediction is generated, **Then** AI may choose the final primary score and possible upset score only from the closed prediction context assembled by the backend, and it must not invent injuries, lineups, tactics, odds, Polymarket facts, probabilities, or unsupported score evidence.
5. **Given** the AI provider is not configured, rate-limited, or fails safety validation, **When** the prediction API runs, **Then** the response falls back to the deterministic baseline score output and labels `aiStatus` as `not_configured`, `unavailable`, or `unsafe`.

---

### User Story 4 - Use Polymarket As A Separate Prediction-Market Signal (Priority: P2)

As a viewer, I want Polymarket markets related to World Cup teams and matches to appear as a separate prediction-market signal with mapping confidence, so that I can compare it with bookmaker odds without confusing the two sources.

**Why this priority**: Polymarket can add useful market context, but its binary market structure differs from sportsbook odds and must not be forced into exact-score or match-winner assumptions.

**Independent Test**: Can be tested by syncing official Polymarket public API results for World Cup-related events and confirming markets are classified, stored, mapped with confidence, and displayed separately from bookmaker odds.

**Acceptance Scenarios**:

1. **Given** Polymarket World Cup events and markets are discoverable through official public APIs, **When** sync runs, **Then** the system stores event slug, market slug, condition ID, token IDs, question, outcomes, outcome prices, liquidity, volume, active/closed status, end date, last update, and price-history summary.
2. **Given** a Polymarket event contains multiple binary markets, **When** it is normalized, **Then** each binary Yes/No market is stored separately and the event is treated as an organizer, not as a single bookmaker-style market.
3. **Given** a Polymarket market appears to reference a team or match ambiguously, **When** mapping confidence is below the auto-merge threshold, **Then** the market remains unmerged and visible only as a low-confidence candidate.
4. **Given** no exact-score market exists for a match, **When** the UI renders prediction-market signals, **Then** it does not imply exact-score coverage exists.

---

### User Story 5 - Inspect Data Health, Inputs, And Forecasts In The Existing Detail Panel (Priority: P1)

As a SportsBoard user, I want the current World Cup detail panel to add data health, model inputs, bookmaker odds, injuries/lineups/tactics, and score prediction sections, with Polymarket added when the P2 integration is enabled, so that the new feature feels like an evolution of the existing dashboard rather than a separate product.

**Why this priority**: The information must be usable in the existing SportsBoard workflow, with clear freshness and source labels on desktop and mobile.

**Independent Test**: Can be tested by opening a World Cup match detail panel after database-backed sync and verifying all first-release sections render, source/freshness labels are visible, and the same state is preserved in both modern `src/` and fallback `public/` frontends when the project still requires both.

**Acceptance Scenarios**:

1. **Given** database-backed match data exists, **When** the user opens a match detail panel, **Then** the panel shows data health, model inputs, bookmaker odds, injury/lineup/tactics, and score prediction sections without adding betting calls to action; Polymarket appears only when the P2 signal integration is available.
2. **Given** a source is stale or unavailable, **When** the section renders, **Then** freshness and data-quality warnings are visible before forecast interpretation.
3. **Given** the project still ships both `src/` and `public/` frontend variants, **When** UI changes are made, **Then** the fallback stays behaviorally consistent with the primary UI.
4. **Given** the user opens the panel on mobile, **When** long source labels or market questions appear, **Then** text wraps without overlapping controls or cards.

---

### User Story 6 - Keep SportsBoard Educational And Credential-Safe (Priority: P3)

As the product owner, I want provider keys to remain backend-only and all wording to avoid betting-product behavior, so that SportsBoard remains an informational sports dashboard.

**Why this priority**: Odds, Polymarket prices, and forecasts create safety and trust risk if the product nudges betting or exposes credentials.

**Independent Test**: Can be tested by reviewing built frontend assets, browser network calls, API responses, and UI copy for direct provider keys, direct provider URLs that require keys, betting calls to action, guarantee language, affiliate links, or wager instructions.

**Acceptance Scenarios**:

1. **Given** provider credentials are configured, **When** the frontend loads and calls World Cup APIs, **Then** all provider traffic flows through SportsBoard backend routes and no provider key appears in frontend assets or browser network calls.
2. **Given** odds or prediction-market prices are displayed, **When** the user reads the panel, **Then** copy describes them as market signals, not guarantees or betting advice.
3. **Given** a prediction output is generated, **When** the safety validator checks the response, **Then** guarantee wording, wager instructions, and affiliate-style language are rejected or replaced with a safe failure state.

### Edge Cases

- The local database file is missing, locked, corrupted, or on an unwritable path.
- A migration has already run locally but a later migration is partially applied.
- A provider returns a changed team name, duplicate alias, or conflicting provider ID.
- The 48-team field changes only in metadata while old local records still exist.
- A match is postponed, abandoned, moved, or remapped to a different provider event ID.
- Provider payloads are fresh but disagree on kickoff time, team IDs, or market status.
- Bookmaker odds are current but Polymarket markets are closed, inactive, illiquid, or unmapped.
- Polymarket exposes tournament winner or group-winner markets but no match winner or exact-score markets.
- A binary market question refers to "advance", "beat", or "win the group" and could be confused with a different market category.
- Injury, suspension, projected lineup, confirmed lineup, or tactical source is missing or stale.
- A daily availability sync runs before a late injury or lineup update appears; the UI must show the stored freshness and not imply live confirmation.
- A confirmed lineup arrives after a forecast was cached.
- Model inputs produce a score matrix but data quality is too low for a primary pick.
- The score matrix gives many near-tied scorelines and the primary pick is not meaningfully separated.
- The market prior and model-derived team-strength view materially disagree.
- AI prediction service is unavailable, rate-limited, or returns unsafe wording.
- A local run lacks provider credentials or has exhausted quota.
- The detail panel is opened from static fallback assets while `src/` has newer UI behavior.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST create and maintain a durable local World Cup data store for World Cup module data only.
- **FR-002**: The system MUST initialize or migrate the World Cup schema on first local use without requiring hand-created tables.
- **FR-003**: The system MUST stop writing new World Cup persistent data as reusable local JSON data and MUST use the database as the durable store for teams, matches, odds, prediction markets, model inputs, forecasts, AI judgement/analysis cache, and sync status.
- **FR-004**: Every provider-backed record MUST store source, source URL when available, fetched time, expiry time, freshness state, confidence, and raw payload hash or equivalent payload identity.
- **FR-005**: Every sync attempt MUST be auditable with provider, sync area, start/end time, status, error details, records changed, and quota or rate-limit metadata when available.
- **FR-006**: The system MUST represent all 48 World Cup teams with base identity, aliases, FIFA/ESPN/provider IDs when available, group, schedule relationships, and profile coverage status.
- **FR-007**: The system MUST represent team-strength inputs including FIFA ranking, Elo or SPI-like rating, recent results, attack/defense strength, and World Cup history when reliable sources are available.
- **FR-008**: The system MUST represent core players, injuries, doubtful status, suspensions, returns, projected lineups, confirmed lineups, formation, tactical tags, and style notes only when backed by reliable sources.
- **FR-009**: The system MUST mark missing or stale injuries, lineups, tactics, and player notes as `unknown`, `unavailable`, or `stale` and MUST NOT generate those facts.
- **FR-010**: The score prediction MUST be produced from a backend-assembled, source-backed context that includes stored model inputs, deterministic baseline output, bookmaker market priors, team-strength/availability states, Polymarket signals when available, and data warnings; AI MUST NOT receive arbitrary frontend prompt text.
- **FR-011**: The prediction output MUST include AI primary score judgement, possible upset score, deterministic baseline expected goals, scoreline probability matrix summary, baseline primary scoreline, top alternative scorelines, win/draw/loss probabilities, total-goals lean, market agreement/disagreement, risk notes, source citations, and data-quality warnings.
- **FR-012**: The prediction API MUST return `data_insufficient` without a scoreline when minimum required inputs are missing, stale, contradictory, or below confidence thresholds.
- **FR-013**: AI judgement MAY choose the final primary score and possible upset score from the closed prediction context, but MUST NOT invent probabilities, injuries, lineups, tactical facts, odds, Polymarket markets, source freshness, or unsupported score evidence; if the AI provider is unavailable or unsafe, deterministic baseline output MUST be used as fallback with explicit `aiStatus`.
- **FR-014**: The system MUST store AI prediction/analysis cache entries with input/model version identity, freshness, source metadata, safety validation status, and expiry.
- **FR-015**: The system MUST use Polymarket official public APIs for market/event discovery and CLOB market data in the default implementation plan.
- **FR-016**: The system MUST NOT implement page scraping for Polymarket as part of this feature unless a later plan explicitly documents terms, robots, rate limits, and compliance risk.
- **FR-017**: The system MUST classify Polymarket markets separately from bookmaker odds as prediction-market signals.
- **FR-018**: The system MUST support Polymarket market categories for World Cup group winner, reach round of 16 or advance, match winner or will X beat Y, tournament winner, and exact score only when a real exact-score market exists.
- **FR-019**: For each Polymarket market, the system MUST store slug, condition ID, token IDs, question, outcomes, outcome prices, liquidity, volume, active/closed status, end date, last update, and price-history summary when available.
- **FR-020**: Team and match mapping for Polymarket MUST include mapping evidence and confidence score; low-confidence candidates MUST NOT auto-merge.
- **FR-021**: Backend APIs MUST expose database-driven World Cup team, match, prediction, and sync/status resources.
- **FR-022**: The first World Cup detail-panel release MUST add data health, model inputs, bookmaker odds, injuries/lineups/tactics, AI comprehensive score prediction, deterministic baseline, and AI analyst/upset-watch sections while preserving the current SportsBoard visual language; Polymarket signals appear after the P2 integration is implemented and enabled.
- **FR-023**: The UI MUST show source and freshness labels for team profiles, bookmaker odds, injuries, lineups, tactics, model inputs, forecasts, AI analysis, and Polymarket signals when the P2 integration is enabled.
- **FR-024**: If both primary and fallback frontend surfaces remain in the project, UI behavior and copy MUST stay synchronized across both.
- **FR-025**: Provider keys MUST be read and used only by backend code and MUST NOT appear in frontend code, browser requests, build output, local docs, or API responses.
- **FR-026**: The product MUST NOT include betting calls to action, wager instructions, guaranteed predictions, affiliate links, or copy that frames SportsBoard as a betting product.
- **FR-027**: The system MUST preserve the existing World Cup schedule experience and degrade gracefully when new database-backed data is unavailable.
- **FR-028**: Bookmaker odds snapshots and derived no-vig bookmaker market priors MUST be stored, refreshed, exposed, and modeled separately from Polymarket prediction-market signals.
- **FR-029**: Injury, lineup, and tactical data MUST come from compliant reliable providers or explicitly reviewed public sources, SHOULD be refreshed by a daily backend sync job in the first implementation, and MUST NOT use scraping from sources whose terms or robots policy prohibit automated access.
- **FR-030**: The first UI integration MUST keep `/api/schedule` as the dashboard/list source while using `/api/world-cup/*` for World Cup detail, team, sync, and prediction data.

### Key Entities *(include if feature involves data)*

- **WorldCupDataStore**: Durable local store, schema version, migration status, and module-scoped database metadata.
- **SyncRun**: One provider sync attempt with timing, provider area, status, errors, records changed, quota/rate-limit metadata, and payload identity.
- **SourceRecord**: Source attribution, retrieval method, sync cadence, and freshness metadata attached to normalized records.
- **WorldCupTeam**: Tournament team identity, aliases, provider IDs, group, and schedule relationships.
- **TeamStrengthProfile**: Rankings, ratings, recent results, attack/defense strength, and World Cup history.
- **TeamAvailabilityReport**: Injuries, doubtful status, suspensions, returns, source state, and confidence.
- **TeamLineupSnapshot**: Projected or confirmed starters, bench, formation, role notes, source, confidence, and freshness.
- **TeamTacticalProfile**: Tactical tags, style description, formation tendencies, and source confidence.
- **WorldCupMatch**: Scheduled, live, or final World Cup event with provider IDs, teams, stage, venue, status, and data-health rollup.
- **BookmakerOddsSnapshot**: Bookmaker odds data stored separately from Polymarket signals.
- **BookmakerMarketPrior**: Model-ready no-vig market probabilities derived from complete bookmaker odds snapshots, never from Polymarket prices.
- **PolymarketEvent**: Event container discovered from Polymarket with associated binary markets.
- **PolymarketMarket**: Binary Yes/No market with condition ID, token IDs, outcomes, prices, liquidity, volume, and lifecycle status.
- **MarketMappingCandidate**: Evidence and confidence for linking provider markets to SportsBoard teams or matches.
- **PredictionModelInputSet**: Versioned, source-tracked features used by the forecasting model.
- **ScorePredictionResult**: Source-constrained AI judgement, deterministic baseline probabilities, score matrix summary, selected scorelines, impact notes, risk notes, and warnings.
- **AIAnalysisCacheEntry**: Cached AI judgement/explanation derived from backend-assembled prediction context and validated for safety.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A clean local run can initialize the World Cup schema and return World Cup sync/status API output without manual database setup.
- **SC-002**: 100% of provider-backed World Cup records exposed through new APIs include source and freshness metadata.
- **SC-003**: 100% of sync attempts record auditable status, provider, changed-record count, and error details when failures occur.
- **SC-004**: Team coverage validation reports a profile shell for all 48 World Cup teams and field-level coverage status for rankings, ratings, form, history, players, injuries, lineups, and tactics.
- **SC-005**: 0 user-facing injury, lineup, tactical, or player-status statements are shown without source metadata and confidence state.
- **SC-006**: 100% of AI score judgements are generated from backend-assembled stored inputs, deterministic baseline output, bookmaker priors, source-backed team context, Polymarket signals when available, and explicit data warnings; deterministic baseline output is used when AI is unavailable or unsafe.
- **SC-007**: 100% of insufficient-data prediction requests return `data_insufficient` without a fabricated scoreline.
- **SC-008**: For matches with sufficient inputs, the prediction response includes AI primary score, possible upset score, deterministic baseline scoreline, alternatives, win/draw/loss probabilities, total-goals lean, bookmaker view, Polymarket view, risk notes, impact notes, and warnings.
- **SC-009**: When the P2 Polymarket integration is implemented and enabled, Polymarket signals are displayed separately from bookmaker odds in 100% of reviewed World Cup detail panels.
- **SC-010**: 100% of low-confidence Polymarket mapping candidates remain unmerged until reviewed or improved by stronger evidence.
- **SC-011**: 0 provider keys appear in frontend source, build output, browser network calls, API responses, or generated documentation.
- **SC-012**: 0 reviewed screens include betting calls to action, wager instructions, guaranteed-outcome wording, or affiliate links.
- **SC-013**: Desktop and mobile World Cup detail panels show all first-release sections without text overlap or horizontal overflow in representative viewports.
- **SC-014**: Local cached database reads for team list, match list, match detail, and cached prediction detail have p95 under 100ms on a local development machine with the 48-team/104-match data set.
- **SC-015**: 100% of AI-generated primary/upset scores, reasoning, market comparison, and risk notes cite concrete backend-provided signals and cannot introduce unsupported facts, guarantee language, hidden provider data, or altered model probabilities/data-quality warnings.

## Assumptions

- The feature is scoped to the World Cup module and does not migrate other SportsBoard sports to database storage.
- SQLite is evaluated during planning as the preferred local single-user database, but the specification only requires a durable local data store.
- Existing real provider caches may exist locally, but new durable World Cup feature state belongs in the database.
- Official FIFA pages remain the primary source for tournament teams, schedule, and grouping where available.
- ESPN and configured odds providers remain backend-only sources for schedule and bookmaker odds where the current project already supports them.
- Polymarket public APIs are used only for read-only market data; SportsBoard will not trade, place orders, or link users to trading flows. Polymarket is P2 and does not block the first database-backed prediction UI release.
- Team injuries, lineups, and tactics may be unavailable for some teams until close to kickoff; unavailable data is an acceptable and visible state. The first implementation prefers compliant provider APIs and daily backend sync over unsupported webpage scraping.
- The first implementation may use the deterministic baseline as the fallback and as the main AI context, then improve calibration after enough historical backtest data is available.
