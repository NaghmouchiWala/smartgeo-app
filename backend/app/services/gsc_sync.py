from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from time import sleep
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from pymongo.database import Database

from app.services.google_oauth import query_gsc_rows
from app.services.gsc import (
    LATEST_WINDOW_DAYS,
    rebuild_gsc_latest_for_project,
    upsert_gsc_history_for_page_day,
)
from app.services.mongo import get_db
from app.services.utils import get_logger, normalize_url, validate_object_id


logger = get_logger(__name__)

GSC_SYNC_DEFAULT_DAYS = 90
GSC_SYNC_CHUNK_DAYS = 7
GSC_SYNC_REQUEST_DELAY_SECONDS = 0.2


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


def _parse_row_metrics(row: dict[str, Any]) -> tuple[str | None, date | None, float, float, float | None]:
    keys = row.get("keys") or []
    page_url = keys[0] if isinstance(keys, list) and len(keys) >= 1 else None
    metrics_date = None
    if isinstance(keys, list) and len(keys) >= 2:
        try:
            metrics_date = date.fromisoformat(str(keys[1]))
        except ValueError:
            metrics_date = None
    clicks = float(row.get("clicks") or 0.0)
    impressions = float(row.get("impressions") or 0.0)
    position_raw = row.get("position")
    position = float(position_raw) if position_raw is not None else None
    return page_url, metrics_date, clicks, impressions, position


def _strip_query_and_fragment(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, "", ""))


def _without_non_root_trailing_slash(url: str) -> str:
    parsed = urlparse(url)
    if parsed.path and parsed.path != "/" and parsed.path.endswith("/"):
        return urlunparse(
            (parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), parsed.params, parsed.query, parsed.fragment)
        )
    return url


def _url_match_keys(url: str) -> list[str]:
    normalized = normalize_url(url)
    candidates = [
        normalized,
        _strip_query_and_fragment(normalized),
        _without_non_root_trailing_slash(normalized),
        _without_non_root_trailing_slash(_strip_query_and_fragment(normalized)),
    ]
    keys: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if candidate and candidate not in seen:
            seen.add(candidate)
            keys.append(candidate)
    return keys


def _project_pages_url_map(*, project_id: str, db: Optional[Database] = None) -> dict[str, dict[str, str]]:
    page_map: dict[str, dict[str, str]] = {}
    for doc in _db(db)["pages"].find({"project_id": project_id}, {"_id": 1, "url": 1}):
        raw_url = str(doc.get("url") or "")
        if not raw_url:
            continue
        page_info = {"page_id": str(doc["_id"]), "url": raw_url}
        for match_key in _url_match_keys(raw_url):
            page_map.setdefault(match_key, page_info)
    return page_map


def _date_chunks(*, start: date, end: date, chunk_days: int = GSC_SYNC_CHUNK_DAYS) -> list[tuple[date, date]]:
    chunks: list[tuple[date, date]] = []
    current = start
    while current <= end:
        chunk_end = min(end, current + timedelta(days=max(1, chunk_days) - 1))
        chunks.append((current, chunk_end))
        current = chunk_end + timedelta(days=1)
    return chunks


def _fetch_gsc_chunk_rows(
    *,
    access_token: str,
    refresh_token: str | None,
    token_expiry,
    scopes: list[str] | None,
    property_url: str,
    start_date: date,
    end_date: date,
    row_limit: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    start_row = 0
    while True:
        page = query_gsc_rows(
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiry=token_expiry,
            scopes=scopes,
            property_url=property_url,
            start_date=start_date,
            end_date=end_date,
            dimensions=["page", "date"],
            row_limit=row_limit,
            start_row=start_row,
        )
        if not page:
            break
        rows.extend(page)
        if len(page) < row_limit:
            break
        start_row += row_limit
        if GSC_SYNC_REQUEST_DELAY_SECONDS > 0:
            sleep(GSC_SYNC_REQUEST_DELAY_SECONDS)
    return rows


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
    start = start_date or (end - timedelta(days=GSC_SYNC_DEFAULT_DAYS - 1))

    page_map = _project_pages_url_map(project_id=project_id, db=db)
    aggregated: dict[tuple[str, date], _AggregatedMetrics] = {}
    unmatched_urls: set[str] = set()
    rows_fetched = 0

    chunks = _date_chunks(start=start, end=end, chunk_days=GSC_SYNC_CHUNK_DAYS)
    for index, (chunk_start, chunk_end) in enumerate(chunks):
        rows = _fetch_gsc_chunk_rows(
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiry=token_expiry,
            scopes=scopes,
            property_url=property_url,
            start_date=chunk_start,
            end_date=chunk_end,
            row_limit=row_limit,
        )
        rows_fetched += len(rows)

        for row in rows:
            page_url, metrics_day, clicks, impressions, position = _parse_row_metrics(row)
            if not page_url or metrics_day is None:
                continue
            match_keys = _url_match_keys(str(page_url))
            normalized = match_keys[0]
            page_info = next((page_map[key] for key in match_keys if key in page_map), None)
            if page_info is None:
                unmatched_urls.add(normalized)
                continue

            bucket_key = (page_info["page_id"], metrics_day)
            bucket = aggregated.get(bucket_key)
            if bucket is None:
                bucket = _AggregatedMetrics(url=page_info["url"])
                aggregated[bucket_key] = bucket
            bucket.add(clicks=clicks, impressions=impressions, position=position)

        if index < len(chunks) - 1 and GSC_SYNC_REQUEST_DELAY_SECONDS > 0:
            sleep(GSC_SYNC_REQUEST_DELAY_SECONDS)

    database = _db(db)
    database["gsc_metrics_history"].delete_many({"project_id": project_id})

    matched_pages: set[str] = set()
    for (page_id, metrics_day), metrics in aggregated.items():
        matched_pages.add(page_id)
        upsert_gsc_history_for_page_day(
            page_id=page_id,
            url=metrics.url,
            project_id=project_id,
            clicks=metrics.clicks,
            impressions=metrics.impressions,
            ctr=metrics.ctr,
            position=metrics.position,
            metrics_date=metrics_day,
            db=database,
        )

    latest_result = rebuild_gsc_latest_for_project(
        project_id=project_id,
        as_of_date=end,
        lookback_days=LATEST_WINDOW_DAYS,
        db=database,
    )

    return {
        "rows_fetched": rows_fetched,
        "pages_matched": len(matched_pages),
        "pages_updated": int(latest_result.get("pages_updated") or 0),
        "history_points_written": len(aggregated),
        "chunks_processed": len(chunks),
        "unmatched_urls": sorted(unmatched_urls)[:200],
        "start_date": start,
        "end_date": end,
    }
