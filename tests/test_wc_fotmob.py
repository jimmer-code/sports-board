from __future__ import annotations

import json
from datetime import datetime

from wc_database import get_connection, get_match, initialize_database, latest_squad_reference, transaction, upsert_schedule_events
from wc_fotmob import extract_next_page_props, maybe_sync_fotmob_matchday_cache, normalize_match_lineups, normalize_world_cup_fixtures
from wc_sync import sync_world_cup_scope


def _wc_event():
    return {
        "id": "wc-760415",
        "sport": "wc",
        "sourceEventId": "760415",
        "stage": "Group Stage",
        "status": "final",
        "startTime": "2026-06-11T19:00:00+00:00",
        "headline": "Mexico vs South Africa",
        "venue": "Mexico City Stadium",
        "home": {"name": "Mexico", "code": "MEX", "score": 2},
        "away": {"name": "South Africa", "code": "RSA", "score": 0},
    }


def _fotmob_index_props():
    return {
        "fixtures": {
            "allMatches": [
                {
                    "round": "1",
                    "pageUrl": "/matches/south-africa-vs-mexico/1einvt#4667751",
                    "id": "4667751",
                    "home": {"name": "Mexico", "shortName": "Mexico", "id": "6710"},
                    "away": {"name": "South Africa", "shortName": "South Africa", "id": "6316"},
                    "group": "A",
                    "status": {
                        "utcTime": "2026-06-11T19:00:00Z",
                        "finished": True,
                        "started": True,
                        "scoreStr": "2 - 0",
                    },
                },
            ],
        },
    }


def _fotmob_team_props(team_id: str, name: str):
    if team_id == "6710":
        members = [
            {
                "id": 720560,
                "name": "Julián Quiñones",
                "shirtNumber": 16,
                "age": 29,
                "cname": "Al Qadsiah",
                "role": {"fallback": "Attacker"},
                "height": 177,
                "rating": 8.83,
            },
            {
                "id": 292313,
                "name": "Raul Jiménez",
                "shirtNumber": 9,
                "age": 35,
                "cname": "Wolverhampton Wanderers",
                "role": {"fallback": "Attacker"},
            },
        ]
    else:
        members = [
            {
                "id": 253991,
                "name": "Ronwen Williams",
                "shirtNumber": 1,
                "age": 34,
                "cname": "Mamelodi Sundowns FC",
                "role": {"fallback": "Keeper"},
            },
        ]
    return {
        "fallback": {
            f"team-{team_id}": {
                "squad": {
                    "squad": [
                        {"title": "coach", "members": [{"id": 1, "name": f"{name} Coach"}]},
                        {"title": "attackers", "members": members},
                    ],
                },
            },
        },
    }


def _fotmob_match_props():
    return {
        "general": {
            "matchId": "4667751",
            "leagueName": "World Cup Grp. A",
            "coverageLevel": "xG",
            "matchTimeUTCDate": "2026-06-11T19:00:00.000Z",
            "started": True,
            "finished": True,
        },
        "header": {
            "teams": [
                {"name": "Mexico", "score": 2},
                {"name": "South Africa", "score": 0},
            ],
        },
        "content": {
            "lineup": {
                "homeTeam": {
                    "formation": "4-1-4-1",
                    "starters": [
                        {
                            "id": 720560,
                            "name": "Julián Quiñones",
                            "shirtNumber": "16",
                            "age": 29,
                            "primaryTeamName": "Al Qadsiah",
                            "performance": {"rating": 8.8},
                            "isCaptain": False,
                        },
                    ],
                    "subs": [
                        {"id": 728365, "name": "Alexis Vega", "shirtNumber": "10"},
                    ],
                },
                "awayTeam": {
                    "formation": "5-3-2",
                    "starters": [
                        {
                            "id": 253991,
                            "name": "Ronwen Williams",
                            "shirtNumber": "1",
                            "isCaptain": True,
                        },
                    ],
                    "subs": [],
                },
            },
            "matchFacts": {
                "events": {
                    "events": [
                        {
                            "reactKey": "goal-1",
                            "timeStr": 9,
                            "type": "Goal",
                            "time": 9,
                            "eventId": 14198900,
                            "player": {"id": 720560, "name": "Julián Quiñones", "profileUrl": "/players/720560/julian-quinones"},
                            "homeScore": 0,
                            "awayScore": 0,
                            "isHome": True,
                            "fullName": "Julián Quiñones",
                            "playerId": 720560,
                            "newScore": [1, 0],
                            "assistPlayerId": 971628,
                            "assistInput": "Érik Lira",
                            "assistProfileUrl": "/players/971628/erik-lira",
                            "shotmapEvent": {
                                "expectedGoals": 0.195,
                                "shotType": "RightFoot",
                                "situation": "RegularPlay",
                                "period": "FirstHalf",
                                "x": 89.9,
                                "y": 38.2,
                            },
                        },
                    ],
                },
                "topPlayers": {
                    "homeTopPlayers": [
                        {
                            "playerId": 720560,
                            "name": {"fullName": "Julián Quiñones"},
                            "playerRating": 8.83,
                            "playerRatingRounded": "8.8",
                            "manOfTheMatch": True,
                            "teamId": "6710",
                            "positionLabel": {"label": "LW"},
                        },
                    ],
                    "awayTopPlayers": [],
                },
            },
            "playerStats": {
                "720560": {"rating": 8.83, "shotmap": [{"id": 1}]},
            },
        },
    }


