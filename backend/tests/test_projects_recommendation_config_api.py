from __future__ import annotations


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


def test_project_detail_includes_normalized_recommendation_config(client):
    auth = _signup(client, name="Cfg Detail", email="cfg_detail@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Cfg Project", base_url="https://example.com")

    res = client.get(f"/projects/{project_id}", headers=_auth_headers(auth["access_token"]))
    assert res.status_code == 200, res.text
    payload = res.json()

    assert payload["recommendation_config"]["enabled_action_types"] == []
    assert payload["recommendation_config"]["disabled_action_types"] == []
    assert payload["recommendation_config"]["custom_thresholds"] == {}
    assert payload["recommendation_config"]["suppression_strictness"] == "balanced"
    assert payload["recommendation_config"]["autopilot"] == {
        "enabled": False,
        "allowed_action_types": [],
        "max_auto_publish_batch_size": 10,
        "min_confidence_level": "AUTO_PUBLISH_ELIGIBLE",
        "require_reaudit_after_publish": True,
        "require_rollback_safe": True,
    }


def test_project_recommendation_config_can_be_updated_and_read_back(client):
    auth = _signup(client, name="Cfg Update", email="cfg_update@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Cfg Project", base_url="https://example.com")

    update_res = client.put(
        f"/projects/{project_id}/recommendation-config",
        headers=_auth_headers(auth["access_token"]),
        json={
            "enabled_action_types": ["UPDATE_TITLE", "ADD_STRUCTURED_DATA"],
            "disabled_action_types": ["ADD_AUTHOR_EXPERTISE"],
            "custom_thresholds": {"citation_readiness_score": 0.45},
            "locale_preference": "fr",
            "suppression_strictness": "conservative",
            "quotas": {"max_actions_per_audit": 20, "max_syncs_per_day": 3},
            "autopilot": {
                "enabled": True,
                "allowed_action_types": ["UPDATE_TITLE"],
                "max_auto_publish_batch_size": 5,
                "min_confidence_level": "AUTO_DRAFT",
                "require_reaudit_after_publish": True,
                "require_rollback_safe": True,
            },
        },
    )
    assert update_res.status_code == 200, update_res.text

    get_res = client.get(
        f"/projects/{project_id}/recommendation-config",
        headers=_auth_headers(auth["access_token"]),
    )
    assert get_res.status_code == 200, get_res.text
    config = get_res.json()

    assert config["enabled_action_types"] == ["UPDATE_TITLE", "ADD_STRUCTURED_DATA"]
    assert config["disabled_action_types"] == ["ADD_AUTHOR_EXPERTISE"]
    assert config["custom_thresholds"] == {"citation_readiness_score": 0.45}
    assert config["locale_preference"] == "fr"
    assert config["suppression_strictness"] == "conservative"
    assert config["quotas"] == {"max_actions_per_audit": 20, "max_syncs_per_day": 3}
    assert config["autopilot"] == {
        "enabled": True,
        "allowed_action_types": ["UPDATE_TITLE"],
        "max_auto_publish_batch_size": 5,
        "min_confidence_level": "AUTO_DRAFT",
        "require_reaudit_after_publish": True,
        "require_rollback_safe": True,
    }


def test_project_recommendation_config_is_project_scoped(client):
    auth_a = _signup(client, name="Cfg A", email="cfg_a@example.com", password="password123")
    auth_b = _signup(client, name="Cfg B", email="cfg_b@example.com", password="password123")
    project_b = _create_project(client, token=auth_b["access_token"], name="Cfg B Project", base_url="https://example.org")

    res = client.get(f"/projects/{project_b}/recommendation-config", headers=_auth_headers(auth_a["access_token"]))
    assert res.status_code == 403, res.text


def test_project_recommendation_config_normalizes_autopilot_guardrails(client):
    auth = _signup(client, name="Cfg Guard", email="cfg_guard@example.com", password="password123")
    project_id = _create_project(client, token=auth["access_token"], name="Cfg Guard Project", base_url="https://guard.example.com")

    res = client.put(
        f"/projects/{project_id}/recommendation-config",
        headers=_auth_headers(auth["access_token"]),
        json={
            "autopilot": {
                "enabled": True,
                "allowed_action_types": ["UPDATE_TITLE", "", "  UPDATE_META_DESCRIPTION  "],
                "max_auto_publish_batch_size": "not-a-number",
                "min_confidence_level": "unsafe",
            }
        },
    )

    assert res.status_code == 200, res.text
    autopilot = res.json()["autopilot"]
    assert autopilot["enabled"] is True
    assert autopilot["allowed_action_types"] == ["UPDATE_TITLE", "UPDATE_META_DESCRIPTION"]
    assert autopilot["max_auto_publish_batch_size"] == 10
    assert autopilot["min_confidence_level"] == "AUTO_PUBLISH_ELIGIBLE"
