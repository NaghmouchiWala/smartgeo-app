from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.mongo import get_db
from app.services.apply_v0 import COLLECTION_APPLY_V0_APPROVALS, APPLY_V0_APPROVAL_STATUS_ACTIVE


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signup(client, *, name: str, email: str, password: str) -> dict:
    res = client.post("/auth/signup", json={"name": name, "email": email, "password": password})
    assert res.status_code == 201, res.text
    return res.json()


def _create_project(client, *, token: str, name: str, base_url: str) -> str:
    res = client.post("/projects", headers=_auth_headers(token), json={"name": name, "base_url": base_url})
    assert res.status_code == 201, res.text
    return res.json()["id"]


class _FakeCmsClient:
    async def aclose(self):
        return None


def _prepare_execution_route(monkeypatch):
    monkeypatch.setattr(
        "app.api.executions.get_cms_connection",
        lambda project_id: {"project_id": project_id, "cms_type": "wordpress", "base_url": "https://example.com", "status": "CONNECTED"},
    )
    monkeypatch.setattr(
        "app.api.executions.get_cms_credentials",
        lambda project_id: {"username": "admin", "app_password": "secret"},
    )
    monkeypatch.setattr(
        "app.api.executions.build_cms_client_from_credentials",
        lambda **kwargs: _FakeCmsClient(),
    )


def test_post_dry_run_returns_previews(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    async def _fake_dry_run(self, action_ids):
        return {"results": [{"action_id": action_ids[0], "status": "DRY_RUN_OK", "execution_id": "exec-1", "field": "title", "error": None}]}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.dry_run", _fake_dry_run)

    auth = _signup(client, name="Exec User", email="exec_user@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Project", base_url="https://example.com")
    action_id = str(ObjectId())
    db = get_db()
    now = datetime.now(timezone.utc)
    db["actions"].insert_one(
        {
            "_id": ObjectId(action_id),
            "project_id": project_id,
            "page_id": str(ObjectId()),
            "url": "https://example.com",
            "type": "UPDATE_TITLE",
            "status": "APPROVED",
            "payload": {"proposed": "Better"},
            "created_at": now,
            "updated_at": now,
        }
    )

    res = client.post(
        f"/projects/{project_id}/executions/dry-run",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [action_id]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["results"][0]["status"] == "DRY_RUN_OK"


def test_apply_v0_approve_dry_run_rejects_large_batch(client):
    auth = _signup(client, name="Exec Apply V0 Max", email="exec_apply_v0_max@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Apply V0 Project", base_url="https://example.com")

    res = client.post(
        f"/projects/{project_id}/executions/apply-v0/approve-dry-run",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [str(ObjectId()) for _ in range(4)]},
    )

    assert res.status_code == 400, res.text
    assert "1..3" in res.text


def test_apply_v0_dry_run_endpoint_uses_dedicated_engine_method(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    async def _fake_apply_v0_dry_run(self, action_ids):
        return {
            "results": [
                {
                    "action_id": action_ids[0],
                    "status": "DRY_RUN_OK",
                    "execution_id": "exec-v0",
                    "publish_requires_separate_confirmation": True,
                }
            ]
        }

    monkeypatch.setattr("app.api.executions.ExecutionEngine.dry_run_apply_v0", _fake_apply_v0_dry_run)

    auth = _signup(client, name="Exec Apply V0", email="exec_apply_v0@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Apply V0 Project", base_url="https://example.com")
    action_id = str(ObjectId())

    res = client.post(
        f"/projects/{project_id}/executions/apply-v0/dry-run",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [action_id]},
    )

    assert res.status_code == 200, res.text
    assert res.json()["results"][0]["status"] == "DRY_RUN_OK"
    assert res.json()["results"][0]["publish_requires_separate_confirmation"] is True


def test_apply_v0_apply_endpoint_uses_dedicated_engine_method(client, monkeypatch):
    _prepare_execution_route(monkeypatch)
    monkeypatch.setattr("app.api.executions.ExecutionEngine.cleanup_zombie_executions", lambda **kwargs: 0)

    async def _fake_apply_v0(self, action_ids):
        return {
            "results": [
                {
                    "action_id": action_ids[0],
                    "status": "APPLIED",
                    "execution_id": "exec-v0-apply",
                    "field": "meta_description",
                }
            ],
            "guardrails": ["Only previewed meta descriptions are eligible."],
        }

    monkeypatch.setattr("app.api.executions.ExecutionEngine.execute_apply_v0", _fake_apply_v0)

    auth = _signup(client, name="Exec Apply V0 Publish", email="exec_apply_v0_publish@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Apply V0 Publish Project", base_url="https://example.com")
    action_id = str(ObjectId())

    res = client.post(
        f"/projects/{project_id}/executions/apply-v0/apply",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [action_id]},
    )

    assert res.status_code == 200, res.text
    assert res.json()["results"][0]["status"] == "APPLIED"
    assert res.json()["results"][0]["field"] == "meta_description"


