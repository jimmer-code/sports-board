from __future__ import annotations

from wc_polymarket import (
    _base_match_slug_from_event_slug,
    build_mapping_candidates,
    classify_market_category,
    extract_match_probabilities,
    normalize_clob_price_snapshot,
    normalize_gamma_events,
)
from wc_database import (
    get_connection,
    initialize_database,
    list_matches,
    list_polymarket_signals,
    list_teams,
    transaction,
    upsert_polymarket_events,
    upsert_schedule_events,
    upsert_source_record,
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


def test_base_match_slug_is_derived_from_polymarket_derivatives():
    assert _base_match_slug_from_event_slug("fifwc-ger-kor-2026-06-14-total-corners") == "fifwc-ger-kor-2026-06-14"
    assert _base_match_slug_from_event_slug("fifwc-nld-jpn-2026-06-14-second-half-result") == "fifwc-nld-jpn-2026-06-14"
    assert _base_match_slug_from_event_slug("fifwc-nld-jpn-2026-06-14") is None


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


def test_mapping_candidates_match_cabo_verde_alias_to_cape_verde():
    market = normalize_gamma_events([
        {
            "id": "event-cvi",
            "slug": "fifwc-esp-cvi-2026-06-15",
            "title": "Spain vs. Cabo Verde",
            "markets": [
                {
                    "id": "market-cvi",
                    "slug": "spain-cabo-verde-draw",
                    "question": "Will Spain vs. Cabo Verde end in a draw?",
                    "sportsMarketType": "moneyline",
                    "outcomes": ["Yes", "No"],
                    "outcomePrices": ["0.20", "0.80"],
                }
            ],
        }
    ])[0]["markets"][0]

    candidates = build_mapping_candidates(
        market,
        teams=[
            {"id": "team_esp", "displayName": "Spain", "shortName": "Spain", "countryCode": "ESP", "aliases": ["Spain"]},
            {"id": "team_cpv", "displayName": "Cape Verde", "shortName": "CPV", "countryCode": "CPV", "aliases": ["Cape Verde"]},
        ],
        matches=[
            {
                "id": "wc-cpv",
                "homeTeam": {"id": "team_esp", "displayName": "Spain", "countryCode": "ESP", "aliases": ["Spain"]},
                "awayTeam": {"id": "team_cpv", "displayName": "Cape Verde", "countryCode": "CPV", "aliases": ["Cape Verde"]},
            }
        ],
    )

    match_candidate = next(item for item in candidates if item["targetType"] == "match")
    assert match_candidate["targetId"] == "wc-cpv"
    assert match_candidate["autoMerged"] is True


def test_extract_match_probabilities_ignores_half_time_derivatives():
    event = {
        "slug": "fifwc-esp-cvi-2026-06-15",
        "title": "西班牙vs佛得角",
        "teams": [
            {"name": "Spain", "abbreviation": "ESP", "ordering": "home"},
            {"name": "Cabo Verde", "abbreviation": "CVI", "ordering": "away"},
        ],
        "markets": [
            {
                "question": "Spain vs. Cabo Verde: Second half draw?",
                "slug": "fifwc-esp-cvi-2026-06-15-second-half-result-draw",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.155", "0.845"],
            },
            {
                "question": "Will Spain win on 2026-06-15?",
                "slug": "fifwc-esp-cvi-2026-06-15-esp",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.925", "0.075"],
            },
            {
                "question": "Will Spain vs. Cabo Verde end in a draw?",
                "slug": "fifwc-esp-cvi-2026-06-15-draw",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.0585", "0.9415"],
            },
            {
                "question": "Will Cabo Verde win on 2026-06-15?",
                "slug": "fifwc-esp-cvi-2026-06-15-cvi",
                "sportsMarketType": "moneyline",
                "outcomes": ["Yes", "No"],
                "outcomePrices": ["0.0255", "0.9745"],
            },
        ],
    }

    probabilities = extract_match_probabilities(event)

    assert probabilities["home"] == 0.916749
    assert probabilities["draw"] == 0.057978
    assert probabilities["away"] == 0.025273
    assert "second-half" not in probabilities["markets"]["draw"]["slug"]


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


def test_polymarket_summary_fetches_moneyline_from_base_slug(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [{
                    "id": "wc-poly-1",
                    "sport": "wc",
                    "sourceEventId": "poly-1",
                    "stage": "Group Stage",
                    "status": "upcoming",
                    "startTime": "2026-06-14T01:00:00+08:00",
                    "headline": "Away at Home",
                    "venue": "Test Stadium",
                    "home": {"name": "Home", "code": "HOM"},
                    "away": {"name": "Away", "code": "AWY"},
                }],
                source={"source": "test", "status": "ok", "fetchedAt": "2026-06-13T00:00:00Z"},
            )
            source_id = upsert_source_record(
                conn,
                provider="polymarket_gamma",
                source="Polymarket Gamma API",
                sync_run_id=None,
            )
            upsert_polymarket_events(
                conn,
                normalize_gamma_events([
                    {
                        "id": "event-corners",
                        "slug": "fifwc-hom-awy-2026-06-14-total-corners",
                        "title": "Home vs. Away - Total Corners",
                        "active": True,
                        "closed": False,
                        "markets": [
                            {
                                "id": "corners-1",
                                "slug": "home-away-total-corners",
                                "question": "Home vs. Away: O/U 8.5 Total Corners",
                                "sportsMarketType": "totals",
                                "outcomes": '["Over", "Under"]',
                                "outcomePrices": '["0.55", "0.45"]',
                                "active": True,
                                "closed": False,
                            }
                        ],
                    }
                ]),
                source_record_id=source_id,
                teams=list_teams(conn),
                matches=list_matches(conn),
            )

        def fake_fetch_event_by_slug(slug):
            assert slug == "fifwc-hom-awy-2026-06-14"
            return {
                "slug": slug,
                "title": "Home vs. Away",
                "updatedAt": "2026-06-13T12:00:00Z",
                "teams": [
                    {"name": "Home", "abbreviation": "HOM", "ordering": "home"},
                    {"name": "Away", "abbreviation": "AWY", "ordering": "away"},
                ],
                "markets": [
                    {"question": "Will Home win on 2026-06-14?", "sportsMarketType": "moneyline", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.50", "0.50"]'},
                    {"question": "Will Home vs. Away end in a draw?", "sportsMarketType": "moneyline", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.25", "0.75"]'},
                    {"question": "Will Away win on 2026-06-14?", "sportsMarketType": "moneyline", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.25", "0.75"]'},
                ],
            }

        monkeypatch.setattr("wc_polymarket.fetch_event_by_slug", fake_fetch_event_by_slug)
        payload = list_polymarket_signals(conn, "wc-poly-1")

    assert payload["summary"]["status"] == "available"
    assert payload["summary"]["eventSlug"] == "fifwc-hom-awy-2026-06-14"
    assert payload["summary"]["probabilities"] == {"home": 0.5, "draw": 0.25, "away": 0.25}
