from __future__ import annotations

import json
import unittest
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from wc_ai_analysis import (
    AIAnalysisError,
    _call_deepseek_for_score_judgement,
    _context_signal_strings,
    _coerce_json_object,
    build_prompt_context,
    deepseek_config,
    source_constrained_score_judgement,
    validate_ai_output,
    validate_score_judgement_output,
    validate_narrative_output,
)
from wc_match_analysis import RESPONSIBLE_USE_TEXT, build_poisson_matrix, has_prohibited_wording
from wc_odds import _odds_api_window, fetch_the_odds_api_events, normalize_the_odds_api_odds, odds_api_config, parse_odds_price
from wc_profiles import build_team_context, load_profile_coverage, load_team_profiles
import sports_sources
from sports_sources import find_world_cup_event_by_id
from server import app


VALID_AI_RESPONSE = {
    "pick": "1-1",
    "pickType": "draw",
    "reasoning": "Croatia 上一届靠平局基因踢进决赛，老中场又凑齐了。巴西 4 届揭幕战只赢 1 次。",
    "commonScript": {"score": "2-1", "poissonProb": 0.092},
    "upsetScript": {"score": "0-1", "poissonProb": 0.082},
    "responsibleUseText": "这是数据解读，不是操作建议。",
}


def mexico_south_africa_event() -> dict:
    return {
        "id": "wc-760415",
        "sport": "wc",
        "status": "upcoming",
        "startTime": "2026-06-11T19:00:00+00:00",
        "home": {"name": "Mexico", "code": "MEX", "aliases": ["Mexico"]},
        "away": {"name": "South Africa", "code": "RSA", "aliases": ["South Africa"]},
    }


def south_korea_czechia_event() -> dict:
    return {
        "id": "wc-760414",
        "sport": "wc",
        "status": "upcoming",
        "startTime": "2026-06-12T02:00:00+00:00",
        "home": {"name": "South Korea", "code": "KOR", "aliases": ["South Korea"]},
        "away": {"name": "Czechia", "code": "CZE", "aliases": ["Czechia"]},
    }


def odds_api_event_with_markets(bookmakers: list[dict]) -> dict:
    return {
        "id": "synthetic-custom",
        "sport_key": "soccer_fifa_world_cup",
        "commence_time": "2026-06-11T19:00:00Z",
        "home_team": "Mexico",
        "away_team": "South Africa",
        "bookmakers": bookmakers,
    }


def multi_bookmaker_mexico_south_africa_event() -> dict:
    return odds_api_event_with_markets([
        bookmaker("draftkings", [
            h2h_market(-235, 340, 750),
            spread_market(-1.5, 125, 1.5, -145),
            total_market(2.5, -105, -115),
        ]),
        bookmaker("fanduel", [
            h2h_market(-220, 330, 680),
            total_market(2.5, 100, -120),
        ]),
        bookmaker("betmgm", [
            h2h_market(-205, 315, 620),
            spread_market(-1.5, 105, 1.5, -125),
        ]),
    ])


def bookmaker(key: str, markets: list[dict]) -> dict:
    return {
        "key": key,
        "title": key.title(),
        "last_update": "2026-06-11T18:00:00Z",
        "markets": markets,
    }


def h2h_market(home_price, draw_price, away_price) -> dict:
    return {
        "key": "h2h",
        "last_update": "2026-06-11T18:00:00Z",
        "outcomes": [
            {"name": "Mexico", "price": home_price},
            {"name": "Draw", "price": draw_price},
            {"name": "South Africa", "price": away_price},
        ],
    }


def spread_market(home_point: float, home_price, away_point: float, away_price) -> dict:
    return {
        "key": "spreads",
        "last_update": "2026-06-11T18:00:00Z",
        "outcomes": [
            {"name": "Mexico", "price": home_price, "point": home_point},
            {"name": "South Africa", "price": away_price, "point": away_point},
        ],
    }


def total_market(point: float, over_price, under_price) -> dict:
    return {
        "key": "totals",
        "last_update": "2026-06-11T18:00:00Z",
        "outcomes": [
            {"name": "Over", "price": over_price, "point": point},
            {"name": "Under", "price": under_price, "point": point},
        ],
    }


