"""Offline tests for F1 season/detail APIs (CONTRACT I1-I3) and MLB removal (J1)."""

from __future__ import annotations

import contextlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import cache_store
import f1_results
import logo_cache
import match_details
import server
import sports_sources
from sports_sources import ESPN_ENDPOINTS, DEFAULT_SPORTS, _normalize_espn_f1_events

TZ = ZoneInfo("Asia/Shanghai")


def _stub_http_client():
    """Avoid httpx parsing the host no_proxy env (breaks on [::1])."""
    return contextlib.nullcontext(object())


def _status(name: str, state: str, completed: bool) -> dict:
    return {"type": {"name": name, "state": state, "completed": completed, "shortDetail": name}}


def _final_status() -> dict:
    return _status("STATUS_FINAL", "post", True)


def _scheduled_status() -> dict:
    return _status("STATUS_SCHEDULED", "pre", False)


def _competitor(driver_id: str, order: int | None, name: str, short_name: str, country: str, winner: bool = False) -> dict:
    competitor: dict = {
        "id": driver_id,
        "winner": winner,
        "athlete": {"displayName": name, "shortName": short_name, "flag": {"alt": country}},
    }
    if order is not None:
        competitor["order"] = order
    return competitor


def _session(abbreviation: str, start: str, status: dict, competitors: list | None = None) -> dict:
    session: dict = {"id": f"comp-{abbreviation}", "date": start, "type": {"abbreviation": abbreviation}, "status": status}
    if competitors is not None:
        session["competitors"] = competitors
    return session


def _race_competitors() -> list[dict]:
    return [
        _competitor("5503", 1, "George Russell", "G. Russell", "Britain", winner=True),
        _competitor("5829", 2, "Kimi Antonelli", "K. Antonelli", "Italy"),
        _competitor("5752", 3, "Oscar Piastri", "O. Piastri", "Australia"),
    ]


def _season_raw() -> dict:
    return {
        "events": [
            {
                "id": "600057427",
                "name": "Qatar Airways Australian Grand Prix",
                "shortName": "Qatar Airways Australian GP",
                "date": "2026-03-06T01:30Z",
                "endDate": "2026-03-08T04:00Z",
                "circuit": {
                    "fullName": "Melbourne Grand Prix Circuit",
                    "address": {"city": "Melbourne", "country": "Australia"},
                },
                "competitions": [
                    _session("FP1", "2026-03-06T01:30Z", _final_status(), _race_competitors()),
                    _session("FP2", "2026-03-06T05:00Z", _final_status(), _race_competitors()),
                    _session("FP3", "2026-03-07T01:30Z", _final_status(), _race_competitors()),
                    _session("Qual", "2026-03-07T05:00Z", _final_status(), _race_competitors()),
                    _session("Race", "2026-03-08T04:00Z", _final_status(), _race_competitors()),
                ],
            },
            {
                "id": "600057428",
                "name": "Heineken Chinese Grand Prix",
                "shortName": "Heineken Chinese GP",
                "date": "2026-03-13T03:30Z",
                "endDate": "2026-03-15T07:00Z",
                "circuit": {
                    "fullName": "Shanghai International Circuit",
                    "address": {"city": "Shanghai", "country": "China"},
                },
                "competitions": [
                    _session("FP1", "2026-03-13T03:30Z", _scheduled_status(), []),
                    _session("SS", "2026-03-13T07:30Z", _scheduled_status(), []),
                    _session("SR", "2026-03-14T03:00Z", _scheduled_status(), []),
                    _session("Qual", "2026-03-14T07:00Z", _scheduled_status(), []),
                    _session("Race", "2026-03-15T07:00Z", _scheduled_status(), []),
                ],
            },
        ]
    }


STANDINGS_FIXTURE = {
    "drivers": [
        {"rank": 1, "name": "Kimi Antonelli", "shortName": "K. Antonelli", "abbreviation": "ANT", "country": "Italy", "points": 380},
        {"rank": 2, "name": "Max Verstappen", "shortName": "M. Verstappen", "abbreviation": "VER", "country": "Netherlands", "points": 261},
    ],
    "constructors": [
        {"rank": 1, "name": "Mercedes", "shortName": "Mercedes", "points": 630, "color": "00D2BE"},
    ],
}


def _season_fetch_result() -> dict:
    return {
        "events": _normalize_espn_f1_events(_season_raw(), TZ),
        "warnings": [],
        "source": {"status": "ok", "fetchedAt": "2026-03-01T00:00:00+00:00"},
    }


