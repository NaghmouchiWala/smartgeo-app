from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Depends

from app.services.pages import get_page_html_by_id
from app.services.extractors.html_seo import extract_features
from app.services.features import (
    get_features_by_page_id,
    upsert_features,
    list_features,
    list_features_history,
)
from app.services.serializers import isoify
from app.services.auth import get_current_user
from app.services.projects import ensure_user_has_access
from app.services.access import get_page_and_assert_user_access
from app.api.deps import rate_limit_current_user

router = APIRouter(prefix="/features", tags=["features"])

@router.post("/pages/{page_id}/extract")
def extract_page_features(
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    # 1) multi-tenant access check (cheap, no HTML)
    page_info = get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)
    project_id = page_info["project_id"]

    # 2) load page html (expensive)
    try:
        page = get_page_html_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")

    # Defensive: ensure HTML payload belongs to the same project
    if page.get("project_id") != project_id:
        raise HTTPException(status_code=403, detail="Access denied to this page")

    # 3) extract
    extracted = extract_features(page["html"], page["url"])

    # 4) store (latest + history) -> returns extracted_at ISO string
    try:
        extracted_at = upsert_features(
            page_id=page_id,
            url=page["url"],
            project_id=project_id,
            extracted=extracted,
        )
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    # 5) return summary
    return {
        "page_id": page_id,
        "url": page["url"],
        "extracted_at": extracted_at,
        "title": extracted.get("title"),
        "h1_count": extracted.get("h1_count"),
        "word_count": extracted.get("word_count"),
        "errors": extracted.get("errors", []),
    }


@router.get("/pages/{page_id}")
def get_page_features(
    page_id: str,
    current_user: dict = Depends(get_current_user),
):
    # multi-tenant access check
    page_info = get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)

    try:
        doc = get_features_by_page_id(page_id, project_id=page_info["project_id"])
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Features not found")

    return isoify(doc)


@router.get("/pages/{page_id}/history")
def get_page_features_history(
    page_id: str,
    limit: int = Query(default=20, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
):
    # multi-tenant access check
    get_page_and_assert_user_access(user_id=current_user["id"], page_id=page_id)

    try:
        items = list_features_history(page_id=page_id, limit=limit)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    return isoify({"items": items, "page_id": page_id, "limit": limit})


@router.get("/")
def list_features_endpoint(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = {
        "items": list_features(project_id=project_id, limit=limit, offset=offset),
        "limit": limit,
        "offset": offset,
        "project_id": project_id,
    }
    return isoify(payload)
