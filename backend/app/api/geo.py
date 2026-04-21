from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import rate_limit_current_user
from app.models.geo import (
    GeoActionSummaryResponse,
    GeoOpportunitiesResponse,
    GeoOverviewResponse,
    GeoPageDetailResponse,
    GeoPagesResponse,
)
from app.services.auth import get_current_user
from app.services.geo_store import (
    get_geo_actions_summary,
    get_geo_overview,
    get_geo_page_detail,
    list_geo_opportunities,
    list_geo_pages,
)
from app.services.projects import ensure_user_has_access


router = APIRouter(prefix="/projects/{project_id}/geo", tags=["geo"])


@router.get("/overview", response_model=GeoOverviewResponse)
def geo_overview(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_geo_overview(project_id=project_id)
    return GeoOverviewResponse(**payload)


@router.get("/actions/summary", response_model=GeoActionSummaryResponse)
def geo_actions_summary(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_geo_actions_summary(project_id=project_id)
    return GeoActionSummaryResponse(**payload)


@router.get("/pages", response_model=GeoPagesResponse)
def geo_pages(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    sort_by: str = Query(default="geo_total_score"),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
    intent: str | None = Query(default=None),
    min_score: int | None = Query(default=None, ge=0, le=100),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = list_geo_pages(
        project_id=project_id,
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        order=order,
        intent=intent,
        min_score=min_score,
    )
    return GeoPagesResponse(**payload)


@router.get("/pages/{page_id}", response_model=GeoPageDetailResponse)
def geo_page_detail(
    project_id: str,
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_geo_page_detail(project_id=project_id, page_id=page_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="GEO detail not found for page")
    return GeoPageDetailResponse(**payload)


@router.get("/opportunities", response_model=GeoOpportunitiesResponse)
def geo_opportunities(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = list_geo_opportunities(project_id=project_id, limit=limit, offset=offset)
    return GeoOpportunitiesResponse(**payload)
