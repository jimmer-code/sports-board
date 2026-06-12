# Data Model: World Cup Prediction Database and Score Forecasting

## Overview

The World Cup module stores durable normalized data in a local database. Every provider-backed entity carries source metadata directly or through a linked source record. Missing, stale, or low-confidence data remains visible and must not be converted into confident prose or forecast adjustments.

## Entity: SchemaMigration

Tracks applied database migrations.

**Fields**:

- `version`: Migration identifier, unique.
- `name`: Human-readable migration name.
- `applied_at`: Timestamp when migration committed.
- `checksum`: Migration file hash.

**Validation rules**:

- A migration version can be applied once.
- Checksum mismatch for an applied migration is a blocking error.

**Migration boundary**:

- `001_foundation.sql`: `schema_migrations`, `sync_runs`, `source_records`, and common metadata helpers.
- `002_match_schedule.sql`: `world_cup_teams`, team aliases, `world_cup_matches`, `world_cup_match_teams`, and schedule mapping tables.
- `003_team_profiles.sql`: profile coverage, strength profiles, availability reports, lineup snapshots, and tactical profiles.
- `004_bookmaker_odds.sql`: bookmaker odds snapshots and derived bookmaker market-prior tables.
- `005_predictions_ai.sql`: prediction model inputs, score prediction results, and AI judgement/analysis cache entries.
- `006_polymarket.sql`: initial Polymarket tables when already applied locally.
- `008_polymarket_p2.sql`: expanded Polymarket events, markets, token price snapshots, and mapping candidates for the P2 implementation slice.
- `007_indexes.sql`: indexes needed for local p95 read targets.

Applied migration files must not be edited in later story phases. Schema changes after a migration has been applied use the next numbered migration.

## Entity: SyncRun

Represents one provider sync attempt.

**Fields**:

- `id`: Stable sync run id.
- `provider`: `fifa`, `espn`, `odds_api`, `polymarket_gamma`, `polymarket_clob`, `ranking_provider`, `lineup_provider`, `ai_provider`, or other configured provider key.
- `scope`: `teams`, `schedule`, `bookmaker_odds`, `polymarket_events`, `polymarket_prices`, `rankings`, `injuries`, `lineups`, `tactics`, `predictions`, or `ai_analysis`.
- `status`: `running`, `success`, `partial_success`, `failed`, `skipped`, or `rate_limited`.
- `started_at`: Timestamp.
- `finished_at`: Timestamp when terminal.
- `error_code`: Optional provider or SportsBoard error code.
- `error_message`: Optional sanitized error message.
- `records_seen`: Count of provider records processed.
- `records_inserted`: Count inserted.
- `records_updated`: Count updated.
- `records_deleted`: Count deleted or deactivated.
- `records_unchanged`: Count unchanged by payload hash/version.
- `quota_remaining`: Optional quota count.
- `quota_reset_at`: Optional timestamp.
- `rate_limit_policy`: Optional provider limit summary.
- `request_count`: Count of provider requests in this run.
- `payload_hashes`: Compact list or hash of upstream payload hashes.

**Validation rules**:

- Terminal statuses require `finished_at`.
- Failed and partial-success runs should include `error_code` or `error_message`.
- Provider credentials must never be stored in this table.

## Entity: SourceRecord

Reusable source and freshness metadata.

**Fields**:

- `id`: Stable source record id.
- `provider`: Provider key.
- `source`: Display source name.
- `source_url`: URL when safe and available.
- `retrieval_method`: `official_api`, `licensed_api`, `reviewed_public_page`, `manual_admin_note`, or `unknown`.
- `sync_cadence`: `manual`, `daily`, `hourly`, `minutes`, `event_driven`, or `unknown`.
- `fetched_at`: Timestamp when SportsBoard fetched the payload.
- `source_updated_at`: Timestamp from provider when available.
- `expires_at`: Timestamp after which the record is stale.
- `freshness`: `fresh`, `aging`, `stale`, `unavailable`, `unknown`, or `error`.
- `confidence`: `high`, `medium`, `low`, `unverified`, or `unknown`.
- `raw_payload_hash`: Hash of the source payload or normalized source slice.
- `sync_run_id`: Related `SyncRun.id`.
- `notes`: Optional sanitized notes.

**Validation rules**:

- `raw_payload_hash` must not contain raw provider payload text.
- `source_url` must not include secrets or provider keys.
- `reviewed_public_page` requires a documented terms/robots/rate-limit review before implementation.
- Records with `freshness` of `stale`, `unavailable`, `unknown`, or `error` cannot be used for confident forecast adjustments.

