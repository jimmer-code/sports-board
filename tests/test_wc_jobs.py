from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import wc_jobs


NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)


def _kickoff(minutes: int) -> str:
    return (NOW + timedelta(minutes=minutes)).isoformat()


def test_registry_contains_required_lightweight_tasks():
    keys = {task["key"] for task in wc_jobs.list_tasks()}
    assert {
        "sync:teams",
        "sync:schedule",
        "sync:bookmaker_odds",
        "sync:polymarket_events",
        "sync:polymarket_prices",
        "sync:rankings",
        "sync:injuries",
        "sync:lineups",
        "sync:tactics",
        "sync:public_squads",
        "sync:fotmob_public",
        "sync:all_safe",
        "request:record_schedule_response",
        "request:refresh_polymarket_events",
        "predict:upcoming",
        "predict:backfill",
    }.issubset(keys)


def test_describe_task_exposes_metadata_fields():
    task = wc_jobs.describe_task("predict:upcoming")
    assert task["key"] == "predict:upcoming"
    assert task["category"] == "predict"
    assert task["supportsDryRun"] is True
    assert any(option["name"] == "window_end_min" for option in task["acceptedOptions"])
    assert task["safetyNotes"]


def test_invalid_task_returns_failed_run_result():
    result = wc_jobs.run_task("missing:task", trigger="test")
    assert result["status"] == "failed"
    assert result["error"]["code"] == "invalid_task"
    assert result["taskKey"] == "missing:task"
    assert result["durationMs"] >= 0


def test_run_result_redacts_credentials(monkeypatch):
    monkeypatch.setenv("SPORTS_BOARD_FAKE_TOKEN", "super-secret-token")

    def handler(_request):
        return {
            "status": "success",
            "summary": {"message": "token=super-secret-token"},
            "raw": {"apiKey": "super-secret-token"},
        }

    result = wc_jobs._run_registered_for_test("test:redact", handler)
    text = str(result)
    assert "super-secret-token" not in text
    assert "[REDACTED]" in text


def test_sync_scope_delegates_to_wc_sync(monkeypatch):
    calls = []

    def fake_sync(scope, *, force=False, timezone_name="Asia/Shanghai"):
        calls.append((scope, force, timezone_name))
        return {
            "status": "success",
            "scope": scope,
            "syncRunId": "sync-123",
            "result": {"seen": 3, "inserted": 1, "updated": 1, "unchanged": 1},
        }

    monkeypatch.setattr("wc_sync.sync_world_cup_scope", fake_sync)
    result = wc_jobs.run_task(
        "sync:polymarket_events",
        trigger="test",
        options={"force": True, "timezone_name": "UTC"},
    )
    assert calls == [("polymarket_events", True, "UTC")]
    assert result["status"] == "success"
    assert result["summary"]["scope"] == "polymarket_events"
    assert result["related"]["syncRunId"] == "sync-123"


def test_sync_scope_maps_provider_error(monkeypatch):
    monkeypatch.setattr(
        "wc_sync.sync_world_cup_scope",
        lambda scope, **_kwargs: {
            "status": "failed",
            "scope": scope,
            "syncRunId": "sync-fail",
            "error": {"code": "provider_unavailable", "message": "quota exhausted", "retryable": True},
        },
    )
    result = wc_jobs.run_task("sync:bookmaker_odds", trigger="test")
    assert result["status"] == "failed"
    assert result["error"]["code"] == "provider_unavailable"
    assert result["related"]["syncRunId"] == "sync-fail"


def test_filter_upcoming_prediction_candidates():
    matches = [
        {"id": "too-soon", "status": "upcoming", "start_time_utc": _kickoff(10)},
        {"id": "in-window", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "archived", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "live-ok", "status": "upcoming", "start_time_utc": _kickoff(60)},
        {"id": "final", "status": "final", "start_time_utc": _kickoff(60)},
    ]
    out = wc_jobs.filter_upcoming_prediction_candidates(
        matches,
        now=NOW,
        window_start_min=30,
        window_end_min=360,
        archived_ids={"archived"},
        live_ok_ids={"live-ok"},
    )
    assert out == [{"matchId": "in-window", "startTimeUtc": _kickoff(60)}]


def test_predict_upcoming_dry_run_does_not_call_prediction(monkeypatch):
    monkeypatch.setattr(
        "wc_jobs._upcoming_prediction_candidates",
        lambda **_kwargs: [{"matchId": "wc-1", "startTimeUtc": _kickoff(60)}],
    )
    monkeypatch.setattr(
        "wc_predictions.prediction_for_match",
        lambda _match_id: (_ for _ in ()).throw(AssertionError("should not call prediction")),
    )
    result = wc_jobs.run_task("predict:upcoming", trigger="test", options={"dry_run": True})
    assert result["status"] == "dry_run"
    assert result["summary"]["selected"] == 1


def test_predict_upcoming_delegates_to_prediction_pipeline(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "wc_jobs._upcoming_prediction_candidates",
        lambda **_kwargs: [
            {"matchId": "wc-1", "startTimeUtc": _kickoff(60)},
            {"matchId": "wc-2", "startTimeUtc": _kickoff(120)},
        ],
    )

    def fake_prediction(match_id):
        calls.append(match_id)
        return {
            "matchId": match_id,
            "status": "ok",
            "aiStatus": "not_configured",
            "primaryScore": {"label": "1-0"},
        }

    monkeypatch.setattr("wc_predictions.prediction_for_match", fake_prediction)
    result = wc_jobs.run_task("predict:upcoming", trigger="test", options={"max_per_run": 1})
    assert calls == ["wc-1"]
    assert result["status"] == "success"
    assert result["summary"]["succeeded"] == ["wc-1"]
    assert result["summary"]["skipped"] == 1


