"""Offline tests for ``match_details`` / ``/api/match-detail`` (CONTRACT F1-F3).

All ESPN payloads below are synthetic; the only filesystem writes happen in a
temporary cache directory.
"""

from __future__ import annotations

import contextlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

import cache_store
import match_details
import server
from match_details import MatchDetailError, get_match_detail


NBA_LABELS = ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO", "STL", "BLK", "OREB", "DREB", "PF", "+/-"]
NBA_FULL_STATS = ["38", "15", "7-13", "0-1", "1-4", "8", "15", "6", "4", "0", "1", "7", "3", "-7"]


def _nba_status(name: str, state: str, completed: bool = False) -> dict:
    return {"type": {"name": name, "state": state, "completed": completed, "shortDetail": "Final"}}


def _nba_team_statistics() -> list[dict]:
    return [
        {"name": "fieldGoalsMade-fieldGoalsAttempted", "displayValue": "39-81", "label": "FG"},
        {"name": "fieldGoalPct", "displayValue": "48", "abbreviation": "FG%", "label": "Field Goal %"},
        {"name": "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "displayValue": "13-38", "label": "3PT"},
        {"name": "threePointFieldGoalPct", "displayValue": "34", "abbreviation": "3P%", "label": "Three Point %"},
        {"name": "freeThrowsMade-freeThrowsAttempted", "displayValue": "13-24", "label": "FT"},
        {"name": "freeThrowPct", "displayValue": "54", "abbreviation": "FT%", "label": "Free Throw %"},
        {"name": "totalRebounds", "displayValue": "48", "abbreviation": "REB", "label": "Rebounds"},
        {"name": "offensiveRebounds", "displayValue": "15", "abbreviation": "OR", "label": "Offensive Rebounds"},
        {"name": "defensiveRebounds", "displayValue": "33", "abbreviation": "DR", "label": "Defensive Rebounds"},
        {"name": "assists", "displayValue": "28", "abbreviation": "AST", "label": "Assists"},
        {"name": "steals", "displayValue": "9", "abbreviation": "STL", "label": "Steals"},
        {"name": "blocks", "displayValue": "3", "abbreviation": "BLK", "label": "Blocks"},
        {"name": "turnovers", "displayValue": "25", "abbreviation": "TO", "label": "Turnovers"},
        {"name": "fouls", "displayValue": "14", "abbreviation": "PF", "label": "Fouls"},
    ]


def _nba_team(team_id: str, name: str, abbreviation: str, logo: str) -> dict:
    return {
        "id": team_id,
        "displayName": name,
        "abbreviation": abbreviation,
        "logo": logo,
    }


def _nba_player_row(
    name: str,
    short_name: str,
    jersey: str,
    position: str,
    starter: bool,
    stats: list | None = None,
    did_not_play: bool = False,
) -> dict:
    return {
        "athlete": {
            "displayName": name,
            "shortName": short_name,
            "jersey": jersey,
            "position": {"abbreviation": position},
        },
        "starter": starter,
        "didNotPlay": did_not_play,
        "stats": stats or [],
    }


def _nba_summary(status_name: str = "STATUS_FINAL", with_players: bool = True) -> dict:
    state = {"STATUS_FINAL": "post", "STATUS_IN_PROGRESS": "in", "STATUS_SCHEDULED": "pre"}[status_name]
    completed = status_name == "STATUS_FINAL"
    finished = status_name == "STATUS_FINAL"
    magic = _nba_team("19", "Orlando Magic", "ORL", "https://a.espncdn.com/orl.png")
    suns = _nba_team("21", "Phoenix Suns", "PHX", "https://a.espncdn.com/phx.png")
    summary: dict = {
        "header": {
            "competitions": [
                {
                    "status": _nba_status(status_name, state, completed),
                    "competitors": [
                        {"homeAway": "home", "score": "117" if finished else None, "team": {**suns, "logos": [{"href": "https://a.espncdn.com/phx.png"}]}},
                        {"homeAway": "away", "score": "104" if finished else None, "team": {**magic, "logos": [{"href": "https://a.espncdn.com/orl.png"}]}},
                    ],
                }
            ]
        },
        "boxscore": {
            "teams": [
                {"team": magic, "homeAway": "away", "statistics": _nba_team_statistics()},
                {"team": suns, "homeAway": "home", "statistics": _nba_team_statistics()},
            ]
        },
        "leaders": [
            {
                "team": {"displayName": "Phoenix Suns", "abbreviation": "PHX"},
                "leaders": [
                    {"name": "points", "leaders": [{"displayValue": "30", "athlete": {"displayName": "Devin Booker"}}]},
                    {"name": "rebounds", "leaders": [{"displayValue": "13", "athlete": {"displayName": "Miles Bridges"}}]},
                    {"name": "assists", "leaders": [{"displayValue": "8", "athlete": {"displayName": "Devin Booker"}}]},
                    {"name": "steals", "leaders": [{"displayValue": "4", "athlete": {"displayName": "Dillon Brooks"}}]},
                    {"name": "fouls", "leaders": [{"displayValue": "3", "athlete": {"displayName": "Ignored"}}]},
                ],
            },
            {
                "team": {"displayName": "Orlando Magic", "abbreviation": "ORL"},
                "leaders": [
                    {"name": "points", "leaders": [{"displayValue": "27", "athlete": {"displayName": "Wendell Carter Jr."}}]},
                ],
            },
        ],
    }
    if with_players:
        summary["boxscore"]["players"] = [
            {
                "team": magic,
                "statistics": [
                    {
                        "labels": NBA_LABELS,
                        "athletes": [
                            _nba_player_row("Franz Wagner", "F. Wagner", "22", "F", True, NBA_FULL_STATS),
                            _nba_player_row("Bench Guy", "B. Guy", "8", "G", False, ["12", "4", "2-5", "0-2", "0-0", "2", "1", "0", "0", "0", "0", "2", "1", "-3"]),
                            _nba_player_row("DNP Guy", "D. Guy", "44", "C", False, did_not_play=True),
                        ],
                    }
                ],
            },
            {
                "team": suns,
                "statistics": [
                    {
                        "labels": NBA_LABELS,
                        "athletes": [
                            _nba_player_row("Dillon Brooks", "D. Brooks", "3", "F", True, ["29", "24", "9-16", "4-6", "2-2", "1", "1", "1", "2", "1", "0", "1", "2", "+12"]),
                        ],
                    }
                ],
            },
        ]
    return summary


def _nba_event_id() -> str:
    return "nba-401909936"


def _tennis_competition(*, winners: tuple[bool, bool] = (False, True), start_date: str | None = None) -> dict:
    start_date = start_date or "2026-11-04T18:10Z"
    return {
        "id": "186480",
        "date": start_date,
        "competitors": [
            {
                "id": "3776",
                "order": 1,
                "name": "Alex Michelsen",
                "winner": winners[0],
                "athlete": {"$ref": "http://sports.core.api.espn.com/v2/sports/tennis/athletes/3776?lang=en&region=us"},
            },
            {
                "id": "3782",
                "order": 2,
                "name": "Carlos Alcaraz",
                "winner": winners[1],
                "athlete": {"$ref": "http://sports.core.api.espn.com/v2/sports/tennis/athletes/3782?lang=en&region=us"},
            },
        ],
        "status": {"$ref": "http://sports.core.api.espn.com/v2/sports/tennis/leagues/atp/events/13-2026/competitions/186480/status?lang=en&region=us"},
    }


def _athlete_profile(
    name: str = "Carlos Alcaraz",
    *,
    height: float | None = 72.0,
    weight: float | None = 163.0,
    hand: str | None = "R",
    age: int | None = 23,
    country: str | None = "Spain",
    birth_place: str | None = "El Palmar, Murcia, Spain",
    debut_year: int | None = 2018,
    headshot: str | None = "https://a.espncdn.com/i/headshots/tennis/players/full/3782.png",
) -> dict:
    profile: dict = {"displayName": name}
    if height is not None:
        profile["height"] = height
    if weight is not None:
        profile["weight"] = weight
    if hand is not None:
        profile["hand"] = {"abbreviation": hand}
    if age is not None:
        profile["age"] = age
    if country is not None:
        profile["flag"] = {"alt": country}
        profile["citizenshipCountry"] = {"name": country}
    if birth_place is not None:
        profile["birthPlace"] = {"summary": birth_place}
    if debut_year is not None:
        profile["debutYear"] = debut_year
    if headshot is not None:
        profile["headshot"] = {"href": headshot}
    return profile


def _career_statistics(
    won: int | None = 313,
    lost: int | None = 70,
    titles: int | None = 27,
) -> dict:
    stats = []
    if won is not None:
        stats.append({"name": "singlesWon", "value": float(won)})
    if lost is not None:
        stats.append({"name": "singlesLost", "value": float(lost)})
    if titles is not None:
        stats.append({"name": "singlesTitles", "value": float(titles)})
    return {"splits": {"categories": [{"name": "general", "stats": stats}]}}


def _stub_http_client():
    """Avoid httpx parsing the host no_proxy env (breaks on [::1])."""
    return contextlib.nullcontext(object())


def _http_status_error(url: str, status_code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", url)
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(f"HTTP {status_code}", request=request, response=response)


class NbaDetailParsingTests(unittest.TestCase):
    def test_teams_players_and_team_stats(self) -> None:
        summary = _nba_summary()
        teams = match_details._nba_teams(summary)
        self.assertEqual(len(teams), 2)
        away, home = teams
        self.assertEqual((away["name"], away["abbreviation"], away["homeAway"], away["score"]), ("Orlando Magic", "ORL", "away", "104"))
        self.assertEqual(home["name"], "Phoenix Suns")
        self.assertEqual(away["logo"], "https://a.espncdn.com/orl.png")
        self.assertEqual(
            [(chip["label"], chip["displayValue"]) for chip in away["teamStats"]],
            [("FG", "39-81"), ("FG%", "48"), ("3PT", "13-38"), ("3P%", "34"), ("FT", "13-24"), ("FT%", "54"),
             ("REB", "48"), ("AST", "28"), ("TO", "25"), ("STL", "9"), ("BLK", "3"), ("PTS", "104")],
        )
        self.assertEqual(len(away["players"]), 3)
        franz = away["players"][0]
        self.assertEqual((franz["name"], franz["shortName"], franz["jersey"], franz["position"]), ("Franz Wagner", "F. Wagner", "22", "F"))
        self.assertIs(franz["starter"], True)
        self.assertIs(franz["didNotPlay"], False)
        self.assertEqual(
            {key: franz[key] for key in ("min", "pts", "fg", "threePt", "ft", "reb", "ast", "to", "stl", "blk", "oreb", "dreb", "pf", "plusMinus")},
            {"min": "38", "pts": "15", "fg": "7-13", "threePt": "0-1", "ft": "1-4", "reb": "8", "ast": "15",
             "to": "6", "stl": "4", "blk": "0", "oreb": "1", "dreb": "7", "pf": "3", "plusMinus": "-7"},
        )
        dnp = away["players"][2]
        self.assertIs(dnp["didNotPlay"], True)
        for key in ("min", "pts", "reb", "fg", "plusMinus"):
            self.assertIsNone(dnp[key])
        self.assertEqual(len(home["players"]), 1)

    def test_leaders_mapped_to_chinese_categories(self) -> None:
        leaders = match_details._nba_leaders(_nba_summary())
        self.assertEqual(len(leaders), 2)
        self.assertEqual(leaders[0]["team"], "Phoenix Suns")
        self.assertEqual(leaders[0]["teamAbbreviation"], "PHX")
        self.assertEqual([category["name"] for category in leaders[0]["categories"]], ["得分", "篮板", "助攻", "抢断"])
        self.assertEqual(
            leaders[0]["categories"][0]["players"],
            [{"name": "Devin Booker", "value": "30"}],
        )
        self.assertEqual([category["name"] for category in leaders[1]["categories"]], ["得分"])

    def test_upcoming_game_without_player_boxscore(self) -> None:
        summary = _nba_summary(status_name="STATUS_SCHEDULED", with_players=False)
        self.assertEqual(match_details._nba_status(summary), "upcoming")
        teams = match_details._nba_teams(summary)
        self.assertEqual(len(teams), 2)
        self.assertTrue(all(team["players"] == [] for team in teams))
        self.assertEqual(teams[0]["score"], None)


class TennisDetailParsingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", Path(self._temp_dir.name))
        self._cache_patch.start()
        self._client_patch = patch.object(match_details, "_http_client", _stub_http_client)
        self._client_patch.start()
        self._competition = _tennis_competition()
        self._profiles = {
            "3776": _athlete_profile(
                "Alex Michelsen", height=76.0, weight=174.0, hand="L", age=22,
                country="USA", birth_place="Laguna Hills, CA, USA", debut_year=2023,
                headshot="https://a.espncdn.com/headshots/3776.png",
            ),
            "3782": _athlete_profile(),
        }
        self._careers = {"3776": _career_statistics(won=95, lost=86, titles=0), "3782": _career_statistics()}

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _fake_get_json(self, calls: list[str] | None = None):
        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            if calls is not None:
                calls.append(url)
            if "/competitions/" in url:
                return self._competition
            for athlete_id in ("3776", "3782"):
                if url.endswith(f"/athletes/{athlete_id}"):
                    return self._profiles[athlete_id]
                if url.endswith(f"/athletes/{athlete_id}/statistics"):
                    return self._careers[athlete_id]
            raise AssertionError(f"unexpected URL: {url}")
        return fake

    def test_profile_and_career(self) -> None:
        with patch.object(match_details, "_get_json", side_effect=self._fake_get_json()):
            result = get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="atp")
        self.assertEqual(result["status"], "final")
        self.assertEqual(result["source"], "espn-core")
        players = result["data"]["players"]
        self.assertEqual([(player["side"], player["name"], player["winner"]) for player in players], [
            ("home", "Alex Michelsen", False),
            ("away", "Carlos Alcaraz", True),
        ])
        home, away = players
        self.assertEqual(home["profile"]["country"], "USA")
        self.assertEqual(home["profile"]["age"], 22)
        self.assertEqual(home["profile"]["hand"], "左手")
        self.assertEqual(home["profile"]["height"], "193 cm")
        self.assertEqual(home["profile"]["weight"], "79 kg")
        self.assertEqual(home["profile"]["birthPlace"], "Laguna Hills, CA, USA")
        self.assertEqual(home["profile"]["debutYear"], 2023)
        self.assertEqual(away["profile"], {
            "country": "Spain",
            "age": 23,
            "hand": "右手",
            "height": "183 cm",
            "weight": "74 kg",
            "birthPlace": "El Palmar, Murcia, Spain",
            "debutYear": 2018,
            "headshot": "https://a.espncdn.com/i/headshots/tennis/players/full/3782.png",
        })
        self.assertEqual(away["career"], {"singlesWon": 313, "singlesLost": 70, "singlesTitles": 27})
        self.assertEqual(home["career"], {"singlesWon": 95, "singlesLost": 86, "singlesTitles": 0})

    def test_walkover_still_returns_players(self) -> None:
        self._competition = _tennis_competition(winners=(False, True))
        with patch.object(match_details, "_get_json", side_effect=self._fake_get_json()):
            result = get_match_detail(sport="tennis", event_id="tennis-13-2026-186502", league="atp")
        self.assertEqual(result["status"], "final")
        self.assertEqual(len(result["data"]["players"]), 2)
        self.assertIs(result["data"]["players"][1]["winner"], True)

    def test_missing_profile_fields_are_null(self) -> None:
        self._profiles["3776"] = {"displayName": "Mystery Player"}
        self._careers["3776"] = {"splits": {"categories": []}}
        with patch.object(match_details, "_get_json", side_effect=self._fake_get_json()):
            result = get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="atp")
        player = result["data"]["players"][0]
        self.assertEqual(player["profile"], {
            "country": None,
            "age": None,
            "hand": None,
            "height": None,
            "weight": None,
            "birthPlace": None,
            "debutYear": None,
            "headshot": None,
        })
        self.assertEqual(player["career"], {"singlesWon": None, "singlesLost": None, "singlesTitles": None})

    def test_tennis_cold_fetch_uses_five_requests_then_cache(self) -> None:
        calls: list[str] = []
        with patch.object(match_details, "_get_json", side_effect=self._fake_get_json(calls)):
            first = get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="atp")
            second = get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="atp")
        self.assertEqual(len(calls), 5)
        self.assertEqual(first["cacheStatus"], "miss")
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(second["data"], first["data"])
        cache_file = next(Path(self._temp_dir.name).iterdir())
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        self.assertEqual(payload["ttl"], 21600)

    def test_league_falls_back_when_requested_league_404s(self) -> None:
        calls: list[str] = []

        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(url)
            if "/leagues/wta/" in url:
                raise _http_status_error(url, 404)
            if "/competitions/" in url:
                return self._competition
            for athlete_id in ("3776", "3782"):
                if url.endswith(f"/athletes/{athlete_id}"):
                    return self._profiles[athlete_id]
                if url.endswith(f"/athletes/{athlete_id}/statistics"):
                    return self._careers[athlete_id]
            raise AssertionError(url)

        with patch.object(match_details, "_get_json", side_effect=fake):
            result = get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="wta")
        self.assertIn("/leagues/wta/", calls[0])
        self.assertTrue(any("/leagues/atp/" in url for url in calls))
        self.assertEqual(len(result["data"]["players"]), 2)


class CacheAndStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", Path(self._temp_dir.name))
        self._cache_patch.start()
        self._client_patch = patch.object(match_details, "_http_client", _stub_http_client)
        self._client_patch.start()

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _cache_ttl(self) -> int:
        cache_file = next(Path(self._temp_dir.name).iterdir())
        return json.loads(cache_file.read_text(encoding="utf-8"))["ttl"]

    def test_nba_final_ttl_and_cache_hit(self) -> None:
        calls: list[str] = []

        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(url)
            return _nba_summary()

        with patch.object(match_details, "_get_json", side_effect=fake):
            first = get_match_detail(sport="nba", event_id=_nba_event_id())
            second = get_match_detail(sport="nba", event_id=_nba_event_id())
        self.assertEqual(first["status"], "final")
        self.assertEqual(len(calls), 1)
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(self._cache_ttl(), 21600)

    def test_nba_live_ttl(self) -> None:
        with patch.object(match_details, "_get_json", return_value=_nba_summary(status_name="STATUS_IN_PROGRESS")):
            result = get_match_detail(sport="nba", event_id=_nba_event_id())
        self.assertEqual(result["status"], "live")
        self.assertEqual(self._cache_ttl(), 20)

    def test_nba_upcoming_ttl(self) -> None:
        with patch.object(match_details, "_get_json", return_value=_nba_summary(status_name="STATUS_SCHEDULED", with_players=False)):
            result = get_match_detail(sport="nba", event_id=_nba_event_id())
        self.assertEqual(result["status"], "upcoming")
        self.assertEqual(self._cache_ttl(), 600)


