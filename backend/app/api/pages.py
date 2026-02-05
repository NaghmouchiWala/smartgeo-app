# backend/app/api/pages.py
"""
Pages API endpoints.

All endpoints are JWT-protected and require project_id for multi-tenant isolation.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Depends
from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.models.page import Page
from app.services.pages import (
    DuplicateUrlError,
    create_page,
    get_page_by_id,
    get_page_access_info_by_id,
    get_page_html_by_id,
    list_pages,
)
from app.services.auth import get_current_user
from app.services.projects import ensure_user_has_access
from app.services.utils import normalize_url
from app.api.deps import rate_limit_current_user

router = APIRouter(prefix="/pages", tags=["pages"])


class PageCreateRequest(BaseModel):
    project_id: str = Field(..., min_length=1, description="Project ID for multi-tenant isolation")
    url: HttpUrl
    html: str = Field(min_length=1)
    source: str = "manual"
    status_code: int | None = None

    @field_validator("html")
    @classmethod
    def html_must_not_be_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("html must not be empty")
        return v


@router.post("/")
def create_page_endpoint(
    payload: PageCreateRequest,
    current_user: dict = Depends(get_current_user),
):
    """Create a new page. Requires JWT auth and project access."""
    # Verify user has access to this project
    ensure_user_has_access(current_user["id"], payload.project_id)
    
    # Normalize URL for consistent storage/lookup
    raw_url = str(payload.url)
    normalized = normalize_url(raw_url)
    
    page = Page(
        url=normalized,  # NORMALIZED: for index/lookup
        html=payload.html,
        project_id=payload.project_id,
        source=payload.source,
        status_code=payload.status_code,
        url_requested=raw_url,  # RAW: what user provided
    )

    try:
        inserted_id = create_page(page)
    except DuplicateUrlError as e:
        raise HTTPException(
            status_code=409, 
            detail=f"URL already exists in this project. existing_id={e.existing_id}"
        )

    return {"id": inserted_id, "project_id": payload.project_id, "url": normalized}


@router.get("/")
def list_pages_endpoint(
    project_id: str = Query(..., min_length=1, description="Project ID (required for multi-tenant)"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """List pages for a project. Requires JWT auth and project access."""
    # Verify user has access to this project
    ensure_user_has_access(current_user["id"], project_id)
    
    return {
        "items": list_pages(project_id=project_id, limit=limit, offset=offset),
        "limit": limit,
        "offset": offset,
        "project_id": project_id,
    }


@router.get("/{page_id}")
def get_page_endpoint(
    page_id: str,
    current_user: dict = Depends(get_current_user),
):
    """Get a page by ID. Verifies user owns the project this page belongs to."""
    # Fast access check first (avoid loading heavy HTML for unauthorized users)
    try:
        access_info = get_page_access_info_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if access_info is None:
        raise HTTPException(status_code=404, detail="Page not found")

    project_id = access_info.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Page has no project association")
    ensure_user_has_access(current_user["id"], project_id)

    # Load full doc (authorized)
    doc = get_page_by_id(page_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return doc


@router.get("/{page_id}/html")
def get_page_html_endpoint(
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Get page HTML by ID. Verifies user owns the project this page belongs to."""
    # Access check first (avoid loading heavy HTML for unauthorized users)
    try:
        access_info = get_page_access_info_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if access_info is None:
        raise HTTPException(status_code=404, detail="Page not found")

    project_id = access_info.get("project_id")
    if not project_id:
        raise HTTPException(status_code=403, detail="Page has no project association")
    ensure_user_has_access(current_user["id"], project_id)

    page = get_page_html_by_id(page_id)
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")

    return {"id": page["id"], "url": page["url"], "html": page["html"]}
