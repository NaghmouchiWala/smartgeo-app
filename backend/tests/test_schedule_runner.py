from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

import app.services.schedule_runner as schedule_runner
from app.services.mongo import close_client, get_db


class _FakeCmsClient:
    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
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


@pytest.fixture(autouse=True)
def _clean_schedule_runner_collections(test_env):
    close_client()
    db = get_db()
    db["actions"].delete_many({})
    db["action_executions"].delete_many({})
    yield


def _insert_action(*, project_id: str, page_id: str, status: str, proposed: str = "Better Title") -> str:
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
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(oid)


def _insert_scheduled_execution(*, project_id: str, user_id: str, action_id: str, page_id: str) -> ObjectId:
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
