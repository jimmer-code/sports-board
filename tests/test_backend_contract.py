"""Offline contract tests for the backend upgrade (CONTRACT section A).

Every ESPN payload below is synthetic: no network access and no writes outside
a temporary cache directory.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import sports_sources
from schedule_response_cache import _schedule_ttl
from sports_sources import (
    _build_days,
    _espn_day_ttl,
    _espn_query_dates,
    _fetch_espn_f1_schedule,
    _fetch_espn_tennis,
    _fetch_f1_schedule,
    _normalize_espn_f1_events,
    _normalize_f1_events,
    _normalize_match_event,
    _normalize_outcome,
    _normalize_status,
    _normalize_tennis_events,
    _status_detail,
    normalize_schedule_request,
)

TZ = ZoneInfo("Asia/Shanghai")


def _espn_status(
    name: str,
    state: str,
    completed: bool,
    short_detail: str | None = None,
    description: str | None = None,
) -> dict:
    status_type = {"name": name, "state": state, "completed": completed}
    if short_detail is not None:
        status_type["shortDetail"] = short_detail
    if description is not None:
        status_type["description"] = description
    return {"type": status_type}


def _tennis_competitor(
    home_away: str,
    name: str,
    winner: bool | None = None,
    linescores: list[dict] | None = None,
) -> dict:
    competitor: dict = {
        "homeAway": home_away,
        "athlete": {"displayName": name, "shortName": name},
    }
    if winner is not None:
        competitor["winner"] = winner
    if linescores:
        competitor["linescores"] = linescores
    return competitor


def _tennis_payload(
    tournament_id: str,
    tournament_name: str,
    competition_id: str,
    start_date: str,
    status: dict,
    away: dict,
    home: dict,
) -> dict:
    return {
        "events": [
            {
                "id": tournament_id,
                "name": tournament_name,
                "groupings": [
                    {
                        "competitions": [
                            {
                                "id": competition_id,
                                "startDate": start_date,
                                "status": status,
                                "competitors": [away, home],
                                "type": {"text": "Men's Singles", "slug": "mens-singles"},
                                "round": {"displayName": "Round 3"},
                            }
                        ]
                    }
                ],
            }
        ]
    }


class OutcomeMappingTests(unittest.TestCase):
    """A4.1: terminal outcomes stay final, non-terminal ones become upcoming."""

    def test_terminal_outcomes(self) -> None:
        cases = {
            "STATUS_WALKOVER": "walkover",
            "STATUS_RETIRED": "retired",
            "STATUS_DEFAULTED": "defaulted",
        }
        for name, outcome in cases.items():
            with self.subTest(name=name):
                status = _espn_status(name, "post", True, short_detail=name)
                self.assertEqual(_normalize_status(status), "final")
                self.assertEqual(_normalize_outcome(status), outcome)

    def test_non_terminal_outcomes(self) -> None:
        cases = {
            "STATUS_POSTPONED": "postponed",
            "STATUS_CANCELED": "canceled",
            "STATUS_CANCELLED": "canceled",
            "STATUS_SUSPENDED": "suspended",
            "STATUS_DELAYED": "delayed",
        }
        for name, outcome in cases.items():
            with self.subTest(name=name):
                status = _espn_status(name, "pre", False, short_detail=name)
                self.assertEqual(_normalize_status(status), "upcoming")
                self.assertEqual(_normalize_outcome(status), outcome)

    def test_plain_final_and_live_have_no_outcome(self) -> None:
        final = _espn_status("STATUS_FINAL", "post", True, short_detail="Final")
        live = _espn_status("STATUS_IN_PROGRESS", "in", False, short_detail="10:40 - 4th")
        self.assertEqual(_normalize_status(final), "final")
        self.assertIsNone(_normalize_outcome(final))
        self.assertEqual(_normalize_status(live), "live")
        self.assertIsNone(_normalize_outcome(live))

    def test_outcome_falls_back_to_short_detail_text(self) -> None:
        status = _espn_status("STATUS_UNKNOWN", "pre", False, short_detail="Postponed")
        self.assertEqual(_normalize_outcome(status), "postponed")

    def test_status_detail_priority(self) -> None:
        status = _espn_status(
            "STATUS_SCHEDULED",
            "pre",
            False,
            short_detail="11/6 - 8:00 AM EST",
            description="Scheduled",
        )
        self.assertEqual(_status_detail(status), "11/6 - 8:00 AM EST")
        no_short = {"type": {"name": "STATUS_SCHEDULED", "description": "Scheduled", "detail": "D"}}
        self.assertEqual(_status_detail(no_short), "Scheduled")
        self.assertIsNone(_status_detail(None))


class TennisNormalizationTests(unittest.TestCase):
    """A4.2: walkover drops sets but keeps winner; retired keeps the sets."""

    def test_walkover_event(self) -> None:
        payload = _tennis_payload(
            "13-2026",
            "Rolex Paris Masters",
            "186502",
            "2026-11-05T18:00Z",
            _espn_status("STATUS_WALKOVER", "post", True, short_detail="Walkover"),
            away=_tennis_competitor("away", "Carlos Alcaraz", winner=True),
            home=_tennis_competitor("home", "Matteo Berrettini", winner=False),
        )
        events = _normalize_tennis_events(payload, "atp", TZ)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["id"], "tennis-13-2026-186502")
        self.assertEqual(event["status"], "final")
        self.assertEqual(event["outcome"], "walkover")
        self.assertEqual(event["statusDetail"], "Walkover")
        self.assertEqual(event["sets"], {"away": [], "home": []})
        self.assertEqual(event["setsWon"], {"away": 0, "home": 0})
        self.assertIsNone(event["currentSet"])
        self.assertEqual(event["away"]["name"], "Carlos Alcaraz")
        self.assertIs(event["away"]["winner"], True)
        self.assertEqual(event["home"]["name"], "Matteo Berrettini")
        self.assertIs(event["home"]["winner"], False)

    def test_retired_event_keeps_sets(self) -> None:
        payload = _tennis_payload(
            "13-2026",
            "Rolex Paris Masters",
            "186466",
            "2026-11-02T18:20Z",
            _espn_status("STATUS_RETIRED", "post", True, short_detail="Retired"),
            away=_tennis_competitor(
                "away",
                "Karen Khachanov",
                winner=True,
                linescores=[
                    {"value": 6, "winner": True},
                    {"value": 6, "winner": False},
                    {"value": 1, "winner": False},
                ],
            ),
            home=_tennis_competitor(
                "home",
                "Denis Shapovalov",
                winner=False,
                linescores=[
                    {"value": 3, "winner": False},
                    {"value": 7, "winner": True},
                    {"value": 4, "winner": False},
                ],
            ),
        )
        events = _normalize_tennis_events(payload, "atp", TZ)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["status"], "final")
        self.assertEqual(event["outcome"], "retired")
        self.assertEqual(event["statusDetail"], "Retired")
        self.assertEqual(len(event["sets"]["away"]), 3)
        self.assertEqual(len(event["sets"]["home"]), 3)
        self.assertEqual(event["setsWon"], {"away": 1, "home": 1})
        self.assertTrue(event["sets"]["away"][0]["winner"])

    def test_scheduled_event_has_no_outcome(self) -> None:
        payload = _tennis_payload(
            "13-2026",
            "Rolex Paris Masters",
            "186500",
            "2026-11-06T13:00Z",
            _espn_status("STATUS_SCHEDULED", "pre", False, short_detail="11/6 - 8:00 AM EST"),
            away=_tennis_competitor("away", "Player A"),
            home=_tennis_competitor("home", "Player B"),
        )
        event = _normalize_tennis_events(payload, "atp", TZ)[0]
        self.assertEqual(event["status"], "upcoming")
        self.assertIsNone(event["outcome"])
        self.assertEqual(event["statusDetail"], "11/6 - 8:00 AM EST")
        self.assertIsNone(event["away"]["winner"])

    def test_tbd_vs_tbd_placeholder_skipped(self) -> None:
        status = _espn_status("STATUS_SCHEDULED", "pre", False, short_detail="TBD")
        payload = _tennis_payload(
            "13-2026",
            "Rolex Paris Masters",
            "188001",
            "2026-11-07T13:00Z",
            status,
            away=_tennis_competitor("away", "Player A"),
            home=_tennis_competitor("home", "Player B"),
        )
        competitions = payload["events"][0]["groupings"][0]["competitions"]
        # Placeholder bracket: both sides undecided -> drop.
        competitions.append({
            "id": "188002",
            "startDate": "2026-11-07T15:00Z",
            "status": status,
            "competitors": [{}, {}],
            "type": {"text": "Men's Singles", "slug": "mens-singles"},
        })
        # Partial bracket: one side still TBD -> keep.
        competitions.append({
            "id": "188003",
            "startDate": "2026-11-07T17:00Z",
            "status": status,
            "competitors": [
                _tennis_competitor("away", "Player A"),
                {"homeAway": "home"},
            ],
            "type": {"text": "Men's Singles", "slug": "mens-singles"},
        })
        events = _normalize_tennis_events(payload, "atp", TZ)
        self.assertEqual(
            sorted(event["id"] for event in events),
            ["tennis-13-2026-188001", "tennis-13-2026-188003"],
        )
        partial = next(event for event in events if event["id"] == "tennis-13-2026-188003")
        self.assertEqual(partial["home"]["name"], "TBD")
        self.assertNotEqual(partial["away"]["name"], "TBD")


class TeamSportNormalizationTests(unittest.TestCase):
    """A4.3: a postponed NBA game becomes upcoming + outcome."""

    def test_postponed_nba_game(self) -> None:
        raw = {
            "id": "401909999",
            "name": "Knicks at Celtics",
            "date": "2026-11-06T00:00Z",
            "competitions": [
                {
                    "id": "401909999",
                    "date": "2026-11-06T00:00Z",
                    "status": _espn_status(
                        "STATUS_POSTPONED", "pre", False, short_detail="Postponed"
                    ),
                    "competitors": [
                        {"homeAway": "home", "team": {"displayName": "Boston Celtics", "abbreviation": "BOS"}, "score": "0"},
                        {"homeAway": "away", "team": {"displayName": "New York Knicks", "abbreviation": "NYK"}, "score": "0"},
                    ],
                    "venue": {"fullName": "TD Garden", "address": {"city": "Boston", "state": "MA"}},
                }
            ],
        }
        event = _normalize_match_event(raw, "nba", raw, TZ)
        self.assertEqual(event["status"], "upcoming")
        self.assertEqual(event["outcome"], "postponed")
        self.assertEqual(event["statusDetail"], "Postponed")
        self.assertEqual(event["id"], "nba-401909999")
        self.assertIsNone(event["home"]["score"])
        self.assertIsNone(event["away"]["score"])
        self.assertIsNone(event["home"]["winner"])
        self.assertIsNone(event["away"]["winner"])

    def test_final_game_keeps_scores_and_winner(self) -> None:
        raw = {
            "id": "401900001",
            "name": "Lakers at Warriors",
            "date": "2026-11-06T00:00Z",
            "competitions": [
                {
                    "id": "401900001",
                    "date": "2026-11-06T00:00Z",
                    "status": _espn_status("STATUS_FINAL", "post", True, short_detail="Final"),
                    "competitors": [
                        {"homeAway": "home", "winner": False, "team": {"displayName": "Golden State Warriors", "abbreviation": "GSW"}, "score": "106"},
                        {"homeAway": "away", "winner": True, "team": {"displayName": "Los Angeles Lakers", "abbreviation": "LAL"}, "score": "112"},
                    ],
                }
            ],
        }
        event = _normalize_match_event(raw, "nba", raw, TZ)
        self.assertEqual(event["status"], "final")
        self.assertIsNone(event["outcome"])
        self.assertEqual(event["statusDetail"], "Final")
        self.assertEqual(event["away"]["score"], 112)
        self.assertIs(event["away"]["winner"], True)
        self.assertIs(event["home"]["winner"], False)


class ScheduleRequestTests(unittest.TestCase):
    """A4.4: past shifts the window start, start wins, invalid past raises."""

    def test_past_shifts_start(self) -> None:
        today = datetime.now(TZ).date()
        params = normalize_schedule_request(days=7, past=2)
        self.assertEqual(params["past"], 2)
        self.assertEqual(params["days"], 7)
        self.assertEqual(date.fromisoformat(params["start"]), today - timedelta(days=2))

    def test_zero_past_defaults_to_today(self) -> None:
        today = datetime.now(TZ).date()
        params = normalize_schedule_request()
        self.assertEqual(params["past"], 0)
        self.assertEqual(date.fromisoformat(params["start"]), today)

    def test_invalid_past_raises(self) -> None:
        for value in (-1, 7, "abc"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    normalize_schedule_request(past=value)

    def test_start_takes_priority_over_past(self) -> None:
        params = normalize_schedule_request(start="2026-11-05", days=7, past=3)
        self.assertEqual(params["start"], "2026-11-05")
        self.assertEqual(params["past"], 3)
        self.assertEqual(params["days"], 7)


class BuildDaysTests(unittest.TestCase):
    """A4.5: exactly one day carries the today flag."""

    def test_today_flag(self) -> None:
        today = date(2026, 11, 6)
        days = _build_days(date(2026, 11, 3), 7, today)
        self.assertEqual(len(days), 7)
        self.assertEqual([item["today"] for item in days], [False, False, False, True, False, False, False])
        self.assertEqual(days[3]["key"], "2026-11-06")
        self.assertEqual(days[2]["label"], "昨天")
        self.assertEqual(days[4]["label"], "明天")


class EspnQueryDatesTests(unittest.TestCase):
    """A4.6: local window -> America/New_York scoreboard dates."""

    def test_asia_shanghai_window(self) -> None:
        dates = _espn_query_dates(date(2026, 11, 3), date(2026, 11, 9), TZ)
        self.assertEqual(dates[0], date(2026, 11, 2))
        self.assertEqual(dates[-1], date(2026, 11, 9))
        self.assertEqual(len(dates), 8)

    def test_new_york_window(self) -> None:
        dates = _espn_query_dates(
            date(2026, 11, 3), date(2026, 11, 9), ZoneInfo("America/New_York")
        )
        self.assertEqual(dates[0], date(2026, 11, 3))
        self.assertEqual(dates[-1], date(2026, 11, 9))
        self.assertEqual(len(dates), 7)


class EspnDayTtlTests(unittest.TestCase):
    """A4.7: live wins, history 1800, today/future 300."""

    def test_live_day(self) -> None:
        today = date(2026, 11, 6)
        self.assertEqual(_espn_day_ttl(date(2026, 11, 6), [{"status": "live"}], today), 30)

    def test_past_day(self) -> None:
        today = date(2026, 11, 6)
        self.assertEqual(
            _espn_day_ttl(date(2026, 11, 4), [{"status": "final"}], today), 1800
        )

    def test_today_and_future_day(self) -> None:
        today = date(2026, 11, 6)
        self.assertEqual(
            _espn_day_ttl(date(2026, 11, 6), [{"status": "upcoming"}], today), 300
        )
        self.assertEqual(
            _espn_day_ttl(date(2026, 11, 8), [{"status": "upcoming"}], today), 300
        )


class ScheduleResponseTtlTests(unittest.TestCase):
    """A4.8: a finished-only history window is cached much longer."""

    def test_finished_history_window(self) -> None:
        data = {
            "hasLive": False,
            "events": [
                {"sport": "nba", "status": "final"},
                {"sport": "tennis", "status": "final"},
            ],
        }
        self.assertEqual(_schedule_ttl(data), 1800)

    def test_live_window_stays_short(self) -> None:
        data = {"hasLive": True, "events": [{"sport": "nba", "status": "live"}]}
        self.assertEqual(_schedule_ttl(data), 30)

    def test_upcoming_window_stays_default(self) -> None:
        data = {"hasLive": False, "events": [{"sport": "nba", "status": "upcoming"}]}
        self.assertEqual(_schedule_ttl(data), 300)


class GetJsonRetryTests(unittest.TestCase):
    """A3.4: transport errors and 429/5xx are retried once, plain 4xx is not."""

    class _FakeResponse:
        def __init__(self, status_code: int, payload: dict | None = None) -> None:
            self.status_code = status_code
            self._payload = payload or {"events": []}

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise sports_sources.httpx.HTTPStatusError(
                    f"HTTP {self.status_code}",
                    request=None,  # type: ignore[arg-type]
                    response=None,  # type: ignore[arg-type]
                )

        def json(self) -> dict:
            return self._payload

    class _FakeClient:
        def __init__(self, responses: list) -> None:
            self._responses = list(responses)
            self.calls = 0

        def get(self, url: str, params=None):  # type: ignore[no-untyped-def]
            self.calls += 1
            item = self._responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

    def test_transport_error_retried_once(self) -> None:
        client = self._FakeClient(
            [sports_sources.httpx.TransportError("boom"), self._FakeResponse(200)]
        )
        with patch.object(sports_sources.time, "sleep") as sleep:
            result = sports_sources._get_json(client, "https://example.test/json")
        self.assertEqual(result, {"events": []})
        self.assertEqual(client.calls, 2)
        sleep.assert_called_once()

    def test_server_error_retried_once(self) -> None:
        client = self._FakeClient([self._FakeResponse(500), self._FakeResponse(200)])
        with patch.object(sports_sources.time, "sleep"):
            result = sports_sources._get_json(client, "https://example.test/json")
        self.assertEqual(result, {"events": []})
        self.assertEqual(client.calls, 2)

    def test_client_error_not_retried(self) -> None:
        client = self._FakeClient([self._FakeResponse(404)])
        with patch.object(sports_sources.time, "sleep") as sleep:
            with self.assertRaises(sports_sources.httpx.HTTPStatusError):
                sports_sources._get_json(client, "https://example.test/json")
        self.assertEqual(client.calls, 1)
        sleep.assert_not_called()


class TennisSnapshotTests(unittest.TestCase):
    """A4.9: one ATP + one WTA snapshot request, no dates, window filtered."""

    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(
            sports_sources, "CACHE_DIR", Path(self._temp_dir.name)
        )
        self._cache_patch.start()
        self._atp_payload = _tennis_payload(
            "13-2026",
            "Rolex Paris Masters",
            "1",
            "2026-11-05T18:00Z",
            _espn_status("STATUS_FINAL", "post", True, short_detail="Final"),
            away=_tennis_competitor("away", "Carlos Alcaraz", winner=True),
            home=_tennis_competitor("home", "Matteo Berrettini", winner=False),
        )
        # An event outside start-1 .. end+1 must be filtered out of the window.
        self._atp_payload["events"][0]["groupings"][0]["competitions"].append(
            {
                "id": "999",
                "startDate": "2026-10-20T10:00Z",
                "status": _espn_status("STATUS_FINAL", "post", True, short_detail="Final"),
                "competitors": [
                    _tennis_competitor("away", "Player A", winner=True),
                    _tennis_competitor("home", "Player B", winner=False),
                ],
                "type": {"text": "Men's Singles", "slug": "mens-singles"},
            }
        )
        self._wta_payload = _tennis_payload(
            "2-2026",
            "Wimbledon",
            "2",
            "2026-11-04T10:00Z",
            _espn_status("STATUS_FINAL", "post", True, short_detail="Final"),
            away=_tennis_competitor("away", "Iga Swiatek", winner=True),
            home=_tennis_competitor("home", "Coco Gauff", winner=False),
        )

    def tearDown(self) -> None:
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def test_snapshot_requests_once_per_league_then_hits_cache(self) -> None:
        calls: list[tuple[str, object]] = []

        def fake_get_json(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append((url, params))
            return self._wta_payload if "/wta/" in url else self._atp_payload

        with patch.object(sports_sources, "_get_json", side_effect=fake_get_json):
            result = _fetch_espn_tennis(
                "tennis", date(2026, 11, 3), date(2026, 11, 9), TZ, client=object()
            )

        self.assertEqual(len(calls), 2)
        urls = [url for url, _ in calls]
        self.assertEqual(sum("/atp/" in url for url in urls), 1)
        self.assertEqual(sum("/wta/" in url for url in urls), 1)
        self.assertTrue(all(params is None for _, params in calls))
        self.assertEqual(result["source"]["status"], "ok")

        event_ids = sorted(event["id"] for event in result["events"])
        self.assertEqual(event_ids, ["tennis-13-2026-1", "tennis-2-2026-2"])
        for event in result["events"]:
            day = date.fromisoformat(event["dateKey"])
            self.assertTrue(date(2026, 11, 2) <= day <= date(2026, 11, 10))

        # A warm call must reuse the cached snapshot instead of re-downloading
        # the same large scoreboard payload.
        def fail_get_json(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise AssertionError("cached snapshot should not trigger a request")

        with patch.object(sports_sources, "_get_json", side_effect=fail_get_json):
            warm = _fetch_espn_tennis(
                "tennis", date(2026, 11, 3), date(2026, 11, 9), TZ, client=object()
            )
        self.assertEqual(
            sorted(event["id"] for event in warm["events"]), event_ids
        )


def _f1_schedule_status(name: str, short_detail: str) -> dict:
    state = "post" if name in {"STATUS_FINAL", "STATUS_CANCELED"} else ("in" if name == "STATUS_IN_PROGRESS" else "pre")
    return {"type": {"name": name, "state": state, "completed": name == "STATUS_FINAL", "shortDetail": short_detail}}


def _f1_competition(
    abbreviation: str,
    start_time: str,
    status: dict,
    broadcasts: list | None = None,
    winner: str | None = None,
) -> dict:
    competition = {
        "id": f"c-{abbreviation}",
        "date": start_time,
        "type": {"abbreviation": abbreviation},
        "status": status,
        "broadcasts": broadcasts if broadcasts is not None else [{"names": ["Apple TV"]}],
    }
    if winner:
        competition["competitors"] = [
            {"winner": True, "athlete": {"displayName": winner}},
            {"winner": False, "athlete": {"displayName": "Someone Else"}},
        ]
    return competition


def _f1_season_payload() -> dict:
    return {
        "events": [
            {
                "id": "600057448",
                "name": "MSC Cruises São Paulo Grand Prix",
                "shortName": "MSC Cruises São Paulo GP",
                "circuit": {
                    "fullName": "Autodromo Jose Carlos Pace",
                    "address": {"city": "Sao paulo", "country": "Brazil"},
                },
                "competitions": [
                    _f1_competition("FP1", "2026-11-06T15:30Z", _f1_schedule_status("STATUS_SCHEDULED", "11/6 - 10:30 AM EST")),
                    _f1_competition(
                        "FP2",
                        "2026-11-06T19:00Z",
                        _f1_schedule_status("STATUS_SCHEDULED", "11/6 - 2:00 PM EST"),
                        [{"names": ["Apple TV", "ESPN"]}, {"names": ["Apple TV"]}],
                    ),
                    _f1_competition("FP3", "2026-11-07T14:30Z", _f1_schedule_status("STATUS_IN_PROGRESS", "LIVE")),
                    _f1_competition("Qual", "2026-11-07T18:00Z", _f1_schedule_status("STATUS_SCHEDULED", "11/7 - 1:00 PM EST")),
                    _f1_competition("Race", "2026-11-08T17:00Z", _f1_schedule_status("STATUS_SCHEDULED", "11/8 - 12:00 PM EST"), []),
                ],
            },
            {
                "id": "600057428",
                "name": "Heineken Chinese Grand Prix",
                "shortName": "Heineken Chinese GP",
                "circuit": {"fullName": "Shanghai International Circuit", "address": {"country": "China"}},
                "competitions": [
                    _f1_competition("FP1", "2026-11-20T03:30Z", _f1_schedule_status("STATUS_FINAL", "Final")),
                    _f1_competition("SS", "2026-11-20T07:30Z", _f1_schedule_status("STATUS_FINAL", "Final")),
                    _f1_competition("SR", "2026-11-20T08:30Z", _f1_schedule_status("STATUS_FINAL", "Final")),
                    _f1_competition("Qual", "2026-11-20T11:00Z", _f1_schedule_status("STATUS_FINAL", "Final")),
                    _f1_competition(
                        "Race",
                        "2026-11-21T07:00Z",
                        _f1_schedule_status("STATUS_FINAL", "Final"),
                        winner="George Russell",
                    ),
                    _f1_competition("Warmup", "2026-11-21T06:00Z", _f1_schedule_status("STATUS_FINAL", "Final")),
                ],
            },
        ]
    }


class EspnF1NormalizationTests(unittest.TestCase):
    """T8: ESPN season payload expands into the exact legacy F1 session shape."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.events = _normalize_espn_f1_events(_f1_season_payload(), TZ)
        cls.by_id = {event["id"]: event for event in cls.events}

    def test_session_count_and_unknown_abbreviation_skipped(self) -> None:
        self.assertEqual(len(self.events), 10)
        self.assertFalse(any("warmup" in event["id"] for event in self.events))

    def test_field_contract_matches_legacy_normalizer(self) -> None:
        legacy_raw = {
            "races": [
                {
                    "raceId": "legacy",
                    "round": 1,
                    "raceName": "Legacy GP",
                    "schedule": {"race": {"date": "2026-11-08", "time": "17:00Z"}},
                    "circuit": {
                        "circuitName": "Legacy Circuit",
                        "city": "X",
                        "country": "Y",
                        "circuitLength": "5000km",
                    },
                    "winner": {"name": "A", "surname": "B"},
                }
            ]
        }
        legacy_events = _normalize_f1_events(legacy_raw, date(2026, 11, 1), date(2026, 11, 10), TZ)
        self.assertTrue(legacy_events)
        # Legacy fields stay untouched; the ESPN path adds session/result metadata.
        self.assertTrue(set(legacy_events[0]).issubset(set(self.events[0])))
        self.assertTrue({
            "f1EventId", "sessionKey", "sessionAbbr", "round",
            "winner", "podium", "resultsAvailable",
        }.issubset(set(self.events[0])))

    def test_sao_paulo_session_shape(self) -> None:
        fp1 = self.by_id["f1-600057448-fp1"]
        self.assertEqual(fp1["stage"], "Round 1 · 自由练习 1")
        self.assertEqual((fp1["dateKey"], fp1["time"]), ("2026-11-06", "23:30"))
        self.assertEqual(fp1["status"], "upcoming")
        self.assertEqual(fp1["statusDetail"], "11/6 - 10:30 AM EST")
        self.assertIsNone(fp1["outcome"])
        self.assertEqual(fp1["kicker"], "MSC Cruises São Paulo GP")
        self.assertEqual(fp1["headline"], "MSC Cruises São Paulo Grand Prix · 自由练习 1")
        self.assertEqual(fp1["circuit"], "Autodromo Jose Carlos Pace")
        self.assertEqual(fp1["venue"], "Autodromo Jose Carlos Pace · Sao paulo")
        self.assertEqual(fp1["broadcast"], ["Apple TV"])
        self.assertEqual(fp1["byline"], "ESPN F1")
        self.assertEqual(fp1["importance"], 20)
        for field in ("circuitLen", "laps", "period"):
            self.assertIsNone(fp1[field])
        self.assertIsNone(fp1["clock"])

    def test_beijing_times_for_brazil_sessions(self) -> None:
        expected = {
            "f1-600057448-fp1": ("2026-11-06", "23:30"),
            "f1-600057448-fp2": ("2026-11-07", "03:00"),
            "f1-600057448-fp3": ("2026-11-07", "22:30"),
            "f1-600057448-qualy": ("2026-11-08", "02:00"),
            "f1-600057448-race": ("2026-11-09", "01:00"),
        }
        for event_id, when in expected.items():
            with self.subTest(event_id=event_id):
                event = self.by_id[event_id]
                self.assertEqual((event["dateKey"], event["time"]), when)

    def test_sprint_mapping(self) -> None:
        sprint = self.by_id["f1-600057428-sprintRace"]
        sprint_qualy = self.by_id["f1-600057428-sprintQualy"]
        self.assertEqual(sprint["stage"], "Round 2 · 冲刺赛")
        self.assertEqual(sprint_qualy["stage"], "Round 2 · 冲刺排位")
        self.assertEqual(sprint["importance"], 60)
        self.assertEqual(sprint_qualy["importance"], 55)

    def test_live_status_and_clock(self) -> None:
        fp3 = self.by_id["f1-600057448-fp3"]
        self.assertEqual(fp3["status"], "live")
        self.assertEqual(fp3["clock"], "LIVE")

    def test_broadcasts_deduped_and_defaulted(self) -> None:
        fp2 = self.by_id["f1-600057448-fp2"]
        self.assertEqual(fp2["broadcast"], ["Apple TV", "ESPN"])
        race = self.by_id["f1-600057448-race"]
        self.assertEqual(race["broadcast"], ["F1 TV"])

    def test_race_winner_story(self) -> None:
        for event_id in ("f1-600057428-fp1", "f1-600057428-race"):
            self.assertEqual(self.by_id[event_id]["story"], "最近一次正赛胜者: George Russell。")
        self.assertEqual(self.by_id["f1-600057448-fp1"]["story"], "自由练习 1 session for round 1.")


