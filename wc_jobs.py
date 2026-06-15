from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable


DEFAULT_WINDOW_START_MIN = 30
DEFAULT_WINDOW_END_MIN = 6 * 60
DEFAULT_MAX_PER_RUN = 8

RUN_STATUSES = {"success", "failed", "skipped", "running", "dry_run"}


TaskHandler = Callable[[dict[str, Any]], dict[str, Any]]


def _option(name: str, option_type: str, default: Any = None) -> dict[str, Any]:
    payload = {"name": name, "type": option_type}
    if default is not None:
        payload["default"] = default
    return payload


def _task(
    key: str,
    *,
    title: str,
    category: str,
    description: str,
    provider_access: bool,
    supports_dry_run: bool,
    accepted_options: list[dict[str, Any]] | None,
    safety_notes: list[str] | None,
    handler: TaskHandler,
) -> dict[str, Any]:
    return {
        "key": key,
        "title": title,
        "category": category,
        "description": description,
        "providerAccess": provider_access,
        "supportsDryRun": supports_dry_run,
        "acceptedOptions": accepted_options or [],
        "safetyNotes": safety_notes or [],
        "handler": handler,
    }


def _task_for_test(key: str, handler: TaskHandler) -> dict[str, Any]:
    return _task(
        key,
        title=key,
        category="test",
        description="Test-only registered task.",
        provider_access=False,
        supports_dry_run=False,
        accepted_options=[],
        safety_notes=[],
        handler=handler,
    )