## Entity: WorldCupTeam

Represents a tournament team.

**Fields**:

- `id`: Stable SportsBoard team id.
- `display_name`: Canonical display name.
- `short_name`: Compact name.
- `country_code`: ISO/FIFA-like code when available.
- `aliases`: JSON array or child table of alternative names.
- `fifa_id`: Optional FIFA provider id.
- `espn_id`: Optional ESPN provider id.
- `provider_ids`: Optional provider-id map.
- `group_name`: Current tournament group.
- `qualification_status`: `qualified`, `host`, `playoff`, `unknown`, or `not_applicable`.
- `active`: Whether this record is currently in the tournament field.
- `source_record_id`: Source for the team identity/group state.
- `created_at`: Timestamp.
- `updated_at`: Timestamp.

**Relationships**:

- Has many `WorldCupMatchTeam` rows.
- Has one current `TeamStrengthProfile`.
- Has many `TeamAvailabilityReport`, `TeamLineupSnapshot`, and `TeamTacticalProfile` rows.

**Validation rules**:

- All expected World Cup participants must have a team record and coverage status before release.
- Alias collisions require manual or confidence-scored resolution.

## Entity: TeamStrengthProfile

Represents team strength and historical context.

**Fields**:

- `id`: Stable profile id.
- `team_id`: Related `WorldCupTeam.id`.
- `fifa_rank`: Optional integer.
- `fifa_points`: Optional decimal.
- `elo_rating`: Optional decimal.
- `spi_rating`: Optional decimal.
- `recent_form_summary`: Compact normalized form summary.
- `recent_matches_count`: Count included in form summary.
- `attack_strength`: Optional decimal or label.
- `defense_strength`: Optional decimal or label.
- `xg_for_rate`: Optional decimal when reliable xG data exists.
- `xg_against_rate`: Optional decimal when reliable xG data exists.
- `world_cup_appearances`: Optional integer.
- `best_finish`: Optional string.
- `recent_world_cup_finishes`: Optional normalized list.
- `coverage_status`: `complete`, `partial`, `missing`, `stale`, or `unknown`.
- `source_record_id`: Source metadata.
- `valid_from`: Timestamp.
- `valid_until`: Optional timestamp.

**Validation rules**:

- Ranking/rating fields require source metadata and fetched time.
- xG fields cannot be inferred from plain scores.
- Partial or stale profiles can be displayed but must be marked as limitations.

## Entity: TeamAvailabilityReport

Represents injuries, doubts, suspensions, and returns.

**Fields**:

- `id`: Stable report id.
- `team_id`: Related `WorldCupTeam.id`.
- `match_id`: Optional related match when report is match-specific.
- `player_name`: Player display name.
- `player_id`: Optional provider player id.
- `status`: `out`, `doubtful`, `questionable`, `suspended`, `returning`, `available`, `unknown`, `unavailable`, or `stale`.
- `reason`: Optional sourced reason.
- `expected_return`: Optional sourced return date/text.
- `impact_rating`: `high`, `medium`, `low`, or `unknown`.
- `source_record_id`: Source metadata.
- `valid_from`: Timestamp.
- `valid_until`: Optional timestamp.

**Validation rules**:

- Unknown, unavailable, or stale reports must not be converted into injuries.
- Player-status claims require source metadata.

## Entity: TeamLineupSnapshot

Represents projected or confirmed lineup information.

**Fields**:

- `id`: Stable lineup id.
- `team_id`: Related `WorldCupTeam.id`.
- `match_id`: Related `WorldCupMatch.id`.
- `lineup_type`: `projected` or `confirmed`.
- `formation`: Optional formation string.
- `starters`: Normalized list of players and positions.
- `bench`: Optional normalized list.
- `captain`: Optional player.
- `source_record_id`: Source metadata.
- `confidence`: `high`, `medium`, `low`, or `unknown`.
- `published_at`: Source publication time when available.
- `fetched_at`: SportsBoard fetch time.

**Validation rules**:

- Confirmed lineup should supersede projected lineup for forecast adjustments.
- Projected and confirmed lineups must be visually distinguished.
- Low-confidence projected lineups can be displayed but should not drive strong adjustments.

## Entity: TeamTacticalProfile

Represents tactical style.

**Fields**:

