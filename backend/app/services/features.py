# backend/app/services/features.py
from __future__ import annotations

import hashlib
from typing import Any, Optional
from urllib.parse import urldefrag, urlparse, urlunparse

from pymongo.errors import ConfigurationError, OperationFailure, PyMongoError
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo import DESCENDING

from app.models.page_features import PageFeatures, utc_now
from app.services.mongo import get_client, get_db
from app.services.env import is_prod_env
from app.services.fact_bank import build_fact_bank
from app.services.snapshot_quality import evaluate_snapshot_quality
from app.services.utils import get_logger, stable_json, validate_object_id, with_id


LATEST_COLLECTION = "page_features"
HISTORY_COLLECTION = "page_features_history"

logger = get_logger(__name__)


def _latest_collection(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[LATEST_COLLECTION]


def _history_collection(db: Optional[Database] = None) -> Collection:
    database = db if db is not None else get_db()
    return database[HISTORY_COLLECTION]

def _fill_defaults(doc: dict) -> dict:
    # must-have defaults
    doc.setdefault("html_lang", None)
    doc.setdefault("charset", None)
    doc.setdefault("viewport", None)
    doc.setdefault("og_tags_count", 0)
    doc.setdefault("twitter_tags_count", 0)
    doc.setdefault("og_image", None)
    doc.setdefault("twitter_image", None)
    doc.setdefault("primary_image_url", None)

    # flags defaults
    doc.setdefault("title_missing", doc.get("title") is None)
    doc.setdefault("meta_description_missing", doc.get("meta_description") is None)
    doc.setdefault("multiple_h1", (doc.get("h1_count") or 0) > 1)

    # keep errors/jsonld consistent
    doc.setdefault("jsonld_types", [])
    doc.setdefault("jsonld_contexts", [])
    doc.setdefault("jsonld_items_count", 0)
    doc.setdefault("link_image_alt_gaps", [])
    doc.setdefault("internal_inlinks", int(doc.get("inlinks_count") or 0))
    doc.setdefault("internal_outlinks", int(doc.get("outlinks_count") or 0))
    doc.setdefault("inlinks_count", int(doc.get("internal_inlinks") or 0))
    doc.setdefault("outlinks_count", int(doc.get("internal_outlinks") or 0))
    doc.setdefault("internal_link_source_candidates", [])
    doc.setdefault("internal_link_target_candidates", [])
    doc.setdefault("snapshot_quality", evaluate_snapshot_quality(doc))
    snapshot_quality = doc.get("snapshot_quality") if isinstance(doc.get("snapshot_quality"), dict) else {}
    doc.setdefault("fetch_backend", snapshot_quality.get("fetch_backend"))
    doc.setdefault("render_required", bool(snapshot_quality.get("render_required")))
    doc.setdefault("thin_html", bool(snapshot_quality.get("thin_html")))
    doc.setdefault("gibberish_score", float(snapshot_quality.get("gibberish_score") or 0.0))
    doc.setdefault("core_signal_count", int(snapshot_quality.get("core_signal_count") or 0))
    doc.setdefault("html_sha256", snapshot_quality.get("html_sha256"))
    doc.setdefault("error_snapshot", bool(snapshot_quality.get("error_snapshot")))
    doc.setdefault("page_type", None)
    doc.setdefault("page_type_source", None)
    doc.setdefault("page_type_confirmed", False)
    doc.setdefault("page_type_confidence", 0.0)
    doc["fact_bank"] = build_fact_bank(doc)
    doc.setdefault("errors", [])
    doc.setdefault("parser_version", "1.4")

    return doc


def _compute_features_fingerprint(*, url: str, extracted: dict) -> str:
    raw = stable_json({"url": url, "extracted": extracted}).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _iso(dt) -> str:
    try:
        return dt.isoformat()
    except Exception:
        return str(dt)


def _normalize_link_graph_url(url: str | None) -> str:
    try:
        cleaned, _fragment = urldefrag(str(url or "").strip())
        parsed = urlparse(cleaned)
    except Exception:
        return str(url or "").strip()
    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            parsed.query,
            "",
        )
    )


