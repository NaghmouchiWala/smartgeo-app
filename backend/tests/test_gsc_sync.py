from __future__ import annotations

from datetime import date, datetime, timezone

from bson import ObjectId

from app.services.gsc_sync import sync_gsc_metrics_for_project
from app.services.mongo import close_client, get_db


def test_gsc_sync_aggregates_rows_and_updates_project_pages(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/services",
            "created_at": now,
            "updated_at": now,
        }
    )

    rows = [
        {"keys": ["https://example.com/services"], "clicks": 10, "impressions": 100, "position": 2.0},
        {"keys": ["https://example.com/services"], "clicks": 5, "impressions": 50, "position": 4.0},
        {"keys": ["https://example.com/unmatched"], "clicks": 2, "impressions": 20, "position": 8.0},
    ]
    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", lambda **_kwargs: rows)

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

    assert result["rows_fetched"] == 3
    assert result["pages_matched"] == 1
    assert result["pages_updated"] == 1
    assert "https://example.com/unmatched" in result["unmatched_urls"]

    latest = db["gsc_metrics_latest"].find_one({"project_id": project_id, "page_id": page_id})
    assert latest is not None
    assert latest["clicks"] == 15.0
    assert latest["impressions"] == 150.0
    assert round(latest["ctr"], 4) == 0.1
    assert round(latest["position"], 4) == round((2.0 * 100.0 + 4.0 * 50.0) / 150.0, 4)


def test_gsc_sync_matches_when_gsc_url_contains_query_params(test_env, monkeypatch):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)

    db["pages"].insert_one(
        {
            "_id": ObjectId(page_id),
            "project_id": project_id,
            "url": "https://example.com/contact",
            "created_at": now,
            "updated_at": now,
        }
    )

    rows = [
        {
            "keys": ["https://example.com/contact?srsltid=abc123&utm_source=gsc"],
            "clicks": 3,
            "impressions": 30,
            "position": 7.0,
        }
    ]
    monkeypatch.setattr("app.services.gsc_sync.query_gsc_rows", lambda **_kwargs: rows)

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

    latest = db["gsc_metrics_latest"].find_one({"project_id": project_id, "page_id": page_id})
    assert latest is not None
    assert latest["clicks"] == 3.0
    assert latest["impressions"] == 30.0
