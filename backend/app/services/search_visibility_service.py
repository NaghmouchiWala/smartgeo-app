from __future__ import annotations

import os
import re
import threading
from datetime import timedelta
from typing import Any, Optional
from urllib.parse import urlparse

from pymongo import ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from app.services.google_connections import get_google_connection, get_google_status
from app.services.mongo import get_db
from app.services.serper_client import SerperClient, get_serper_api_key, is_serper_enabled
from app.services.utils import get_logger, normalize_url, parse_datetime_optional, utc_now, validate_object_id, with_id


logger = get_logger(__name__)

_GENERATION_TIMEOUT_MINUTES = max(1, int(os.getenv("SERPER_GENERATING_TIMEOUT_MINUTES", "15")))
_SNAPSHOT_TTL_HOURS = max(1, int(os.getenv("SERPER_SNAPSHOT_TTL_HOURS", "168")))
_REFRESH_MIN_HOURS = max(1, int(os.getenv("SERPER_REFRESH_MIN_HOURS", "24")))
_MAX_QUERIES_PER_PROJECT = max(1, int(os.getenv("SERPER_MAX_QUERIES_PER_PROJECT", "150")))
_MONTHLY_SOFT_LIMIT = max(1, int(os.getenv("SERPER_MONTHLY_SOFT_LIMIT", "2500")))
_MAX_QUERY_WORDS = max(3, int(os.getenv("SERPER_MAX_QUERY_WORDS", "7")))
_MAX_TOP_HITS = 3
_MAX_RANKING_DOMAINS = 5
_MAX_SAMPLE_QUERIES_PER_DOMAIN = 3
_MIN_DOMAIN_QUERY_APPEARANCES = 2
_GENERIC_QUERY_REJECT = {
    "home",
    "homepage",
    "accueil",
    "index",
    "welcome",
    "landing",
}
_TITLE_SEPARATOR_RE = re.compile(r"(?:\s*\|\s*|\s*:\s*|\s*[\u2013\u2014]\s*|\s-\s)")
_RANKING_DOMAIN_DENYLIST = {
    "amazon.com",
    "ebay.com",
    "etsy.com",
    "aliexpress.com",
    "youtube.com",
    "pinterest.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "linkedin.com",
    "wikipedia.org",
    "reddit.com",
    "google.com",
}


def _db(db: Optional[Database] = None) -> Database:
    return db if db is not None else get_db()


def _projects_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["projects"]


def _pages_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["pages"]


def _features_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["page_features"]


def _gsc_latest_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["gsc_metrics_latest"]


def _snapshots_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["search_visibility_snapshots"]


def _usage_col(db: Optional[Database] = None) -> Collection:
    return _db(db)["serper_usage"]


def _is_demo_search_visibility(project_id: str, *, db: Optional[Database] = None) -> bool:
    try:
        connection = get_google_connection(project_id, db=db)
    except Exception:  # noqa: BLE001
        return False
    return bool((connection or {}).get("demo_mode"))


