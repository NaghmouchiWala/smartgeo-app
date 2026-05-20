from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from typing import Any, Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.services.action_quality import mark_action_needs_reaudit
from app.services.actions import STATUS_APPROVED
from app.services.apply_v0 import (
    APPLY_V0_MAX_DRY_RUN_BATCH,
    APPLY_V0_SUPPORTED_ACTION_TYPES,
    APPLY_V0_TAXONOMY_META_BLOCK_REASON,
    strong_apply_v0_alt_suggestion,
    strong_apply_v0_text_suggestion,
    validate_apply_v0_dry_run_approval,
)
from app.services.audit_engine import ENGINE_VERSION
from app.services.auth import get_user_by_id
from app.services.cms_companion import (
    WORDPRESS_COMPANION_FAQ_CAPABILITIES,
    is_wordpress_companion_seo_compatible,
)
from app.services.cms_connections import get_cms_mapping_by_page
from app.services.cms_write_policy import MANUAL_REVIEW, resolve_action_write_policy
from app.services.crawl_jobs import schedule_post_apply_recrawl
from app.services.measurement_worker import create_measurement_job
from app.services.mongo import get_db
from app.services.utils import get_logger, parse_datetime_optional, stable_json, utc_now, validate_object_id, with_id


COLLECTION_EXECUTIONS = "action_executions"
COLLECTION_ACTIONS = "actions"

STATUS_DRY_RUN_OK = "DRY_RUN_OK"
STATUS_SCHEDULED = "SCHEDULED"
STATUS_APPLYING = "APPLYING"
STATUS_APPLIED = "APPLIED"
STATUS_APPLY_FAILED = "APPLY_FAILED"
STATUS_ROLLED_BACK = "ROLLED_BACK"
STATUS_ROLLBACK_CONFLICT = "ROLLBACK_CONFLICT"
STATUS_SKIPPED_UNSUPPORTED = "SKIPPED_UNSUPPORTED"

REMOTE_APPLY_RECONCILE_MESSAGE = (
    "Remote CMS update may have succeeded; review the live CMS state before retrying or repairing locally."
)
REMOTE_ROLLBACK_RECONCILE_MESSAGE = (
    "Remote rollback may have succeeded; review the live CMS state before retrying or marking this execution repaired."
)

RESULT_SKIPPED_NOT_APPROVED = "SKIPPED_NOT_APPROVED"
RESULT_SKIPPED_ALREADY_CLAIMED = "SKIPPED_ALREADY_CLAIMED"
RESULT_SKIPPED_IDEMPOTENT = "SKIPPED_IDEMPOTENT"
RESULT_ERROR = "ERROR"

UNSUPPORTED_ACTION_TYPES = {"SET_CANONICAL", "UPDATE_ROBOTS"}
MIN_ALT_TEXT_RESOLUTION_RATIO = 0.5
_utc_now = utc_now
_with_id = with_id
logger = get_logger(__name__)


def _extract_current_field_value(resource: dict[str, Any], field: str) -> str:
    if field == "title":
        title = resource.get("title", "")
        if isinstance(title, dict):
            return str(title.get("rendered") or "")
        return str(title or "")
    if field == "content":
        content = resource.get("content", "")
        if isinstance(content, dict):
            return str(content.get("rendered") or "")
        return str(content or "")
    if field == "meta_description":
        meta = resource.get("meta")
        if isinstance(meta, dict):
            yoast = meta.get("_yoast_wpseo_metadesc")
            rankmath = meta.get("rank_math_description")
            if yoast:
                return str(yoast)
            if rankmath:
                return str(rankmath)
        excerpt = resource.get("excerpt", "")
        if isinstance(excerpt, dict):
            return str(excerpt.get("rendered") or "")
        return str(excerpt or "")
    value = resource.get(field, "")
    return str(value or "")


def _extract_resource_updated_at(resource: dict[str, Any]) -> datetime | None:
    return (
        parse_datetime_optional(resource.get("modified_gmt"))
        or parse_datetime_optional(resource.get("modified"))
        or parse_datetime_optional(resource.get("date"))
    )


def _extract_proposed_value(action: dict[str, Any]) -> str:
    payload = action.get("payload") or {}
    if str(action.get("type") or "") == "ADD_FAQ_SCHEMA":
        value = {
            "faq_candidates": payload.get("faq_candidates") or [],
            "jsonld": payload.get("jsonld"),
            "summary": payload.get("summary"),
        }
        return stable_json(value)
    if str(action.get("type") or "") == "ADD_ALT_TEXT":
        value = payload.get("targets") or payload.get("items") or []
        return stable_json(value)
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return str(proposed or "")


def _action_to_field_for_apply(action_type: str) -> str | None:
    if action_type == "ADD_FAQ_SCHEMA":
        return "faq_schema"
    if action_type == "UPDATE_TITLE":
        return "title"
    if action_type == "ADD_H1":
        return "content"
    if action_type == "UPDATE_META_DESCRIPTION":
        return "meta_description"
    if action_type == "ADD_ALT_TEXT":
        return "alt_text"
    if action_type in UNSUPPORTED_ACTION_TYPES:
        return None
    return None


def _extract_alt_text_seed_targets(action: dict[str, Any]) -> list[dict[str, Any]]:
    payload = action.get("payload") or {}
    raw_targets = payload.get("targets") or []
    if isinstance(raw_targets, list) and raw_targets:
        return [item for item in raw_targets if isinstance(item, dict)]

    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        return []

    targets: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        proposed_alt = str(item.get("suggested_alt") or "").strip()
        if not proposed_alt:
            continue
        targets.append(
            {
                "media_id": item.get("media_id"),
                "img_src": item.get("img_src"),
                "current_alt": item.get("img_alt"),
                "proposed_alt": proposed_alt,
                "resolved_by": item.get("resolved_by"),
                "image_index": int(item.get("image_index") or 0),
            }
        )
    return targets


def _supports_alt_text_execution(cms_client: Any) -> bool:
    return callable(getattr(cms_client, "get_media", None)) and callable(
        getattr(cms_client, "update_media_alt_text", None)
    )


def _normalize_alt_text_value(value: Any) -> str:
    return str(value or "").strip()


