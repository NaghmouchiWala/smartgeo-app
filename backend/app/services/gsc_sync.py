from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from pymongo.database import Database

from app.services.google_oauth import query_gsc_rows
from app.services.gsc import upsert_gsc_metrics_for_page
from app.services.mongo import get_db
from app.services.utils import normalize_url, validate_object_id


@dataclass
class _AggregatedMetrics:
    url: str
    clicks: float = 0.0
    impressions: float = 0.0
    weighted_position_sum: float = 0.0

    def add(self, *, clicks: float, impressions: float, position: float | None) -> None:
        self.clicks += clicks
        self.impressions += impressions
        if position is not None and impressions > 0:
            self.weighted_position_sum += position * impressions

    @property
    def ctr(self) -> float:
        if self.impressions <= 0:
            return 0.0
        return self.clicks / self.impressions

    @property
    def position(self) -> float | None:
        if self.impressions <= 0:
            return None
        return self.weighted_position_sum / self.impressions if self.weighted_position_sum > 0 else None


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _parse_row_metrics(row: dict[str, Any]) -> tuple[str | None, float, float, float | None]:
    keys = row.get("keys") or []
    page_url = keys[0] if isinstance(keys, list) and keys else None
    clicks = float(row.get("clicks") or 0.0)
    impressions = float(row.get("impressions") or 0.0)
    position_raw = row.get("position")
    position = float(position_raw) if position_raw is not None else None
    return page_url, clicks, impressions, position


def _strip_query_and_fragment(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, "", ""))


def _project_pages_url_map(*, project_id: str, db: Optional[Database] = None) -> dict[str, dict[str, str]]:
    page_map: dict[str, dict[str, str]] = {}
    for doc in _db(db)["pages"].find({"project_id": project_id}, {"_id": 1, "url": 1}):
        raw_url = str(doc.get("url") or "")
        if not raw_url:
            continue
        page_info = {"page_id": str(doc["_id"]), "url": raw_url}
        normalized = normalize_url(raw_url)
        page_map.setdefault(normalized, page_info)
        page_map.setdefault(_strip_query_and_fragment(normalized), page_info)
    return page_map


def sync_gsc_metrics_for_project(
    *,
    project_id: str,
    access_token: str,
    refresh_token: str | None,
    token_expiry,
    scopes: list[str] | None,
    property_url: str,
    start_date: date | None = None,
    end_date: date | None = None,
    row_limit: int = 1000,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    end = end_date or date.today()
    start = start_date or (end - timedelta(days=28))

    rows = query_gsc_rows(
        access_token=access_token,
        refresh_token=refresh_token,
        token_expiry=token_expiry,
        scopes=scopes,
        property_url=property_url,
        start_date=start,
        end_date=end,
        row_limit=row_limit,
    )

    aggregated: dict[str, _AggregatedMetrics] = {}
    for row in rows:
        page_url, clicks, impressions, position = _parse_row_metrics(row)
        if not page_url:
            continue
        normalized = normalize_url(str(page_url))
        bucket = aggregated.get(normalized)
        if bucket is None:
            bucket = _AggregatedMetrics(url=normalized)
            aggregated[normalized] = bucket
        bucket.add(clicks=clicks, impressions=impressions, position=position)

    page_map = _project_pages_url_map(project_id=project_id, db=db)
    pages_updated = 0
    pages_matched = 0
    unmatched_urls: list[str] = []

    for normalized_url, metrics in aggregated.items():
        page_info = page_map.get(normalized_url)
        if page_info is None:
            page_info = page_map.get(_strip_query_and_fragment(normalized_url))
        if page_info is None:
            unmatched_urls.append(normalized_url)
            continue
        pages_matched += 1
        upsert_gsc_metrics_for_page(
            page_id=page_info["page_id"],
            url=page_info["url"],
            project_id=project_id,
            clicks=metrics.clicks,
            impressions=metrics.impressions,
            ctr=metrics.ctr,
            position=metrics.position,
            metrics_date=end,
            db=db,
        )
        pages_updated += 1

    return {
        "rows_fetched": len(rows),
        "pages_matched": pages_matched,
        "pages_updated": pages_updated,
        "unmatched_urls": unmatched_urls[:200],
        "start_date": start,
        "end_date": end,
    }