def update_internal_link_graph(
    *,
    project_id: str,
    pages: list[dict[str, Any]],
    db: Optional[Database] = None,
) -> dict[str, int]:
    """
    Persist crawl-level internal-link graph features after a job finishes.

    The crawler records links it already extracted for discovery; this pass only
    aggregates those observations for pages that were actually fetched in the
    same project, so it avoids guessing about uncrawled URLs.
    """
    validate_object_id(project_id, "project_id")
    if not pages:
        return {"pages": 0, "edges": 0}

    by_url: dict[str, dict[str, Any]] = {}
    for page in pages:
        page_id = str(page.get("page_id") or "").strip()
        url = _normalize_link_graph_url(str(page.get("url") or ""))
        if not page_id or not url:
            continue
        by_url[url] = {
            "page_id": page_id,
            "url": str(page.get("url") or ""),
            "outgoing_urls": {
                _normalize_link_graph_url(str(item or ""))
                for item in list(page.get("outgoing_urls") or [])
                if str(item or "").strip()
            },
        }

    if not by_url:
        return {"pages": 0, "edges": 0}

    known_urls = set(by_url)
    inlinks: dict[str, list[dict[str, str]]] = {url: [] for url in known_urls}
    outlinks: dict[str, list[dict[str, str]]] = {url: [] for url in known_urls}
    edge_count = 0
    for source_url, page in by_url.items():
        for target_url in sorted(page["outgoing_urls"] & known_urls):
            if target_url == source_url:
                continue
            source = {"page_id": page["page_id"], "url": page["url"]}
            target_page = by_url[target_url]
            target = {"page_id": target_page["page_id"], "url": target_page["url"]}
            inlinks[target_url].append(source)
            outlinks[source_url].append(target)
            edge_count += 1

    col = _latest_collection(db)
    updated_at = utc_now()
    for url, page in by_url.items():
        source_candidates = sorted(inlinks[url], key=lambda item: item["url"])[:20]
        target_candidates = sorted(outlinks[url], key=lambda item: item["url"])[:20]
        col.update_one(
            {"project_id": project_id, "page_id": page["page_id"]},
            {
                "$set": {
                    "internal_inlinks": len(inlinks[url]),
                    "internal_outlinks": len(outlinks[url]),
                    "inlinks_count": len(inlinks[url]),
                    "outlinks_count": len(outlinks[url]),
                    "internal_link_source_candidates": source_candidates,
                    "internal_link_target_candidates": target_candidates,
                    "internal_link_graph_updated_at": updated_at,
                    "updated_at": updated_at,
                }
            },
        )
    return {"pages": len(by_url), "edges": edge_count}



