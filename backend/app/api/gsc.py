# backend/app/api/gsc.py
"""
Google Search Console API endpoints.
Sprint 4: manual metrics ingestion (OAuth2 comes later).
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.gsc import (
    upsert_gsc_metrics_for_page,
    get_gsc_metrics_latest,
)
from app.services.pages import get_page_by_id
from app.services.serializers import isoify
from app.services.utils import InvalidObjectIdError


router = APIRouter(prefix="/gsc", tags=["gsc"])


class GSCMetricsInput(BaseModel):
    """
    Input payload for manual GSC metrics ingestion.
    In Sprint 4, this is called manually or by a batch job.
    Later (OAuth2), this will be auto-populated from Google API.
    """
    clicks: float = Field(ge=0, description="Number of clicks from search")
    impressions: float = Field(ge=0, description="Number of impressions in search results")
    ctr: Optional[float] = Field(None, ge=0, le=1, description="Click-through rate (0-1)")
    position: Optional[float] = Field(None, ge=1, description="Average position in search results")
    metrics_date: Optional[date] = Field(None, description="Date of the metrics (defaults to today)")


@router.post("/pages/{page_id}/metrics")
def ingest_gsc_metrics(page_id: str, payload: GSCMetricsInput):
    """
    Ingest GSC metrics for a specific page.
    
    - Validates page exists
    - Stores metrics in latest + history collections
    - Idempotent: re-ingesting same date updates existing record
    """
    # 1) Validate page exists
    try:
        page = get_page_by_id(page_id)
    except InvalidObjectIdError:
        raise HTTPException(status_code=422, detail="Invalid page_id format")
    
    if page is None:
        raise HTTPException(status_code=404, detail="Page not found")
    
    # 2) Store metrics
    try:
        upsert_gsc_metrics_for_page(
            page_id=page_id,
            url=page["url"],
            clicks=payload.clicks,
            impressions=payload.impressions,
            ctr=payload.ctr,
            position=payload.position,
            metrics_date=payload.metrics_date,
        )
    except InvalidObjectIdError:
        raise HTTPException(status_code=422, detail="Invalid page_id")
    
    return {
        "status": "ok",
        "page_id": page_id,
        "url": page["url"],
        "metrics_date": (payload.metrics_date or date.today()).isoformat(),
    }


@router.get("/pages/{page_id}/metrics")
def get_gsc_metrics(page_id: str):
    """
    Get latest GSC metrics for a page.
    """
    try:
        metrics = get_gsc_metrics_latest(page_id)
    except InvalidObjectIdError:
        raise HTTPException(status_code=422, detail="Invalid page_id format")
    
    if metrics is None:
        raise HTTPException(status_code=404, detail="No GSC metrics found for this page")
    
    return isoify(metrics)