- `id`: Stable tactical profile id.
- `team_id`: Related `WorldCupTeam.id`.
- `match_id`: Optional match-specific tactical note.
- `formation_tendency`: Optional string.
- `style_tags`: Normalized tags, such as `high_press`, `deep_block`, `wide_attack`, `set_piece_threat`, or `transition`.
- `style_summary`: Sourced summary.
- `source_record_id`: Source metadata.
- `coverage_status`: `complete`, `partial`, `missing`, `stale`, or `unknown`.

**Validation rules**:

- Tactical tags require source-backed evidence or a known analytics provider.
- Missing tactics become UI limitations, not model facts.

## Entity: WorldCupMatch

Represents a scheduled, live, or completed World Cup match.

**Fields**:

- `id`: Stable SportsBoard match id.
- `fifa_match_id`: Optional FIFA id.
- `espn_event_id`: Optional ESPN id.
- `provider_ids`: Optional provider-id map.
- `stage`: `group`, `round_of_32`, `round_of_16`, `quarter_final`, `semi_final`, `third_place`, `final`, or provider label.
- `group_name`: Optional group for group-stage matches.
- `venue`: Optional venue.
- `city`: Optional city.
- `start_time_utc`: Kickoff time.
- `start_time_local`: Local display time.
- `timezone`: Display timezone.
- `status`: `scheduled`, `live`, `final`, `postponed`, `abandoned`, `cancelled`, or `unknown`.
- `home_team_id`: Related `WorldCupTeam.id` when mapped.
- `away_team_id`: Related `WorldCupTeam.id` when mapped.
- `home_score`: Optional score.
- `away_score`: Optional score.
- `winner_team_id`: Optional final winner.
- `source_record_id`: Source metadata.
- `data_health`: Rollup label.

**Validation rules**:

- Team mappings require confidence and provider evidence.
- Postponed or moved matches should invalidate stale predictions.

## Entity: WorldCupMatchTeam

Joins teams to matches and stores mapping confidence.

**Fields**:

- `match_id`: Related match.
- `team_id`: Related team.
- `side`: `home`, `away`, `neutral_a`, or `neutral_b`.
- `provider_team_id`: Provider id used for mapping.
- `mapping_confidence`: Decimal 0 to 1.
- `mapping_evidence`: Compact evidence list.

**Validation rules**:

- Low-confidence mappings cannot drive automatic prediction output.

## Entity: BookmakerOddsSnapshot

Represents bookmaker odds, separate from Polymarket.

**Fields**:

- `id`: Stable snapshot id.
- `match_id`: Related `WorldCupMatch.id`.
- `provider`: Odds provider key.
- `bookmaker_key`: Bookmaker key.
- `bookmaker_name`: Display name.
- `market_key`: Provider market key.
- `market_type`: `three_way_result`, `team_to_advance`, `total_goals`, `spread`, or `unknown`.
- `outcomes`: Normalized outcomes and prices.
- `line_value`: Optional total/spread line.
- `raw_implied_probabilities`: Calculated raw implied probabilities.
- `no_vig_probabilities`: Calculated no-vig probabilities when complete.
- `overround`: Optional bookmaker margin.
- `source_record_id`: Source metadata.

**Validation rules**:

- Betting links and betslip fields must not be stored.
- Three-way result needs home/draw/away outcomes for no-vig probabilities.
- Stale odds cannot be used as current market prior without warning.

## Entity: BookmakerMarketPrior

Represents a model-ready summary derived from complete bookmaker odds snapshots.

**Fields**:

- `id`: Stable prior id.
- `match_id`: Related `WorldCupMatch.id`.
- `market_type`: `three_way_result`, `team_to_advance`, `total_goals`, `spread`, or `unknown`.
- `source_snapshot_ids`: Related `BookmakerOddsSnapshot` ids.
- `bookmaker_count`: Number of usable bookmaker markets.
- `outcome_probabilities`: No-vig probabilities by outcome when complete.
- `overround_summary`: Margin summary across contributing bookmakers.
- `line_summary`: Optional total/spread line range.
- `disagreement_level`: `low`, `medium`, `high`, or `unknown`.
- `source_record_id`: Source metadata for the derived prior.
- `created_at`: Timestamp.
- `expires_at`: Expiry timestamp inherited from contributing sources.

**Validation rules**:

- Market priors must be derived from bookmaker odds only, not Polymarket prices.
- Priors with fewer than the required outcomes or stale source snapshots are limited and cannot be used as a current market prior without a warning.

## Entity: PolymarketEvent

Represents a Polymarket event container.

**Fields**:

