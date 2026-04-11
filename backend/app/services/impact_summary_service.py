from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from typing import Any, Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.models.connections import GoogleConnectionStatus
from app.services.google_connections import get_google_status
from app.services.mongo import get_db
from app.services.utils import parse_datetime_optional, validate_object_id, utc_now, with_id

_WINDOW_DAYS = max(7, int(os.getenv("GSC_IMPACT_WINDOW_DAYS", "14")))
_CACHE_TTL_HOURS = max(1, int(os.getenv("GSC_IMPACT_CACHE_TTL_HOURS", "24")))
_MIN_BEFORE_CLICKS = max(1, int(os.getenv("GSC_IMPACT_MIN_BEFORE_CLICKS", "50")))
_MIN_MEASURED_PAGES = max(1, int(os.getenv("GSC_IMPACT_MIN_MEASURED_PAGES", "3")))
_SMALL_SAMPLE_MAX = max(_MIN_MEASURED_PAGES, int(os.getenv("GSC_IMPACT_SMALL_SAMPLE_MAX", "4")))
_MAX_TOP_GAINS = 3


MetricDoc = dict[str, float | None]


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _executions_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["action_executions"]


def _history_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_history"]


def _summaries_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["impact_summaries"]


def _utc_now() -> datetime:
    return utc_now()


def _parse_iso_date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _round(value: float | None, digits: int = 1) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _empty_payload(*, status: str, connected: bool, syncing: bool, data_through_date: date | None = None, message: str | None = None) -> dict[str, Any]:
    return {
        "enabled": True,
        "connected": connected,
        "syncing": syncing,
        "status": status,
        "window_days": _WINDOW_DAYS,
        "data_through_date": data_through_date.isoformat() if data_through_date else None,
        "computed_at": None,
        "message": message,
        "small_sample": False,
        "summary": None,
        "top_gains": [],
        "measured_pages_count": 0,
        "pending_measurement_count": 0,
    }


def _is_gsc_connected(status: dict[str, Any]) -> bool:
    connection_status = str(status.get("status") or "")
    if not bool(status.get("gsc_property_url")):
        return False
    return connection_status not in {
        GoogleConnectionStatus.NOT_CONNECTED.value,
        GoogleConnectionStatus.REVOKED.value,
    }


def _latest_active_executions(*, project_id: str, db: Optional[Database] = None) -> list[dict[str, Any]]:
    pipeline = [
        {
            "$match": {
                "project_id": project_id,
                "status": "APPLIED",
                "applied_at": {"$ne": None},
                "$or": [{"rolled_back_at": None}, {"rolled_back_at": {"$exists": False}}],
            }
        },
        {"$sort": {"page_id": 1, "applied_at": -1, "updated_at": -1, "created_at": -1}},
        {"$group": {"_id": "$page_id", "execution": {"$first": "$$ROOT"}}},
        {"$replaceRoot": {"newRoot": "$execution"}},
    ]
    return list(_executions_col(db).aggregate(pipeline))


def _get_data_through_date(*, project_id: str, db: Optional[Database] = None) -> date | None:
    doc = _history_col(db).find_one({"project_id": project_id}, {"date": 1}, sort=[("date", DESCENDING)])
    if not doc:
        return None
    return _parse_iso_date(doc.get("date"))


def _load_history_map(
    *,
    project_id: str,
    page_ids: list[str],
    start_date: date,
    end_date: date,
    db: Optional[Database] = None,
) -> dict[str, dict[str, MetricDoc]]:
    if not page_ids:
        return {}
    history: dict[str, dict[str, MetricDoc]] = {page_id: {} for page_id in page_ids}
    cursor = _history_col(db).find(
        {
            "project_id": project_id,
            "page_id": {"$in": page_ids},
            "date": {"$gte": start_date.isoformat(), "$lte": end_date.isoformat()},
        },
        {"page_id": 1, "date": 1, "clicks": 1, "impressions": 1, "position": 1},
    )
    for doc in cursor:
        page_id = str(doc.get("page_id") or "")
        day_key = str(doc.get("date") or "")
        if not page_id or not day_key:
            continue
        clicks = float(doc.get("clicks") or 0.0)
        impressions = float(doc.get("impressions") or 0.0)
        position_value = doc.get("position")
        position = float(position_value) if isinstance(position_value, (int, float)) else None
        history.setdefault(page_id, {})[day_key] = {
            "clicks": clicks,
            "impressions": impressions,
            "position": position,
        }
    return history


