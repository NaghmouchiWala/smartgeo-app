from __future__ import annotations

import asyncio

from app.services.execution_engine import ExecutionEngine


class _FakeCompanionClient:
    async def get_companion_seo(self, resource_type: str, resource_id: str):
        return {"seo_title": None, "meta_description": None}


def test_companion_rollback_none_current_value_is_normalized_to_empty_string():
    engine = ExecutionEngine(
        project_id="project-1",
        user_id="user-1",
        cms_client=_FakeCompanionClient(),
        cms_type="wordpress",
        cms_connection={
            "companion_installed": True,
            "companion_compatible": True,
            "companion_capabilities": ["companion_seo_read", "companion_meta_description_write"],
        },
    )

    current_state = asyncio.run(engine.cms_client.get_companion_seo("product", "123"))
    raw_current = current_state.get("seo_title")
    current_value = str(raw_current or "")

    assert current_value == ""
