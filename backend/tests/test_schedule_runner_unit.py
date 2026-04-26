from __future__ import annotations

import pytest

import app.services.schedule_runner as schedule_runner


@pytest.mark.anyio
async def test_apply_single_scheduled_surfaces_connection_error_without_engine_cleanup_crash(monkeypatch):
    monkeypatch.setattr("app.services.schedule_runner.get_db", lambda: {})
    monkeypatch.setattr("app.services.schedule_runner.get_cms_connection", lambda project_id, db=None: None)
    monkeypatch.setattr("app.services.schedule_runner.get_cms_credentials", lambda project_id, db=None: None)

    with pytest.raises(RuntimeError, match="CMS connection unavailable"):
        await schedule_runner._apply_single_scheduled(
            {
                "id": "execution-1",
                "project_id": "project-1",
                "action_id": "action-1",
            }
        )