# ------------------------------------------------------------------ I1 fields


class F1NormalizerFieldsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.events = _normalize_espn_f1_events(_season_raw(), TZ)
        self.by_id = {event["id"]: event for event in self.events}

    def test_session_metadata_added(self) -> None:
        race = self.by_id["f1-600057427-race"]
        self.assertEqual(race["f1EventId"], "600057427")
        self.assertEqual(race["sessionKey"], "race")
        self.assertEqual(race["sessionAbbr"], "Race")
        self.assertEqual(race["round"], 1)
        self.assertEqual(race["f1EventName"], "Qatar Airways Australian Grand Prix")
        self.assertEqual(race["f1EventShortName"], "Qatar Airways Australian GP")
        self.assertEqual(race["f1CircuitCity"], "Melbourne")
        self.assertEqual(race["f1CircuitCountry"], "Australia")
        self.assertEqual(race["f1EventEndTime"], "2026-03-08T04:00Z")
        self.assertEqual(race["stage"], "Round 1 · 正赛")

    def test_finished_session_winner_and_podium(self) -> None:
        race = self.by_id["f1-600057427-race"]
        self.assertTrue(race["resultsAvailable"])
        self.assertEqual(race["winner"], {"name": "George Russell", "shortName": "G. Russell", "country": "Britain"})
        self.assertEqual([entry["position"] for entry in race["podium"]], [1, 2, 3])
        self.assertEqual(race["podium"][1]["name"], "Kimi Antonelli")

    def test_upcoming_session_has_no_results(self) -> None:
        race = self.by_id["f1-600057428-race"]
        self.assertFalse(race["resultsAvailable"])
        self.assertIsNone(race["winner"])
        self.assertEqual(race["podium"], [])
        self.assertEqual(race["round"], 2)

    def test_sprint_session_mapping(self) -> None:
        sprint = self.by_id["f1-600057428-sprintRace"]
        sprint_qualy = self.by_id["f1-600057428-sprintQualy"]
        self.assertEqual(sprint["sessionAbbr"], "SR")
        self.assertEqual(sprint["sessionKey"], "sprintRace")
        self.assertEqual(sprint_qualy["sessionAbbr"], "SS")
        self.assertEqual(sprint_qualy["sessionKey"], "sprintQualy")


# -------------------------------------------------------------------- Season


