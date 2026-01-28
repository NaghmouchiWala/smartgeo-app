from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services.actions import (
    list_actions,
    get_action,
    approve_action,
    reject_action,
    STATUS_PROPOSED,
    STATUS_APPROVED,
    STATUS_REJECTED,
    STATUS_APPLIED,
)
from app.services.serializers import isoify


router = APIRouter(prefix="/actions", tags=["actions"])

_ALLOWED_STATUSES = {STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED}


@router.get("/")
def list_actions_endpoint(
    status: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if status and status not in _ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid status")

    items = list_actions(status=status, limit=limit, offset=offset)
    return {"items": isoify(items), "limit": limit, "offset": offset, "status": status}



@router.get("/{action_id}")
def get_action_endpoint(action_id: str):
    try:
        doc = get_action(action_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return isoify(doc)


@router.post("/{action_id}/approve")
def approve_action_endpoint(action_id: str):
    try:
        doc = approve_action(action_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return isoify(doc)


@router.post("/{action_id}/reject")
def reject_action_endpoint(
    action_id: str,
    reason: str | None = Query(default=None, max_length=500),
):
    try:
        doc = reject_action(action_id, reason=reason)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid action id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return isoify(doc)