class FakeOddsResponse:
    def __init__(self, status_code: int, payload, headers: dict[str, str] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeOddsClient:
    def __init__(self, responses: list[FakeOddsResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def get(self, url, params, timeout):
        self.calls.append({"url": url, "params": dict(params), "timeout": timeout})
        if not self.responses:
            raise AssertionError("unexpected extra provider call")
        return self.responses.pop(0)


class FakeDeepSeekResponse:
    status_code = 200

    def __init__(self, content: dict) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return {
            "choices": [
                {"message": {"content": json.dumps(self.content, ensure_ascii=False)}}
            ]
        }


class FakeDeepSeekClient:
    def __init__(self, response: FakeDeepSeekResponse) -> None:
        self.response = response
        self.posts: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, headers, json):
        self.posts.append({"url": url, "headers": headers, "json": json})
        return self.response


class WorldCupAISafetyTests(unittest.TestCase):
    def test_prohibited_phrases_are_blocked(self) -> None:
        phrases = [
            "France must win",
            "这是投注建议",
            "可以押注这一边",
            "这场是稳胆",
            "recommended bet",
            "sure win",
            "guaranteed",
            "stake",
            "这场已经成定局",
            "主队稳了",
            "比分铁定 1-0",
            "已经锁定胜局",
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertTrue(has_prohibited_wording(phrase))

    def test_brace_like_malformed_json_is_invalid_provider_response(self) -> None:
        with self.assertRaises(AIAnalysisError) as raised:
            _coerce_json_object('provider said: {"pick": "1-1", "reasoning": "ok", "commonScript": [}')
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_empty_required_text_field_is_invalid_provider_response(self) -> None:
        response = dict(VALID_AI_RESPONSE, reasoning=" ")
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_pick_must_match_score_format(self) -> None:
        response = dict(VALID_AI_RESPONSE, pick="1 to 1")
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_pick_type_must_be_favorite_draw_or_upset(self) -> None:
        response = dict(VALID_AI_RESPONSE, pickType="maybe")
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_common_script_must_have_score_and_probability(self) -> None:
        response = dict(VALID_AI_RESPONSE, commonScript={"score": "2-1"})
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_upset_script_must_have_score_and_probability(self) -> None:
        response = dict(VALID_AI_RESPONSE, upsetScript={"poissonProb": 0.05})
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_responsible_text_is_backend_owned(self) -> None:
        response = dict(VALID_AI_RESPONSE, responsibleUseText="这不是投注建议。")
        validated = validate_ai_output(response)
        self.assertNotIn("投注", validated["responsibleUseText"])
        self.assertEqual(RESPONSIBLE_USE_TEXT, validated["responsibleUseText"])

    def test_prohibited_wording_in_reasoning_is_rejected(self) -> None:
        response = dict(VALID_AI_RESPONSE, reasoning="这场是稳赢, 我们看好主队.")
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "unsafe_output")

    def test_pick_validation_does_not_expose_confidence(self) -> None:
        response = dict(VALID_AI_RESPONSE, confidence="high", confidencePct=72)
        validated = validate_ai_output(response)
        self.assertNotIn("confidence", validated)
        self.assertNotIn("confidencePct", validated)
        self.assertEqual(validated["pick"], "1-1")
        self.assertEqual(validated["pickType"], "draw")

    def test_ai_narrative_cannot_introduce_unmodeled_scoreline(self) -> None:
        prediction = {
            "primaryScoreline": {"label": "1-0"},
            "alternativeScorelines": [{"label": "1-1"}],
        }
        with self.assertRaises(AIAnalysisError) as raised:
            validate_narrative_output({
                "summary": "The model likes 2-0 because of pressure.",
                "analystNotes": ["Market prior supports the favorite."],
                "upsetWatch": "No strong upset watch.",
                "dataQuality": "Inputs are fresh.",
            }, prediction)
        self.assertEqual(raised.exception.code, "unsafe_output")

    def test_source_constrained_judgement_falls_back_when_not_configured(self) -> None:
        context = {
            "baselineModel": {
                "primaryScoreline": {"label": "1-0", "homeGoals": 1, "awayGoals": 0},
                "alternativeScorelines": [{"label": "1-1"}],
                "scoreMatrixSummary": [{"label": "1-0"}, {"label": "1-1"}],
            },
            "bookmakerView": {"summary": "Bookmaker prior is available.", "agreement": "aligned"},
            "polymarketView": {"summary": "No mapped Polymarket market.", "status": "no_mapped_markets"},
        }
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False):
            judgement = source_constrained_score_judgement(context)
        self.assertEqual(judgement["aiStatus"], "not_configured")
        self.assertEqual(judgement["primaryScore"]["label"], "1-0")
        self.assertEqual(judgement["primaryScore"]["source"], "deterministic_baseline")

    def test_score_judgement_allows_ai_score_outside_backend_candidates(self) -> None:
        context = {
            "baselineModel": {
                "primaryScoreline": {"label": "1-0"},
                "alternativeScorelines": [{"label": "1-1"}],
                "scoreMatrixSummary": [{"label": "1-0"}, {"label": "1-1"}],
            },
            "bookmakerView": {"agreement": "aligned"},
            "polymarketView": {"status": "no_mapped_markets"},
        }
        judgement = validate_score_judgement_output({
            "headline": "这场会比基线更开放",
            "primaryScore": "3-3",
            "pickType": "draw",
            "upsetScore": "1-1",
            "reasoning": ["赔率一致性低，比分可以比基线更开放。"],
            "commonScript": {"score": "1-0", "poissonProb": 0.12, "summary": "基线最常见剧本。"},
            "upsetScript": {"score": "0-1", "poissonProb": 0.06, "summary": "反方向剧本。"},
            "marketComparison": ["bookmaker:aligned"],
            "riskNotes": ["暂无确认首发。"],
            "dataNotes": ["伤停数据覆盖不足。"],
            "citedSignals": ["baseline:1-0", "bookmaker:aligned"],
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        }, context)
        self.assertEqual(judgement["primaryScore"]["label"], "3-3")
        self.assertEqual(judgement["primaryScore"]["source"], "ai_judgement")
        self.assertEqual(judgement["commonScript"]["summary"], "基线最常见剧本。")

    def test_score_judgement_accepts_empty_or_unmatched_signals(self) -> None:
        """Signal validation is non-blocking: empty or unmatched signals don't reject."""
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
        }
        result = validate_score_judgement_output({
            "primaryScore": "2-1",
            "reasoning": ["主队小胜。"],
            "commonScript": {"score": "1-0", "poissonProb": 0.12},
            "upsetScript": {"score": "0-1", "poissonProb": 0.06},
            "marketComparison": ["赔率支持主队。"],
            "riskNotes": [],
            "citedSignals": [],
        }, context)
        self.assertEqual(result["aiStatus"], "ready")
        self.assertEqual(result["primaryScore"]["label"], "2-1")

    def test_score_judgement_inferrs_pick_type_when_provider_uses_unknown_label(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned", "probabilities": {"home": 0.55, "away": 0.25}},
        }
        judgement = validate_score_judgement_output({
            "primaryScore": "2-1",
            "pickType": "home_win",
            "reasoning": ["主队小胜。"],
            "commonScript": {"score": "1-0", "poissonProb": 0.12},
            "upsetScript": {"score": "0-1", "poissonProb": 0.06},
            "marketComparison": ["赔率支持主队。"],
            "riskNotes": [],
            "citedSignals": ["baseline:1-0"],
        }, context)
        self.assertEqual(judgement["pickType"], "favorite")

    def test_score_judgement_softens_overcertain_chinese_headline(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
        }
        judgement = validate_score_judgement_output({
            "headline": "美国 1-0 已成定局",
            "primaryScore": "1-0",
            "pickType": "favorite",
            "reasoning": ["baseline:1-0 支持主队小胜。"],
            "commonScript": {"score": "1-0", "poissonProb": 0.12},
            "upsetScript": {"score": "0-1", "poissonProb": 0.06},
            "marketComparison": ["bookmaker:aligned"],
            "riskNotes": [],
            "citedSignals": ["baseline:1-0"],
        }, context)
        self.assertEqual(judgement["headline"], "美国 1-0 已更像主线")

    def test_score_judgement_removes_neutral_venue_home_away_terms(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
        }
        judgement = validate_score_judgement_output({
            "headline": "美国主场优势明显，1-0 更像主线",
            "primaryScore": "1-0",
            "pickType": "favorite",
            "reasoning": ["baseline:1-0 结合主场优势，支持美国小胜。"],
            "marketComparison": ["bookmaker:aligned"],
            "riskNotes": [],
            "citedSignals": ["baseline:1-0"],
        }, context)
        serialized = json.dumps(judgement, ensure_ascii=False)
        self.assertNotIn("主场", serialized)
        self.assertNotIn("客场", serialized)
        self.assertIn("场地因素", serialized)

    def test_score_judgement_accepts_profile_and_intuition_signals_after_many_markets(self) -> None:
        context = {
            "baselineModel": {
                "primaryScoreline": {"label": "0-1"},
                "expectedGoals": {"home": 0.689, "away": 1.772},
            },
            "bookmakerView": {"agreement": "model_disagreement"},
            "polymarketView": {
                "status": "separate_signal_available",
                "mappedMarkets": 64,
            },
            "teamProfiles": {
                "home": {
                    "status": "available",
                    "fifaRank": 56,
                    "worldCupHistory": {"bestFinish": "Group stage"},
                },
                "away": {
                    "status": "available",
                    "fifaRank": 19,
                    "worldCupHistory": {"bestFinish": "Quarter-finals"},
                },
            },
        }
        judgement = validate_score_judgement_output({
            "headline": "瑞士实力更稳，0-2 可拍",
            "primaryScore": "0-2",
            "pickType": "score",
            "reasoning": ["rank_gap:56-19 和 history:Group stage vs Quarter-finals 支持瑞士。"],
            "marketComparison": ["bookmaker:model_disagreement"],
            "riskNotes": [],
            "dataNotes": [],
            "citedSignals": [
                "rank_gap:56-19",
                "history:Group stage vs Quarter-finals",
                "baseline:0-1",
                "expected_goals:0.689-1.772",
                "bookmaker:model_disagreement",
                "ai_judgement:football_intuition",
            ],
        }, context)
        self.assertEqual(judgement["aiStatus"], "ready")
        self.assertEqual(judgement["primaryScore"]["label"], "0-2")

    def test_score_judgement_accepts_confirmed_lineup_signals(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
            "matchLineups": {
                "status": "confirmed",
                "home": {
                    "status": "confirmed",
                    "formation": "4-3-3",
                    "captain": "Akram Afif",
                    "starters": [{"displayName": "Akram Afif"}, {"displayName": "Mahmud Abunada"}],
                },
                "away": {
                    "status": "confirmed",
                    "formation": "3-4-3",
                    "starters": [{"displayName": "Granit Xhaka"}],
                },
            },
            "lineupSummary": {
                "status": "confirmed",
                "home": {"formation": "4-3-3", "starters": ["Akram Afif"]},
                "away": {"formation": "3-4-3", "starters": ["Granit Xhaka"]},
            },
        }

        signals = _context_signal_strings(context)
        self.assertIn("lineup:home:confirmed", signals)
        self.assertIn("starter:home:Akram Afif", signals)
        judgement = validate_score_judgement_output({
            "headline": "首发更完整，1-0 可拍",
            "primaryScore": "1-0",
            "pickType": "favorite",
            "reasoning": ["lineup:home:confirmed 和 starter:home:Akram Afif 支持这条比分。"],
            "marketComparison": ["bookmaker:aligned"],
            "riskNotes": [],
            "dataNotes": [],
            "citedSignals": ["lineup:home:confirmed", "starter:home:Akram Afif", "baseline:1-0"],
        }, context)
        self.assertEqual(judgement["aiStatus"], "ready")

    def test_deepseek_defaults_to_v4_pro_thinking(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            config = deepseek_config()
        self.assertEqual(config["model"], "deepseek-v4-pro")
        self.assertEqual(config["thinking"], "enabled")
        self.assertEqual(config["reasoningEffort"], "max")

    def test_score_judgement_payload_enables_thinking_without_temperature(self) -> None:
        fake = FakeDeepSeekClient(FakeDeepSeekResponse({
            "headline": "小胜格局",
            "primaryScore": "2-1",
            "pickType": "favorite",
            "upsetScore": "1-1",
            "reasoning": ["baseline:1-0 只是起点，赔率信号支持更开放。"],
            "commonScript": {"score": "1-0", "poissonProb": 0.12},
            "upsetScript": {"score": "1-1", "poissonProb": 0.08},
            "marketComparison": ["bookmaker:aligned"],
            "riskNotes": [],
            "dataNotes": [],
            "citedSignals": ["baseline:1-0"],
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        }))
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
        }
        with patch("wc_ai_analysis.httpx.Client", return_value=fake):
            _call_deepseek_for_score_judgement({
                "apiKey": "test-key",
                "model": "deepseek-v4-pro",
                "baseUrl": "https://api.deepseek.com",
                "timeoutSeconds": 3,
                "thinking": "enabled",
                "reasoningEffort": "high",
            }, context)
        payload = fake.posts[0]["json"]
        self.assertEqual(payload["model"], "deepseek-v4-pro")
        self.assertEqual(payload["thinking"], {"type": "enabled"})
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertNotIn("temperature", payload)

    def test_score_judgement_accepts_minimal_output_without_scripts(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
        }
        judgement = validate_score_judgement_output({
            "headline": "主队小胜",
            "primaryScore": "2-1",
            "pickType": "favorite",
            "reasoning": ["主队最近状态更好，应该能拿下比赛。"],
            "citedSignals": ["baseline:1-0"],
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        }, context)
        self.assertEqual(judgement["primaryScore"]["label"], "2-1")
        self.assertIsNone(judgement["upsetScore"])
        self.assertIsNone(judgement["commonScript"])
        self.assertIsNone(judgement["upsetScript"])

    def test_score_judgement_allows_football_intuition_signal(self) -> None:
        context = {
            "baselineModel": {"primaryScoreline": {"label": "1-0"}},
            "bookmakerView": {"agreement": "aligned"},
            "teamProfiles": {
                "home": {"status": "available", "fifaRank": 5},
                "away": {"status": "available", "fifaRank": 45},
            },
        }
        judgement = validate_score_judgement_output({
            "primaryScore": "3-0",
            "reasoning": ["排名差距巨大，而且主队大赛气质明显占优。"],
            "citedSignals": ["rank_gap:5-45", "ai_judgement:football_intuition"],
            "responsibleUseText": RESPONSIBLE_USE_TEXT,
        }, context)
        self.assertEqual(judgement["primaryScore"]["label"], "3-0")
        self.assertIn("ai_judgement:football_intuition", judgement["citedSignals"])

    def test_world_cup_lookup_uses_schedule_context(self) -> None:
        expected = {"id": "wc-context-match", "sourceEventId": "context-match", "sport": "wc"}

        def fake_fetch_schedule(*, start, days, timezone_name, sports):
            if start == "2026-07-01" and days == 2 and timezone_name == "Asia/Shanghai" and sports == ["wc"]:
                return {"events": [expected]}
            return {"events": []}

        with patch("sports_sources.fetch_schedule", side_effect=fake_fetch_schedule):
            found = find_world_cup_event_by_id(
                "wc-context-match",
                start="2026-07-01",
                days=2,
                timezone_name="Asia/Shanghai",
            )

        self.assertEqual(found, expected)

    def test_ai_endpoint_passes_schedule_context_to_lookup(self) -> None:
        match = {
            "id": "wc-context-match",
            "sport": "wc",
            "home": {"name": "Home"},
            "away": {"name": "Away"},
        }
        with patch("sports_sources.find_world_cup_event_by_id", return_value=match) as lookup:
            with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False):
                response = app.test_client().post(
                    "/api/wc/matches/wc-context-match/ai-analysis",
                    json={"scheduleContext": {"start": "2026-07-01", "days": 2, "tz": "Asia/Shanghai"}},
                )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"]["code"], "not_configured")
        lookup.assert_called_once_with(
            "wc-context-match",
            timezone_name="Asia/Shanghai",
            start="2026-07-01",
            days=2,
        )

    def test_schedule_dashboard_view_trims_duplicate_and_bulky_fields(self) -> None:
        event = {
            "id": "wc-compact",
            "sport": "wc",
            "home": {"name": "Mexico"},
            "away": {"name": "South Africa"},
            "homeTeam": {"name": "Mexico"},
            "awayTeam": {"name": "South Africa"},
            "odds": {
                "primaryMarket": {
                    "marketKey": "h2h",
                    "marketType": "three_way_result",
                    "bookmakerKeys": ["a", "b"],
                    "bookmakerMarkets": [{"bookmakerKey": "a"}],
                    "outcomes": [
                        {
                            "outcomeKey": "home",
                            "label": "Mexico win",
                            "americanOdds": -120,
                            "medianAmericanOdds": -120,
                            "prices": [{"bookmakerKey": "a", "americanOdds": -118}],
                        }
                    ],
                },
                "markets": [
                    {
                        "marketKey": "h2h",
                        "marketType": "three_way_result",
                        "bookmakerKeys": ["a", "b"],
                        "bookmakerMarkets": [{"bookmakerKey": "a"}],
                        "outcomes": [
                            {
                                "outcomeKey": "home",
                                "label": "Mexico win",
                                "americanOdds": -120,
                                "prices": [{"bookmakerKey": "a", "americanOdds": -118}],
                            }
                        ],
                    }
                ],
                "fallbackPrimaryMarket": {"providerName": "DraftKings"},
                "secondaryMarkets": [{"marketKey": "totals"}],
                "sourceSummary": {
                    "mode": "multi_bookmaker",
                    "bookmakerCount": 2,
                    "marketCount": 1,
                    "marketIds": ["h2h"],
                },
            },
            "teamContext": [
                {
                    "side": "home",
                    "teamId": "MEX",
                    "rankLabel": "FIFA 排名：第 11",
                    "profile": {
                        "displayName": "Mexico",
                        "fifaRank": 11,
                        "worldCupHistory": {"bestFinish": "Quarter-finals", "notes": "large"},
                        "corePlayers": ["Player"],
                    },
                    "strengthSignals": [{"type": "ranking"}],
                    "profileCoverage": {"historyStatus": "complete"},
                }
            ],
        }
        payload = {
            "days": [{"key": "2026-07-01"}],
            "events": [dict(event)],
            "eventsByDay": {"2026-07-01": [event]},
            "sources": {},
            "warnings": [],
            "hasLive": False,
        }

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict("os.environ", {"SPORTSBOARD_DB_PATH": str(Path(tmp) / "sportsboard.sqlite3")}, clear=False):
                with patch("schedule_response_cache.get_schedule_response", return_value=payload):
                    with patch("wc_sync.maybe_refresh_polymarket_events_async", return_value={"status": "skipped"}):
                        response = app.test_client().get("/api/schedule?days=3&view=dashboard")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["view"], "dashboard")
        self.assertNotIn("events", body)
        trimmed = body["eventsByDay"]["2026-07-01"][0]
        self.assertNotIn("homeTeam", trimmed)
        self.assertNotIn("fallbackPrimaryMarket", trimmed["odds"])
        self.assertNotIn("secondaryMarkets", trimmed["odds"])
        self.assertNotIn("marketIds", trimmed["odds"]["sourceSummary"])
        self.assertNotIn("bookmakerMarkets", trimmed["odds"]["primaryMarket"])
        self.assertNotIn("bookmakerKeys", trimmed["odds"]["markets"][0])
        self.assertNotIn("prices", trimmed["odds"]["primaryMarket"]["outcomes"][0])
        self.assertEqual(trimmed["teamContext"][0]["profile"]["worldCupHistory"]["bestFinish"], "Quarter-finals")
        self.assertNotIn("strengthSignals", trimmed["teamContext"][0])

    def test_odds_api_payload_normalizes_multi_market_consensus(self) -> None:
        odds, notices = normalize_the_odds_api_odds(
            multi_bookmaker_mexico_south_africa_event(),
            mexico_south_africa_event(),
            captured_at="2026-06-11T18:00:00+00:00",
        )

        self.assertEqual(notices, [])
        self.assertEqual(odds["sourceSummary"]["mode"], "multi_bookmaker")
        self.assertEqual(odds["sourceSummary"]["bookmakerCount"], 3)
        self.assertEqual({market["marketKey"] for market in odds["markets"]}, {"h2h", "spreads", "totals"})
        primary = odds["primaryMarket"]
        self.assertEqual(primary["marketKey"], "h2h")
        self.assertEqual(primary["bookmakerCount"], 3)
        home = next(item for item in primary["outcomes"] if item["outcomeKey"] == "home")
        self.assertIn("medianNoVigProbability", home)
        self.assertIn("meanNoVigProbability", home)
        self.assertIn("noVigProbabilityRange", home)
        self.assertGreater(home["medianNoVigProbability"], 0.6)
        self.assertEqual(primary["disagreement"]["level"], "low")

    def test_decimal_odds_parse_without_american_contamination(self) -> None:
        decimal = parse_odds_price(1.85, "decimal")
        self.assertIsNotNone(decimal)
        self.assertEqual(decimal["americanOdds"], -118)
        self.assertAlmostEqual(decimal["decimalOdds"], 1.85)
        self.assertAlmostEqual(decimal["rawImpliedProbability"], 1 / 1.85)

        american_negative = parse_odds_price("-120", "american")
        self.assertIsNotNone(american_negative)
        self.assertAlmostEqual(american_negative["decimalOdds"], 1.833333, places=6)
        self.assertAlmostEqual(american_negative["rawImpliedProbability"], 120 / 220)

        american_positive = parse_odds_price("+220", "american")
        self.assertIsNotNone(american_positive)
        self.assertAlmostEqual(american_positive["decimalOdds"], 3.2)
        self.assertAlmostEqual(american_positive["rawImpliedProbability"], 1 / 3.2)

    def test_decimal_odds_feed_no_vig_consensus(self) -> None:
        raw = odds_api_event_with_markets([
            bookmaker("decimalbook", [h2h_market(1.85, 3.40, 4.20)]),
        ])
        odds, notices = normalize_the_odds_api_odds(
            raw,
            mexico_south_africa_event(),
            captured_at="2026-06-11T18:00:00+00:00",
            odds_format="decimal",
        )

        self.assertEqual(notices[0]["code"], "source_limited")
        primary = odds["primaryMarket"]
        home = next(item for item in primary["outcomes"] if item["outcomeKey"] == "home")
        raw_home = 1 / 1.85
        raw_draw = 1 / 3.40
        raw_away = 1 / 4.20
        expected_no_vig = raw_home / (raw_home + raw_draw + raw_away)
        self.assertAlmostEqual(home["rawImpliedProbability"], raw_home, places=6)
        self.assertAlmostEqual(home["medianNoVigProbability"], expected_no_vig, delta=1e-6)
        self.assertEqual(home["americanOdds"], -118)

    def test_line_markets_are_split_by_spread_and_total_points(self) -> None:
        raw = odds_api_event_with_markets([
            bookmaker("booka", [
                spread_market(-1.5, +105, +1.5, -125),
                total_market(2.5, -105, -115),
            ]),
            bookmaker("bookb", [
                spread_market(-2.5, +150, +2.5, -170),
                total_market(3.5, +120, -140),
            ]),
        ])

        odds, _ = normalize_the_odds_api_odds(
            raw,
            mexico_south_africa_event(),
            captured_at="2026-06-11T18:00:00+00:00",
        )

        spread_markets = [market for market in odds["markets"] if market["marketKey"] == "spreads"]
        total_markets = [market for market in odds["markets"] if market["marketKey"] == "totals"]
        self.assertEqual(len(spread_markets), 2)
        self.assertEqual(len(total_markets), 2)
        self.assertEqual({market["bookmakerCount"] for market in spread_markets}, {1})
        self.assertEqual({market["bookmakerCount"] for market in total_markets}, {1})
        self.assertEqual(len({market["lineSignature"] for market in spread_markets}), 2)
        self.assertEqual(len({market["lineSignature"] for market in total_markets}), 2)

    def test_zero_handicap_lines_are_canonicalized(self) -> None:
        raw = odds_api_event_with_markets([
            bookmaker("booka", [spread_market(0, -110, -0.0, -110)]),
            bookmaker("bookb", [spread_market(-0.0, -105, 0, -115)]),
        ])

        odds, _ = normalize_the_odds_api_odds(
            raw,
            mexico_south_africa_event(),
            captured_at="2026-06-11T18:00:00+00:00",
        )

        spread_markets = [market for market in odds["markets"] if market["marketKey"] == "spreads"]
        self.assertEqual(len(spread_markets), 1)
        self.assertEqual(spread_markets[0]["lineSignature"], "spreads:home=0:away=0")
        self.assertEqual(spread_markets[0]["bookmakerCount"], 2)

    def test_odds_api_country_aliases_map_czech_republic_to_czechia(self) -> None:
        raw = {
            "id": "synthetic-kor-cze",
            "sport_key": "soccer_fifa_world_cup",
            "commence_time": "2026-06-12T02:00:00Z",
            "home_team": "South Korea",
            "away_team": "Czech Republic",
            "bookmakers": [
                bookmaker("booka", [{
                    "key": "h2h",
                    "outcomes": [
                        {"name": "South Korea", "price": 170},
                        {"name": "Draw", "price": 205},
                        {"name": "Czech Republic", "price": 195},
                    ],
                }]),
            ],
        }

        odds, _ = normalize_the_odds_api_odds(
            raw,
            south_korea_czechia_event(),
            captured_at="2026-06-11T18:00:00+00:00",
        )

        outcomes = odds["primaryMarket"]["outcomes"]
        self.assertEqual({item["outcomeKey"] for item in outcomes}, {"home", "draw", "away"})
        away = next(item for item in outcomes if item["outcomeKey"] == "away")
        self.assertEqual(away["label"], "Czechia win")
        self.assertIsNotNone(away["medianNoVigProbability"])

    def test_movement_does_not_cross_bookmaker_basket_changes(self) -> None:
        first = odds_api_event_with_markets([
            bookmaker("booka", [h2h_market(-220, +320, +700)]),
            bookmaker("bookb", [h2h_market(-210, +315, +680)]),
        ])
        second = odds_api_event_with_markets([
            bookmaker("booka", [h2h_market(-230, +320, +720)]),
            bookmaker("bookb", [h2h_market(-215, +315, +700)]),
            bookmaker("bookc", [h2h_market(-205, +330, +650)]),
        ])
        event = mexico_south_africa_event()
        event["id"] = "wc-movement-basket-test"

        with tempfile.TemporaryDirectory() as tmp:
            with patch("wc_odds.CACHE_DIR", Path(tmp)):
                normalize_the_odds_api_odds(first, event, captured_at="2026-06-11T18:00:00+00:00")
                odds, _ = normalize_the_odds_api_odds(second, event, captured_at="2026-06-11T18:05:00+00:00")

        self.assertFalse(any("movement" in outcome for outcome in odds["primaryMarket"]["outcomes"]))

    def test_provider_quota_notice_attaches_to_world_cup_event_with_fallback(self) -> None:
        event = {
            **mexico_south_africa_event(),
            "dataQuality": [],
            "odds": {"primaryMarket": {"outcomes": []}},
        }
        source = {
            "source": "the-odds-api",
            "status": "error",
            "code": "provider_quota_limited",
            "message": "quota reached",
            "fetchedAt": "2026-06-11T18:00:00+00:00",
            "matchedEventIds": [],
        }
        with patch("sports_sources.enrich_events_with_the_odds_api", return_value=source):
            returned = sports_sources._apply_world_cup_multi_market_odds(
                [event],
                date(2026, 6, 12),
                date(2026, 6, 14),
                ZoneInfo("Asia/Shanghai"),
                client=None,
            )

        self.assertEqual(returned["code"], "provider_quota_limited")
        self.assertTrue(any(item["code"] == "provider_quota_limited" for item in event["dataQuality"]))

    def test_provider_auth_notice_mentions_subscription_check(self) -> None:
        event = {**mexico_south_africa_event(), "dataQuality": []}
        source = {
            "source": "the-odds-api",
            "status": "error",
            "code": "provider_auth_error",
            "message": "The Odds API rejected the backend key or subscription. (INVALID_KEY)",
            "fetchedAt": "2026-06-11T18:00:00+00:00",
            "matchedEventIds": [],
        }
        with patch("sports_sources.enrich_events_with_the_odds_api", return_value=source):
            sports_sources._apply_world_cup_multi_market_odds(
                [event],
                date(2026, 6, 12),
                date(2026, 6, 14),
                ZoneInfo("Asia/Shanghai"),
                client=None,
            )

        auth_notice = next(item for item in event["dataQuality"] if item["code"] == "provider_auth_error")
        self.assertIn("订阅校验", auth_notice["message"])

    def test_partial_multi_market_match_adds_notice_to_unmatched_events(self) -> None:
        matched = {**mexico_south_africa_event(), "id": "wc-matched", "dataQuality": []}
        unmatched = {**mexico_south_africa_event(), "id": "wc-unmatched", "dataQuality": []}
        source = {
            "source": "the-odds-api",
            "status": "ok",
            "message": "multi-bookmaker odds matched for 1 World Cup events",
            "fetchedAt": "2026-06-11T18:00:00+00:00",
            "matchedEventIds": ["wc-matched"],
        }

        with patch("sports_sources.enrich_events_with_the_odds_api", return_value=source):
            sports_sources._apply_world_cup_multi_market_odds(
                [matched, unmatched],
                date(2026, 6, 12),
                date(2026, 6, 14),
                ZoneInfo("Asia/Shanghai"),
                client=None,
            )

        self.assertFalse(any(item["code"] == "multi_market_unmatched" for item in matched["dataQuality"]))
        self.assertTrue(any(item["code"] == "multi_market_unmatched" for item in unmatched["dataQuality"]))

    def test_odds_api_rotates_to_next_key_after_quota_limit(self) -> None:
        client = FakeOddsClient([
            FakeOddsResponse(429, {"message": "quota"}, {"x-requests-remaining": "0"}),
            FakeOddsResponse(200, [{"id": "provider-event"}], {"x-requests-remaining": "12"}),
        ])

        with tempfile.TemporaryDirectory() as tmp:
            with patch("wc_odds.CACHE_DIR", Path(tmp)):
                with patch.dict(
                    "os.environ",
                    {
                        "ODDS_API_KEYS": "first-key,second-key",
                        "ODDS_API_KEY": "",
                    },
                    clear=False,
                ):
                    events, source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )

        self.assertEqual(events, [{"id": "provider-event"}])
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[0]["params"]["apiKey"], "first-key")
        self.assertEqual(client.calls[1]["params"]["apiKey"], "second-key")
        self.assertEqual(source["status"], "ok")
        self.assertEqual(source["credentialIndex"], 2)
        self.assertEqual(source["credentialCount"], 2)
        self.assertEqual(source["credentialFailures"][0]["code"], "provider_quota_limited")

    def test_odds_api_config_strips_wrapping_quotes_from_deployment_keys(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "ODDS_API_KEY": '"primary-key"',
                "ODDS_API_KEYS": "'backup-one', \"backup-two\"",
            },
            clear=False,
        ):
            config = odds_api_config()

        self.assertEqual(config["apiKeys"], ["primary-key", "backup-one", "backup-two"])

    def test_odds_api_auth_error_preserves_provider_diagnostic_code(self) -> None:
        client = FakeOddsClient([
            FakeOddsResponse(
                401,
                {
                    "error_code": "INVALID_KEY",
                    "message": "The API key was invalid or not associated with a subscription.",
                },
            ),
        ])

        with tempfile.TemporaryDirectory() as tmp:
            with patch("wc_odds.CACHE_DIR", Path(tmp)):
                with patch.dict(
                    "os.environ",
                    {
                        "ODDS_API_KEY": "bad-key",
                        "ODDS_API_KEYS": "",
                    },
                    clear=False,
                ):
                    events, source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )

        self.assertEqual(events, [])
        self.assertEqual(source["status"], "error")
        self.assertEqual(source["code"], "provider_auth_error")
        self.assertEqual(source["providerError"]["providerErrorCode"], "INVALID_KEY")
        self.assertIn("INVALID_KEY", source["message"])
        self.assertEqual(source["credentialFailures"][0]["providerError"]["providerErrorCode"], "INVALID_KEY")

    def test_odds_api_usage_credit_error_is_negative_cached(self) -> None:
        client = FakeOddsClient([
            FakeOddsResponse(
                401,
                {
                    "error_code": "OUT_OF_USAGE_CREDITS",
                    "message": "Usage quota has been reached.",
                },
                {"x-requests-remaining": "8", "x-requests-used": "492", "x-requests-last": "0"},
            ),
        ])

        with tempfile.TemporaryDirectory() as tmp:
            with patch("wc_odds.CACHE_DIR", Path(tmp)):
                with patch.dict(
                    "os.environ",
                    {
                        "ODDS_API_KEY": "quota-key",
                        "ODDS_API_KEYS": "",
                    },
                    clear=False,
                ):
                    first_events, first_source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )
                    second_events, second_source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )

        self.assertEqual(first_events, [])
        self.assertEqual(second_events, [])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(first_source["code"], "provider_quota_limited")
        self.assertEqual(second_source["source"], "the-odds-api-cache")
        self.assertEqual(second_source["code"], "provider_quota_limited")
        self.assertEqual(second_source["providerError"]["providerErrorCode"], "OUT_OF_USAGE_CREDITS")

    def test_odds_api_cache_reuses_first_live_fetch(self) -> None:
        client = FakeOddsClient([
            FakeOddsResponse(200, [{"id": "cached-provider-event"}], {"x-requests-remaining": "99"}),
        ])

        with tempfile.TemporaryDirectory() as tmp:
            with patch("wc_odds.CACHE_DIR", Path(tmp)):
                with patch.dict(
                    "os.environ",
                    {
                        "ODDS_API_KEY": "cache-key",
                        "ODDS_API_KEYS": "",
                        "ODDS_API_CACHE_TTL_SECONDS": "",
                    },
                    clear=False,
                ):
                    first_events, first_source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )
                    second_events, second_source = fetch_the_odds_api_events(
                        date(2026, 6, 12),
                        date(2026, 6, 14),
                        ZoneInfo("Asia/Shanghai"),
                        client,
                    )
                    cache_files = list(Path(tmp).glob("wc_odds_api_*.json"))
                    cache_payload = json.loads(cache_files[0].read_text(encoding="utf-8"))

        self.assertEqual(first_events, [{"id": "cached-provider-event"}])
        self.assertEqual(second_events, first_events)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(first_source["source"], "the-odds-api")
        self.assertEqual(second_source["source"], "the-odds-api-cache")
        self.assertEqual(second_source["status"], "ok")
        self.assertEqual(len(cache_files), 1)
        self.assertEqual(cache_payload["ttl"], 21600)

    def test_odds_api_window_uses_provider_accepted_second_precision(self) -> None:
        window_from, window_to = _odds_api_window(
            date(2026, 6, 12),
            date(2026, 6, 14),
            ZoneInfo("Asia/Shanghai"),
        )

        self.assertEqual(window_from, "2026-06-10T16:00:00Z")
        self.assertEqual(window_to, "2026-06-15T15:59:59Z")
        self.assertNotIn(".", window_to)

    def test_ai_prompt_context_prioritizes_market_consensus(self) -> None:
        event = mexico_south_africa_event()
        odds, _ = normalize_the_odds_api_odds(
            multi_bookmaker_mexico_south_africa_event(),
            event,
            captured_at="2026-06-11T18:00:00+00:00",
        )
        event["odds"] = odds
        event["analysis"] = {"headline": "市场更看好 Mexico。"}
        context, limitations = build_prompt_context(event)

        self.assertEqual(limitations, [])
        self.assertEqual(context["odds"]["sourceSummary"]["mode"], "multi_bookmaker")
        self.assertGreaterEqual(len(context["odds"]["markets"]), 3)
        self.assertEqual(context["odds"]["markets"][0]["marketKey"], "h2h")
        self.assertIn("disagreement", context["odds"])
        first_outcome = context["odds"]["outcomes"][0]
        self.assertIn("medianNoVigProbability", first_outcome)
        self.assertIn("noVigProbabilityRange", first_outcome)

    def test_score_prompt_signals_include_live_polymarket_total_and_spread(self) -> None:
        signals = _context_signal_strings({
            "matchStage": "Group Stage",
            "baselineModel": {
                "primaryScoreline": {"label": "2-0"},
                "expectedGoals": {"home": 2.2, "away": 0.5},
            },
            "winDrawLoss": {"home": 0.8, "draw": 0.15, "away": 0.05},
            "bookmakerView": {"status": "available", "agreement": "aligned"},
            "polymarketView": {
                "status": "live_sports_page",
                "summary": "已获取 Polymarket sports page 数据。",
                "matchSummary": {
                    "probabilities": {"home": 0.925, "draw": 0.0575, "away": 0.0245},
                    "total": {"point": 3.5, "overPrice": 0.535, "underPrice": 0.465},
                    "spread": {
                        "point": -2.5,
                        "favoritePrice": 0.585,
                        "underdogPrice": 0.415,
                    },
                },
            },
        })

        self.assertIn("polymarket:live_sports_page", signals)
        self.assertIn("polymarket_total:O3.5:54%-U46%", signals)
        self.assertIn("polymarket_spread:-2.5:H58%-A42%", signals)

    def test_world_cup_profile_coverage_uses_local_json_payloads(self) -> None:
        coverage = load_profile_coverage()
        profiles = load_team_profiles()
        self.assertGreater(len(profiles), 0)
        self.assertGreater(len(coverage), 0)
        contexts, notices = build_team_context({
            "home": {"name": "United States", "code": "USA"},
            "away": {"name": "Paraguay", "code": "PAR"},
        })

        self.assertEqual(len(contexts), 2)
        self.assertTrue(all(ctx["teamId"] in ("USA", "PAR") for ctx in contexts))

    def test_korea_czechia_profiles_load_from_local_json(self) -> None:
        contexts, notices = build_team_context({
            "home": {"name": "South Korea", "code": "KOR"},
            "away": {"name": "Czechia", "code": "CZE"},
        })

        self.assertEqual(len(contexts), 2)
        self.assertEqual({ctx["teamId"] for ctx in contexts}, {"KOR", "CZE"})
        self.assertEqual(len(notices), 0)


