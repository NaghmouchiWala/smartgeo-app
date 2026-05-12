from __future__ import annotations

from datetime import timedelta

from bson import ObjectId

from app.services.measurement_worker import (
    COLLECTION,
    STATUS_PENDING,
    STATUS_VALIDATED,
    create_measurement_job,
    process_measurement_checkpoints,
)
from app.services.utils import utc_now


class _Cursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def sort(self, *_args, **_kwargs):
        return self

    def limit(self, value):
        self.docs = self.docs[:value]
        return self

    def __iter__(self):
        return iter(self.docs)


class _Collection:
    def __init__(self, docs=None):
        self.docs = list(docs or [])

    def find_one_and_update(self, query, update, upsert=False, return_document=None):  # noqa: ANN001, ARG002
        doc = self.find_one(query)
        if doc is None:
            if not upsert:
                return None
            doc = {"_id": ObjectId()}
            doc.update(update.get("$setOnInsert", {}))
            self.docs.append(doc)
        _deep_set(doc, update.get("$set", {}))
        return doc

    def find(self, query):
        return _Cursor([doc for doc in self.docs if _matches(doc, query)])

    def find_one(self, query):
        for doc in self.docs:
            if _matches(doc, query):
                return doc
        return None

    def update_one(self, query, update):
        doc = self.find_one(query)
        if doc is not None:
            _deep_set(doc, update.get("$set", {}))

    def aggregate(self, _pipeline):
        counts = {}
        for doc in self.docs:
            counts[doc.get("status")] = counts.get(doc.get("status"), 0) + 1
        return [{"_id": status, "count": count} for status, count in counts.items()]


class _SignalCollection(_Collection):
    def find_one_and_update(self, query, update, upsert=False, return_document=None):  # noqa: ANN001, ARG002
        doc = self.find_one(query)
        if doc is None:
            if not upsert:
                return None
            doc = {"_id": ObjectId(), "counters": {}}
            doc.update(update.get("$setOnInsert", {}))
            self.docs.append(doc)
        doc.update(update.get("$set", {}))
        for path, value in update.get("$inc", {}).items():
            _, counter = path.split(".", 1)
            doc.setdefault("counters", {})[counter] = int(doc.setdefault("counters", {}).get(counter) or 0) + int(value)
        return doc


class _Db(dict):
    def __init__(self):
        super().__init__()
        self[COLLECTION] = _Collection()
        self["page_features"] = _Collection()
        self["page_audits"] = _Collection()
        self["gsc_metrics_latest"] = _Collection()
        self["confidence_signals"] = _SignalCollection()


def _deep_set(doc: dict, values: dict) -> None:
    for path, value in values.items():
        target = doc
        parts = path.split(".")
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = value


def _get(doc: dict, path: str):
    value = doc
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _matches(doc: dict, query: dict) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(doc, item) for item in expected):
                return False
            continue
        value = _get(doc, key)
        if isinstance(expected, dict):
            if "$lte" in expected and not (value is not None and value <= expected["$lte"]):
                return False
            if "$exists" in expected and ((value is not None) != bool(expected["$exists"])):
                return False
            continue
        if value != expected:
            return False
    return True


def test_create_measurement_job_captures_baseline_and_checkpoints():
    db = _Db()
    project_id = str(ObjectId())
    execution_id = str(ObjectId())
    action_id = str(ObjectId())

    job = create_measurement_job(
        project_id=project_id,
        action={
            "_id": action_id,
            "page_id": "page-1",
            "url": "https://example.com/product/a",
            "type": "UPDATE_TITLE",
            "business_context": {"baseline": {"clicks_28d": 10}, "template_fingerprint": "product__/product/{slug}"},
        },
        execution={"_id": execution_id, "after_snapshot": {"value": "New title"}, "applied_at": utc_now()},
        db=db,
    )

    assert job["status"] == STATUS_PENDING
    assert job["verdict"] == STATUS_PENDING
    assert job["baseline"] == {"clicks_28d": 10}
    assert job["checkpoints"]["reaudit_due_at"] < job["checkpoints"]["gsc_due_at"]


def test_measurement_worker_validates_reaudit_and_feeds_confidence():
    db = _Db()
    project_id = str(ObjectId())
    now = utc_now()
    db[COLLECTION].docs.append(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "execution_id": str(ObjectId()),
            "action_id": str(ObjectId()),
            "page_id": "page-1",
            "url": "https://example.com/product/a",
            "action_type": "UPDATE_TITLE",
            "template_fingerprint": "product__/product/{slug}",
            "cms_type": "wordpress",
            "applied_at": now - timedelta(hours=1),
            "baseline": {"clicks_28d": 10},
            "after_snapshot": {"value": "New commercial title"},
            "status": STATUS_PENDING,
            "verdict": STATUS_PENDING,
            "checkpoints": {"reaudit_due_at": now - timedelta(minutes=1), "gsc_due_at": now + timedelta(days=20)},
        }
    )
    db["page_features"].docs.append(
        {
            "_id": ObjectId(),
            "project_id": project_id,
            "page_id": "page-1",
            "title": "New commercial title",
        }
    )

    assert process_measurement_checkpoints(db=db) == 1

    job = db[COLLECTION].docs[0]
    signal = db["confidence_signals"].docs[0]
    assert job["status"] == STATUS_VALIDATED
    assert job["verdict"] == STATUS_VALIDATED
    assert signal["counters"]["validated_publishes"] == 1
