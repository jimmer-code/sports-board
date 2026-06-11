# Data Model: World Cup Odds Analysis

## Overview

The model extends existing schedule events for `sport = "wc"` with optional analysis fields. The base event remains usable without odds or historical data. All analysis fields must carry source and freshness metadata so the frontend can show missing, partial, or stale states without guessing.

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
- `dataQuality`: List of `DataQualityNotice` entities.

**Validation rules**:

- `odds`, `teamContext`, and `analysis` are optional.
- If `odds.freshness.state` is `stale` or `unavailable`, `analysis.confidence` must not be `strong`.
- If the market is a regulation-time three-way market, the draw outcome must be modeled explicitly.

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

**Validation rules**:

- Ranking values must include `rankingFetchedAt`.
- Historical values must include a source label or be marked as curated.
- Missing profiles must not prevent odds display.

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

Represents one source observation for one event and market.

**Fields**:

- `snapshotId`: Stable hash of event id, provider, market, and captured timestamp.
- `eventId`: Related `WorldCupMatch.id`.
- `providerKey`: Source provider key.
- `providerName`: Displayable provider name.
- `sourceKey`: Example: `espn-scoreboard`.
- `marketType`: `three_way_result`, `team_to_advance`, `total_goals`, `handicap`, or `unknown`.
- `marketLabel`: Beginner-readable market label.
- `capturedAt`: Timestamp when SportsBoard captured the payload.
- `sourceUpdatedAt`: Timestamp from source when available.
- `startsAt`: Match kickoff timestamp.
- `outcomes`: List of `MarketOutcome`.
- `overround`: Decimal bookmaker margin when complete.
- `freshness`: `FreshnessState`.
- `rawSourceRef`: Cache key or diagnostic reference, not a betting link.

**Validation rules**:

- Betting links and betslip tracking fields must not be stored in normalized snapshots.
- `three_way_result` requires home, draw, and away outcomes for margin-adjusted probabilities.
- Missing or malformed odds must produce a `DataQualityNotice`, not a failed schedule response.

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
- `secondaryMarkets`: Optional list for future markets.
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

## Entity: AnalysisSignal

Represents one explanation factor.

**Fields**:

- `type`: `market_probability`, `market_movement`, `ranking`, `recent_form`, `world_cup_history`, `head_to_head`, `goals_trend`, `data_quality`, or `responsible_use`.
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

- `code`: `odds_missing`, `odds_stale`, `odds_partial`, `odds_conflict`, `history_missing`, `ranking_stale`, `market_ambiguous`, `source_error`, or `source_limited`.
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
