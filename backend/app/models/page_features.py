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
    project_id: str

    extracted_at: datetime = field(default_factory=utc_now)
    parser_version: str = "1.4"  # V2 enrichment bump

    # Must-have technical signals (cheap)
    html_lang: str | None = None
    charset: str | None = None
    viewport: str | None = None
    og_tags_count: int = 0
    twitter_tags_count: int = 0
    og_image: str | None = None
    twitter_image: str | None = None
    primary_image_url: str | None = None

    # Core SEO features
    title: str | None = None
    title_length: int = 0

    meta_description: str | None = None
    meta_description_length: int = 0

    canonical: str | None = None
    canonical_normalized: str | None = None
    page_url_normalized: str | None = None
    robots_meta: str | None = None

    h1: str | None = None
    h1_count: int = 0
    h2_count: int = 0
    h3_count: int = 0

    word_count: int = 0

    links_internal: int = 0
    links_external: int = 0
    links_javascript_only: int = 0
    links_images_missing_alt: int = 0
    link_image_alt_gaps: list[dict] = field(default_factory=list)
    internal_inlinks: int = 0
    internal_outlinks: int = 0
    inlinks_count: int = 0
    outlinks_count: int = 0
    internal_link_source_candidates: list[dict] = field(default_factory=list)
    internal_link_target_candidates: list[dict] = field(default_factory=list)

    images_total: int = 0
    images_missing_alt: int = 0

    jsonld_types: list[str] = field(default_factory=list)
    jsonld_contexts: list[str] = field(default_factory=list)
    jsonld_items_count: int = 0
    jsonld_objects: list[dict] = field(default_factory=list)

    # Crawl/extraction reliability metadata.
    snapshot_quality: dict[str, Any] = field(default_factory=dict)
    fetch_backend: str | None = None
    render_required: bool = False
    thin_html: bool = False
    gibberish_score: float = 0.0
    core_signal_count: int = 0
    html_sha256: str | None = None
    error_snapshot: bool = False

    # Normalized page type used by audit/actions/dashboard.
    page_type: str | None = None
    page_type_source: str | None = None
    page_type_confirmed: bool = False
    page_type_confidence: float = 0.0

    # Flags (useful for scoring later)
    title_missing: bool = False
    meta_description_missing: bool = False
    multiple_h1: bool = False

    errors: list[str] = field(default_factory=list)

    def to_mongo(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id,
            "url": self.url,
            "project_id": self.project_id,
            "extracted_at": self.extracted_at,
            "parser_version": self.parser_version,

            "html_lang": self.html_lang,
            "charset": self.charset,
            "viewport": self.viewport,
            "og_tags_count": self.og_tags_count,
            "twitter_tags_count": self.twitter_tags_count,
            "og_image": self.og_image,
            "twitter_image": self.twitter_image,
            "primary_image_url": self.primary_image_url,

            "title": self.title,
            "title_length": self.title_length,
            "meta_description": self.meta_description,
            "meta_description_length": self.meta_description_length,
            "canonical": self.canonical,
            "canonical_normalized": self.canonical_normalized,
            "page_url_normalized": self.page_url_normalized,
            "robots_meta": self.robots_meta,
            "h1": self.h1,
            "h1_count": self.h1_count,
            "h2_count": self.h2_count,
            "h3_count": self.h3_count,
            "word_count": self.word_count,
            "links_internal": self.links_internal,
            "links_external": self.links_external,
            "links_javascript_only": self.links_javascript_only,
            "links_images_missing_alt": self.links_images_missing_alt,
            "link_image_alt_gaps": self.link_image_alt_gaps,
            "internal_inlinks": self.internal_inlinks,
            "internal_outlinks": self.internal_outlinks,
            "inlinks_count": self.inlinks_count,
            "outlinks_count": self.outlinks_count,
            "internal_link_source_candidates": self.internal_link_source_candidates,
            "internal_link_target_candidates": self.internal_link_target_candidates,
            "images_total": self.images_total,
            "images_missing_alt": self.images_missing_alt,
            "jsonld_types": self.jsonld_types,
            "jsonld_contexts": self.jsonld_contexts,
            "jsonld_items_count": self.jsonld_items_count,
            "jsonld_objects": self.jsonld_objects,
            "snapshot_quality": self.snapshot_quality,
            "fetch_backend": self.fetch_backend,
            "render_required": self.render_required,
            "thin_html": self.thin_html,
            "gibberish_score": self.gibberish_score,
            "core_signal_count": self.core_signal_count,
            "html_sha256": self.html_sha256,
            "error_snapshot": self.error_snapshot,
            "page_type": self.page_type,
            "page_type_source": self.page_type_source,
            "page_type_confirmed": self.page_type_confirmed,
            "page_type_confidence": self.page_type_confidence,

            "title_missing": self.title_missing,
            "meta_description_missing": self.meta_description_missing,
            "multiple_h1": self.multiple_h1,

            "errors": self.errors,
        }
