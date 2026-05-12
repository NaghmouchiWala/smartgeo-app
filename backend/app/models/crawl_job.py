from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


CrawlStrategy = Literal["HYBRID", "SITEMAP_ONLY"]
DiscoveryMode = Literal["HYBRID", "REAL_CRAWL_FIRST"]
JobStatus = Literal["QUEUED", "RUNNING", "DONE", "FAILED", "CANCELLED"]


class ParamsPolicy(BaseModel):
    mode: Literal["allowlist"] = "allowlist"
    allow_params: list[str] = Field(default_factory=lambda: ["page", "p", "paged"])
    pagination_max: int = Field(default=10, ge=1, le=100)


class CreateCrawlJobRequest(BaseModel):
    strategy: CrawlStrategy = "HYBRID"
    discovery_mode: DiscoveryMode = "HYBRID"
    max_urls_total: int | None = Field(default=None, ge=10, le=100000)
    max_depth: int = Field(default=3, ge=0, le=10)
    concurrency: int | None = Field(default=None, ge=1, le=20)
    allow_subdomains: bool = False
    respect_robots: bool = True
    sitemap_only: bool = False
    crawl_discovery_budget_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    mobile: bool = False
    params_policy: ParamsPolicy = Field(default_factory=ParamsPolicy)


class CrawlJobResponse(BaseModel):
    id: str
    project_id: str
    status: JobStatus
    strategy: CrawlStrategy
    config: dict[str, Any]
    stats: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    not_before_at: datetime | None = None
    cancel_requested_at: datetime | None = None
    failure_reason: str | None = None


class CancelJobResponse(BaseModel):
    job_id: str
    status: JobStatus
    cancel_requested_at: datetime


class JobErrorItem(BaseModel):
    url: str
    url_normalized: str
    url_key: str
    state: Literal["FAILED", "SKIPPED"]
    error_code: str | None = None
    error_detail: str | None = None
    updated_at: datetime
