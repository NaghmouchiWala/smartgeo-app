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
from app.services.action_quality import mark_action_needs_reaudit
from app.services.audit_engine import ENGINE_VERSION
from app.services.auth import get_user_by_id
from app.services.cms_connections import get_cms_connection, get_cms_credentials
from app.services.cms_factory import build_cms_client_from_credentials
from app.services.execution_engine import (
    COLLECTION_EXECUTIONS,
    ExecutionEngine,
    STATUS_APPLIED,
    STATUS_APPLY_FAILED,
    _extract_current_field_value,
    _extract_faq_payload,
    _extract_proposed_value,
    _extract_resource_updated_at,
)
from app.services.cms_write_policy import MANUAL_REVIEW, resolve_action_write_policy
from app.services.crawl_jobs import schedule_post_apply_recrawl
from app.services.measurement_worker import create_measurement_job
from app.services.mongo import get_db
from app.services.utils import get_logger, utc_now, validate_object_id
from app.services.worker_heartbeat import mark_worker_heartbeat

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
        mark_worker_heartbeat("schedule", status="disabled", details={"reason": "SCHEDULE_RUNNER_ENABLED"})
        logger.info("Schedule runner disabled by SCHEDULE_RUNNER_ENABLED")
        return
    if _runner_task and not _runner_task.done():
        return
    _runner_stop_event = asyncio.Event()
    _runner_task = asyncio.create_task(_runner_loop(_runner_stop_event))
    mark_worker_heartbeat("schedule", status="running", details={"poll_seconds": POLL_SECONDS})
    logger.info("Schedule runner started (poll=%ds, batch=%d)", POLL_SECONDS, BATCH_SIZE)


async def stop_schedule_runner() -> None:
    global _runner_task, _runner_stop_event
    if _runner_stop_event is not None:
        _runner_stop_event.set()
    if _runner_task is not None:
        await _runner_task
    _runner_task = None
    _runner_stop_event = None
    mark_worker_heartbeat("schedule", status="stopped")
    logger.info("Schedule runner stopped")