class ValidationTests(unittest.TestCase):
    def test_invalid_sport(self) -> None:
        with self.assertRaises(ValueError) as context:
            get_match_detail(sport="mlb", event_id="nba-401909936")
        self.assertIn("sport", str(context.exception))

    def test_missing_id(self) -> None:
        with self.assertRaises(ValueError):
            get_match_detail(sport="nba", event_id="")

    def test_bad_nba_id(self) -> None:
        with self.assertRaises(ValueError):
            get_match_detail(sport="nba", event_id="401909936")

    def test_bad_tennis_id(self) -> None:
        for event_id in ("tennis-186480", "13-2026-186480", "tennis-", "tennis--186480"):
            with self.subTest(event_id=event_id):
                with self.assertRaises(ValueError):
                    get_match_detail(sport="tennis", event_id=event_id)

    def test_bad_tennis_league(self) -> None:
        with self.assertRaises(ValueError):
            get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="itf")

    def test_validator_accepts_valid_event_ids(self) -> None:
        sport, event_id, league, tournament_id, competition_id = match_details._validate_request(
            "TENNIS", "tennis-380-2026-186646", "WTA"
        )
        self.assertEqual((sport, event_id, league, tournament_id, competition_id), (
            "tennis", "tennis-380-2026-186646", "wta", "380-2026", "186646",
        ))
        self.assertEqual(match_details._validate_request("nba", "nba-401909936", ""), (
            "nba", "nba-401909936", "atp", None, None,
        ))


class UpstreamErrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", Path(self._temp_dir.name))
        self._cache_patch.start()
        self._client_patch = patch.object(match_details, "_http_client", _stub_http_client)
        self._client_patch.start()

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def test_upstream_failure_raises_and_does_not_cache(self) -> None:
        with patch.object(match_details, "_get_json", side_effect=httpx.ConnectError("boom")):
            with self.assertRaises(MatchDetailError):
                get_match_detail(sport="nba", event_id=_nba_event_id())
        self.assertEqual(list(Path(self._temp_dir.name).iterdir()), [])

    def test_parse_failure_raises_match_detail_error(self) -> None:
        with patch.object(match_details, "_get_json", side_effect=ValueError("bad payload")):
            with self.assertRaises(MatchDetailError):
                get_match_detail(sport="tennis", event_id="tennis-13-2026-186480", league="atp")


class ServerRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = server.app.test_client()

    def test_validation_errors_return_400(self) -> None:
        cases = (
            "/api/match-detail?sport=mlb&id=nba-401909936",
            "/api/match-detail?sport=nba",
            "/api/match-detail?sport=nba&id=401909936",
            "/api/match-detail?sport=tennis&id=tennis-13-2026-186480&league=itf",
        )
        for url in cases:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 400)
                body = response.get_json()
                self.assertTrue(body.get("error"))
                self.assertEqual(body.get("httpStatus"), 400)

    def test_success_returns_200(self) -> None:
        payload = {"sport": "nba", "id": "nba-401909936", "source": "espn-summary", "fetchedAt": "now", "status": "final", "data": {"teams": [], "leaders": []}}
        with patch.object(match_details, "get_match_detail", return_value=payload):
            response = self.client.get("/api/match-detail?sport=nba&id=nba-401909936")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)

    def test_upstream_error_returns_502(self) -> None:
        with patch.object(match_details, "get_match_detail", side_effect=MatchDetailError("upstream down")):
            response = self.client.get("/api/match-detail?sport=nba&id=nba-401909936")
        self.assertEqual(response.status_code, 502)
        body = response.get_json()
        self.assertTrue(body.get("error"))
        self.assertEqual(body.get("retryAfterMs"), 30000)


if __name__ == "__main__":
    unittest.main()
