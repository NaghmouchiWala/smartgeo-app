from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


GeoIntent = Literal["product", "category", "guide", "faq", "support", "blog", "other"]


class GeoOverviewAverages(BaseModel):
    answer_first_score: float = 0.0
    citation_readiness_score: float = 0.0
    entity_coverage_score: float = 0.0
    freshness_score: float = 0.0
    structure_score: float = 0.0
    geo_total_score: float = 0.0


class GeoOverviewDistributionItem(BaseModel):
    range: str
    count: int


class GeoOverviewIntentItem(BaseModel):
    intent: GeoIntent
    count: int


class GeoActionTypeCountItem(BaseModel):
    type: str
    count: int


class GeoOverviewResponse(BaseModel):
    project_id: str
    pages_analyzed: int = 0
    averages: GeoOverviewAverages = Field(default_factory=GeoOverviewAverages)
    score_distribution: list[GeoOverviewDistributionItem] = Field(default_factory=list)
    intents_distribution: list[GeoOverviewIntentItem] = Field(default_factory=list)
    prompt_test_coverage_ratio: float = 0.0
    updated_at: datetime | None = None


class GeoPageItem(BaseModel):
    page_id: str
    url: str
    intent: GeoIntent = "other"
    page_type: str = "other"
    geo_total_score: int = Field(default=0, ge=0, le=100)
    answer_first_score: float = Field(default=0.0, ge=0.0, le=1.0)
    citation_readiness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    entity_coverage_score: float = Field(default=0.0, ge=0.0, le=1.0)
    freshness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    structure_score: float = Field(default=0.0, ge=0.0, le=1.0)
    seo_score: int | None = Field(default=None, ge=0, le=100)
    impressions: int | None = Field(default=None, ge=0)
    main_blocker: str | None = None
    top_blockers: list[str] = Field(default_factory=list)
    recommended_focus: str | None = None
    geo_actions_count: int = 0
    geo_action_types: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class GeoPagesResponse(BaseModel):
    items: list[GeoPageItem] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0


class GeoPageDetailResponse(BaseModel):
    page_id: str
    project_id: str
    url: str
    intent: GeoIntent = "other"
    page_type: str = "other"
    geo_total_score: int = Field(default=0, ge=0, le=100)
    answer_first_score: float = Field(default=0.0, ge=0.0, le=1.0)
    citation_readiness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    entity_coverage_score: float = Field(default=0.0, ge=0.0, le=1.0)
    freshness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    structure_score: float = Field(default=0.0, ge=0.0, le=1.0)
    seo_score: int | None = Field(default=None, ge=0, le=100)
    impressions: int | None = Field(default=None, ge=0)
    main_blocker: str | None = None
    top_blockers: list[str] = Field(default_factory=list)
    recommended_focus: str | None = None
    quick_win_reason: str | None = None
    prompt_test: dict[str, Any] = Field(default_factory=dict)
    nlp_signals: dict[str, Any] = Field(default_factory=dict)
    geo_actions_count: int = 0
    geo_action_types: list[str] = Field(default_factory=list)
    geo_actions: list[dict[str, Any]] = Field(default_factory=list)
    updated_at: datetime | None = None


class GeoOpportunityItem(BaseModel):
    page_id: str
    url: str
    intent: GeoIntent = "other"
    page_type: str = "other"
    geo_total_score: int = Field(default=0, ge=0, le=100)
    seo_score: int = Field(default=0, ge=0, le=100)
    impressions: int = Field(default=0, ge=0)
    opportunity_score: float = Field(default=0.0, ge=0.0)
    recommended_focus: str = ""
    main_blocker: str | None = None
    top_blockers: list[str] = Field(default_factory=list)
    geo_actions_count: int = 0
    geo_action_types: list[str] = Field(default_factory=list)
    quick_win_reason: str | None = None


class GeoOpportunitiesResponse(BaseModel):
    items: list[GeoOpportunityItem] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0


class GeoActionSummaryResponse(BaseModel):
    project_id: str
    pending_geo_actions: int = 0
    top_geo_action_types: list[GeoActionTypeCountItem] = Field(default_factory=list)
