# Contract: World Cup Analysis UI

## Surfaces

V1 uses existing SportsBoard surfaces:

- World Cup event cards in the main schedule list.
- Hero card when a World Cup match is promoted.
- Detail panel opened from a World Cup event.

No separate betting page, sportsbook page, or wager flow is introduced.

## Event Card Requirements

For `wc` events, cards may show compact analysis badges when data is available:

- Odds state badge: `Market odds`, `Odds stale`, `No odds`, or `Balanced market`.
- Favorite summary: short text such as `Market favors Mexico` or `Balanced`.
- Data-quality hint when stale, partial, or unavailable.

Cards must remain useful without odds. Missing odds must not hide the match.

## Detail Panel Layout

The World Cup detail panel should show analysis in this order:

1. Match status and kickoff details from the existing panel.
2. Market probability summary.
3. Probability row/table for home, draw, away when the market is complete.
4. Movement label with baseline, such as `since last snapshot` or `since open`.
5. Football context explanation: rankings, recent form, history, head-to-head if useful.
6. Data quality strip with source and last updated time.
7. AI Analysis button and result panel.
8. Responsible-use notice.

## Probability Display Rules

- Show percentages rounded to whole percentages on compact cards.
- Show one decimal place in detail view when space allows.
- Label three-way soccer markets as `90-minute result`.
- Include draw as a first-class outcome for three-way markets.
- If margin-adjusted probabilities are unavailable, label shown values as `raw implied probability`.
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
- Conflicting sources, when multi-source support exists later, should produce a warning and avoid strong confidence.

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
- History and strength interpretation.
- Main supporting factors.
- Main risks or uncertainties.
- Plain-language fan takeaway.

Wording rules:

- The result should sound like a casual sports explainer, not a professional betting report.
- The UI must not render provider output containing "sure win", "guaranteed", "must bet", "下注", "稳赢", "必胜", or equivalent advice/guarantee language.
- The result must preserve responsible-use text near or inside the AI panel.

## Accessibility and Responsive Requirements

- Analysis text must not overlap match score, team names, or controls on mobile or desktop.
- Probability rows must remain readable without horizontal scrolling for the three primary outcomes.
- Data-quality labels must not rely on color alone.
- Buttons and expandable help content must have accessible labels.
- The AI Analysis button must remain reachable by keyboard and expose loading/disabled state accessibly.