class WorldCupPoissonMatrixTests(unittest.TestCase):
    def _event(self, markets, primary_outcomes=None):
        primary = primary_outcomes or []
        return {
            "odds": {
                "primaryMarket": {"outcomes": primary} if primary else {},
                "markets": markets,
            }
        }

    def test_full_inputs_produce_spread_and_total_source(self) -> None:
        event = self._event(
            markets=[
                {
                    "marketType": "handicap",
                    "outcomes": [
                        {"outcomeKey": "home", "point": -0.5},
                        {"outcomeKey": "away", "point": 0.5},
                    ],
                },
                {
                    "marketType": "total_goals",
                    "outcomes": [
                        {"outcomeKey": "over", "point": 2.5},
                        {"outcomeKey": "under", "point": 2.5},
                    ],
                },
            ],
            primary_outcomes=[
                {"outcomeKey": "home", "marginAdjustedProbability": 0.55},
                {"outcomeKey": "draw", "marginAdjustedProbability": 0.25},
                {"outcomeKey": "away", "marginAdjustedProbability": 0.20},
            ],
        )
        m = build_poisson_matrix(event)
        self.assertIsNotNone(m)
        self.assertEqual(m["source"], "spread_and_total")
        self.assertEqual(m["lambdaHome"], 1.0)
        self.assertEqual(m["lambdaAway"], 1.5)
        self.assertEqual(m["spreadPoint"], -0.5)
        self.assertEqual(m["totalPoint"], 2.5)
        # Top 5 must exist and all be valid X-Y scores
        self.assertEqual(len(m["top5"]), 5)
        for entry in m["top5"]:
            self.assertRegex(entry["score"], r"^\d-\d$")
            self.assertGreaterEqual(entry["probability"], 0)
        # Matrix has 25 cells
        self.assertEqual(len(m["matrix"]), 25)

    def test_h2h_only_falls_back_to_implied_lambdas(self) -> None:
        event = self._event(
            markets=[],
            primary_outcomes=[
                {"outcomeKey": "home", "marginAdjustedProbability": 0.50},
                {"outcomeKey": "draw", "marginAdjustedProbability": 0.28},
                {"outcomeKey": "away", "marginAdjustedProbability": 0.22},
            ],
        )
        m = build_poisson_matrix(event)
        self.assertIsNotNone(m)
        self.assertEqual(m["source"], "h2h_only")
        self.assertIsNone(m["spreadPoint"])
        self.assertIsNone(m["totalPoint"])
        # Home is favorite → lambdaHome > lambdaAway
        self.assertGreater(m["lambdaHome"], m["lambdaAway"])
        # 25 cells
        self.assertEqual(len(m["matrix"]), 25)

    def test_no_inputs_returns_none(self) -> None:
        self.assertIsNone(build_poisson_matrix({}))
        self.assertIsNone(build_poisson_matrix({"odds": {"primaryMarket": {"outcomes": []}, "markets": []}}))
        self.assertIsNone(build_poisson_matrix({"odds": {"primaryMarket": {}, "markets": []}}))

    def test_partial_h2h_outcomes_returns_none(self) -> None:
        event = self._event(
            markets=[],
            primary_outcomes=[
                {"outcomeKey": "home", "marginAdjustedProbability": 0.7},
                {"outcomeKey": "draw", "marginAdjustedProbability": 0.3},
                # missing away
            ],
        )
        self.assertIsNone(build_poisson_matrix(event))

    def test_matrix_probabilities_look_reasonable(self) -> None:
        # Balanced match (50/25/25) → top 5 should be dominated by 1-0, 1-1, 2-0, 2-1, 0-0
        event = self._event(
            markets=[],
            primary_outcomes=[
                {"outcomeKey": "home", "marginAdjustedProbability": 0.50},
                {"outcomeKey": "draw", "marginAdjustedProbability": 0.25},
                {"outcomeKey": "away", "marginAdjustedProbability": 0.25},
            ],
        )
        m = build_poisson_matrix(event)
        top_scores = [entry["score"] for entry in m["top5"]]
        self.assertIn("1-0", top_scores)
        # Top score probability should be in a reasonable range
        self.assertGreater(m["top5"][0]["probability"], 0.08)
        self.assertLess(m["top5"][0]["probability"], 0.25)

    def test_matrix_sums_to_less_than_one_for_truncated_grid(self) -> None:
        # 5x5 grid cuts off some tail mass
        event = self._event(
            markets=[],
            primary_outcomes=[
                {"outcomeKey": "home", "marginAdjustedProbability": 0.50},
                {"outcomeKey": "draw", "marginAdjustedProbability": 0.25},
                {"outcomeKey": "away", "marginAdjustedProbability": 0.25},
            ],
        )
        m = build_poisson_matrix(event)
        total = sum(m["matrix"].values())
        self.assertLess(total, 1.0)
        self.assertGreater(total, 0.85)  # most mass in 0-0..4-4


if __name__ == "__main__":
    unittest.main()