def _starter(index: int, name: str | None = None):
    return {
        "id": 800000 + index,
        "name": name or f"Starter {index}",
        "shirtNumber": str(index),
        "age": 25,
        "primaryTeamName": "Club",
    }


def _prematch_fotmob_match_props():
    return {
        "general": {
            "matchId": "4667758",
            "leagueName": "World Cup Grp. B",
            "coverageLevel": "lower",
            "matchTimeUTCDate": "2026-06-13T19:00:00.000Z",
            "started": False,
            "finished": False,
        },
        "header": {
            "teams": [
                {"name": "Qatar", "score": 0},
                {"name": "Switzerland", "score": 0},
            ],
        },
        "content": {
            "lineup": {
                "matchId": "4667758",
                "lineupType": "standard",
                "source": "enetpulse",
                "homeTeam": {
                    "formation": "4-3-3",
                    "starters": [_starter(i, "Mahmud Abunada" if i == 1 else None) for i in range(1, 12)],
                    "subs": [_starter(20, "Meshaal Barsham")],
                },
                "awayTeam": {
                    "formation": "3-4-3",
                    "starters": [_starter(100 + i, "Gregor Kobel" if i == 1 else None) for i in range(1, 12)],
                    "subs": [_starter(120, "Yvon Mvogo")],
                },
            },
            "matchFacts": {"events": {"events": []}, "topPlayers": {}},
            "playerStats": {},
        },
    }


def test_fotmob_index_html_extracts_world_cup_fixtures():
    html = (
        '<html><body><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps({"props": {"pageProps": _fotmob_index_props()}})
        + "</script></body></html>"
    )

    fixtures = normalize_world_cup_fixtures(extract_next_page_props(html))

    assert fixtures[0]["providerMatchId"] == "4667751"
    assert fixtures[0]["home"]["providerTeamId"] == "6710"
    assert fixtures[0]["pageUrl"] == "https://www.fotmob.com/en-GB/matches/south-africa-vs-mexico/1einvt"


def test_prematch_standard_fotmob_lineup_is_confirmed():
    target = {
        "matchId": "wc-760420",
        "providerMatchId": "4667758",
        "homeTeamId": "team_qat",
        "awayTeamId": "team_sui",
    }

    lineups = normalize_match_lineups(_prematch_fotmob_match_props(), target, fetched_at="2026-06-13T18:15:00Z")

    assert [item["lineup_type"] for item in lineups] == ["confirmed", "confirmed"]
    assert lineups[0]["formation"] == "4-3-3"
    assert lineups[0]["starters"][0]["displayName"] == "Mahmud Abunada"


