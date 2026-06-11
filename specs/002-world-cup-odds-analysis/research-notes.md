# Research Notes: World Cup Odds Analysis

**Created**: 2026-06-11

## Summary

- **HIGH**: Beginner odds analysis should start by converting odds into implied probabilities, then explaining that bookmaker margin means raw probabilities should not be treated as exact fair probabilities. Source: World Cup forecasting paper via KU Leuven notes that after removing bookmaker profit margin, inverted odds can be interpreted as outcome probabilities; The Odds API documents decimal odds and standard soccer markets.
- **HIGH**: Soccer "head-to-head" odds commonly include the draw, so the feature must not frame every match as a simple two-outcome win/loss question. Source: The Odds API betting markets documentation says `h2h` includes the draw for soccer.
- **HIGH**: In football forecasting research, probability forecasts tend to be more informative than point-score guesses, and combining market probabilities with contextual football signals is more defensible than showing a single certain prediction. Source: Reade/Singleton/Simmons working paper on football scoreline forecasts and Spann/Skiera comparison of betting odds, prediction markets, and tipsters.
- **MEDIUM**: Elo-style team strength is a useful context signal for match outcome prediction, but should be one component, not the whole analysis. Source: Hvattum and Arntzen (2010) abstract on Elo ratings in association football; FIFA also states the men's ranking model since 2018 adds/subtracts points from previous totals.
- **HIGH**: Expected goals (xG), when available from a trusted data source, is a beginner-friendly way to explain chance quality rather than relying only on final scores. Source: FIFA Training Centre definition of expected goals.
- **HIGH**: Showing odds creates responsible-use obligations. The product should use educational language, avoid wagering prompts, and include responsible gambling resources where appropriate. Source: National Council on Problem Gambling sports betting resource page.
- **HIGH**: DeepSeek official API docs currently list `deepseek-v4-pro` and `deepseek-v4-flash` as valid model ids, with `https://api.deepseek.com` as the OpenAI-format base URL. The SportsBoard backend should still keep the model id configurable through `DEEPSEEK_MODEL`.

## Beginner Explanation Model

1. **Market view**: "What the odds market currently thinks."
2. **Fairer probability view**: "The same market view after removing the built-in margin when possible."
3. **Football context**: "What recent form, team strength, World Cup history, and head-to-head context say."
4. **Movement**: "Which way the market has moved since the previous snapshot."
5. **Confidence**: "Strong favorite, slight favorite, balanced, data limited, or stale."
6. **Caution**: "Why this still may be wrong."

## Recommended Product Boundaries

- **HIGH**: Treat odds as a market signal, not as a prediction guarantee.
- **HIGH**: For group-stage and regulation-time markets, show three outcomes: team A, draw, team B.
- **HIGH**: For knockout rounds, label regulation-time and advancement markets separately.
- **MEDIUM**: Put head-to-head below current strength and market movement because national-team samples are often small.
- **MEDIUM**: Use historical records for explanation and fan context, but keep the headline based on current odds plus current team-strength indicators.
- **HIGH**: Always display source and timestamp.
- **HIGH**: Hide or downgrade current-market conclusions when odds are stale, suspended, or from only one questionable source.

## Candidate Data Sources To Validate During Planning

- **The Odds API**: Documents current odds for upcoming events, decimal/American formats, soccer World Cup sport keys, and market keys. Historical odds are available as snapshots on paid plans.
- **Football-Data.co.uk**: Provides historical football results, match statistics, and betting odds data for many leagues; useful for backtesting and educating the model, but World Cup-specific coverage and licensing need validation.
- **FIFA ranking and tournament pages**: Useful for official rankings, schedule, and tournament context.
- **Football analytics providers with xG**: Needed only if xG is part of v1; source licensing and consistency matter because xG definitions vary by provider.

## Sources

- The Odds API V4 documentation: https://the-odds-api.com/liveapi/guides/v4/
- The Odds API betting markets: https://the-odds-api.com/sports-odds-data/betting-markets.html
- The Odds API sports list: https://the-odds-api.com/sports-odds-data/sports-apis.html
- The Odds API historical odds: https://the-odds-api.com/historical-odds-data/
- Football-Data.co.uk data overview: https://www.football-data.co.uk/data.php
- Football-Data.co.uk notes: https://www.football-data.co.uk/notes.txt
- Hvattum and Arntzen, "Using ELO ratings for match result prediction in association football": https://ideas.repec.org/a/eee/intfor/v26yi3p460-470.html
- Angelini and De Angelis, "Efficiency of online football betting markets": https://ideas.repec.org/a/eee/intfor/v35y2019i2p712-721.html
- Dixon and Coles, "Modelling association football scores and inefficiencies in the football betting market": https://research.lancaster-university.uk/en/publications/modelling-association-football-scores-and-inefficiencies-in-the-f/
- KU Leuven World Cup forecasting paper: https://lirias.kuleuven.be/server/api/core/bitstreams/7527e8cb-f047-4ef5-8395-89edd5ddc792/content
- FIFA men's ranking procedure: https://inside.fifa.com/fifa-world-ranking/procedure-men
- FIFA men's ranking page: https://inside.fifa.com/fifa-world-ranking/men
- FIFA Training Centre expected goals definition: https://www.fifatrainingcentre.com/en/fwc2022/efi-metrics/efi-metric--expected-goals.php
- National Council on Problem Gambling responsible sports betting resources: https://www.ncpgambling.org/responsible-gambling/safer-sports-betting/
- DeepSeek API first call docs: https://api-docs.deepseek.com/
- DeepSeek models and pricing: https://api-docs.deepseek.com/quick_start/pricing
- DeepSeek create chat completion: https://api-docs.deepseek.com/api/create-chat-completion