- `id`: SportsBoard event id.
- `polymarket_event_id`: Gamma event id.
- `slug`: Event slug.
- `title`: Event title.
- `description`: Optional description.
- `category`: Optional category.
- `start_date`: Optional source start date.
- `end_date`: Optional source end date.
- `active`: Boolean.
- `closed`: Boolean.
- `archived`: Boolean.
- `liquidity`: Optional decimal.
- `volume`: Optional decimal.
- `updated_at_source`: Optional source update timestamp.
- `source_record_id`: Source metadata.

**Validation rules**:

- Events organize markets. They are not treated as a single bookmaker-style price.

## Entity: PolymarketMarket

Represents one binary Yes/No Polymarket market.

**Fields**:

- `id`: SportsBoard market id.
- `polymarket_market_id`: Gamma market id.
- `event_id`: Related `PolymarketEvent.id`.
- `slug`: Market slug.
- `condition_id`: Polymarket condition id.
- `question_id`: Optional question id.
- `question`: Market question.
- `clob_token_ids`: Token IDs for outcomes.
- `outcomes`: Outcome labels from Gamma.
- `outcome_prices`: Outcome prices from Gamma.
- `market_category`: SportsBoard classification.
- `sports_market_type`: Source sports market type when available.
- `liquidity`: Optional decimal.
- `volume`: Optional decimal.
- `active`: Boolean.
- `closed`: Boolean.
- `accepting_orders`: Optional boolean.
- `end_date`: Optional timestamp.
- `last_update`: Source update timestamp.
- `source_record_id`: Source metadata.

**Validation rules**:

- A Polymarket market remains binary even when grouped in a multi-market event.
- Exact-score category is allowed only when the actual question/outcomes support it.

## Entity: PolymarketTokenPriceSnapshot

Represents CLOB market data for a token.

**Fields**:

- `id`: Snapshot id.
- `market_id`: Related `PolymarketMarket.id`.
- `token_id`: CLOB token id.
- `outcome_label`: Related outcome.
- `best_bid`: Optional decimal.
- `best_ask`: Optional decimal.
- `midpoint`: Optional decimal.
- `spread`: Optional decimal.
- `last_trade_price`: Optional decimal.
- `orderbook_hash`: Optional orderbook hash.
- `price_history_summary`: Optional summary with window, min, max, last, change.
- `source_record_id`: Source metadata.

**Validation rules**:

- Price snapshots must not imply liquidity when orderbook data is missing.
- Closed or inactive markets remain visible as historical signals, not current signals.

## Entity: MarketMappingCandidate

Represents candidate mapping from Polymarket or bookmaker records to teams/matches.

**Fields**:

- `id`: Candidate id.
- `source_type`: `polymarket_event`, `polymarket_market`, or `bookmaker_market`.
- `source_id`: Source entity id.
- `target_type`: `team`, `match`, `group`, or `tournament`.
- `target_id`: Optional target id.
- `confidence`: Decimal 0 to 1.
- `evidence`: Normalized evidence list, such as alias match, date match, team IDs, group, and market type.
- `status`: `candidate`, `auto_merged`, `manual_approved`, `rejected`, or `needs_review`.
- `created_at`: Timestamp.
- `reviewed_at`: Optional timestamp.

**Validation rules**:

- Low-confidence candidates cannot auto-merge.
- Rejected candidates remain auditable.

## Entity: PredictionModelInputSet

Versioned features used by the deterministic baseline and source-constrained AI judgement.

**Fields**:

- `id`: Input set id.
- `match_id`: Related `WorldCupMatch.id`.
- `model_version`: Model version.
- `input_version_hash`: Hash of normalized inputs.
- `bookmaker_market_prior`: Optional W/D/L probabilities and totals/spread inputs.
- `bookmaker_disagreement`: Optional cross-book disagreement summary used as an AI context signal.
- `polymarket_signal_summary`: Optional separate prediction-market summary and mapping confidence evidence.
- `team_strength_features`: Ratings, rankings, form, attack/defense features.
- `xg_features`: Optional source-backed xG-like features.
- `availability_features`: Injury/suspension/returning-player adjustments.
- `lineup_features`: Projected/confirmed lineup adjustments.
- `tactical_features`: Source-backed tactical adjustments.
- `data_quality_flags`: List of warnings/limitations.
- `ai_context_signals`: Closed list of concrete backend-provided signals AI may cite.
- `minimum_requirements_met`: Boolean.
- `source_record_ids`: Related source records.
- `created_at`: Timestamp.

**Validation rules**:

- If `minimum_requirements_met` is false, no scoreline prediction can be emitted.
- Polymarket signal is stored separately and must not be folded into bookmaker prior without explicit weighting.
- AI prediction calls must use only backend-assembled `PredictionModelInputSet` data plus deterministic baseline output.

