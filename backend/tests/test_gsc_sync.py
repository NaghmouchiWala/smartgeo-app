from __future__ import annotations

from datetime import date, datetime, timezone

from bson import ObjectId

from app.services.gsc_sync import sync_gsc_metrics_for_project
from app.services.mongo import close_client, get_db


def _insert_page(*, db, project_id: str, page_id: str, url: str) -> None:
    now = datetime.now(timezone.utc)
    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": url,
            "created_at": now,
            "updated_at": now,
        }
    )


def test_gsc_sync_writes_daily_history_and_latest_28d(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_page(db=db, project_id=project_id, page_id=page_id, url="https://example.com/services")

    rows = [
        {"keys": ["https://example.com/services", "2026-01-01"], "clicks": 100, "impressions": 1000, "position": 10.0},
        {"keys": ["https://example.com/services", "2026-02-01"], "clicks": 4, "impressions": 40, "position": 2.0},
        {"keys": ["https://example.com/services", "2026-02-01"], "clicks": 6, "impressions": 60, "position": 4.0},
        {"keys": ["https://example.com/services", "2026-02-02"], "clicks": 5, "impressions": 50, "position": 3.0},
        {"keys": ["https://example.com/unmatched", "2026-02-02"], "clicks": 1, "impressions": 10, "position": 9.0},
    ]

    def _fake_query(**kwargs):
        chunk_start = kwargs["start_date"]
        chunk_end = kwargs["end_date"]
        start_row = int(kwargs.get("start_row") or 0)
        row_limit = int(kwargs.get("row_limit") or 1000)
        assert kwargs["dimensions"] == ["page", "date"]
        matching = [
            row
            for row in rows
            if chunk_start <= date.fromisoformat(row["keys"][1]) <= chunk_end
        ]
        return matching[start_row : start_row + row_limit]

    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", _fake_query)

    result = sync_gsc_metrics_for_project(
        project_id=project_id,
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=None,
        scopes=["scope-a"],
        property_url="https://example.com/",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 2, 10),
        row_limit=1000,
        db=db,
    )

    assert result["rows_fetched"] == 5
    assert result["pages_matched"] == 1
    assert result["pages_updated"] == 1
    assert result["history_points_written"] == 3
    assert "https://example.com/unmatched" in result["unmatched_urls"]

    history_docs = list(db["gsc_metrics_history"].find({"project_id": project_id, "page_id": page_id}).sort("date", 1))
    assert [doc["date"] for doc in history_docs] == ["2026-01-01", "2026-02-01", "2026-02-02"]
    feb1 = history_docs[1]
    assert feb1["clicks"] == 10.0
    assert feb1["impressions"] == 100.0
    assert round(feb1["ctr"], 4) == 0.1
    assert round(feb1["position"], 4) == 3.2

    latest = db["gsc_metrics_latest"].find_one({"project_id": project_id, "page_id": page_id})
    assert latest is not None
    # Latest must stay a rolling aggregate for dashboard compatibility, not a single-day point.
    assert latest["clicks"] == 15.0
    assert latest["impressions"] == 150.0
    assert round(latest["ctr"], 4) == 0.1
    assert round(latest["position"], 4) == round((3.2 * 100.0 + 3.0 * 50.0) / 150.0, 4)
    assert latest["window_start_date"] == "2026-01-14"
    assert latest["window_end_date"] == "2026-02-10"


