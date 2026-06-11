# Data Model: World Cup Odds Analysis

## Overview

The model extends existing schedule events for `sport = "wc"` with optional analysis fields. The base event remains usable without odds or historical data. All analysis fields must carry source and freshness metadata so the frontend can show missing, partial, stale, or source-disagreement states without guessing.

## Entity: WorldCupMatch

Represents one scheduled, live, or completed World Cup event already normalized by SportsBoard.

**Fields**:

- `id`: Stable SportsBoard event id, based on the source event id.
- `sport`: Must be `wc`.
- `sourceEventId`: Upstream event id when available.
- `dateKey`: Local sports slate date in the requested timezone.
- `startTime`: ISO timestamp with timezone.
- `time`: Local display time.
- `stage`: Group, round, knockout, final, or source-provided stage label.
- `status`: `upcoming`, `live`, or `final`.
- `homeTeam`: Existing normalized team object.
- `awayTeam`: Existing normalized team object.
- `venue`: Optional venue display string.
- `broadcast`: Optional broadcast list.
- `odds`: Optional `OddsAnalysis` entity.
- `teamContext`: Optional pair of `TeamMatchContext` entities.
- `analysis`: Optional `AnalysisSummary` entity.
- `aiAnalysis`: Optional `AIAnalysisResult` entity, usually returned from the dedicated AI endpoint rather than embedded in every schedule response.
- `dataQuality`: List of `DataQualityNotice` entities.

**Validation rules**:

- `odds`, `teamContext`, and `analysis` are optional.
- If `odds.freshness.state` is `stale` or `unavailable`, `analysis.confidence` must not be `strong`.
- If the market is a regulation-time three-way market, the draw outcome must be modeled explicitly.
- AI analysis must be generated from the current normalized match data, not arbitrary frontend prompt text.

## Entity: TeamProfile

Represents reusable national-team context.

**Fields**:

- `teamId`: Stable internal id, usually FIFA/ESPN abbreviation where possible.
- `displayName`: User-facing team name.
- `shortName`: Compact team name for cards.
- `countryCode`: ISO or source country code when available.
- `flag`: Optional display asset or emoji already supported by metadata.
- `fifaRank`: Current FIFA rank when available.
- `fifaPoints`: Current ranking points when available.
- `rankingFetchedAt`: ISO timestamp for ranking snapshot.
- `group`: Current World Cup group when known.
- `recentForm`: Ordered list of recent match summaries.
- `worldCupHistory`: `WorldCupHistory` entity.
- `headToHead`: Optional list of notable matches against the current opponent.
- `sources`: List of source descriptors.
- `profileCoverage`: `TeamProfileCoverage` entity describing field-level completeness.
- `corePlayers`: Optional list of core-player notes with source freshness.
- `injuries`: Optional list of injury or availability notes with source freshness.
- `styleTags`: Optional list of tactical or stylistic tags.

**Validation rules**:

- Ranking values must include `rankingFetchedAt`.
- Historical values must include a source label or be marked as curated.
- Missing profiles must not prevent odds display.
- Missing or stale player/injury/style facts must become limitations, not generated prose.

## Entity: TeamProfileCoverage

Represents coverage status for a national-team profile.

**Fields**:

- `teamId`: Related `TeamProfile.teamId`.
- `qualifiedStatus`: `qualified`, `expected`, `playoff`, `unknown`, or `not_applicable`.
- `rankingStatus`: `fresh`, `stale`, `missing`, or `planned`.
- `recentFormStatus`: `fresh`, `stale`, `missing`, or `planned`.
- `historyStatus`: `complete`, `partial`, `missing`, or `planned`.
- `corePlayersStatus`: `complete`, `partial`, `missing`, or `planned`.
- `injuryStatus`: `fresh`, `stale`, `missing`, or `planned`.
- `styleStatus`: `complete`, `partial`, `missing`, or `planned`.
- `missingFields`: List of profile fields not safe for user-facing analysis.
- `lastReviewedAt`: ISO timestamp for the coverage review.

**Validation rules**:

- Every expected or qualified World Cup participant must have a coverage entry before release.
- A profile field with status `missing`, `planned`, or stale beyond its freshness window must not be treated as a confident team-strength signal.

## Entity: WorldCupHistory

Represents stable tournament-history context.

