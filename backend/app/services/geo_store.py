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


def _actions(db: Optional[Database] = None):
    return _db(db)["actions"]


def _effective_geo_query(project_id: str) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "prompt_test.skip_reason": {"$ne": "QUICK_SCAN"},
    }


_BLOCKER_LABELS = {
    "answer_first_score": "Direct answer quality",
    "citation_readiness_score": "AI citation potential",
    "entity_coverage_score": "Topical authority",
    "freshness_score": "Content freshness",
    "structure_score": "Content clarity",
}


def _score_pairs(doc: dict[str, Any]) -> list[tuple[str, float]]:
    return [
        ("answer_first_score", float(doc.get("answer_first_score", 0.0))),
        ("citation_readiness_score", float(doc.get("citation_readiness_score", 0.0))),
        ("entity_coverage_score", float(doc.get("entity_coverage_score", 0.0))),
        ("freshness_score", float(doc.get("freshness_score", 0.0))),
        ("structure_score", float(doc.get("structure_score", 0.0))),
    ]


def _top_blockers(doc: dict[str, Any], *, limit: int = 2) -> list[str]:
    ranked = sorted(_score_pairs(doc), key=lambda item: item[1])
    return [_BLOCKER_LABELS[key] for key, _ in ranked[:limit]]


def _main_blocker(doc: dict[str, Any]) -> str | None:
    blockers = _top_blockers(doc, limit=1)
    return blockers[0] if blockers else None


def _recommended_focus(doc: dict[str, Any]) -> str:
    weakest_key, weakest_score = min(_score_pairs(doc), key=lambda item: item[1])
    if weakest_key == "answer_first_score":
        return (
            f"Lead with a concise answer block near the top of the page. "
            f"Direct answer quality is currently weak ({int(round(weakest_score * 100))}/100)."
        )
    if weakest_key == "citation_readiness_score":
        return (
            f"Add source-backed claims and trusted references. "
            f"AI citation potential is currently weak ({int(round(weakest_score * 100))}/100)."
        )
    if weakest_key == "entity_coverage_score":
        return (
            f"Expand coverage of the core entities and related concepts this page should own. "
            f"Topical authority is currently limited ({int(round(weakest_score * 100))}/100)."
        )
    if weakest_key == "freshness_score":
        return (
            f"Refresh outdated sections and reinforce recency signals. "
            f"Content freshness is currently weak ({int(round(weakest_score * 100))}/100)."
        )
    return (
        f"Improve headings, formatting, and scannability to make the page easier for AI systems to extract. "
        f"Content clarity is currently limited ({int(round(weakest_score * 100))}/100)."
    )


def _quick_win_reason(*, geo_total: int, seo_score: int, impressions: int, doc: dict[str, Any]) -> str:
    blocker = _main_blocker(doc) or "AI visibility"
    impressions_text = f"{impressions:,} impressions" if impressions > 0 else "existing search demand"
    return (
        f"Strong SEO foundations ({seo_score}/100) but weak AI visibility ({geo_total}/100). "
        f"The main drag is {blocker.lower()}, so this page can improve quickly without rebuilding it from scratch. "
        f"It also already shows {impressions_text}."
    )


def _is_quick_win_candidate(*, seo_score: int) -> bool:
    return seo_score >= 60


