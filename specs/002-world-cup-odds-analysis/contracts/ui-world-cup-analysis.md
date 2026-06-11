# Contract: World Cup Analysis UI

## Surfaces

V1 uses existing SportsBoard surfaces:

- World Cup event cards in the main schedule list.
- Hero card when a World Cup match is promoted.
- Detail panel opened from a World Cup event.

No separate betting page, sportsbook page, or wager flow is introduced.

## Event Card Requirements

For `wc` events, cards may show compact analysis badges when data is available:

- Odds state badge: `Consensus odds`, `Market odds`, `Odds stale`, `No odds`, `Balanced market`, or `Source split`.
- Favorite summary: short text such as `Consensus favors Mexico`, `Market favors Mexico`, or `Balanced`.
- Data-quality hint when stale, partial, or unavailable.

Cards must remain useful without odds. Missing odds must not hide the match.

## Detail Panel Layout

The World Cup detail panel should show analysis in this order:

1. Match status and kickoff details from the existing panel.
2. Market intelligence summary: consensus favorite, bookmaker count, market count, and disagreement label.
3. Consensus probability rows for home, draw, away when the three-way market is complete; show mean/median no-vig and range when multi-bookmaker data exists.
4. Secondary market cards for handicap/spread, total goals, and additional soccer markets when available.
5. Movement label with baseline, such as `since last snapshot`, `since open`, or `since consensus snapshot`.
6. Football context explanation: rankings, recent form, history, head-to-head if useful.
7. Data quality strip with source, last updated time, fallback/quota state, and disagreement notices.
8. AI Analysis button and result panel.
9. Responsible-use notice.

## Probability Display Rules

- Show percentages rounded to whole percentages on compact cards.
- Show one decimal place in detail view when space allows.
- Label three-way soccer markets as `90-minute result`.
- Include draw as a first-class outcome for three-way markets.
- If margin-adjusted probabilities are unavailable, label shown values as `raw implied probability`.
- If multi-bookmaker consensus is available, label headline values as `median no-vig consensus` and show mean/range as secondary context.
- For handicap/spread and total-goals markets, show line or point ranges before price ranges.
- Do not visually imply probabilities sum to 100 unless margin adjustment was possible.

## Confidence Labels

Allowed labels:

- `Strong favorite`
- `Moderate favorite`
- `Slight favorite`
- `Balanced`
- `Data limited`
- `Stale`

Rules:

- `Balanced` when top two adjusted outcomes are within 5 percentage points.
- `Data limited` when odds are incomplete or only weak context is available.
- `Stale` when current-market source is stale.
- Never use `sure`, `guaranteed`, `lock`, or `must win`.

## Data Quality Display Rules

- Stale odds must be visible before the user reads any confident market summary.
- Missing odds should show a neutral empty state: `No current odds available. Check again closer to kickoff.`
- One-provider odds should include a light limitation note.
- Conflicting bookmakers or sources should produce a warning and avoid strong confidence.
- Provider not configured, quota-limited, or stale-cache fallback states should be visible but must not block schedule display.

## Responsible-Use Text

Required whenever odds are visible:

`Odds are market signals for context, not betting advice. Football outcomes are uncertain.`

If responsible gambling resources are shown for a US audience, use neutral help/resource placement and avoid any sportsbook CTA.

## AI Analysis Button And Result Panel

Placement:

- Show the `AI Analysis` button inside the World Cup match detail panel after deterministic odds/history/context sections.
- Do not show the button on non-World-Cup events.
- Do not create a separate AI page.

States:

- `idle`: Button enabled when enough match detail data exists.
- `loading`: Button disabled, visible loading state, no duplicate clicks.
- `success`: Show AI result sections.
- `cached`: Show result with a subtle cached/freshness label.
- `not_configured`: Show a backend-configuration message; do not show retry as a user-fixable action.
- `data_insufficient`: Explain which context is missing and that the AI should not invent facts.
- `failed`: Show retryable failure message.

Result sections:

- One-sentence summary.
- Market/odds interpretation.
- Source agreement or disagreement and market coverage.
- History and strength interpretation.
- Main supporting factors.
- Main risks or uncertainties.
- Plain-language fan takeaway.

Wording rules:

- The result should sound like a casual sports explainer, not a professional betting report.
- The result should explain bookmaker consensus, disagreement, market type differences, and movement before it discusses team history.
- The UI must not render provider output containing "sure win", "guaranteed", "must bet", "下注", "稳赢", "必胜", or equivalent advice/guarantee language.
- The result must preserve responsible-use text near or inside the AI panel.

## Accessibility and Responsive Requirements

- Analysis text must not overlap match score, team names, or controls on mobile or desktop.
- Probability rows must remain readable without horizontal scrolling for the three primary outcomes.
- Data-quality labels must not rely on color alone.
- Buttons and expandable help content must have accessible labels.
- The AI Analysis button must remain reachable by keyboard and expose loading/disabled state accessibly.