class EspnF1FetchTests(unittest.TestCase):
    """T8: one season request per year, normalized snapshot cache reused."""

    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(sports_sources, "CACHE_DIR", Path(self._temp_dir.name))
        self._cache_patch.start()
        self._payload = _f1_season_payload()

    def tearDown(self) -> None:
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def test_single_year_fetch_filters_window_and_caches(self) -> None:
        calls: list[tuple[str, dict]] = []

        def fake_get_json(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append((url, dict(params or {})))
            return self._payload

        with patch.object(sports_sources, "_get_json", side_effect=fake_get_json):
            result = _fetch_espn_f1_schedule(date(2026, 11, 3), date(2026, 11, 9), TZ, client=object())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], {"dates": "2026"})
        self.assertIn("/racing/f1/scoreboard", calls[0][0])
        self.assertEqual(result["source"]["status"], "ok")
        self.assertEqual(result["source"]["source"], "espn-f1")
        self.assertEqual(
            [event["id"] for event in result["events"]],
            [
                "f1-600057448-fp1",
                "f1-600057448-fp2",
                "f1-600057448-fp3",
                "f1-600057448-qualy",
                "f1-600057448-race",
            ],
        )

        def fail_get_json(*args, **kwargs):  # type: ignore[no-untyped-def]
            raise AssertionError("cached season snapshot should not trigger a request")

        with patch.object(sports_sources, "_get_json", side_effect=fail_get_json):
            warm = _fetch_espn_f1_schedule(date(2026, 11, 3), date(2026, 11, 9), TZ, client=object())
        self.assertEqual(
            [event["id"] for event in warm["events"]],
            [event["id"] for event in result["events"]],
        )
        # The aggregate source label stays stable for the frontend, exactly like
        # the other ESPN sports; only the per-season helper distinguishes cache hits.
        self.assertEqual(warm["source"]["source"], "espn-f1")

    def test_one_request_per_year_across_new_year(self) -> None:
        calls: list[dict] = []

        def fake_get_json(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(dict(params or {}))
            return self._payload

        with patch.object(sports_sources, "_get_json", side_effect=fake_get_json):
            _fetch_espn_f1_schedule(date(2026, 12, 28), date(2027, 1, 3), TZ, client=object())
        self.assertEqual(len(calls), 2)
        self.assertEqual({params["dates"] for params in calls}, {"2026", "2027"})

    def test_espn_failure_falls_back_to_legacy(self) -> None:
        espn_error = {
            "events": [],
            "warnings": [],
            "source": {"source": "espn-f1", "status": "error", "message": "boom", "fetchedAt": "now"},
        }
        legacy_ok = {
            "events": [{"id": "f1-legacy-race", "sport": "f1"}],
            "warnings": [],
            "source": {"source": "f1api-dev", "status": "ok", "fetchedAt": "now"},
        }
        with patch.object(sports_sources, "_fetch_espn_f1_schedule", return_value=espn_error), patch.object(
            sports_sources, "_fetch_legacy_f1_schedule", return_value=legacy_ok
        ) as legacy:
            result = _fetch_f1_schedule(date(2026, 11, 3), date(2026, 11, 9), TZ, client=object())
        legacy.assert_called_once()
        self.assertEqual(result["events"], legacy_ok["events"])
        self.assertTrue(any("fell back to legacy source" in warning for warning in result["warnings"]))

    def test_espn_success_does_not_use_legacy(self) -> None:
        espn_ok = {
            "events": [{"id": "f1-espn-race", "sport": "f1"}],
            "warnings": [],
            "source": {"source": "espn-f1", "status": "ok", "fetchedAt": "now"},
        }
        with patch.object(sports_sources, "_fetch_espn_f1_schedule", return_value=espn_ok), patch.object(
            sports_sources, "_fetch_legacy_f1_schedule", side_effect=AssertionError("legacy should not run")
        ):
            result = _fetch_f1_schedule(date(2026, 11, 3), date(2026, 11, 9), TZ, client=object())
        self.assertEqual(result["events"], espn_ok["events"])

    def test_espn_fetch_failure_reports_error(self) -> None:
        with patch.object(sports_sources.time, "sleep"), patch.object(
            sports_sources, "_get_json", side_effect=sports_sources.httpx.ConnectError("down")
        ):
            result = _fetch_espn_f1_schedule(date(2026, 11, 3), date(2026, 11, 9), TZ, client=object())
        self.assertEqual(result["source"]["status"], "error")
        self.assertEqual(result["source"]["source"], "espn-f1")
        self.assertEqual(result["events"], [])


if __name__ == "__main__":
    unittest.main()
