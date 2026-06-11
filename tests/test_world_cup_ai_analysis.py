from __future__ import annotations

import unittest
from unittest.mock import patch

from wc_ai_analysis import AIAnalysisError, _coerce_json_object, validate_ai_output
from wc_match_analysis import has_prohibited_wording
from sports_sources import find_world_cup_event_by_id
from server import app


VALID_AI_RESPONSE = {
    "summary": "市场更看好墨西哥，但这只是概率信号。",
    "marketView": "调整后概率显示墨西哥领先，平局仍然需要考虑。",
    "historyAndStrengthView": "排名和世界杯经验让墨西哥的基础面更强。",
    "supportingFactors": ["市场概率和排名方向一致。"],
    "riskFactors": ["当前只看到一个赔率来源。"],
    "fanTakeaway": "普通球迷可以理解为墨西哥更被看好，但足球仍有不确定性。",
    "responsibleUseText": "这是数据解读，不是操作建议。",
}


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
        ]
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertTrue(has_prohibited_wording(phrase))

    def test_brace_like_malformed_json_is_invalid_provider_response(self) -> None:
        with self.assertRaises(AIAnalysisError) as raised:
            _coerce_json_object('provider said: {"summary": "ok", "riskFactors": [}')
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_empty_required_text_field_is_invalid_provider_response(self) -> None:
        response = dict(VALID_AI_RESPONSE, summary=" ")
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_empty_required_factor_list_is_invalid_provider_response(self) -> None:
        response = dict(VALID_AI_RESPONSE, supportingFactors=[])
        with self.assertRaises(AIAnalysisError) as raised:
            validate_ai_output(response)
        self.assertEqual(raised.exception.code, "invalid_provider_response")

    def test_responsible_text_is_backend_owned(self) -> None:
        response = dict(VALID_AI_RESPONSE, responsibleUseText="这不是投注建议。")
        validated = validate_ai_output(response)
        self.assertNotIn("投注", validated["responsibleUseText"])
        self.assertIn("赔率只是市场信号", validated["responsibleUseText"])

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


if __name__ == "__main__":
    unittest.main()