def test_gsc_sync_matches_when_gsc_url_contains_query_params(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_page(db=db, project_id=project_id, page_id=page_id, url="https://example.com/contact")

    rows = [
        {
            "keys": ["https://example.com/contact?srsltid=abc123&utm_source=gsc", "2026-01-20"],
            "clicks": 3,
            "impressions": 30,
            "position": 7.0,
        }
    ]

    def _fake_query(**kwargs):
        chunk_start = kwargs["start_date"]
        chunk_end = kwargs["end_date"]
        start_row = int(kwargs.get("start_row") or 0)
        matching = [
            row
            for row in rows
            if chunk_start <= date.fromisoformat(row["keys"][1]) <= chunk_end
        ]
        return matching if start_row == 0 else []

    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", _fake_query)

    result = sync_gsc_metrics_for_project(
        project_id=project_id,
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=None,
        scopes=["scope-a"],
        property_url="https://example.com/",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        row_limit=1000,
        db=db,
    )

    assert result["rows_fetched"] == 1
    assert result["pages_matched"] == 1
    assert result["pages_updated"] == 1
    assert result["unmatched_urls"] == []

    history = db["gsc_metrics_history"].find_one(
        {"project_id": project_id, "page_id": page_id, "date": "2026-01-20"}
    )
    assert history is not None
    assert history["clicks"] == 3.0
    assert history["impressions"] == 30.0


def test_gsc_sync_matches_non_root_trailing_slash_variants(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_page(db=db, project_id=project_id, page_id=page_id, url="https://example.com/category/product")

    rows = [
        {
            "keys": ["https://example.com/category/product/", "2026-01-20"],
            "clicks": 8,
            "impressions": 80,
            "position": 3.0,
        }
    ]

    def _fake_query(**kwargs):
        chunk_start = kwargs["start_date"]
        chunk_end = kwargs["end_date"]
        start_row = int(kwargs.get("start_row") or 0)
        matching = [
            row
            for row in rows
            if chunk_start <= date.fromisoformat(row["keys"][1]) <= chunk_end
        ]
        return matching if start_row == 0 else []

    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", _fake_query)

    result = sync_gsc_metrics_for_project(
        project_id=project_id,
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=None,
        scopes=["scope-a"],
        property_url="https://example.com/",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
        row_limit=1000,
        db=db,
    )

    assert result["rows_fetched"] == 1
    assert result["pages_matched"] == 1
    assert result["pages_updated"] == 1
    assert result["unmatched_urls"] == []

    history = db["gsc_metrics_history"].find_one({"project_id": project_id, "page_id": page_id, "date": "2026-01-20"})
    assert history is not None
    assert history["clicks"] == 8.0
    assert history["impressions"] == 80.0


def test_gsc_sync_chunks_dates_and_paginates_rows(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_page(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage")

    rows = [
        {"keys": ["https://example.com/storage", "2026-01-01"], "clicks": 1, "impressions": 10, "position": 5.0},
        {"keys": ["https://example.com/storage", "2026-01-02"], "clicks": 2, "impressions": 20, "position": 4.0},
        {"keys": ["https://example.com/storage", "2026-01-08"], "clicks": 3, "impressions": 30, "position": 3.0},
    ]
    calls: list[tuple[date, date, int, list[str]]] = []

    def _fake_query(**kwargs):
        chunk_start = kwargs["start_date"]
        chunk_end = kwargs["end_date"]
        start_row = int(kwargs.get("start_row") or 0)
        row_limit = int(kwargs.get("row_limit") or 1000)
        dims = list(kwargs.get("dimensions") or [])
        calls.append((chunk_start, chunk_end, start_row, dims))
        matching = [
            row
            for row in rows
            if chunk_start <= date.fromisoformat(row["keys"][1]) <= chunk_end
        ]
        return matching[start_row : start_row + row_limit]

    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", _fake_query)

    result = sync_gsc_metrics_for_project(
        project_id=project_id,
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiry=None,
        scopes=["scope-a"],
        property_url="https://example.com/",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 10),
        row_limit=1,
        db=db,
    )

    assert result["rows_fetched"] == 3
    # Two date chunks: Jan 1-7 and Jan 8-10. Pagination should call startRow 0 and 1 on the first chunk.
    assert (date(2026, 1, 1), date(2026, 1, 7), 0, ["page", "date"]) in calls
    assert (date(2026, 1, 1), date(2026, 1, 7), 1, ["page", "date"]) in calls
    assert (date(2026, 1, 8), date(2026, 1, 10), 0, ["page", "date"]) in calls
    assert result["chunks_processed"] == 2
