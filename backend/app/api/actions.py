"""
Actions API endpoints.

All endpoints are JWT-protected and require project_id for multi-tenant isolation.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Depends

from app.services.actions import (
    list_actions,
    list_actions_with_priority,
    get_action,
    approve_action,
    reject_action,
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


@router.get("/prioritized")
def list_prioritized_actions(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    status: str | None = Query(default=None, description="Filter by status (default: PROPOSED)"),
    limit: int = Query(default=20, ge=1, le=100),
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
    
    if status and status not in _ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid status")

    items = list_actions_with_priority(status=status, project_id=project_id, limit=limit, offset=offset)
    return {
        "items": isoify(items),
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
    
    if status and status not in _ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid status")

    items = list_actions(status=status, project_id=project_id, limit=limit, offset=offset)
    return {
        "items": isoify(items),
        "limit": limit,
        "offset": offset,
        "status": status,
        "project_id": project_id,
    }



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

