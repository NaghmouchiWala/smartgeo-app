# backend/app/models/page.py
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Page:
    """
    Represents a raw e-commerce page snapshot stored in MongoDB.
    store raw HTML + minimal metadata (no SEO analysis, no crawl).
    
    URL fields (semantic contract):
    - url: NORMALIZED canonical URL (used for index, lookup, uniqueness)
           Always processed through normalize_url() before storage.
    - url_requested: RAW URL as entered by user/config (before fetch)
    - url_fetched: RAW final URL after HTTP redirects (for debug WAF/redirect issues)
    
    The distinction matters for debugging:
    - "Why did my page not save?" -> compare url_requested vs url (normalization issue)
    - "Why is my content wrong?" -> compare url_requested vs url_fetched (redirect issue)
    """
    url: str  # NORMALIZED canonical URL (index key)
    html: str
    project_id: str  # Required: links page to a project for multi-tenant isolation

    source: str = "manual"  # e.g. manual, import, bootstrap, crawler
    status_code: Optional[int] = None
    
    # Debug fields (all RAW, not normalized)
    url_requested: Optional[str] = None  # RAW: what user/config specified
    url_fetched: Optional[str] = None    # RAW: final URL after redirects
    content_type: Optional[str] = None   # HTTP Content-Type header
    content_length: Optional[int] = None # Response size in bytes

    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def to_mongo(self) -> dict[str, Any]:
        doc = {
            "url": self.url,
            "html": self.html,
            "project_id": self.project_id,
            "source": self.source,
            "status_code": self.status_code,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        # Only include optional debug fields if set
        if self.url_requested:
            doc["url_requested"] = self.url_requested
        if self.url_fetched:
            doc["url_fetched"] = self.url_fetched
        if self.content_type:
            doc["content_type"] = self.content_type
        if self.content_length is not None:
            doc["content_length"] = self.content_length
        return doc