def test_fotmob_public_sync_caches_squads_lineups_and_match_recap(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [_wc_event()],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-12T00:00:00Z"},
            )

    def fake_fetch(path_or_url: str):
        url = str(path_or_url)
        if "world-cup" in url:
            return _fotmob_index_props(), {"sourceUrl": "https://www.fotmob.com/en-GB/leagues/77/overview/world-cup", "payloadHash": "sha256:index"}
        if "/teams/6710/" in url:
            return _fotmob_team_props("6710", "Mexico"), {"sourceUrl": "https://www.fotmob.com/en-GB/teams/6710/overview/mexico", "payloadHash": "sha256:mex"}
        if "/teams/6316/" in url:
            return _fotmob_team_props("6316", "South Africa"), {"sourceUrl": "https://www.fotmob.com/en-GB/teams/6316/overview/south-africa", "payloadHash": "sha256:rsa"}
        if "/matches/" in url:
            return _fotmob_match_props(), {"sourceUrl": "https://www.fotmob.com/en-GB/matches/south-africa-vs-mexico/1einvt", "payloadHash": "sha256:match"}
        raise AssertionError(url)

    monkeypatch.setattr("wc_fotmob.fetch_fotmob_page_props", fake_fetch)

    result = sync_world_cup_scope("fotmob_public", force=True)

    assert result["status"] == "success"
    assert result["result"]["requestCount"] == 4
    with get_connection(db_path) as conn:
        mexico = latest_squad_reference(conn, "team_mex")
        match = get_match(conn, "wc-760415")

    assert mexico["provider"] == "fotmob"
    assert "photo" not in mexico["corePlayerPool"][0]
    assert mexico["visualPlayerPool"][0]["photo"] == "https://images.fotmob.com/image_resources/playerimages/720560.png"
    assert match["lineups"][0]["lineupType"] == "confirmed"
    assert match["lineups"][0]["starters"][0]["photo"].endswith("/720560.png")
    assert match["matchRecap"]["provider"] == "fotmob"
    assert match["matchRecap"]["events"][0]["type"] == "Goal"
    assert match["matchRecap"]["goals"][0]["player"]["displayName"] == "Julián Quiñones"
    assert match["matchRecap"]["topThreePlayers"][0]["displayName"] == "Julián Quiñones"
    assert match["matchRecap"]["score"] == {"home": 2, "away": 0, "homeName": "Mexico", "awayName": "South Africa"}
    assert match["matchRecap"]["events"][0]["assist"]["displayName"] == "Érik Lira"
    assert match["matchRecap"]["source"]["retrievalMethod"] == "public_html"


def test_matchday_refresh_fetches_only_index_and_single_match(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    monkeypatch.setenv("SPORTSBOARD_DB_PATH", str(db_path))
    initialize_database(db_path)
    with get_connection(db_path) as conn:
        with transaction(conn):
            upsert_schedule_events(
                conn,
                [{
                    "id": "wc-760420",
                    "sport": "wc",
                    "sourceEventId": "760420",
                    "stage": "Group Stage",
                    "status": "upcoming",
                    "startTime": "2026-06-13T19:00:00+00:00",
                    "headline": "Qatar vs Switzerland",
                    "venue": "Levi's Stadium",
                    "home": {"name": "Qatar", "code": "QAT"},
                    "away": {"name": "Switzerland", "code": "SUI"},
                }],
                source={"source": "test-provider", "status": "ok", "fetchedAt": "2026-06-13T18:00:00Z"},
            )

    calls: list[str] = []

    def fake_fetch(path_or_url: str):
        url = str(path_or_url)
        calls.append(url)
        if "world-cup" in url:
            return {
                "fixtures": {
                    "allMatches": [
                        {
                            "round": "1",
                            "pageUrl": "/matches/qatar-vs-switzerland/1beswv",
                            "id": "4667758",
                            "home": {"name": "Qatar", "shortName": "Qatar", "id": "5902"},
                            "away": {"name": "Switzerland", "shortName": "Switzerland", "id": "6717"},
                            "group": "B",
                            "status": {"utcTime": "2026-06-13T19:00:00Z"},
                        },
                    ],
                },
            }, {"sourceUrl": "https://www.fotmob.com/en-GB/leagues/77/overview/world-cup", "payloadHash": "sha256:index"}
        if "/matches/" in url:
            return _prematch_fotmob_match_props(), {"sourceUrl": "https://www.fotmob.com/en-GB/matches/qatar-vs-switzerland/1beswv", "payloadHash": "sha256:match"}
        raise AssertionError(url)

    monkeypatch.setattr("wc_fotmob.fetch_fotmob_page_props", fake_fetch)

    with get_connection(db_path) as conn:
        result = maybe_sync_fotmob_matchday_cache(
            conn,
            "wc-760420",
            now=datetime.fromisoformat("2026-06-13T18:15:00+00:00"),
        )
        match = get_match(conn, "wc-760420")

    assert result["status"] == "success"
    assert result["requestCount"] == 2
    assert len(calls) == 2
    assert match["lineups"][0]["lineupType"] == "confirmed"
    assert match["lineups"][1]["lineupType"] == "confirmed"