class F1SeasonTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._root = Path(self._temp_dir.name)
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", self._root)
        self._cache_patch.start()
        self._client_patch = patch.object(f1_results, "_http_client", _stub_http_client)
        self._client_patch.start()

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _run(self) -> dict:
        with patch.object(f1_results, "_fetch_espn_f1_season", return_value=_season_fetch_result()), \
             patch.object(f1_results, "_fetch_f1_standings", return_value=dict(STANDINGS_FIXTURE)):
            return f1_results.get_f1_season(2026)

    def test_groups_weekends_and_sessions(self) -> None:
        season = self._run()
        self.assertEqual(season["sport"], "f1")
        self.assertEqual(season["year"], 2026)
        self.assertEqual(season["season"], {"year": 2026, "label": "2026 赛季"})
        self.assertEqual(season["source"], "espn-f1")
        self.assertEqual(season["cacheStatus"], "miss")
        weekends = season["weekends"]
        self.assertEqual([weekend["round"] for weekend in weekends], [1, 2])
        australia = weekends[0]
        self.assertEqual(australia["id"], "600057427")
        self.assertEqual(australia["status"], "final")
        self.assertEqual(australia["circuit"], "Melbourne Grand Prix Circuit")
        self.assertEqual(australia["venue"], "Melbourne Grand Prix Circuit · Melbourne, Australia")
        self.assertEqual(australia["winner"]["name"], "George Russell")
        self.assertEqual(len(australia["podium"]), 3)
        self.assertEqual([item["key"] for item in australia["sessions"]], ["fp1", "fp2", "fp3", "qualy", "race"])
        self.assertEqual([item["abbr"] for item in australia["sessions"]], ["FP1", "FP2", "FP3", "Qual", "Race"])
        self.assertEqual([item["label"] for item in australia["sessions"]][-1], "正赛")
        self.assertTrue(australia["sessions"][-1]["resultsAvailable"])
        china = weekends[1]
        self.assertEqual(china["status"], "upcoming")
        self.assertIsNone(china["winner"])
        self.assertEqual([item["abbr"] for item in china["sessions"]], ["FP1", "SS", "SR", "Qual", "Race"])

    def test_standings_and_warnings(self) -> None:
        season = self._run()
        self.assertEqual(season["standings"]["drivers"][0]["name"], "Kimi Antonelli")
        self.assertEqual(season["standings"]["drivers"][0]["points"], 380)
        self.assertEqual(season["standings"]["constructors"][0]["name"], "Mercedes")
        self.assertEqual(season["warnings"], [])

    def test_standings_failure_returns_null_with_warning(self) -> None:
        with patch.object(f1_results, "_fetch_espn_f1_season", return_value=_season_fetch_result()), \
             patch.object(f1_results, "_fetch_f1_standings", side_effect=RuntimeError("down")):
            season = f1_results.get_f1_season(2026)
        self.assertIsNone(season["standings"])
        self.assertTrue(any("standings unavailable" in warning for warning in season["warnings"]))

    def test_second_request_hits_file_cache(self) -> None:
        first = self._run()
        with patch.object(f1_results, "_fetch_espn_f1_season", side_effect=AssertionError("must not refetch")), \
             patch.object(f1_results, "_fetch_f1_standings", side_effect=AssertionError("must not refetch")):
            second = f1_results.get_f1_season(2026)
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(second["weekends"], first["weekends"])
        cache_files = list(self._root.glob("f1_season_*.json"))
        self.assertEqual(len(cache_files), 1)
        payload = json.loads(cache_files[0].read_text(encoding="utf-8"))
        self.assertEqual(payload["ttl"], 1800)

    def test_invalid_year(self) -> None:
        for year in ("abc", 1999, 2101):
            with self.subTest(year=year):
                with self.assertRaises(ValueError):
                    f1_results.get_f1_season(year)

    def test_upstream_failure_raises(self) -> None:
        error_result = {"events": [], "warnings": [], "source": {"status": "error", "message": "espn down"}}
        with patch.object(f1_results, "_fetch_espn_f1_season", return_value=error_result):
            with self.assertRaises(f1_results.F1ResultsError):
                f1_results.get_f1_season(2026)


# -------------------------------------------------------------------- Detail


def _detail_core_event() -> dict:
    def ref(driver_id: str, kind: str) -> dict:
        return {"$ref": f"https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/events/600057427/competitions/401839032/competitors/{driver_id}/{kind}"}

    def competitor(driver_id: str, order: int, start_order: int, team: str, number: str) -> dict:
        return {
            "id": driver_id,
            "order": order,
            "startOrder": start_order,
            "athlete": {"$ref": f"https://sports.core.api.espn.com/v2/sports/racing/athletes/{driver_id}"},
            "status": ref(driver_id, "status"),
            "statistics": ref(driver_id, "statistics"),
            "vehicle": {"number": number, "manufacturer": team, "teamColor": "00D2BE"},
        }

    return {
        "id": "600057427",
        "name": "Qatar Airways Australian Grand Prix",
        "shortName": "Qatar Airways Australian GP",
        "circuit": {"$ref": "https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/circuits/601"},
        "competitions": [
            {
                "id": "401839032",
                "date": "2026-03-08T04:00Z",
                "type": {"abbreviation": "Race"},
                "status": {"$ref": "https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/events/600057427/competitions/401839032/status"},
                "statistics": {"$ref": "https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/events/600057427/competitions/401839032/statistics"},
                "competitors": [
                    competitor("5503", 1, 1, "Mercedes", "63"),
                    competitor("5829", 2, 2, "Mercedes", "12"),
                    competitor("5752", 3, 5, "McLaren", "81"),
                ],
            }
        ],
    }


def _driver_statistics(place: int, laps: int, total_time: str | None, total_ms: float | None, points: int, behind_ms: float | None = None) -> dict:
    stats = [
        {"name": "place", "value": float(place), "displayValue": str(place)},
        {"name": "lapsCompleted", "value": float(laps), "displayValue": str(laps)},
        {"name": "championshipPts", "value": float(points), "displayValue": str(points)},
    ]
    if total_time is not None:
        stats.append({"name": "totalTime", "value": total_ms, "displayValue": total_time})
    if behind_ms is not None:
        stats.append({"name": "behindTime", "value": behind_ms, "displayValue": f"+{behind_ms / 1000:.3f}"})
    return {"splits": {"categories": [{"name": "general", "stats": stats}]}}