def test_apply_v0_remove_dry_run_approval_marks_active_approval_removed(client):
    auth = _signup(client, name="Exec Apply V0 Remove", email="exec_apply_v0_remove@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Apply V0 Remove Project", base_url="https://example.com")
    action_id = str(ObjectId())
    db = get_db()
    now = datetime.now(timezone.utc)
    db[COLLECTION_APPLY_V0_APPROVALS].insert_one(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "action_id": action_id,
            "purpose": "dry_run",
            "status": APPLY_V0_APPROVAL_STATUS_ACTIVE,
            "user_id": auth["user"]["id"],
            "approved_by": auth["user"]["id"],
            "approved_at": now,
            "created_at": now,
            "updated_at": now,
        }
    )

    res = client.post(
        f"/projects/{project_id}/executions/apply-v0/remove-dry-run-approval",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [action_id]},
    )

    assert res.status_code == 200, res.text
    assert res.json()["removed"] == 1
    assert (
        db[COLLECTION_APPLY_V0_APPROVALS].count_documents(
            {"project_id": project_id, "action_id": action_id, "status": APPLY_V0_APPROVAL_STATUS_ACTIVE}
        )
        == 0
    )


def test_post_apply_returns_per_action_results(client, monkeypatch):
    _prepare_execution_route(monkeypatch)
    monkeypatch.setattr("app.api.executions.ExecutionEngine.cleanup_zombie_executions", lambda **kwargs: 0)

    async def _fake_execute(self, action_ids):
        return {"results": [{"action_id": action_ids[0], "status": "APPLIED", "execution_id": "exec-2", "error": None}]}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.execute", _fake_execute)

    auth = _signup(client, name="Exec Apply", email="exec_apply@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Apply Project", base_url="https://example.com")
    action_id = str(ObjectId())

    res = client.post(
        f"/projects/{project_id}/executions/apply",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [action_id]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["results"][0]["status"] == "APPLIED"


def test_post_rollback_execution(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    async def _fake_rollback(self, execution_id, *, force=False):
        return {"execution_id": execution_id, "status": "ROLLED_BACK", "error": None}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.rollback", _fake_rollback)

    auth = _signup(client, name="Exec Rollback", email="exec_rollback@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Rollback Project", base_url="https://example.com")
    execution_id = str(ObjectId())

    res = client.post(
        f"/projects/{project_id}/executions/{execution_id}/rollback",
        headers=_auth_headers(auth["access_token"]),
        json={"force": False},
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "ROLLED_BACK"


def test_get_timeline_paginated(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    def _fake_timeline(self, *, page_id, limit, offset, status=None):
        return {"items": [{"id": "e1"}, {"id": "e2"}], "total": 2, "limit": limit, "offset": offset}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.get_timeline", _fake_timeline)

    auth = _signup(client, name="Exec Timeline", email="exec_timeline@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Timeline Project", base_url="https://example.com")
    page_id = str(ObjectId())

    res = client.get(
        f"/projects/{project_id}/executions/timeline/{page_id}?limit=2&offset=1",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 200, res.text
    assert res.json()["limit"] == 2
    assert res.json()["offset"] == 1
    assert len(res.json()["items"]) == 2


def test_get_list_executions_for_project(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    def _fake_list(self, *, limit, offset, status=None, page_id=None):
        return {"items": [{"id": "e1"}], "total": 1, "limit": limit, "offset": offset}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.list_executions", _fake_list)

    auth = _signup(client, name="Exec List", email="exec_list@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec List Project", base_url="https://example.com")

    res = client.get(f"/projects/{project_id}/executions?limit=10&offset=0", headers=_auth_headers(auth["access_token"]))
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 1


def test_auth_isolation_forbidden_on_other_project(client, monkeypatch):
    _prepare_execution_route(monkeypatch)
    monkeypatch.setattr("app.api.executions.ExecutionEngine.cleanup_zombie_executions", lambda **kwargs: 0)

    async def _fake_execute(self, action_ids):
        return {"results": []}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.execute", _fake_execute)

    auth_a = _signup(client, name="Exec A", email="exec_a@example.com", password="password123")
    auth_b = _signup(client, name="Exec B", email="exec_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="Exec B Project", base_url="https://example.org")

    res = client.post(
        f"/projects/{project_b}/executions/apply",
        headers=_auth_headers(auth_a["access_token"]),
        json={"action_ids": [str(ObjectId())]},
    )
    assert res.status_code == 403, res.text


def test_apply_triggers_zombie_cleanup(client, monkeypatch):
    _prepare_execution_route(monkeypatch)
    calls = {"count": 0}

    def _fake_cleanup(**kwargs):
        calls["count"] += 1
        return 0

    async def _fake_execute(self, action_ids):
        return {"results": [{"action_id": action_ids[0], "status": "APPLIED"}]}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.cleanup_zombie_executions", _fake_cleanup)
    monkeypatch.setattr("app.api.executions.ExecutionEngine.execute", _fake_execute)

    auth = _signup(client, name="Exec Cleanup", email="exec_cleanup@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Cleanup Project", base_url="https://example.com")

    res = client.post(
        f"/projects/{project_id}/executions/apply",
        headers=_auth_headers(auth["access_token"]),
        json={"action_ids": [str(ObjectId())]},
    )
    assert res.status_code == 200, res.text
    assert calls["count"] == 1


def test_post_schedule_returns_results(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    async def _fake_schedule(self, action_ids, scheduled_at):
        return {"results": [{"action_id": action_ids[0], "status": "SCHEDULED", "execution_id": "exec-3", "error": None}]}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.schedule", _fake_schedule)

    auth = _signup(client, name="Exec Schedule", email="exec_schedule@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Schedule Project", base_url="https://example.com")
    action_id = str(ObjectId())

    res = client.post(
        f"/projects/{project_id}/executions/schedule",
        headers=_auth_headers(auth["access_token"]),
        json={
            "action_ids": [action_id],
            "scheduled_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["results"][0]["status"] == "SCHEDULED"


def test_get_impact_estimate_returns_payload(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    async def _fake_estimate_impact(self, action_ids):
        return {
            "total_actions": len(action_ids),
            "pages_affected": 1,
            "estimated_traffic_change_pct": 1.5,
            "estimated_impressions_change": 180,
            "confidence": "MEDIUM",
            "breakdown": [],
        }

    monkeypatch.setattr("app.api.executions.ExecutionEngine.estimate_impact", _fake_estimate_impact)

    auth = _signup(client, name="Exec Impact", email="exec_impact@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Impact Project", base_url="https://example.com")
    action_id = str(ObjectId())

    res = client.get(
        f"/projects/{project_id}/executions/impact-estimate?action_ids={action_id}",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 200, res.text
    assert res.json()["total_actions"] == 1


def test_delete_cancel_scheduled_returns_payload(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    def _fake_cancel_scheduled(self, execution_id):
        return {"id": execution_id, "status": "CANCELLED"}

    monkeypatch.setattr("app.api.executions.ExecutionEngine.cancel_scheduled", _fake_cancel_scheduled)

    auth = _signup(client, name="Exec Cancel", email="exec_cancel@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Cancel Project", base_url="https://example.com")
    execution_id = str(ObjectId())

    res = client.delete(
        f"/projects/{project_id}/executions/{execution_id}/schedule",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "CANCELLED"


def test_delete_cancel_scheduled_not_found_returns_404(client, monkeypatch):
    _prepare_execution_route(monkeypatch)

    def _fake_cancel_scheduled(self, execution_id):
        raise ValueError("Scheduled execution not found or not in SCHEDULED state")

    monkeypatch.setattr("app.api.executions.ExecutionEngine.cancel_scheduled", _fake_cancel_scheduled)

    auth = _signup(client, name="Exec Cancel Missing", email="exec_cancel_missing@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Exec Cancel Missing Project", base_url="https://example.com")
    execution_id = str(ObjectId())

    res = client.delete(
        f"/projects/{project_id}/executions/{execution_id}/schedule",
        headers=_auth_headers(auth["access_token"]),
    )
    assert res.status_code == 404, res.text
