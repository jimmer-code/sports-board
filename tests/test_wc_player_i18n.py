from __future__ import annotations

from wc_database import get_connection, initialize_database
from wc_player_i18n import batch_resolve_zh


def test_batch_resolve_zh_commits_between_wikidata_lookups(monkeypatch, tmp_path):
    db_path = tmp_path / "sportsboard.sqlite3"
    initialize_database(db_path)

    with get_connection(db_path) as conn:
        search_calls = {"count": 0}

        def fake_search(_client, _name):
            search_calls["count"] += 1
            if search_calls["count"] == 2:
                assert not conn.in_transaction
            return [{"id": f"Q{search_calls['count']}"}]

        def fake_labels(_client, qids):
            return {qid: {"zh": f"球员{qid[1:]}" } for qid in qids}

        monkeypatch.setattr("wc_player_i18n._wikidata_search", fake_search)
        monkeypatch.setattr("wc_player_i18n._wikidata_get_labels", fake_labels)
        monkeypatch.setattr("wc_player_i18n.time.sleep", lambda _seconds: None)

        result = batch_resolve_zh(
            conn,
            "fotmob",
            [("p1", "Player One"), ("p2", "Player Two")],
        )

    assert result == {"p1": "球员1", "p2": "球员2"}
