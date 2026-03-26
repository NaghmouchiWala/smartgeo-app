# backend/app/services/schedule_runner.py
"""
Background runner that picks up SCHEDULED executions and applies them via CMS.

Follows the same asyncio-task pattern as crawl_worker.py:
  - start_schedule_runner() -> creates an asyncio Task
  - stop_schedule_runner() -> gracefully stops it
  - _runner_loop() -> polls every POLL_SECONDS
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

from app.services.actions import STATUS_APPROVED
from app.services.cms_connections import get_cms_connection, get_cms_credentials
from app.services.cms_factory import build_cms_client_from_credentials
from app.services.execution_engine import (
    COLLECTION_EXECUTIONS,
    ExecutionEngine,
    STATUS_APPLIED,
    STATUS_APPLY_FAILED,
    _extract_current_field_value,
    _extract_proposed_value,
    _extract_resource_updated_at,
)
from app.services.mongo import get_db
from app.services.utils import get_logger, utc_now, validate_object_id

logger = get_logger(__name__)

POLL_SECONDS = int(os.getenv("SCHEDULE_RUNNER_POLL_SECONDS", "30"))
BATCH_SIZE = int(os.getenv("SCHEDULE_RUNNER_BATCH_SIZE", "10"))

_runner_task: asyncio.Task | None = None
_runner_stop_event: asyncio.Event | None = None


def _runner_enabled() -> bool:
    return os.getenv("SCHEDULE_RUNNER_ENABLED", "1").lower() not in {"0", "false", "no", "off"}


async def start_schedule_runner() -> None:
    global _runner_task, _runner_stop_event
    if not _runner_enabled():
        logger.info("Schedule runner disabled by SCHEDULE_RUNNER_ENABLED")
        return
    if _runner_task and not _runner_task.done():
        return
    _runner_stop_event = asyncio.Event()
    _runner_task = asyncio.create_task(_runner_loop(_runner_stop_event))
    logger.info("Schedule runner started (poll=%ds, batch=%d)", POLL_SECONDS, BATCH_SIZE)


async def stop_schedule_runner() -> None:
    global _runner_task, _runner_stop_event
    if _runner_stop_event is not None:
        _runner_stop_event.set()
    if _runner_task is not None:
        await _runner_task
    _runner_task = None
    _runner_stop_event = None
    logger.info("Schedule runner stopped")


async def _runner_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            processed = await _process_due_batch()
            if processed > 0:
                logger.info("Schedule runner applied %d execution(s)", processed)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Schedule runner tick failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_SECONDS)
            break
        except asyncio.TimeoutError:
            pass


async def _process_due_batch() -> int:
    due = ExecutionEngine.pick_due_scheduled(limit=BATCH_SIZE)
    if not due:
        return 0

    applied = 0
    failed = 0
    for execution in due:
        try:
            await _apply_single_scheduled(execution)
            applied += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            _mark_failed(execution, str(exc))
            logger.warning("Scheduled execution %s failed: %s", execution.get("id"), exc)
        await asyncio.sleep(1)
    if failed:
        logger.info("Schedule runner: %d failed execution(s)", failed)
    return applied


async def _apply_single_scheduled(execution: dict[str, Any]) -> None:
    db = get_db()
    project_id = str(execution.get("project_id") or "")
    action_id = str(execution.get("action_id") or "")
    execution_id = str(execution.get("id") or "")

    connection = get_cms_connection(project_id, db=db)
    credentials = get_cms_credentials(project_id, db=db)
    if connection is None or credentials is None or connection.get("status") == "DISCONNECTED":
        raise RuntimeError(f"CMS connection unavailable for project {project_id}")

    cms_type = str(connection.get("cms_type") or "wordpress")
    client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
    user_id = str(execution.get("user_id") or "")
    engine = ExecutionEngine(
        project_id=project_id,
        user_id=user_id,
        cms_client=client,
        cms_type=cms_type,
        db=db,
    )

    try:
        field = str(execution.get("field") or "")
        resource_type = str(execution.get("cms_resource_type") or "page")
        resource_id = str(execution.get("cms_resource_id") or "")

        if not field or not resource_id:
            raise RuntimeError("Execution missing field or cms_resource_id")

        action = engine._fetch_action_for_project(action_id) if action_id else None
        if action is None:
            raise RuntimeError(f"Action {action_id} not found for project {project_id}")
        if action.get("status") != STATUS_APPROVED:
            raise RuntimeError(f"Action {action_id} is not APPROVED")

        proposed_value = _extract_proposed_value(action)

        resource_before = await client.get_resource(resource_type, resource_id)
        current_value = _extract_current_field_value(resource_before, field)
        before_remote = _extract_resource_updated_at(resource_before)

        warning: str | None = None
        if field == "meta_description":
            resource_after, warning = await engine._update_meta_description(
                resource_type=resource_type,
                resource_id=resource_id,
                proposed_value=proposed_value,
            )
        else:
            await client.update_resource(resource_type, resource_id, {field: proposed_value})
            resource_after = await client.get_resource(resource_type, resource_id)

        after_value = _extract_current_field_value(resource_after, field)
        after_remote = _extract_resource_updated_at(resource_after)

        oid = validate_object_id(execution_id, "execution_id")
        now = utc_now()
        db[COLLECTION_EXECUTIONS].update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": STATUS_APPLIED,
                    "before_snapshot": {"value": current_value, "remote_updated_at": before_remote, "etag": None},
                    "after_snapshot": {"value": after_value, "remote_updated_at": after_remote},
                    "applied_at": now,
                    "updated_at": now,
                    "rollback_safe": True,
                    "error_detail": warning,
                }
            },
        )

        if action_id:
            action_oid = validate_object_id(action_id, "action_id")
            db["actions"].update_one(
                {"_id": action_oid, "project_id": project_id, "status": STATUS_APPROVED},
                {
                    "$set": {
                        "status": "APPLIED",
                        "applied_at": now,
                        "updated_at": now,
                    },
                },
            )

        logger.info("Scheduled execution %s applied for action %s", execution_id, action_id)
    finally:
        await engine.aclose()


def _mark_failed(execution: dict[str, Any], error: str) -> None:
    db = get_db()
    oid = validate_object_id(str(execution.get("id") or ""), "execution_id")
    db["action_executions"].update_one(
        {"_id": oid},
        {
            "$set": {
                "status": STATUS_APPLY_FAILED,
                "error_detail": error[:500],
                "updated_at": utc_now(),
            }
        },
    )
