"""Offline tests for the OpenF1 Pit Wall contract and strategy core."""

from __future__ import annotations

import unittest
from unittest.mock import patch

import f1_pitwall
import server


SESSION = {
    "session_key": 9001,
    "meeting_key": 7001,
    "meeting_name": "Synthetic Grand Prix",
    "session_name": "Race",
    "session_type": "Race",
    "circuit_short_name": "Test Ring",
    "country_code": "XX",
    "year": 2026,
    "date_start": "2026-11-01T12:00:00+00:00",
    "date_end": "2026-11-01T14:00:00+00:00",
    "status": "final",
}


def _bundle():
    return {
        "session": SESSION,
        "drivers": [
            {"driver_number": 1, "name_acronym": "AAA", "full_name": "Alpha One", "team_name": "A Team"},
            {"driver_number": 2, "name_acronym": "BBB", "full_name": "Bravo Two", "team_name": "B Team"},
            {"driver_number": 3, "name_acronym": "CCC", "full_name": "Charlie Three", "team_name": "C Team"},
        ],
        "laps": [
            {"driver_number": 1, "lap_number": 10, "lap_duration": 91.2},
            {"driver_number": 1, "lap_number": 11, "lap_duration": 91.4},
            {"driver_number": 2, "lap_number": 10, "lap_duration": 91.6},
            {"driver_number": 2, "lap_number": 11, "lap_duration": 91.7},
            {"driver_number": 3, "lap_number": 11, "lap_duration": 92.0},
        ],
        "stints": [
            {"driver_number": 1, "stint_number": 1, "lap_start": 1, "lap_end": 20, "compound": "MEDIUM", "tyre_age_at_start": 0},
            {"driver_number": 2, "stint_number": 1, "lap_start": 1, "lap_end": 20, "compound": "SOFT", "tyre_age_at_start": 0},
            {"driver_number": 3, "stint_number": 1, "lap_start": 1, "lap_end": 20, "compound": "HARD", "tyre_age_at_start": 0},
        ],
        "pit": [{"driver_number": 1, "lap_number": 4, "pit_duration": 2.5}],
        "intervals": [
            {"driver_number": 1, "date": "2026-11-01T13:00:00Z", "gap_to_leader": 0, "interval": 0},
            {"driver_number": 2, "date": "2026-11-01T13:00:00Z", "gap_to_leader": 1.4, "interval": 1.4},
            {"driver_number": 3, "date": "2026-11-01T13:00:00Z", "gap_to_leader": 8.2, "interval": 6.8},
        ],
        "position": [
            {"driver_number": 1, "date": "2026-11-01T13:00:00Z", "position": 1},
            {"driver_number": 2, "date": "2026-11-01T13:00:00Z", "position": 2},
            {"driver_number": 3, "date": "2026-11-01T13:00:00Z", "position": 3},
        ],
        "race_control": [{"date": "2026-11-01T13:00:00Z", "flag": "GREEN"}],
    }, ["openf1"] * 7, []


class PitwallCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        with f1_pitwall._FOCUS_LOCK:
            f1_pitwall._FOCUS_STATE.update({
                "session_key": None,
                "lap": None,
                "focus_driver": None,
                "mode": "replay",
                "pit_loss_seconds": None,
                "updated_at": None,
            })

    def test_leaderboard_normalizes_driver_and_tyre_fields(self) -> None:
        bundle, _sources, _warnings = _bundle()
        rows = f1_pitwall._build_leaderboard(bundle, 11)
        self.assertEqual([row["position"] for row in rows], [1, 2, 3])
        self.assertEqual(len({row["position"] for row in rows}), len(rows))
        self.assertEqual(rows[0]["acronym"], "AAA")
        self.assertEqual(rows[0]["compound"], "MEDIUM")
        self.assertEqual(rows[0]["tyre_age_laps"], 10)
        self.assertEqual(rows[1]["interval_ahead_s"], 1.4)

    def test_strategy_contract_and_deterministic_rejoin(self) -> None:
        bundle, sources, warnings = _bundle()
        with patch.object(f1_pitwall, "_find_session", return_value=(SESSION, "openf1")), \
             patch.object(f1_pitwall, "_load_bundle", return_value=(bundle, sources, warnings)):
            result = f1_pitwall.get_strategy(session_key="9001", driver="1", lap="11")
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "openf1-replay")
        self.assertEqual(result["focus_driver"]["acronym"], "AAA")
        self.assertEqual(result["session"]["current_lap"], 11)
        self.assertIn("summary_zh", result["pit_rejoin_simulation"])
        self.assertEqual(len(result["leaderboard_top10"]), 3)

    def test_focus_validation_and_state(self) -> None:
        state = f1_pitwall.set_focus({
            "session_key": "9001",
            "lap": 12,
            "focus_driver": 1,
            "mode": "live",
            "pit_loss_seconds": 23.5,
        })
        self.assertEqual(state["session_key"], "9001")
        self.assertEqual(state["pit_loss_seconds"], 23.5)
        with self.assertRaises(ValueError):
            f1_pitwall.set_focus({"session_key": "bad", "lap": 1, "focus_driver": 1, "mode": "replay"})


class PitwallRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = server.app.test_client()

    def test_sessions_route_passes_year(self) -> None:
        payload = {"ok": True, "source": "cache", "sessions": []}
        with patch("f1_pitwall.get_sessions", return_value=payload) as getter:
            response = self.client.get("/api/f1/pitwall/sessions?year=2026")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)
        getter.assert_called_once_with(year="2026")

    def test_strategy_route_maps_upstream_failure(self) -> None:
        with patch("f1_pitwall.get_strategy", side_effect=f1_pitwall.PitwallError("down")):
            response = self.client.get("/api/f1/pitwall/strategy?session_key=9001")
        self.assertEqual(response.status_code, 502)
        self.assertTrue(response.get_json()["error"])

    def test_focus_route_returns_json_state(self) -> None:
        response = self.client.post(
            "/api/f1/pitwall/focus",
            json={"session_key": "9001", "lap": 4, "focus_driver": 1, "mode": "replay"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])
        self.assertEqual(response.get_json()["focus_driver"], "1")


if __name__ == "__main__":
    unittest.main()