def _demo_search_visibility_payload() -> dict[str, Any]:
    data_as_of = utc_now().date().isoformat()
    return {
        "enabled": True,
        "status": "ready",
        "provider": "serper",
        "data_as_of": data_as_of,
        "updated_at": utc_now(),
        "refresh_available_at": utc_now(),
        "can_refresh": True,
        "summary": {
            "pages_in_top_20": 4,
            "pages_in_top_3": 1,
            "best_position": 2,
            "best_query": "Amazonn washable rugs for living room",
            "best_url": "https://www.amazonn-demo.com/collections/washable-rugs",
            "queries_checked": 12,
            "pages_analyzed": 10,
        },
        "top_hits": [
            {
                "page_id": "demo-page-washable-rugs",
                "url": "https://www.amazonn-demo.com/collections/washable-rugs",
                "query": "Amazonn washable rugs for living room",
                "position": 2,
            },
            {
                "page_id": "demo-page-storage-solutions",
                "url": "https://www.amazonn-demo.com/collections/storage-solutions",
                "query": "Amazonn storage solutions for small homes",
                "position": 7,
            },
            {
                "page_id": "demo-page-living-room",
                "url": "https://www.amazonn-demo.com/blog/living-room-rugs-daily-life",
                "query": "Amazonn living room rugs built for daily life",
                "position": 11,
            },
        ],
        "ranking_domains": [
            {
                "domain": "architecturaldigest.com",
                "appearances": 5,
                "total_queries": 12,
                "avg_position": 6.4,
                "sample_queries": [
                    "Amazonn modern living essentials",
                    "Amazonn living room rugs built for daily life",
                    "Amazonn storage solutions for small homes",
                ],
            },
            {
                "domain": "ruggable.com",
                "appearances": 3,
                "total_queries": 12,
                "avg_position": 3.0,
                "sample_queries": [
                    "Amazonn living room rugs built for daily life",
                    "Amazonn living room rugs",
                    "Amazonn washable rug guide",
                ],
            },
            {
                "domain": "thespruce.com",
                "appearances": 3,
                "total_queries": 12,
                "avg_position": 3.7,
                "sample_queries": [
                    "Amazonn modern living essentials",
                    "Amazonn living room rugs built for daily life",
                    "Amazonn spring 2026 color trends",
                ],
            },
            {
                "domain": "apartmenttherapy.com",
                "appearances": 2,
                "total_queries": 12,
                "avg_position": 1.0,
                "sample_queries": [
                    "Amazonn modern living essentials",
                    "Amazonn 12 small-space storage ideas",
                ],
            },
            {
                "domain": "ikea.com",
                "appearances": 2,
                "total_queries": 12,
                "avg_position": 3.0,
                "sample_queries": [
                    "Amazonn storage solutions for small homes",
                    "Amazonn 12 small-space storage ideas",
                ],
            },
        ],
        "serp_features": {
            "total_queries": 12,
            "featured_snippet_queries": 4,
            "people_also_ask_queries": 7,
            "related_searches_queries": 9,
        },
        "error": None,
    }


def _normalize_host(url: str) -> str:
    try:
        normalized = normalize_url(url)
        host = (urlparse(normalized).hostname or "").lower().strip(".")
    except Exception:
        host = (urlparse(url).hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _normalize_match_url(url: str) -> str:
    normalized = normalize_url(url)
    parsed = urlparse(normalized)
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path or ""
    if path.endswith("/") and path != "/":
        path = path[:-1]
    return f"{host}{path}"


def _clean_query_text(raw: str | None) -> str | None:
    if not isinstance(raw, str):
        return None
    text = " ".join(raw.strip().split())
    if not text:
        return None
    text = _TITLE_SEPARATOR_RE.split(text)[0].strip()
    if not text:
        return None
    words = text.split()
    if len(words) > _MAX_QUERY_WORDS:
        text = " ".join(words[:_MAX_QUERY_WORDS]).strip()
    normalized = re.sub(r"\s+", " ", text).strip(" -|:").strip()
    normalized_lower = normalized.lower()
    if normalized_lower in _GENERIC_QUERY_REJECT:
        return None
    if len(normalized_lower) < 6:
        return None
    if len(normalized_lower.split()) < 2:
        return None
    return normalized


def _extract_queries_for_page(*, title: str | None, h1: str | None) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for raw in (h1, title):
        cleaned = _clean_query_text(raw)
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        candidates.append(cleaned)
        if len(candidates) >= 2:
            break
    return candidates


def _page_priority(url: str, *, impressions: int) -> tuple[int, int]:
    parsed = urlparse(url)
    path = (parsed.path or "/").strip("/").lower()
    if not path:
        bucket = 0
    elif path.startswith(("collections/", "category/", "categories/")):
        bucket = 1
    elif path.startswith(("guides/", "blog/", "support/", "faq")):
        bucket = 2
    elif path.startswith(("products/", "product/")):
        bucket = 3
    else:
        bucket = 4
    return (bucket, -max(0, impressions))


def _select_page_candidates(*, project_id: str, db: Optional[Database] = None) -> list[dict[str, Any]]:
    page_docs = list(_pages_col(db).find({"project_id": project_id}, {"url": 1, "updated_at": 1, "created_at": 1}))
    if not page_docs:
        return []

    page_ids = [str(doc["_id"]) for doc in page_docs]
    features_map = {
        str(doc.get("page_id")): doc
        for doc in _features_col(db).find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "title": 1, "h1": 1},
        )
    }
    gsc_map = {
        str(doc.get("page_id")): int(float(doc.get("impressions") or 0))
        for doc in _gsc_latest_col(db).find(
            {"project_id": project_id, "page_id": {"$in": page_ids}},
            {"page_id": 1, "impressions": 1},
        )
    }

    candidates: list[dict[str, Any]] = []
    for page_doc in page_docs:
        page_id = str(page_doc["_id"])
        features = features_map.get(page_id, {})
        queries = _extract_queries_for_page(title=features.get("title"), h1=features.get("h1"))
        if not queries:
            continue
        url = str(page_doc.get("url") or "")
        impressions = int(gsc_map.get(page_id, 0))
        candidates.append(
            {
                "page_id": page_id,
                "url": url,
                "queries": queries,
                "impressions": impressions,
                "priority": _page_priority(url, impressions=impressions),
            }
        )

    candidates.sort(key=lambda item: item["priority"])
    return candidates


