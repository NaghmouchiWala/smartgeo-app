from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import rate_limit_current_user
from app.services.auth import get_current_user
from app.services.observability import (
    get_project_apply_v0_candidates,
    get_project_media_mapping_diagnostic,
    get_project_observability_summary,
    get_project_product_schema_diagnostic,
    get_project_publishability_diagnostic,
    get_project_recommendation_mix_report,
    get_project_render_coverage_report,
)
from app.services.projects import ensure_user_has_access
from app.services.serializers import isoify


router = APIRouter(prefix="/projects/{project_id}/observability", tags=["observability"])


@router.get("/summary")
def observability_summary(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_observability_summary(project_id=project_id))


@router.get("/render-coverage")
def render_coverage_report(
    project_id: str,
    job_id: str | None = None,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_render_coverage_report(project_id=project_id, job_id=job_id))


@router.get("/recommendation-mix")
def recommendation_mix_report(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_recommendation_mix_report(project_id=project_id))


@router.get("/publishability")
def publishability_diagnostic(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_publishability_diagnostic(project_id=project_id))


@router.get("/apply-v0-candidates")
def apply_v0_candidates(
    project_id: str,
    limit: int = 10,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_apply_v0_candidates(project_id=project_id, limit=limit))


@router.get("/media-mapping")
def media_mapping_diagnostic(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_media_mapping_diagnostic(project_id=project_id))


@router.get("/product-schema")
def product_schema_diagnostic(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return isoify(get_project_product_schema_diagnostic(project_id=project_id))
