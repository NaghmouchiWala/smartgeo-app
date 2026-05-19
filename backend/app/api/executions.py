from __future__ import annotations

import asyncio
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.api.deps import rate_limit_current_user
from app.services.auth import get_current_user
from app.services.apply_v0 import (
    APPLY_V0_MAX_DRY_RUN_BATCH,
    compute_apply_v0_alt_target_fingerprints_from_resolved,
    approve_apply_v0_dry_run,
    remove_apply_v0_dry_run_approval,
)
from app.services.cms_connections import get_cms_connection, get_cms_credentials
from app.services.cms_factory import build_cms_client_from_credentials
from app.services.execution_engine import ExecutionEngine
from app.services.projects import ensure_user_has_access
from app.services.serializers import isoify
from app.services.utils import validate_object_id


router = APIRouter(prefix="/projects/{project_id}/executions", tags=["executions"])


class ActionIdsRequest(BaseModel):
    action_ids: list[str] = Field(default_factory=list)


class RollbackRequest(BaseModel):
    force: bool = False


class ScheduleRequest(BaseModel):
    action_ids: list[str] = Field(default_factory=list)
    scheduled_at: datetime


async def _build_engine(*, project_id: str, current_user: dict) -> ExecutionEngine:
    connection = await asyncio.to_thread(get_cms_connection, project_id)
    credentials = await asyncio.to_thread(get_cms_credentials, project_id)
    if connection is None or connection.get("status") == "DISCONNECTED" or credentials is None:
        raise HTTPException(status_code=404, detail="CMS connection not found")

    cms_type = str(connection.get("cms_type") or "wordpress")
    client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
    return ExecutionEngine(
        project_id=project_id,
        user_id=current_user["id"],
        cms_client=client,
        cms_type=cms_type,
        cms_connection=connection,
    )


async def _close_engine(engine: ExecutionEngine | None) -> None:
    if engine is not None:
        await engine.aclose()


def _build_engine_readonly(*, project_id: str, current_user: dict) -> ExecutionEngine:
    connection = get_cms_connection(project_id)
    cms_type = str((connection or {}).get("cms_type") or "wordpress")
    return ExecutionEngine(
        project_id=project_id,
        user_id=current_user["id"],
        cms_client=None,
        cms_type=cms_type,
        cms_connection=connection,
    )


def _validate_action_ids(action_ids: list[str]) -> None:
    if not action_ids or len(action_ids) > 50:
        raise HTTPException(status_code=400, detail="action_ids must contain 1..50 IDs")
    for action_id in action_ids:
        try:
            validate_object_id(action_id, "action_id")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def _validate_apply_v0_action_ids(action_ids: list[str]) -> None:
    if not action_ids or len(action_ids) > APPLY_V0_MAX_DRY_RUN_BATCH:
        raise HTTPException(status_code=400, detail=f"action_ids must contain 1..{APPLY_V0_MAX_DRY_RUN_BATCH} IDs")
    for action_id in action_ids:
        try:
            validate_object_id(action_id, "action_id")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/dry-run")
async def dry_run_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        payload = await engine.dry_run(body.action_ids)
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.post("/apply-v0/approve-dry-run")
async def approve_apply_v0_dry_run_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_apply_v0_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        target_fingerprints_by_action: dict[str, list[dict]] = {}
        for action_id in body.action_ids:
            action = engine.fetch_action_for_project(action_id)
            if not action or str(action.get("type") or "") != "ADD_ALT_TEXT":
                continue
            resolved_targets, _warnings = await engine.resolve_alt_text_targets_for_preview(action)
            target_fingerprints_by_action[action_id] = compute_apply_v0_alt_target_fingerprints_from_resolved(resolved_targets)
        payload = await asyncio.to_thread(
            approve_apply_v0_dry_run,
            project_id=project_id,
            action_ids=body.action_ids,
            user_id=current_user["id"],
            target_fingerprints_by_action=target_fingerprints_by_action,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await _close_engine(engine)
    return isoify(payload)


@router.post("/apply-v0/remove-dry-run-approval")
async def remove_apply_v0_dry_run_approval_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_apply_v0_action_ids(body.action_ids)
    try:
        payload = await asyncio.to_thread(
            remove_apply_v0_dry_run_approval,
            project_id=project_id,
            action_ids=body.action_ids,
            user_id=current_user["id"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return isoify(payload)


@router.post("/apply-v0/dry-run")
async def dry_run_apply_v0_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_apply_v0_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        try:
            payload = await engine.dry_run_apply_v0(body.action_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.post("/apply-v0/apply")
async def apply_apply_v0_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_apply_v0_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        await asyncio.to_thread(ExecutionEngine.cleanup_zombie_executions)
        try:
            payload = await engine.execute_apply_v0(body.action_ids)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.post("/apply")
async def apply_actions(
    project_id: str,
    body: ActionIdsRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        await asyncio.to_thread(ExecutionEngine.cleanup_zombie_executions)
        payload = await engine.execute(body.action_ids)
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.post("/schedule")
async def schedule_actions(
    project_id: str,
    body: ScheduleRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    _validate_action_ids(body.action_ids)
    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        try:
            payload = await engine.schedule(body.action_ids, body.scheduled_at)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.get("/impact-estimate")
async def get_impact_estimate(
    project_id: str,
    action_ids: str = Query(..., description="Comma-separated list of action IDs"),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    ids = [value.strip() for value in action_ids.split(",") if value.strip()]
    _validate_action_ids(ids)
    engine = _build_engine_readonly(project_id=project_id, current_user=current_user)
    payload = await engine.estimate_impact(ids)
    return isoify(payload)


@router.post("/{execution_id}/rollback")
async def rollback_execution(
    project_id: str,
    execution_id: str,
    body: RollbackRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    try:
        validate_object_id(execution_id, "execution_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    engine: ExecutionEngine | None = None
    try:
        engine = await _build_engine(project_id=project_id, current_user=current_user)
        try:
            payload = await engine.rollback(execution_id, force=body.force)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return isoify(payload)
    finally:
        await _close_engine(engine)


@router.delete("/{execution_id}/schedule")
async def cancel_scheduled_execution(
    project_id: str,
    execution_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    try:
        validate_object_id(execution_id, "execution_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    engine = _build_engine_readonly(project_id=project_id, current_user=current_user)
    try:
        payload = engine.cancel_scheduled(execution_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return isoify(payload)


@router.get("/timeline/{page_id}")
def timeline_by_page(
    project_id: str,
    page_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    try:
        validate_object_id(page_id, "page_id")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    engine = _build_engine_readonly(project_id=project_id, current_user=current_user)
    payload = engine.get_timeline(page_id=page_id, limit=limit, offset=offset, status=status)
    return isoify(payload)


@router.get("")
def list_project_executions(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    page_id: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    if page_id is not None:
        try:
            validate_object_id(page_id, "page_id")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    engine = _build_engine_readonly(project_id=project_id, current_user=current_user)
    payload = engine.list_executions(limit=limit, offset=offset, status=status, page_id=page_id)
    return isoify(payload)
