from __future__ import annotations

from wc_public_squads import parse_wikipedia_current_squad


def test_parse_wikipedia_current_squad_extracts_compact_player_pool():
    html = """
    <div class="mw-heading mw-heading3"><h3 id="Current_squad">Current squad</h3></div>
    <p>The following players were named.</p>
    <table class="sortable wikitable plainrowheaders">
      <tr><th>No.</th><th>Pos.</th><th>Player</th><th>Date of birth (age)</th><th>Caps</th><th>Goals</th><th>Club</th></tr>
      <tr><td>1</td><td>1 GK</td><th>Jordan Pickford (captain)</th><td>(1994-03-07) 7 March 1994 (age 32)</td><td>84</td><td>0</td><td>Everton</td></tr>
      <tr><td>9</td><td>4 FW</td><th>Harry Kane</th><td>(1993-07-28) 28 July 1993 (age 32)</td><td>114</td><td>79</td><td>Bayern Munich</td></tr>
    </table>
    """

    players = parse_wikipedia_current_squad(html)

    assert players == [
        {
            "playerId": players[0]["playerId"],
            "displayName": "Jordan Pickford",
            "position": "Goalkeeper",
            "number": 1,
            "age": 32,
            "club": "Everton",
        },
        {
            "playerId": players[1]["playerId"],
            "displayName": "Harry Kane",
            "position": "Attacker",
            "number": 9,
            "age": 32,
            "club": "Bayern Munich",
        },
    ]
    assert players[0]["playerId"].startswith("wiki:")
