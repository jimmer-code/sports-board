"""Offline tests for ``standings`` / ``/api/standings`` (CONTRACT G1/G2/G5).

All ESPN payloads below are synthetic; the only filesystem writes happen in a
temporary cache directory.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx

import cache_store
import server
import standings
from standings import StandingsError, get_standings


def _stat(name: str, display_value: str | None = None, value: float | None = None) -> dict:
    stat: dict = {"name": name}
    if display_value is not None:
        stat["displayValue"] = display_value
    if value is not None:
        stat["value"] = value
    return stat


def _pct_display(win_percent: float) -> str:
    return f"{win_percent:.3f}".lstrip("0")


def _team_stats(
    *,
    seed: int | None,
    wins: int,
    losses: int,
    win_percent: float,
    games_behind: str = "-",
    last_ten: str = "5-5",
    streak: str = "W5",
    streak_value: float = 5.0,
    points_for: float = 110.5,
    points_against: float = 105.0,
    differential_display: str = "+5.5",
    differential_value: float = 5.5,
    home: str = "3-2",
    road: str = "2-3",
    conference_record: str = "5-3",
    division_record: str = "1-1",
    clinch: str | None = None,
) -> list[dict]:
    stats = [
        _stat("avgPointsAgainst", f"{points_against:.1f}", points_against),
        _stat("avgPointsFor", f"{points_for:.1f}", points_for),
        _stat("differential", differential_display, differential_value),
        _stat("divisionWinPercent", "0.500", 0.5),
        _stat("gamesBehind", games_behind, 0.0),
        _stat("leagueWinPercent", _pct_display(win_percent), win_percent),
        _stat("losses", str(losses), float(losses)),
        _stat("playoffSeed", str(seed) if seed is not None else None, float(seed) if seed is not None else None),
        _stat("streak", streak, streak_value),
        _stat("winPercent", _pct_display(win_percent), win_percent),
        _stat("wins", str(wins), float(wins)),
        _stat("overall", f"{wins}-{losses}"),
        _stat("Home", home),
        _stat("Road", road),
        _stat("vs. Div.", division_record),
        _stat("vs. Conf.", conference_record),
        _stat("Last Ten Games", last_ten),
    ]
    if clinch is not None:
        stats.append(_stat("clinch", clinch))
    return [stat for stat in stats if stat.get("displayValue") is not None or stat.get("value") is not None]


def _team_entry(
    team_id: str,
    display_name: str,
    short_display_name: str,
    abbreviation: str,
    logo: str,
    stats: list[dict],
) -> dict:
    return {
        "team": {
            "id": team_id,
            "displayName": display_name,
            "shortDisplayName": short_display_name,
            "abbreviation": abbreviation,
            "logos": [{"href": logo}],
        },
        "stats": stats,
    }


def _east_entries() -> list[dict]:
    return [
        _team_entry("2", "Boston Celtics", "Celtics", "BOS", "https://cdn/bos.png",
                    _team_stats(seed=3, wins=6, losses=2, win_percent=0.750, last_ten="6-4", streak="W1", streak_value=1.0)),
        _team_entry("20", "Philadelphia 76ers", "76ers", "PHI", "https://cdn/phi.png",
                    _team_stats(
                        seed=1, wins=8, losses=1, win_percent=0.8888889,
                        last_ten="8-1", streak="W5", streak_value=5.0,
                        points_for=111.0, points_against=105.22222,
                        differential_display="+5.8", differential_value=5.799999999999997,
                        home="4-1", road="4-0", conference_record="8-1", division_record="2-0",
                    )),
        _team_entry("5", "Detroit Pistons", "Pistons", "DET", "https://cdn/det.png",
                    _team_stats(seed=2, wins=6, losses=2, win_percent=0.750, streak="L1", streak_value=-1.0)),
        _team_entry("99", "Mystery Team", "Mystery", "MYS", "https://cdn/mys.png", []),
    ]


def _west_entries() -> list[dict]:
    return [
        _team_entry("12", "LA Clippers", "Clippers", "LAC", "https://cdn/lac.png",
                    _team_stats(seed=2, wins=3, losses=6, win_percent=0.333, streak="L7", streak_value=-7.0)),
        _team_entry("25", "Portland Trail Blazers", "Trail Blazers", "POR", "https://cdn/por.png",
                    _team_stats(seed=1, wins=6, losses=1, win_percent=0.857, streak="W3", streak_value=3.0)),
    ]


def _standings_payload(
    *,
    season_year: int = 2027,
    display_name: str = "2026-27",
    east_entries: list[dict] | None = None,
    west_entries: list[dict] | None = None,
    extra_children: list[dict] | None = None,
) -> dict:
    return {
        "season": {"year": season_year, "displayName": display_name},
        "children": [
            {"abbreviation": "East", "name": "Eastern Conference",
             "standings": {"seasonDisplayName": display_name, "entries": east_entries or []}},
            {"abbreviation": "West", "name": "Western Conference",
             "standings": {"seasonDisplayName": display_name, "entries": west_entries or []}},
            *(extra_children or []),
        ],
    }


def _stub_http_client():
    """Avoid httpx parsing the host no_proxy env (breaks on [::1])."""
    import contextlib

    return contextlib.nullcontext(object())


def _zero_game_entries() -> list[dict]:
    return [
        _team_entry("20", "Philadelphia 76ers", "76ers", "PHI", "https://cdn/phi.png",
                    _team_stats(seed=1, wins=0, losses=0, win_percent=0.0)),
    ]


class SeasonYearTests(unittest.TestCase):
    def test_november_uses_next_year(self) -> None:
        self.assertEqual(standings._season_years(datetime(2026, 11, 6, 12, 0)), (2027, 2026))

    def test_march_uses_current_year(self) -> None:
        self.assertEqual(standings._season_years(datetime(2026, 3, 1, 12, 0)), (2026, 2025))

    def test_july_boundary_uses_next_year(self) -> None:
        self.assertEqual(standings._season_years(datetime(2026, 7, 1, 0, 0)), (2027, 2026))
        self.assertEqual(standings._season_years(datetime(2026, 6, 30, 23, 59)), (2026, 2025))

    def test_season_display_name_fallback(self) -> None:
        self.assertEqual(standings._season_display_name(2027), "2026-27")


class ParsingTests(unittest.TestCase):
    def test_sorted_by_playoff_seed_not_payload_order(self) -> None:
        conferences = standings._parse_conferences(_standings_payload(
            east_entries=_east_entries(), west_entries=_west_entries(),
        ))
        self.assertEqual([conf["name"] for conf in conferences], ["东部", "西部"])
        east = conferences[0]
        self.assertEqual(east["englishName"], "Eastern Conference")
        self.assertEqual(east["abbreviation"], "East")
        self.assertEqual([team["abbreviation"] for team in east["teams"]], ["PHI", "DET", "BOS", "MYS"])
        self.assertEqual([team["rank"] for team in east["teams"]], [1, 2, 3, 4])
        self.assertEqual([team["seed"] for team in east["teams"]], [1, 2, 3, None])
        self.assertEqual([team["abbreviation"] for team in conferences[1]["teams"]], ["POR", "LAC"])

    def test_stat_mapping(self) -> None:
        conferences = standings._parse_conferences(_standings_payload(
            east_entries=_east_entries(), west_entries=_west_entries(),
        ))
        phi = conferences[0]["teams"][0]
        self.assertEqual(phi, {
            "rank": 1,
            "seed": 1,
            "name": "Philadelphia 76ers",
            "shortName": "76ers",
            "abbreviation": "PHI",
            "logo": "https://cdn/phi.png",
            "wins": 8,
            "losses": 1,
            "winPercent": 0.889,
            "winPercentText": "88.9%",
            "gamesBehind": "-",
            "lastTen": "8-1",
            "streak": "W5",
            "streakText": "5连胜",
            "pointsFor": 111.0,
            "pointsAgainst": 105.2,
            "differential": "+5.8",
            "differentialValue": 5.8,
            "home": "4-1",
            "away": "4-0",
            "conferenceRecord": "8-1",
            "divisionRecord": "2-0",
            "clinch": None,
        })

    def test_missing_stats_are_null(self) -> None:
        conferences = standings._parse_conferences(_standings_payload(
            east_entries=_east_entries(), west_entries=_west_entries(),
        ))
        mystery = conferences[0]["teams"][-1]
        self.assertEqual(mystery["name"], "Mystery Team")
        self.assertEqual(mystery["shortName"], "Mystery")
        self.assertIsNone(mystery["seed"])
        for field in ("wins", "losses", "winPercent", "winPercentText", "gamesBehind", "lastTen",
                      "streak", "streakText", "pointsFor", "pointsAgainst", "differential",
                      "differentialValue", "home", "away", "conferenceRecord", "divisionRecord", "clinch"):
            with self.subTest(field=field):
                self.assertIsNone(mystery[field])

    def test_only_east_west_conferences_kept(self) -> None:
        payload = _standings_payload(
            east_entries=_east_entries(),
            west_entries=_west_entries(),
            extra_children=[
                {"abbreviation": "Central", "name": "Central Division",
                 "standings": {"entries": _east_entries()}},
            ],
        )
        conferences = standings._parse_conferences(payload)
        self.assertEqual(len(conferences), 2)

    def test_clinch_stat_preserved(self) -> None:
        entry = _team_entry("20", "Philadelphia 76ers", "76ers", "PHI", "https://cdn/phi.png",
                            _team_stats(seed=1, wins=8, losses=1, win_percent=0.889, clinch="x"))
        conferences = standings._parse_conferences(_standings_payload(east_entries=[entry], west_entries=[]))
        self.assertEqual(conferences[0]["teams"][0]["clinch"], "x")


class FormattingTests(unittest.TestCase):
    def test_win_percent_text(self) -> None:
        cases = {
            0.125: "12.5%",
            0.889: "88.9%",
            0.75: "75%",
            0.5: "50%",
            1.0: "100%",
            0.0: "0%",
            None: None,
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(standings._percent_text(value), expected)

    def test_streak_text(self) -> None:
        cases = {"W5": "5连胜", "L3": "3连败", "W1": "1连胜", "L1": "1连败", "X2": None, "": None, None: None}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(standings._streak_text(value), expected)


class FetchTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._cache_patch = patch.object(cache_store, "CACHE_DIR", Path(self._temp_dir.name))
        self._cache_patch.start()
        self._client_patch = patch.object(standings, "_http_client", _stub_http_client)
        self._client_patch.start()

    def tearDown(self) -> None:
        self._client_patch.stop()
        self._cache_patch.stop()
        self._temp_dir.cleanup()

    def _cache_files(self) -> list[Path]:
        return sorted(Path(self._temp_dir.name).iterdir())

    def _season_cache(self) -> dict:
        season_files = [path for path in self._cache_files() if "season:" in path.name.replace("_", ":")]
        self.assertTrue(season_files)
        return json.loads(season_files[0].read_text(encoding="utf-8"))

    def test_primary_season_cached(self) -> None:
        calls: list[str] = []

        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(url)
            return _standings_payload(east_entries=_east_entries(), west_entries=_west_entries())

        with patch.object(standings, "_get_json", side_effect=fake):
            first = get_standings("nba")
            second = get_standings("nba")

        self.assertEqual(len(calls), 1)
        self.assertIn("season=2027", calls[0])
        self.assertEqual(first["season"], {"year": 2027, "displayName": "2026-27", "label": "2026-27 常规赛"})
        self.assertEqual(first["source"], "espn-standings")
        self.assertEqual(first["cacheStatus"], "miss")
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(second["conferences"], first["conferences"])
        self.assertEqual(self._season_cache()["ttl"], 600)

    def test_falls_back_to_previous_year_when_no_games(self) -> None:
        calls: list[str] = []

        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(url)
            if "season=2027" in url:
                return _standings_payload(east_entries=_zero_game_entries(), west_entries=[])
            return _standings_payload(
                season_year=2026, display_name="2025-26",
                east_entries=_east_entries(), west_entries=_west_entries(),
            )

        with patch.object(standings, "_get_json", side_effect=fake):
            first = get_standings("nba")
            second = get_standings("nba")

        self.assertEqual(len(calls), 2)
        self.assertIn("season=2027", calls[0])
        self.assertIn("season=2026", calls[1])
        self.assertEqual(first["season"], {"year": 2026, "displayName": "2025-26", "label": "2025-26 常规赛"})
        self.assertEqual(len(first["conferences"]), 2)
        # Resolved season is remembered, so the next call needs no network at all.
        self.assertEqual(second["cacheStatus"], "fresh")
        self.assertEqual(len(calls), 2)

    def test_falls_back_when_primary_has_no_conferences(self) -> None:
        calls: list[str] = []

        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            calls.append(url)
            if "season=2027" in url:
                return {"season": {"year": 2027, "displayName": "2026-27"}, "children": []}
            return _standings_payload(
                season_year=2026, display_name="2025-26",
                east_entries=_east_entries(), west_entries=_west_entries(),
            )

        with patch.object(standings, "_get_json", side_effect=fake):
            result = get_standings("nba")
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["season"]["year"], 2026)

    def test_network_error_on_primary_uses_fallback(self) -> None:
        def fake(client, url, params=None):  # type: ignore[no-untyped-def]
            if "season=2027" in url:
                raise httpx.ConnectError("boom")
            return _standings_payload(
                season_year=2026, display_name="2025-26",
                east_entries=_east_entries(), west_entries=_west_entries(),
            )

        with patch.object(standings, "_get_json", side_effect=fake):
            result = get_standings("nba")
        self.assertEqual(result["season"]["year"], 2026)

    def test_both_seasons_empty_raises(self) -> None:
        with patch.object(standings, "_get_json", return_value={"children": []}):
            with self.assertRaises(StandingsError):
                get_standings("nba")
        self.assertEqual(self._cache_files(), [])

    def test_upstream_failure_raises(self) -> None:
        with patch.object(standings, "_get_json", side_effect=httpx.ConnectError("down")):
            with self.assertRaises(StandingsError):
                get_standings("nba")

    def test_invalid_sport(self) -> None:
        with self.assertRaises(ValueError):
            get_standings("mlb")
        with self.assertRaises(ValueError):
            get_standings("")


class ServerRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = server.app.test_client()
        self._temp_dir = tempfile.TemporaryDirectory()
        self._dist_dir = Path(self._temp_dir.name)
        (self._dist_dir / "index.html").write_text("<html>standings shell</html>", encoding="utf-8")
        self._dist_patch = patch.object(server, "DIST_DIR", self._dist_dir)
        self._dist_patch.start()

    def tearDown(self) -> None:
        self._dist_patch.stop()
        self._temp_dir.cleanup()

    def test_standings_page_serves_spa_shell(self) -> None:
        response = self.client.get("/standings")
        try:
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"standings shell", response.data)
        finally:
            response.close()

    def test_api_success(self) -> None:
        payload = {"sport": "nba", "source": "espn-standings", "season": {"year": 2027}, "conferences": []}
        with patch.object(standings, "get_standings", return_value=payload) as getter:
            response = self.client.get("/api/standings?sport=nba")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), payload)
        getter.assert_called_once_with("nba")

    def test_api_defaults_to_nba(self) -> None:
        with patch.object(standings, "get_standings", return_value={"sport": "nba"}) as getter:
            response = self.client.get("/api/standings")
        self.assertEqual(response.status_code, 200)
        getter.assert_called_once_with("nba")

    def test_invalid_sport_returns_400(self) -> None:
        response = self.client.get("/api/standings?sport=mlb")
        self.assertEqual(response.status_code, 400)
        body = response.get_json()
        self.assertTrue(body.get("error"))
        self.assertEqual(body.get("httpStatus"), 400)
        self.assertIn("nba", body.get("message", ""))

    def test_upstream_error_returns_502(self) -> None:
        with patch.object(standings, "get_standings", side_effect=StandingsError("upstream down")):
            response = self.client.get("/api/standings?sport=nba")
        self.assertEqual(response.status_code, 502)
        body = response.get_json()
        self.assertTrue(body.get("error"))
        self.assertEqual(body.get("retryAfterMs"), 30000)


if __name__ == "__main__":
    unittest.main()
