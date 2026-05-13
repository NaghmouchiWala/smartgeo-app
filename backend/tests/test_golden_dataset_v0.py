from __future__ import annotations

import json
from pathlib import Path


REQUIRED_FIELDS = {
    "expected_page_type",
    "expected_primary_entity",
    "expected_snapshot_quality",
    "expected_allowed_actions",
    "expected_blocked_actions",
    "protected_tokens",
    "must_not_invent_fields",
}


def _load_manifest() -> dict:
    path = Path(__file__).parent / "fixtures" / "golden_dataset_v0.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _expand(manifest: dict) -> list[dict]:
    scenarios: list[dict] = []
    for group in manifest.get("scenario_groups", []):
        for index in range(1, int(group["count"]) + 1):
            scenario = dict(group)
            scenario["id"] = f"{group['id_prefix']}_{index:03d}"
            scenario["url"] = group["url_template"].format(n=index)
            scenario["fixture"] = group["fixture"].format(n=index)
            scenarios.append(scenario)
    return scenarios


def test_golden_dataset_v0_has_required_scenario_coverage():
    manifest = _load_manifest()
    scenarios = _expand(manifest)

    assert 80 <= len(scenarios) <= 100
    assert len(scenarios) == manifest["expanded_count"]

    for scenario in scenarios:
        missing = REQUIRED_FIELDS - set(scenario)
        assert not missing, f"{scenario['id']} missing fields: {sorted(missing)}"
        assert scenario.get("expected_grouping") or scenario.get("expected_no_grouping") is True
        assert isinstance(scenario["expected_allowed_actions"], list)
        assert isinstance(scenario["expected_blocked_actions"], list)
        assert isinstance(scenario["must_not_invent_fields"], list)


def test_do_not_modify_scenarios_have_no_publishable_actions():
    manifest = _load_manifest()
    scenarios = _expand(manifest)

    do_not_modify = [scenario for scenario in scenarios if scenario["id"].startswith("do_not_modify")]
    assert len(do_not_modify) == 10
    assert all(scenario["expected_allowed_actions"] == [] for scenario in do_not_modify)
    assert all(scenario.get("expected_no_grouping") is True for scenario in do_not_modify)
