from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo import DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.services.actions import STATUS_APPROVED
from app.services.cms_connections import get_cms_mapping_by_page
from app.services.mongo import get_db
from app.services.utils import validate_object_id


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

RESULT_SKIPPED_NOT_APPROVED = "SKIPPED_NOT_APPROVED"
RESULT_SKIPPED_ALREADY_CLAIMED = "SKIPPED_ALREADY_CLAIMED"
RESULT_SKIPPED_IDEMPOTENT = "SKIPPED_IDEMPOTENT"
RESULT_ERROR = "ERROR"

UNSUPPORTED_ACTION_TYPES = {"ADD_ALT_TEXT", "SET_CANONICAL", "UPDATE_ROBOTS"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _stable_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))


def _with_id(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    if doc is None:
        return None
    out = dict(doc)
    out["id"] = str(out.pop("_id"))
    return out


def _normalize_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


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
        _normalize_datetime(resource.get("modified_gmt"))
        or _normalize_datetime(resource.get("modified"))
        or _normalize_datetime(resource.get("date"))
    )


def _extract_proposed_value(action: dict[str, Any]) -> str:
    payload = action.get("payload") or {}
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return str(proposed or "")


def _action_to_field_for_apply(action_type: str) -> str | None:
    if action_type == "UPDATE_TITLE":
        return "title"
    if action_type == "ADD_H1":
        return "content"
    if action_type == "UPDATE_META_DESCRIPTION":
        return "meta_description"
    if action_type in UNSUPPORTED_ACTION_TYPES:
        return None
    return None