def _load_geo_actions_by_page_ids(
    *,
    project_id: str,
    page_ids: list[str],
    db: Optional[Database] = None,
) -> dict[str, list[dict[str, Any]]]:
    if not page_ids:
        return {}

    rows = list(
        _actions(db).find(
            {
                "project_id": project_id,
                "page_id": {"$in": page_ids},
                "source": "geo_analyzer",
            },
            {
                "_id": 1,
                "page_id": 1,
                "type": 1,
                "status": 1,
                "rationale": 1,
                "payload.current": 1,
                "payload.proposed": 1,
                "source_rule.score_key": 1,
                "geo_score_context.score_value": 1,
                "updated_at": 1,
            },
        ).sort("updated_at", DESCENDING)
    )

    by_page: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        page_id = str(row.get("page_id") or "")
        if not page_id:
            continue
        by_page.setdefault(page_id, []).append(
            {
                "id": str(row.get("_id")),
                "type": str(row.get("type") or ""),
                "status": str(row.get("status") or "PROPOSED"),
                "rationale": str(row.get("rationale") or ""),
                "current": ((row.get("payload") or {}).get("current") if isinstance(row.get("payload"), dict) else None),
                "proposed": ((row.get("payload") or {}).get("proposed") if isinstance(row.get("payload"), dict) else None),
                "score_key": (((row.get("source_rule") or {}).get("score_key")) if isinstance(row.get("source_rule"), dict) else None),
                "score_value": (((row.get("geo_score_context") or {}).get("score_value")) if isinstance(row.get("geo_score_context"), dict) else None),
            }
        )
    return by_page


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
    geo_actions_map = _load_geo_actions_by_page_ids(project_id=project_id, page_ids=page_ids, db=db)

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
            "seo_score": audits_map.get(row.get("page_id")),
            "impressions": gsc_map.get(row.get("page_id"), 0),
            "main_blocker": _main_blocker(row),
            "top_blockers": _top_blockers(row),
            "recommended_focus": _recommended_focus(row),
            "geo_actions_count": len(geo_actions_map.get(str(row.get("page_id")), [])),
            "geo_action_types": [item.get("type", "") for item in geo_actions_map.get(str(row.get("page_id")), [])[:3]],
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
    audit_doc = _db(db)["page_audits"].find_one({"project_id": project_id, "page_id": page_id}, {"score": 1}) or {}
    gsc_doc = _db(db)["gsc_metrics_latest"].find_one({"project_id": project_id, "page_id": page_id}, {"impressions": 1}) or {}
    geo_actions = _load_geo_actions_by_page_ids(project_id=project_id, page_ids=[page_id], db=db).get(page_id, [])
    geo_total = int(geo_doc.get("geo_total_score", 0))
    seo_score = int(round(float(audit_doc.get("score", 0)))) if audit_doc else 0
    impressions = int(float(gsc_doc.get("impressions") or 0))

    return {
        "page_id": page_id,
        "project_id": project_id,
        "url": geo_doc.get("url", ""),
        "intent": nlp_doc.get("intent", "other"),
        "geo_total_score": geo_total,
        "answer_first_score": float(geo_doc.get("answer_first_score", 0.0)),
        "citation_readiness_score": float(geo_doc.get("citation_readiness_score", 0.0)),
        "entity_coverage_score": float(geo_doc.get("entity_coverage_score", 0.0)),
        "freshness_score": float(geo_doc.get("freshness_score", 0.0)),
        "structure_score": float(geo_doc.get("structure_score", 0.0)),
        "seo_score": seo_score,
        "impressions": impressions,
        "main_blocker": _main_blocker(geo_doc),
        "top_blockers": _top_blockers(geo_doc, limit=3),
        "recommended_focus": _recommended_focus(geo_doc),
        "quick_win_reason": (
            _quick_win_reason(
                geo_total=geo_total,
                seo_score=seo_score,
                impressions=impressions,
                doc=geo_doc,
            )
            if _is_quick_win_candidate(seo_score=seo_score)
            else None
        ),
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
        "geo_actions_count": len(geo_actions),
        "geo_action_types": [item.get("type", "") for item in geo_actions[:4]],
        "geo_actions": geo_actions[:5],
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
    geo_actions_map = _load_geo_actions_by_page_ids(project_id=project_id, page_ids=page_ids, db=db)

    candidates = []
    for geo_doc in geo_docs:
        page_id = geo_doc.get("page_id")
        geo_total = int(geo_doc.get("geo_total_score", 0))
        seo_score = int(audits_map.get(page_id, 0))
        impressions = int(gsc_map.get(page_id, 0))

        if seo_score < 60:
            continue
        opportunity_score = (100 - geo_total) + min(impressions / 1000.0, 20.0) + max(0, seo_score - 60) / 4.0
        focus = _recommended_focus(geo_doc)
        actions = geo_actions_map.get(str(page_id), [])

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
                "main_blocker": _main_blocker(geo_doc),
                "top_blockers": _top_blockers(geo_doc),
                "geo_actions_count": len(actions),
                "geo_action_types": [item.get("type", "") for item in actions[:3]],
                "quick_win_reason": _quick_win_reason(
                    geo_total=geo_total,
                    seo_score=seo_score,
                    impressions=impressions,
                    doc=geo_doc,
                ),
            }
        )

    candidates.sort(key=lambda item: item["opportunity_score"], reverse=True)
    total = len(candidates)
    items = candidates[offset : offset + limit]
    return {"items": items, "total": total, "limit": limit, "offset": offset}
