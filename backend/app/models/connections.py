from __future__ import annotations

from datetime import datetime, date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class GoogleConnectionStatus(str, Enum):
    CONNECTED = "CONNECTED"
    ERROR = "ERROR"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"
    NOT_CONNECTED = "NOT_CONNECTED"


class CmsType(str, Enum):
    WORDPRESS = "wordpress"
    SHOPIFY = "shopify"
    PRESTASHOP = "prestashop"


class CmsConnectionStatus(str, Enum):
    CONNECTED = "CONNECTED"
    ERROR = "ERROR"
    DISCONNECTED = "DISCONNECTED"
    NOT_CONNECTED = "NOT_CONNECTED"


class GoogleAuthorizeResponse(BaseModel):
    authorization_url: str


class GoogleConnectRequest(BaseModel):
    gsc_property_url: str = Field(min_length=1, max_length=500)


class GoogleStatusResponse(BaseModel):
    status: GoogleConnectionStatus
    gsc_property_url: str | None = None
    last_sync_at: datetime | None = None
    last_sync_summary: dict[str, Any] = Field(default_factory=dict)
    sync_error: str | None = None
    syncing: bool = False
    sync_started_at: datetime | None = None
    scopes: list[str] = Field(default_factory=list)


class GoogleSyncResponse(BaseModel):
    accepted: bool = False
    in_progress: bool = False
    message: str | None = None
    rows_fetched: int = 0
    pages_matched: int = 0
    pages_updated: int = 0
    history_points_written: int = 0
    chunks_processed: int = 0
    unmatched_urls: list[str] = Field(default_factory=list)
    start_date: date
    end_date: date


class CmsConnectRequest(BaseModel):
    cms_type: CmsType = CmsType.WORDPRESS
    base_url: str = Field(min_length=1, max_length=500)
    username: str | None = Field(default=None, min_length=1, max_length=255)
    app_password: str | None = Field(default=None, min_length=1, max_length=500)
    access_token: str | None = Field(default=None, min_length=1, max_length=500)
    api_key: str | None = Field(default=None, min_length=1, max_length=500)
    language_id: int | None = Field(default=None, ge=1)
    shop_id: int | None = Field(default=None, ge=1)


class CmsStatusResponse(BaseModel):
    status: CmsConnectionStatus
    cms_type: CmsType | None = None
    base_url: str | None = None
    updated_at: datetime | None = None
    last_sync_at: datetime | None = None
    sync_error: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    seo_provider: str | None = None
    seo_provider_details: dict[str, Any] = Field(default_factory=dict)
    companion_installed: bool = False
    companion_compatible: bool = False
    companion_version: str | None = None
    companion_capabilities: list[str] = Field(default_factory=list)
    companion_error: str | None = None


class CmsSyncResponse(BaseModel):
    total_wp: int = 0
    matched: int = 0
    updated: int = 0
    unmatched: int = 0
    warnings: list[str] = Field(default_factory=list)


class CmsMappingItem(BaseModel):
    page_id: str
    url: str
    cms_type: CmsType
    cms_resource_type: str
    cms_resource_id: str
    cms_resource_slug: str | None = None
    cms_title: str | None = None
    cms_updated_at: datetime | None = None
    cms_offer: dict[str, Any] = Field(default_factory=dict)
    cms_excerpt: str | None = None
    sync_status: str
    updated_at: datetime | None = None


class CmsMappingsResponse(BaseModel):
    items: list[CmsMappingItem] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0


class CmsPreviewChange(BaseModel):
    field: str
    current: str
    proposed: str
    diff: list[str] = Field(default_factory=list)
    action_id: str
    action_type: str
    mode: str | None = None
    write_target: str | None = None
    warning: str | None = None
    provider: str | None = None
    applies_to_visible_content: bool = False


class CmsPreviewResponse(BaseModel):
    changes: list[CmsPreviewChange] = Field(default_factory=list)
    total_changes: int = 0
    safe_to_apply: bool = True
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