def _driver_status(value: str) -> dict:
    type_name = "STATUS_CLASSIFIED" if value == "Classified" else "STATUS_RETIRED"
    return {"displayValue": value, "type": {"name": type_name, "shortDetail": value}}


DRIVER_PROFILES = {
    "5503": {"displayName": "George Russell", "shortName": "G. Russell", "flag": {"alt": "Britain"}},
    "5829": {"displayName": "Kimi Antonelli", "shortName": "K. Antonelli", "flag": {"alt": "Italy"}},
    "5752": {"displayName": "Oscar Piastri", "shortName": "O. Piastri", "flag": {"alt": "Australia"}},
}
DRIVER_STATS = {
    "5503": _driver_statistics(1, 58, "1:23:06.801", 4986801.0, 25),
    "5829": _driver_statistics(2, 58, "1:23:09.775", 4989775.0, 18, behind_ms=2974.0),
    "5752": _driver_statistics(3, 0, None, None, 0),
}
DRIVER_STATUS = {"5503": _driver_status("Classified"), "5829": _driver_status("Classified"), "5752": _driver_status("Retired")}
SVG_BYTES = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 96"><path d="M10 10 L150 10"/></svg>'
)
CIRCUIT_FIXTURE = {
    "id": "601",
    "fullName": "Melbourne Grand Prix Circuit",
    "length": "5.303 km",
    "distance": "307.574 km",
    "laps": 58,
    "turns": 16,
    "direction": "Clockwise",
    "type": "Street",
    "address": {"city": "Melbourne", "country": "Australia"},
    "diagrams": [
        {"href": "https://a.espncdn.com/i/venues/f1/circuit/241.svg", "rel": ["full", "circuit"]},
        {"href": "https://a.espncdn.com/i/venues/f1/circuit/241.jpg", "rel": ["full", "circuit"]},
        {"href": "https://a.espncdn.com/i/venues/f1/circuit-info/241.svg", "rel": ["full", "circuit-info"]},
        {"href": "https://a.espncdn.com/i/venues/f1/day/241.svg", "rel": ["full", "day"]},
    ],
}
COMPETITION_STATS_FIXTURE = {"stats": [{"name": "laps", "value": 58.0}, {"name": "length", "value": 306.0}]}


