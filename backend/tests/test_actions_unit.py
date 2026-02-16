from __future__ import annotations
import pytest
from datetime import datetime
from unittest.mock import MagicMock
import sys

# Mock dependencies before importing the target module
# This allows running the tests in environments where these dependencies are missing
if "pymongo" not in sys.modules:
    sys.modules["pymongo"] = MagicMock()
if "pymongo.collection" not in sys.modules:
    sys.modules["pymongo.collection"] = MagicMock()
if "pymongo.database" not in sys.modules:
    sys.modules["pymongo.database"] = MagicMock()
if "app.services.mongo" not in sys.modules:
    sys.modules["app.services.mongo"] = MagicMock()
if "app.services.utils" not in sys.modules:
    sys.modules["app.services.utils"] = MagicMock()

from app.services.actions import _stable_json, _compute_fingerprint

def test_stable_json_sorts_keys():
    data = {"b": 2, "a": 1, "c": 3}
    expected = '{"a":1,"b":2,"c":3}'
    assert _stable_json(data) == expected

def test_stable_json_handles_none_and_empty():
    assert _stable_json(None) == "null"
    assert _stable_json({}) == "{}"

def test_stable_json_handles_non_serializable():
    # datetimes are not JSON serializable by default
    dt = datetime(2023, 1, 1, 12, 0, 0)
    # _stable_json should use str() for it
    assert _stable_json({"date": dt}) == '{"date":"2023-01-01 12:00:00"}'

def test_stable_json_compact_separators():
    data = {"a": 1, "b": 2}
    # Should not have spaces after commas or colons
    result = _stable_json(data)
    assert " " not in result
    assert result == '{"a":1,"b":2}'

def test_compute_fingerprint_determinism():
    action_type = "UPDATE_TITLE"
    target = {"page_id": "123"}
    payload = {"new_title": "Hello"}

    fp1 = _compute_fingerprint(action_type, target, payload)
    fp2 = _compute_fingerprint(action_type, target, payload)

    assert fp1 == fp2
    assert len(fp1) == 64  # SHA-256 hexdigest length

def test_compute_fingerprint_handles_none():
    action_type = "UPDATE_TITLE"

    fp1 = _compute_fingerprint(action_type, None, None)
    fp2 = _compute_fingerprint(action_type, {}, {})

    assert fp1 == fp2

def test_compute_fingerprint_sensitivity():
    action_type = "UPDATE_TITLE"
    target = {"page_id": "123"}
    payload = {"new_title": "Hello"}

    base_fp = _compute_fingerprint(action_type, target, payload)

    # Change type
    assert _compute_fingerprint("UPDATE_META", target, payload) != base_fp

    # Change target
    assert _compute_fingerprint(action_type, {"page_id": "456"}, payload) != base_fp

    # Change payload
    assert _compute_fingerprint(action_type, target, {"new_title": "World"}) != base_fp

def test_compute_fingerprint_stable_with_target_order():
    action_type = "UPDATE_TITLE"
    target1 = {"a": 1, "b": 2}
    target2 = {"b": 2, "a": 1}
    payload = {"p": 1}

    assert _compute_fingerprint(action_type, target1, payload) == _compute_fingerprint(action_type, target2, payload)
