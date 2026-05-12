from __future__ import annotations

from bson import ObjectId

from app.services.confidence_engine import (
    CONFIDENCE_AUTO_DRAFT,
    CONFIDENCE_AUTO_PUBLISH_ELIGIBLE,
    CONFIDENCE_DIAGNOSTIC,
    CONFIDENCE_REVIEW_READY,
    compute_confidence_level,
    record_approval,
    record_publish_result,
    record_rejection,
)


class _SignalCollection:
    def __init__(self):
        self.docs: dict[tuple[str, str, str, str], dict] = {}

    @staticmethod
    def _key(query: dict) -> tuple[str, str, str, str]:
        return (
            query["project_id"],
            query["cms_type"],
            query["action_type"],
            query["template_fingerprint"],
        )

    def find_one_and_update(self, query, update, upsert=False, return_document=None):  # noqa: ANN001, ARG002
        key = self._key(query)
        doc = self.docs.get(key)
        if doc is None:
            if not upsert:
                return None
            doc = {"_id": ObjectId(), "counters": {}}
            doc.update(update.get("$setOnInsert", {}))
            self.docs[key] = doc
        doc.update(update.get("$set", {}))
        for path, value in update.get("$inc", {}).items():
            _, counter = path.split(".", 1)
            doc.setdefault("counters", {})[counter] = int(doc.setdefault("counters", {}).get(counter) or 0) + int(value)
        return doc

    def find_one(self, query):
        return self.docs.get(self._key(query))


class _Db(dict):
    def __init__(self):
        super().__init__()
        self["confidence_signals"] = _SignalCollection()


def test_confidence_uses_approvals_as_weak_signal_for_auto_draft():
    db = _Db()
    project_id = str(ObjectId())

    for _ in range(3):
        record_approval(
            project_id=project_id,
            action_type="UPDATE_TITLE",
            template_fingerprint="product__/products/{slug}",
            cms_type="wordpress",
            db=db,
        )

    confidence = compute_confidence_level(
        project_id=project_id,
        action_type="UPDATE_TITLE",
        template_fingerprint="product__/products/{slug}",
        cms_type="wordpress",
        has_cms=True,
        publishable=True,
        db=db,
    )

    assert confidence["level"] == CONFIDENCE_AUTO_DRAFT


def test_confidence_requires_validated_results_for_auto_publish_eligible():
    db = _Db()
    project_id = str(ObjectId())

    for _ in range(5):
        record_publish_result(
            project_id=project_id,
            action_type="UPDATE_META_DESCRIPTION",
            template_fingerprint="category__/category/{slug}",
            cms_type="wordpress",
            verdict="validated",
            db=db,
        )

    confidence = compute_confidence_level(
        project_id=project_id,
        action_type="UPDATE_META_DESCRIPTION",
        template_fingerprint="category__/category/{slug}",
        cms_type="wordpress",
        has_cms=True,
        publishable=True,
        db=db,
    )

    assert confidence["level"] == CONFIDENCE_AUTO_PUBLISH_ELIGIBLE


def test_confidence_downgrades_immediately_after_regression():
    db = _Db()
    project_id = str(ObjectId())

    record_publish_result(
        project_id=project_id,
        action_type="UPDATE_TITLE",
        template_fingerprint="product__/products/{slug}",
        cms_type="wordpress",
        verdict="regressed",
        db=db,
    )

    confidence = compute_confidence_level(
        project_id=project_id,
        action_type="UPDATE_TITLE",
        template_fingerprint="product__/products/{slug}",
        cms_type="wordpress",
        has_cms=True,
        publishable=True,
        db=db,
    )

    assert confidence["level"] == CONFIDENCE_REVIEW_READY


def test_confidence_marks_diagnostic_types_and_repeated_rejections_as_diagnostic():
    db = _Db()
    project_id = str(ObjectId())

    diagnostic = compute_confidence_level(
        project_id=project_id,
        action_type="PRODUCT_SCHEMA_QUALITY",
        template_fingerprint="product__/products/{slug}",
        db=db,
    )
    assert diagnostic["level"] == CONFIDENCE_DIAGNOSTIC

    for _ in range(3):
        record_rejection(
            project_id=project_id,
            action_type="UPDATE_TITLE",
            template_fingerprint="product__/products/{slug}",
            cms_type="wordpress",
            db=db,
        )

    rejected = compute_confidence_level(
        project_id=project_id,
        action_type="UPDATE_TITLE",
        template_fingerprint="product__/products/{slug}",
        cms_type="wordpress",
        has_cms=True,
        publishable=True,
        db=db,
    )
    assert rejected["level"] == CONFIDENCE_DIAGNOSTIC
