from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.database import Database

from app.services.mongo import get_db
from app.services.utils import validate_object_id


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _nlp_latest(db: Optional[Database] = None):
    return _db(db)["nlp_signals_latest"]


def _nlp_history(db: Optional[Database] = None):
    return _db(db)["nlp_signals_history"]


def _geo_latest(db: Optional[Database] = None):
    return _db(db)["geo_signals_latest"]


def _geo_history(db: Optional[Database] = None):
    return _db(db)["geo_signals_history"]


def _effective_geo_query(project_id: str) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "prompt_test.skip_reason": {"$ne": "QUICK_SCAN"},
    }


def upsert_nlp_signals_latest(
    *,
    project_id: str,
    page_id: str,
    url: str,
    nlp_signals: dict[str, Any],
    embedding: list[float],
    embedding_model: str,
    content_hash: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    validate_object_id(page_id, "page_id")
    now = _utc_now()

    payload = {
        "project_id": project_id,
        "page_id": page_id,
        "url": url,
        "entities": nlp_signals.get("entities", []),
        "entity_type_counts": nlp_signals.get("entity_type_counts", {}),
        "topics": nlp_signals.get("topics", []),
        "intent": nlp_signals.get("intent", "other"),
        "word_count": int(nlp_signals.get("word_count", 0)),
        "sentence_count": int(nlp_signals.get("sentence_count", 0)),
        "avg_sentence_length": float(nlp_signals.get("avg_sentence_length", 0.0)),
        "language": nlp_signals.get("language", "unknown"),
        "clean_text_excerpt": str(nlp_signals.get("clean_text_excerpt", "") or ""),
        "embedding": embedding,
        "embedding_model": embedding_model,
        "content_hash": content_hash,
        "updated_at": now,
    }

    doc = _nlp_latest(db).find_one_and_update(
        {"project_id": project_id, "page_id": page_id},
        {"$setOnInsert": {"created_at": now}, "$set": payload},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        doc = _nlp_latest(db).find_one({"project_id": project_id, "page_id": page_id}) or {}
    doc["id"] = str(doc.pop("_id"))
    return doc


def append_nlp_signals_history(*, latest_doc: dict[str, Any], db: Optional[Database] = None) -> None:
    snapshot = dict(latest_doc)
    snapshot.pop("id", None)
    snapshot.pop("_id", None)
    snapshot["snapshot_at"] = _utc_now()
    _nlp_history(db).insert_one(snapshot)


def upsert_geo_signals_latest(
    *,
    project_id: str,
    page_id: str,
    url: str,
    geo_signals: dict[str, Any],
    prompt_test: dict[str, Any],
    content_hash: str,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    validate_object_id(page_id, "page_id")
    now = _utc_now()

    payload = {
        "project_id": project_id,
        "page_id": page_id,
        "url": url,
        "answer_first_score": float(geo_signals.get("answer_first_score", 0.0)),
        "citation_readiness_score": float(geo_signals.get("citation_readiness_score", 0.0)),
        "entity_coverage_score": float(geo_signals.get("entity_coverage_score", 0.0)),
        "freshness_score": float(geo_signals.get("freshness_score", 0.0)),
        "structure_score": float(geo_signals.get("structure_score", 0.0)),
        "geo_total_score": int(geo_signals.get("geo_total_score", 0)),
        "prompt_test": prompt_test or {},
        "content_hash": content_hash,
        "updated_at": now,
    }

    doc = _geo_latest(db).find_one_and_update(
        {"project_id": project_id, "page_id": page_id},
        {"$setOnInsert": {"created_at": now}, "$set": payload},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        doc = _geo_latest(db).find_one({"project_id": project_id, "page_id": page_id}) or {}
    doc["id"] = str(doc.pop("_id"))
    return doc


def append_geo_signals_history(*, latest_doc: dict[str, Any], db: Optional[Database] = None) -> None:
    snapshot = dict(latest_doc)
    snapshot.pop("id", None)
    snapshot.pop("_id", None)
    snapshot["snapshot_at"] = _utc_now()
    _geo_history(db).insert_one(snapshot)


def get_geo_overview(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    col = _geo_latest(db)
    nlp_col = _nlp_latest(db)
    query = _effective_geo_query(project_id)

    docs = list(
        col.find(
            query,
            {
                "geo_total_score": 1,
                "answer_first_score": 1,
                "citation_readiness_score": 1,
                "entity_coverage_score": 1,
                "freshness_score": 1,
                "structure_score": 1,
                "prompt_test.prompts_tested": 1,
                "updated_at": 1,
            },
        )
    )
    pages_analyzed = len(docs)
    if pages_analyzed == 0:
        return {
            "project_id": project_id,
            "pages_analyzed": 0,
            "averages": {
                "answer_first_score": 0.0,
                "citation_readiness_score": 0.0,
                "entity_coverage_score": 0.0,
                "freshness_score": 0.0,
                "structure_score": 0.0,
                "geo_total_score": 0.0,
            },
            "score_distribution": [],
            "intents_distribution": [],
            "prompt_test_coverage_ratio": 0.0,
            "updated_at": None,
        }

    def _avg(field: str) -> float:
        return round(sum(float(doc.get(field, 0.0)) for doc in docs) / pages_analyzed, 4)

    averages = {
        "answer_first_score": _avg("answer_first_score"),
        "citation_readiness_score": _avg("citation_readiness_score"),
        "entity_coverage_score": _avg("entity_coverage_score"),
        "freshness_score": _avg("freshness_score"),
        "structure_score": _avg("structure_score"),
        "geo_total_score": round(sum(int(doc.get("geo_total_score", 0)) for doc in docs) / pages_analyzed, 2),
    }

    ranges = [(0, 20), (20, 40), (40, 60), (60, 80), (80, 101)]
    score_distribution = []
    for low, high in ranges:
        count = sum(low <= int(doc.get("geo_total_score", 0)) < high for doc in docs)
        score_distribution.append({"range": f"{low}-{high - 1}", "count": count})

    intents_distribution = []
    geo_page_ids = [doc.get("page_id") for doc in docs if doc.get("page_id")]
    pipeline = [
        {"$match": {"project_id": project_id, "page_id": {"$in": geo_page_ids or ["__no_match__"]}}},
        {"$group": {"_id": "$intent", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ]
    for row in nlp_col.aggregate(pipeline):
        intent = str(row.get("_id") or "other")
        intents_distribution.append({"intent": intent, "count": int(row.get("count", 0))})

    prompt_tested = sum(int((doc.get("prompt_test") or {}).get("prompts_tested", 0)) > 0 for doc in docs)
    prompt_test_coverage_ratio = round(prompt_tested / pages_analyzed, 4)

    updated_at = max((doc.get("updated_at") for doc in docs if doc.get("updated_at")), default=None)

    return {
        "project_id": project_id,
        "pages_analyzed": pages_analyzed,
        "averages": averages,
        "score_distribution": score_distribution,
        "intents_distribution": intents_distribution,
        "prompt_test_coverage_ratio": prompt_test_coverage_ratio,
        "updated_at": updated_at,
    }


def list_geo_pages(
    *,
    project_id: str,
    limit: int,
    offset: int,
    sort_by: str = "geo_total_score",
    order: str = "asc",
    intent: str | None = None,
    min_score: int | None = None,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    col = _geo_latest(db)
    nlp_col = _nlp_latest(db)
    query: dict[str, Any] = _effective_geo_query(project_id)
    if min_score is not None:
        query["geo_total_score"] = {"$gte": int(min_score)}
    if intent:
        page_ids = [doc["page_id"] for doc in nlp_col.find({"project_id": project_id, "intent": intent}, {"page_id": 1})]
        query["page_id"] = {"$in": page_ids or ["__no_match__"]}

    allowed_sort = {
        "geo_total_score": "geo_total_score",
        "updated_at": "updated_at",
        "answer_first_score": "answer_first_score",
        "citation_readiness_score": "citation_readiness_score",
        "entity_coverage_score": "entity_coverage_score",
        "freshness_score": "freshness_score",
        "structure_score": "structure_score",
    }
    sort_field = allowed_sort.get(sort_by, "geo_total_score")
    direction = ASCENDING if order.lower() == "asc" else DESCENDING

    total = col.count_documents(query)
    rows = list(col.find(query).sort(sort_field, direction).skip(offset).limit(limit))
    page_ids = [row.get("page_id") for row in rows if row.get("page_id")]
    intent_map = {doc["page_id"]: doc.get("intent", "other") for doc in nlp_col.find({"project_id": project_id, "page_id": {"$in": page_ids}}, {"page_id": 1, "intent": 1})}

    items = [
        {
            "page_id": row.get("page_id"),
            "url": row.get("url", ""),
            "intent": intent_map.get(row.get("page_id"), "other"),
            "geo_total_score": int(row.get("geo_total_score", 0)),
            "answer_first_score": float(row.get("answer_first_score", 0.0)),
            "citation_readiness_score": float(row.get("citation_readiness_score", 0.0)),
            "entity_coverage_score": float(row.get("entity_coverage_score", 0.0)),
            "freshness_score": float(row.get("freshness_score", 0.0)),
            "structure_score": float(row.get("structure_score", 0.0)),
            "updated_at": row.get("updated_at"),
        }
        for row in rows
    ]

    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_geo_page_detail(*, project_id: str, page_id: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    validate_object_id(project_id, "project_id")
    validate_object_id(page_id, "page_id")
    query = _effective_geo_query(project_id)
    query["page_id"] = page_id
    geo_doc = _geo_latest(db).find_one(query)
    if geo_doc is None:
        return None
    nlp_doc = _nlp_latest(db).find_one({"project_id": project_id, "page_id": page_id}) or {}

    return {
        "page_id": page_id,
        "project_id": project_id,
        "url": geo_doc.get("url", ""),
        "intent": nlp_doc.get("intent", "other"),
        "geo_total_score": int(geo_doc.get("geo_total_score", 0)),
        "answer_first_score": float(geo_doc.get("answer_first_score", 0.0)),
        "citation_readiness_score": float(geo_doc.get("citation_readiness_score", 0.0)),
        "entity_coverage_score": float(geo_doc.get("entity_coverage_score", 0.0)),
        "freshness_score": float(geo_doc.get("freshness_score", 0.0)),
        "structure_score": float(geo_doc.get("structure_score", 0.0)),
        "prompt_test": geo_doc.get("prompt_test") or {},
        "nlp_signals": {
            "entities": nlp_doc.get("entities", []),
            "entity_type_counts": nlp_doc.get("entity_type_counts", {}),
            "topics": nlp_doc.get("topics", []),
            "intent": nlp_doc.get("intent", "other"),
            "word_count": int(nlp_doc.get("word_count", 0)),
            "sentence_count": int(nlp_doc.get("sentence_count", 0)),
            "avg_sentence_length": float(nlp_doc.get("avg_sentence_length", 0.0)),
            "language": nlp_doc.get("language", "unknown"),
            "embedding_model": nlp_doc.get("embedding_model"),
        },
        "updated_at": geo_doc.get("updated_at"),
    }


def list_geo_opportunities(
    *,
    project_id: str,
    limit: int,
    offset: int,
    db: Optional[Database] = None,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    geo_docs = list(
        _geo_latest(db).find(_effective_geo_query(project_id)).sort("geo_total_score", ASCENDING).limit(500)
    )
    if not geo_docs:
        return {"items": [], "total": 0, "limit": limit, "offset": offset}

    page_ids = [doc.get("page_id") for doc in geo_docs if doc.get("page_id")]
    audits_map = {
        doc.get("page_id"): int(round(float(doc.get("score", 0))))
        for doc in _db(db)["page_audits"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "score": 1},
        )
    }
    gsc_map = {
        doc.get("page_id"): int(float(doc.get("impressions") or 0))
        for doc in _db(db)["gsc_metrics_latest"].find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "impressions": 1},
        )
    }
    intent_map = {
        doc.get("page_id"): str(doc.get("intent") or "other")
        for doc in _nlp_latest(db).find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "intent": 1},
        )
    }

    candidates = []
    for geo_doc in geo_docs:
        page_id = geo_doc.get("page_id")
        geo_total = int(geo_doc.get("geo_total_score", 0))
        seo_score = int(audits_map.get(page_id, 0))
        impressions = int(gsc_map.get(page_id, 0))

        if seo_score < 60:
            continue
        opportunity_score = (100 - geo_total) + min(impressions / 1000.0, 20.0) + max(0, seo_score - 60) / 4.0
        if geo_total < 40:
            focus = "Improve answer-first structure and supporting evidence."
        elif geo_total < 60:
            focus = "Improve citations and entity/topic coverage."
        else:
            focus = "Improve freshness and structured formatting."

        candidates.append(
            {
                "page_id": page_id,
                "url": geo_doc.get("url", ""),
                "intent": intent_map.get(page_id, "other"),
                "geo_total_score": geo_total,
                "seo_score": seo_score,
                "impressions": impressions,
                "opportunity_score": round(opportunity_score, 2),
                "recommended_focus": focus,
            }
        )

    candidates.sort(key=lambda item: item["opportunity_score"], reverse=True)
    total = len(candidates)
    items = candidates[offset : offset + limit]
    return {"items": items, "total": total, "limit": limit, "offset": offset}