class F1DetailTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._root = Path(self._temp_dir.name)
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", self._root)
        self._cache_patch.start()
        self._client_patch = patch.object(f1_results, "_http_client", _stub_http_client)
        self._client_patch.start()
        self.ref_calls: list[str] = []

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _fake_ref_json(self, client, ref, cache_key, ttl):  # type: ignore[no-untyped-def]
        self.ref_calls.append(ref)
        for driver_id in DRIVER_PROFILES:
            if f"/competitors/{driver_id}/statistics" in ref:
                return DRIVER_STATS[driver_id]
            if f"/competitors/{driver_id}/status" in ref:
                return DRIVER_STATUS[driver_id]
            if f"/athletes/{driver_id}" in ref:
                return DRIVER_PROFILES[driver_id]
        raise AssertionError(f"unexpected ref: {ref}")

    def _run(self, status: str = "final") -> dict:
        with patch.object(f1_results, "_load_core_event", return_value=_detail_core_event()), \
             patch.object(f1_results, "_load_session_status", return_value=status), \
             patch.object(f1_results, "_load_circuit", return_value=CIRCUIT_FIXTURE), \
             patch.object(f1_results, "_load_competition_statistics", return_value=COMPETITION_STATS_FIXTURE), \
             patch.object(f1_results, "_load_ref_json", side_effect=self._fake_ref_json):
            return f1_results.get_f1_detail("f1-600057427-race")

    def test_finished_race_results(self) -> None:
        detail = self._run()
        self.assertEqual(detail["sport"], "f1")
        self.assertEqual(detail["id"], "f1-600057427-race")
        self.assertEqual(detail["source"], "espn-core")
        self.assertEqual(detail["status"], "final")
        self.assertEqual(detail["session"], {
            "key": "race", "abbr": "Race", "label": "正赛",
            "startTime": "2026-03-08T12:00:00+08:00",
            "dateKey": "2026-03-08", "time": "12:00",
        })
        self.assertEqual(detail["event"], {
            "id": "600057427",
            "name": "Qatar Airways Australian Grand Prix",
            "circuit": "Melbourne Grand Prix Circuit",
            "city": "Melbourne",
            "country": "Australia",
            "circuitId": "601",
            "circuitLength": "5.303 km",
            "circuitDistance": "307.574 km",
            "circuitLaps": 58,
            "circuitTurns": 16,
            "circuitDirection": "Clockwise",
            "circuitType": "Street",
            "circuitMapUrl": "/api/f1/circuit/601.svg",
        })
        self.assertEqual(detail["summary"], {
            "laps": 58, "length": 306, "classified": 2,
            "winner": "George Russell", "winnerTeam": "Mercedes",
        })
        results = detail["results"]
        self.assertEqual(len(results), 3)
        winner = results[0]
        self.assertEqual(winner, {
            "position": 1,
            "startPosition": 1,
            "driver": "George Russell",
            "shortName": "G. Russell",
            "country": "Britain",
            "team": "Mercedes",
            "number": "63",
            "status": "Classified",
            "laps": 58,
            "time": "1:23:06.801",
            "points": 25,
            "gap": "-",
        })
        second = results[1]
        self.assertEqual((second["position"], second["gap"], second["points"]), (2, "+2.974", 18))
        retired = results[2]
        self.assertEqual((retired["position"], retired["status"], retired["time"], retired["gap"], retired["points"]), (3, "Retired", None, None, None))

    def test_classified_drivers_skip_status_requests(self) -> None:
        detail = self._run()
        status_refs = [ref for ref in self.ref_calls if ref.endswith("/status")]
        stats_refs = [ref for ref in self.ref_calls if ref.endswith("/statistics")]
        athlete_refs = [ref for ref in self.ref_calls if "/athletes/" in ref]
        # Only the retired driver (no totalTime) still needs a status request.
        self.assertEqual(len(status_refs), 1)
        self.assertIn("/5752/status", status_refs[0])
        self.assertEqual(len(stats_refs), 3)
        self.assertEqual(len(athlete_refs), 3)
        self.assertEqual([row["status"] for row in detail["results"]], ["Classified", "Classified", "Retired"])

    def test_request_count_for_22_car_race(self) -> None:
        missing_time = 6
        drivers = []
        for index in range(1, 23):
            driver_id = str(5000 + index)
            drivers.append({
                "id": driver_id,
                "order": index,
                "startOrder": index,
                "athlete": {"$ref": f"https://sports.core.api.espn.com/v2/sports/racing/athletes/{driver_id}"},
                "status": {"$ref": f"https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/events/600057427/competitions/401839032/competitors/{driver_id}/status"},
                "statistics": {"$ref": f"https://sports.core.api.espn.com/v2/sports/racing/leagues/f1/events/600057427/competitions/401839032/competitors/{driver_id}/statistics"},
                "vehicle": {"number": str(index), "manufacturer": "Mercedes"},
            })
        core_event = dict(_detail_core_event())
        core_event["competitions"] = [dict(_detail_core_event()["competitions"][0], competitors=drivers)]
        calls: list[str] = []

        def fake_ref_json(client, ref, cache_key, ttl):  # type: ignore[no-untyped-def]
            calls.append(ref)
            driver_id = ref.split("/")[-2] if ref.endswith(("/status", "/statistics")) else ref.rsplit("/", 1)[-1]
            index = int(driver_id) - 5000
            missing = index > 22 - missing_time
            if ref.endswith("/statistics"):
                rows = [{"name": "place", "value": float(index), "displayValue": str(index)},
                        {"name": "lapsCompleted", "value": 50.0, "displayValue": "50"},
                        {"name": "championshipPts", "value": 0.0, "displayValue": "0"}]
                if not missing:
                    rows.append({"name": "totalTime", "value": 5000000.0 + index * 1000, "displayValue": f"1:2{index}:00.000"})
                return {"splits": {"categories": [{"name": "general", "stats": rows}]}}
            if ref.endswith("/status"):
                return _driver_status("Retired" if missing else "Classified")
            return {"displayName": f"Driver {index}", "shortName": f"D. {index}", "flag": {"alt": "Britain"}}

        with patch.object(f1_results, "_load_core_event", return_value=core_event), \
             patch.object(f1_results, "_load_session_status", return_value="final"), \
             patch.object(f1_results, "_load_circuit", return_value=CIRCUIT_FIXTURE), \
             patch.object(f1_results, "_load_competition_statistics", return_value=COMPETITION_STATS_FIXTURE), \
             patch.object(f1_results, "_load_ref_json", side_effect=fake_ref_json):
            detail = f1_results.get_f1_detail("f1-600057427-race")

        status_calls = [ref for ref in calls if ref.endswith("/status")]
        self.assertEqual(len(calls), 50)  # 22 stats + 22 athletes + 6 statuses
        self.assertLessEqual(len(status_calls), 8)
        self.assertLessEqual(len(calls), 52)
        self.assertEqual(detail["results"][0]["status"], "Classified")
        self.assertEqual(detail["results"][-1]["status"], "Retired")
        self.assertEqual(sum(1 for row in detail["results"] if row["status"] == "Classified"), 16)
        self.assertEqual(sum(1 for row in detail["results"] if row["status"] == "Retired"), 6)

    def test_final_result_is_cached_for_30_days(self) -> None:
        first = self._run()
        with patch.object(f1_results, "_load_core_event", side_effect=AssertionError("must not refetch")):
            second = f1_results.get_f1_detail("f1-600057427-race")
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(second["results"], first["results"])
        results_files = list((self._root / "f1_results").glob("*.json"))
        self.assertTrue(results_files)
        payload = json.loads(results_files[0].read_text(encoding="utf-8"))
        self.assertEqual(payload["ttl"], f1_results.FINAL_TTL)
        self.assertTrue((self._root / "f1_events" / "600057427.json").is_file())

    def test_upcoming_session_has_empty_results(self) -> None:
        detail = self._run(status="upcoming")
        self.assertEqual(detail["status"], "upcoming")
        self.assertEqual(detail["results"], [])
        self.assertIsNone(detail["summary"])
        self.assertEqual(detail["session"]["key"], "race")
        cache_files = list((self._root / "f1_results").glob("*.json"))
        self.assertTrue(cache_files)
        payload = json.loads(cache_files[0].read_text(encoding="utf-8"))
        self.assertEqual(payload["ttl"], 600)

    def test_live_session_ttl(self) -> None:
        detail = self._run(status="live")
        self.assertEqual(detail["status"], "live")
        self.assertEqual(detail["results"], [])
        cache_files = list((self._root / "f1_results").glob("*.json"))
        payload = json.loads(cache_files[0].read_text(encoding="utf-8"))
        self.assertEqual(payload["ttl"], 30)

    def test_invalid_detail_id(self) -> None:
        for event_id in ("f1-600057427-warmup", "600057427-race", "f1-abc-race", "nba-401909936"):
            with self.subTest(event_id=event_id):
                with self.assertRaises(ValueError):
                    f1_results.get_f1_detail(event_id)

    def test_upstream_failure_raises(self) -> None:
        with patch.object(f1_results, "_load_core_event", side_effect=f1_results.F1ResultsError("espn down")):
            with self.assertRaises(f1_results.F1ResultsError):
                f1_results.get_f1_detail("f1-600057427-race")

    def test_parse_f1_detail_id(self) -> None:
        self.assertEqual(f1_results.parse_f1_detail_id("f1-600057427-sprintRace"), (600057427, "sprintRace"))
        self.assertEqual(f1_results.parse_f1_detail_id("f1-600057448-fp1"), (600057448, "fp1"))


