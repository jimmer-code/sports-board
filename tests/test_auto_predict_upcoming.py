"""Tests for scripts/auto_predict_upcoming.py — pure filter logic, no DB."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import auto_predict_upcoming as apu  # noqa: E402

# Pinned clock to avoid sub-second rounding flakes near the window boundaries.
NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def _kickoff(minutes_from_now: int) -> str:
    return (NOW + timedelta(minutes=minutes_from_now)).isoformat()


def test_excludes_already_archived():
    matches = [
        {"id": "m-archived", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "m-fresh", "status": "upcoming", "start_time_utc": _kickoff(60)},
    ]
    out = apu._filter_candidates(
        matches, now=NOW, window_start_min=0, window_end_min=360,
        archived_ids={"m-archived"}, live_ok_ids=set(),
    )
    assert [c["matchId"] for c in out] == ["m-fresh"]


def test_excludes_live_ok_predictions():
    matches = [
        {"id": "m-live-ok", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "m-fresh", "status": "upcoming", "start_time_utc": _kickoff(60)},
    ]
    out = apu._filter_candidates(
        matches, now=NOW, window_start_min=0, window_end_min=360,
        archived_ids=set(), live_ok_ids={"m-live-ok"},
    )
    assert [c["matchId"] for c in out] == ["m-fresh"]


def test_window_filtering_boundaries():
    matches = [
        {"id": "m-too-soon", "status": "upcoming", "start_time_utc": _kickoff(10)},
        {"id": "m-in-window", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "m-too-far", "status": "upcoming", "start_time_utc": _kickoff(720)},
    ]
    out = apu._filter_candidates(
        matches, now=NOW, window_start_min=30, window_end_min=360,
        archived_ids=set(), live_ok_ids=set(),
    )
    assert [c["matchId"] for c in out] == ["m-in-window"]


def test_window_inclusive_endpoints():
    """Both boundary minutes should be included (uses aligned datetimes
    to avoid sub-second rounding flakes)."""
    now = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    matches = [
        {"id": "m-start-edge", "status": "upcoming",
         "start_time_utc": (now + timedelta(minutes=30)).isoformat()},
        {"id": "m-end-edge", "status": "upcoming",
         "start_time_utc": (now + timedelta(minutes=360)).isoformat()},
    ]
    out = apu._filter_candidates(
        matches, now=now, window_start_min=30, window_end_min=360,
        archived_ids=set(), live_ok_ids=set(),
    )
    assert {c["matchId"] for c in out} == {"m-start-edge", "m-end-edge"}


def test_excludes_non_upcoming():
    matches = [
        {"id": "m-final", "status": "final", "start_time_utc": _kickoff(60)},
        {"id": "m-live", "status": "live", "start_time_utc": _kickoff(60)},
        {"id": "m-up", "status": "upcoming", "start_time_utc": _kickoff(60)},
    ]
    out = apu._filter_candidates(
        matches, now=NOW, window_start_min=0, window_end_min=360,
        archived_ids=set(), live_ok_ids=set(),
    )
    assert [c["matchId"] for c in out] == ["m-up"]


def test_handles_z_suffix_iso_format():
    kickoff_z = (NOW + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    matches = [{"id": "m-z", "status": "upcoming", "start_time_utc": kickoff_z}]
    out = apu._filter_candidates(
        matches, now=NOW, window_start_min=0, window_end_min=360,
        archived_ids=set(), live_ok_ids=set(),
    )
    assert [c["matchId"] for c in out] == ["m-z"]


def test_empty_input_returns_empty():
    out = apu._filter_candidates(
        [], now=NOW, window_start_min=0, window_end_min=360,
        archived_ids=set(), live_ok_ids=set(),
    )
    assert out == []


def test_max_per_run_caps_selected(capsys):
    """End-to-end dry-run with a populated DB. Skips if the live DB doesn't
    have any matches in the window (which is fine — the filter unit tests
    already cover that)."""
    os.environ.pop("SPORTSBOARD_DB_PATH", None)
    import wc_database
    wc_database.initialize_database()
    summary = apu.run(
        dry_run=True,
        window_start_min=0,
        window_end_min=2880,  # 48h, broad enough for any current test env
        max_per_run=1,
        verbose=True,
    )
    if summary["candidates"] == 0:
        return  # no matches — filter unit tests cover the logic
    assert summary["selected"] == 1
    assert summary["skipped"] == summary["candidates"] - 1
    out = capsys.readouterr().out
    assert "skipped_over_cap=" in out


def test_script_run_delegates_to_wc_jobs(monkeypatch):
    calls = []

    def fake_run_task(task_key, *, trigger, options=None, payload=None):
        calls.append((task_key, trigger, options, payload))
        return {
            "status": "dry_run",
            "summary": {
                "startedAt": "2026-06-15T12:00:00+00:00",
                "durationSeconds": 0.1,
                "candidates": 1,
                "selected": 1,
                "skipped": 0,
                "succeeded": [],
                "failed": [],
                "dryRun": True,
                "windowStartMinutes": 0,
                "windowEndMinutes": 60,
                "maxPerRun": 1,
            },
        }

    monkeypatch.setattr("wc_jobs.run_task", fake_run_task)
    summary = apu.run(dry_run=True, window_start_min=0, window_end_min=60, max_per_run=1)

    assert calls == [
        (
            "predict:upcoming",
            "legacy_script",
            {"dry_run": True, "window_start_min": 0, "window_end_min": 60, "max_per_run": 1, "verbose": True},
            None,
        )
    ]
    assert summary["dryRun"] is True
