# Contract: World Cup Detail Panel UI

## Scope

The existing SportsBoard World Cup match detail panel gains database-backed sections for data health, model inputs, bookmaker odds, injuries/lineups/tactics, AI comprehensive score judgement, deterministic baseline model view, and optional AI analyst explanation. Polymarket signals are shown as a separate P2 prediction-market signal when official API sync and mapping are available. The feature must preserve the current dashboard visual language and must not introduce betting-product behavior.

## Detail Panel Sections

### 1. Data Health

Required content:

- Overall freshness label.
- Last successful sync time.
- Provider status list.
- Warnings for stale, unavailable, conflicting, low-confidence, or unmapped data.
- Link or control to refresh when implemented through backend sync API.

States:

- `fresh`
- `partial`
- `stale`
- `unavailable`
- `provider_error`

### 2. Model Inputs

Required content:

- Bookmaker market prior summary when available.
- Expected-goals inputs and model version.
- Team-strength ratings/form inputs.
- Included/excluded injury, lineup, and tactical adjustments.
- Data-quality warnings that affect forecast confidence.

Rules:

- Show unavailable fields as unavailable; do not hide them if they explain a limited forecast.
- Do not show raw provider secrets, raw payloads, or credential-bearing URLs.

### 3. Polymarket Signals

P2 requirement: this section is shown when official API sync and mapping are implemented; otherwise it uses a neutral unavailable state.

Required content:

- Separate label: "Prediction-market signal".
- Event and market question.
- Market category: group winner, advance/reach round of 16, match winner, tournament winner, exact score when real, or other.
- Yes/No outcomes and prices when available.
- Liquidity, volume, active/closed status, last update, and price-history summary.
- Mapping confidence and mapping warnings.

Rules:

- Do not mix Polymarket prices into bookmaker odds displays.
- Do not imply exact-score coverage unless a real exact-score market is mapped.
- Do not include trading, betting, or wager calls to action.

### 4. Injuries, Lineups, And Tactics

Required content:

- Team-by-team availability status.
- Player status only when sourced.
- Projected lineup and confirmed lineup clearly separated.
- Formation and tactical tags only when sourced.
- Unknown/unavailable/stale states when source coverage is missing.

Rules:

- No generated injury, starter, formation, or tactical fact may appear without source metadata.
- Confirmed lineup should visually supersede projected lineup.

### 5. AI Comprehensive Score Prediction

Required content:

- Prediction status: `ready`, `limited`, `data_insufficient`, `error`, or `not_configured`.
- AI status: `ready`, `not_configured`, `unavailable`, `unsafe`, or `not_requested`.
- Primary AI score judgement only when status permits, with deterministic baseline fallback clearly labeled when AI is unavailable.
- Possible upset score when supported by backend-provided score candidates and source signals.
- Deterministic model baseline scoreline, expected goals, and top alternative scorelines.
- Bookmaker view and disagreement summary.
- Polymarket view and mapping/availability status.
- Win/draw/loss probabilities.
- Total-goals lean.
- Injury/lineup/tactics impact notes.
- AI reasoning and risk notes with concrete source-backed signals.
- Data-quality warnings.

Rules:

- `data_insufficient` state shows no picked primary or upset score.
- AI score and upset-watch copy must be tied to stored model alternatives, market disagreement, Polymarket signals, or source-backed scenario inputs.
- AI must not introduce injuries, lineups, tactics, odds, Polymarket markets, or probabilities that are absent from the backend payload.
- Use probabilistic wording.
- No guarantee wording or betting advice.

## API Flow

- The first release keeps the dashboard/list flow on the existing `/api/schedule` route.
- Opening a World Cup match detail calls `/api/world-cup/matches/{matchId}` for database-backed detail enrichment.
- Prediction sections call `/api/world-cup/matches/{matchId}/prediction` and optional `/api/world-cup/matches/{matchId}/prediction/explanation`.
- Polymarket UI reads from World Cup detail data only after the P2 sync/mapping tasks are implemented.

## Empty And Error States

- Provider not configured: show unavailable provider status and keep schedule usable.
- Provider quota/rate limit: show rate-limited status and last fresh/stale data if available.
- Database not ready: show World Cup data unavailable with retry/status action.
- Prediction not available: show `data_insufficient` reasons.
- AI explanation not configured: hide explanation action or show neutral unavailable state.

## Responsive Requirements

- Long market questions wrap within the panel.
- Source labels and timestamps wrap or truncate with accessible title text.
- Tables collapse to stacked rows on narrow screens.
- No section text may overlap match controls, score rows, or cards.

## Copy Safety

Allowed wording:

- "Market signal"
- "Model estimate"
- "Forecast"
- "Data unavailable"
- "This is not a guarantee"

Disallowed wording:

- Calls to place a bet.
- Guaranteed or certain outcome language.
- Affiliate or promotional copy.
- Instructions about wager sizing or betting strategy.

## Fallback Frontend Parity

While both frontend locations exist:

- `src/variant-d.jsx` and `public/variant-d.jsx` expose the same sections and states.
- `src/variant-d.css` and `public/variant-d.css` keep matching layout behavior.
- `src/metadata.jsx` and `public/metadata.jsx` stay consistent for World Cup team metadata.
