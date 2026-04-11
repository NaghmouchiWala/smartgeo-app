from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import rate_limit_current_user
from app.services.actions import (
    STATUS_APPLIED,
    STATUS_APPROVED,
    STATUS_PROPOSED,
    STATUS_REJECTED,
    build_prioritized_actions_payload,
)
from app.services.auth import get_current_user
from app.services.dashboard import (
    get_project_audit_summary,
    get_project_insights_performance,
    get_project_overview_stats,
    get_project_pages_snapshot,
    get_project_sidebar_counts,
)
from app.services.impact_summary_service import get_measured_impact_summary
from app.services.search_visibility_service import (
    get_search_visibility_summary,
    request_search_visibility_refresh,
)
from app.services.projects import ensure_user_has_access
from app.services.serializers import isoify


router = APIRouter(prefix="/projects/{project_id}", tags=["dashboard"])
_ALLOWED_STATUSES = {STATUS_PROPOSED, STATUS_APPROVED, STATUS_REJECTED, STATUS_APPLIED}
_ALLOWED_STATUS_QUERY = _ALLOWED_STATUSES | {"ALL"}


@router.get("/actions/prioritized")
def project_prioritized_actions(
    project_id: str,
    status: str | None = Query(default=None, description="Filter by status (default: PROPOSED, use ALL for all statuses)"),
    limit: int = Query(default=20, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)

    if status and status not in _ALLOWED_STATUS_QUERY:
        raise HTTPException(status_code=422, detail="Invalid status")

    payload = build_prioritized_actions_payload(
        project_id=project_id,
        status=status,
        limit=limit,
        offset=offset,
        include_status_counts=True,
    )
    return isoify(payload)


@router.get("/pages")
def list_project_pages(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=200),
    sort_by: str = Query(default="seo_score"),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_project_pages_snapshot(
        project_id=project_id,
        limit=limit,
        offset=offset,
        search=search,
        sort_by=sort_by,
        order=order,
    )
    return isoify(payload)


@router.get("/stats/overview")
def stats_overview(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_project_overview_stats(project_id=project_id)
    return isoify(payload)


@router.get("/impact-summary")
def impact_summary(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_measured_impact_summary(project_id=project_id)
    return isoify(payload)


@router.get("/search-visibility/summary")
def search_visibility_summary(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_search_visibility_summary(project_id=project_id)
    return isoify(payload)


@router.post("/search-visibility/refresh")
def search_visibility_refresh(
    project_id: str,
    force: bool = Query(default=False),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = request_search_visibility_refresh(project_id=project_id, force=force)
    return isoify(payload)


@router.get("/insights/performance")
def insights_performance(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_project_insights_performance(project_id=project_id)
    return isoify(payload)


@router.get("/audit/summary")
def audit_summary(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_project_audit_summary(project_id=project_id)
    return isoify(payload)


@router.get("/stats/counts")
def stats_counts(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_project_sidebar_counts(project_id=project_id)
    return payload