## Entity: ScorePredictionResult

Represents the forecast output: deterministic baseline, source-constrained AI judgement when available, and fallback state.

**Fields**:

- `id`: Prediction id.
- `match_id`: Related match.
- `input_set_id`: Related input set.
- `model_version`: Model version.
- `status`: `ready`, `limited`, `data_insufficient`, `invalidated`, or `error`.
- `expected_goals_home`: Optional decimal.
- `expected_goals_away`: Optional decimal.
- `score_matrix_summary`: Top scoreline probabilities and matrix metadata.
- `baseline_primary_scoreline`: Optional deterministic `{home_goals, away_goals, probability}`.
- `baseline_alternative_scorelines`: Ordered deterministic alternatives.
- `ai_status`: `ready`, `not_configured`, `unavailable`, `unsafe`, or `not_requested`.
- `primary_score`: Optional final AI or fallback `{home_goals, away_goals, source, confidence_label}`.
- `upset_score`: Optional AI or fallback upset-watch `{home_goals, away_goals, source, confidence_label}`.
- `reasoning`: Source-cited explanation for the primary score.
- `market_comparison`: Bookmaker and Polymarket comparison generated from stored context.
- `risk_notes`: Data limitations, disagreement, and upset-risk notes.
- `win_draw_loss_probabilities`: Optional home/draw/away probabilities.
- `total_goals_lean`: `over`, `under`, `balanced`, `unavailable`, or source-specific line.
- `market_agreement`: `agree`, `disagree`, `mixed`, `unavailable`, or `unknown`.
- `upset_watch`: Optional model-supported scenario summary with candidate outcome, probability, evidence, and narrative eligibility.
- `impact_notes`: Source-backed injury, lineup, tactics, or market impact notes.
- `warnings`: Data quality warnings.
- `created_at`: Timestamp.
- `expires_at`: Timestamp.

**Validation rules**:

- `data_insufficient` must not contain `primary_score` or `upset_score`.
- `upset_watch` must be derived from model alternatives, market disagreement, or source-backed scenario features.
- Ready predictions require input set minimum requirements.
- If AI is unavailable, `primary_score.source` must identify deterministic baseline fallback and `ai_status` must explain why.
- AI output may select primary/upset scores only from score candidates and signal evidence supplied by the backend; it cannot alter deterministic probabilities or fabricate facts.
- Predictions are invalidated when mapped match, odds, lineup, or key source versions change.

## Entity: AIAnalysisCacheEntry

Represents source-constrained AI judgement and explanation cache.

**Fields**:

- `id`: Cache id.
- `match_id`: Related match.
- `prediction_id`: Related `ScorePredictionResult.id`.
- `input_version_hash`: Hash of explanation input.
- `ai_provider`: Provider key.
- `ai_model`: Model identifier.
- `primary_score`: Optional sanitized AI primary score judgement.
- `upset_score`: Optional sanitized AI upset score judgement.
- `explanation_text`: Sanitized explanation.
- `structured_output`: Optional structured sections, including reasoning, market comparison, risk notes, analyst notes, and upset-watch narrative.
- `safety_status`: `passed`, `rejected`, `provider_error`, or `not_configured`.
- `source_record_id`: Source metadata for AI call.
- `created_at`: Timestamp.
- `expires_at`: Timestamp.

**Validation rules**:

- AI judgement cannot alter deterministic probabilities, source freshness, bookmaker odds, Polymarket facts, injuries, lineups, or tactics.
- AI judgement cannot cite signals absent from backend-provided prediction context.
- Unsafe or malformed output is not displayed.
- Provider keys and raw secrets are never stored.

## State Transitions

### SyncRun

```text
running -> success
running -> partial_success
running -> failed
running -> rate_limited
running -> skipped
```

### SourceRecord Freshness

```text
fresh -> aging -> stale
fresh -> error
unknown -> fresh
unavailable -> fresh
```

### PolymarketMarket

```text
active/open -> active/closed
active/open -> inactive/open
active/open -> archived
```

### ScorePredictionResult

```text
ready -> invalidated
limited -> invalidated
data_insufficient -> ready
ready -> error
```

## Integrity Rules

- Provider-backed tables reference `SourceRecord`.
- Forecast outputs reference `PredictionModelInputSet`.
- AI judgement/explanations reference forecast outputs and cannot exist as standalone forecasts.
- Mapping confidence gates team/match joins for market and prediction use.
- New durable World Cup state is stored in the database, not reusable local JSON files.