**Fields**:

- `appearances`: Number of World Cup appearances when known.
- `bestFinish`: Best historical finish.
- `lastAppearance`: Most recent appearance year.
- `recentFinishes`: Small list of recent tournament finishes.
- `notes`: Optional context notes.
- `confidence`: `high`, `medium`, or `low`.

**Validation rules**:

- Head-to-head and history notes older than three World Cup cycles should default to `low` or `medium` confidence unless clearly relevant.

## Entity: TeamMatchContext

Represents team context for a specific matchup.

**Fields**:

- `side`: `home` or `away`.
- `teamId`: Related `TeamProfile.teamId`.
- `rankLabel`: Beginner-readable ranking text.
- `formLabel`: Recent-form text.
- `historyLabel`: World Cup history text.
- `strengthSignals`: List of `AnalysisSignal`.
- `limitations`: List of data limitations for this team.

**Validation rules**:

- Signals must be phrased as context, not predictions.
- If only one team's context is available, include a limitation notice.

## Entity: OddsSnapshot

Represents one source observation for one event, bookmaker/source, and market. In the enhanced model this is usually a bookmaker market snapshot; the legacy ESPN fallback is represented as a one-provider snapshot.

**Fields**:

- `snapshotId`: Stable hash of event id, provider, market, and captured timestamp.
- `eventId`: Related `WorldCupMatch.id`.
- `providerKey`: Source provider key.
- `providerName`: Displayable provider name.
- `bookmakerKey`: Optional normalized bookmaker key when different from provider key.
- `bookmakerName`: Optional displayable bookmaker name.
- `sourceKey`: Example: `the-odds-api` or `espn-scoreboard`.
- `marketType`: `three_way_result`, `team_to_advance`, `total_goals`, `handicap`, or `unknown`.
- `marketKey`: Provider market key, such as `h2h`, `spreads`, `totals`, `btts`, or `draw_no_bet`.
- `marketLabel`: Beginner-readable market label.
- `capturedAt`: Timestamp when SportsBoard captured the payload.
- `sourceUpdatedAt`: Timestamp from source when available.
- `startsAt`: Match kickoff timestamp.
- `outcomes`: List of `MarketOutcome`.
- `overround`: Decimal bookmaker margin when complete.
- `quotaCost`: Optional provider usage cost metadata from source headers.
- `freshness`: `FreshnessState`.
- `rawSourceRef`: Cache key or diagnostic reference, not a betting link.

**Validation rules**:

- Betting links and betslip tracking fields must not be stored in normalized snapshots.
- `three_way_result` requires home, draw, and away outcomes for margin-adjusted probabilities.
- `handicap` and `total_goals` markets must preserve source point/line values.
- Missing or malformed odds must produce a `DataQualityNotice`, not a failed schedule response.

## Entity: MarketConsensus

Represents a cross-bookmaker aggregate for one event and one comparable market.

**Fields**:

- `eventId`: Related `WorldCupMatch.id`.
- `marketKey`: Provider market key.
- `marketType`: SportsBoard market type.
- `marketLabel`: Beginner-readable market label.
- `sourceKey`: Source aggregate key, usually `the-odds-api`.
- `capturedAt`: Timestamp when SportsBoard captured the aggregate.
- `lastUpdatedAt`: Latest source update across contributing bookmaker markets.
- `bookmakerCount`: Count of bookmakers with usable data for this market.
- `sourceCount`: Count of upstream source families contributing to the aggregate.
- `outcomeCount`: Count of comparable outcomes.
- `outcomes`: List of `MarketConsensusOutcome`.
- `bookmakerMarkets`: Optional compact list of contributing `OddsSnapshot` summaries.
- `favoriteOutcomeKey`: Consensus favorite outcome key when available.
- `favoriteAgreement`: Share of complete bookmaker markets that agree on the favorite.
- `disagreement`: `MarketDisagreement` entity.
- `lineSummary`: Optional `LineSummary` entity for spreads/totals.
- `freshness`: `FreshnessState`.

**Validation rules**:

- Consensus probabilities must aggregate no-vig probabilities, not raw implied probabilities.
- If fewer than two bookmakers contribute, the market must be marked source-limited.
- If line values differ for spreads/totals, the line range must be shown and the market must not imply all bookmakers agree on one point value.