def _record_usage(*, project_id: str, count: int, db: Optional[Database] = None) -> None:
    if count <= 0:
        return
    now = utc_now()
    month_key = now.strftime("%Y-%m")
    _usage_col(db).find_one_and_update(
        {"project_id": project_id, "provider": "serper", "month": month_key},
        {
            "$inc": {"queries_count": int(count)},
            "$set": {"updated_at": now},
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    monthly_total = 0
    for row in _usage_col(db).aggregate(
        [
            {"$match": {"provider": "serper", "month": month_key}},
            {"$group": {"_id": None, "queries_count": {"$sum": "$queries_count"}}},
        ]
    ):
        monthly_total = int(row.get("queries_count") or 0)
    if monthly_total >= int(_MONTHLY_SOFT_LIMIT * 0.8):
        logger.warning("Serper usage reached %s/%s queries for month %s", monthly_total, _MONTHLY_SOFT_LIMIT, month_key)


def _project_base_host(project_id: str, *, db: Optional[Database] = None) -> str:
    doc = _projects_col(db).find_one({"_id": validate_object_id(project_id, "project_id")}, {"base_url": 1})
    return _normalize_host(str((doc or {}).get("base_url") or ""))


def _match_result_for_page(*, page_url: str, results: list[dict[str, Any]], project_host: str) -> tuple[int | None, str | None]:
    target = _normalize_match_url(page_url)
    target_host = _normalize_host(page_url)
    for result in results:
        candidate_url = str(result.get("link") or result.get("url") or "").strip()
        if not candidate_url:
            continue
        candidate_normalized = _normalize_match_url(candidate_url)
        if candidate_normalized == target:
            position = int(result.get("position") or 0) or None
            return position, candidate_url
    for result in results:
        candidate_url = str(result.get("link") or result.get("url") or "").strip()
        if not candidate_url:
            continue
        candidate_host = _normalize_host(candidate_url)
        if candidate_host and candidate_host == target_host == project_host:
            position = int(result.get("position") or 0) or None
            return position, candidate_url
    return None, None


def _is_excluded_ranking_domain(host: str, *, project_host: str) -> bool:
    normalized = host.strip().lower().strip(".")
    if not normalized:
        return True
    if normalized == project_host or normalized.endswith(f".{project_host}"):
        return True
    for blocked in _RANKING_DOMAIN_DENYLIST:
        if normalized == blocked or normalized.endswith(f".{blocked}"):
            return True
    return False


def _extract_ranking_domains_for_query(*, results: list[dict[str, Any]], project_host: str) -> dict[str, int]:
    domain_positions: dict[str, int] = {}
    for result in results:
        candidate_url = str(result.get("link") or result.get("url") or "").strip()
        if not candidate_url:
            continue
        host = _normalize_host(candidate_url)
        if _is_excluded_ranking_domain(host, project_host=project_host):
            continue
        position = int(result.get("position") or 0) or None
        if position is None:
            continue
        current = domain_positions.get(host)
        if current is None or position < current:
            domain_positions[host] = position
    return domain_positions


def _extract_serp_feature_flags(result: dict[str, Any]) -> dict[str, bool]:
    people_also_ask = result.get("peopleAlsoAsk") or result.get("people_also_ask")
    related_searches = result.get("relatedSearches") or result.get("related_searches")
    return {
        "featured_snippet": bool(result.get("answerBox") or result.get("answer_box")),
        "people_also_ask": isinstance(people_also_ask, list) and len(people_also_ask) > 0,
        "related_searches": isinstance(related_searches, list) and len(related_searches) > 0,
    }


def _build_ranking_domains(*, query_rankings: list[dict[str, Any]], total_queries: int) -> list[dict[str, Any]]:
    aggregated: dict[str, dict[str, Any]] = {}
    for query_ranking in query_rankings:
        query = str(query_ranking.get("query") or "").strip()
        domains = query_ranking.get("domains") or {}
        if not query or not isinstance(domains, dict):
            continue
        for domain, position in domains.items():
            if not isinstance(position, int):
                continue
            entry = aggregated.setdefault(domain, {"positions": [], "queries": []})
            entry["positions"].append(position)
            if query not in entry["queries"]:
                entry["queries"].append(query)

    ranking_domains: list[dict[str, Any]] = []
    for domain, payload in aggregated.items():
        query_count = len(payload["queries"])
        if query_count < _MIN_DOMAIN_QUERY_APPEARANCES:
            continue
        avg_position = round(sum(payload["positions"]) / max(1, len(payload["positions"])), 1)
        ranking_domains.append(
            {
                "domain": domain,
                "appearances": query_count,
                "total_queries": total_queries,
                "avg_position": avg_position,
                "sample_queries": payload["queries"][:_MAX_SAMPLE_QUERIES_PER_DOMAIN],
            }
        )

    ranking_domains.sort(key=lambda item: (-int(item["appearances"]), float(item["avg_position"]), str(item["domain"])))
    return ranking_domains[:_MAX_RANKING_DOMAINS]


def _build_serp_features(*, flags: list[dict[str, bool]], total_queries: int) -> dict[str, Any]:
    featured_snippet_queries = sum(1 for item in flags if item.get("featured_snippet"))
    people_also_ask_queries = sum(1 for item in flags if item.get("people_also_ask"))
    related_searches_queries = sum(1 for item in flags if item.get("related_searches"))
    return {
        "total_queries": total_queries,
        "featured_snippet_queries": featured_snippet_queries,
        "people_also_ask_queries": people_also_ask_queries,
        "related_searches_queries": related_searches_queries,
    }


def _build_snapshot_query_result(*, page: dict[str, Any], query: str, results: list[dict[str, Any]], project_host: str) -> dict[str, Any]:
    position, matched_url = _match_result_for_page(page_url=page["url"], results=results, project_host=project_host)
    return {
        "page_id": page["page_id"],
        "url": page["url"],
        "query": query,
        "matched": position is not None,
        "position": position,
        "matched_result_url": matched_url,
        "searched_at": utc_now(),
    }


def _build_summary(*, items: list[dict[str, Any]]) -> dict[str, Any]:
    found_items = [item for item in items if item.get("matched") and isinstance(item.get("position"), int)]
    pages_in_top_20 = len({item["page_id"] for item in found_items if int(item["position"]) <= 20})
    pages_in_top_3 = len({item["page_id"] for item in found_items if int(item["position"]) <= 3})
    best = min(found_items, key=lambda item: int(item.get("position") or 999), default=None)
    top_hits = sorted(found_items, key=lambda item: int(item.get("position") or 999))[:_MAX_TOP_HITS]
    return {
        "pages_in_top_20": pages_in_top_20,
        "pages_in_top_3": pages_in_top_3,
        "best_position": int(best["position"]) if best else None,
        "best_query": best.get("query") if best else None,
        "best_url": best.get("url") if best else None,
        "queries_checked": len(items),
        "pages_analyzed": len({item["page_id"] for item in items}),
        "top_hits": [
            {
                "page_id": item["page_id"],
                "url": item["url"],
                "query": item["query"],
                "position": item["position"],
            }
            for item in top_hits
        ],
    }


def _snapshot_payload(snapshot: dict[str, Any] | None) -> dict[str, Any]:
    if not is_serper_enabled() or not get_serper_api_key():
        return {
            "enabled": False,
            "status": "disabled",
            "provider": "serper",
            "can_refresh": False,
            "error": None,
        }
    if snapshot is None:
        return {
            "enabled": True,
            "status": "not_available",
            "provider": "serper",
            "can_refresh": True,
            "error": None,
        }
    now = utc_now()
    status = str(snapshot.get("status") or "not_available")
    updated_at = parse_datetime_optional(snapshot.get("updated_at"))
    expires_at = parse_datetime_optional(snapshot.get("expires_at"))
    refresh_available_at = updated_at + timedelta(hours=_REFRESH_MIN_HOURS) if updated_at is not None else None
    is_stale = status == "ready" and expires_at is not None and expires_at <= now
    effective_status = "stale" if is_stale else status
    return {
        "enabled": True,
        "status": effective_status,
        "provider": "serper",
        "data_as_of": snapshot.get("data_as_of"),
        "updated_at": snapshot.get("updated_at"),
        "refresh_available_at": refresh_available_at,
        "can_refresh": effective_status == "failed"
        or (effective_status in {"ready", "stale"} and (refresh_available_at is None or refresh_available_at <= now)),
        "summary": snapshot.get("summary") or {},
        "top_hits": snapshot.get("top_hits") or [],
        "ranking_domains": snapshot.get("ranking_domains") or [],
        "serp_features": snapshot.get("serp_features") or {},
        "error": snapshot.get("error"),
    }


def _mark_stale_generating_as_failed(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any] | None:
    snapshot = _snapshots_col(db).find_one({"project_id": project_id})
    normalized = with_id(snapshot)
    if normalized is None:
        return None
    if str(normalized.get("status")) != "generating":
        return normalized
    updated_at = parse_datetime_optional(normalized.get("updated_at"))
    if updated_at is None or updated_at >= utc_now() - timedelta(minutes=_GENERATION_TIMEOUT_MINUTES):
        return normalized
    failed = _snapshots_col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "status": "failed",
                "error": "Snapshot generation timed out before completion.",
                "updated_at": utc_now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    return with_id(failed)


def get_search_visibility_summary(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    if _is_demo_search_visibility(project_id, db=db):
        return _demo_search_visibility_payload()
    snapshot = _mark_stale_generating_as_failed(project_id=project_id, db=db)
    return _snapshot_payload(snapshot)


def _set_generating(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    now = utc_now()
    doc = _snapshots_col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "project_id": project_id,
                "provider": "serper",
                "status": "generating",
                "error": None,
                "updated_at": now,
                "generation_started_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return with_id(doc) or {}


def build_search_visibility_snapshot(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    if not is_serper_enabled():
        raise RuntimeError("Serper integration is disabled")
    project_host = _project_base_host(project_id, db=db)
    if not project_host:
        raise RuntimeError("Project base URL is missing or invalid")

    page_candidates = _select_page_candidates(project_id=project_id, db=db)
    if not page_candidates:
        now = utc_now()
        doc = _snapshots_col(db).find_one_and_update(
            {"project_id": project_id},
            {
                "$set": {
                    "project_id": project_id,
                    "provider": "serper",
                    "status": "ready",
                    "summary": {
                        "pages_in_top_20": 0,
                        "pages_in_top_3": 0,
                        "best_position": None,
                        "best_query": None,
                        "best_url": None,
                        "queries_checked": 0,
                        "pages_analyzed": 0,
                    },
                    "top_hits": [],
                    "ranking_domains": [],
                    "serp_features": {
                        "total_queries": 0,
                        "featured_snippet_queries": 0,
                        "people_also_ask_queries": 0,
                        "related_searches_queries": 0,
                    },
                    "items": [],
                    "error": None,
                    "data_as_of": now.date().isoformat(),
                    "expires_at": now + timedelta(hours=_SNAPSHOT_TTL_HOURS),
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return _snapshot_payload(with_id(doc))

    items: list[dict[str, Any]] = []
    query_rankings: list[dict[str, Any]] = []
    serp_feature_flags: list[dict[str, bool]] = []
    queries_run = 0
    max_pages = max(1, _MAX_QUERIES_PER_PROJECT // 2)
    partial_errors = 0

    with SerperClient() as client:
        for page in page_candidates[:max_pages]:
            for query in page["queries"]:
                if queries_run >= _MAX_QUERIES_PER_PROJECT:
                    break
                try:
                    result = client.search(query, num=20)
                    queries_run += 1
                    organic = result.get("organic") if isinstance(result, dict) else None
                    results = []
                    if isinstance(organic, list):
                        for idx, row in enumerate(organic[:20], start=1):
                            if not isinstance(row, dict):
                                continue
                            link = str(row.get("link") or row.get("url") or "").strip()
                            if not link:
                                continue
                            position = row.get("position")
                            if not isinstance(position, int):
                                position = idx
                            results.append({"position": int(position), "link": link})
                    query_rankings.append(
                        {
                            "query": query,
                            "domains": _extract_ranking_domains_for_query(results=results, project_host=project_host),
                        }
                    )
                    serp_feature_flags.append(_extract_serp_feature_flags(result))
                    items.append(_build_snapshot_query_result(page=page, query=query, results=results, project_host=project_host))
                except Exception as exc:  # noqa: BLE001
                    partial_errors += 1
                    queries_run += 1
                    logger.warning(
                        "Serper query failed for project_id=%s page_id=%s query=%r: %s",
                        project_id,
                        page["page_id"],
                        query,
                        exc,
                    )
                    items.append(
                        {
                            "page_id": page["page_id"],
                            "url": page["url"],
                            "query": query,
                            "matched": False,
                            "position": None,
                            "matched_result_url": None,
                            "searched_at": utc_now(),
                            "error": "provider_error",
                        }
                    )
            if queries_run >= _MAX_QUERIES_PER_PROJECT:
                break

    _record_usage(project_id=project_id, count=queries_run, db=db)
    summary = _build_summary(items=items)
    ranking_domains = _build_ranking_domains(query_rankings=query_rankings, total_queries=summary["queries_checked"])
    serp_features = _build_serp_features(flags=serp_feature_flags, total_queries=summary["queries_checked"])
    now = utc_now()
    snapshot_error = None
    if partial_errors > 0:
        snapshot_error = f"{partial_errors} query checks failed and were skipped."
    doc = _snapshots_col(db).find_one_and_update(
        {"project_id": project_id},
        {
            "$set": {
                "project_id": project_id,
                "provider": "serper",
                "status": "ready",
                "summary": {
                    "pages_in_top_20": summary["pages_in_top_20"],
                    "pages_in_top_3": summary["pages_in_top_3"],
                    "best_position": summary["best_position"],
                    "best_query": summary["best_query"],
                    "best_url": summary["best_url"],
                    "queries_checked": summary["queries_checked"],
                    "pages_analyzed": summary["pages_analyzed"],
                },
                "top_hits": summary["top_hits"],
                "ranking_domains": ranking_domains,
                "serp_features": serp_features,
                "items": items,
                "queries_run": queries_run,
                "pages_analyzed": summary["pages_analyzed"],
                "error": snapshot_error,
                "data_as_of": now.date().isoformat(),
                "expires_at": now + timedelta(hours=_SNAPSHOT_TTL_HOURS),
                "updated_at": now,
            },
            "$setOnInsert": {"created_at": now},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _snapshot_payload(with_id(doc))


def _refresh_worker(project_id: str, db: Optional[Database] = None) -> None:
    try:
        build_search_visibility_snapshot(project_id=project_id, db=db)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Search visibility snapshot failed for project_id=%s: %s", project_id, exc)
        _snapshots_col(db).find_one_and_update(
            {"project_id": project_id},
            {
                "$set": {
                    "status": "failed",
                    "error": str(exc),
                    "updated_at": utc_now(),
                }
            },
            upsert=True,
        )


def request_search_visibility_refresh(*, project_id: str, force: bool = False, db: Optional[Database] = None) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    if _is_demo_search_visibility(project_id, db=db):
        return {"status": "already_fresh", "snapshot": _demo_search_visibility_payload()}
    snapshot = _mark_stale_generating_as_failed(project_id=project_id, db=db)
    now = utc_now()

    if not is_serper_enabled() or not get_serper_api_key():
        return {"status": "disabled", "snapshot": _snapshot_payload(snapshot)}

    if snapshot and str(snapshot.get("status")) == "generating":
        return {"status": "generating", "snapshot": _snapshot_payload(snapshot)}

    updated_at = parse_datetime_optional(snapshot.get("updated_at")) if snapshot else None
    current_status = str(snapshot.get("status")) if snapshot else ""
    if not force and current_status != "failed" and updated_at is not None and updated_at > now - timedelta(hours=_REFRESH_MIN_HOURS):
        return {"status": "already_fresh", "snapshot": _snapshot_payload(snapshot)}

    generating = _set_generating(project_id=project_id, db=db)
    thread = threading.Thread(target=_refresh_worker, args=(project_id, db), daemon=True, name=f"serper-snapshot-{project_id[:8]}")
    thread.start()
    return {"status": "accepted", "snapshot": _snapshot_payload(generating)}


def get_overview_search_visibility_state(*, project_id: str, db: Optional[Database] = None) -> dict[str, Any]:
    payload = get_search_visibility_summary(project_id=project_id, db=db)
    google_status = get_google_status(project_id, db=db)
    payload["gsc_connected"] = bool(google_status.get("gsc_property_url")) and str(google_status.get("status")) == "CONNECTED"
    return payload
