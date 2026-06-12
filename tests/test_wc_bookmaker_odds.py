from __future__ import annotations

from wc_bookmaker_odds import no_vig_probabilities, strip_bet_links


def test_strip_bet_links_removes_tracking_and_secret_fields():
    payload = {
        "apiKey": "secret",
        "link": "https://book.example",
        "outcomes": [{"name": "Home", "price": -110, "tracking": "x"}],
    }
    cleaned = strip_bet_links(payload)
    assert "apiKey" not in cleaned
    assert "link" not in cleaned
    assert "tracking" not in cleaned["outcomes"][0]


def test_no_vig_probabilities_normalize_raw_probabilities():
    result = no_vig_probabilities([
        {"outcomeKey": "home", "rawImpliedProbability": 0.55},
        {"outcomeKey": "away", "rawImpliedProbability": 0.55},
    ])
    assert result[0]["noVigProbability"] == 0.5
    assert result[1]["noVigProbability"] == 0.5