def _safe_task(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "key": task["key"],
        "title": task["title"],
        "category": task["category"],
        "description": task["description"],
        "providerAccess": task["providerAccess"],
        "supportsDryRun": task["supportsDryRun"],
        "acceptedOptions": list(task.get("acceptedOptions") or []),
        "safetyNotes": list(task.get("safetyNotes") or []),
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_datetime_utc(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _default_result(
    task_key: str,
    *,
    trigger: str,
    started_at: str,
    status: str,
    summary: dict[str, Any] | None = None,
    related: dict[str, Any] | None = None,
    skip_reason: str | None = None,
    error: dict[str, Any] | None = None,
    raw: Any = None,
) -> dict[str, Any]:
    finished_at = _utc_now_iso()
    try:
        duration_ms = max(
            0,
            int(
                (
                    datetime.fromisoformat(finished_at)
                    - datetime.fromisoformat(started_at)
                ).total_seconds()
                * 1000
            ),
        )
    except ValueError:
        duration_ms = 0
    if status not in RUN_STATUSES:
        status = "failed"
        error = error or _error("unexpected_error", f"Unsupported run status: {status}", retryable=False)
    result = {
        "taskKey": task_key,
        "status": status,
        "trigger": trigger,
        "startedAt": started_at,
        "finishedAt": finished_at,
        "durationMs": duration_ms,
        "summary": summary or {},
        "related": related or {},
        "skipReason": skip_reason,
        "error": error,
    }
    if raw is not None:
        result["raw"] = raw
    return _redact(result)


def _error(code: str, message: str, *, retryable: bool = False) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "retryable": bool(retryable),
        "nextAction": _next_action(code),
    }


def _next_action(code: str) -> str:
    return {
        "invalid_task": "List tasks with `python3 -m wc_jobs list` and choose a supported key.",
        "invalid_option": "Describe the task and retry with supported options.",
        "unsupported_operation": "Use the active provider-backed task or leave this retired path unavailable.",
        "provider_error": "Check the provider response and retry when the provider is available.",
        "provider_unavailable": "Configure real provider credentials or wait for quota/provider recovery.",
        "data_unavailable": "Sync real provider data first, or leave the item unavailable.",
        "prediction_failed": "Review the prediction error and retry after inputs are available.",
        "already_running": "Wait for the existing run to finish or retry with force when safe.",
        "unexpected_error": "Review logs for the exception and rerun after fixing the cause.",
    }.get(code, "Review the result and retry only after the cause is resolved.")


def _secret_values() -> list[str]:
    values = []
    secret_markers = ("KEY", "TOKEN", "SECRET", "PASSWORD")
    for key, value in os.environ.items():
        if not value or len(value) < 4:
            continue
        if any(marker in key.upper() for marker in secret_markers):
            values.append(value)
    return values


def _redact(value: Any) -> Any:
    secret_values = _secret_values()

    def walk(item: Any) -> Any:
        if isinstance(item, dict):
            out = {}
            for key, val in item.items():
                if any(marker in str(key).lower() for marker in ("apikey", "api_key", "token", "secret", "password")):
                    out[key] = "[REDACTED]" if val else val
                else:
                    out[key] = walk(val)
            return out
        if isinstance(item, list):
            return [walk(part) for part in item]
        if isinstance(item, tuple):
            return [walk(part) for part in item]
        if isinstance(item, str):
            redacted = item
            for secret in secret_values:
                redacted = redacted.replace(secret, "[REDACTED]")
            return redacted
        return item

    return walk(value)


def list_tasks() -> list[dict[str, Any]]:
    return [_safe_task(REGISTRY[key]) for key in sorted(REGISTRY)]


def describe_task(task_key: str) -> dict[str, Any]:
    task = REGISTRY.get(str(task_key or "").strip())
    if not task:
        raise KeyError(task_key)
    return _safe_task(task)


def _accepted_option_names(task: dict[str, Any]) -> set[str]:
    return {option["name"] for option in task.get("acceptedOptions") or []}


def run_task(
    task_key: str,
    *,
    trigger: str = "manual",
    options: dict[str, Any] | None = None,
    payload: Any = None,
) -> dict[str, Any]:
    task_key = str(task_key or "").strip()
    started_at = _utc_now_iso()
    task = REGISTRY.get(task_key)
    if not task:
        return _default_result(
            task_key,
            trigger=trigger,
            started_at=started_at,
            status="failed",
            error=_error("invalid_task", f"Unsupported World Cup data task: {task_key}", retryable=False),
        )

    options = {key: value for key, value in (options or {}).items() if value is not None}
    accepted = _accepted_option_names(task)
    unsupported = sorted(key for key in options if key not in accepted)
    if unsupported:
        return _default_result(
            task_key,
            trigger=trigger,
            started_at=started_at,
            status="failed",
            error=_error(
                "invalid_option",
                f"Unsupported option(s) for {task_key}: {', '.join(unsupported)}",
                retryable=False,
            ),
        )
    if options.get("dry_run") and not task.get("supportsDryRun"):
        return _default_result(
            task_key,
            trigger=trigger,
            started_at=started_at,
            status="failed",
            error=_error("invalid_option", f"{task_key} does not support dry run.", retryable=False),
        )

    db_path = options.get("db")
    old_db_path = None
    if db_path:
        old_db_path = os.environ.get("SPORTSBOARD_DB_PATH")
        os.environ["SPORTSBOARD_DB_PATH"] = str(db_path)

    request = {
        "taskKey": task_key,
        "trigger": trigger,
        "options": options,
        "payload": payload,
        "startedAt": started_at,
    }
    try:
        raw_result = task["handler"](request)
        return _coerce_handler_result(task_key, trigger=trigger, started_at=started_at, raw_result=raw_result)
    except Exception as exc:  # pragma: no cover - defensive
        return _default_result(
            task_key,
            trigger=trigger,
            started_at=started_at,
            status="failed",
            error=_error("unexpected_error", repr(exc), retryable=True),
        )
    finally:
        if db_path:
            if old_db_path is None:
                os.environ.pop("SPORTSBOARD_DB_PATH", None)
            else:
                os.environ["SPORTSBOARD_DB_PATH"] = old_db_path


def _coerce_handler_result(
    task_key: str,
    *,
    trigger: str,
    started_at: str,
    raw_result: dict[str, Any],
) -> dict[str, Any]:
    status = raw_result.get("status", "success")
    if status == "data_unavailable":
        status = "skipped"
    return _default_result(
        task_key,
        trigger=trigger,
        started_at=started_at,
        status=status,
        summary=raw_result.get("summary"),
        related=raw_result.get("related"),
        skip_reason=raw_result.get("skipReason"),
        error=raw_result.get("error"),
        raw=raw_result.get("raw"),
    )


def _run_registered_for_test(task_key: str, handler: TaskHandler) -> dict[str, Any]:
    started_at = _utc_now_iso()
    return _coerce_handler_result(task_key, trigger="test", started_at=started_at, raw_result=handler({}))


def filter_upcoming_prediction_candidates(
    matches: list[dict[str, Any]],
    *,
    now: datetime,
    window_start_min: int,
    window_end_min: int,
    archived_ids: set[str],
    live_ok_ids: set[str],
) -> list[dict[str, Any]]:
    start = now + timedelta(minutes=window_start_min)
    end = now + timedelta(minutes=window_end_min)
    out: list[dict[str, Any]] = []
    for match in matches:
        if match.get("status") != "upcoming":
            continue
        kickoff_text = str(match.get("start_time_utc") or match.get("startTimeUtc") or "")
        if kickoff_text.endswith("Z"):
            kickoff_text = kickoff_text[:-1] + "+00:00"
        try:
            kickoff = datetime.fromisoformat(kickoff_text)
        except ValueError:
            continue
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        if not (start <= kickoff <= end):
            continue
        match_id = match["id"]
        if match_id in archived_ids or match_id in live_ok_ids:
            continue
        out.append({"matchId": match_id, "startTimeUtc": kickoff.isoformat()})
    return out


def _upcoming_prediction_candidates(
    *,
    window_start_min: int,
    window_end_min: int,
) -> list[dict[str, Any]]:
    from wc_database import get_connection, initialize_database

    initialize_database()
    now = datetime.now(timezone.utc)
    start_min = now + timedelta(minutes=window_start_min)
    end_min = now + timedelta(minutes=window_end_min)
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, start_time_utc, status
            FROM world_cup_matches
            WHERE status = 'upcoming'
              AND start_time_utc >= ?
              AND start_time_utc <= ?
            ORDER BY start_time_utc
            """,
            (start_min.isoformat(), end_min.isoformat()),
        ).fetchall()
        archived_ids = {
            row["match_id"]
            for row in conn.execute("SELECT DISTINCT match_id FROM score_prediction_archives").fetchall()
        }
        now_iso_str = now.isoformat()
        live_ok_ids = {
            row["match_id"]
            for row in conn.execute(
                """
                SELECT DISTINCT match_id FROM score_prediction_results
                WHERE status = 'ok'
                  AND (expires_at IS NULL OR expires_at > ?)
                """,
                (now_iso_str,),
            ).fetchall()
        }
    matches = [{"id": row["id"], "start_time_utc": row["start_time_utc"], "status": row["status"]} for row in rows]
    return filter_upcoming_prediction_candidates(
        matches,
        now=now,
        window_start_min=window_start_min,
        window_end_min=window_end_min,
        archived_ids=archived_ids,
        live_ok_ids=live_ok_ids,
    )


def format_eta(start_time_utc: str) -> str:
    text = str(start_time_utc)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        kickoff = datetime.fromisoformat(text)
    except ValueError:
        return start_time_utc
    delta = kickoff - datetime.now(timezone.utc)
    minutes = int(delta.total_seconds() // 60)
    if minutes < 0:
        return f"kickoff in {-minutes}m (past)"
    if minutes < 60:
        return f"kickoff in {minutes}m"
    return f"kickoff in {minutes // 60}h{minutes % 60}m"


def run_upcoming_predictions(
    *,
    dry_run: bool,
    window_start_min: int,
    window_end_min: int,
    max_per_run: int,
    verbose: bool = True,
) -> dict[str, Any]:
    from wc_predictions import prediction_for_match

    started_at = _utc_now_iso()
    started = time.time()
    candidates = _upcoming_prediction_candidates(
        window_start_min=window_start_min,
        window_end_min=window_end_min,
    )
    selected = candidates[:max_per_run]
    skipped = candidates[max_per_run:]
    if verbose:
        print(
            f"[auto-predict] window=+{window_start_min}m..+{window_end_min}m "
            f"candidates={len(candidates)} selected={len(selected)} "
            f"skipped_over_cap={len(skipped)} dry_run={dry_run}"
        )
        for candidate in skipped:
            print(f"  [skip-cap] {candidate['matchId']} ({format_eta(candidate['startTimeUtc'])})")

    succeeded: list[str] = []
    failed: list[dict[str, str]] = []
    for candidate in selected:
        match_id = candidate["matchId"]
        eta = format_eta(candidate["startTimeUtc"])
        if dry_run:
            if verbose:
                print(f"  [dry-run] {match_id} {eta}")
            continue
        t0 = time.time()
        try:
            result = prediction_for_match(match_id)
        except Exception as exc:  # pragma: no cover - defensive
            failed.append({"matchId": match_id, "reason": repr(exc)})
            if verbose:
                print(f"  [fail]    {match_id} {eta} - {exc!r} ({time.time() - t0:.1f}s)")
            continue
        status = result.get("status", "unknown")
        primary = (result.get("primaryScore") or {}).get("label", "?")
        ai_status = result.get("aiStatus", "?")
        elapsed = time.time() - t0
        if status == "ok":
            succeeded.append(match_id)
            if verbose:
                print(f"  [ok]      {match_id} {eta} -> {primary} ai={ai_status} ({elapsed:.1f}s)")
        else:
            failed.append({"matchId": match_id, "reason": str(status)})
            if verbose:
                print(f"  [skip]    {match_id} {eta} - status={status} ai={ai_status} ({elapsed:.1f}s)")

    summary = {
        "startedAt": started_at,
        "durationSeconds": round(time.time() - started, 2),
        "candidates": len(candidates),
        "selected": len(selected),
        "skipped": len(skipped),
        "succeeded": succeeded,
        "failed": failed,
        "dryRun": dry_run,
        "windowStartMinutes": window_start_min,
        "windowEndMinutes": window_end_min,
        "maxPerRun": max_per_run,
    }
    if verbose:
        print(
            f"[auto-predict] done succeeded={len(succeeded)} failed={len(failed)} "
            f"elapsed={summary['durationSeconds']}s"
        )
    return summary


def _failed_prediction_reasons(summary: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    for item in summary.get("failed") or []:
        if isinstance(item, dict):
            reason = item.get("reason")
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            reason = item[1]
        else:
            reason = item
        if reason:
            reasons.append(str(reason))
    return reasons


def _all_prediction_failures_are_data_unavailable(summary: dict[str, Any]) -> bool:
    unavailable_reasons = {
        "data_insufficient",
        "data_unavailable",
        "provider_unavailable",
        "missing_provider_prior",
        "no_provider_prior",
    }
    reasons = _failed_prediction_reasons(summary)
    return bool(reasons) and all(reason in unavailable_reasons for reason in reasons)


def _handle_predict_upcoming(request: dict[str, Any]) -> dict[str, Any]:
    options = request["options"]
    dry_run = bool(options.get("dry_run", False))
    summary = run_upcoming_predictions(
        dry_run=dry_run,
        window_start_min=int(options.get("window_start_min", DEFAULT_WINDOW_START_MIN)),
        window_end_min=int(options.get("window_end_min", DEFAULT_WINDOW_END_MIN)),
        max_per_run=int(options.get("max_per_run", DEFAULT_MAX_PER_RUN)),
        verbose=bool(options.get("verbose", False)),
    )
    if dry_run:
        status = "dry_run"
    elif summary["selected"] == 0:
        status = "skipped"
    elif summary.get("succeeded"):
        status = "success"
    elif summary.get("failed"):
        if _all_prediction_failures_are_data_unavailable(summary):
            return {
                "status": "skipped",
                "summary": summary,
                "related": {"matchIds": []},
                "skipReason": "data_unavailable",
                "error": _error(
                    "data_unavailable",
                    "All selected upcoming predictions lacked sufficient real provider-derived inputs.",
                    retryable=False,
                ),
            }
        return {
            "status": "failed",
            "summary": summary,
            "related": {"matchIds": []},
            "error": _error(
                "prediction_failed",
                "All selected upcoming predictions failed.",
                retryable=True,
            ),
        }
    else:
        status = "skipped"
    return {
        "status": status,
        "summary": summary,
        "related": {"matchIds": summary.get("succeeded") or []},
        "skipReason": "no_candidates" if status == "skipped" else None,
    }


def _backfill_candidates(*, match_id: str | None = None) -> list[dict[str, Any]]:
    from wc_database import get_connection, initialize_database

    initialize_database()
    with get_connection() as conn:
        params: list[Any] = []
        where = [
            "(status = 'final' OR (home_score IS NOT NULL AND away_score IS NOT NULL))",
            "NOT EXISTS (SELECT 1 FROM score_prediction_archives spa WHERE spa.match_id = world_cup_matches.id)",
        ]
        if match_id:
            where.append("id = ?")
            params.append(match_id)
        rows = conn.execute(
            f"""
            SELECT id, start_time_utc, status
            FROM world_cup_matches
            WHERE {' AND '.join(where)}
            ORDER BY start_time_utc, id
            """,
            params,
        ).fetchall()
    return [{"matchId": row["id"], "startTimeUtc": row["start_time_utc"], "status": row["status"]} for row in rows]


def _provider_prior_for_match(conn: Any, match_id: str, kickoff_utc: str | None) -> dict[str, Any] | None:
    from wc_database import json_loads

    kickoff_dt = _parse_datetime_utc(kickoff_utc)
    if kickoff_utc:
        if kickoff_dt is None:
            return None
    rows = conn.execute(
        """
        SELECT probabilities, created_at, source_record_id
        FROM bookmaker_market_priors
        WHERE match_id = ?
          AND market_type = 'three_way_result'
        ORDER BY created_at DESC
        """,
        (match_id,),
    ).fetchall()
    row = None
    row_created_at = None
    for candidate in rows:
        created_at = _parse_datetime_utc(candidate["created_at"])
        if created_at is None:
            continue
        if kickoff_dt is not None and created_at > kickoff_dt:
            continue
        if row is None or created_at > row_created_at:
            row = candidate
            row_created_at = created_at
    if not row:
        return None
    source_row = conn.execute(
        "SELECT * FROM source_records WHERE id = ?",
        (row["source_record_id"],),
    ).fetchone() if row["source_record_id"] else None
    return {
        "status": "available",
        "marketType": "three_way_result",
        "probabilities": json_loads(row["probabilities"], {}),
        "source": {
            "fetchedAt": row["created_at"],
            "source": source_row["source"] if source_row else "bookmaker_prior",
            "retrievalMethod": source_row["retrieval_method"] if source_row else "provider_backed_local_state",
        },
    }


def _provider_backfill_one(match_id: str) -> dict[str, Any]:
    from wc_database import get_connection, get_match, initialize_database, transaction
    from wc_predictions import build_model_inputs, calculate_prediction, persist_model_inputs, persist_prediction_result

    initialize_database()
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM score_prediction_archives WHERE match_id = ? LIMIT 1",
            (match_id,),
        ).fetchone()
        if existing:
            return {"status": "skipped", "matchId": match_id, "reason": "already_archived", "archiveId": existing["id"]}
        match = get_match(conn, match_id)
        if not match:
            return {"status": "data_unavailable", "matchId": match_id, "reason": "match_not_found"}
        prior = _provider_prior_for_match(conn, match_id, match.get("startTime"))
        if not prior:
            return {"status": "data_unavailable", "matchId": match_id, "reason": "missing_provider_prior"}
        inputs = build_model_inputs(match, prior, conn=conn)
        inputs["generatedAt"] = prior["source"].get("fetchedAt") or inputs.get("generatedAt")
        with transaction(conn):
            input_id = persist_model_inputs(conn, match_id, inputs)
        result = calculate_prediction(inputs, conn=conn)
        if result.get("status") != "ok":
            return {"status": "data_unavailable", "matchId": match_id, "reason": result.get("status", "prediction_not_ok")}
        with transaction(conn):
            result_id = persist_prediction_result(conn, match_id, input_id, result)
            archive = conn.execute(
                "SELECT id FROM score_prediction_archives WHERE prediction_result_id = ? LIMIT 1",
                (result_id,),
            ).fetchone()
        return {
            "status": "backfilled",
            "matchId": match_id,
            "predictionResultId": result_id,
            "archiveId": archive["id"] if archive else None,
        }


def _handle_predict_backfill(request: dict[str, Any]) -> dict[str, Any]:
    options = request["options"]
    dry_run = bool(options.get("dry_run", False))
    candidates = _backfill_candidates(match_id=options.get("match_id"))
    selected_ids = [candidate["matchId"] for candidate in candidates]
    if dry_run:
        return {
            "status": "dry_run",
            "summary": {
                "candidates": len(candidates),
                "backfilled": [],
                "unavailable": [],
                "skipped": [],
                "selected": selected_ids,
                "dryRun": True,
            },
            "related": {"matchIds": selected_ids},
        }
    backfilled: list[str] = []
    unavailable: list[str] = []
    skipped: list[str] = []
    archive_ids: list[str] = []
    prediction_ids: list[str] = []
    for candidate in candidates:
        result = _provider_backfill_one(candidate["matchId"])
        status = result.get("status")
        if status == "backfilled":
            backfilled.append(result["matchId"])
            if result.get("archiveId"):
                archive_ids.append(result["archiveId"])
            if result.get("predictionResultId"):
                prediction_ids.append(result["predictionResultId"])
        elif status == "skipped":
            skipped.append(result["matchId"])
        else:
            unavailable.append(result.get("matchId") or candidate["matchId"])
    summary = {
        "candidates": len(candidates),
        "backfilled": backfilled,
        "unavailable": unavailable,
        "skipped": skipped,
        "dryRun": False,
    }
    related = {
        "matchIds": backfilled,
        "archiveIds": archive_ids,
        "predictionResultIds": prediction_ids,
    }
    if backfilled:
        return {"status": "success", "summary": summary, "related": related}
    if unavailable:
        return {
            "status": "skipped",
            "summary": summary,
            "related": related,
            "skipReason": "data_unavailable",
            "error": _error("data_unavailable", "No missing archive has sufficient real provider-derived inputs.", retryable=False),
        }
    return {
        "status": "skipped",
        "summary": summary,
        "related": related,
        "skipReason": "no_candidates",
    }


def _handle_sync(scope: str) -> TaskHandler:
    def handler(request: dict[str, Any]) -> dict[str, Any]:
        from wc_sync import sync_world_cup_scope

        options = request["options"]
        downstream = sync_world_cup_scope(
            scope,
            force=bool(options.get("force", False)),
            timezone_name=str(options.get("timezone_name") or "Asia/Shanghai"),
        )
        related = {}
        if downstream.get("syncRunId"):
            related["syncRunId"] = downstream.get("syncRunId")
        summary = {"scope": downstream.get("scope") or scope}
        if isinstance(downstream.get("result"), dict):
            summary.update({
                key: downstream["result"].get(key)
                for key in ("seen", "inserted", "updated", "unchanged", "requestCount")
                if key in downstream["result"]
            })
        if downstream.get("alreadyRunning"):
            return {
                "status": "running",
                "summary": summary,
                "related": related,
                "skipReason": "already_running",
                "error": _error("already_running", "A sync for this scope is already running.", retryable=True),
                "raw": downstream,
            }
        if downstream.get("status") == "failed":
            error = downstream.get("error") or {}
            return {
                "status": "failed",
                "summary": summary,
                "related": related,
                "error": _error(
                    error.get("code") or "provider_error",
                    error.get("message") or "World Cup sync failed.",
                    retryable=error.get("retryable", True),
                ),
                "raw": downstream,
            }
        return {
            "status": "success",
            "summary": summary,
            "related": related,
            "raw": downstream,
        }

    return handler


def _handle_record_schedule_response(request: dict[str, Any]) -> dict[str, Any]:
    from wc_sync import record_schedule_response

    payload = request.get("payload")
    result = record_schedule_response(payload or {})
    if result is None:
        return {"status": "skipped", "summary": {"seen": 0}, "skipReason": "no_world_cup_events"}
    return {
        "status": "success",
        "summary": {
            key: result.get(key)
            for key in ("seen", "inserted", "updated", "unchanged")
            if key in result
        },
        "raw": result,
    }


def _handle_refresh_polymarket_events(request: dict[str, Any]) -> dict[str, Any]:
    from wc_sync import maybe_refresh_polymarket_events_async

    options = request["options"]
    result = maybe_refresh_polymarket_events_async(
        ttl_seconds=int(options.get("ttl_seconds", 60 * 60)),
        force=bool(options.get("force", False)),
    )
    status = "skipped" if result.get("status") == "skipped" else "success"
    return {
        "status": status,
        "summary": dict(result),
        "skipReason": result.get("reason") if status == "skipped" else None,
        "raw": result,
    }


def _build_registry() -> dict[str, dict[str, Any]]:
    sync_options = [_option("force", "boolean", False), _option("timezone_name", "string", "Asia/Shanghai")]
    registry: dict[str, dict[str, Any]] = {}
    try:
        from wc_sync import ALLOWED_SCOPES
    except Exception:  # pragma: no cover - import should be stable
        ALLOWED_SCOPES = set()
    for scope in sorted(ALLOWED_SCOPES):
        key = f"sync:{scope}"
        registry[key] = _task(
            key,
            title=f"Sync {scope.replace('_', ' ').title()}",
            category="sync",
            description=f"Run the existing World Cup sync scope `{scope}` using real provider behavior.",
            provider_access=True,
            supports_dry_run=False,
            accepted_options=sync_options,
            safety_notes=["Delegates to existing sync code.", "Provider errors stay visible."],
            handler=_handle_sync(scope),
        )
    registry["request:record_schedule_response"] = _task(
        "request:record_schedule_response",
        title="Persist Schedule Response",
        category="request",
        description="Persist an already fetched World Cup schedule response without refetching providers.",
        provider_access=False,
        supports_dry_run=False,
        accepted_options=[],
        safety_notes=["Uses the request payload only.", "No sample data fallback."],
        handler=_handle_record_schedule_response,
    )
    registry["request:refresh_polymarket_events"] = _task(
        "request:refresh_polymarket_events",
        title="Refresh Polymarket Events",
        category="request",
        description="Run the existing freshness-gated Polymarket event refresh helper.",
        provider_access=True,
        supports_dry_run=False,
        accepted_options=[_option("force", "boolean", False), _option("ttl_seconds", "integer", 3600)],
        safety_notes=["Delegates to existing public event refresh helper."],
        handler=_handle_refresh_polymarket_events,
    )
    registry["predict:upcoming"] = _task(
        "predict:upcoming",
        title="Generate Upcoming Predictions",
        category="predict",
        description="Generate score predictions for eligible upcoming World Cup matches.",
        provider_access=False,
        supports_dry_run=True,
        accepted_options=[
            _option("dry_run", "boolean", False),
            _option("window_start_min", "integer", DEFAULT_WINDOW_START_MIN),
            _option("window_end_min", "integer", DEFAULT_WINDOW_END_MIN),
            _option("max_per_run", "integer", DEFAULT_MAX_PER_RUN),
            _option("db", "string"),
            _option("verbose", "boolean", False),
        ],
        safety_notes=["Delegates to the existing prediction pipeline.", "Does not change prediction math."],
        handler=_handle_predict_upcoming,
    )
    registry["predict:backfill"] = _task(
        "predict:backfill",
        title="Backfill Provider-Backed Prediction Archives",
        category="backfill",
        description="Fill missing World Cup prediction archives only when real historical provider-derived inputs exist.",
        provider_access=False,
        supports_dry_run=True,
        accepted_options=[
            _option("dry_run", "boolean", False),
            _option("match_id", "string"),
            _option("db", "string"),
        ],
        safety_notes=["Provider-backed local state only.", "No generated substitute archives."],
        handler=_handle_predict_backfill,
    )
    return registry


REGISTRY = _build_registry()


def _print_json(payload: Any) -> None:
    print(json.dumps(_redact(payload), ensure_ascii=False, sort_keys=True))


def _print_human_result(result: dict[str, Any]) -> None:
    print(f"{result['taskKey']}: {result['status']}")
    if result.get("summary"):
        print(f"summary: {json.dumps(result['summary'], ensure_ascii=False, sort_keys=True)}")
    if result.get("skipReason"):
        print(f"skipReason: {result['skipReason']}")
    if result.get("error"):
        print(f"error: {result['error']['code']} - {result['error']['message']}")
        if result["error"].get("nextAction"):
            print(f"nextAction: {result['error']['nextAction']}")


def _cli_options(args: argparse.Namespace) -> dict[str, Any]:
    options: dict[str, Any] = {}
    for name in ("force", "timezone_name", "dry_run", "window_start_min", "window_end_min", "max_per_run", "match_id", "db"):
        if not hasattr(args, name):
            continue
        value = getattr(args, name)
        if value is None:
            continue
        if isinstance(value, bool) and value is False:
            continue
        options[name] = value
    return options


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run lightweight SportsBoard World Cup data tasks.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List registered World Cup data tasks.")
    list_parser.add_argument("--json", action="store_true", dest="as_json")

    describe_parser = subparsers.add_parser("describe", help="Describe one registered task.")
    describe_parser.add_argument("task_key")
    describe_parser.add_argument("--json", action="store_true", dest="as_json")

    run_parser = subparsers.add_parser("run", help="Run one registered task.")
    run_parser.add_argument("task_key")
    run_parser.add_argument("--json", action="store_true", dest="as_json")
    run_parser.add_argument("--force", action="store_true")
    run_parser.add_argument("--timezone-name")
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--window-start-min", type=int)
    run_parser.add_argument("--window-end-min", type=int)
    run_parser.add_argument("--max-per-run", type=int)
    run_parser.add_argument("--match-id")
    run_parser.add_argument("--db")

    args = parser.parse_args(argv)
    if args.command == "list":
        tasks = list_tasks()
        if args.as_json:
            _print_json({"tasks": tasks})
        else:
            for task in tasks:
                print(f"{task['key']}\t{task['title']}")
        return 0
    if args.command == "describe":
        try:
            task = describe_task(args.task_key)
        except KeyError:
            result = run_task(args.task_key, trigger="cli")
            if args.as_json:
                _print_json(result)
            else:
                _print_human_result(result)
            return 2
        if args.as_json:
            _print_json({"task": task})
        else:
            print(f"{task['key']}: {task['description']}")
            print(f"options: {', '.join(option['name'] for option in task['acceptedOptions']) or '(none)'}")
        return 0
    if args.command == "run":
        result = run_task(args.task_key, trigger="cli", options=_cli_options(args))
        if args.as_json:
            _print_json(result)
        else:
            _print_human_result(result)
        if result["status"] == "failed":
            return 1
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
