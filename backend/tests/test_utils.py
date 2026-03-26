from __future__ import annotations

from datetime import datetime, timezone

from bson import ObjectId

from app.services.utils import (
    parse_datetime_optional,
    parse_datetime_or,
    updated_at_sort_key,
    with_id,
)


def test_parse_datetime_optional_returns_none_for_invalid_values():
    assert parse_datetime_optional(None) is None
    assert parse_datetime_optional("") is None
    assert parse_datetime_optional("not-a-date") is None


def test_parse_datetime_or_uses_fallback_when_needed():
    fallback = datetime(2026, 3, 26, 10, 0, tzinfo=timezone.utc)
    assert parse_datetime_or("not-a-date", fallback) == fallback


def test_with_id_stringifies_object_id_without_mutating_source():
    oid = ObjectId()
    original = {"_id": oid, "name": "demo"}

    normalized = with_id(original)

    assert normalized == {"id": str(oid), "name": "demo"}
    assert original["_id"] == oid


def test_updated_at_sort_key_uses_datetime_min_for_invalid_values():
    valid = updated_at_sort_key("2026-03-26T10:20:30Z")
    invalid = updated_at_sort_key("bad-value")

    assert valid > invalid