class ExecutionEngine:
    def __init__(
        self,
        *,
        project_id: str,
        user_id: str,
        cms_client: Any,
        cms_type: str,
        db: Optional[Database] = None,
    ):
        self.project_id = project_id
        self.user_id = user_id
        self.cms_client = cms_client
        self.cms_type = cms_type
        self.db = db if db is not None else get_db()

    def _col_executions(self) -> Collection:
        return self.db[COLLECTION_EXECUTIONS]

    def _col_actions(self) -> Collection:
        return self.db[COLLECTION_ACTIONS]

    def _compute_execution_key(self, *, action_id: str, field: str, proposed_value: str) -> str:
        raw = f"{self.project_id}|{action_id}|{field}|{_stable_json(proposed_value)}".encode("utf-8")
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
        rollback_conflict_reason: str | None = None,
    ) -> dict[str, Any]:
        now = _utc_now()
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
            "attempts": 1,
            "started_at": now if status == STATUS_APPLYING else None,
            "applied_at": now if status == STATUS_APPLIED else None,
            "created_at": now,
            "updated_at": now,
        }

    def _insert_execution(self, doc: dict[str, Any]) -> dict[str, Any]:
        result = self._col_executions().insert_one(doc)
        doc["id"] = str(result.inserted_id)
        return doc

    def _fetch_action_for_project(self, action_id: str) -> dict[str, Any] | None:
        oid = validate_object_id(action_id, "action_id")
        doc = self._col_actions().find_one({"_id": oid, "project_id": self.project_id})
        return _with_id(doc)

    def _load_mapping(self, page_id: str) -> dict[str, Any] | None:
        return get_cms_mapping_by_page(project_id=self.project_id, page_id=page_id, db=self.db)

    async def _update_meta_description(
        self,
        *,
        resource_type: str,
        resource_id: str,
        proposed_value: str,
    ) -> tuple[dict[str, Any], str | None]:
        warning: str | None = None
        payloads = [
            {"meta": {"_yoast_wpseo_metadesc": proposed_value}},
            {"meta": {"rank_math_description": proposed_value}},
            {"excerpt": proposed_value},
        ]
        last_error: Exception | None = None
        for idx, payload in enumerate(payloads):
            try:
                await self.cms_client.update_resource(resource_type, resource_id, payload)
                resource = await self.cms_client.get_resource(resource_type, resource_id)
                current_value = _extract_current_field_value(resource, "meta_description")
                if current_value == proposed_value:
                    if idx == 2:
                        warning = "meta_description fallback to excerpt"
                    return resource, warning
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        if last_error is not None:
            raise last_error
        raise RuntimeError("Failed to persist meta description using available strategies")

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

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=str(action["id"]),
                field=field or "unsupported",
                proposed_value=proposed_value,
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
                )
                inserted = self._insert_execution(doc)
                results.append(
                    {
                        "action_id": str(action["id"]),
                        "status": STATUS_DRY_RUN_OK,
                        "execution_id": inserted["id"],
                        "field": field,
                        "error": None,
                        "current_value": current_value,
                        "proposed_value": proposed_value,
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

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            execution_key = self._compute_execution_key(
                action_id=str(action["id"]),
                field=field or "unsupported",
                proposed_value=proposed_value,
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
            try:
                mapping = self._load_mapping(str(action.get("page_id") or ""))
                if mapping is None:
                    raise RuntimeError("No CMS mapping found for action page")

                resource_type = str(mapping.get("cms_resource_type") or "page")
                resource_id = str(mapping.get("cms_resource_id") or "")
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
                    after_snapshot={},
                )
                inserted = self._insert_execution(applying_doc)
                inserted_execution_id = inserted["id"]

                warning: str | None = None
                if field == "meta_description":
                    resource_after, warning = await self._update_meta_description(
                        resource_type=resource_type,
                        resource_id=resource_id,
                        proposed_value=proposed_value,
                    )
                else:
                    await self.cms_client.update_resource(resource_type, resource_id, {field: proposed_value})
                    resource_after = await self.cms_client.get_resource(resource_type, resource_id)

                after_value = _extract_current_field_value(resource_after, field)
                after_remote = _extract_resource_updated_at(resource_after)

                self._col_executions().update_one(
                    {"_id": validate_object_id(inserted_execution_id, "execution_id")},
                    {
                        "$set": {
                            "status": STATUS_APPLIED,
                            "after_snapshot": {
                                "value": after_value,
                                "remote_updated_at": after_remote,
                            },
                            "applied_at": _utc_now(),
                            "updated_at": _utc_now(),
                            "error_detail": warning,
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
                            "applied_at": _utc_now(),
                            "updated_at": _utc_now(),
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
                        "error": None,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                error_text = str(exc)
                if inserted_execution_id:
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
        execution = self._col_executions().find_one(
            {"_id": oid, "project_id": self.project_id, "status": STATUS_APPLIED}
        )
        if execution is None:
            raise ValueError("Execution not found or not in APPLIED status")

        action_id = str(execution.get("action_id") or "")
        field = str(execution.get("field") or "")
        resource_type = str(execution.get("cms_resource_type") or "")
        resource_id = str(execution.get("cms_resource_id") or "")
        before_value = str((execution.get("before_snapshot") or {}).get("value") or "")
        after_value = str((execution.get("after_snapshot") or {}).get("value") or "")
        after_remote = _normalize_datetime((execution.get("after_snapshot") or {}).get("remote_updated_at"))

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
                    },
                },
            )

        return {"execution_id": execution_id, "status": STATUS_ROLLED_BACK, "error": None}

    async def schedule(self, action_ids: list[str], scheduled_at: datetime) -> dict[str, Any]:
        scheduled_for = _normalize_datetime(scheduled_at)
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

            action_type = str(action.get("type") or "")
            field = _action_to_field_for_apply(action_type)
            proposed_value = _extract_proposed_value(action)
            schedule_key_raw = (
                f"{self.project_id}|schedule|{action['id']}|{field or 'unsupported'}|"
                f"{_stable_json(proposed_value)}|{scheduled_for.isoformat()}"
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

            doc = self._build_execution_doc(
                action=action,
                mapping=mapping,
                field=field,
                status=STATUS_SCHEDULED,
                dry_run=False,
                execution_key=schedule_key,
            )
            doc["scheduled_at"] = scheduled_for

            try:
                inserted = self._insert_execution(doc)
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
        total = self._col_executions().count_documents(query)
        rows = (
            self._col_executions()
            .find(query)
            .sort("created_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = []
        for row in rows:
            row["id"] = str(row.pop("_id"))
            items.append(row)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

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
        total = self._col_executions().count_documents(query)
        rows = (
            self._col_executions()
            .find(query)
            .sort("created_at", DESCENDING)
            .skip(offset)
            .limit(limit)
        )
        items = []
        for row in rows:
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
        
        # Also update the action status back to APPROVED
        action_id = doc.get("action_id")
        if action_id:
            try:
                action_oid = validate_object_id(str(action_id), "action_id")
            except ValueError:
                action_oid = None
            if action_oid is not None:
                self._col_actions().update_one(
                    {"_id": action_oid, "project_id": self.project_id},
                    {"$set": {"status": "APPROVED", "updated_at": _utc_now()}},
                )
            
        doc["id"] = str(doc.pop("_id"))
        return doc

    @staticmethod
    def cleanup_zombie_executions(*, db: Optional[Database] = None, timeout_minutes: int = 5) -> int:
        database = db if db is not None else get_db()
        col = database[COLLECTION_EXECUTIONS]
        cutoff = _utc_now() - timedelta(minutes=timeout_minutes)
        result = col.update_many(
            {
                "status": STATUS_APPLYING,
                "started_at": {"$lt": cutoff},
            },
            {
                "$set": {
                    "status": STATUS_APPLY_FAILED,
                    "error_detail": "Zombie execution timeout",
                    "updated_at": _utc_now(),
                }
            },
        )
        return int(result.modified_count)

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
