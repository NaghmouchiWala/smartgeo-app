from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import rate_limit_current_user
from app.services.actions import (
    STATUS_APPLIED,
    STATUS_APPROVED,
    STATUS_PROPOSED,
    STATUS_REJECTED,
    count_actions,
    count_actions_by_status,
    list_actions_with_priority,
)
from app.services.auth import get_current_user
from app.services.dashboard import (
    get_project_audit_summary,
    get_project_insights_performance,
    get_project_overview_stats,
    get_project_pages_snapshot,
    get_project_sidebar_counts,
)
from app.services.projects import ensure_user_has_access
from app.services.serializers import isoify


router = APIRouter(prefix="/projects/{project_id}", tags=["dashboard"])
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
        items = list_actions_with_priority(
            status=status,
            project_id=project_id,
            limit=limit,
            offset=offset,
        )
        total = count_actions(project_id, status=status or STATUS_PROPOSED)

    status_counts = count_actions_by_status(project_id)

    return {
        "items": isoify(items),
        "total": total,
        "status_counts": status_counts,
        "limit": limit,
        "offset": offset,
        "status": status or STATUS_PROPOSED,
        "project_id": project_id,
        "sorted_by": "priority_score",
    }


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
