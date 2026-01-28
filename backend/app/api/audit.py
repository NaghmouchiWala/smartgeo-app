from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services.features import get_features_by_page_id
from app.services.audit_engine import run_audit
from app.services.audits import (
    upsert_audit,
    get_audit_by_page_id,
    list_audit_history,
    list_audits,
)
from app.services.actions import upsert_action_proposals
from app.services.serializers import isoify


router = APIRouter(prefix="/audit", tags=["audit"])


@router.post("/pages/{page_id}")
def audit_page(page_id: str):
    # 1) load latest features
    try:
        features = get_features_by_page_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if features is None:
        raise HTTPException(status_code=404, detail="Features not found. Run extraction first.")

    # 2) run audit (pure)
    audit = run_audit(features)

    # 3) store (latest + history)
    try:
        history_id = upsert_audit(audit)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    action_ids = upsert_action_proposals(
        page_id=audit.get("page_id"),
        url=audit.get("url"),
        actions=audit.get("actions", []),
        source_audit_history_id=history_id,
    )

    # 4) return summary
    return isoify(
        {
            "page_id": audit.get("page_id"),
            "url": audit.get("url"),
            "score": audit.get("score"),
            "issues_count": len(audit.get("issues", [])),
            "actions_count": len(audit.get("actions", [])),
            "created_at": audit.get("created_at"),
            "engine_version": audit.get("engine_version"),
            "history_id": history_id,
            "action_ids": action_ids,
        }
    )


@router.get("/pages/{page_id}")
def get_audit_latest(page_id: str):
    try:
        doc = get_audit_by_page_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Audit not found")

    return isoify(doc)


@router.get("/pages/{page_id}/history")
def get_audit_history(
    page_id: str,
    limit: int = Query(default=20, ge=1, le=200),
):
    try:
        items = list_audit_history(page_id=page_id, limit=limit)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    return {"items": isoify(items), "page_id": page_id, "limit": limit}


@router.get("/")
def list_audits_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    items = list_audits(limit=limit, offset=offset)
    return {"items": isoify(items), "limit": limit, "offset": offset}