def _build_alt_text_diff_preview(targets: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for idx, target in enumerate(targets, start=1):
        current_value = _normalize_alt_text_value(target.get("current_alt")) or "(empty)"
        proposed_value = _normalize_alt_text_value(target.get("proposed_alt")) or "(empty)"
        media_ref = str(target.get("media_id") or target.get("img_src") or f"image-{idx}")
        lines.append(f"[{idx}] {media_ref}")
        lines.append(f"  current: {current_value}")
        lines.append(f"  proposed: {proposed_value}")
    return "\n".join(lines)


def _supports_faq_companion_execution(cms_client: Any) -> bool:
    return callable(getattr(cms_client, "get_companion_faq", None)) and callable(
        getattr(cms_client, "upsert_companion_faq", None)
    ) and callable(getattr(cms_client, "delete_companion_faq", None))


def _supports_companion_seo_execution(cms_client: Any) -> bool:
    return callable(getattr(cms_client, "get_companion_seo", None)) and callable(
        getattr(cms_client, "update_companion_seo", None)
    )


def _extract_faq_payload(action: dict[str, Any]) -> dict[str, Any] | None:
    payload = action.get("payload") or {}
    faq_candidates = payload.get("faq_candidates") or []
    jsonld = payload.get("jsonld")
    if not isinstance(faq_candidates, list) or len(faq_candidates) < 3 or len(faq_candidates) > 5:
        return None
    if not isinstance(jsonld, dict) or not jsonld:
        return None
    return {
        "manual_only": True,
        "support_mode": "manual_only",
        "summary": str(payload.get("summary") or ""),
        "faq_candidates": [item for item in faq_candidates if isinstance(item, dict)],
        "jsonld": jsonld,
    }


def _build_faq_diff_preview(*, current_state: dict[str, Any], proposed_payload: dict[str, Any]) -> str:
    current_enabled = bool(current_state.get("enabled"))
    current_items = list(current_state.get("faq_candidates") or [])
    proposed_items = list(proposed_payload.get("faq_candidates") or [])
    lines = [
        f"Current companion FAQ: {'enabled' if current_enabled else 'disabled'} ({len(current_items)} item(s))",
        f"Proposed companion FAQ: enabled ({len(proposed_items)} item(s))",
    ]
    for idx, item in enumerate(proposed_items, start=1):
        question = str((item or {}).get("question") or "").strip()
        answer = str((item or {}).get("answer") or "").strip()
        lines.append(f"[{idx}] Q: {question}")
        lines.append(f"    A: {answer}")
    return "\n".join(lines)


class ExecutionEngine:
    def __init__(
        self,
        *,
        project_id: str,
        user_id: str,
        cms_client: Any,
        cms_type: str,
        cms_connection: dict[str, Any] | None = None,
        db: Optional[Database] = None,
    ):
        self.project_id = project_id
        self.user_id = user_id
        self.cms_client = cms_client
        self.cms_type = cms_type
        self.cms_connection = cms_connection or {}
        self.db = db if db is not None else get_db()

    async def aclose(self) -> None:
        close = getattr(self.cms_client, "aclose", None)
        if callable(close):
            await close()

    def _col_executions(self) -> Collection:
        return self.db[COLLECTION_EXECUTIONS]

    def _col_actions(self) -> Collection:
        return self.db[COLLECTION_ACTIONS]

    def _compute_execution_key(self, *, action_id: str, field: str, proposed_value: str, purpose: str) -> str:
        raw = f"{self.project_id}|{action_id}|{field}|{purpose}|{stable_json(proposed_value)}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _build_execution_doc(
        self,
        *,
        action: dict[str, Any],
        mapping: dict[str, Any] | None,
        field: str,
        status: str,
        dry_run: bool,
        execution_key: str,
        before_snapshot: dict[str, Any] | None = None,
        after_snapshot: dict[str, Any] | None = None,
        error_detail: str | None = None,
        warning_detail: str | None = None,
        rollback_conflict_reason: str | None = None,
        write_policy: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = _utc_now()
        policy = write_policy or {}
        return {
            "project_id": self.project_id,
            "user_id": self.user_id,
            "action_id": str(action.get("id") or action.get("_id") or ""),
            "page_id": str(action.get("page_id") or ""),
            "url": str(action.get("url") or ""),
            "cms_type": self.cms_type,
            "cms_resource_type": str((mapping or {}).get("cms_resource_type") or ""),
            "cms_resource_id": str((mapping or {}).get("cms_resource_id") or ""),
            "action_type": str(action.get("type") or ""),
            "field": field,
            "execution_key": execution_key,
            "status": status,
            "dry_run": dry_run,
            "before_snapshot": before_snapshot or {},
            "after_snapshot": after_snapshot or {},
            "rollback_safe": status in {STATUS_DRY_RUN_OK, STATUS_APPLIED},
            "rollback_conflict_reason": rollback_conflict_reason,
            "rolled_back_at": now if status == STATUS_ROLLED_BACK else None,
            "error_detail": error_detail,
            "warning_detail": warning_detail,
            "reconcile_needed": False,
            "write_mode": policy.get("mode"),
            "write_target": policy.get("write_target"),
            "write_provider": policy.get("provider"),
            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
            "attempts": 1,
            "started_at": now if status == STATUS_APPLYING else None,
            "applied_at": now if status == STATUS_APPLIED else None,
            "created_at": now,
            "updated_at": now,
        }

    def _insert_execution(self, doc: dict[str, Any], *, raise_on_duplicate: bool = False) -> dict[str, Any]:
        try:
            result = self._col_executions().insert_one(doc)
            doc["id"] = str(result.inserted_id)
            return doc
        except DuplicateKeyError:
            existing = self._col_executions().find_one(
                {
                    "project_id": self.project_id,
                    "execution_key": str(doc.get("execution_key") or ""),
                }
            )
            if not existing:
                raise
            existing_doc = _with_id(existing) or {}
            if raise_on_duplicate:
                raise
            if bool(doc.get("dry_run")):
                return existing_doc

            # Only true retries after a failed apply should reuse and update the
            # existing execution row. Terminal states like APPLIED / ROLLED_BACK
            # must keep their history intact.
            existing_status = str(existing.get("status") or "")
            if existing_status != STATUS_APPLY_FAILED:
                raise

            existing_id = existing.get("_id")
            if existing_id is None:
                raise

            updated_doc = dict(doc)
            updated_doc["attempts"] = int(existing.get("attempts") or 1) + 1
            updated_doc["created_at"] = existing.get("created_at") or doc.get("created_at")
            updated_doc["updated_at"] = _utc_now()
            updated_doc.pop("id", None)
            updated_doc.pop("_id", None)

            self._col_executions().update_one({"_id": existing_id}, {"$set": updated_doc})
            refreshed = self._col_executions().find_one({"_id": existing_id})
            if not refreshed:
                raise
            return _with_id(refreshed) or {}

    def _fetch_action_for_project(self, action_id: str) -> dict[str, Any] | None:
        oid = validate_object_id(action_id, "action_id")
        doc = self._col_actions().find_one({"_id": oid, "project_id": self.project_id})
        return _with_id(doc)

    def fetch_action_for_project(self, action_id: str) -> dict[str, Any] | None:
        return self._fetch_action_for_project(action_id)

    async def resolve_alt_text_targets_for_preview(self, action: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
        return await self._resolve_alt_text_targets(action=action)

    def _action_needs_reaudit(self, action: dict[str, Any]) -> bool:
        if bool(action.get("needs_reaudit")):
            return True
        return mark_action_needs_reaudit(action, current_engine_version=ENGINE_VERSION)

    def _quality_gate_error(self, action: dict[str, Any]) -> str | None:
        quality_gate = action.get("quality_gate")
        if not isinstance(quality_gate, dict):
            return None
        if quality_gate.get("visible") is False:
            reason = str(quality_gate.get("suppression_reason") or action.get("suppression_reason") or "quality gate")
            return f"Action is hidden by recommendation quality gate: {reason}."
        if quality_gate.get("snapshot_reliable") is False:
            return "Action cannot be published because the source snapshot is unreliable."
        if quality_gate.get("payload_safe") is False:
            return "Action cannot be published because the generated payload is unsafe."
        if quality_gate.get("publish_eligible") is False:
            return "Action is review-only and is not eligible for one-click publish."
        return None

    def _find_active_execution_for_action(self, action_id: str) -> dict[str, Any] | None:
        doc = self._col_executions().find_one(
            {
                "project_id": self.project_id,
                "action_id": action_id,
                "status": {"$in": [STATUS_SCHEDULED, STATUS_APPLYING]},
            },
            sort=[("updated_at", DESCENDING), ("created_at", DESCENDING)],
        )
        return _with_id(doc)

    def _find_apply_v0_preview_for_action(self, action_id: str, approval_id: str) -> dict[str, Any] | None:
        doc = self._col_executions().find_one(
            {
                "project_id": self.project_id,
                "action_id": action_id,
                "status": STATUS_DRY_RUN_OK,
                "dry_run": True,
                "approval_scope": "apply_v0_dry_run",
                "dry_run_approval_id": approval_id,
            },
            sort=[("updated_at", DESCENDING), ("created_at", DESCENDING)],
        )
        return _with_id(doc)

    def faq_companion_support_error(self) -> str | None:
        return self._faq_companion_support_error()

    def _load_mapping(self, page_id: str) -> dict[str, Any] | None:
        return get_cms_mapping_by_page(project_id=self.project_id, page_id=page_id, db=self.db)

    def _faq_companion_support_error(self) -> str | None:
        if self.cms_type != "wordpress":
            return "FAQ auto-apply requires a SmartGEO WordPress Companion installation"
        if not _supports_faq_companion_execution(self.cms_client):
            return "FAQ auto-apply requires SmartGEO WordPress Companion endpoints"
        if not bool(self.cms_connection.get("companion_installed")):
            return "SmartGEO Companion is not installed on this site"
        if not bool(self.cms_connection.get("companion_compatible")):
            detail = str(self.cms_connection.get("companion_error") or "").strip()
            return detail or "SmartGEO Companion is installed but not compatible with FAQ auto-apply"
        companion_capabilities = {
            str(item or "").strip() for item in list(self.cms_connection.get("companion_capabilities") or [])
        }
        missing = [cap for cap in WORDPRESS_COMPANION_FAQ_CAPABILITIES if cap not in companion_capabilities]
        if missing:
            return f"SmartGEO Companion is missing FAQ capabilities: {', '.join(sorted(missing))}"
        return None

    def _seo_companion_support_error(self) -> str | None:
        if self.cms_type != "wordpress":
            return "Companion SEO execution is only supported for WordPress sites"
        if not _supports_companion_seo_execution(self.cms_client):
            return "SmartGEO Companion SEO endpoints are not available on this site"
        if not bool(self.cms_connection.get("companion_installed")):
            return "SmartGEO Companion is not installed on this site"
        compatible, detail = is_wordpress_companion_seo_compatible(
            version=str(self.cms_connection.get("companion_version") or "").strip() or None,
            capabilities=list(self.cms_connection.get("companion_capabilities") or []),
        )
        return None if compatible else detail or "SmartGEO Companion SEO support is unavailable on this site"

    def _resolve_write_policy(self, action: dict[str, Any], mapping: dict[str, Any] | None = None) -> dict[str, Any]:
        resource_type = str((mapping or {}).get("cms_resource_type") or action.get("cms_resource_type") or "page")
        policy = resolve_action_write_policy(
            action=action,
            cms_type=self.cms_type,
            resource_type=resource_type,
            cms_connection=self.cms_connection,
            cms_client=self.cms_client,
        )
        if policy.get("write_target", "").startswith("companion_seo"):
            support_error = self._seo_companion_support_error()
            if support_error:
                policy = dict(policy)
                policy["mode"] = MANUAL_REVIEW
                policy["safe"] = False
                policy["warning"] = support_error
        return policy

    @staticmethod
    def _companion_seo_payload_for_target(write_target: str, value: str) -> dict[str, str]:
        if write_target == "companion_seo_title":
            return {"seo_title": value}
        if write_target == "companion_seo_meta_description":
            return {"meta_description": value}
        raise ValueError(f"Unsupported companion SEO target: {write_target}")

    @staticmethod
    def _companion_seo_value_for_target(write_target: str, seo_state: dict[str, Any]) -> str:
        if write_target == "companion_seo_title":
            return str(seo_state.get("seo_title") or "")
        if write_target == "companion_seo_meta_description":
            return str(seo_state.get("meta_description") or "")
        raise ValueError(f"Unsupported companion SEO target: {write_target}")

    async def _read_companion_seo_value(
        self,
        *,
        write_target: str,
        resource_type: str,
        resource_id: str,
    ) -> tuple[str, None]:
        seo_state = await self.cms_client.get_companion_seo(resource_type, resource_id)
        return self._companion_seo_value_for_target(write_target, seo_state), None

    async def read_companion_seo_value(
        self,
        *,
        write_target: str,
        resource_type: str,
        resource_id: str,
    ) -> tuple[str, None]:
        return await self._read_companion_seo_value(
            write_target=write_target,
            resource_type=resource_type,
            resource_id=resource_id,
        )

    async def _apply_companion_seo_value(
        self,
        *,
        write_target: str,
        resource_type: str,
        resource_id: str,
        value: str,
    ) -> tuple[str, None]:
        seo_state = await self.cms_client.update_companion_seo(
            resource_type,
            resource_id,
            self._companion_seo_payload_for_target(write_target, value),
        )
        return self._companion_seo_value_for_target(write_target, seo_state), None

    async def apply_companion_seo_value(
        self,
        *,
        write_target: str,
        resource_type: str,
        resource_id: str,
        value: str,
    ) -> tuple[str, None]:
        return await self._apply_companion_seo_value(
            write_target=write_target,
            resource_type=resource_type,
            resource_id=resource_id,
            value=value,
        )

    def _mark_apply_reconcile_needed(self, execution_id: str | None, error_text: str) -> None:
        if not execution_id:
            return
        try:
            self._col_executions().update_one(
                {"_id": validate_object_id(execution_id, "execution_id")},
                {
                    "$set": {
                        "status": STATUS_APPLY_FAILED,
                        "error_detail": f"{REMOTE_APPLY_RECONCILE_MESSAGE} Original error: {error_text}",
                        "reconcile_needed": True,
                        "updated_at": _utc_now(),
                    }
                },
            )
        except Exception:
            pass

    def _mark_rollback_reconcile_needed(self, execution_id: str, error_text: str) -> None:
        try:
            self._col_executions().update_one(
                {"_id": validate_object_id(execution_id, "execution_id")},
                {
                    "$set": {
                        "status": STATUS_ROLLBACK_CONFLICT,
                        "rollback_conflict_reason": f"{REMOTE_ROLLBACK_RECONCILE_MESSAGE} Original error: {error_text}",
                        "updated_at": _utc_now(),
                    }
                },
            )
        except Exception:
            pass

    def _schedule_post_apply_recrawl(self, *, page_url: str | None, applied_at: datetime | None = None) -> None:
        normalized_page_url = str(page_url or "").strip()
        if not normalized_page_url:
            return
        try:
            user = get_user_by_id(self.user_id, db=self.db) or {}
            schedule_post_apply_recrawl(
                project_id=self.project_id,
                created_by_user_id=self.user_id,
                page_url=normalized_page_url,
                base_url=normalized_page_url,
                applied_at=applied_at,
                plan=str(user.get("plan") or "free"),
                db=self.db,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Post-apply recrawl scheduling failed for %s: %s", normalized_page_url, exc)

    def _create_measurement_job(self, *, action: dict[str, Any], execution_id: str) -> None:
        try:
            execution = self._col_executions().find_one(
                {"_id": validate_object_id(execution_id, "execution_id"), "project_id": self.project_id}
            )
            if not execution:
                return
            create_measurement_job(
                project_id=self.project_id,
                action=action,
                execution=execution,
                db=self.db,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Measurement job creation failed for execution %s: %s", execution_id, exc)

    async def _resolve_alt_text_targets(
        self,
        *,
        action: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], list[str]]:
        if not _supports_alt_text_execution(self.cms_client):
            return [], ["CMS client does not support media alt text updates"]

        seed_targets = _extract_alt_text_seed_targets(action)
        if not seed_targets:
            return [], ["No image targets available for alt text recommendation"]

        resolved_targets: list[dict[str, Any]] = []
        warnings: list[str] = []
        find_by_source = getattr(self.cms_client, "find_media_by_source_url", None)

        for target in seed_targets:
            proposed_alt = _normalize_alt_text_value(target.get("proposed_alt"))
            if not proposed_alt:
                continue

            media: dict[str, Any] | None = None
            media_id_value = target.get("media_id")
            resolved_by = str(target.get("resolved_by") or "")
            if media_id_value:
                try:
                    media = await self.cms_client.get_media(int(str(media_id_value)))
                    resolved_by = resolved_by or "wp-image-class"
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"Media ID {media_id_value} could not be loaded: {exc}")
                    media = None

            if media is None:
                img_src = str(target.get("img_src") or "")
                if img_src and callable(find_by_source):
                    try:
                        media = await find_by_source(img_src)
                        if media is not None:
                            resolved_by = "source_url"
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"Image source {img_src} could not be resolved: {exc}")

            if not media:
                continue

            resolved_targets.append(
                {
                    "media_id": str(media.get("id") or media_id_value or ""),
                    "img_src": str(target.get("img_src") or media.get("source_url") or ""),
                    "current_alt": _normalize_alt_text_value(media.get("alt_text")),
                    "proposed_alt": proposed_alt,
                    "resolved_by": resolved_by or "unknown",
                    "image_index": int(target.get("image_index") or 0),
                }
            )

        ratio = len(resolved_targets) / max(len(seed_targets), 1)
        if ratio < MIN_ALT_TEXT_RESOLUTION_RATIO:
            warnings.append(
                f"Resolved {len(resolved_targets)}/{len(seed_targets)} image target(s); minimum required is {int(MIN_ALT_TEXT_RESOLUTION_RATIO * 100)}%"
            )
            return [], warnings

        return resolved_targets, warnings

    async def _update_meta_description(
        self,
        *,
        resource_type: str,
        resource_id: str,
        proposed_value: str,
    ) -> tuple[dict[str, Any], str | None]:
        warning: str | None = None
        payloads: list[dict[str, Any]] = [
            {"meta": {"_yoast_wpseo_metadesc": proposed_value}},
            {"meta": {"rank_math_description": proposed_value}},
        ]
        # Only attempt the excerpt fallback on non-product resources.
        # On WooCommerce products, excerpt maps to short_description which
        # is visible on the product page — falling back silently would
        # overwrite client-facing content.
        if resource_type != "product":
            payloads.append({"excerpt": proposed_value})
        last_error: Exception | None = None
        for idx, payload in enumerate(payloads):
            try:
                await self.cms_client.update_resource(resource_type, resource_id, payload)
                resource = await self.cms_client.get_resource(resource_type, resource_id)
                current_value = _extract_current_field_value(resource, "meta_description")
                if current_value == proposed_value:
                    if "excerpt" in payload:
                        warning = "meta_description fallback to excerpt"
                    return resource, warning
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        if last_error is not None:
            raise last_error
        raise RuntimeError("Failed to persist meta description using available strategies")

    async def update_meta_description(
        self,
        *,
        resource_type: str,
        resource_id: str,
        proposed_value: str,
    ) -> tuple[dict[str, Any], str | None]:
        return await self._update_meta_description(
            resource_type=resource_type,
            resource_id=resource_id,
            proposed_value=proposed_value,
        )

    async def dry_run(self, action_ids: list[str]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for action_id in action_ids:
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError as exc:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": str(exc)})
                continue

            if not action:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": "Action not found"})
                continue

            if action.get("status") != STATUS_APPROVED:
                results.append({"action_id": action_id, "status": RESULT_SKIPPED_NOT_APPROVED, "error": None})
                continue

            if self._action_needs_reaudit(action):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Action requires re-audit before execution preview.",
                    }
                )
                continue

            quality_gate_error = self._quality_gate_error(action)
            if quality_gate_error:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": quality_gate_error,
                    }
                )
                continue

            active_execution = self._find_active_execution_for_action(str(action["id"]))
            if active_execution is not None:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                        "execution_id": str(active_execution.get("id") or ""),
                        "error": None,
                    }
                )
                continue

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=str(action["id"]),
                field=field or "unsupported",
                proposed_value=proposed_value,
                purpose="dry_run",
            )

            if not field:
                doc = self._build_execution_doc(
                    action=action,
                    mapping=None,
                    field="",
                    status=STATUS_SKIPPED_UNSUPPORTED,
                    dry_run=True,
                    execution_key=execution_key,
                    error_detail=f"Unsupported action type: {action_type}",
                    write_policy={
                        "mode": MANUAL_REVIEW,
                        "write_target": "unsupported",
                        "safe": False,
                    },
                )
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "execution_id": inserted["id"],
                        "field": "",
                        "error": inserted.get("error_detail"),
                    }
                )
                continue

            if field == "faq_schema":
                mapping = self._load_mapping(str(action.get("page_id") or ""))
                if mapping is None:
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_ERROR,
                            "field": field,
                            "error": "No CMS mapping found for action page",
                        }
                    )
                    continue

                policy = self._resolve_write_policy(action, mapping)
                if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                    warning = str(policy.get("warning") or "This change needs manual review before publishing.")
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_SKIPPED_UNSUPPORTED,
                        dry_run=True,
                        execution_key=execution_key,
                        error_detail=warning,
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "execution_id": inserted["id"],
                            "field": field,
                            "error": warning,
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                    continue

                support_error = self._faq_companion_support_error()
                faq_payload = _extract_faq_payload(action)
                if support_error or faq_payload is None:
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_SKIPPED_UNSUPPORTED,
                        dry_run=True,
                        execution_key=execution_key,
                        error_detail=support_error or "FAQ schema payload is invalid or incomplete",
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "execution_id": inserted["id"],
                            "field": field,
                            "error": inserted.get("error_detail"),
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                    continue

                try:
                    current_state = await self.cms_client.get_companion_faq(
                        str(mapping.get("cms_resource_type") or "page"),
                        str(mapping.get("cms_resource_id") or ""),
                    )
                    before = {
                        "enabled": bool(current_state.get("enabled")),
                        "faq_candidates": list(current_state.get("faq_candidates") or []),
                        "jsonld": current_state.get("jsonld"),
                        "summary": str(current_state.get("summary") or ""),
                        "remote_updated_at": current_state.get("updated_at"),
                    }
                    after = {
                        "enabled": True,
                        "faq_candidates": faq_payload["faq_candidates"],
                        "jsonld": faq_payload["jsonld"],
                        "summary": faq_payload["summary"],
                        "remote_updated_at": current_state.get("updated_at"),
                    }
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_DRY_RUN_OK,
                        dry_run=True,
                        execution_key=execution_key,
                        before_snapshot=before,
                        after_snapshot=after,
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_DRY_RUN_OK,
                            "execution_id": inserted["id"],
                            "field": field,
                            "error": None,
                            "diff_preview": _build_faq_diff_preview(current_state=current_state, proposed_payload=faq_payload),
                            "faq_preview": {
                                "current_enabled": before["enabled"],
                                "current_items": before["faq_candidates"],
                                "proposed_items": faq_payload["faq_candidates"],
                                "jsonld": faq_payload["jsonld"],
                            },
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_ERROR,
                            "field": field,
                            "error": str(exc),
                        }
                    )
                continue

            if field == "alt_text":
                policy = self._resolve_write_policy(action)
                resolved_targets, warnings = await self._resolve_alt_text_targets(action=action)
                if not resolved_targets:
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=None,
                        field=field,
                        status=STATUS_SKIPPED_UNSUPPORTED,
                        dry_run=True,
                        execution_key=execution_key,
                        error_detail="Alt text action requires manual review or unsupported CMS media resolution",
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "execution_id": inserted["id"],
                            "field": field,
                            "warnings": warnings,
                            "error": inserted.get("error_detail"),
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                    continue

                doc = self._build_execution_doc(
                    action=action,
                    mapping=None,
                    field=field,
                    status=STATUS_DRY_RUN_OK,
                    dry_run=True,
                    execution_key=execution_key,
                    before_snapshot={"targets": resolved_targets},
                    after_snapshot={"targets": resolved_targets},
                    write_policy=policy,
                )
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_DRY_RUN_OK,
                        "execution_id": inserted["id"],
                        "field": field,
                        "warnings": warnings or None,
                        "diff_preview": _build_alt_text_diff_preview(resolved_targets),
                        "error": None,
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                        "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                    }
                )
                continue

            mapping = self._load_mapping(str(action.get("page_id") or ""))
            if mapping is None:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_ERROR,
                        "field": field,
                        "error": "No CMS mapping found for action page",
                    }
                )
                continue

            try:
                policy = self._resolve_write_policy(action, mapping)
                if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                    warning = str(policy.get("warning") or "This change needs manual review before publishing.")
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_SKIPPED_UNSUPPORTED,
                        dry_run=True,
                        execution_key=execution_key,
                        error_detail=warning,
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "execution_id": inserted["id"],
                            "field": field,
                            "error": warning,
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                    continue

                if str(policy.get("write_target") or "").startswith("companion_seo"):
                    current_value, remote_updated_at = await self._read_companion_seo_value(
                        write_target=str(policy.get("write_target") or ""),
                        resource_type=str(mapping.get("cms_resource_type") or "page"),
                        resource_id=str(mapping.get("cms_resource_id") or ""),
                    )
                else:
                    resource = await self.cms_client.get_resource(
                        str(mapping.get("cms_resource_type") or "page"),
                        str(mapping.get("cms_resource_id") or ""),
                    )
                    current_value = _extract_current_field_value(resource, field)
                    remote_updated_at = _extract_resource_updated_at(resource)
                before = {
                    "value": current_value,
                    "remote_updated_at": remote_updated_at,
                    "etag": None,
                }
                after = {
                    "value": proposed_value,
                    "remote_updated_at": remote_updated_at,
                }
                doc = self._build_execution_doc(
                    action=action,
                    mapping=mapping,
                    field=field,
                    status=STATUS_DRY_RUN_OK,
                    dry_run=True,
                    execution_key=execution_key,
                    before_snapshot=before,
                    after_snapshot=after,
                    write_policy=policy,
                )
                inserted = self._insert_execution(doc)
                display_current = str((action.get("payload") or {}).get("current") or current_value)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_DRY_RUN_OK,
                        "execution_id": inserted["id"],
                        "field": field,
                        "error": None,
                        "current_value": display_current,
                        "proposed_value": proposed_value,
                        "warnings": [str(policy.get("warning"))] if policy.get("warning") else None,
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                        "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_ERROR,
                        "field": field,
                        "error": str(exc),
                    }
                )

        return {"results": results}

    async def dry_run_apply_v0(self, action_ids: list[str]) -> dict[str, Any]:
        """Preview the first controlled publish test without normal approval.

        This path is intentionally narrower than ``dry_run``. It accepts only
        explicit Apply/Publish V0 dry-run approvals for low-risk meta
        description candidates. Real apply still requires a separate
        confirmation and is not reachable from this method.
        """
        if not action_ids or len(action_ids) > APPLY_V0_MAX_DRY_RUN_BATCH:
            raise ValueError(f"action_ids must contain 1..{APPLY_V0_MAX_DRY_RUN_BATCH} IDs")

        results: list[dict[str, Any]] = []
        for action_id in action_ids:
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError as exc:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": str(exc)})
                continue

            if not action:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": "Action not found"})
                continue

            action_type = str(action.get("type") or "")
            if action_type not in APPLY_V0_SUPPORTED_ACTION_TYPES:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "This action type is not part of the first dry-run preview.",
                    }
                )
                continue

            approval_check = validate_apply_v0_dry_run_approval(
                project_id=self.project_id,
                action=action,
                db=self.db,
            )
            if not approval_check.get("ok"):
                reason = str(approval_check.get("reason") or "dry_run_approval_missing")
                status = RESULT_SKIPPED_NOT_APPROVED if reason == "dry_run_approval_missing" else STATUS_SKIPPED_UNSUPPORTED
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": status,
                        "error": (
                            "Approve this item for dry-run preview first."
                            if reason == "dry_run_approval_missing"
                            else "This candidate changed after approval. Review it again before preview."
                        ),
                        "block_reason": reason,
                    }
                )
                continue

            if self._action_needs_reaudit(action):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Action requires re-audit before execution preview.",
                        "block_reason": "stale_data",
                    }
                )
                continue

            quality_gate_error = self._quality_gate_error(action)
            if quality_gate_error:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": quality_gate_error,
                        "block_reason": "quality_gate_failed",
                    }
                )
                continue

            active_execution = self._find_active_execution_for_action(str(action["id"]))
            if active_execution is not None:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                        "execution_id": str(active_execution.get("id") or ""),
                        "error": None,
                    }
                )
                continue

            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=str(action["id"]),
                field=field or "unsupported",
                proposed_value=proposed_value,
                purpose="apply_v0_dry_run",
            )
            if action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION"}:
                mapping = self._load_mapping(str(action.get("page_id") or ""))
                if mapping is None:
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "field": field or "",
                            "error": "Page is not matched in the CMS yet.",
                            "block_reason": "cms_mapping_missing",
                        }
                    )
                    continue

                resource_type = str(mapping.get("cms_resource_type") or "page")
                if action_type == "UPDATE_META_DESCRIPTION" and resource_type == "product_cat":
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "field": field or "",
                            "error": "Category meta descriptions need public-page verification before controlled publishing.",
                            "block_reason": APPLY_V0_TAXONOMY_META_BLOCK_REASON,
                        }
                    )
                    continue

                policy = self._resolve_write_policy(action, mapping)
                if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "field": field or "",
                            "error": str(policy.get("warning") or "This change needs a safer publishing path before preview."),
                            "block_reason": "write_policy_not_safe",
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                        }
                    )
                    continue
                if not strong_apply_v0_text_suggestion(proposed_value, action_type=action_type):
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "field": field or "",
                            "error": "The suggested text needs review before preview.",
                            "block_reason": "weak_proposed_text",
                        }
                    )
                    continue

                try:
                    if str(policy.get("write_target") or "").startswith("companion_seo"):
                        current_value, remote_updated_at = await self._read_companion_seo_value(
                            write_target=str(policy.get("write_target") or ""),
                            resource_type=str(mapping.get("cms_resource_type") or "page"),
                            resource_id=str(mapping.get("cms_resource_id") or ""),
                        )
                    else:
                        resource = await self.cms_client.get_resource(
                            str(mapping.get("cms_resource_type") or "page"),
                            str(mapping.get("cms_resource_id") or ""),
                        )
                        current_value = _extract_current_field_value(resource, field or "")
                        remote_updated_at = _extract_resource_updated_at(resource)
                    before = {"value": current_value, "remote_updated_at": remote_updated_at, "etag": None}
                    after = {"value": proposed_value, "remote_updated_at": remote_updated_at}
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field or "",
                        status=STATUS_DRY_RUN_OK,
                        dry_run=True,
                        execution_key=execution_key,
                        before_snapshot=before,
                        after_snapshot=after,
                        write_policy=policy,
                    )
                    doc["approval_scope"] = "apply_v0_dry_run"
                    doc["dry_run_approval_id"] = str((approval_check.get("approval") or {}).get("_id") or "")
                    inserted = self._insert_execution(doc)
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_DRY_RUN_OK,
                            "execution_id": inserted["id"],
                            "approval_id": doc["dry_run_approval_id"],
                            "field": field or "",
                            "current_value": str((action.get("payload") or {}).get("current") or current_value),
                            "proposed_value": proposed_value,
                            "error": None,
                            "mode": policy.get("mode"),
                            "write_target": policy.get("write_target"),
                            "provider": policy.get("provider"),
                            "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                            "rollback_value_available": True,
                            "publish_requires_separate_confirmation": True,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_ERROR,
                            "field": field or "",
                            "error": str(exc),
                        }
                    )
                continue

            policy = self._resolve_write_policy(action)
            if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "field": field or "alt_text",
                        "error": str(policy.get("warning") or "This change needs a safer publishing path before preview."),
                        "block_reason": "write_policy_not_safe",
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                        "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                    }
                )
                continue
            resolved_targets, warnings = await self._resolve_alt_text_targets(action=action)
            if any(not strong_apply_v0_alt_suggestion(target.get("proposed_alt")) for target in resolved_targets):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "field": field or "alt_text",
                        "error": "The suggested alt text is not specific enough for preview.",
                        "block_reason": "alt_text_suggestion_missing",
                    }
                )
                continue
            if not resolved_targets:
                doc = self._build_execution_doc(
                    action=action,
                    mapping=None,
                    field=field or "alt_text",
                    status=STATUS_SKIPPED_UNSUPPORTED,
                    dry_run=True,
                    execution_key=execution_key,
                    error_detail="Image target is not ready for a safe preview.",
                    write_policy=policy,
                )
                doc["approval_scope"] = "apply_v0_dry_run"
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "execution_id": inserted["id"],
                        "field": field or "alt_text",
                        "warnings": warnings,
                        "error": inserted.get("error_detail"),
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                        "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                    }
                )
                continue

            resolved_approval_check = validate_apply_v0_dry_run_approval(
                project_id=self.project_id,
                action=action,
                resolved_targets=resolved_targets,
                db=self.db,
            )
            if not resolved_approval_check.get("ok"):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "field": field or "alt_text",
                        "error": "This candidate changed after approval. Review it again before preview.",
                        "block_reason": str(resolved_approval_check.get("reason") or "candidate_changed_after_approval"),
                    }
                )
                continue

            approval = resolved_approval_check.get("approval") or {}
            doc = self._build_execution_doc(
                action=action,
                mapping=None,
                field=field or "alt_text",
                status=STATUS_DRY_RUN_OK,
                dry_run=True,
                execution_key=execution_key,
                before_snapshot={"targets": resolved_targets},
                after_snapshot={"targets": resolved_targets},
                write_policy=policy,
            )
            doc["approval_scope"] = "apply_v0_dry_run"
            doc["dry_run_approval_id"] = str(approval.get("_id") or "")
            inserted = self._insert_execution(doc)
            results.append(
                {
                    "action_id": str(action["id"]),
                    "status": STATUS_DRY_RUN_OK,
                    "execution_id": inserted["id"],
                    "approval_id": str(approval.get("_id") or ""),
                    "field": field or "alt_text",
                    "warnings": warnings or None,
                    "diff_preview": _build_alt_text_diff_preview(resolved_targets),
                    "error": None,
                    "mode": policy.get("mode"),
                    "write_target": policy.get("write_target"),
                    "provider": policy.get("provider"),
                    "applies_to_visible_content": bool(policy.get("applies_to_visible_content")),
                    "rollback_value_available": True,
                    "publish_requires_separate_confirmation": True,
                }
            )

        return {
            "results": results,
            "guardrails": [
                "This endpoint previews the approved changes only.",
                "No CMS content is changed.",
                "Real publish still requires a separate confirmation.",
            ],
        }

    async def execute_apply_v0(self, action_ids: list[str]) -> dict[str, Any]:
        """Publish the first controlled V0 batch after a successful preview.

        This is intentionally narrower than ``execute``. It only publishes
        meta descriptions through the SmartGEO Companion SEO field, and only
        when the same candidate was approved and previewed successfully first.
        """
        if not action_ids or len(action_ids) > APPLY_V0_MAX_DRY_RUN_BATCH:
            raise ValueError(f"action_ids must contain 1..{APPLY_V0_MAX_DRY_RUN_BATCH} IDs")

        results: list[dict[str, Any]] = []
        for action_id in action_ids:
            inserted_execution_id: str | None = None
            remote_apply_succeeded = False
            execution_key = ""
            mapping: dict[str, Any] | None = None
            policy: dict[str, Any] | None = None
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError as exc:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": str(exc)})
                continue

            if not action:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": "Action not found"})
                continue

            action_id_str = str(action["id"])
            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=action_id_str,
                field=field or "unsupported",
                proposed_value=proposed_value,
                purpose="apply_v0_execute",
            )

            if action_type != "UPDATE_META_DESCRIPTION" or field != "meta_description":
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Controlled publish V0 is limited to meta descriptions.",
                        "block_reason": "unsupported_action_type",
                    }
                )
                continue

            approval_check = validate_apply_v0_dry_run_approval(
                project_id=self.project_id,
                action=action,
                db=self.db,
            )
            if not approval_check.get("ok"):
                reason = str(approval_check.get("reason") or "dry_run_approval_missing")
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": RESULT_SKIPPED_NOT_APPROVED,
                        "error": (
                            "Approve and preview this change before publishing."
                            if reason == "dry_run_approval_missing"
                            else "This candidate changed after approval. Review it again before publishing."
                        ),
                        "block_reason": reason,
                    }
                )
                continue

            approval = approval_check.get("approval") or {}
            approval_id = str(approval.get("_id") or "")
            preview = self._find_apply_v0_preview_for_action(action_id_str, approval_id)
            if not preview:
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Preview this approved change before publishing.",
                        "block_reason": "preview_required",
                    }
                )
                continue

            if self._action_needs_reaudit(action):
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Action requires re-audit before publishing.",
                        "block_reason": "stale_data",
                    }
                )
                continue

            quality_gate_error = self._quality_gate_error(action)
            if quality_gate_error:
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": quality_gate_error,
                        "block_reason": "quality_gate_failed",
                    }
                )
                continue

            active_execution = self._find_active_execution_for_action(action_id_str)
            if active_execution is not None:
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                        "execution_id": str(active_execution.get("id") or ""),
                        "error": None,
                    }
                )
                continue

            existing = self._col_executions().find_one(
                {
                    "project_id": self.project_id,
                    "execution_key": execution_key,
                    "status": STATUS_APPLIED,
                }
            )
            if existing:
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": RESULT_SKIPPED_IDEMPOTENT,
                        "execution_id": str(existing.get("_id")),
                        "error": None,
                    }
                )
                continue

            mapping = self._load_mapping(str(action.get("page_id") or ""))
            if mapping is None:
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Page is not matched in the CMS yet.",
                        "block_reason": "cms_mapping_missing",
                    }
                )
                continue

            policy = self._resolve_write_policy(action, mapping)
            if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": str(policy.get("warning") or "This change needs a safer publishing path before publishing."),
                        "block_reason": "write_policy_not_safe",
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                    }
                )
                continue

            write_target = str(policy.get("write_target") or "")
            if write_target != "companion_seo_meta_description":
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Controlled publish V0 requires SmartGEO Companion meta description support.",
                        "block_reason": "companion_meta_description_required",
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                    }
                )
                continue

            if not strong_apply_v0_text_suggestion(proposed_value, action_type=action_type):
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "The suggested meta description needs review before publishing.",
                        "block_reason": "weak_proposed_text",
                    }
                )
                continue

            resource_type = str(mapping.get("cms_resource_type") or "page")
            resource_id = str(mapping.get("cms_resource_id") or "")
            if resource_type == "product_cat":
                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Category meta descriptions need public-page verification before controlled publishing.",
                        "block_reason": APPLY_V0_TAXONOMY_META_BLOCK_REASON,
                        "mode": policy.get("mode"),
                        "write_target": policy.get("write_target"),
                        "provider": policy.get("provider"),
                    }
                )
                continue

            try:
                current_value, before_remote = await self._read_companion_seo_value(
                    write_target=write_target,
                    resource_type=resource_type,
                    resource_id=resource_id,
                )
                preview_before = str((preview.get("before_snapshot") or {}).get("value") or "")
                if current_value != preview_before:
                    results.append(
                        {
                            "action_id": action_id_str,
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "error": "The WordPress SEO field changed after preview. Preview it again before publishing.",
                            "block_reason": "preview_stale",
                        }
                    )
                    continue

                now = _utc_now()
                claim = self._col_actions().find_one_and_update(
                    {
                        "_id": validate_object_id(action_id_str, "action_id"),
                        "project_id": self.project_id,
                        "status": "PROPOSED",
                        "$or": [
                            {"execution_claim_key": {"$exists": False}},
                            {"execution_claim_key": None},
                        ],
                    },
                    {
                        "$set": {
                            "execution_claim_key": execution_key,
                            "execution_claimed_at": now,
                            "updated_at": now,
                        }
                    },
                    return_document=ReturnDocument.AFTER,
                )
                if claim is None:
                    current = self._fetch_action_for_project(action_id_str)
                    status = (
                        RESULT_SKIPPED_NOT_APPROVED
                        if current and current.get("status") != "PROPOSED"
                        else RESULT_SKIPPED_ALREADY_CLAIMED
                    )
                    results.append({"action_id": action_id_str, "status": status, "error": None})
                    continue

                applying_doc = self._build_execution_doc(
                    action=action,
                    mapping=mapping,
                    field=field,
                    status=STATUS_APPLYING,
                    dry_run=False,
                    execution_key=execution_key,
                    before_snapshot={
                        "value": current_value,
                        "remote_updated_at": before_remote,
                        "etag": None,
                    },
                    after_snapshot={
                        "value": proposed_value,
                        "remote_updated_at": None,
                    },
                    write_policy=policy,
                )
                applying_doc["approval_scope"] = "apply_v0_publish"
                applying_doc["dry_run_approval_id"] = approval_id
                applying_doc["preview_execution_id"] = str(preview.get("id") or preview.get("_id") or "")
                inserted = self._insert_execution(applying_doc)
                inserted_execution_id = inserted["id"]

                after_value, after_remote = await self._apply_companion_seo_value(
                    write_target=write_target,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    value=proposed_value,
                )
                remote_apply_succeeded = True
                applied_now = _utc_now()

                self._col_executions().update_one(
                    {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                    {
                        "$set": {
                            "status": STATUS_APPLIED,
                            "after_snapshot": {
                                "value": after_value,
                                "remote_updated_at": after_remote,
                            },
                            "applied_at": applied_now,
                            "rollback_safe": True,
                            "rollback_conflict_reason": None,
                            "reconcile_needed": False,
                            "updated_at": applied_now,
                            "error_detail": None,
                        }
                    },
                )

                self._col_actions().update_one(
                    {
                        "_id": validate_object_id(action_id_str, "action_id"),
                        "project_id": self.project_id,
                        "status": "PROPOSED",
                        "execution_claim_key": execution_key,
                    },
                    {
                        "$set": {
                            "status": STATUS_APPLIED,
                            "applied_at": applied_now,
                            "updated_at": applied_now,
                        },
                        "$unset": {
                            "execution_claim_key": "",
                            "execution_claimed_at": "",
                        },
                    },
                )

                self._schedule_post_apply_recrawl(
                    page_url=str(action.get("url") or mapping.get("url") or ""),
                    applied_at=applied_now,
                )
                self._create_measurement_job(action=action, execution_id=inserted_execution_id)

                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_APPLIED,
                        "execution_id": inserted_execution_id,
                        "error": None,
                        "field": field,
                        "write_target": write_target,
                        "provider": policy.get("provider"),
                        "rollback_value_available": True,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                error_text = str(exc)
                if inserted_execution_id:
                    if remote_apply_succeeded:
                        self._mark_apply_reconcile_needed(inserted_execution_id, error_text)
                    else:
                        self._col_executions().update_one(
                            {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                            {
                                "$set": {
                                    "status": STATUS_APPLY_FAILED,
                                    "error_detail": error_text,
                                    "updated_at": _utc_now(),
                                }
                            },
                        )
                else:
                    failed_doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field or "meta_description",
                        status=STATUS_APPLY_FAILED,
                        dry_run=False,
                        execution_key=execution_key,
                        error_detail=error_text,
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(failed_doc)
                    inserted_execution_id = inserted["id"]

                self._col_actions().update_one(
                    {
                        "_id": validate_object_id(action_id_str, "action_id"),
                        "project_id": self.project_id,
                        "execution_claim_key": execution_key,
                    },
                    {
                        "$unset": {
                            "execution_claim_key": "",
                            "execution_claimed_at": "",
                        },
                        "$set": {"updated_at": _utc_now()},
                    },
                )

                results.append(
                    {
                        "action_id": action_id_str,
                        "status": STATUS_APPLY_FAILED,
                        "execution_id": inserted_execution_id,
                        "error": error_text,
                    }
                )

            await asyncio.sleep(1)

        return {
            "results": results,
            "guardrails": [
                "Only previewed meta descriptions are eligible.",
                "Product Schema, titles, and alt text are not published by Apply V0.",
                "Rollback data is saved before WordPress is changed.",
            ],
        }

    async def execute(self, action_ids: list[str]) -> dict[str, Any]:
        results: list[dict[str, Any]] = []

        for action_id in action_ids:
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError as exc:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": str(exc)})
                continue

            if not action:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": "Action not found"})
                continue

            if self._action_needs_reaudit(action):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Action requires re-audit before execution.",
                    }
                )
                continue

            quality_gate_error = self._quality_gate_error(action)
            if quality_gate_error:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": quality_gate_error,
                    }
                )
                continue

            active_execution = self._find_active_execution_for_action(str(action["id"]))
            if active_execution is not None:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                        "execution_id": str(active_execution.get("id") or ""),
                        "error": None,
                    }
                )
                continue

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=str(action["id"]),
                field=field or "unsupported",
                proposed_value=proposed_value,
                purpose="execute",
            )

            if not field:
                doc = self._build_execution_doc(
                    action=action,
                    mapping=None,
                    field="",
                    status=STATUS_SKIPPED_UNSUPPORTED,
                    dry_run=False,
                    execution_key=execution_key,
                    error_detail=f"Unsupported action type: {action_type}",
                )
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "execution_id": inserted["id"],
                        "error": inserted.get("error_detail"),
                    }
                )
                continue

            existing = self._col_executions().find_one(
                {
                    "project_id": self.project_id,
                    "execution_key": execution_key,
                    "status": STATUS_APPLIED,
                }
            )
            if existing:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_SKIPPED_IDEMPOTENT,
                        "execution_id": str(existing.get("_id")),
                        "error": None,
                    }
                )
                continue

            if field == "faq_schema":
                inserted_execution_id: str | None = None
                remote_apply_succeeded = False
                try:
                    now = _utc_now()
                    claim = self._col_actions().find_one_and_update(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPROVED,
                            "$or": [
                                {"execution_claim_key": {"$exists": False}},
                                {"execution_claim_key": None},
                            ],
                        },
                        {
                            "$set": {
                                "execution_claim_key": execution_key,
                                "execution_claimed_at": now,
                                "updated_at": now,
                            }
                        },
                        return_document=ReturnDocument.AFTER,
                    )

                    if claim is None:
                        current = self._fetch_action_for_project(str(action["id"]))
                        if current and current.get("status") != STATUS_APPROVED:
                            status = RESULT_SKIPPED_NOT_APPROVED
                        else:
                            status = RESULT_SKIPPED_ALREADY_CLAIMED
                        results.append({"action_id": str(action["id"]), "status": status, "error": None})
                        continue

                    support_error = self._faq_companion_support_error()
                    faq_payload = _extract_faq_payload(action)
                    if support_error or faq_payload is None:
                        doc = self._build_execution_doc(
                            action=action,
                            mapping=None,
                            field=field,
                            status=STATUS_SKIPPED_UNSUPPORTED,
                            dry_run=False,
                            execution_key=execution_key,
                            error_detail=support_error or "FAQ schema payload is invalid or incomplete",
                        )
                        inserted = self._insert_execution(doc)
                        results.append(
                            {
                                "action_id": str(action["id"]),
                                "status": STATUS_SKIPPED_UNSUPPORTED,
                                "execution_id": inserted["id"],
                                "error": inserted.get("error_detail"),
                            }
                        )
                        self._col_actions().update_one(
                            {
                                "_id": validate_object_id(str(action["id"]), "action_id"),
                                "project_id": self.project_id,
                                "execution_claim_key": execution_key,
                            },
                            {
                                "$unset": {
                                    "execution_claim_key": "",
                                    "execution_claimed_at": "",
                                },
                                "$set": {"updated_at": _utc_now()},
                            },
                        )
                        continue

                    mapping = self._load_mapping(str(action.get("page_id") or ""))
                    if mapping is None:
                        raise RuntimeError("No CMS mapping found for action page")

                    resource_type = str(mapping.get("cms_resource_type") or "page")
                    resource_id = str(mapping.get("cms_resource_id") or "")
                    current_state = await self.cms_client.get_companion_faq(resource_type, resource_id)

                    applying_doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_APPLYING,
                        dry_run=False,
                        execution_key=execution_key,
                        before_snapshot={
                            "enabled": bool(current_state.get("enabled")),
                            "faq_candidates": list(current_state.get("faq_candidates") or []),
                            "jsonld": current_state.get("jsonld"),
                            "summary": str(current_state.get("summary") or ""),
                            "remote_updated_at": current_state.get("updated_at"),
                        },
                        after_snapshot={
                            "enabled": True,
                            "faq_candidates": list(faq_payload["faq_candidates"]),
                            "jsonld": faq_payload["jsonld"],
                            "summary": faq_payload["summary"],
                            "remote_updated_at": None,
                        },
                    )
                    inserted = self._insert_execution(applying_doc)
                    inserted_execution_id = inserted["id"]

                    after_state = await self.cms_client.upsert_companion_faq(
                        resource_type,
                        resource_id,
                        {
                            "enabled": True,
                            "summary": faq_payload["summary"],
                            "faq_candidates": faq_payload["faq_candidates"],
                            "jsonld": faq_payload["jsonld"],
                            "source": {
                                "action_id": str(action["id"]),
                                "project_id": self.project_id,
                                "applied_by": self.user_id,
                            },
                        },
                    )
                    remote_apply_succeeded = True
                    applied_now = _utc_now()

                    self._col_executions().update_one(
                        {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                        {
                            "$set": {
                                "status": STATUS_APPLIED,
                                "after_snapshot": {
                                    "enabled": bool(after_state.get("enabled")),
                                    "faq_candidates": list(after_state.get("faq_candidates") or []),
                                    "jsonld": after_state.get("jsonld"),
                                    "summary": str(after_state.get("summary") or ""),
                                    "remote_updated_at": after_state.get("updated_at"),
                                },
                                "applied_at": applied_now,
                                "reconcile_needed": False,
                                "updated_at": applied_now,
                            }
                        },
                    )

                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPROVED,
                            "execution_claim_key": execution_key,
                        },
                        {
                            "$set": {
                                "status": STATUS_APPLIED,
                                "applied_at": applied_now,
                                "updated_at": applied_now,
                            },
                            "$unset": {
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                            },
                        },
                    )

                    self._schedule_post_apply_recrawl(
                        page_url=str(action.get("url") or mapping.get("url") or ""),
                        applied_at=applied_now,
                    )
                    self._create_measurement_job(action=action, execution_id=inserted_execution_id)

                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_APPLIED,
                            "execution_id": inserted_execution_id,
                            "error": None,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    error_text = str(exc)
                    if inserted_execution_id:
                        if remote_apply_succeeded:
                            self._mark_apply_reconcile_needed(inserted_execution_id, error_text)
                        else:
                            self._col_executions().update_one(
                                {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                                {
                                    "$set": {
                                        "status": STATUS_APPLY_FAILED,
                                        "error_detail": error_text,
                                        "updated_at": _utc_now(),
                                    }
                                },
                            )
                    else:
                        failed_doc = self._build_execution_doc(
                            action=action,
                            mapping=None,
                            field=field,
                            status=STATUS_APPLY_FAILED,
                            dry_run=False,
                            execution_key=execution_key,
                            error_detail=error_text,
                        )
                        inserted = self._insert_execution(failed_doc)
                        inserted_execution_id = inserted["id"]

                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "execution_claim_key": execution_key,
                        },
                        {
                            "$unset": {
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                            },
                            "$set": {"updated_at": _utc_now()},
                        },
                    )

                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_APPLY_FAILED,
                            "execution_id": inserted_execution_id,
                            "error": error_text,
                        }
                    )

                await asyncio.sleep(1)
                continue

            if field == "alt_text":
                inserted_execution_id: str | None = None
                remote_apply_succeeded = False
                try:
                    now = _utc_now()
                    claim = self._col_actions().find_one_and_update(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPROVED,
                            "$or": [
                                {"execution_claim_key": {"$exists": False}},
                                {"execution_claim_key": None},
                            ],
                        },
                        {
                            "$set": {
                                "execution_claim_key": execution_key,
                                "execution_claimed_at": now,
                                "updated_at": now,
                            }
                        },
                        return_document=ReturnDocument.AFTER,
                    )

                    if claim is None:
                        current = self._fetch_action_for_project(str(action["id"]))
                        if current and current.get("status") != STATUS_APPROVED:
                            status = RESULT_SKIPPED_NOT_APPROVED
                        else:
                            status = RESULT_SKIPPED_ALREADY_CLAIMED
                        results.append({"action_id": str(action["id"]), "status": status, "error": None})
                        continue

                    resolved_targets, warnings = await self._resolve_alt_text_targets(action=action)
                    if not resolved_targets:
                        doc = self._build_execution_doc(
                            action=action,
                            mapping=None,
                            field=field,
                            status=STATUS_SKIPPED_UNSUPPORTED,
                            dry_run=False,
                            execution_key=execution_key,
                            error_detail="Alt text action requires manual review or unsupported CMS media resolution",
                        )
                        inserted = self._insert_execution(doc)
                        results.append(
                            {
                                "action_id": str(action["id"]),
                                "status": STATUS_SKIPPED_UNSUPPORTED,
                                "execution_id": inserted["id"],
                                "warnings": warnings or None,
                                "error": inserted.get("error_detail"),
                            }
                        )
                        self._col_actions().update_one(
                            {
                                "_id": validate_object_id(str(action["id"]), "action_id"),
                                "project_id": self.project_id,
                                "execution_claim_key": execution_key,
                            },
                            {
                                "$unset": {
                                    "execution_claim_key": "",
                                    "execution_claimed_at": "",
                                },
                                "$set": {"updated_at": _utc_now()},
                            },
                        )
                        continue

                    applying_doc = self._build_execution_doc(
                        action=action,
                        mapping=None,
                        field=field,
                        status=STATUS_APPLYING,
                        dry_run=False,
                        execution_key=execution_key,
                        before_snapshot={"targets": resolved_targets},
                        after_snapshot={
                            "targets": [
                                {
                                    **target,
                                    "current_alt": _normalize_alt_text_value(target.get("proposed_alt")),
                                }
                                for target in resolved_targets
                            ]
                        },
                    )
                    inserted = self._insert_execution(applying_doc)
                    inserted_execution_id = inserted["id"]

                    after_targets: list[dict[str, Any]] = []
                    for target in resolved_targets:
                        media_id = str(target.get("media_id") or "")
                        proposed_alt = _normalize_alt_text_value(target.get("proposed_alt"))
                        await self.cms_client.update_media_alt_text(int(media_id), proposed_alt)
                        media_after = await self.cms_client.get_media(int(media_id))
                        after_targets.append(
                            {
                                **target,
                                "current_alt": _normalize_alt_text_value(media_after.get("alt_text")),
                            }
                        )
                    remote_apply_succeeded = True
                    applied_now = _utc_now()

                    self._col_executions().update_one(
                        {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                        {
                            "$set": {
                                "status": STATUS_APPLIED,
                                "after_snapshot": {"targets": after_targets},
                                "applied_at": applied_now,
                                "reconcile_needed": False,
                                "updated_at": applied_now,
                                "warning_detail": "\n".join(warnings) if warnings else None,
                                "error_detail": None,
                            }
                        },
                    )

                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPROVED,
                            "execution_claim_key": execution_key,
                        },
                        {
                            "$set": {
                                "status": STATUS_APPLIED,
                                "applied_at": applied_now,
                                "updated_at": applied_now,
                            },
                            "$unset": {
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                            },
                        },
                    )

                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_APPLIED,
                            "execution_id": inserted_execution_id,
                            "warnings": warnings or None,
                            "error": None,
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    error_text = str(exc)
                    if inserted_execution_id:
                        if remote_apply_succeeded:
                            self._mark_apply_reconcile_needed(inserted_execution_id, error_text)
                        else:
                            self._col_executions().update_one(
                                {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                                {
                                    "$set": {
                                        "status": STATUS_APPLY_FAILED,
                                        "error_detail": error_text,
                                        "updated_at": _utc_now(),
                                    }
                                },
                            )
                    else:
                        failed_doc = self._build_execution_doc(
                            action=action,
                            mapping=None,
                            field=field,
                            status=STATUS_APPLY_FAILED,
                            dry_run=False,
                            execution_key=execution_key,
                            error_detail=error_text,
                        )
                        inserted = self._insert_execution(failed_doc)
                        inserted_execution_id = inserted["id"]

                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "execution_claim_key": execution_key,
                        },
                        {
                            "$unset": {
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                            },
                            "$set": {"updated_at": _utc_now()},
                        },
                    )

                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_APPLY_FAILED,
                            "execution_id": inserted_execution_id,
                            "error": error_text,
                        }
                    )

                await asyncio.sleep(1)
                continue

            now = _utc_now()
            claim = self._col_actions().find_one_and_update(
                {
                    "_id": validate_object_id(str(action["id"]), "action_id"),
                    "project_id": self.project_id,
                    "status": STATUS_APPROVED,
                    "$or": [
                        {"execution_claim_key": {"$exists": False}},
                        {"execution_claim_key": None},
                    ],
                },
                {
                    "$set": {
                        "execution_claim_key": execution_key,
                        "execution_claimed_at": now,
                        "updated_at": now,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )

            if claim is None:
                current = self._fetch_action_for_project(str(action["id"]))
                if current and current.get("status") != STATUS_APPROVED:
                    status = RESULT_SKIPPED_NOT_APPROVED
                else:
                    status = RESULT_SKIPPED_ALREADY_CLAIMED
                results.append({"action_id": str(action["id"]), "status": status, "error": None})
                continue

            inserted_execution_id: str | None = None
            remote_apply_succeeded = False
            try:
                mapping = self._load_mapping(str(action.get("page_id") or ""))
                if mapping is None:
                    raise RuntimeError("No CMS mapping found for action page")

                policy = self._resolve_write_policy(action, mapping)
                if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                    warning = str(policy.get("warning") or "This change needs manual review before publishing.")
                    doc = self._build_execution_doc(
                        action=action,
                        mapping=mapping,
                        field=field,
                        status=STATUS_SKIPPED_UNSUPPORTED,
                        dry_run=False,
                        execution_key=execution_key,
                        error_detail=warning,
                        write_policy=policy,
                    )
                    inserted = self._insert_execution(doc)
                    inserted_execution_id = inserted["id"]
                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(str(action["id"]), "action_id"),
                            "project_id": self.project_id,
                            "execution_claim_key": execution_key,
                        },
                        {
                            "$unset": {
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                            },
                            "$set": {"updated_at": _utc_now()},
                        },
                    )
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "execution_id": inserted_execution_id,
                            "error": warning,
                        }
                    )
                    await asyncio.sleep(1)
                    continue

                resource_type = str(mapping.get("cms_resource_type") or "page")
                resource_id = str(mapping.get("cms_resource_id") or "")
                if str(policy.get("write_target") or "").startswith("companion_seo"):
                    current_value, before_remote = await self._read_companion_seo_value(
                        write_target=str(policy.get("write_target") or ""),
                        resource_type=resource_type,
                        resource_id=resource_id,
                    )
                else:
                    resource_before = await self.cms_client.get_resource(resource_type, resource_id)
                    current_value = _extract_current_field_value(resource_before, field)
                    before_remote = _extract_resource_updated_at(resource_before)

                applying_doc = self._build_execution_doc(
                    action=action,
                    mapping=mapping,
                    field=field,
                    status=STATUS_APPLYING,
                    dry_run=False,
                    execution_key=execution_key,
                    before_snapshot={
                        "value": current_value,
                        "remote_updated_at": before_remote,
                        "etag": None,
                    },
                    after_snapshot={
                        "value": proposed_value,
                        "remote_updated_at": None,
                    },
                    write_policy=policy,
                )
                inserted = self._insert_execution(applying_doc)
                inserted_execution_id = inserted["id"]

                warning: str | None = None
                if str(policy.get("write_target") or "").startswith("companion_seo"):
                    after_value, after_remote = await self._apply_companion_seo_value(
                        write_target=str(policy.get("write_target") or ""),
                        resource_type=resource_type,
                        resource_id=resource_id,
                        value=proposed_value,
                    )
                    remote_apply_succeeded = True
                elif field == "meta_description":
                    resource_after, warning = await self._update_meta_description(
                        resource_type=resource_type,
                        resource_id=resource_id,
                        proposed_value=proposed_value,
                    )
                    remote_apply_succeeded = True
                    after_value = _extract_current_field_value(resource_after, field)
                    after_remote = _extract_resource_updated_at(resource_after)
                else:
                    await self.cms_client.update_resource(resource_type, resource_id, {field: proposed_value})
                    remote_apply_succeeded = True
                    resource_after = await self.cms_client.get_resource(resource_type, resource_id)
                    after_value = _extract_current_field_value(resource_after, field)
                    after_remote = _extract_resource_updated_at(resource_after)
                applied_now = _utc_now()

                self._col_executions().update_one(
                    {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                    {
                        "$set": {
                            "status": STATUS_APPLIED,
                            "after_snapshot": {
                                "value": after_value,
                                "remote_updated_at": after_remote,
                            },
                            "applied_at": applied_now,
                            "rollback_safe": True,
                            "rollback_conflict_reason": None,
                            "reconcile_needed": False,
                            "updated_at": applied_now,
                            "warning_detail": warning,
                            "error_detail": None,
                        }
                    },
                )

                self._col_actions().update_one(
                    {
                        "_id": validate_object_id(str(action["id"]), "action_id"),
                        "project_id": self.project_id,
                        "status": STATUS_APPROVED,
                        "execution_claim_key": execution_key,
                    },
                    {
                        "$set": {
                            "status": STATUS_APPLIED,
                            "applied_at": applied_now,
                            "updated_at": applied_now,
                        },
                        "$unset": {
                            "execution_claim_key": "",
                            "execution_claimed_at": "",
                        },
                    },
                )

                self._schedule_post_apply_recrawl(
                    page_url=str(action.get("url") or mapping.get("url") or ""),
                    applied_at=applied_now,
                )
                self._create_measurement_job(action=action, execution_id=inserted_execution_id)

                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_APPLIED,
                        "execution_id": inserted_execution_id,
                        "error": None,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                error_text = str(exc)
                if inserted_execution_id:
                    if remote_apply_succeeded:
                        self._mark_apply_reconcile_needed(inserted_execution_id, error_text)
                    else:
                        self._col_executions().update_one(
                            {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                            {
                                "$set": {
                                    "status": STATUS_APPLY_FAILED,
                                    "error_detail": error_text,
                                    "updated_at": _utc_now(),
                                }
                            },
                        )
                else:
                    failed_doc = self._build_execution_doc(
                        action=action,
                        mapping=None,
                        field=field,
                        status=STATUS_APPLY_FAILED,
                        dry_run=False,
                        execution_key=execution_key,
                        error_detail=error_text,
                    )
                    inserted = self._insert_execution(failed_doc)
                    inserted_execution_id = inserted["id"]

                self._col_actions().update_one(
                    {
                        "_id": validate_object_id(str(action["id"]), "action_id"),
                        "project_id": self.project_id,
                        "execution_claim_key": execution_key,
                    },
                    {
                        "$unset": {
                            "execution_claim_key": "",
                            "execution_claimed_at": "",
                        },
                        "$set": {"updated_at": _utc_now()},
                    },
                )

                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_APPLY_FAILED,
                        "execution_id": inserted_execution_id,
                        "error": error_text,
                    }
                )

            await asyncio.sleep(1)

        return {"results": results}

    async def rollback(self, execution_id: str, *, force: bool = False) -> dict[str, Any]:
        oid = validate_object_id(execution_id, "execution_id")
        allowed_statuses = [STATUS_APPLIED, STATUS_ROLLBACK_CONFLICT] if force else [STATUS_APPLIED]
        execution = self._col_executions().find_one(
            {"_id": oid, "project_id": self.project_id, "status": {"$in": allowed_statuses}}
        )
        if execution is None:
            raise ValueError("Execution not found or not in APPLIED status")

        action_id = str(execution.get("action_id") or "")
        field = str(execution.get("field") or "")
        resource_type = str(execution.get("cms_resource_type") or "")
        resource_id = str(execution.get("cms_resource_id") or "")
        write_target = str(execution.get("write_target") or "")
        before_value = str((execution.get("before_snapshot") or {}).get("value") or "")
        after_value = str((execution.get("after_snapshot") or {}).get("value") or "")
        after_remote = parse_datetime_optional((execution.get("after_snapshot") or {}).get("remote_updated_at"))

        if field == "faq_schema":
            support_error = self._faq_companion_support_error()
            if support_error:
                raise ValueError(support_error)
            remote_rollback_succeeded = False

            before_state = execution.get("before_snapshot") or {}
            after_state = execution.get("after_snapshot") or {}
            current_state = await self.cms_client.get_companion_faq(resource_type, resource_id)

            has_conflict = (
                bool(current_state.get("enabled")) != bool(after_state.get("enabled"))
                or stable_json(current_state.get("faq_candidates") or []) != stable_json(after_state.get("faq_candidates") or [])
                or stable_json(current_state.get("jsonld") or {}) != stable_json(after_state.get("jsonld") or {})
            )
            if has_conflict and not force:
                reason = "SmartGEO Companion FAQ state changed since apply"
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLBACK_CONFLICT,
                            "rollback_conflict_reason": reason,
                            "updated_at": _utc_now(),
                        }
                    },
                )
                return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

            if bool(before_state.get("enabled")) and list(before_state.get("faq_candidates") or []):
                await self.cms_client.upsert_companion_faq(
                    resource_type,
                    resource_id,
                    {
                        "enabled": True,
                        "summary": str(before_state.get("summary") or ""),
                        "faq_candidates": list(before_state.get("faq_candidates") or []),
                        "jsonld": before_state.get("jsonld") or {},
                        "source": {
                            "rollback_execution_id": execution_id,
                            "project_id": self.project_id,
                            "rolled_back_by": self.user_id,
                        },
                    },
                )
            else:
                await self.cms_client.delete_companion_faq(resource_type, resource_id)
            remote_rollback_succeeded = True
            try:
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLED_BACK,
                            "rolled_back_at": _utc_now(),
                            "updated_at": _utc_now(),
                        }
                    },
                )

                if action_id:
                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(action_id, "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPLIED,
                        },
                        {
                            "$set": {
                                "status": STATUS_APPROVED,
                                "updated_at": _utc_now(),
                            },
                            "$unset": {
                                "applied_at": "",
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                                "superseded_by_job_id": "",
                            },
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                if remote_rollback_succeeded:
                    reason = f"{REMOTE_ROLLBACK_RECONCILE_MESSAGE} Original error: {exc}"
                    self._mark_rollback_reconcile_needed(execution_id, str(exc))
                    return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}
                raise

            return {"execution_id": execution_id, "status": STATUS_ROLLED_BACK, "error": None}

        if write_target in {"companion_seo_title", "companion_seo_meta_description"}:
            support_error = self._seo_companion_support_error()
            if support_error:
                raise ValueError(support_error)

            current_value, _ = await self._read_companion_seo_value(
                write_target=write_target,
                resource_type=resource_type,
                resource_id=resource_id,
            )
            if current_value != after_value and not force:
                reason = "CMS SEO field changed since apply"
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLBACK_CONFLICT,
                            "rollback_conflict_reason": reason,
                            "updated_at": _utc_now(),
                        }
                    },
                )
                return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

            try:
                await self._apply_companion_seo_value(
                    write_target=write_target,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    value=before_value,
                )
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLED_BACK,
                            "rolled_back_at": _utc_now(),
                            "updated_at": _utc_now(),
                        }
                    },
                )

                if action_id:
                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(action_id, "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPLIED,
                        },
                        {
                            "$set": {
                                "status": STATUS_APPROVED,
                                "updated_at": _utc_now(),
                            },
                            "$unset": {
                                "applied_at": "",
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                                "superseded_by_job_id": "",
                            },
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                reason = f"{REMOTE_ROLLBACK_RECONCILE_MESSAGE} Original error: {exc}"
                self._mark_rollback_reconcile_needed(execution_id, str(exc))
                return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

            return {"execution_id": execution_id, "status": STATUS_ROLLED_BACK, "error": None}

        if field == "alt_text":
            before_targets = (execution.get("before_snapshot") or {}).get("targets") or []
            after_targets = (execution.get("after_snapshot") or {}).get("targets") or []
            if not _supports_alt_text_execution(self.cms_client):
                raise ValueError("CMS client does not support media alt text updates")
            remote_rollback_succeeded = False

            current_targets: list[dict[str, Any]] = []
            for target in before_targets:
                media_id = str((target or {}).get("media_id") or "")
                if not media_id:
                    continue
                media = await self.cms_client.get_media(int(media_id))
                current_targets.append(
                    {
                        "media_id": media_id,
                        "current_alt": _normalize_alt_text_value(media.get("alt_text")),
                    }
                )

            after_map = {str((target or {}).get("media_id") or ""): target for target in after_targets if isinstance(target, dict)}
            has_conflict = False
            for current_target in current_targets:
                media_id = current_target["media_id"]
                expected_after = _normalize_alt_text_value((after_map.get(media_id) or {}).get("current_alt"))
                if expected_after and current_target["current_alt"] != expected_after:
                    has_conflict = True
                    break

            if has_conflict and not force:
                reason = "CMS media alt text changed since apply"
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLBACK_CONFLICT,
                            "rollback_conflict_reason": reason,
                            "updated_at": _utc_now(),
                        }
                    },
                )
                return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

            for target in before_targets:
                media_id = str((target or {}).get("media_id") or "")
                if not media_id:
                    continue
                before_alt = _normalize_alt_text_value((target or {}).get("current_alt"))
                await self.cms_client.update_media_alt_text(int(media_id), before_alt)
            remote_rollback_succeeded = True
            try:
                self._col_executions().update_one(
                    {"_id": oid},
                    {
                        "$set": {
                            "status": STATUS_ROLLED_BACK,
                            "rolled_back_at": _utc_now(),
                            "updated_at": _utc_now(),
                        }
                    },
                )

                if action_id:
                    self._col_actions().update_one(
                        {
                            "_id": validate_object_id(action_id, "action_id"),
                            "project_id": self.project_id,
                            "status": STATUS_APPLIED,
                        },
                        {
                            "$set": {
                                "status": STATUS_APPROVED,
                                "updated_at": _utc_now(),
                            },
                            "$unset": {
                                "applied_at": "",
                                "execution_claim_key": "",
                                "execution_claimed_at": "",
                                "superseded_by_job_id": "",
                            },
                        },
                    )
            except Exception as exc:  # noqa: BLE001
                if remote_rollback_succeeded:
                    reason = f"{REMOTE_ROLLBACK_RECONCILE_MESSAGE} Original error: {exc}"
                    self._mark_rollback_reconcile_needed(execution_id, str(exc))
                    return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}
                raise

            return {"execution_id": execution_id, "status": STATUS_ROLLED_BACK, "error": None}

        current = await self.cms_client.get_resource(resource_type, resource_id)
        current_value = _extract_current_field_value(current, field)
        current_remote = _extract_resource_updated_at(current)

        has_value_conflict = current_value != after_value
        has_time_conflict = bool(after_remote and current_remote and current_remote != after_remote)

        if (has_value_conflict or has_time_conflict) and not force:
            reason = "CMS resource changed since apply"
            self._col_executions().update_one(
                {"_id": oid},
                {
                    "$set": {
                        "status": STATUS_ROLLBACK_CONFLICT,
                        "rollback_conflict_reason": reason,
                        "updated_at": _utc_now(),
                    }
                },
            )
            return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

        if field == "meta_description":
            await self._update_meta_description(
                resource_type=resource_type,
                resource_id=resource_id,
                proposed_value=before_value,
            )
        else:
            await self.cms_client.update_resource(resource_type, resource_id, {field: before_value})
        try:
            self._col_executions().update_one(
                {"_id": oid},
                {
                    "$set": {
                        "status": STATUS_ROLLED_BACK,
                        "rolled_back_at": _utc_now(),
                        "updated_at": _utc_now(),
                    }
                },
            )

            if action_id:
                self._col_actions().update_one(
                    {
                        "_id": validate_object_id(action_id, "action_id"),
                        "project_id": self.project_id,
                        "status": STATUS_APPLIED,
                    },
                    {
                        "$set": {
                            "status": STATUS_APPROVED,
                            "updated_at": _utc_now(),
                        },
                        "$unset": {
                            "applied_at": "",
                            "execution_claim_key": "",
                            "execution_claimed_at": "",
                            "superseded_by_job_id": "",
                        },
                    },
                )
        except Exception as exc:  # noqa: BLE001
            reason = f"{REMOTE_ROLLBACK_RECONCILE_MESSAGE} Original error: {exc}"
            self._mark_rollback_reconcile_needed(execution_id, str(exc))
            return {"execution_id": execution_id, "status": STATUS_ROLLBACK_CONFLICT, "error": reason}

        return {"execution_id": execution_id, "status": STATUS_ROLLED_BACK, "error": None}

    async def schedule(self, action_ids: list[str], scheduled_at: datetime) -> dict[str, Any]:
        scheduled_for = parse_datetime_optional(scheduled_at)
        if scheduled_for is None:
            raise ValueError("scheduled_at must be a valid datetime")
        if scheduled_for <= _utc_now():
            raise ValueError("scheduled_at must be in the future")

        results: list[dict[str, Any]] = []
        for action_id in action_ids:
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError as exc:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": str(exc)})
                continue

            if not action:
                results.append({"action_id": action_id, "status": RESULT_ERROR, "error": "Action not found"})
                continue

            if action.get("status") != STATUS_APPROVED:
                results.append({"action_id": str(action["id"]), "status": RESULT_SKIPPED_NOT_APPROVED, "error": None})
                continue

            if self._action_needs_reaudit(action):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": "Action requires re-audit before scheduling.",
                    }
                )
                continue

            quality_gate_error = self._quality_gate_error(action)
            if quality_gate_error:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "error": quality_gate_error,
                    }
                )
                continue

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            schedule_key_raw = (
                f"{self.project_id}|schedule|{action['id']}|{field or 'unsupported'}|"
                f"{stable_json(proposed_value)}|{scheduled_for.isoformat()}"
            ).encode("utf-8")
            schedule_key = hashlib.sha256(schedule_key_raw).hexdigest()

            if not field:
                doc = self._build_execution_doc(
                    action=action,
                    mapping=None,
                    field="",
                    status=STATUS_SKIPPED_UNSUPPORTED,
                    dry_run=False,
                    execution_key=schedule_key,
                    error_detail=f"Unsupported action type: {action_type}",
                )
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "execution_id": inserted["id"],
                        "error": inserted.get("error_detail"),
                    }
                )
                continue

            mapping = self._load_mapping(str(action.get("page_id") or ""))
            if mapping is None:
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_ERROR,
                        "field": field,
                        "error": "No CMS mapping found for action page",
                    }
                )
                continue

            policy = self._resolve_write_policy(action, mapping)
            if policy.get("mode") == MANUAL_REVIEW or not bool(policy.get("safe")):
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SKIPPED_UNSUPPORTED,
                        "field": field,
                        "error": str(policy.get("warning") or "This change needs manual review before scheduling."),
                    }
                )
                continue

            scheduled_payload: dict[str, Any] | None = None
            if field == "faq_schema":
                scheduled_payload = _extract_faq_payload(action)
                if scheduled_payload is None:
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": STATUS_SKIPPED_UNSUPPORTED,
                            "field": field,
                            "error": "FAQ schema payload is invalid or incomplete",
                        }
                    )
                    continue

            doc = self._build_execution_doc(
                action=action,
                mapping=mapping,
                field=field,
                status=STATUS_SCHEDULED,
                dry_run=False,
                execution_key=schedule_key,
                write_policy=policy,
            )
            doc["scheduled_at"] = scheduled_for
            if scheduled_payload is not None:
                doc["scheduled_payload"] = scheduled_payload

            active_execution = self._find_active_execution_for_action(str(action["id"]))
            if active_execution is not None:
                active_status = str(active_execution.get("status") or "")
                if active_status == STATUS_APPLYING:
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                            "execution_id": str(active_execution.get("id") or ""),
                            "error": None,
                        }
                    )
                    continue
                if str(active_execution.get("execution_key") or "") == schedule_key:
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_SKIPPED_IDEMPOTENT,
                            "execution_id": str(active_execution.get("id") or ""),
                            "error": None,
                        }
                    )
                    continue

                update_doc = dict(doc)
                update_doc.pop("id", None)
                update_doc.pop("_id", None)
                update_doc["created_at"] = active_execution.get("created_at") or doc.get("created_at")
                update_doc["updated_at"] = _utc_now()
                update_result = self._col_executions().update_one(
                    {
                        "_id": validate_object_id(str(active_execution["id"]), "execution_id"),
                        "project_id": self.project_id,
                        "status": STATUS_SCHEDULED,
                    },
                    {"$set": update_doc},
                )
                if update_result.matched_count != 1:
                    latest_active = self._find_active_execution_for_action(str(action["id"]))
                    results.append(
                        {
                            "action_id": str(action["id"]),
                            "status": RESULT_SKIPPED_ALREADY_CLAIMED,
                            "execution_id": str((latest_active or {}).get("id") or ""),
                            "error": None,
                        }
                    )
                    continue
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_SCHEDULED,
                        "execution_id": str(active_execution.get("id") or ""),
                        "error": None,
                    }
                )
                continue

            try:
                inserted = self._insert_execution(doc, raise_on_duplicate=True)
            except DuplicateKeyError:
                existing = self._col_executions().find_one(
                    {"project_id": self.project_id, "execution_key": schedule_key}
                )
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": RESULT_SKIPPED_IDEMPOTENT,
                        "execution_id": str(existing.get("_id")) if existing else None,
                        "error": None,
                    }
                )
                continue

            results.append(
                {
                    "action_id": str(action["id"]),
                    "status": STATUS_SCHEDULED,
                    "execution_id": inserted["id"],
                    "error": None,
                }
            )

        return {"results": results}

    async def estimate_impact(self, action_ids: list[str]) -> dict[str, Any]:
        from app.services.gsc import get_gsc_metrics_bulk

        total_actions = len(action_ids)
        actions: list[dict[str, Any]] = []
        actions_per_page: dict[str, int] = {}
        for action_id in action_ids:
            try:
                action = self._fetch_action_for_project(action_id)
            except ValueError:
                continue
            if action is None:
                continue
            actions.append(action)
            page_id = str(action.get("page_id") or "")
            if page_id:
                actions_per_page[page_id] = actions_per_page.get(page_id, 0) + 1

        pages_affected = len(actions_per_page)
        estimated_traffic_change_pct = min(15.0, len(actions) * 0.5)
        estimated_impressions_change = pages_affected * 150

        page_ids = list(actions_per_page.keys())
        metrics_map = get_gsc_metrics_bulk(page_ids, project_id=self.project_id, db=self.db) if page_ids else {}

        if metrics_map:
            gsc_bonus = 0.0
            gsc_impressions_delta = 0
            for page_id in page_ids:
                metrics = metrics_map.get(page_id) or {}
                impressions = float(metrics.get("impressions") or 0.0)
                position = metrics.get("position")
                if position is not None:
                    pos = float(position)
                    if 10 < pos <= 20:
                        gsc_bonus += 0.4
                    elif 4 <= pos <= 10:
                        gsc_bonus += 0.2
                gsc_bonus += min(0.5, impressions / 20000.0)
                gsc_impressions_delta += int(round(impressions * 0.03))
            estimated_traffic_change_pct = round(min(25.0, estimated_traffic_change_pct + gsc_bonus), 1)
            estimated_impressions_change += gsc_impressions_delta

        breakdown: list[dict[str, Any]] = []
        for page_id in page_ids:
            metrics = metrics_map.get(page_id) or {}
            current_impressions = int(float(metrics.get("impressions") or 0.0))
            current_position = metrics.get("position")
            if current_position is None:
                estimated_position_change = 0.3
            else:
                pos = float(current_position)
                if 10 < pos <= 20:
                    estimated_position_change = 1.2
                elif 4 <= pos <= 10:
                    estimated_position_change = 0.8
                else:
                    estimated_position_change = 0.4

            breakdown.append(
                {
                    "page_id": page_id,
                    "actions_count": actions_per_page[page_id],
                    "current_impressions": current_impressions,
                    "current_position": current_position,
                    "estimated_position_change": round(estimated_position_change, 2),
                }
            )

        if pages_affected == 0:
            confidence = "LOW"
        elif (len(metrics_map) / pages_affected) >= 0.7:
            confidence = "HIGH"
        else:
            confidence = "MEDIUM"

        return {
            "total_actions": total_actions,
            "pages_affected": pages_affected,
            "estimated_traffic_change_pct": estimated_traffic_change_pct,
            "estimated_impressions_change": estimated_impressions_change,
            "confidence": confidence,
            "breakdown": breakdown,
        }

    def get_timeline(
        self,
        *,
        page_id: str,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
    ) -> dict[str, Any]:
        validate_object_id(page_id, "page_id")
        query: dict[str, Any] = {"project_id": self.project_id, "page_id": page_id}
        if status:
            query["status"] = status
        return self._list_executions_with_query(query=query, limit=limit, offset=offset)

    def list_executions(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
        page_id: str | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {"project_id": self.project_id}
        if status:
            query["status"] = status
        if page_id:
            validate_object_id(page_id, "page_id")
            query["page_id"] = page_id
        return self._list_executions_with_query(query=query, limit=limit, offset=offset)

    def _list_executions_with_query(
        self,
        *,
        query: dict[str, Any],
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        total = self._col_executions().count_documents(query)
        rows = list(
            self._col_executions()
            .find(query)
            .sort("created_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        action_ids: list[Any] = []
        for row in rows:
            action_id = row.get("action_id")
            if not action_id:
                continue
            try:
                action_ids.append(validate_object_id(str(action_id), "action_id"))
            except ValueError:
                continue

        action_status_by_id: dict[str, dict[str, Any]] = {}
        if action_ids:
            for action in self._col_actions().find(
                {"_id": {"$in": action_ids}, "project_id": self.project_id},
                {"status": 1, "approved_at": 1},
            ):
                action_status_by_id[str(action["_id"])] = {
                    "action_status": action.get("status"),
                    "action_approved": action.get("status") == STATUS_APPROVED,
                    "action_approved_at": action.get("approved_at"),
                }

        items = []
        for row in rows:
            action_id = str(row.get("action_id") or "")
            if action_id in action_status_by_id:
                row.update(action_status_by_id[action_id])
            row["id"] = str(row.pop("_id"))
            items.append(row)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def cancel_scheduled(self, execution_id: str) -> dict[str, Any]:
        execution_oid = validate_object_id(execution_id, "execution_id")
        doc = self._col_executions().find_one_and_update(
            {
                "_id": execution_oid,
                "project_id": self.project_id,
                "status": STATUS_SCHEDULED,
            },
            {
                "$set": {
                    "status": "CANCELLED",
                    "updated_at": _utc_now(),
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            raise ValueError("Scheduled execution not found or not in SCHEDULED state")

        doc["id"] = str(doc.pop("_id"))
        return doc

    @staticmethod
    def cleanup_zombie_executions(*, db: Optional[Database] = None, timeout_minutes: int = 5) -> int:
        database = db if db is not None else get_db()
        col = database[COLLECTION_EXECUTIONS]
        actions_col = database[COLLECTION_ACTIONS]
        cutoff = _utc_now() - timedelta(minutes=timeout_minutes)
        result = col.update_many(
            {
                "status": STATUS_APPLYING,
                "started_at": {"$lt": cutoff},
            },
            {
                "$set": {
                    "status": STATUS_APPLY_FAILED,
                    "error_detail": f"Interrupted execution timeout. {REMOTE_APPLY_RECONCILE_MESSAGE}",
                    "updated_at": _utc_now(),
                }
            },
        )
        cleared_claims = 0
        stale_claims = list(
            actions_col.find(
                {
                    "status": STATUS_APPROVED,
                    "execution_claim_key": {"$exists": True, "$ne": None},
                },
                {
                    "_id": 1,
                    "execution_claim_key": 1,
                },
            )
        )
        for action in stale_claims:
            claim_key = str(action.get("execution_claim_key") or "").strip()
            if not claim_key:
                continue

            execution = col.find_one(
                {"execution_key": claim_key},
                {"status": 1, "started_at": 1, "updated_at": 1},
                sort=[("updated_at", DESCENDING)],
            )
            if execution is not None:
                status = str(execution.get("status") or "")
                started_at = parse_datetime_optional(execution.get("started_at"))
                if status == STATUS_APPLYING and started_at and started_at >= cutoff:
                    continue

            update = actions_col.update_one(
                {
                    "_id": action["_id"],
                    "status": STATUS_APPROVED,
                    "execution_claim_key": claim_key,
                },
                {
                    "$unset": {
                        "execution_claim_key": "",
                        "execution_claimed_at": "",
                    },
                    "$set": {"updated_at": _utc_now()},
                },
            )
            cleared_claims += int(update.modified_count)

        return int(result.modified_count) + cleared_claims

    @staticmethod
    def pick_due_scheduled(*, db: Optional[Database] = None, limit: int = 20) -> list[dict[str, Any]]:
        """Atomically claim up to *limit* SCHEDULED executions whose scheduled_at <= now."""
        database = db if db is not None else get_db()
        col = database[COLLECTION_EXECUTIONS]
        now = _utc_now()
        claimed: list[dict[str, Any]] = []
        for _ in range(limit):
            doc = col.find_one_and_update(
                {
                    "status": STATUS_SCHEDULED,
                    "scheduled_at": {"$lte": now},
                },
                {
                    "$set": {
                        "status": STATUS_APPLYING,
                        "started_at": now,
                        "updated_at": now,
                    }
                },
                sort=[("scheduled_at", 1)],
                return_document=ReturnDocument.AFTER,
            )
            if doc is None:
                break
            doc["id"] = str(doc.pop("_id"))
            claimed.append(doc)
        return claimed