def _sum_metrics(history: dict[str, MetricDoc], *, start_date: date, end_date: date) -> dict[str, float | None]:
    clicks = 0.0
    impressions = 0.0
    weighted_position_sum = 0.0
    current = start_date
    while current <= end_date:
        day = history.get(current.isoformat())
        if day:
            day_clicks = float(day.get("clicks") or 0.0)
            day_impressions = float(day.get("impressions") or 0.0)
            clicks += day_clicks
            impressions += day_impressions
            position = day.get("position")
            if isinstance(position, (int, float)) and day_impressions > 0:
                weighted_position_sum += float(position) * day_impressions
        current += timedelta(days=1)
    ctr = (clicks / impressions) if impressions > 0 else 0.0
    position = (weighted_position_sum / impressions) if impressions > 0 and weighted_position_sum > 0 else None
    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": ctr,
        "position": position,
        "weighted_position_sum": weighted_position_sum,
    }


def _compute_project_summary(pages: list[dict[str, Any]]) -> dict[str, Any]:
    before_clicks = sum(float(page["before"]["clicks"]) for page in pages)
    after_clicks = sum(float(page["after"]["clicks"]) for page in pages)
    before_impressions = sum(float(page["before"]["impressions"]) for page in pages)
    after_impressions = sum(float(page["after"]["impressions"]) for page in pages)
    before_weighted_position_sum = sum(float(page["before"]["weighted_position_sum"]) for page in pages)
    after_weighted_position_sum = sum(float(page["after"]["weighted_position_sum"]) for page in pages)

    clicks_delta_abs = after_clicks - before_clicks
    impressions_delta_abs = after_impressions - before_impressions
    clicks_delta_pct = (clicks_delta_abs / before_clicks * 100.0) if before_clicks > 0 else None
    impressions_delta_pct = (impressions_delta_abs / before_impressions * 100.0) if before_impressions > 0 else None
    before_ctr = (before_clicks / before_impressions) if before_impressions > 0 else 0.0
    after_ctr = (after_clicks / after_impressions) if after_impressions > 0 else 0.0
    ctr_delta_points = (after_ctr - before_ctr) * 100.0
    before_position = (before_weighted_position_sum / before_impressions) if before_impressions > 0 and before_weighted_position_sum > 0 else None
    after_position = (after_weighted_position_sum / after_impressions) if after_impressions > 0 and after_weighted_position_sum > 0 else None
    position_improvement = None
    if before_position is not None and after_position is not None:
        position_improvement = before_position - after_position

    return {
        "clicks_delta_abs": int(round(clicks_delta_abs)),
        "clicks_delta_pct": _round(clicks_delta_pct),
        "impressions_delta_abs": int(round(impressions_delta_abs)),
        "impressions_delta_pct": _round(impressions_delta_pct),
        "ctr_delta_points": _round(ctr_delta_points, 2),
        "position_improvement": _round(position_improvement, 2),
    }


