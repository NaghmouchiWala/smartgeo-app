# backend/app/api/pages.py
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.models.page import Page
from app.services.pages import (
    DuplicateUrlError,
    create_page,
    get_page_by_id,
    get_page_html_by_id,
    list_pages,
)

router = APIRouter(prefix="/pages", tags=["pages"])


class PageCreateRequest(BaseModel):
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


@router.post("")
def create_page_endpoint(payload: PageCreateRequest):
    page = Page(
        url=str(payload.url),
        html=payload.html,
        source=payload.source,
        status_code=payload.status_code,
        # NB: si ton modèle Page exige created_at/updated_at,
        # tu peux les set ici OU (mieux) dans le service.
    )

    try:
        inserted_id = create_page(page)
    except DuplicateUrlError:
        raise HTTPException(status_code=409, detail="URL already exists")

    return {"id": inserted_id}


@router.get("")
def list_pages_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return {
        "items": list_pages(limit=limit, offset=offset),
        "limit": limit,
        "offset": offset,
    }


@router.get("/{page_id}")
def get_page_endpoint(page_id: str):
    try:
        doc = get_page_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Page not found")

    return doc


@router.get("/{page_id}/html")
def get_page_html_endpoint(page_id: str):
    try:
        doc = get_page_html_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Page not found")

    return doc