# ------------------------------------------------------- match-detail dispatch


class MatchDetailF1DispatchTests(unittest.TestCase):
    def test_match_details_delegates_f1(self) -> None:
        payload = {"sport": "f1", "id": "f1-600057427-race", "status": "final", "results": []}
        with patch.object(f1_results, "get_f1_detail", return_value=payload) as getter:
            result = match_details.get_match_detail(sport="f1", event_id="f1-600057427-race")
        getter.assert_called_once_with("f1-600057427-race")
        self.assertEqual(result, payload)

    def test_match_details_rejects_bad_f1_id(self) -> None:
        with self.assertRaises(ValueError):
            match_details.get_match_detail(sport="f1", event_id="f1-600057427-warmup")

    def test_match_details_maps_f1_error_to_502_semantics(self) -> None:
        with patch.object(f1_results, "get_f1_detail", side_effect=f1_results.F1ResultsError("down")):
            with self.assertRaises(match_details.MatchDetailError):
                match_details.get_match_detail(sport="f1", event_id="f1-600057427-race")


# ------------------------------------------------------------------ routes


class F1ServerRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = server.app.test_client()
        self._temp_dir = tempfile.TemporaryDirectory()
        self._dist_dir = Path(self._temp_dir.name)
        (self._dist_dir / "index.html").write_text("<html>f1 shell</html>", encoding="utf-8")
        self._dist_patch = patch.object(server, "DIST_DIR", self._dist_dir)
        self._dist_patch.start()

    def tearDown(self) -> None:
        self._dist_patch.stop()
        self._temp_dir.cleanup()

    def test_f1_page_serves_spa_shell(self) -> None:
        response = self.client.get("/f1")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"f1 shell", response.data)
        finally:
            response.close()

    def test_season_endpoint_success(self) -> None:
        payload = {"sport": "f1", "year": 2026, "weekends": [], "standings": None}
        with patch.object(f1_results, "get_f1_season", return_value=payload) as getter:
            response = self.client.get("/api/f1/season?year=2026")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)
        getter.assert_called_once_with(year="2026", timezone_name="Asia/Shanghai")

    def test_season_endpoint_invalid_year(self) -> None:
        response = self.client.get("/api/f1/season?year=1999")
        self.assertEqual(response.status_code, 400)
        body = response.get_json()
        self.assertTrue(body.get("error"))
        self.assertEqual(body.get("httpStatus"), 400)

    def test_season_endpoint_upstream_failure(self) -> None:
        with patch.object(f1_results, "get_f1_season", side_effect=f1_results.F1ResultsError("down")):
            response = self.client.get("/api/f1/season")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json().get("retryAfterMs"), 30000)

    def test_match_detail_f1_route(self) -> None:
        payload = {"sport": "f1", "id": "f1-600057427-race", "status": "final", "results": []}
        with patch.object(match_details, "get_match_detail", return_value=payload):
            response = self.client.get("/api/match-detail?sport=f1&id=f1-600057427-race")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)

    def test_match_detail_f1_bad_id_returns_400(self) -> None:
        response = self.client.get("/api/match-detail?sport=f1&id=f1-600057427-warmup")
        self.assertEqual(response.status_code, 400)


