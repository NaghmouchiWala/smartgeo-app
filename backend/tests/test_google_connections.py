from __future__ import annotations

from datetime import timedelta

from bson import ObjectId

from app.models.connections import GoogleConnectionStatus
from app.services import google_connections
from app.services.google_connections import claim_google_sync_start
from app.services.utils import utc_now


class _Collection:
    def __init__(self, doc):
        self.doc = dict(doc)

    def find_one_and_update(self, query, update, return_document=None):  # noqa: ANN001, ARG002
        if not _matches(self.doc, query):
            return None
        self.doc.update(update.get("$set", {}))
        return self.doc


def _matches(doc: dict, query: dict) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(doc, item) for item in expected):
                return False
            continue
        value = doc.get(key)
        if isinstance(expected, dict):
            if "$nin" in expected and value in expected["$nin"]:
                return False
            if "$ne" in expected and value == expected["$ne"]:
                return False
            if "$lte" in expected and not (value is not None and value <= expected["$lte"]):
                return False
            continue
        if value != expected:
            return False
    return True


def test_claim_google_sync_start_sets_atomic_lock(monkeypatch):
    project_id = str(ObjectId())
    collection = _Collection(
        {
            "project_id": project_id,
            "status": GoogleConnectionStatus.CONNECTED.value,
            "gsc_property_url": "sc-domain:example.com",
            "sync_in_progress": False,
        }
    )
    monkeypatch.setattr(google_connections, "_col", lambda db=None: collection)

    claimed = claim_google_sync_start(project_id=project_id)

    assert claimed is not None
    assert claimed["sync_in_progress"] is True
    assert claimed["sync_error"] is None


def test_claim_google_sync_start_refuses_active_lock(monkeypatch):
    project_id = str(ObjectId())
    collection = _Collection(
        {
            "project_id": project_id,
            "status": GoogleConnectionStatus.CONNECTED.value,
            "gsc_property_url": "sc-domain:example.com",
            "sync_in_progress": True,
            "sync_started_at": utc_now() - timedelta(minutes=5),
        }
    )
    monkeypatch.setattr(google_connections, "_col", lambda db=None: collection)

    assert claim_google_sync_start(project_id=project_id) is None


def test_claim_google_sync_start_reclaims_stale_lock(monkeypatch):
    project_id = str(ObjectId())
    collection = _Collection(
        {
            "project_id": project_id,
            "status": GoogleConnectionStatus.CONNECTED.value,
            "gsc_property_url": "sc-domain:example.com",
            "sync_in_progress": True,
            "sync_started_at": utc_now() - timedelta(minutes=45),
        }
    )
    monkeypatch.setattr(google_connections, "_col", lambda db=None: collection)

    claimed = claim_google_sync_start(project_id=project_id)

    assert claimed is not None
    assert claimed["sync_in_progress"] is True