## Entity: MarketConsensusOutcome

Represents one outcome after cross-bookmaker aggregation.

**Fields**:

- `outcomeKey`: `home`, `draw`, `away`, `over`, `under`, `yes`, `no`, or source-specific key.
- `label`: User-facing outcome label.
- `teamId`: Related team id for team outcomes; absent for draw/over/under.
- `point`: Median point/line when the market has line values.
- `pointRange`: Optional `{min, max}` line range.
- `bookmakerCount`: Number of contributing bookmaker prices.
- `meanAmericanOdds`: Optional average American odds for quick scanning.
- `medianAmericanOdds`: Optional median American odds.
- `bestAmericanOdds`: Highest raw American odds observed for the outcome.
- `worstAmericanOdds`: Lowest raw American odds observed for the outcome.
- `meanRawImpliedProbability`: Mean raw implied probability.
- `medianRawImpliedProbability`: Median raw implied probability.
- `meanNoVigProbability`: Mean no-vig probability.
- `medianNoVigProbability`: Median no-vig probability.
- `minNoVigProbability`: Minimum no-vig probability.
- `maxNoVigProbability`: Maximum no-vig probability.
- `noVigProbabilityRange`: Difference between max and min no-vig probability.
- `prices`: Compact list of bookmaker price observations.
- `movement`: Optional `OddsMovement`.

**Validation rules**:

- `medianNoVigProbability` is the preferred headline probability when present.
- Best/worst odds are shown as market range context only, not as calls to action.

## Entity: MarketDisagreement

Represents how clean or conflicted the bookmaker consensus is.

**Fields**:

- `level`: `low`, `medium`, `high`, or `unknown`.
- `maxProbabilityRange`: Largest no-vig probability range among outcomes.
- `favoriteAgreement`: Share of bookmaker markets agreeing with the consensus favorite.
- `bookmakerCount`: Count of contributing bookmakers.
- `message`: Beginner-readable explanation.

**Validation rules**:

- `high` disagreement must create a warning-level data-quality notice.
- Disagreement must reduce or qualify confidence in deterministic and AI analysis.

## Entity: LineSummary

Represents spread/handicap or total-goals line coverage.

**Fields**:

- `pointMedian`: Median line value.
- `pointMin`: Minimum line value.
- `pointMax`: Maximum line value.
- `pointRange`: Difference between max and min.
- `message`: Beginner-readable explanation of line agreement or spread.

**Validation rules**:

- If `pointRange` is non-zero, display it before interpreting price differences.

## Entity: MarketOutcome

Represents one possible market outcome.

**Fields**:

- `outcomeKey`: `home`, `draw`, `away`, `advance_home`, `advance_away`, or source-specific key.
- `label`: User-facing outcome label.
- `teamId`: Related team id for team outcomes; absent for draw.
- `americanOdds`: Source odds when provided in American format.
- `decimalOdds`: Converted decimal odds.
- `rawImpliedProbability`: `1 / decimalOdds`.
- `marginAdjustedProbability`: Normalized probability when all required outcomes are present.
- `noVigProbability`: Alias for margin-adjusted probability in multi-bookmaker markets.
- `point`: Optional handicap or total-goals line.
- `openOdds`: Optional source-provided opening odds.
- `previousOdds`: Optional previous local snapshot odds.
- `movement`: Optional `OddsMovement`.

**Validation rules**:

- Probabilities must be stored as decimals from 0 to 1 and formatted as percentages in the UI.
- `marginAdjustedProbability` must be absent when expected outcomes are incomplete.

## Entity: OddsMovement

Represents change in odds/probability.

**Fields**:

- `baseline`: `previous_snapshot` or `source_open`.
- `baselineCapturedAt`: Timestamp or source-open label.
- `currentProbability`: Current margin-adjusted probability when available.
- `baselineProbability`: Baseline probability.
- `deltaProbabilityPoints`: Difference in percentage points.
- `direction`: `toward`, `away`, or `flat`.
- `favoriteChanged`: Boolean.
- `label`: Beginner-readable movement text.

**Validation rules**:

- Movement must disclose its baseline.
- Do not compare raw probability to margin-adjusted probability.

## Entity: OddsAnalysis

Represents normalized odds plus derived market interpretation for a match.

**Fields**:

