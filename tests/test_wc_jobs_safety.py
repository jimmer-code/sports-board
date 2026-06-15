from __future__ import annotations

from pathlib import Path

import wc_jobs


def _fixture_env_name() -> str:
    return "ODDS_API_" + "FIXTURE_PATH"


def test_no_heavy_job_system_artifacts_exist():
    assert not Path("jobs").exists()
    assert not any("job_runs" in path.read_text(encoding="utf-8", errors="ignore") for path in Path("migrations").rglob("*.sql"))
    server_text = Path("server.py").read_text(encoding="utf-8")
    assert "/api/jobs/status" not in server_text
    assert "queue inspection" not in server_text.lower()


def test_active_registry_excludes_fixture_and_retired_provider_terms():
    forbidden = [
        _fixture_env_name(),
        "reusable fixture",
        "fixture-backed",
        "apifootball",
        "api-football",
        "APIFOOTBALL",
    ]
    for task in wc_jobs.list_tasks():
        haystack = " ".join([
            task["key"],
            task.get("title", ""),
            task.get("description", ""),
            " ".join(task.get("safetyNotes") or []),
        ]).lower()
        assert _fixture_env_name().lower() not in haystack
        assert "apifootball" not in haystack
        assert "api-football" not in haystack
        assert "fixture-backed" not in haystack
        assert "reusable fixture" not in haystack
        assert all(item.lower() not in haystack for item in forbidden)


def test_synthetic_backfill_is_not_registered_as_active_task():
    haystack = "\n".join(
        " ".join([
            task["key"],
            task.get("title", ""),
            task.get("description", ""),
            " ".join(task.get("safetyNotes") or []),
        ])
        for task in wc_jobs.list_tasks()
    )
    assert "NO_ODDS_CASES" not in haystack
    assert "_synthesized_poisson_result" not in haystack
    assert "no_odds_synthetic_backfill" not in haystack
    assert "seed_historical_score_predictions" not in haystack


def test_forbidden_runtime_paths_not_added_to_wc_jobs():
    text = Path("wc_jobs.py").read_text(encoding="utf-8")
    assert _fixture_env_name() not in text
    assert "job_runs" not in text
    assert "ThreadPoolExecutor" not in text
    assert "queue.Queue" not in text
    assert "APIFOOTBALL" not in text
