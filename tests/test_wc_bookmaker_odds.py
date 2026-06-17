from __future__ import annotations

from wc_bookmaker_odds import no_vig_probabilities, strip_bet_links
from wc_odds import (
    _odds_api_outcome_identity,
    _team_match_score,
    normalize_the_odds_api_odds,
)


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


def test_congo_dr_aliases_match_dr_congo_provider_name():
    team = {"name": "Congo DR", "city": "Congo DR", "code": "COD", "aliases": []}

    assert _team_match_score("DR Congo", team) > 0
    assert _team_match_score("Democratic Republic of the Congo", team) > 0
    assert _team_match_score("D.R. Congo", team) > 0
    assert _team_match_score("Congo, DR", team) > 0


def test_odds_api_dr_congo_h2h_outcome_maps_to_away():
    event = {
        "home": {"name": "Portugal", "city": "Portugal", "code": "POR", "aliases": []},
        "away": {"name": "Congo DR", "city": "Congo DR", "code": "COD", "aliases": []},
    }

    identity = _odds_api_outcome_identity(
        {"name": "DR Congo", "price": 1000},
        event,
        "h2h",
    )

    assert identity["outcomeKey"] == "away"
    assert identity["teamId"] == "COD"


def test_odds_api_dr_congo_h2h_market_is_complete_with_no_vig_probabilities():
    event = {
        "id": "wc-760435",
        "home": {"name": "Portugal", "city": "Portugal", "code": "POR", "aliases": []},
        "away": {"name": "Congo DR", "city": "Congo DR", "code": "COD", "aliases": []},
    }
    raw_event = {
        "id": "odds-api-760435",
        "commence_time": "2026-06-17T17:00:00Z",
        "home_team": "Portugal",
        "away_team": "DR Congo",
        "bookmakers": [
            {
                "key": "draftkings",
                "title": "DraftKings",
                "last_update": "2026-06-17T10:00:00Z",
                "markets": [
                    {
                        "key": "h2h",
                        "last_update": "2026-06-17T10:00:00Z",
                        "outcomes": [
                            {"name": "Portugal", "price": -300},
                            {"name": "Draw", "price": 400},
                            {"name": "DR Congo", "price": 1000},
                        ],
                    },
                ],
            },
        ],
    }

    odds, notices = normalize_the_odds_api_odds(
        raw_event,
        event,
        captured_at="2026-06-17T10:00:00Z",
        odds_format="american",
    )

    assert notices
    primary = odds["primaryMarket"]
    outcomes = {item["outcomeKey"]: item for item in primary["outcomes"]}
    assert set(outcomes) == {"home", "draw", "away"}
    assert primary["marketType"] == "three_way_result"
    assert outcomes["away"]["marginAdjustedProbability"] is not None
    assert outcomes["away"]["noVigProbability"] is not None
    assert round(sum(item["marginAdjustedProbability"] for item in outcomes.values()), 6) == 1