- `primaryMarket`: `OddsSnapshot` for the headline market.
- `secondaryMarkets`: Optional list of `MarketConsensus` or `OddsSnapshot` summaries for non-headline markets.
- `markets`: List of `MarketConsensus` entities when multi-market data is available.
- `sourceSummary`: Source and bookmaker coverage summary.
- `favoriteOutcomeKey`: Outcome key with highest margin-adjusted probability.
- `favoriteLabel`: Beginner-readable favorite label.
- `drawRiskLabel`: Draw/uncertainty label for three-way markets.
- `confidence`: `strong`, `moderate`, `slight`, `balanced`, `data_limited`, or `stale`.
- `marketSummary`: One or two sentence plain-language market explanation.
- `beginnerHelp`: Optional glossary labels and short explanations.

**Validation rules**:

- `confidence` must be `balanced` when the top two outcomes are within 5 percentage points.
- `confidence` must be `data_limited` when no margin-adjusted probabilities are available.
- `confidence` must be `stale` when the primary market is stale.
- If `markets` is present, `primaryMarket` should be derived from the best complete three-way result consensus so existing UI paths remain backward-compatible.

## Entity: AnalysisSignal

Represents one explanation factor.

**Fields**:

- `type`: `market_probability`, `market_consensus`, `market_disagreement`, `market_movement`, `ranking`, `recent_form`, `world_cup_history`, `head_to_head`, `goals_trend`, `data_quality`, or `responsible_use`.
- `label`: Short display label.
- `summary`: Beginner-readable sentence.
- `supports`: `home`, `away`, `draw`, `balanced`, or `caution`.
- `confidence`: `high`, `medium`, or `low`.
- `source`: Source label.
- `updatedAt`: Optional source timestamp.

**Validation rules**:

- Signals must not contain betting advice verbs.
- Low-confidence signals must be visually distinct from high-confidence signals.

## Entity: AnalysisSummary

Represents the final UI-ready explanation.

**Fields**:

- `headline`: Plain-language market outlook.
- `confidence`: Same confidence scale as `OddsAnalysis`.
- `marketProbabilityText`: Human-readable probability summary.
- `contextText`: Human-readable football context summary.
- `supportingReasons`: List of `AnalysisSignal`.
- `cautionReasons`: List of `AnalysisSignal`.
- `responsibleUseText`: Required short text when odds are present.
- `noGuaranteeText`: Required reminder that odds are market signals, not guarantees.

**Validation rules**:

- Must include `responsibleUseText` when odds are present.
- Must not use "guaranteed", "lock", "sure win", "must bet", or equivalent wording.

## Entity: DataQualityNotice

Represents source status and limitations.

**Fields**:

- `code`: `odds_missing`, `odds_stale`, `odds_partial`, `odds_conflict`, `market_limited`, `history_missing`, `ranking_stale`, `profile_gap`, `market_ambiguous`, `source_error`, `source_limited`, `provider_not_configured`, or `provider_quota_limited`.
- `severity`: `info`, `warning`, or `error`.
- `message`: User-facing explanation.
- `source`: Source label.
- `updatedAt`: Optional timestamp.
- `action`: Optional user-facing next step, such as "check again closer to kickoff".

**Validation rules**:

- Notices must be shown before or adjacent to the analysis they qualify.
- An `error` severity notice must suppress confident analysis language.

## Entity: FreshnessState

Represents freshness of a source observation.

**Fields**:

- `state`: `fresh`, `stale`, `unavailable`, or `error`.
- `capturedAt`: Timestamp when SportsBoard captured data.
- `ageSeconds`: Age at response construction.
- `freshForSeconds`: Current freshness TTL.
- `staleAfterSeconds`: UI stale threshold.
- `usableUntilSeconds`: Grace window.
- `reason`: Optional source or validation reason.

**State transitions**:

- `fresh` -> `stale` when `ageSeconds > staleAfterSeconds`.
- `fresh` or `stale` -> `unavailable` when the source no longer provides the market and no usable cache remains.
- Any state -> `error` when parsing fails and no previous usable snapshot exists.

## Entity: AIAnalysisPromptContext

Represents the trusted backend-built context sent to the AI provider.

**Fields**:

