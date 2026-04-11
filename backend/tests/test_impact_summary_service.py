from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app.services.impact_summary_service import build_measured_impact_summary, get_measured_impact_summary
from app.services.mongo import close_client, get_db


def _insert_google_connection(*, db, project_id: str, status: str = "CONNECTED", last_sync_at: datetime | None = None) -> None:
    now = datetime.now(UTC)
    db["google_connections"].insert_one(
        {
            "project_id": project_id,
            "user_id": str(ObjectId()),
            "gsc_property_url": "https://example.com/",
            "status": status,
            "last_sync_at": last_sync_at,
            "sync_in_progress": False,
            "sync_started_at": None,
            "created_at": now,
            "updated_at": now,
        }
    )


def _insert_execution(*, db, project_id: str, page_id: str, url: str, action_type: str, applied_at: datetime) -> None:
    db["action_executions"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": url,
            "action_type": action_type,
            "execution_key": f"{project_id}:{page_id}:{action_type}:{applied_at.isoformat()}",
            "status": "APPLIED",
            "applied_at": applied_at,
            "rolled_back_at": None,
            "created_at": applied_at,
            "updated_at": applied_at,
        }
    )


def _insert_daily_history(*, db, project_id: str, page_id: str, url: str, start_day: datetime, days: int, clicks_per_day: int, impressions_per_day: int, position: float) -> None:
    for offset in range(days):
        current = (start_day + timedelta(days=offset)).date().isoformat()
        db["gsc_metrics_history"].insert_one(
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "url": url,
                "date": current,
                "clicks": float(clicks_per_day),
                "impressions": float(impressions_per_day),
                "ctr": float(clicks_per_day / impressions_per_day),
                "position": position,
                "created_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            }
        )


def test_build_measured_impact_summary_ready_with_small_sample(test_env):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    _insert_google_connection(db=db, project_id=project_id, last_sync_at=datetime(2026, 4, 5, tzinfo=UTC))

    applied_at = datetime(2026, 3, 10, tzinfo=UTC)
    pages = [
        (str(ObjectId()), "https://example.com/storage", "UPDATE_TITLE", 5, 100, 8.0, 8, 120, 6.0),
        (str(ObjectId()), "https://example.com/rugs", "UPDATE_META_DESCRIPTION", 4, 90, 7.0, 5, 95, 6.5),
        (str(ObjectId()), "https://example.com/lighting", "ADD_H1", 6, 110, 6.0, 5, 105, 6.2),
    ]
    for page_id, url, action_type, before_clicks, before_impr, before_pos, after_clicks, after_impr, after_pos in pages:
        _insert_execution(db=db, project_id=project_id, page_id=page_id, url=url, action_type=action_type, applied_at=applied_at)
        _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url=url, start_day=applied_at - timedelta(days=14), days=14, clicks_per_day=before_clicks, impressions_per_day=before_impr, position=before_pos)
        _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url=url, start_day=applied_at + timedelta(days=1), days=14, clicks_per_day=after_clicks, impressions_per_day=after_impr, position=after_pos)

    pending_page_id = str(ObjectId())
    _insert_execution(
        db=db,
        project_id=project_id,
        page_id=pending_page_id,
        url="https://example.com/new-collection",
        action_type="UPDATE_TITLE",
        applied_at=datetime(2026, 3, 28, tzinfo=UTC),
    )

    payload = build_measured_impact_summary(project_id=project_id, db=db)

    assert payload["status"] == "ready"
    assert payload["small_sample"] is True
    assert payload["measured_pages_count"] == 3
    assert payload["pending_measurement_count"] == 1
    assert payload["data_through_date"] == "2026-03-24"
    assert payload["summary"]["clicks_delta_abs"] == 42
    assert payload["summary"]["clicks_delta_pct"] == 20.0
    assert payload["summary"]["impressions_delta_abs"] == 280
    assert payload["summary"]["ctr_delta_points"] == 0.62
    assert payload["summary"]["position_improvement"] == 0.75
    assert payload["top_gains"][0]["url"] == "https://example.com/storage"
    assert payload["top_gains"][0]["clicks_delta_abs"] == 42


def test_build_measured_impact_summary_returns_not_connected_without_gsc(test_env):
    close_client()
    db = get_db()
    project_id = str(ObjectId())

    payload = build_measured_impact_summary(project_id=project_id, db=db)

    assert payload["status"] == "not_connected"
    assert payload["connected"] is False
    assert payload["message"]


def test_measured_impact_uses_latest_execution_per_page(test_env):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_google_connection(db=db, project_id=project_id, last_sync_at=datetime(2026, 4, 5, tzinfo=UTC))

    older_applied_at = datetime(2026, 3, 1, tzinfo=UTC)
    newer_applied_at = datetime(2026, 3, 28, tzinfo=UTC)
    _insert_execution(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", action_type="UPDATE_TITLE", applied_at=older_applied_at)
    _insert_execution(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", action_type="UPDATE_META_DESCRIPTION", applied_at=newer_applied_at)
    _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", start_day=older_applied_at - timedelta(days=14), days=14, clicks_per_day=5, impressions_per_day=100, position=8.0)
    _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", start_day=older_applied_at + timedelta(days=1), days=14, clicks_per_day=8, impressions_per_day=120, position=6.0)

    payload = build_measured_impact_summary(project_id=project_id, db=db)

    assert payload["status"] == "collecting"
    assert payload["pending_measurement_count"] == 1
    assert payload["measured_pages_count"] == 0


def test_get_measured_impact_summary_rebuilds_after_newer_applied_execution(test_env):
    close_client()
    db = get_db()
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    _insert_google_connection(db=db, project_id=project_id, last_sync_at=datetime(2026, 4, 5, tzinfo=UTC))

    applied_at = datetime(2026, 3, 10, tzinfo=UTC)
    _insert_execution(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", action_type="UPDATE_TITLE", applied_at=applied_at)
    _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", start_day=applied_at - timedelta(days=14), days=14, clicks_per_day=5, impressions_per_day=100, position=8.0)
    _insert_daily_history(db=db, project_id=project_id, page_id=page_id, url="https://example.com/storage", start_day=applied_at + timedelta(days=1), days=14, clicks_per_day=8, impressions_per_day=120, position=6.0)

    db["impact_summaries"].insert_one(
        {
            "project_id": project_id,
            "connected": True,
            "syncing": False,
            "status": "ready",
            "window_days": 14,
            "data_through_date": "2026-04-05",
            "summary": {"clicks_delta_abs": 1},
            "top_gains": [],
            "measured_pages_count": 3,
            "pending_measurement_count": 0,
            "small_sample": True,
            "computed_at": datetime(2026, 3, 1, tzinfo=UTC),
            "expires_at": datetime(2026, 4, 10, tzinfo=UTC),
            "updated_at": datetime(2026, 3, 1, tzinfo=UTC),
            "created_at": datetime(2026, 3, 1, tzinfo=UTC),
        }
    )

    payload = get_measured_impact_summary(project_id=project_id, db=db)

    assert payload["status"] == "not_ready"
    assert payload["summary"] is None
    assert payload["measured_pages_count"] == 1
