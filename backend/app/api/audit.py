from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Depends

from app.services.features import get_features_by_page_id
from app.services.audit_engine import run_audit
from app.services.audits import (
    build_audit_history_series,
    get_audit_history_context,
    upsert_audit,
    get_audit_by_page_id,
    list_audit_history,
    list_audits,
)
from app.services.actions import upsert_action_proposals
from app.services.serializers import isoify
from app.services.auth import get_current_user
from app.services.projects import ensure_user_has_access
from app.services.projects import get_project_recommendation_config
from app.services.access import get_page_and_assert_user_access
from app.api.deps import rate_limit_current_user


router = APIRouter(prefix="/audit", tags=["audit"])

@router.post("/pages/{page_id}")
def audit_page(
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    page = get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)
    project_id = page["project_id"]

    # 1) load latest features
    try:
        features = get_features_by_page_id(page_id, project_id=project_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if features is None:
        raise HTTPException(status_code=404, detail="Features not found. Run extraction first.")

    # 2) run audit (pure)
    audit = run_audit(features, project_config=get_project_recommendation_config(project_id))
    audit["project_id"] = project_id

    # 3) store (latest + history)
    try:
        history_id = upsert_audit(audit=audit, project_id=project_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    action_ids = upsert_action_proposals(
        page_id=audit.get("page_id"),
        url=audit.get("url"),
        actions=audit.get("actions", []),
        source_audit_history_id=history_id,
        project_id=project_id,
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
def get_audit_latest(
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    page = get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)

    try:
        doc = get_audit_by_page_id(page_id, project_id=page["project_id"])
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Audit not found")

    return isoify(doc)


@router.get("/pages/{page_id}/history")
def get_audit_history(
    page_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
):
    get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)

    try:
        items = list_audit_history(page_id=page_id, limit=limit)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    return {"items": isoify(items), "series": isoify(build_audit_history_series(items)), "page_id": page_id, "limit": limit}


@router.get("/history/{history_id}")
def get_audit_history_by_id(
    history_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
):
    try:
        context = get_audit_history_context(history_id=history_id, limit=limit)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid history id")

    if context is None:
        raise HTTPException(status_code=404, detail="Audit history not found")

    anchor = context.get("anchor") or {}
    page_id = str(anchor.get("page_id") or "")
    get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)
    return {
        "anchor": isoify(anchor),
        "items": isoify(context.get("items") or []),
        "series": isoify(context.get("series") or []),
        "page_id": page_id,
        "limit": limit,
    }


@router.get("/")
def list_audits_endpoint(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    limit: int = Query(default=20, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    items = list_audits(project_id=project_id, limit=limit, offset=offset)
    return {"items": isoify(items), "limit": limit, "offset": offset, "project_id": project_id}

