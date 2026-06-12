from __future__ import annotations

from wc_polymarket import (
    build_mapping_candidates,
    classify_market_category,
    normalize_clob_price_snapshot,
    normalize_gamma_events,
)


def test_gamma_event_and_market_normalization_handles_json_string_fields():
    events = normalize_gamma_events([
        {
            "id": "event-1",
            "slug": "world-cup-france-brazil",
            "title": "World Cup: France vs Brazil",
            "description": "Will France beat Brazil?",
            "category": "Sports",
            "active": True,
            "closed": False,
            "liquidity": "123.45",
            "volume": "456.78",
            "updatedAt": "2026-06-12T00:00:00Z",
            "markets": [
                {
                    "id": "market-1",
                    "slug": "will-france-beat-brazil",
                    "conditionId": "0xabc",
                    "question": "Will France beat Brazil?",
                    "outcomes": "[\"Yes\", \"No\"]",
                    "outcomePrices": "[\"0.62\", \"0.38\"]",
                    "clobTokenIds": "[\"111\", \"222\"]",
                    "liquidity": "88.1",
                    "volume": "1000",
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "updatedAt": "2026-06-12T00:00:00Z",
                }
            ],
        }
    ])

    assert events[0]["id"] == "poly_event_event_1"
    assert events[0]["markets"][0]["marketCategory"] == "match_winner"
    assert events[0]["markets"][0]["outcomes"] == ["Yes", "No"]
    assert events[0]["markets"][0]["clobTokenIds"] == ["111", "222"]
    assert events[0]["markets"][0]["outcomePrices"] == [0.62, 0.38]


def test_market_taxonomy_requires_exact_score_words_for_exact_score_category():
    assert classify_market_category("Exact score: France 2-1 Brazil") == "exact_score"
    assert classify_market_category("Will France win Group G?") == "group_winner"
    assert classify_market_category("Will Brazil reach the round of 16?") == "advance_round_of_16"
    assert classify_market_category("World Cup winner") == "tournament_winner"
    assert classify_market_category("Will Canada win the 2026 FIFA World Cup?") == "tournament_winner"
    assert classify_market_category("Will France beat Brazil?") == "match_winner"


def test_mapping_candidates_keep_low_confidence_unmerged():
    market = normalize_gamma_events([
        {
            "id": "event-2",
            "slug": "world-cup-france-special",
            "title": "World Cup France special",
            "markets": [
                {
                    "id": "market-2",
                    "slug": "france-to-advance",
                    "question": "Will France advance?",
                    "outcomes": ["Yes", "No"],
                    "clobTokenIds": ["333", "444"],
                }
            ],
        }
    ])[0]["markets"][0]

    candidates = build_mapping_candidates(
        market,
        teams=[
            {"id": "team_france", "displayName": "France", "aliases": ["FRA"]},
            {"id": "team_brazil", "displayName": "Brazil", "aliases": ["BRA"]},
        ],
        matches=[],
    )

    assert candidates[0]["targetType"] == "team"
    assert candidates[0]["targetId"] == "team_france"
    assert candidates[0]["confidence"] < 0.86
    assert candidates[0]["status"] == "needs_review"


def test_clob_snapshot_normalization_summarizes_public_price_data():
    snapshot = normalize_clob_price_snapshot(
        market_id="poly_market_market_1",
        token_id="111",
        outcome_label="Yes",
        buy_price={"price": "0.64"},
        sell_price={"price": "0.61"},
        midpoint={"mid": "0.625"},
        spread={"spread": "0.03"},
        history={"history": [{"t": 1, "p": 0.58}, {"t": 2, "p": 0.625}]},
    )

    assert snapshot["bestAsk"] == 0.64
    assert snapshot["bestBid"] == 0.61
    assert snapshot["midpoint"] == 0.625
    assert snapshot["spread"] == 0.03
    assert snapshot["priceHistorySummary"]["last"] == 0.625
    assert snapshot["priceHistorySummary"]["change"] == 0.045
