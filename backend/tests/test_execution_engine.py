from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

from app.services.execution_engine import (
    ExecutionEngine,
    STATUS_APPLIED,
    STATUS_APPLY_FAILED,
    STATUS_DRY_RUN_OK,
    STATUS_ROLLED_BACK,
    STATUS_ROLLBACK_CONFLICT,
    STATUS_SKIPPED_UNSUPPORTED,
)
from app.services.mongo import close_client, get_db


class _FakeCmsClient:
    def __init__(self) -> None:
        self.resources: dict[tuple[str, str], dict] = {}
        self.fail_next_update = False
        self.update_calls = 0
        self._tick = 0

    def add_resource(self, *, resource_type: str, resource_id: str, title: str = "Old", content: str = "Old", excerpt: str = "Old") -> None:
        self.resources[(resource_type, resource_id)] = {
            "id": int(resource_id),
            "title": {"rendered": title},
            "content": {"rendered": content},
            "excerpt": {"rendered": excerpt},
            "meta": {},
            "modified_gmt": "2026-02-01T10:00:00+00:00",
        }

    async def get_resource(self, resource_type: str, resource_id: str) -> dict:
        return copy.deepcopy(self.resources[(resource_type, resource_id)])

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict) -> dict:
        self.update_calls += 1
        if self.fail_next_update:
            self.fail_next_update = False
            raise RuntimeError("CMS update failed")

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
        return copy.deepcopy(resource)


@pytest.fixture(autouse=True)
def _clean_execution_collections(test_env):
    close_client()
    db = get_db()
    db["actions"].delete_many({})
    db["cms_page_mappings"].delete_many({})
    db["action_executions"].delete_many({})
    yield


def _insert_mapping(*, project_id: str, page_id: str, resource_type: str = "page", resource_id: str = "101"):
    now = datetime.now(timezone.utc)
    db = get_db()
    db["cms_page_mappings"].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/page",
            "cms_type": "wordpress",
            "cms_resource_type": resource_type,
            "cms_resource_id": resource_id,
            "cms_resource_slug": "page",
            "cms_title": "Page",
            "sync_status": "SYNCED",
            "created_at": now,
            "updated_at": now,
        }
    )


def _insert_action(
    *,
    project_id: str,
    page_id: str,
    action_type: str = "UPDATE_TITLE",
    status: str = "APPROVED",
    proposed: str = "Better Title",
) -> str:
    now = datetime.now(timezone.utc)
    db = get_db()
    oid = ObjectId()
    db["actions"].insert_one(
        {
            "_id": oid,
            "project_id": project_id,
            "page_id": page_id,
            "url": "https://example.com/page",
            "type": action_type,
            "status": status,
            "payload": {"current": "Old", "proposed": proposed},
            "created_at": now,
            "updated_at": now,
        }
    )
    return str(oid)


def _build_engine(*, project_id: str, user_id: str, cms_client: _FakeCmsClient) -> ExecutionEngine:
    return ExecutionEngine(project_id=project_id, user_id=user_id, cms_client=cms_client, cms_type="wordpress")


@pytest.mark.anyio
async def test_execute_success_path():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="UPDATE_TITLE")
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLIED

    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPLIED"
    assert "execution_claim_key" not in action

    execution = db["action_executions"].find_one({"action_id": action_id})
    assert execution["status"] == STATUS_APPLIED
    assert execution["before_snapshot"]["value"] == "Old Title"
    assert execution["after_snapshot"]["value"] == "Better Title"


@pytest.mark.anyio
async def test_execute_cms_error_marks_apply_failed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    cms.fail_next_update = True
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLY_FAILED

    db = get_db()
    execution = db["action_executions"].find_one({"action_id": action_id})
    assert execution["status"] == STATUS_APPLY_FAILED
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"
    assert "execution_claim_key" not in action


@pytest.mark.anyio
async def test_rollback_success():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    rollback_payload = await engine.rollback(execution_id)
    assert rollback_payload["status"] == STATUS_ROLLED_BACK

    db = get_db()
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "APPROVED"
    execution = db["action_executions"].find_one({"_id": ObjectId(execution_id)})
    assert execution["status"] == STATUS_ROLLED_BACK


@pytest.mark.anyio
async def test_rollback_conflict_detection():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    cms.resources[("page", "101")]["title"] = {"rendered": "Changed elsewhere"}
    cms.resources[("page", "101")]["modified_gmt"] = "2026-02-01T10:30:00+00:00"

    rollback_payload = await engine.rollback(execution_id, force=False)
    assert rollback_payload["status"] == STATUS_ROLLBACK_CONFLICT


@pytest.mark.anyio
async def test_force_rollback_bypasses_conflict():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    cms.resources[("page", "101")]["title"] = {"rendered": "Changed elsewhere"}

    rollback_payload = await engine.rollback(execution_id, force=True)
    assert rollback_payload["status"] == STATUS_ROLLED_BACK


@pytest.mark.anyio
async def test_deterministic_idempotence():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    first = await engine.execute([action_id])
    assert first["results"][0]["status"] == STATUS_APPLIED

    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {"$set": {"status": "APPROVED", "updated_at": datetime.now(timezone.utc)}, "$unset": {"applied_at": ""}},
    )
    second = await engine.execute([action_id])
    assert second["results"][0]["status"] == "SKIPPED_IDEMPOTENT"


