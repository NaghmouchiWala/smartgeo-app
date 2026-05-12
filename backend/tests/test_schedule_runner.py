from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

import app.services.schedule_runner as schedule_runner
from app.services.audit_engine import ENGINE_VERSION
from app.services.mongo import close_client, get_db


class _FakeCmsClient:
    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
        self.faq_state: dict[tuple[str, str], dict] = {}
        self.update_calls = 0
        self._tick = 0

    def add_resource(self, *, resource_type: str, resource_id: str, title: str = "Old") -> None:
        self.resources[(resource_type, resource_id)] = {
            "id": int(resource_id),
            "title": {"rendered": title},
            "content": {"rendered": "Old content"},
            "excerpt": {"rendered": "Old excerpt"},
            "meta": {},
            "modified_gmt": "2026-02-01T10:00:00+00:00",
        }

    async def get_resource(self, resource_type: str, resource_id: str) -> dict:
        return dict(self.resources[(resource_type, resource_id)])

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        self.update_calls += 1
        resource = self.resources[(resource_type, resource_id)]
        if "title" in payload:
            resource["title"] = {"rendered": str(payload["title"])}
        if "content" in payload:
            resource["content"] = {"rendered": str(payload["content"])}
        if "excerpt" in payload:
            resource["excerpt"] = {"rendered": str(payload["excerpt"])}
        if "meta" in payload and isinstance(payload["meta"], dict):
            resource.setdefault("meta", {}).update(payload["meta"])
        self._tick += 1
        resource["modified_gmt"] = f"2026-02-01T10:00:{self._tick:02d}+00:00"
        return dict(resource)

    async def get_companion_faq(self, resource_type: str, resource_id: str) -> dict:
        return dict(
            self.faq_state.get(
                (resource_type, resource_id),
                {"enabled": False, "faq_candidates": [], "jsonld": None, "summary": "", "updated_at": None},
            )
        )

    async def upsert_companion_faq(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        state = {
            "enabled": bool(payload.get("enabled")),
            "faq_candidates": list(payload.get("faq_candidates") or []),
            "jsonld": payload.get("jsonld"),
            "summary": str(payload.get("summary") or ""),
            "updated_at": "2026-02-01T10:30:00+00:00",
            "source": dict(payload.get("source") or {}),
        }
        self.faq_state[(resource_type, resource_id)] = state
        return dict(state)

    async def delete_companion_faq(self, resource_type: str, resource_id: str) -> dict:
        state = {
            "enabled": False,
            "faq_candidates": [],
            "jsonld": None,
            "summary": "",
            "updated_at": "2026-02-01T10:40:00+00:00",
            "source": {},
        }
        self.faq_state[(resource_type, resource_id)] = state
        return dict(state)


@pytest.fixture(autouse=True)
def _clean_schedule_runner_collections(test_env):
    close_client()
    db = get_db()
    db["actions"].delete_many({})
    db["action_executions"].delete_many({})
    yield


def _insert_action(
    *,
    project_id: str,
    page_id: str,
    status: str,
    proposed: str = "Better Title",
    action_type: str = "UPDATE_TITLE",
    payload: dict | None = None,
    needs_reaudit: bool = False,
    engine_version: str = ENGINE_VERSION,
) -> str:
    now = datetime.now(timezone.utc)
    oid = ObjectId()
    get_db()["actions"].insert_one(
        {
            "_id": oid,
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/page",
            "type": action_type,
            "status": status,
            "payload": payload if payload is not None else {"current": "Old", "proposed": proposed},
            "needs_reaudit": needs_reaudit,
            "engine_version": engine_version,
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(oid)


def _insert_scheduled_execution(
    *,
    project_id: str,
    user_id: str,
    action_id: str,
    page_id: str,
    action_type: str = "UPDATE_TITLE",
    field: str = "title",
    scheduled_payload: dict | None = None,
) -> ObjectId:
    now = datetime.now(timezone.utc)
    oid = ObjectId()
    doc = {
        "_id": oid,
        "project_id": project_id,
        "user_id": user_id,
        "action_id": action_id,
        "page_id": page_id,
        "url": "https://example.com/page",
        "cms_type": "wordpress",
        "cms_resource_type": "page",
        "cms_resource_id": "101",
        "action_type": action_type,
        "field": field,
        "execution_key": f"sched-{project_id}-{action_id}",
        "status": "SCHEDULED",
        "dry_run": False,
        "before_snapshot": {},
        "after_snapshot": {},
        "scheduled_at": now - timedelta(minutes=1),
        "created_at": now - timedelta(minutes=2),
        "updated_at": now - timedelta(minutes=2),
    }
    if scheduled_payload is not None:
        doc["scheduled_payload"] = scheduled_payload
    get_db()["action_executions"].insert_one(
        doc
    )
    return oid


@pytest.mark.anyio
async def test_process_due_batch_fails_when_action_not_approved(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="REJECTED")
    execution_oid = _insert_scheduled_execution(project_id=project_id, user_id=user_id, action_id=action_id, page_id=page_id)

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")

    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_connection",
        lambda project_id, db=None: {"project_id": project_id, "status": "CONNECTED", "cms_type": "wordpress", "base_url": "https://example.com"},
    )
    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_credentials",
        lambda project_id, db=None: {"username": "admin", "app_password": "secret"},
    )
    monkeypatch.setattr("app.services.schedule_runner.build_cms_client_from_credentials", lambda **kwargs: cms)

    async def _fast_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.services.schedule_runner.asyncio.sleep", _fast_sleep)

    processed = await schedule_runner._process_due_batch()
    assert processed == 0
    assert cms.update_calls == 0

    db = get_db()
    execution = db["action_executions"].find_one({"_id": execution_oid})
    assert execution is not None
    assert execution["status"] == "APPLY_FAILED"
    assert "not APPROVED" in str(execution.get("error_detail", ""))

    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action is not None
    assert action["status"] == "REJECTED"


@pytest.mark.anyio
async def test_process_due_batch_fails_when_action_requires_reaudit(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="APPROVED", needs_reaudit=True)
    execution_oid = _insert_scheduled_execution(project_id=project_id, user_id=user_id, action_id=action_id, page_id=page_id)

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")

    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_connection",
        lambda project_id, db=None: {"project_id": project_id, "status": "CONNECTED", "cms_type": "wordpress", "base_url": "https://example.com"},
    )
    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_credentials",
        lambda project_id, db=None: {"username": "admin", "app_password": "secret"},
    )
    monkeypatch.setattr("app.services.schedule_runner.build_cms_client_from_credentials", lambda **kwargs: cms)

    async def _fast_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.services.schedule_runner.asyncio.sleep", _fast_sleep)

    processed = await schedule_runner._process_due_batch()
    assert processed == 0
    assert cms.update_calls == 0

    execution = get_db()["action_executions"].find_one({"_id": execution_oid})
    assert execution is not None
    assert execution["status"] == "APPLY_FAILED"
    assert "re-audit" in str(execution.get("error_detail", "")).lower()


