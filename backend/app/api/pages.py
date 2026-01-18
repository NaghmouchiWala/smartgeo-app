# backend/app/api/pages.py
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, HttpUrl

from app.models.page import Page
from app.services.pages import create_page

router = APIRouter(prefix="/pages", tags=["pages"])


class PageCreateRequest(BaseModel):
    url: HttpUrl
    html: str
    source: str = "manual"
    status_code: int | None = None


@router.post("")
def create_page_endpoint(payload: PageCreateRequest):
    page = Page(
        url=str(payload.url),
        html=payload.html,
        source=payload.source,
        status_code=payload.status_code,
    )
    inserted_id = create_page(page)
    return {"id": inserted_id}
