"""
Actions API endpoints.

All endpoints are JWT-protected and require project_id for multi-tenant isolation.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.actions import (
    SCAN_SCOPE_ALL_CURRENT,
    SCAN_SCOPE_LATEST_COMPLETED,
    list_actions,
    build_prioritized_actions_payload,
    get_action,
    enrich_actions_with_write_policy,
    approve_action,
    reject_action,
    reopen_action,
    batch_approve_actions,
    batch_reject_actions,
    count_actions,
    count_actions_by_status,
    count_actions_by_type,
    STATUS_PROPOSED,
    STATUS_APPROVED,
    STATUS_REJECTED,
    STATUS_APPLIED,
)
from app.services.recommendation_readiness import READINESS_FILTERS, READINESS_ALL
from app.services.serializers import isoify
from app.services.auth import get_current_user
from app.services.projects import ensure_user_has_access
from app.api.deps import rate_limit_current_user


router = APIRouter(prefix="/actions", tags=["actions"])

_ALLOWED_STATUSES = {STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED}
_ALLOWED_STATUS_QUERY = _ALLOWED_STATUSES | {"ALL"}
_ALLOWED_SORT_FIELDS = {"priority_score", "business_value_score", "updated_at", "clicks"}
_ALLOWED_SORT_DIRS = {"asc", "desc"}
_ALLOWED_SCAN_SCOPES = {SCAN_SCOPE_LATEST_COMPLETED, SCAN_SCOPE_ALL_CURRENT}

def _ensure_action_access(action_id: str, current_user: dict) -> dict:
    try:
        doc = get_action(action_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid action id") from exc

    if doc is None:
        raise HTTPException(status_code=404, detail="Action not found")

    project_id = doc.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Action has no project association")
    ensure_user_has_access(current_user["id"], project_id)
    return doc


@router.get("/counts")
def get_action_counts(
    project_id: str = Query(..., min_length=1),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Fast status counts + type breakdown for a project (no full fetch)."""
    ensure_user_has_access(current_user["id"], project_id)
    return {
        "project_id": project_id,
        "by_status": count_actions_by_status(project_id),
        "by_type": count_actions_by_type(project_id, status=STATUS_PROPOSED),
    }


@router.get("/prioritized")
def list_prioritized_actions(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    status: str | None = Query(default=None, description="Filter by status (default: PROPOSED, use ALL for all statuses)"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
    search: str | None = Query(default=None, max_length=200),
    action_type: str | None = Query(default=None, max_length=120),
    business_outcome: str | None = Query(default=None, max_length=80),
    sort_by: str = Query(default="priority_score"),
    sort_dir: str = Query(default="desc"),
    scan_scope: str = Query(default=SCAN_SCOPE_ALL_CURRENT),
    readiness: str = Query(default=READINESS_ALL),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """
    List actions sorted by priority score (highest first).
    
    Requires JWT auth and project access.
    
    Priority is computed from:
    - GSC metrics (clicks, impressions, position)
    - Action severity (HIGH/MEDIUM/LOW)
    - Ease of fix (EASY/MEDIUM/HARD)
    
    Actions without GSC data get a lower priority but aren't excluded.
    """
    # Verify user has access to this project
    ensure_user_has_access(current_user["id"], project_id)
    
    if status and status not in _ALLOWED_STATUS_QUERY:
        raise HTTPException(status_code=422, detail="Invalid status")
    if sort_by not in _ALLOWED_SORT_FIELDS:
        raise HTTPException(status_code=422, detail="Invalid sort_by")
    if sort_dir not in _ALLOWED_SORT_DIRS:
        raise HTTPException(status_code=422, detail="Invalid sort_dir")
    if scan_scope not in _ALLOWED_SCAN_SCOPES:
        raise HTTPException(status_code=422, detail="Invalid scan_scope")
    if str(readiness or "").strip().upper() not in READINESS_FILTERS:
        raise HTTPException(status_code=422, detail="Invalid readiness")
    payload = build_prioritized_actions_payload(
        project_id=project_id,
        status=status,
        limit=limit,
        offset=offset,
        search=search,
        action_type=action_type,
        business_outcome=business_outcome,
        sort_by=sort_by,
        sort_dir=sort_dir,
        scan_scope=scan_scope,
        readiness=readiness,
    )
    return isoify(payload)


@router.get("/")
def list_actions_endpoint(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
):
    """List actions for a project. Requires JWT auth and project access."""
    # Verify user has access to this project
    ensure_user_has_access(current_user["id"], project_id)
    
    if status and status not in _ALLOWED_STATUS_QUERY:
        raise HTTPException(status_code=422, detail="Invalid status")
    normalized_status = None if status == "ALL" else status
    items = list_actions(status=normalized_status, project_id=project_id, limit=limit, offset=offset)
    items = enrich_actions_with_write_policy(project_id=project_id, items=items)
    return {
        "items": isoify(items),
        "limit": limit,
        "offset": offset,
        "status": status,
        "project_id": project_id,
    }


# ── Batch operations ──────────────────────────────────────────────

class BatchActionRequest(BaseModel):
    project_id: str = Field(..., min_length=1)
    action_ids: list[str] = Field(..., min_length=1, max_length=500)
    reason: str | None = Field(default=None, max_length=500)


@router.post("/batch/approve")
def batch_approve_endpoint(
    body: BatchActionRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Approve multiple actions at once. Only PROPOSED actions are affected."""
    ensure_user_has_access(current_user["id"], body.project_id)
    result = batch_approve_actions(
        action_ids=body.action_ids,
        project_id=body.project_id,
    )
    return result


@router.post("/batch/reject")
def batch_reject_endpoint(
    body: BatchActionRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Reject multiple actions at once. Only PROPOSED actions are affected."""
    ensure_user_has_access(current_user["id"], body.project_id)
    result = batch_reject_actions(
        action_ids=body.action_ids,
        project_id=body.project_id,
        reason=body.reason,
    )
    return result



@router.get("/{action_id}")
def get_action_endpoint(
    action_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Get action by ID. Verifies user owns the project this action belongs to."""
    doc = _ensure_action_access(action_id, current_user)
    project_id = str(doc.get("project_id") or "")
    enriched = enrich_actions_with_write_policy(project_id=project_id, items=[doc])[0]
    return isoify(enriched)


@router.post("/{action_id}/approve")
def approve_action_endpoint(
    action_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Approve an action. Verifies user owns the project."""
    _ensure_action_access(action_id, current_user)
    doc = approve_action(action_id)
    return isoify(doc)


@router.post("/{action_id}/reject")
def reject_action_endpoint(
    action_id: str,
    reason: str | None = Query(default=None, max_length=500),
    current_user: dict = Depends(get_current_user),
):
    """Reject an action. Verifies user owns the project."""
    _ensure_action_access(action_id, current_user)
    doc = reject_action(action_id, reason=reason)
    return isoify(doc)


@router.post("/{action_id}/reopen")
def reopen_action_endpoint(
    action_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Move an approved or rejected recommendation back to review."""
    _ensure_action_access(action_id, current_user)
    doc = reopen_action(action_id)
    return isoify(doc)


