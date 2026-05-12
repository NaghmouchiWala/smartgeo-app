# backend/app/services/indexes.py
from __future__ import annotations

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from app.services.mongo import get_db
from app.services.utils import get_logger


logger = get_logger(__name__)


def ensure_indexes() -> None:
    """
    Create MongoDB indexes needed for the project.
    Idempotent: safe to call multiple times.
    """
    db = get_db()

    try:
        pages = db["pages"]

        # Unique URL per project (allows same URL in different projects)
        pages.create_index(
            [("project_id", ASCENDING), ("url", ASCENDING)],
            unique=True,
            name="ux_pages_project_id_url",
        )

        # Compound index for listing pages by project sorted by creation date
        # Also serves as project_id filter (Mongo uses index prefix)
        pages.create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_pages_project_id_created_at_desc",
        )

        # Sort pages by creation date (latest first) - global fallback
        pages.create_index(
            [("created_at", DESCENDING)],
            name="ix_pages_created_at_desc",
        )

        page_features = db["page_features"]

        # One features document per page
        page_features.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_page_features_page_id",
        )

        # Multi-tenant queries (latest features by project)
        page_features.create_index(
            [("project_id", ASCENDING), ("extracted_at", DESCENDING)],
            name="ix_page_features_project_id_extracted_at_desc",
        )

        # Sort features by extraction time
        page_features.create_index(
            [("extracted_at", DESCENDING)],
            name="ix_page_features_extracted_at_desc",
        )

        # NEW: history collection (append-only)
        page_features_history = db["page_features_history"]

        # Query: history for a page sorted by latest extraction
        page_features_history.create_index(
            [("page_id", ASCENDING), ("extracted_at", DESCENDING)],
            name="ix_pfh_page_id_extracted_at_desc",
        )

        # Multi-tenant queries (history by project)
        page_features_history.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("extracted_at", DESCENDING)],
            name="ix_pfh_project_id_page_id_extracted_at_desc",
        )

        # Optional: global sorting by extracted_at if you ever list history globally
        page_features_history.create_index(
            [("extracted_at", DESCENDING)],
            name="ix_pfh_extracted_at_desc",
        )

        # --- AUDITS (latest) ---
        page_audits = db["page_audits"]

        # One audit per page (latest)
        page_audits.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_page_audits_page_id",
        )

        # Sort audits by creation date (latest first)
        page_audits.create_index(
            [("created_at", DESCENDING)],
            name="ix_page_audits_created_at_desc",
        )

        # Multi-tenant listing (latest audits by project)
        page_audits.create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_page_audits_project_id_created_at_desc",
        )

        # --- AUDITS HISTORY ---
        page_audits_history = db["page_audits_history"]

        # History per page sorted by date
        page_audits_history.create_index(
            [("page_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_page_audits_history_page_id_created_at_desc",
        )

        # Multi-tenant history queries
        page_audits_history.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_page_audits_history_project_id_page_id_created_at_desc",
        )

        # --- ACTIONS ---
        actions = db["actions"]

        # One latest action per (project_id, page_id, type) - multi-tenant aware
        actions.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("type", ASCENDING)],
            unique=True,
            name="ux_actions_project_page_type",
        )

        # Compound index for prioritized listing (project + status + sort)
        # Also serves as project_id filter (Mongo uses index prefix)
        actions.create_index(
            [("project_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_actions_project_status_updated_at_desc",
        )

        # GEO page-level actions lookup by project/page/source, sorted by latest update
        actions.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("source", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_actions_project_page_source_updated_at_desc",
        )

        # Filter/list by status quickly (fallback/legacy)
        actions.create_index(
            [("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_actions_status_updated_at_desc",
        )

        # Scan provenance: filter actions by source crawl job
        # Used by _latest_completed_scan_action_match, _backfill_action_job_completion
        actions.create_index(
            [("project_id", ASCENDING), ("source_job_id", ASCENDING)],
            name="ix_actions_project_source_job_id",
        )
        actions.create_index(
            [("project_id", ASCENDING), ("template_group_key", ASCENDING), ("status", ASCENDING)],
            name="ix_actions_project_template_group_status",
        )

        confidence_signals = db["confidence_signals"]
        confidence_signals.create_index(
            [
                ("project_id", ASCENDING),
                ("cms_type", ASCENDING),
                ("action_type", ASCENDING),
                ("template_fingerprint", ASCENDING),
            ],
            unique=True,
            name="ux_confidence_project_cms_action_template",
        )
        confidence_signals.create_index(
            [("project_id", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_confidence_project_updated_at_desc",
        )

        measurement_jobs = db["measurement_jobs"]
        measurement_jobs.create_index(
            [("project_id", ASCENDING), ("execution_id", ASCENDING)],
            unique=True,
            name="ux_measurement_project_execution",
        )
        measurement_jobs.create_index(
            [("project_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_measurement_project_status_updated_at_desc",
        )
        measurement_jobs.create_index(
            [("status", ASCENDING), ("checkpoints.reaudit_due_at", ASCENDING)],
            name="ix_measurement_status_reaudit_due",
        )
        measurement_jobs.create_index(
            [("status", ASCENDING), ("checkpoints.gsc_due_at", ASCENDING)],
            name="ix_measurement_status_gsc_due",
        )

        # --- GSC METRICS (Sprint 4) ---
        gsc_latest = db["gsc_metrics_latest"]
        gsc_latest.create_index(
            [("page_id", ASCENDING)],
            unique=True,
            name="ux_gsc_latest_page_id",
        )
        gsc_latest.create_index(
            [("project_id", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_gsc_latest_project_id_updated_at_desc",
        )
        gsc_latest.create_index(
            [("updated_at", DESCENDING)],
            name="ix_gsc_latest_updated_at_desc",
        )

        gsc_history = db["gsc_metrics_history"]
        # Unique constraint to prevent duplicate (page_id, date) on re-ingestion
        gsc_history.create_index(
            [("page_id", ASCENDING), ("date", ASCENDING)],
            unique=True,
            name="ux_gsc_history_page_id_date",
        )
        # Sorting index for queries
        gsc_history.create_index(
            [("page_id", ASCENDING), ("date", DESCENDING)],
            name="ix_gsc_history_page_id_date_desc",
        )
        gsc_history.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("date", DESCENDING)],
            name="ix_gsc_history_project_id_page_id_date_desc",
        )
        gsc_history.create_index(
            [("created_at", DESCENDING)],
            name="ix_gsc_history_created_at_desc",
        )

        search_visibility_snapshots = db["search_visibility_snapshots"]
        search_visibility_snapshots.create_index(
            [("project_id", ASCENDING)],
            unique=True,
            name="ux_search_visibility_snapshots_project_id",
        )
        search_visibility_snapshots.create_index(
            [("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_search_visibility_snapshots_status_updated_at_desc",
        )
        search_visibility_snapshots.create_index(
            [("expires_at", ASCENDING)],
            name="ix_search_visibility_snapshots_expires_at",
        )

        impact_summaries = db["impact_summaries"]
        impact_summaries.create_index(
            [("project_id", ASCENDING)],
            unique=True,
            name="ux_impact_summaries_project_id",
        )
        impact_summaries.create_index(
            [("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_impact_summaries_status_updated_at_desc",
        )
        impact_summaries.create_index(
            [("expires_at", ASCENDING)],
            name="ix_impact_summaries_expires_at",
        )

        serper_usage = db["serper_usage"]
        serper_usage.create_index(
            [("project_id", ASCENDING), ("provider", ASCENDING), ("month", ASCENDING)],
            unique=True,
            name="ux_serper_usage_project_provider_month",
        )
        serper_usage.create_index(
            [("provider", ASCENDING), ("month", ASCENDING)],
            name="ix_serper_usage_provider_month",
        )

        # ----------------------------------------------------------------
        # Users collection (auth)
        # ----------------------------------------------------------------
        users = db["users"]
        users.create_index(
            [("email", ASCENDING)],
            unique=True,
            name="ux_users_email",
        )
        users.create_index(
            [("google_sub", ASCENDING)],
            unique=True,
            sparse=True,
            name="ux_users_google_sub",
        )
        users.create_index(
            [("created_at", DESCENDING)],
            name="ix_users_created_at_desc",
        )

        verification_codes = db["verification_codes"]
        verification_codes.create_index(
            [("expires_at", ASCENDING)],
            expireAfterSeconds=0,
            name="ix_verification_codes_expires_at_ttl",
        )
        verification_codes.create_index(
            [("user_id", ASCENDING), ("type", ASCENDING), ("created_at", DESCENDING)],
            name="ix_verification_codes_user_type_created_at_desc",
        )

        # ----------------------------------------------------------------
        # Projects collection (Sprint 4)
        # ----------------------------------------------------------------
        projects = db["projects"]
        # Unique constraint: one project per (owner, base_url)
        projects.create_index(
            [("owner_user_id", ASCENDING), ("base_url", ASCENDING)],
            unique=True,
            name="ux_projects_owner_base_url",
        )
        projects.create_index(
            [("owner_user_id", ASCENDING)],
            name="ix_projects_owner_user_id",
        )
        projects.create_index(
            [("created_at", DESCENDING)],
            name="ix_projects_created_at_desc",
        )

        # ----------------------------------------------------------------
        # Crawl jobs (Sprint 5)
        # ----------------------------------------------------------------
        crawl_jobs = db["crawl_jobs"]
        crawl_jobs.create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_crawl_jobs_project_id_created_at_desc",
        )
        crawl_jobs.create_index(
            [("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_crawl_jobs_status_updated_at_desc",
        )
        crawl_jobs.create_index(
            [("project_id", ASCENDING)],
            unique=True,
            partialFilterExpression={"status": {"$in": ["QUEUED", "RUNNING"]}},
            name="ux_crawl_jobs_project_active",
        )

        crawl_queue = db["crawl_job_urls"]
        crawl_queue.create_index(
            [("job_id", ASCENDING), ("url_key", ASCENDING)],
            unique=True,
            name="ux_crawl_queue_job_id_url_key",
        )
        crawl_queue.create_index(
            [
                ("job_id", ASCENDING),
                ("state", ASCENDING),
                ("next_retry_at", ASCENDING),
                ("priority", DESCENDING),
                ("updated_at", ASCENDING),
            ],
            name="ix_crawl_queue_claim",
        )
        crawl_queue.create_index(
            [("job_id", ASCENDING), ("state", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_crawl_queue_job_state_updated_at_desc",
        )
        crawl_queue.create_index(
            [("job_id", ASCENDING), ("sources", ASCENDING), ("state", ASCENDING)],
            name="ix_crawl_queue_job_sources_state",
        )

        # ----------------------------------------------------------------
        # NLP/GEO signals (Sprint 6B)
        # ----------------------------------------------------------------
        nlp_latest = db["nlp_signals_latest"]
        nlp_latest.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING)],
            unique=True,
            name="ux_nlp_latest_project_page",
        )
        nlp_latest.create_index(
            [("project_id", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_nlp_latest_project_updated_at_desc",
        )
        nlp_latest.create_index(
            [("project_id", ASCENDING), ("intent", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_nlp_latest_project_intent_updated_at_desc",
        )

        nlp_history = db["nlp_signals_history"]
        nlp_history.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("snapshot_at", DESCENDING)],
            name="ix_nlp_history_project_page_snapshot_desc",
        )

        geo_latest = db["geo_signals_latest"]
        geo_latest.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING)],
            unique=True,
            name="ux_geo_latest_project_page",
        )
        geo_latest.create_index(
            [("project_id", ASCENDING), ("geo_total_score", ASCENDING)],
            name="ix_geo_latest_project_geo_total_score_asc",
        )
        geo_latest.create_index(
            [("project_id", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_geo_latest_project_updated_at_desc",
        )

        geo_history = db["geo_signals_history"]
        geo_history.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("snapshot_at", DESCENDING)],
            name="ix_geo_history_project_page_snapshot_desc",
        )

        # ----------------------------------------------------------------
        # External connections (Sprint 7)
        # ----------------------------------------------------------------
        google_connections = db["google_connections"]
        google_connections.create_index(
            [("project_id", ASCENDING)],
            unique=True,
            name="ux_google_connections_project_id",
        )
        google_connections.create_index(
            [("status", ASCENDING), ("last_sync_at", ASCENDING)],
            name="ix_google_connections_status_last_sync_at",
        )

        cms_connections = db["cms_connections"]
        cms_connections.create_index(
            [("project_id", ASCENDING)],
            unique=True,
            name="ux_cms_connections_project_id",
        )

        cms_page_mappings = db["cms_page_mappings"]
        cms_page_mappings.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING)],
            unique=True,
            name="ux_cms_page_mappings_project_page",
        )
        cms_page_mappings.create_index(
            [("project_id", ASCENDING), ("cms_resource_type", ASCENDING), ("cms_resource_id", ASCENDING)],
            unique=True,
            name="ux_cms_page_mappings_project_resource",
        )
        cms_page_mappings.create_index(
            [("project_id", ASCENDING), ("sync_status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_cms_page_mappings_project_sync_status_updated_at_desc",
        )

        # ----------------------------------------------------------------
        # Action executions (Sprint 8)
        # ----------------------------------------------------------------
        action_executions = db["action_executions"]
        action_executions.create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            name="ix_action_executions_project_created_at_desc",
        )
        action_executions.create_index(
            [("project_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
            name="ix_action_executions_project_status_updated_at_desc",
        )
        action_executions.create_index(
            [("project_id", ASCENDING), ("page_id", ASCENDING), ("applied_at", DESCENDING)],
            name="ix_action_executions_project_page_applied_at_desc",
        )
        action_executions.create_index(
            [("execution_key", ASCENDING)],
            unique=True,
            name="ux_action_executions_execution_key",
        )
        action_executions.create_index(
            [("project_id", ASCENDING), ("scheduled_at", ASCENDING)],
            sparse=True,
            name="ix_action_executions_project_scheduled_at_asc",
        )
        try:
            action_executions.create_index(
                [("created_at", ASCENDING)],
                expireAfterSeconds=604800,
                partialFilterExpression={"dry_run": True},
                name="ix_action_executions_dry_run_ttl",
            )
        except PyMongoError:
            action_executions.create_index(
                [("created_at", ASCENDING)],
                expireAfterSeconds=604800,
                name="ix_action_executions_ttl",
            )

        logger.info("All indexes ensured successfully")

    except PyMongoError as e:
        logger.error("ensure_indexes failed: %s", e)
