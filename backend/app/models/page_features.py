from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class PageFeatures:
    page_id: str
    url: str

    extracted_at: datetime = field(default_factory=utc_now)
    parser_version: str = "1.0"

    title: str | None = None
    title_length: int = 0

    meta_description: str | None = None
    meta_description_length: int = 0

    canonical: str | None = None
    robots_meta: str | None = None

    h1: str | None = None
    h1_count: int = 0
    h2_count: int = 0
    h3_count: int = 0

    word_count: int = 0

    links_internal: int = 0
    links_external: int = 0

    images_total: int = 0
    images_missing_alt: int = 0

    jsonld_types: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_mongo(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id,
            "url": self.url,
            "extracted_at": self.extracted_at,
            "parser_version": self.parser_version,
            "title": self.title,
            "title_length": self.title_length,
            "meta_description": self.meta_description,
            "meta_description_length": self.meta_description_length,
            "canonical": self.canonical,
            "robots_meta": self.robots_meta,
            "h1": self.h1,
            "h1_count": self.h1_count,
            "h2_count": self.h2_count,
            "h3_count": self.h3_count,
            "word_count": self.word_count,
            "links_internal": self.links_internal,
            "links_external": self.links_external,
            "images_total": self.images_total,
            "images_missing_alt": self.images_missing_alt,
            "jsonld_types": self.jsonld_types,
            "errors": self.errors,
        }
