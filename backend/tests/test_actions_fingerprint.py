from __future__ import annotations
import sys
import hashlib
from datetime import datetime
from unittest.mock import patch, MagicMock
import pytest

# --- Mocking dependencies for restricted environment ---
# We use a scoped patch to avoid global side effects in the test suite
# while still allowing the actions service to be imported without its
# heavy dependencies (pymongo, etc).
MOCKS = {
    "pymongo": MagicMock(),
    "pymongo.collection": MagicMock(),
    "pymongo.database": MagicMock(),
    "bson": MagicMock(),
    "bson.errors": MagicMock(),
    "app.services.mongo": MagicMock(),
}

@pytest.fixture(scope="module")
def actions_service():
    """
    Fixture that provides the actions service module with mocked dependencies.
    This ensures that tests for pure logic functions (like fingerprinting)
    can run even when the database driver is not installed.
    """
    with patch.dict(sys.modules, MOCKS):
        from app.services import actions
        # We don't reload here as it might affect other tests,
        # but we ensure it is imported within the patch context.
        yield actions

def test_stable_json_ordering(actions_service):
    """Verify that _stable_json ensures deterministic key ordering."""
    data1 = {"a": 1, "b": 2, "c": 3}
    data2 = {"c": 3, "a": 1, "b": 2}

    assert actions_service._stable_json(data1) == actions_service._stable_json(data2)
    assert actions_service._stable_json(data1) == '{"a":1,"b":2,"c":3}'

def test_stable_json_compact(actions_service):
    """Verify that _stable_json uses compact separators (no spaces)."""
    data = {"a": 1, "b": 2}
    # Standard json.dumps is {"a": 1, "b": 2} or {"a": 1, "b": 2}
    # Compact is {"a":1,"b":2}
    assert " " not in actions_service._stable_json(data)
    assert actions_service._stable_json(data) == '{"a":1,"b":2}'

def test_stable_json_fallback(actions_service):
    """Verify that _stable_json falls back to str() for non-serializable objects."""
    dt = datetime(2024, 1, 1, 12, 0, 0)
    data = {"timestamp": dt}

    # datetime is not JSON serializable by default
    result = actions_service._stable_json(data)
    assert "2024-01-01 12:00:00" in result
    assert result == '{"timestamp":"2024-01-01 12:00:00"}'

def test_compute_fingerprint_consistency(actions_service):
    """Verify that same inputs produce the same fingerprint."""
    action_type = "UPDATE_TITLE"
    target = {"page_id": "123", "url": "https://example.com"}
    payload = {"new_title": "Hello World"}

    fp1 = actions_service._compute_fingerprint(action_type, target, payload)
    fp2 = actions_service._compute_fingerprint(action_type, target, payload)

    assert fp1 == fp2
    assert len(fp1) == 64 # SHA-256 hexdigest length

def test_compute_fingerprint_ordering(actions_service):
    """Verify that key ordering in target/payload does not affect fingerprint."""
    action_type = "UPDATE_TITLE"

    target1 = {"page_id": "123", "url": "https://example.com"}
    target2 = {"url": "https://example.com", "page_id": "123"}

    payload1 = {"a": 1, "b": 2}
    payload2 = {"b": 2, "a": 1}

    fp1 = actions_service._compute_fingerprint(action_type, target1, payload1)
    fp2 = actions_service._compute_fingerprint(action_type, target2, payload2)

    assert fp1 == fp2

def test_compute_fingerprint_uniqueness(actions_service):
    """Verify that different inputs produce different fingerprints."""
    action_type = "UPDATE_TITLE"
    target = {"page_id": "123"}
    payload = {"new_title": "Hello"}

    base_fp = actions_service._compute_fingerprint(action_type, target, payload)

    # Different type
    assert actions_service._compute_fingerprint("ADD_H1", target, payload) != base_fp

    # Different target
    assert actions_service._compute_fingerprint(action_type, {"page_id": "456"}, payload) != base_fp

    # Different payload
    assert actions_service._compute_fingerprint(action_type, target, {"new_title": "World"}) != base_fp

def test_compute_fingerprint_none_handling(actions_service):
    """Verify that None values for target and payload are handled (treated as empty dict)."""
    action_type = "UPDATE_TITLE"

    fp_with_none = actions_service._compute_fingerprint(action_type, None, None)
    fp_with_empty = actions_service._compute_fingerprint(action_type, {}, {})

    assert fp_with_none == fp_with_empty

    # Expected content for {"type": "UPDATE_TITLE", "target": {}, "payload": {}}
    # _stable_json -> {"payload":{},"target":{},"type":"UPDATE_TITLE"}
    expected_json = '{"payload":{},"target":{},"type":"UPDATE_TITLE"}'
    expected_fp = hashlib.sha256(expected_json.encode("utf-8")).hexdigest()

    assert fp_with_none == expected_fp