@pytest.mark.anyio
async def test_process_due_batch_applies_when_action_is_approved(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="APPROVED", proposed="New Title")
    execution_oid = _insert_scheduled_execution(project_id=project_id, user_id=user_id, action_id=action_id, page_id=page_id)

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")

    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_connection",
        lambda project_id, db=None: {"project_id": project_id, "status": "CONNECTED", "cms_type": "wordpress", "base_url": "https://example.com"},
    )
    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_credentials",
        lambda project_id, db=None: {"username": "admin", "app_password": "secret"},
    )
    monkeypatch.setattr("app.services.schedule_runner.build_cms_client_from_credentials", lambda **kwargs: cms)
    scheduled_recrawls: list[dict] = []
    monkeypatch.setattr(
        "app.services.schedule_runner.schedule_post_apply_recrawl",
        lambda **kwargs: scheduled_recrawls.append(kwargs) or {"mode": "scheduled", "job_id": "recrawl-job"},
    )

    async def _fast_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.services.schedule_runner.asyncio.sleep", _fast_sleep)

    processed = await schedule_runner._process_due_batch()
    assert processed == 1
    assert cms.update_calls == 1

    db = get_db()
    execution = db["action_executions"].find_one({"_id": execution_oid})
    assert execution is not None
    assert execution["status"] == "APPLIED"
    assert execution["before_snapshot"]["value"] == "Old Title"
    assert execution["after_snapshot"]["value"] == "New Title"

    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action is not None
    assert action["status"] == "APPLIED"
    assert scheduled_recrawls
    assert scheduled_recrawls[0]["page_url"] == "https://example.com/page"


@pytest.mark.anyio
async def test_process_due_batch_applies_scheduled_faq_snapshot(monkeypatch):
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    user_id = str(ObjectId())
    scheduled_payload = {
        "manual_only": True,
        "support_mode": "manual_only",
        "summary": "Scheduled FAQ",
        "faq_candidates": [
            {"question": "Q1", "answer": "A1", "evidence_excerpt": "E1"},
            {"question": "Q2", "answer": "A2", "evidence_excerpt": "E2"},
            {"question": "Q3", "answer": "A3", "evidence_excerpt": "E3"},
        ],
        "jsonld": {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []},
    }
    action_id = _insert_action(
        project_id=project_id,
        page_id=page_id,
        status="APPROVED",
        action_type="ADD_FAQ_SCHEMA",
        payload={
            "manual_only": True,
            "support_mode": "manual_only",
            "summary": "Live FAQ changed after scheduling",
            "faq_candidates": [
                {"question": "Changed 1", "answer": "Changed A1", "evidence_excerpt": "Changed E1"},
                {"question": "Changed 2", "answer": "Changed A2", "evidence_excerpt": "Changed E2"},
                {"question": "Changed 3", "answer": "Changed A3", "evidence_excerpt": "Changed E3"},
            ],
            "jsonld": {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question"}]},
        },
    )
    execution_oid = _insert_scheduled_execution(
        project_id=project_id,
        user_id=user_id,
        action_id=action_id,
        page_id=page_id,
        action_type="ADD_FAQ_SCHEMA",
        field="faq_schema",
        scheduled_payload=scheduled_payload,
    )

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")

    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_connection",
        lambda project_id, db=None: {
            "project_id": project_id,
            "status": "CONNECTED",
            "cms_type": "wordpress",
            "base_url": "https://example.com",
            "companion_installed": True,
            "companion_compatible": True,
            "companion_capabilities": ["companion_faq_render", "companion_jsonld_render"],
        },
    )
    monkeypatch.setattr(
        "app.services.schedule_runner.get_cms_credentials",
        lambda project_id, db=None: {"username": "admin", "app_password": "secret"},
    )
    monkeypatch.setattr("app.services.schedule_runner.build_cms_client_from_credentials", lambda **kwargs: cms)

    async def _fast_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.services.schedule_runner.asyncio.sleep", _fast_sleep)

    processed = await schedule_runner._process_due_batch()
    assert processed == 1

    execution = get_db()["action_executions"].find_one({"_id": execution_oid})
    assert execution is not None
    assert execution["status"] == "APPLIED"
    assert cms.faq_state[("page", "101")]["summary"] == "Scheduled FAQ"
    assert cms.faq_state[("page", "101")]["faq_candidates"][0]["question"] == "Q1"