async def _runner_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            mark_worker_heartbeat("schedule", status="running", details={"poll_seconds": POLL_SECONDS})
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
    engine: ExecutionEngine | None = None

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
        cms_connection=connection,
        db=db,
    )

    remote_apply_succeeded = False
    try:
        field = str(execution.get("field") or "")
        resource_type = str(execution.get("cms_resource_type") or "page")
        resource_id = str(execution.get("cms_resource_id") or "")

        if not field or not resource_id:
            raise RuntimeError("Execution missing field or cms_resource_id")

        action = engine.fetch_action_for_project(action_id) if action_id else None
        if action is None:
            raise RuntimeError(f"Action {action_id} not found for project {project_id}")
        if action.get("status") != STATUS_APPROVED:
            raise RuntimeError(f"Action {action_id} is not APPROVED")
        if bool(action.get("needs_reaudit")) or mark_action_needs_reaudit(action, current_engine_version=ENGINE_VERSION):
            raise RuntimeError(f"Action {action_id} requires re-audit before execution")

        proposed_value = _extract_proposed_value(action)
        policy = resolve_action_write_policy(
            action=action,
            cms_type=cms_type,
            resource_type=resource_type,
            cms_connection=connection,
            cms_client=client,
        )
        if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
            raise RuntimeError(str(policy.get("warning") or "Scheduled action now requires manual review"))

        warning: str | None = None
        if field == "faq_schema":
            support_error = engine.faq_companion_support_error()
            if support_error:
                raise RuntimeError(support_error)
            scheduled_payload = execution.get("scheduled_payload")
            faq_payload = _extract_faq_payload({"payload": scheduled_payload}) if isinstance(scheduled_payload, dict) else None
            if faq_payload is None:
                faq_payload = _extract_faq_payload(action)
            if faq_payload is None:
                raise RuntimeError("FAQ schema payload is invalid or incomplete")
            current_faq_state = await client.get_companion_faq(resource_type, resource_id)
            before_snapshot = {
                "enabled": bool(current_faq_state.get("enabled")),
                "faq_candidates": list(current_faq_state.get("faq_candidates") or []),
                "jsonld": current_faq_state.get("jsonld"),
                "summary": str(current_faq_state.get("summary") or ""),
                "remote_updated_at": current_faq_state.get("updated_at"),
            }
            updated_faq_state = await client.upsert_companion_faq(
                resource_type,
                resource_id,
                {
                    "enabled": True,
                    "summary": str(faq_payload["summary"] or ""),
                    "faq_candidates": list(faq_payload["faq_candidates"] or []),
                    "jsonld": faq_payload["jsonld"] or {},
                    "source": {
                        "action_id": action_id,
                        "project_id": project_id,
                        "applied_by": user_id,
                        "scheduled_execution_id": execution_id,
                    },
                },
            )
            remote_apply_succeeded = True
            after_snapshot = {
                "enabled": bool(updated_faq_state.get("enabled")),
                "faq_candidates": list(updated_faq_state.get("faq_candidates") or []),
                "jsonld": updated_faq_state.get("jsonld"),
                "summary": str(updated_faq_state.get("summary") or ""),
                "remote_updated_at": updated_faq_state.get("updated_at"),
            }
        elif str(policy.get("write_target") or "").startswith("companion_seo"):
            current_value, before_remote = await engine.read_companion_seo_value(
                write_target=str(policy.get("write_target") or ""),
                resource_type=resource_type,
                resource_id=resource_id,
            )
            after_value, after_remote = await engine.apply_companion_seo_value(
                write_target=str(policy.get("write_target") or ""),
                resource_type=resource_type,
                resource_id=resource_id,
                value=proposed_value,
            )
            remote_apply_succeeded = True
            before_snapshot = {"value": current_value, "remote_updated_at": before_remote, "etag": None}
            after_snapshot = {"value": after_value, "remote_updated_at": after_remote}
        elif field == "meta_description":
            resource_before = await client.get_resource(resource_type, resource_id)
            current_value = _extract_current_field_value(resource_before, field)
            before_remote = _extract_resource_updated_at(resource_before)
            resource_after, warning = await engine.update_meta_description(
                resource_type=resource_type,
                resource_id=resource_id,
                proposed_value=proposed_value,
            )
            remote_apply_succeeded = True
        else:
            resource_before = await client.get_resource(resource_type, resource_id)
            current_value = _extract_current_field_value(resource_before, field)
            before_remote = _extract_resource_updated_at(resource_before)
            await client.update_resource(resource_type, resource_id, {field: proposed_value})
            remote_apply_succeeded = True
            resource_after = await client.get_resource(resource_type, resource_id)

        if field != "faq_schema" and not str(policy.get("write_target") or "").startswith("companion_seo"):
            after_value = _extract_current_field_value(resource_after, field)
            after_remote = _extract_resource_updated_at(resource_after)
            before_snapshot = {"value": current_value, "remote_updated_at": before_remote, "etag": None}
            after_snapshot = {"value": after_value, "remote_updated_at": after_remote}

        oid = validate_object_id(execution_id, "execution_id")
        now = utc_now()
        db[COLLECTION_EXECUTIONS].update_one(
            {"_id": oid},
            {
                "$set": {
                    "status": STATUS_APPLIED,
                    "before_snapshot": before_snapshot,
                    "after_snapshot": after_snapshot,
                    "applied_at": now,
                    "updated_at": now,
                    "rollback_safe": True,
                    "warning_detail": warning,
                    "error_detail": None,
                    "reconcile_needed": False,
                    "write_mode": policy.get("mode"),
                    "write_target": policy.get("write_target"),
                    "write_provider": policy.get("provider"),
                    "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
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

        try:
            user = get_user_by_id(user_id, db=db) or {}
            schedule_post_apply_recrawl(
                project_id=project_id,
                created_by_user_id=user_id,
                page_url=str(action.get("url") or execution.get("url") or ""),
                base_url=str(action.get("url") or execution.get("url") or ""),
                applied_at=now,
                plan=str(user.get("plan") or "free"),
                db=db,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Scheduled execution %s recrawl scheduling failed: %s", execution_id, exc)

        try:
            applied_execution = db[COLLECTION_EXECUTIONS].find_one({"_id": oid})
            if applied_execution:
                create_measurement_job(
                    project_id=project_id,
                    action=action,
                    execution=applied_execution,
                    db=db,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Scheduled execution %s measurement job creation failed: %s", execution_id, exc)

        logger.info("Scheduled execution %s applied for action %s", execution_id, action_id)
    except Exception as exc:
        # If the CMS write succeeded but the MongoDB update failed,
        # mark as reconcile-needed so the state can be recovered.
        if remote_apply_succeeded:
            error_text = f"Remote apply succeeded but local update failed: {exc}"
            try:
                oid = validate_object_id(execution_id, "execution_id")
                db[COLLECTION_EXECUTIONS].update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_APPLY_FAILED,
                            "error_detail": error_text[:500],
                            "reconcile_needed": True,
                            "updated_at": utc_now(),
                        }
                    },
                )
            except Exception:
                pass
            logger.error("Scheduled execution %s needs reconciliation: %s", execution_id, exc)
        raise
    finally:
        if engine is not None:
            await engine.aclose()


def _mark_failed(execution: dict[str, Any], error: str) -> None:
    db = get_db()
    oid = validate_object_id(str(execution.get("id") or ""), "execution_id")
    existing = db[COLLECTION_EXECUTIONS].find_one({"_id": oid}, {"reconcile_needed": 1, "status": 1})
    if bool((existing or {}).get("reconcile_needed")):
        db[COLLECTION_EXECUTIONS].update_one(
            {"_id": oid},
            {"$set": {"status": STATUS_APPLY_FAILED, "updated_at": utc_now()}},
        )
        return
    db[COLLECTION_EXECUTIONS].update_one(
        {"_id": oid},
        {
            "$set": {
                "status": STATUS_APPLY_FAILED,
                "error_detail": error[:500],
                "updated_at": utc_now(),
            }
        },
    )