# ------------------------------------------------------------- circuit maps


class CircuitMetadataTests(unittest.TestCase):
    def test_derives_k1_fields(self) -> None:
        metadata = f1_results.circuit_metadata(CIRCUIT_FIXTURE)
        self.assertEqual(metadata, {
            "circuitId": "601",
            "circuitLength": "5.303 km",
            "circuitDistance": "307.574 km",
            "circuitLaps": 58,
            "circuitTurns": 16,
            "circuitDirection": "Clockwise",
            "circuitType": "Street",
            "circuitMapUrl": "/api/f1/circuit/601.svg",
        })

    def test_missing_fields_are_null(self) -> None:
        metadata = f1_results.circuit_metadata({"fullName": "Somewhere"})
        self.assertEqual(metadata, {
            "circuitId": None,
            "circuitLength": None,
            "circuitDistance": None,
            "circuitLaps": None,
            "circuitTurns": None,
            "circuitDirection": None,
            "circuitType": None,
            "circuitMapUrl": None,
        })
        self.assertEqual(f1_results.circuit_metadata(None)["circuitId"], None)


class CircuitSvgTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._root = Path(self._temp_dir.name)
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", self._root)
        self._cache_patch.start()
        self._client_patch = patch.object(f1_results, "_http_client", _stub_http_client)
        self._client_patch.start()
        self.client = server.app.test_client()

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _svg_path(self) -> Path:
        return self._root / "f1_circuits" / "601.svg"

    def test_svg_downloaded_validated_and_cached(self) -> None:
        calls: list[str] = []

        def fake_fetch(client, url):  # type: ignore[no-untyped-def]
            calls.append(url)
            return SVG_BYTES

        with patch.object(f1_results, "_load_circuit_by_id", return_value=CIRCUIT_FIXTURE), \
             patch.object(f1_results, "_fetch_circuit_svg", side_effect=fake_fetch):
            response = self.client.get("/api/f1/circuit/601.svg")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.headers["Content-Type"].startswith("image/svg+xml"))
            self.assertEqual(response.headers["Cache-Control"], "public, max-age=31536000, immutable")
            self.assertEqual(response.data, SVG_BYTES)
        finally:
            response.close()
        self.assertEqual(calls, ["https://a.espncdn.com/i/venues/f1/circuit/241.svg"])
        self.assertTrue(self._svg_path().is_file())
        self.assertEqual(self._svg_path().read_bytes(), SVG_BYTES)

    def test_second_request_hits_disk_and_supports_304(self) -> None:
        with patch.object(f1_results, "_load_circuit_by_id", return_value=CIRCUIT_FIXTURE), \
             patch.object(f1_results, "_fetch_circuit_svg", return_value=SVG_BYTES):
            first = self.client.get("/api/f1/circuit/601.svg")
        try:
            etag = first.headers["ETag"]
        finally:
            first.close()
        with patch.object(f1_results, "_load_circuit_by_id", side_effect=AssertionError("must not refetch")), \
             patch.object(f1_results, "_fetch_circuit_svg", side_effect=AssertionError("must not refetch")):
            second = self.client.get("/api/f1/circuit/601.svg", headers={"If-None-Match": etag})
        try:
            self.assertEqual(second.status_code, 304)
        finally:
            second.close()

    def test_invalid_circuit_id_400_no_store(self) -> None:
        for circuit_id in ("abc", "12x", "1234567", ""):
            with self.subTest(circuit_id=circuit_id):
                response = self.client.get(f"/api/f1/circuit/{circuit_id or 'x'}.svg")
                try:
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                finally:
                    response.close()

    def test_missing_diagram_returns_404_no_store(self) -> None:
        circuit = dict(CIRCUIT_FIXTURE, diagrams=[])
        with patch.object(f1_results, "_load_circuit_by_id", return_value=circuit), \
             patch.object(f1_results, "_fetch_circuit_svg", side_effect=AssertionError("must not download")):
            response = self.client.get("/api/f1/circuit/601.svg")
        try:
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        finally:
            response.close()
        self.assertFalse(self._svg_path().exists())

    def test_upstream_failure_returns_404_no_store(self) -> None:
        with patch.object(f1_results, "_load_circuit_by_id", side_effect=f1_results.F1ResultsError("espn down")):
            response = self.client.get("/api/f1/circuit/999.svg")
        try:
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        finally:
            response.close()

    def test_non_svg_payload_rejected(self) -> None:
        class FakeResponse:
            content = b"<html>not svg</html>"

            def raise_for_status(self) -> None:
                return None

        class FakeClient:
            def get(self, url: str) -> FakeResponse:  # noqa: ARG002
                return FakeResponse()

        with self.assertRaises(f1_results.F1ResultsError):
            f1_results._fetch_circuit_svg(FakeClient(), "https://example.test/x.svg")
        self.assertFalse(self._svg_path().exists())

    def test_get_circuit_svg_uses_cache_without_network(self) -> None:
        path = self._svg_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(SVG_BYTES)
        with patch.object(f1_results, "_http_client", side_effect=AssertionError("must not construct client")):
            self.assertEqual(f1_results.get_circuit_svg("601"), path)

    def test_validate_circuit_id(self) -> None:
        self.assertEqual(f1_results.validate_circuit_id("601"), "601")
        for value in ("abc", "12x", "", "1234567"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    f1_results.validate_circuit_id(value)


# ---------------------------------------------------------------- MLB removal


class MlbRemovalTests(unittest.TestCase):
    def test_default_sports_no_mlb(self) -> None:
        self.assertEqual(DEFAULT_SPORTS, ("nba", "tennis", "f1"))
        self.assertEqual(server.DEFAULT_SPORTS, ("nba", "tennis", "f1"))
        self.assertNotIn("mlb", ESPN_ENDPOINTS)

    def test_mlb_source_is_unsupported(self) -> None:
        result = sports_sources._fetch_requested_sport("mlb", date(2026, 11, 6), date(2026, 11, 6), TZ)
        self.assertEqual(result["source"]["status"], "unsupported")
        self.assertEqual(result["events"], [])

    def test_mlb_only_schedule_request_returns_error(self) -> None:
        result = sports_sources.fetch_schedule(days=1, sports=["mlb"], timezone_name="Asia/Shanghai")
        self.assertTrue(result["error"])
        self.assertEqual(result["httpStatus"], 502)
        self.assertEqual(result["sources"]["mlb"]["status"], "unsupported")

    def test_logo_cache_no_mlb(self) -> None:
        self.assertEqual(logo_cache.SUPPORTED_SPORTS, ("nba", "nhl"))
        self.assertNotIn("mlb", logo_cache.SPORT_ENDPOINTS)
        with self.assertRaises(ValueError):
            logo_cache.validate_logo_request("mlb", "nyy")


if __name__ == "__main__":
    unittest.main()