def _build_top_gains(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    winners = [page for page in pages if int(page["clicks_delta_abs"]) > 0]
    winners.sort(
        key=lambda item: (
            int(item["clicks_delta_abs"]),
            float(item.get("clicks_delta_pct") or 0.0),
            int(item["impressions_delta_abs"]),
        ),
        reverse=True,
    )
    top_gains: list[dict[str, Any]] = []
    for page in winners[:_MAX_TOP_GAINS]:
        top_gains.append(
            {
                "page_id": page["page_id"],
                "url": page["url"],
                "clicks_delta_abs": int(page["clicks_delta_abs"]),
                "clicks_delta_pct": _round(page.get("clicks_delta_pct")),
                "impressions_delta_abs": int(page["impressions_delta_abs"]),
                "published_at": page["published_at"],
                "action_types": [page["action_type"]] if page.get("action_type") else [],
            }
        )
    return top_gains


def _persist_summary(
    *,
    project_id: str,
    payload: dict[str, Any],
    google_status: dict[str, Any],
    latest_applied_at: datetime | None,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    computed_at = _utc_now()
    doc = _summaries_col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "project_id": project_id,
                **payload,
                "computed_at": computed_at,
                "expires_at": computed_at + timedelta(hours=_CACHE_TTL_HOURS),
                "updated_at": computed_at,
                "last_sync_at": google_status.get("last_sync_at"),
                "latest_applied_at": latest_applied_at,
            },
            "$setOnInsert": {"created_at": computed_at},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _summary_payload(with_id(doc))


def build_measured_impact_summary(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    google_status = get_google_status(project_id, db=db)
    connected = _is_gsc_connected(google_status)
    syncing = bool(google_status.get("syncing"))
    if not connected:
        return _empty_payload(
            status="not_connected",
            connected=False,
            syncing=syncing,
            message="Connect Google Search Console to unlock measured clicks, impressions, and post-publish impact tracking.",
        )

    data_through_date = _get_data_through_date(project_id=project_id, db=db)
    if data_through_date is None:
        return _persist_summary(
            project_id=project_id,
            payload=_empty_payload(
                status="collecting" if syncing else "not_ready",
                connected=True,
                syncing=syncing,
                message=(
                    "Google Search Console data is syncing for this project."
                    if syncing
                    else "Measured impact will appear once Google Search Console data has been synced for this project."
                ),
            ),
            google_status=google_status,
            latest_applied_at=None,
            db=db,
        )

    latest_executions = _latest_active_executions(project_id=project_id, db=db)
    applied_timestamps = [
        parsed
        for parsed in (parse_datetime_optional(exec_doc.get("applied_at")) for exec_doc in latest_executions)
        if parsed is not None
    ]
    latest_applied_at = max(applied_timestamps, default=None)
    if not latest_executions:
        return _persist_summary(
            project_id=project_id,
            payload=_empty_payload(
                status="not_ready",
                connected=True,
                syncing=syncing,
                data_through_date=data_through_date,
                message="Measured impact will appear after SmartGEO changes are published and collect enough search data.",
            ),
            google_status=google_status,
            latest_applied_at=latest_applied_at,
            db=db,
        )

    eligible_executions: list[dict[str, Any]] = []
    pending_measurement_count = 0
    max_complete_apply_date = data_through_date - timedelta(days=_WINDOW_DAYS)
    for execution in latest_executions:
        applied_at = parse_datetime_optional(execution.get("applied_at"))
        if applied_at is None:
            continue
        applied_date = applied_at.astimezone(UTC).date()
        if applied_date > max_complete_apply_date:
            pending_measurement_count += 1
            continue
        execution["applied_date"] = applied_date
        eligible_executions.append(execution)

    if not eligible_executions:
        return _persist_summary(
            project_id=project_id,
            payload={
                **_empty_payload(
                    status="collecting" if pending_measurement_count > 0 or syncing else "not_ready",
                    connected=True,
                    syncing=syncing,
                    data_through_date=data_through_date,
                    message=(
                        f"{pending_measurement_count} recently published page(s) are still collecting post-publish data."
                        if pending_measurement_count > 0
                        else "Measured impact needs more published pages with enough post-publish history."
                    ),
                ),
                "pending_measurement_count": pending_measurement_count,
            },
            google_status=google_status,
            latest_applied_at=latest_applied_at,
            db=db,
        )

    min_history_date = min(exec_doc["applied_date"] - timedelta(days=_WINDOW_DAYS) for exec_doc in eligible_executions)
    max_history_date = max(exec_doc["applied_date"] + timedelta(days=_WINDOW_DAYS) for exec_doc in eligible_executions)
    page_ids = [str(exec_doc.get("page_id") or "") for exec_doc in eligible_executions if str(exec_doc.get("page_id") or "")]
    history_map = _load_history_map(
        project_id=project_id,
        page_ids=page_ids,
        start_date=min_history_date,
        end_date=max_history_date,
        db=db,
    )

    measured_pages: list[dict[str, Any]] = []
    for execution in eligible_executions:
        page_id = str(execution.get("page_id") or "")
        page_history = history_map.get(page_id, {})
        applied_date = execution["applied_date"]
        before = _sum_metrics(page_history, start_date=applied_date - timedelta(days=_WINDOW_DAYS), end_date=applied_date - timedelta(days=1))
        if float(before["clicks"] or 0.0) < _MIN_BEFORE_CLICKS:
            continue
        after = _sum_metrics(page_history, start_date=applied_date + timedelta(days=1), end_date=applied_date + timedelta(days=_WINDOW_DAYS))
        before_clicks = float(before["clicks"] or 0.0)
        after_clicks = float(after["clicks"] or 0.0)
        before_impressions = float(before["impressions"] or 0.0)
        after_impressions = float(after["impressions"] or 0.0)
        clicks_delta_abs = after_clicks - before_clicks
        impressions_delta_abs = after_impressions - before_impressions
        clicks_delta_pct = (clicks_delta_abs / before_clicks * 100.0) if before_clicks > 0 else None
        measured_pages.append(
            {
                "page_id": page_id,
                "url": str(execution.get("url") or ""),
                "published_at": (
                    parse_datetime_optional(execution.get("applied_at")).isoformat()
                    if parse_datetime_optional(execution.get("applied_at")) is not None
                    else None
                ),
                "action_type": str(execution.get("action_type") or ""),
                "before": before,
                "after": after,
                "clicks_delta_abs": int(round(clicks_delta_abs)),
                "clicks_delta_pct": _round(clicks_delta_pct),
                "impressions_delta_abs": int(round(impressions_delta_abs)),
            }
        )

    measured_pages_count = len(measured_pages)
    if measured_pages_count < _MIN_MEASURED_PAGES:
        return _persist_summary(
            project_id=project_id,
            payload={
                **_empty_payload(
                    status="collecting" if pending_measurement_count > 0 or syncing else "not_ready",
                    connected=True,
                    syncing=syncing,
                    data_through_date=data_through_date,
                    message=(
                        f"{pending_measurement_count} recently published page(s) are still collecting post-publish data."
                        if pending_measurement_count > 0
                        else "Measured impact needs more published pages with a stable pre-publish baseline."
                    ),
                ),
                "measured_pages_count": measured_pages_count,
                "pending_measurement_count": pending_measurement_count,
            },
            google_status=google_status,
            latest_applied_at=latest_applied_at,
            db=db,
        )

    payload = {
        "enabled": True,
        "connected": True,
        "syncing": syncing,
        "status": "ready",
        "window_days": _WINDOW_DAYS,
        "data_through_date": data_through_date.isoformat(),
        "computed_at": None,
        "message": None,
        "small_sample": measured_pages_count <= _SMALL_SAMPLE_MAX,
        "summary": _compute_project_summary(measured_pages),
        "top_gains": _build_top_gains(measured_pages),
        "measured_pages_count": measured_pages_count,
        "pending_measurement_count": pending_measurement_count,
    }
    return _persist_summary(
        project_id=project_id,
        payload=payload,
        google_status=google_status,
        latest_applied_at=latest_applied_at,
        db=db,
    )


def _summary_payload(doc: dict[str, Any] | None) -> dict[str, Any]:
    if not doc:
        return _empty_payload(status="not_ready", connected=False, syncing=False)
    return {
        "enabled": True,
        "connected": bool(doc.get("connected", False)),
        "syncing": bool(doc.get("syncing", False)),
        "status": str(doc.get("status") or "not_ready"),
        "window_days": int(doc.get("window_days") or _WINDOW_DAYS),
        "data_through_date": doc.get("data_through_date"),
        "computed_at": doc.get("computed_at"),
        "message": doc.get("message"),
        "small_sample": bool(doc.get("small_sample", False)),
        "summary": doc.get("summary"),
        "top_gains": list(doc.get("top_gains") or []),
        "measured_pages_count": int(doc.get("measured_pages_count") or 0),
        "pending_measurement_count": int(doc.get("pending_measurement_count") or 0),
    }


def _summary_is_stale(*, project_id: str, summary: dict[str, Any], google_status: dict[str, Any], db: Optional[Database] = None) -> bool:
    computed_at = parse_datetime_optional(summary.get("computed_at"))
    if computed_at is None:
        return True
    expires_at = parse_datetime_optional(summary.get("expires_at"))
    now = _utc_now()
    if expires_at is not None and expires_at <= now:
        return True
    elif expires_at is None and computed_at <= now - timedelta(hours=_CACHE_TTL_HOURS):
        return True

    last_sync_at = parse_datetime_optional(google_status.get("last_sync_at"))
    if last_sync_at is not None and last_sync_at > computed_at:
        return True

    latest_execution = _executions_col(db).find_one(
        {
            "project_id": project_id,
            "status": "APPLIED",
            "applied_at": {"$ne": None},
            "$or": [{"rolled_back_at": None}, {"rolled_back_at": {"$exists": False}}],
        },
        {"applied_at": 1},
        sort=[("applied_at", DESCENDING)],
    )
    latest_applied_at = parse_datetime_optional((latest_execution or {}).get("applied_at"))
    return latest_applied_at is not None and latest_applied_at > computed_at


def get_measured_impact_summary(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    google_status = get_google_status(project_id, db=db)
    connected = _is_gsc_connected(google_status)
    if not connected:
        return build_measured_impact_summary(project_id=project_id, db=db)

    summary_doc = _summaries_col(db).find_one({"project_id": project_id})
    if summary_doc and not _summary_is_stale(project_id=project_id, summary=summary_doc, google_status=google_status, db=db):
        return _summary_payload(with_id(summary_doc))
    return build_measured_impact_summary(project_id=project_id, db=db)


def get_overview_measured_impact_state(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    return get_measured_impact_summary(project_id=project_id, db=db)
