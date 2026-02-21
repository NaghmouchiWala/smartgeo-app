"""
Actions API endpoints.

All endpoints are JWT-protected and require project_id for multi-tenant isolation.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel, Field
from datetime import datetime

from app.services.actions import (
    list_actions,
    list_actions_with_priority,
    get_action,
    approve_action,
    reject_action,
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
from app.services.serializers import isoify
from app.services.auth import get_current_user
from app.services.projects import ensure_user_has_access
from app.api.deps import rate_limit_current_user


router = APIRouter(prefix="/actions", tags=["actions"])

_ALLOWED_STATUSES = {STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED}
_ALLOWED_STATUS_QUERY = _ALLOWED_STATUSES | {"ALL"}


def _updated_at_for_sort(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return datetime.min
    return datetime.min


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
    limit: int = Query(default=20, ge=1, le=5000),
    offset: int = Query(default=0, ge=0, description="Pagination offset"),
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
    if status == "ALL":
        per_status_limit = max(limit + offset, 1000)
        all_items = []
        for allowed_status in _ALLOWED_STATUSES:
            all_items.extend(
                list_actions_with_priority(
                    status=allowed_status,
                    project_id=project_id,
                    limit=per_status_limit,
                    offset=0,
                )
            )
        all_items.sort(
            key=lambda item: (
                float(item.get("priority_score", 0)),
                _updated_at_for_sort(item.get("updated_at")),
            ),
            reverse=True,
        )
        items = all_items[offset : offset + limit]
        total = count_actions(project_id)
    else:
        items = list_actions_with_priority(status=status, project_id=project_id, limit=limit, offset=offset)
        total = count_actions(project_id, status=status or STATUS_PROPOSED)
    return {
        "items": isoify(items),
        "total": total,
        "limit": limit,
        "offset": offset,
        "status": status or "PROPOSED",
        "project_id": project_id,
        "sorted_by": "priority_score",
    }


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
    try:
        doc = get_action(action_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Action not found")
    
    # Verify user has access to this action's project
    project_id = doc.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Action has no project association")
    ensure_user_has_access(current_user["id"], project_id)
    
    return isoify(doc)


@router.post("/{action_id}/approve")
def approve_action_endpoint(
    action_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Approve an action. Verifies user owns the project."""
    # First verify ownership
    try:
        existing = get_action(action_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")
    
    if existing is None:
        raise HTTPException(status_code=404, detail="Action not found")
    
    project_id = existing.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Action has no project association")
    ensure_user_has_access(current_user["id"], project_id)
    
    # Now approve
    doc = approve_action(action_id)
    return isoify(doc)


@router.post("/{action_id}/reject")
def reject_action_endpoint(
    action_id: str,
    reason: str | None = Query(default=None, max_length=500),
    current_user: dict = Depends(get_current_user),
):
    """Reject an action. Verifies user owns the project."""
    # First verify ownership
    try:
        existing = get_action(action_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")
    
    if existing is None:
        raise HTTPException(status_code=404, detail="Action not found")
    
    project_id = existing.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Action has no project association")
    ensure_user_has_access(current_user["id"], project_id)
    
    # Now reject
    doc = reject_action(action_id, reason=reason)
    return isoify(doc)