@pytest.mark.anyio
async def test_sleep_called_between_actions(monkeypatch):
    project_id = str(ObjectId())
    page_id_a = str(ObjectId())
    page_id_b = str(ObjectId())
    action_id_a = _insert_action(project_id=project_id, page_id=page_id_a, proposed="Title A")
    action_id_b = _insert_action(project_id=project_id, page_id=page_id_b, proposed="Title B")
    _insert_mapping(project_id=project_id, page_id=page_id_a, resource_id="101")
    _insert_mapping(project_id=project_id, page_id=page_id_b, resource_id="102")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old A")
    cms.add_resource(resource_type="page", resource_id="102", title="Old B")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    calls: list[float] = []

    async def _fake_sleep(seconds: float):
        calls.append(seconds)

    monkeypatch.setattr("app.services.execution_engine.asyncio.sleep", _fake_sleep)
    await engine.execute([action_id_a, action_id_b])
    assert calls == [1, 1]


@pytest.mark.anyio
async def test_only_approved_actions_are_processed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, status="PROPOSED")
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_NOT_APPROVED"


@pytest.mark.anyio
async def test_project_isolation_on_action_lookup():
    project_a = str(ObjectId())
    project_b = str(ObjectId())
    page_id_b = str(ObjectId())
    action_id_b = _insert_action(project_id=project_b, page_id=page_id_b)

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101")
    engine = _build_engine(project_id=project_a, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id_b])
    assert payload["results"][0]["status"] == "ERROR"


@pytest.mark.anyio
async def test_rollback_action_update_is_conditional():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    apply_payload = await engine.execute([action_id])
    execution_id = apply_payload["results"][0]["execution_id"]
    db = get_db()
    db["actions"].update_one({"_id": ObjectId(action_id)}, {"$set": {"status": "REJECTED"}})

    await engine.rollback(execution_id, force=True)
    action = db["actions"].find_one({"_id": ObjectId(action_id)})
    assert action["status"] == "REJECTED"


@pytest.mark.anyio
async def test_dry_run_does_not_modify_cms():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_DRY_RUN_OK
    assert cms.update_calls == 0


@pytest.mark.anyio
async def test_dry_run_unsupported_action_is_persisted():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="SET_CANONICAL")

    cms = _FakeCmsClient()
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.dry_run([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED


def test_timeline_sorted_desc():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["action_executions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-{project_id}-1",
                "created_at": now - timedelta(minutes=2),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-{project_id}-2",
                "created_at": now,
            },
        ]
    )
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = engine.get_timeline(page_id=page_id, limit=20, offset=0)
    assert payload["items"][0]["created_at"] > payload["items"][1]["created_at"]


def test_timeline_pagination():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    for idx in range(5):
        db["action_executions"].insert_one(
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "page_id": page_id,
                "status": STATUS_DRY_RUN_OK,
                "execution_key": f"timeline-page-{project_id}-{idx}",
                "created_at": now - timedelta(minutes=idx),
            }
        )

    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())
    payload = engine.get_timeline(page_id=page_id, limit=2, offset=2)
    assert payload["limit"] == 2
    assert payload["offset"] == 2
    assert len(payload["items"]) == 2


@pytest.mark.anyio
async def test_apply_unsupported_action_type():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id, action_type="UPDATE_ROBOTS")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=_FakeCmsClient())

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_SKIPPED_UNSUPPORTED


@pytest.mark.anyio
async def test_no_mapping_returns_apply_failed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)

    cms = _FakeCmsClient()
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == STATUS_APPLY_FAILED


def test_cleanup_zombie_executions_marks_stale_records():
    project_id = str(ObjectId())
    now = datetime.now(timezone.utc)
    db = get_db()
    db["action_executions"].insert_many(
        [
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "status": "APPLYING",
                "execution_key": f"zombie-{project_id}-old",
                "started_at": now - timedelta(minutes=10),
                "created_at": now - timedelta(minutes=10),
                "updated_at": now - timedelta(minutes=10),
            },
            {
                "_id": ObjectId(),
                "project_id": project_id,
                "status": "APPLYING",
                "execution_key": f"zombie-{project_id}-fresh",
                "started_at": now - timedelta(minutes=1),
                "created_at": now - timedelta(minutes=1),
                "updated_at": now - timedelta(minutes=1),
            },
        ]
    )

    changed = ExecutionEngine.cleanup_zombie_executions(timeout_minutes=5)
    assert changed == 1
    stale = list(db["action_executions"].find({"project_id": project_id}).sort("started_at", 1))
    assert stale[0]["status"] == STATUS_APPLY_FAILED
    assert stale[1]["status"] == "APPLYING"


@pytest.mark.anyio
async def test_double_apply_atomic_claim_skips_when_already_claimed():
    project_id = str(ObjectId())
    page_id = str(ObjectId())
    action_id = _insert_action(project_id=project_id, page_id=page_id)
    _insert_mapping(project_id=project_id, page_id=page_id, resource_id="101")

    db = get_db()
    db["actions"].update_one(
        {"_id": ObjectId(action_id)},
        {
            "$set": {
                "execution_claim_key": "already-claimed",
                "execution_claimed_at": datetime.now(timezone.utc),
            }
        },
    )

    cms = _FakeCmsClient()
    cms.add_resource(resource_type="page", resource_id="101", title="Old Title")
    engine = _build_engine(project_id=project_id, user_id=str(ObjectId()), cms_client=cms)

    payload = await engine.execute([action_id])
    assert payload["results"][0]["status"] == "SKIPPED_ALREADY_CLAIMED"
