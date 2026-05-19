"""
Regression tests for production-safety fixes.

Tests the following safety behaviors:
- approve_action() guard: refuses to re-approve APPLIED actions
- reject_action() guard: refuses to reject APPLIED actions
- WooCommerce product meta-description: blocked, not falling through to short_description
- _update_meta_description: no excerpt fallback on product resources
- CMS preview meta_description: reads Yoast/RankMath before excerpt
- Schedule runner: reconcile path when remote succeeds and DB update fails
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

import pytest
from bson import ObjectId

from app.services.actions import (
    approve_action,
    batch_approve_actions,
    reject_action,
    reopen_action,
    STATUS_PROPOSED,
    STATUS_APPROVED,
    STATUS_REJECTED,
    STATUS_APPLIED,
)
from app.services.audit_engine import ENGINE_VERSION
from app.services.cms_preview import generate_preview
from app.services.mongo import close_client, get_db


# ── Fixtures ─────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean(test_env):
    close_client()
    db = get_db()
    db["actions"].delete_many({})
    db["action_executions"].delete_many({})
    yield


def _insert_action(
    *,
    project_id: str,
    status: str,
    action_type: str = "UPDATE_TITLE",
    extra: dict | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    oid = ObjectId()
    doc = {
        "_id": oid,
        "project_id": project_id,
        "page_id": str(ObjectId()),
        "url": "https://example.com/page",
        "type": action_type,
        "status": status,
        "payload": {"current": "Old", "proposed": "New"},
        "engine_version": ENGINE_VERSION,
        "created_at": now,
        "updated_at": now,
    }
    if extra:
        doc.update(extra)
    get_db()["actions"].insert_one(doc)
    return str(oid)


# ── approve_action() guard tests ─────────────────────────────────

class TestApproveActionGuard:
    """Fix 1: approve_action() must not re-approve APPLIED actions."""

    def test_approve_proposed_action_succeeds(self):
        pid = str(ObjectId())
        aid = _insert_action(
            project_id=pid,
            status=STATUS_PROPOSED,
            action_type="UPDATE_META_DESCRIPTION",
            extra={
                "payload": {
                    "current": "",
                    "proposed": "A clear meta description that is specific enough to review before publishing.",
                },
                "write_policy": {"mode": "auto_safe", "safe": True},
                "needs_reaudit": False,
            },
        )
        result = approve_action(aid)
        assert result is not None
        assert result["status"] == STATUS_APPROVED

    def test_approve_rejected_action_is_noop(self):
        pid = str(ObjectId())
        aid = _insert_action(
            project_id=pid,
            status=STATUS_REJECTED,
            action_type="UPDATE_META_DESCRIPTION",
            extra={
                "payload": {
                    "current": "",
                    "proposed": "A clear meta description that is specific enough to review before publishing.",
                },
                "write_policy": {"mode": "auto_safe", "safe": True},
                "needs_reaudit": False,
            },
        )
        get_db()["actions"].update_one(
            {"_id": ObjectId(aid)},
            {"$set": {"rejected_at": datetime.now(timezone.utc), "rejection_reason": "too risky"}},
        )
        result = approve_action(aid)
        assert result is not None
        assert result["status"] == STATUS_REJECTED
        assert result.get("rejected_at")
        assert result.get("rejection_reason") == "too risky"

    def test_approve_applied_action_is_noop(self):
        """APPLIED actions must NOT be re-approved (would allow re-execution)."""
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_APPLIED)
        result = approve_action(aid)
        assert result is not None
        assert result["status"] == STATUS_APPLIED  # status unchanged

    def test_approve_already_approved_action_is_noop(self):
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_APPROVED)
        result = approve_action(aid)
        assert result is not None
        assert result["status"] == STATUS_APPROVED  # no mutation

    def test_reopen_approved_action_returns_to_review(self):
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_APPROVED)
        get_db()["actions"].update_one(
            {"_id": ObjectId(aid)},
            {"$set": {"approved_at": datetime.now(timezone.utc)}},
        )

        result = reopen_action(aid)

        assert result is not None
        assert result["status"] == STATUS_PROPOSED
        assert not result.get("approved_at")

    def test_reopen_rejected_action_returns_to_review(self):
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_REJECTED)
        get_db()["actions"].update_one(
            {"_id": ObjectId(aid)},
            {"$set": {"rejected_at": datetime.now(timezone.utc), "rejection_reason": "missclick"}},
        )

        result = reopen_action(aid)

        assert result is not None
        assert result["status"] == STATUS_PROPOSED
        assert not result.get("rejected_at")
        assert not result.get("rejection_reason")

    def test_approve_manual_only_action_is_noop(self):
        pid = str(ObjectId())
        aid = _insert_action(
            project_id=pid,
            status=STATUS_PROPOSED,
            action_type="CRAWL_ACCESS_BLOCKER",
            extra={
                "payload": {"manual_only": True},
                "automation_level": "manual_only",
                "business_context": {"action_plan": {"automation_level": "manual_only"}},
                "quality_gate": {"visible": True, "payload_safe": True},
                "write_policy": {"mode": "manual_review", "safe": False},
                "needs_reaudit": False,
            },
        )
        result = approve_action(aid)
        assert result is not None
        assert result["status"] == STATUS_PROPOSED

    def test_batch_approve_skips_manual_only_actions(self):
        pid = str(ObjectId())
        safe_id = _insert_action(
            project_id=pid,
            status=STATUS_PROPOSED,
            action_type="UPDATE_META_DESCRIPTION",
            extra={
                "payload": {
                    "current": "",
                    "proposed": "A clear meta description that is specific enough to review before publishing.",
                },
                "write_policy": {"mode": "auto_safe", "safe": True},
                "needs_reaudit": False,
            },
        )
        manual_id = _insert_action(
            project_id=pid,
            status=STATUS_PROPOSED,
            action_type="AI_BOT_ACCESS_POLICY",
            extra={
                "payload": {"manual_only": True},
                "automation_level": "manual_only",
                "business_context": {"action_plan": {"automation_level": "manual_only"}},
                "quality_gate": {"visible": True, "payload_safe": True},
                "write_policy": {"mode": "manual_review", "safe": False},
                "needs_reaudit": False,
            },
        )

        result = batch_approve_actions([safe_id, manual_id], project_id=pid)

        assert result["updated"] == 1
        assert get_db()["actions"].find_one({"_id": ObjectId(safe_id)})["status"] == STATUS_APPROVED
        assert get_db()["actions"].find_one({"_id": ObjectId(manual_id)})["status"] == STATUS_PROPOSED


# ── reject_action() guard tests ──────────────────────────────────

class TestRejectActionGuard:
    """Fix 6: reject_action() must not reject APPLIED actions."""

    def test_reject_proposed_action_succeeds(self):
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_PROPOSED)
        result = reject_action(aid)
        assert result is not None
        assert result["status"] == STATUS_REJECTED

    def test_reject_approved_action_succeeds(self):
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_APPROVED)
        get_db()["actions"].update_one(
            {"_id": ObjectId(aid)},
            {"$set": {"approved_at": datetime.now(timezone.utc)}},
        )
        result = reject_action(aid, reason="changed mind")
        assert result is not None
        assert result["status"] == STATUS_REJECTED
        assert not result.get("approved_at")
        assert result.get("rejection_reason") == "changed mind"

    def test_reject_applied_action_is_noop(self):
        """APPLIED actions must be rolled back first, not rejected."""
        pid = str(ObjectId())
        aid = _insert_action(project_id=pid, status=STATUS_APPLIED)
        result = reject_action(aid)
        assert result is not None
        assert result["status"] == STATUS_APPLIED  # status unchanged


# ── WooCommerce product meta_description blocked ─────────────────

class TestWooCommerceProductMetaBlocked:
    """Fix 2: update_product() must raise on meta payloads."""

    @pytest.mark.anyio
    async def test_update_product_rejects_meta_payload(self):
        from app.services.cms_wordpress import WordPressClient

        client = WordPressClient(
            base_url="https://example.com",
            username="admin",
            app_password="secret",
        )
        with pytest.raises(ValueError, match="WooCommerce product meta update requires"):
            await client.update_product(123, {"meta": {"_yoast_wpseo_metadesc": "test"}})


# ── _update_meta_description: no excerpt fallback on product ─────

class TestMetaDescriptionNoExcerptFallbackOnProduct:
    """Fix 3: _update_meta_description must not attempt excerpt on products."""

    @pytest.mark.anyio
    async def test_meta_description_product_no_excerpt_fallback(self):
        """When both Yoast and Rank Math fail on a product, the engine must NOT
        try the excerpt payload (which would overwrite short_description)."""
        import copy
        from app.services.execution_engine import ExecutionEngine

        class _MetaRejectingCmsClient:
            """A fake CMS client that rejects meta payloads (simulating WooCommerce product)
            and tracks all update payloads to verify excerpt is never tried."""

            def __init__(self):
                self.update_payloads: list[dict] = []
                self._resource = {
                    "id": 42,
                    "title": {"rendered": "Product"},
                    "content": {"rendered": "Desc"},
                    "excerpt": {"rendered": "Short desc"},
                    "meta": {},
                    "modified_gmt": "2026-02-01T10:00:00+00:00",
                }

            async def get_resource(self, resource_type, resource_id):
                return copy.deepcopy(self._resource)

            async def update_resource(self, resource_type, resource_id, payload):
                self.update_payloads.append(copy.deepcopy(payload))
                if "meta" in payload:
                    raise ValueError("WooCommerce product meta update requires Yoast or Rank Math")
                if "excerpt" in payload:
                    # This should NEVER be reached for products
                    self._resource["excerpt"]["rendered"] = str(payload["excerpt"])
                return copy.deepcopy(self._resource)

        project_id = str(ObjectId())
        user_id = str(ObjectId())
        cms = _MetaRejectingCmsClient()
        engine = ExecutionEngine(
            project_id=project_id,
            user_id=user_id,
            cms_client=cms,
            cms_type="wordpress",
            cms_connection={},
        )

        with pytest.raises(ValueError, match="WooCommerce product meta update requires"):
            await engine._update_meta_description(
                resource_type="product",
                resource_id="42",
                proposed_value="SEO optimized description",
            )

        # Verify that no excerpt payload was attempted
        excerpt_payloads = [p for p in cms.update_payloads if "excerpt" in p]
        assert len(excerpt_payloads) == 0, f"Excerpt fallback was attempted on product: {excerpt_payloads}"


# ── CMS Preview meta_description reads SEO meta first ────────────

class TestCmsPreviewMetaAlignment:
    """Fix 5: Preview must read Yoast/RankMath meta before excerpt."""

    def test_preview_reads_yoast_meta_description(self):
        cms_current = {
            "title": {"rendered": "Product Title"},
            "excerpt": {"rendered": "Short description shown on page"},
            "meta": {"_yoast_wpseo_metadesc": "Yoast meta description"},
        }
        actions = [
            {
                "id": "a1",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "APPROVED",
                "payload": {"proposed": "New meta description"},
            }
        ]
        preview = generate_preview(cms_current=cms_current, approved_actions=actions)
        assert preview["total_changes"] == 1
        # Current should be Yoast meta, NOT the excerpt
        assert preview["changes"][0]["current"] == "Yoast meta description"
        assert preview["changes"][0]["proposed"] == "New meta description"

    def test_preview_reads_rankmath_meta_description(self):
        cms_current = {
            "title": {"rendered": "Product Title"},
            "excerpt": {"rendered": "Short description"},
            "meta": {"rank_math_description": "Rank Math meta"},
        }
        actions = [
            {
                "id": "a1",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "APPROVED",
                "payload": {"proposed": "New meta"},
            }
        ]
        preview = generate_preview(cms_current=cms_current, approved_actions=actions)
        assert preview["total_changes"] == 1
        assert preview["changes"][0]["current"] == "Rank Math meta"

    def test_preview_falls_back_to_excerpt_when_no_seo_meta(self):
        cms_current = {
            "title": {"rendered": "Title"},
            "excerpt": {"rendered": "Excerpt value"},
            "meta": {},
        }
        actions = [
            {
                "id": "a1",
                "type": "UPDATE_META_DESCRIPTION",
                "status": "APPROVED",
                "payload": {"proposed": "New meta"},
            }
        ]
        preview = generate_preview(cms_current=cms_current, approved_actions=actions)
        assert preview["total_changes"] == 1
        assert preview["changes"][0]["current"] == "Excerpt value"


# ── Schedule Runner reconciliation ───────────────────────────────

class TestScheduleRunnerReconcile:
    """Fix 7: If remote CMS write succeeds but MongoDB update fails,
    mark execution as APPLY_FAILED with reconcile context."""

    @pytest.mark.anyio
    async def test_reconcile_flag_is_set_after_cms_write(self, monkeypatch):
        """Verify that remote_apply_succeeded is tracked correctly.
        The CMS update succeeds but the post-write read-back fails,
        triggering the except handler with remote_apply_succeeded=True."""
        import app.services.schedule_runner as schedule_runner

        project_id = str(ObjectId())
        page_id = str(ObjectId())
        user_id = str(ObjectId())
        action_id = self._insert_action(project_id=project_id, page_id=page_id, status="APPROVED")
        execution_oid = self._insert_execution(
            project_id=project_id, user_id=user_id, action_id=action_id, page_id=page_id
        )

        class _WriteOkReadFailCms:
            """CMS update succeeds, but the read-after-write fails."""
            def __init__(self):
                self.update_calls = 0
                self._read_after_write = False

            async def get_resource(self, resource_type, resource_id):
                if self._read_after_write:
                    raise RuntimeError("Simulated read-after-write timeout")
                return {
                    "id": int(resource_id),
                    "title": {"rendered": "Old"},
                    "content": {"rendered": "Content"},
                    "excerpt": {"rendered": "Excerpt"},
                    "meta": {},
                    "modified_gmt": "2026-02-01T10:00:00+00:00",
                }

            async def update_resource(self, resource_type, resource_id, payload):
                self.update_calls += 1
                self._read_after_write = True
                return {
                    "id": int(resource_id),
                    "title": {"rendered": str(payload.get("title", "New"))},
                    "content": {"rendered": "Content"},
                    "excerpt": {"rendered": "Excerpt"},
                    "meta": {},
                    "modified_gmt": "2026-02-01T10:00:01+00:00",
                }

        cms = _WriteOkReadFailCms()

        monkeypatch.setattr(
            "app.services.schedule_runner.get_cms_connection",
            lambda project_id, db=None: {
                "project_id": project_id, "status": "CONNECTED",
                "cms_type": "wordpress", "base_url": "https://example.com"
            },
        )
        monkeypatch.setattr(
            "app.services.schedule_runner.get_cms_credentials",
            lambda project_id, db=None: {"username": "admin", "app_password": "secret"},
        )
        monkeypatch.setattr(
            "app.services.schedule_runner.build_cms_client_from_credentials",
            lambda **kwargs: cms,
        )

        async def _fast_sleep(_: float) -> None:
            return None
        monkeypatch.setattr("app.services.schedule_runner.asyncio.sleep", _fast_sleep)

        processed = await schedule_runner._process_due_batch()
        # The CMS write happened
        assert cms.update_calls == 1

        db = get_db()
        execution = db["action_executions"].find_one({"_id": execution_oid})
        assert execution is not None
        assert execution["status"] == "APPLY_FAILED"
        assert execution["reconcile_needed"] is True
        assert str(execution.get("error_detail") or "").startswith("Remote apply succeeded but local update failed:")

    @staticmethod
    def _insert_action(*, project_id, page_id, status, proposed="Better Title"):
        now = datetime.now(timezone.utc)
        oid = ObjectId()
        get_db()["actions"].insert_one(
            {
                "_id": oid,
                "project_id": project_id,
                "page_id": page_id,
                "url": "https://example.com/page",
                "type": "UPDATE_TITLE",
                "status": status,
                "payload": {"current": "Old", "proposed": proposed},
                "engine_version": ENGINE_VERSION,
                "created_at": now,
                "updated_at": now,
            }
        )
        return str(oid)

    @staticmethod
    def _insert_execution(*, project_id, user_id, action_id, page_id):
        now = datetime.now(timezone.utc)
        oid = ObjectId()
        get_db()["action_executions"].insert_one(
            {
                "_id": oid,
                "project_id": project_id,
                "user_id": user_id,
                "action_id": action_id,
                "page_id": page_id,
                "url": "https://example.com/page",
                "cms_type": "wordpress",
                "cms_resource_type": "page",
                "cms_resource_id": "101",
                "action_type": "UPDATE_TITLE",
                "field": "title",
                "execution_key": f"sched-{project_id}-{action_id}",
                "status": "SCHEDULED",
                "dry_run": False,
                "before_snapshot": {},
                "after_snapshot": {},
                "scheduled_at": now - timedelta(minutes=1),
                "created_at": now - timedelta(minutes=2),
                "updated_at": now - timedelta(minutes=2),
            }
        )
        return oid
