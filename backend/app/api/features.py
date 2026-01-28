from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services.pages import get_page_html_by_id
from app.services.extractors.html_seo import extract_features
from app.services.features import (
    get_features_by_page_id,
    upsert_features,
    list_features,
    list_features_history,
)
from app.services.serializers import isoify

router = APIRouter(prefix="/features", tags=["features"])


@router.post("/pages/{page_id}/extract")
def extract_page_features(page_id: str):
    # 1) load page html
    try:
        page = get_page_html_by_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")

    # 2) extract
    extracted = extract_features(page["html"], page["url"])

    # 3) store (latest + history) -> returns extracted_at ISO string
    try:
        extracted_at = upsert_features(page_id=page_id, url=page["url"], extracted=extracted)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    # 4) return summary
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
def get_page_features(page_id: str):
    try:
        doc = get_features_by_page_id(page_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    if doc is None:
        raise HTTPException(status_code=404, detail="Features not found")

    return isoify(doc)


@router.get("/pages/{page_id}/history")
def get_page_features_history(
    page_id: str,
    limit: int = Query(default=20, ge=1, le=200),
):
    try:
        items = list_features_history(page_id=page_id, limit=limit)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid page id")

    return isoify({"items": items, "page_id": page_id, "limit": limit})


@router.get("/")
def list_features_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    payload = {"items": list_features(limit=limit, offset=offset), "limit": limit, "offset": offset}
    return isoify(payload)
