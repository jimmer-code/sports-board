from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import backfill_missing_archives as bma  # noqa: E402


def test_backfill_script_delegates_to_provider_backed_task(monkeypatch, capsys):
    calls = []

    def fake_run_task(task_key, *, trigger, options=None, payload=None):
        calls.append((task_key, trigger, options, payload))
        return {
            "status": "dry_run",
            "summary": {"backfilled": [], "unavailable": ["wc-no-prior"], "skipped": [], "dryRun": True},
            "error": {"code": "data_unavailable", "message": "No provider-backed prior.", "retryable": False},
        }

    monkeypatch.setattr("wc_jobs.run_task", fake_run_task)
    code = bma.main(["--dry-run", "--match-id", "wc-no-prior", "--db", "/tmp/test.sqlite3"])
    out = capsys.readouterr().out

    assert code == 0
    assert calls == [
        (
            "predict:backfill",
            "legacy_script",
            {"dry_run": True, "match_id": "wc-no-prior", "db": "/tmp/test.sqlite3"},
            None,
        )
    ]
    assert "predict:backfill" in out


def test_synthetic_no_odds_branch_is_retired():
    with pytest.raises(RuntimeError, match="provider-backed"):
        bma.fix_no_odds_cases()