def test_predict_upcoming_all_non_ok_returns_data_unavailable(monkeypatch):
    monkeypatch.setattr(
        "wc_jobs._upcoming_prediction_candidates",
        lambda **_kwargs: [{"matchId": "wc-1", "startTimeUtc": _kickoff(60)}],
    )
    monkeypatch.setattr(
        "wc_predictions.prediction_for_match",
        lambda _match_id: {
            "matchId": "wc-1",
            "status": "data_insufficient",
            "aiStatus": "data_insufficient",
        },
    )

    result = wc_jobs.run_task("predict:upcoming", trigger="test")

    assert result["status"] == "skipped"
    assert result["skipReason"] == "data_unavailable"
    assert result["error"]["code"] == "data_unavailable"
    assert result["error"]["nextAction"]
    assert result["summary"]["succeeded"] == []
    assert result["summary"]["failed"] == [{"matchId": "wc-1", "reason": "data_insufficient"}]


def test_predict_backfill_skips_without_provider_inputs(monkeypatch):
    monkeypatch.setattr("wc_jobs._backfill_candidates", lambda **_kwargs: [{"matchId": "wc-no-prior"}])
    monkeypatch.setattr("wc_jobs._provider_backfill_one", lambda match_id: {"status": "data_unavailable", "matchId": match_id})

    result = wc_jobs.run_task("predict:backfill", trigger="test")
    assert result["status"] == "skipped"
    assert result["error"]["code"] == "data_unavailable"
    assert result["summary"]["unavailable"] == ["wc-no-prior"]


def test_provider_prior_cutoff_compares_timezone_aware_utc_datetimes():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE source_records (
            id TEXT PRIMARY KEY,
            source TEXT,
            retrieval_method TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE bookmaker_market_priors (
            match_id TEXT,
            market_type TEXT,
            probabilities TEXT,
            created_at TEXT,
            source_record_id TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO source_records VALUES (?, ?, ?)",
        ("src-before", "the-odds-api", "provider_api"),
    )
    conn.execute(
        "INSERT INTO source_records VALUES (?, ?, ?)",
        ("src-after", "the-odds-api", "provider_api"),
    )
    conn.execute(
        "INSERT INTO bookmaker_market_priors VALUES (?, ?, ?, ?, ?)",
        (
            "wc-tz",
            "three_way_result",
            json.dumps({"home": 0.4, "draw": 0.3, "away": 0.3}),
            "2026-06-15T11:45:00+00:00",
            "src-before",
        ),
    )
    conn.execute(
        "INSERT INTO bookmaker_market_priors VALUES (?, ?, ?, ?, ?)",
        (
            "wc-tz",
            "three_way_result",
            json.dumps({"home": 0.9, "draw": 0.05, "away": 0.05}),
            "2026-06-15T12:30:00Z",
            "src-after",
        ),
    )

    prior = wc_jobs._provider_prior_for_match(
        conn,
        "wc-tz",
        "2026-06-15T20:00:00+08:00",
    )

    assert prior is not None
    assert prior["probabilities"]["home"] == 0.4
    assert prior["source"]["fetchedAt"] == "2026-06-15T11:45:00+00:00"


def test_predict_backfill_uses_provider_backed_path(monkeypatch):
    calls = []
    monkeypatch.setattr("wc_jobs._backfill_candidates", lambda **_kwargs: [{"matchId": "wc-provider"}])

    def fake_backfill(match_id):
        calls.append(match_id)
        return {"status": "backfilled", "matchId": match_id, "archiveId": "archive-1"}

    monkeypatch.setattr("wc_jobs._provider_backfill_one", fake_backfill)
    result = wc_jobs.run_task("predict:backfill", trigger="test")
    assert calls == ["wc-provider"]
    assert result["status"] == "success"
    assert result["summary"]["backfilled"] == ["wc-provider"]
    assert result["related"]["archiveIds"] == ["archive-1"]


def test_request_tasks_delegate_without_refetch(monkeypatch):
    schedule = {"events": [{"sport": "wc", "id": "wc-1"}], "timezone": "Asia/Shanghai"}
    calls = []
    monkeypatch.setattr("wc_sync.record_schedule_response", lambda payload: calls.append(payload) or {"seen": 1, "inserted": 1})
    result = wc_jobs.run_task("request:record_schedule_response", trigger="request", payload=schedule)
    assert calls == [schedule]
    assert result["status"] == "success"
    assert result["summary"]["seen"] == 1


def test_run_result_related_ids_do_not_include_job_history(monkeypatch):
    monkeypatch.setattr(
        "wc_sync.sync_world_cup_scope",
        lambda scope, **_kwargs: {"status": "success", "scope": scope, "syncRunId": "sync-1", "result": {}},
    )
    result = wc_jobs.run_task("sync:schedule", trigger="test")
    assert "jobRunId" not in result.get("related", {})
    assert result["related"] == {"syncRunId": "sync-1"}
