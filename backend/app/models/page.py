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
    Sprint 1 scope: store raw HTML + minimal metadata (no SEO analysis, no crawl).
    """
    url: str
    html: str

    # Optional metadata (still Sprint 1)
    source: str = "manual"  # e.g. manual, import, later: crawler
    status_code: Optional[int] = None

    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def to_mongo(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "html": self.html,
            "source": self.source,
            "status_code": self.status_code,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