- `matchId`: Related `WorldCupMatch.id`.
- `dataVersionHash`: Stable hash of the normalized inputs used for this AI request.
- `matchSummary`: Teams, kickoff, stage, venue, and status.
- `oddsSummary`: Current market probabilities, movement, freshness, and data-quality notes.
- `teamContextSummary`: Ranking, history, recent form, head-to-head, and limitation notes.
- `structuredAnalysisSummary`: Existing deterministic `AnalysisSummary`, when available.
- `responsibleUseInstructions`: Required instructions that the output is context only and not betting advice.
- `outputSchema`: Required AI output sections.
- `createdAt`: ISO timestamp.

**Validation rules**:

- Must be constructed on the backend from normalized SportsBoard data.
- Must not include raw sportsbook links, API keys, user-provided prompt text, or hidden frontend input.
- Must include data limitations when odds, history, ranking, or recent form are missing or stale.

## Entity: AIAnalysisRequest

Represents a user-triggered backend request for AI explanation.

**Fields**:

- `requestId`: Stable request id for logging and response correlation.
- `matchId`: Related `WorldCupMatch.id`.
- `dataVersionHash`: Hash of the prompt context inputs.
- `provider`: `deepseek`.
- `model`: Backend-selected model id.
- `status`: `queued`, `running`, `succeeded`, `failed`, `not_configured`, `data_insufficient`, or `cached`.
- `requestedAt`: ISO timestamp.
- `cacheKey`: Local cache key when applicable.

**Validation rules**:

- Requests must fail with `not_configured` when `DEEPSEEK_API_KEY` is missing.
- Duplicate requests for the same `matchId`, `dataVersionHash`, and `model` should reuse cache or in-flight work.

## Entity: AIAnalysisResult

Represents validated AI output returned to the frontend.

**Fields**:

- `matchId`: Related `WorldCupMatch.id`.
- `provider`: `deepseek`.
- `model`: Model id used for generation.
- `generatedAt`: ISO timestamp.
- `cacheStatus`: `miss`, `hit`, `stale`, or `disabled`.
- `dataVersionHash`: Hash of source inputs.
- `summary`: One-sentence plain-language summary.
- `marketView`: Market/odds interpretation.
- `historyAndStrengthView`: History, ranking, strength, and form interpretation.
- `supportingFactors`: List of short plain-language factors.
- `riskFactors`: List of short uncertainty or limitation factors.
- `fanTakeaway`: Casual fan-friendly explanation.
- `dataLimitations`: List of explicitly acknowledged missing, stale, or contradictory inputs.
- `responsibleUseText`: Required non-betting advisory text.

**Validation rules**:

- All required output sections must be present before the result is returned.
- Text must be concise, plain, and suitable for ordinary fans.
- Text must not include "sure win", "must win", "guaranteed", "bet", "wager", "下注", "稳赢", "必胜", or equivalent CTA/recommendation wording.
- If required input data is insufficient, `dataLimitations` must be populated and the result should avoid directional certainty.

## Entity: AIAnalysisCacheEntry

Represents a cached validated AI response.

**Fields**:

- `cacheKey`: Hash of `matchId`, `dataVersionHash`, `model`, and prompt schema version.
- `matchId`: Related `WorldCupMatch.id`.
- `dataVersionHash`: Hash of normalized input data.
- `model`: Model id.
- `promptSchemaVersion`: Version of backend prompt/output schema.
- `createdAt`: ISO timestamp.
- `expiresAt`: ISO timestamp.
- `result`: `AIAnalysisResult`.

**Validation rules**:

- Cache entries must not include `DEEPSEEK_API_KEY`.
- Cache entries must expire when the odds/profile data version changes or the TTL is exceeded.
- Corrupt cache entries should be ignored and regenerated.

## Entity: AIAnalysisError

Represents user-facing failure states.

**Fields**:

- `code`: `not_configured`, `data_insufficient`, `provider_timeout`, `provider_error`, `rate_limited`, `invalid_provider_response`, `unsafe_output`, or `in_progress`.
- `message`: Safe user-facing message.
- `retryable`: Boolean.
- `cacheStatus`: Optional cache state.

**Validation rules**:

- Error messages must not expose API keys, raw provider payloads, stack traces, or hidden prompt text.
- `not_configured` is not retryable by the user until backend configuration changes.
- `in_progress` should keep the frontend button disabled or show the existing loading state.
