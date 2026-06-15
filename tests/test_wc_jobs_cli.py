from __future__ import annotations

import json

import wc_jobs


def _run_cli(args, capsys):
    code = wc_jobs.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_cli_list_json(capsys):
    code, out, _err = _run_cli(["list", "--json"], capsys)
    assert code == 0
    payload = json.loads(out)
    keys = {item["key"] for item in payload["tasks"]}
    assert "sync:polymarket_events" in keys
    assert "predict:upcoming" in keys
    assert "predict:backfill" in keys


def test_cli_describe_json(capsys):
    code, out, _err = _run_cli(["describe", "predict:upcoming", "--json"], capsys)
    assert code == 0
    payload = json.loads(out)
    assert payload["task"]["key"] == "predict:upcoming"
    assert payload["task"]["supportsDryRun"] is True


def test_cli_invalid_task_json_exits_nonzero(capsys):
    code, out, _err = _run_cli(["run", "missing:task", "--json"], capsys)
    assert code != 0
    payload = json.loads(out)
    assert payload["status"] == "failed"
    assert payload["error"]["code"] == "invalid_task"


def test_cli_rejects_invalid_option(capsys):
    code, out, _err = _run_cli(["run", "sync:schedule", "--window-end-min", "60", "--json"], capsys)
    assert code != 0
    payload = json.loads(out)
    assert payload["error"]["code"] == "invalid_option"


def test_cli_run_sync_json(monkeypatch, capsys):
    monkeypatch.setattr(
        "wc_sync.sync_world_cup_scope",
        lambda scope, **_kwargs: {
            "status": "success",
            "scope": scope,
            "syncRunId": "sync-cli",
            "result": {"seen": 1},
        },
    )
    code, out, _err = _run_cli(["run", "sync:polymarket_events", "--json"], capsys)
    assert code == 0
    payload = json.loads(out)
    assert payload["status"] == "success"
    assert payload["related"]["syncRunId"] == "sync-cli"


def test_cli_predict_upcoming_dry_run_json(monkeypatch, capsys):
    monkeypatch.setattr(
        "wc_jobs._upcoming_prediction_candidates",
        lambda **_kwargs: [{"matchId": "wc-1", "startTimeUtc": "2026-06-15T12:30:00+00:00"}],
    )
    code, out, _err = _run_cli(["run", "predict:upcoming", "--dry-run", "--json"], capsys)
    assert code == 0
    payload = json.loads(out)
    assert payload["status"] == "dry_run"
    assert payload["summary"]["selected"] == 1


def test_cli_predict_backfill_unavailable_json(monkeypatch, capsys):
    monkeypatch.setattr("wc_jobs._backfill_candidates", lambda **_kwargs: [{"matchId": "wc-no-prior"}])
    monkeypatch.setattr("wc_jobs._provider_backfill_one", lambda match_id: {"status": "data_unavailable", "matchId": match_id})
    code, out, _err = _run_cli(["run", "predict:backfill", "--match-id", "wc-no-prior", "--json"], capsys)
    assert code == 0
    payload = json.loads(out)
    assert payload["status"] == "skipped"
    assert payload["error"]["code"] == "data_unavailable"


def test_cli_redacts_credentials(monkeypatch, capsys):
    monkeypatch.setenv("SPORTS_BOARD_FAKE_TOKEN", "cli-secret-token")

    def handler(_request):
        return {"status": "failed", "error": {"code": "provider_error", "message": "cli-secret-token", "retryable": True}}

    monkeypatch.setitem(wc_jobs.REGISTRY, "test:secret", wc_jobs._task_for_test("test:secret", handler))
    code, out, _err = _run_cli(["run", "test:secret", "--json"], capsys)
    assert code != 0
    assert "cli-secret-token" not in out
    assert "[REDACTED]" in out