def upsert_features(
    *,
    page_id: str,
    url: str,
    project_id: str,
    extracted: dict,
    db: Optional[Database] = None,
) -> str:
    """
    Store (or replace) features for a page_id in LATEST collection (1 doc per page_id),
    and ALSO append to HISTORY collection (one doc per extraction).
    Returns extracted_at ISO string for traceability.
    """
    validate_object_id(page_id, "page_id")
    validate_object_id(project_id, "project_id")

    latest_col = _latest_collection(db)
    history_col = _history_collection(db)

    fingerprint = _compute_features_fingerprint(url=url, extracted=extracted)

    # Idempotence: if the extracted payload didn't change, skip writes (and history duplication).
    existing = latest_col.find_one({"page_id": page_id}, {"fingerprint": 1, "extracted_at": 1})
    if existing and existing.get("fingerprint") == fingerprint and existing.get("extracted_at") is not None:
        return _iso(existing["extracted_at"])

    extracted_at = utc_now()

    # Build doc using the dataclass (keeps your previous behavior)
    doc = PageFeatures(
        page_id=page_id,
        url=url,
        project_id=project_id,
        extracted_at=extracted_at,
        **extracted,
    ).to_mongo()

    # Standardize timestamps (latest)
    doc["updated_at"] = extracted_at
    doc["fingerprint"] = fingerprint
    doc = _fill_defaults(doc)

    # History snapshot: append-only (created_at = snapshot time).
    history_doc = dict(doc)
    history_doc["created_at"] = extracted_at
    history_doc.pop("updated_at", None)

    # Atomic latest + history (transaction when supported / configured)
    client = get_client()
    try:
        with client.start_session() as session:
            for attempt in range(3):
                try:
                    with session.start_transaction():
                        latest_col.update_one(
                            {"page_id": page_id},
                            [
                                {"$set": doc},
                                {"$set": {"created_at": {"$ifNull": ["$created_at", extracted_at]}}},
                            ],
                            upsert=True,
                            session=session,
                        )
                        history_col.insert_one(history_doc, session=session)
                    break
                except PyMongoError as te:
                    has_label = getattr(te, "has_error_label", None)
                    retriable = bool(
                        has_label
                        and (te.has_error_label("TransientTransactionError") or te.has_error_label("UnknownTransactionCommitResult"))
                    )
                    if attempt < 2 and retriable:
                        continue
                    raise
    except (ConfigurationError, OperationFailure, PyMongoError) as e:
        if is_prod_env():
            raise
        logger.warning("Mongo transactions unavailable; falling back to non-atomic writes: %s", e)
        latest_col.update_one(
            {"page_id": page_id},
            [
                {"$set": doc},
                {"$set": {"created_at": {"$ifNull": ["$created_at", extracted_at]}}},
            ],
            upsert=True,
        )
        history_col.insert_one(history_doc)

    return extracted_at.isoformat()


def get_features_by_page_id(
    page_id: str,
    *,
    project_id: str | None = None,
    db: Optional[Database] = None,
) -> dict | None:
    validate_object_id(page_id, "page_id")
    if not project_id:
        if is_prod_env():
            raise ValueError("project_id is required in production for get_features_by_page_id()")
    else:
        validate_object_id(project_id, "project_id")

    col = _latest_collection(db)

    doc = None
    if project_id:
        doc = col.find_one({"page_id": page_id, "project_id": project_id})
    if doc is None and not is_prod_env():
        # Backward-compatible fallback while older data is backfilled.
        # Only accept legacy docs that do NOT have project_id to avoid cross-tenant leaks.
        doc = col.find_one({"page_id": page_id, "project_id": {"$exists": False}})
        if doc is None:
            doc = col.find_one({"page_id": page_id, "project_id": None})
    if doc is None:
        return None
    normalized = with_id(doc)
    if normalized is None:
        return None
    normalized = _fill_defaults(normalized)
    return normalized


def list_features(
    project_id: str,
    limit: int = 20,
    offset: int = 0,
    db: Optional[Database] = None,
) -> list[dict]:
    validate_object_id(project_id, "project_id")

    col = _latest_collection(db)
    cursor = (
        col.find({"project_id": project_id})
        .sort("extracted_at", DESCENDING)
        .skip(offset)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        normalized = with_id(doc)
        if normalized is None:
            continue
        normalized = _fill_defaults(normalized)
        items.append(normalized)
    return items


def list_features_history(page_id: str, limit: int = 20, db: Optional[Database] = None) -> list[dict]:
    """
    Return last N feature snapshots for the given page_id, sorted by extracted_at desc.
    """
    validate_object_id(page_id, "page_id")

    col = _history_collection(db)
    cursor = (
        col.find({"page_id": page_id})
        .sort("extracted_at", DESCENDING)
        .limit(limit)
    )
    items: list[dict] = []
    for doc in cursor:
        normalized = with_id(doc)
        if normalized is None:
            continue
        normalized = _fill_defaults(normalized)
        items.append(normalized)
    return items

