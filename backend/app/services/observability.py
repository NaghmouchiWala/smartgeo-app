from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional

from app.services.cms_connections import get_cms_connection
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.mongo import get_db
from app.services.utils import parse_datetime_optional, utc_now, validate_object_id


def _db(db=None):
    return db if db is not None else get_db()


def _as_aware_datetime(value: Any):
    parsed = parse_datetime_optional(value)
    return parsed


def get_project_observability_summary(*, project_id: str, db: Optional[Any] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    connection = get_cms_connection(project_id, db=database) or {}

    mode_counts = {"auto_safe": 0, "companion_enhanced": 0, "manual_review": 0}
    cms_type = str(connection.get("cms_type") or "")
    action_mode_pipeline = [
        {"$match": {"project_id": project_id}},
        {
            "$lookup": {
                "from": "cms_page_mappings",
                "let": {"page_id": "$page_id", "project_id": "$project_id"},
                "pipeline": [
                    {
                        "$match": {
                            "$expr": {
                                "$and": [
                                    {"$eq": ["$page_id", "$$page_id"]},
                                    {"$eq": ["$project_id", "$$project_id"]},
                                ]
                            }
                        }
                    },
                    {"$project": {"_id": 0, "cms_resource_type": 1}},
                ],
                "as": "_mapping",
            }
        },
        {
            "$addFields": {
                "_stored_mode": {"$ifNull": ["$write_policy.mode", ""]},
                "_effective_resource_type": {
                    "$toLower": {
                        "$ifNull": [
                            {"$first": "$_mapping.cms_resource_type"},
                            {"$ifNull": ["$cms_resource_type", "page"]},
                        ]
                    }
                },
                "_payload_support_mode": {"$ifNull": ["$payload.support_mode", ""]},
                "_payload_manual_only": {"$ifNull": ["$payload.manual_only", False]},
            }
        },
        {
            "$group": {
                "_id": {
                    "stored_mode": "$_stored_mode",
                    "type": "$type",
                    "resource_type": "$_effective_resource_type",
                    "support_mode": "$_payload_support_mode",
                    "manual_only": "$_payload_manual_only",
                },
                "count": {"$sum": 1},
            }
        },
    ]
    for row in database["actions"].aggregate(action_mode_pipeline):
        count = int(row.get("count") or 0)
        group = row.get("_id") or {}
        stored_mode = str(group.get("stored_mode") or "")
        if stored_mode in mode_counts:
            mode_counts[stored_mode] += count
            continue

        action = {
            "type": str(group.get("type") or ""),
            "payload": {
                "support_mode": str(group.get("support_mode") or ""),
                "manual_only": bool(group.get("manual_only")),
            },
        }
        policy = resolve_action_write_policy(
            action=action,
            cms_type=cms_type,
            resource_type=str(group.get("resource_type") or "page"),
            cms_connection=connection,
        )
        mode = str(policy.get("mode") or "")
        if mode in mode_counts:
            mode_counts[mode] += count

    audit_metrics = next(
        database["page_audits"].aggregate(
            [
                {"$match": {"project_id": project_id}},
                {
                    "$group": {
                        "_id": None,
                        "action_candidates_total": {"$sum": {"$ifNull": ["$action_candidates_total", 0]}},
                        "action_surfaced_total": {"$sum": {"$ifNull": ["$action_surfaced_total", 0]}},
                        "action_suppressed_total": {"$sum": {"$ifNull": ["$action_suppressed_total", 0]}},
                        "pages_audited": {"$sum": 1},
                    }
                },
            ]
        ),
        {},
    )
    candidates_total = int(audit_metrics.get("action_candidates_total") or 0)
    surfaced_total = int(audit_metrics.get("action_surfaced_total") or 0)
    suppressed_total = int(audit_metrics.get("action_suppressed_total") or 0)
    suppression_rate = round(max(0.0, suppressed_total / candidates_total), 4) if candidates_total > 0 else 0.0

    execution_pipeline = [
        {"$match": {"project_id": project_id}},
        {"$group": {"_id": "$status", "count": {"$sum": 1}}},
    ]
    execution_counts: dict[str, int] = {}
    for row in database["action_executions"].aggregate(execution_pipeline):
        execution_counts[str(row.get("_id") or "")] = int(row.get("count") or 0)

    top_errors = list(
        database["action_executions"].aggregate(
            [
                {"$match": {"project_id": project_id, "error_detail": {"$type": "string", "$ne": ""}}},
                {"$group": {"_id": "$error_detail", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}},
                {"$limit": 10},
            ]
        )
    )
    top_error_groups = [
        {"error_detail": str(row.get("_id") or ""), "count": int(row.get("count") or 0)}
        for row in top_errors
    ]

    reconcile_needed_count = database["action_executions"].count_documents(
        {"project_id": project_id, "reconcile_needed": True}
    )

    now = utc_now()
    last_sync_at = _as_aware_datetime(connection.get("last_sync_at"))
    connection_updated_at = _as_aware_datetime(connection.get("updated_at"))
    stale_sync_count = int(bool(last_sync_at and last_sync_at < now - timedelta(days=7)))
    stale_provider_count = int(bool(connection_updated_at and connection_updated_at < now - timedelta(days=7)))

    return {
        "project_id": project_id,
        "action_mode_distribution": mode_counts,
        "suppression_rate": suppression_rate,
        "action_candidates_total": candidates_total,
        "action_surfaced_total": surfaced_total,
        "execution_status_counts": execution_counts,
        "top_error_groups": top_error_groups,
        "companion_enabled": bool(connection.get("companion_installed") and connection.get("companion_compatible")),
        "companion_adoption_rate": 1.0 if bool(connection.get("companion_installed") and connection.get("companion_compatible")) else 0.0,
        "reconcile_needed_count": int(reconcile_needed_count),
        "stale_sync_count": stale_sync_count,
        "stale_provider_count": stale_provider_count,
        "last_sync_at": last_sync_at,
        "connection_updated_at": connection_updated_at,
    }
