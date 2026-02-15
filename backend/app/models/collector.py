"""
Pydantic models for the Collector API endpoints.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class GenerateTokenRequest(BaseModel):
    project_id: str = Field(..., description="Project ID to generate collector token for")


class GenerateTokenResponse(BaseModel):
    token: str
    session_id: str
    expires_at: str
    project_id: str


class CollectorTaskItem(BaseModel):
    id: str
    url: str
    url_key: str
    job_id: str
    depth: int = 0
    priority: int = 0
    error_detail: str | None = None
    original_status: int | None = None


class CollectorTasksResponse(BaseModel):
    tasks: list[CollectorTaskItem]
    total: int


class IngestRequest(BaseModel):
    url: str = Field(..., description="The URL that was fetched")
    html: str = Field(..., description="The raw HTML content")
    job_id: str | None = Field(None, description="Linked crawl job ID")
    url_key: str | None = Field(None, description="URL key for state tracking")
    status_code: int = Field(200, description="HTTP status code from fetch")
    content_type: str = Field("text/html", description="Content-Type header")
    collector_id: str = Field("unknown", description="Collector identifier")


class IngestResponse(BaseModel):
    page_id: str
    url: str
    audit_score: float | None = None
    actions_created: int = 0
    pipeline: str = "complete"


class HeartbeatRequest(BaseModel):
    collector_id: str
    pages_count: int = 0


class HeartbeatResponse(BaseModel):
    status: str
    server_time: str


class CollectorStatusResponse(BaseModel):
    protection_level: str = "NONE"
    site_protected_count: int = 0
    needs_collector: bool
    pending_urls: int
    collector_fetched: int
    collector_active: bool
    last_heartbeat: str | None = None
    pages_submitted: int = 0
