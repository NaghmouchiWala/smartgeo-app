from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha1
from pathlib import Path
import sys
from typing import Any

from bson import ObjectId
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")

from app.services.audits import upsert_audit
from app.services.auth import hash_password
from app.services.cms_connections import set_cms_sync_result, upsert_cms_connection, upsert_cms_mapping
from app.services.features import upsert_features
from app.services.geo_store import (
    append_geo_signals_history,
    append_nlp_signals_history,
    upsert_geo_signals_latest,
    upsert_nlp_signals_latest,
)
from app.services.google_connections import set_google_property, set_google_sync_result, upsert_google_tokens
from app.services.indexes import ensure_indexes
from app.services.mongo import get_db, ping
from app.services.utils import normalize_url, utc_now


DEMO_EMAIL = "demo@smartgeo.ai"
DEMO_PASSWORD = "SmartGEO-demo-2026!"
DEMO_NAME = "SmartGEO Demo"
DEMO_PROJECT_NAME = "NovaHome Living"
DEMO_BASE_URL = "https://www.novahome-living.com"
DEMO_GSC_PROPERTY = "sc-domain:novahome-living.com"

COMPANION_CAPABILITIES = [
    "companion_installed",
    "companion_faq_render",
    "companion_jsonld_render",
    "companion_meta_sync",
    "companion_media_hooks",
]

FAQ_GUIDE_CANDIDATES = [
    {
        "question": "How do I choose the right washable rug size for a living room?",
        "answer": "Start by anchoring the front legs of your main seating pieces on the rug. In compact rooms, a 5x7 or 6x9 works well. Larger living rooms usually need an 8x10 or 9x12 to keep the furniture grouping visually connected.",
        "evidence_excerpt": "In compact rooms, a 5x7 or 6x9 works well. Larger living rooms usually need an 8x10 or 9x12",
    },
    {
        "question": "Which rug material is easiest to clean in busy homes?",
        "answer": "Low-pile washable blends are usually the most practical for homes with children or pets. They dry faster, trap less dust, and are easier to vacuum than dense, high-pile constructions.",
        "evidence_excerpt": "Low-pile washable blends are usually the most practical for homes with children or pets",
    },
    {
        "question": "Should a washable rug pad be used underneath?",
        "answer": "Yes. A rug pad improves grip, protects the floor, and helps the rug lie flatter after washing. It also reduces edge curling in high-traffic zones.",
        "evidence_excerpt": "A rug pad improves grip, protects the floor, and helps the rug lie flatter after washing",
    },
]

FAQ_PAGE_CANDIDATES = [
    {
        "question": "How long does shipping take?",
        "answer": "Most in-stock orders ship within 2 business days. Delivery usually takes 3 to 5 business days depending on destination.",
        "evidence_excerpt": "Most in-stock orders ship within 2 business days. Delivery usually takes 3 to 5 business days",
    },
    {
        "question": "Can I return a product if it does not fit my space?",
        "answer": "Yes. Eligible items can be returned within 30 days in their original condition. Final-sale and made-to-order items are excluded.",
        "evidence_excerpt": "Eligible items can be returned within 30 days in their original condition",
    },
    {
        "question": "Do you offer support for large catalog imports?",
        "answer": "Yes. Our team supports larger catalog rollouts and can help coordinate launches, migrations, and merchandising updates.",
        "evidence_excerpt": "Our team supports larger catalog rollouts and can help coordinate launches, migrations, and merchandising updates",
    },
]


PAGE_BLUEPRINTS: list[dict[str, Any]] = [
    {
        "key": "home",
        "path": "/",
        "resource_type": "page",
        "resource_id": 101,
        "title": "NovaHome Living | Modern Decor, Rugs and Storage for Everyday Homes",
        "meta_description": "Shop washable rugs, modular shelving and home decor designed for busy households and small spaces.",
        "h1": "Modern living essentials for real homes",
        "body": [
            "NovaHome Living curates washable rugs, modular shelving, compact furniture and soft decor for families that need design to stay practical.",
            "Our collections are organized around the way people actually live: high-traffic entryways, small apartments, pet-friendly living rooms and flexible storage zones.",
            "Every launch combines product content, styling guidance and operational details so shoppers can move from inspiration to purchase without friction.",
        ],
        "intent": "other",
        "topics": ["home decor", "washable rugs", "storage"],
        "entities": ["NovaHome Living", "washable rug", "oak shelf"],
        "gsc": {"clicks": 842, "impressions": 18340, "position": 9.2},
        "seo_score": 86,
        "indexability_status": "INDEXABLE",
        "issues": [
            {"code": "META_DESCRIPTION_LENGTH", "message": "Meta description could be more specific for category-level intent", "severity": "medium"},
        ],
        "geo": {"answer_first_score": 0.42, "citation_readiness_score": 0.51, "entity_coverage_score": 0.56, "freshness_score": 0.63, "structure_score": 0.72, "geo_total_score": 57},
        "features": {"links_internal": 24, "links_external": 3, "images_total": 8, "images_missing_alt": 0, "h2_count": 4, "h3_count": 2, "jsonld_types": ["Organization", "WebSite"]},
    },
    {
        "key": "rugs_collection",
        "path": "/collections/living-room-rugs",
        "resource_type": "page",
        "resource_id": 102,
        "title": "Living Room Rugs | Washable, Textured and Layered Styles",
        "meta_description": "Explore living room rugs with washable finishes, neutral palettes and durable weaves for everyday family use.",
        "h1": "Living room rugs built for daily life",
        "body": [
            "This collection focuses on low-maintenance rugs that still feel elevated in open-plan living rooms.",
            "We prioritize soft neutrals, durable fibers and washable constructions so the room keeps its texture without turning into a maintenance project.",
            "Buying guides, room-size references and care notes are included so shoppers can compare styles without leaving the page.",
        ],
        "intent": "category",
        "topics": ["living room rugs", "washable rugs", "neutral rug palette"],
        "entities": ["living room", "washable rug", "neutral palette"],
        "gsc": {"clicks": 361, "impressions": 9630, "position": 11.7},
        "seo_score": 78,
        "indexability_status": "AT_RISK",
        "issues": [
            {"code": "TITLE_WEAK", "message": "Title should target stronger transactional phrasing", "severity": "high"},
            {"code": "THIN_SUPPORTING_COPY", "message": "Collection copy is too short for competitive category intent", "severity": "medium"},
        ],
        "geo": {"answer_first_score": 0.28, "citation_readiness_score": 0.33, "entity_coverage_score": 0.39, "freshness_score": 0.58, "structure_score": 0.54, "geo_total_score": 42},
        "features": {"links_internal": 31, "links_external": 0, "images_total": 12, "images_missing_alt": 0, "h2_count": 3, "h3_count": 2, "jsonld_types": ["CollectionPage", "BreadcrumbList"]},
    },
    {
        "key": "azure_rug_product",
        "path": "/products/hand-tufted-azure-rug",
        "resource_type": "product",
        "resource_id": 501,
        "title": "Hand-Tufted Azure Rug | Washable Blue Area Rug",
        "meta_description": "A washable hand-tufted blue rug designed for busy living rooms, apartment layouts and pet-friendly homes.",
        "h1": "Hand-Tufted Azure Rug",
        "body": [
            "The Azure Rug pairs a muted blue palette with a low pile that handles daily traffic with less visual wear.",
            "It is sized for apartments, family rooms and layered seating areas where cleaning speed matters as much as style.",
            "The product page includes care notes, size guidance and room photography to reduce hesitation before purchase.",
        ],
        "intent": "product",
        "topics": ["blue area rug", "washable rug", "pet friendly decor"],
        "entities": ["Azure Rug", "living room", "pet friendly"],
        "gsc": {"clicks": 194, "impressions": 4280, "position": 13.4},
        "seo_score": 74,
        "indexability_status": "INDEXABLE",
        "issues": [
            {"code": "LINK_IMAGE_MISSING_ALT", "message": "Linked product gallery images are missing descriptive alt text", "severity": "medium"},
            {"code": "META_DESCRIPTION_WEAK", "message": "Meta description underplays washable and pet-friendly angle", "severity": "medium"},
        ],
        "geo": {"answer_first_score": 0.24, "citation_readiness_score": 0.29, "entity_coverage_score": 0.34, "freshness_score": 0.61, "structure_score": 0.49, "geo_total_score": 38},
        "features": {
            "links_internal": 18,
            "links_external": 0,
            "images_total": 6,
            "images_missing_alt": 3,
            "links_images_missing_alt": 3,
            "h2_count": 2,
            "h3_count": 2,
            "jsonld_types": ["Product", "BreadcrumbList"],
            "link_image_alt_gaps": [
                {"img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-front.jpg", "link_href": "https://www.novahome-living.com/products/hand-tufted-azure-rug", "anchor_text": None, "context_text": "Hand-Tufted Azure Rug front view", "img_alt": None, "suggested_alt": "Hand-Tufted Azure Rug front view", "image_index": 0, "wp_media_id": 9001},
                {"img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-detail.jpg", "link_href": "https://www.novahome-living.com/products/hand-tufted-azure-rug", "anchor_text": None, "context_text": "Close-up texture of the Hand-Tufted Azure Rug", "img_alt": "", "suggested_alt": "Close-up texture of the Hand-Tufted Azure Rug", "image_index": 1, "wp_media_id": 9002},
                {"img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-room.jpg", "link_href": "https://www.novahome-living.com/products/hand-tufted-azure-rug", "anchor_text": None, "context_text": "Hand-Tufted Azure Rug styled in a bright living room", "img_alt": None, "suggested_alt": "Hand-Tufted Azure Rug styled in a bright living room", "image_index": 2, "wp_media_id": 9003},
            ],
        },
    },
    {
        "key": "oak_shelf_product",
        "path": "/products/oak-wall-shelf-berlin",
        "resource_type": "product",
        "resource_id": 502,
        "title": "Oak Wall Shelf Berlin | Floating Storage for Small Spaces",
        "meta_description": "Slim oak wall shelf with hidden brackets and warm finish for kitchens, entryways and compact rooms.",
        "h1": "Oak Wall Shelf Berlin",
        "body": [
            "The Berlin shelf adds warm oak storage without eating floor space.",
            "It is designed for narrow entryways, compact kitchens and styling vignettes where shallow depth matters.",
            "Installation notes and load guidance are kept concise so customers know what the shelf can realistically handle.",
        ],
        "intent": "product",
        "topics": ["wall shelf", "oak storage", "small space shelf"],
        "entities": ["Oak Wall Shelf Berlin", "entryway", "kitchen"],
        "gsc": {"clicks": 116, "impressions": 2510, "position": 8.6},
        "seo_score": 82,
        "indexability_status": "INDEXABLE",
        "issues": [
            {"code": "TITLE_LENGTH", "message": "Historic title was too short before optimization", "severity": "low"},
        ],
        "geo": {"answer_first_score": 0.31, "citation_readiness_score": 0.38, "entity_coverage_score": 0.44, "freshness_score": 0.57, "structure_score": 0.58, "geo_total_score": 46},
        "features": {"links_internal": 14, "links_external": 0, "images_total": 5, "images_missing_alt": 0, "h2_count": 2, "h3_count": 1, "jsonld_types": ["Product", "BreadcrumbList"]},
    },
]


def _content_hash(text: str) -> str:
    return sha1(text.encode("utf-8")).hexdigest()


def _vector(seed: str, length: int = 8) -> list[float]:
    digest = sha1(seed.encode("utf-8")).digest()
    values: list[float] = []
    for idx in range(length):
        values.append(round(digest[idx] / 255.0, 4))
    return values


def _build_faq_jsonld(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": item["question"],
                "acceptedAnswer": {"@type": "Answer", "text": item["answer"]},
            }
            for item in items
        ],
    }


def _resource_html(title: str, h1: str, body: list[str]) -> str:
    paragraphs = "".join(f"<p>{part}</p>" for part in body)
    return f"<article><h1>{h1}</h1>{paragraphs}</article>"


def _word_count(body: list[str]) -> int:
    return len(" ".join(body).split())


def _sentence_count(body: list[str]) -> int:
    text = " ".join(body)
    return max(1, text.count(".") + text.count("?") + text.count("!"))


def _clean_excerpt(body: list[str]) -> str:
    text = " ".join(body)
    if len(text) <= 4000:
        return text
    excerpt = text[:4000]
    for marker in (".", "\n", " "):
        idx = excerpt.rfind(marker)
        if idx > 3200:
            return excerpt[: idx + (1 if marker == "." else 0)].strip()
    return excerpt.strip()


def _now_minus(days: int) -> datetime:
    return utc_now() - timedelta(days=days)


PAGE_BLUEPRINTS.extend(
    [
        {
            "key": "washable_rug_guide",
            "path": "/guides/how-to-choose-a-washable-rug",
            "resource_type": "post",
            "resource_id": 701,
            "title": "How to Choose a Washable Rug for Busy Homes",
            "meta_description": "A practical guide to washable rug sizes, fibers and styling choices for families, pet owners and high-traffic living rooms.",
            "h1": "How to choose a washable rug for busy homes",
            "body": [
                "Choosing a washable rug starts with the room function, not just the color. Entryways and family rooms need easier cleaning cycles than formal spaces.",
                "In compact rooms, a 5x7 or 6x9 works well. Larger living rooms usually need an 8x10 or 9x12 so the seating layout still feels anchored.",
                "Low-pile washable blends are usually the most practical for homes with children or pets because they dry faster and trap less dust.",
                "A rug pad improves grip, protects the floor, and helps the rug lie flatter after washing, especially in high-traffic zones.",
                "Material, pad choice and room size should be considered together so the rug performs well after repeated cleaning cycles.",
            ],
            "intent": "guide",
            "topics": ["washable rug guide", "rug sizing", "rug materials"],
            "entities": ["washable rug", "living room", "rug pad", "children", "pets"],
            "gsc": {"clicks": 421, "impressions": 11890, "position": 16.8},
            "seo_score": 79,
            "indexability_status": "INDEXABLE",
            "issues": [
                {"code": "FAQ_SCHEMA_MISSING", "message": "The guide answers recurring questions but lacks FAQPage structured data", "severity": "medium"},
                {"code": "CITATIONS_MISSING", "message": "Guide needs more source-backed references to improve trust", "severity": "medium"},
            ],
            "geo": {"answer_first_score": 0.18, "citation_readiness_score": 0.21, "entity_coverage_score": 0.62, "freshness_score": 0.55, "structure_score": 0.78, "geo_total_score": 47},
            "features": {"links_internal": 19, "links_external": 1, "images_total": 3, "images_missing_alt": 0, "h2_count": 4, "h3_count": 4, "jsonld_types": ["Article", "BreadcrumbList"]},
        },
        {
            "key": "spring_trends_blog",
            "path": "/blog/spring-2026-color-trends",
            "resource_type": "post",
            "resource_id": 702,
            "title": "Spring 2026 Color Trends for Warm Minimalist Interiors",
            "meta_description": "See the colors, materials and room styling ideas shaping Spring 2026 interior trends across rugs, shelving and soft decor.",
            "h1": "Spring 2026 color trends for warm minimalist interiors",
            "body": [
                "Warm clay tones, softened blues and pale oak continue to dominate practical interior updates in 2026.",
                "The strongest palettes pair one grounding neutral with a single saturated accent so rooms stay flexible as collections rotate.",
                "For ecommerce merchandising, trend stories work best when every visual idea links directly to a real product family or room problem.",
            ],
            "intent": "blog",
            "topics": ["spring color trends", "minimalist interiors", "oak decor"],
            "entities": ["Spring 2026", "oak", "blue palette"],
            "gsc": {"clicks": 238, "impressions": 6840, "position": 10.3},
            "seo_score": 84,
            "indexability_status": "INDEXABLE",
            "issues": [
                {"code": "META_DESCRIPTION_OLD", "message": "Meta description was refreshed to improve click-through potential", "severity": "low"},
            ],
            "geo": {"answer_first_score": 0.36, "citation_readiness_score": 0.32, "entity_coverage_score": 0.58, "freshness_score": 0.71, "structure_score": 0.69, "geo_total_score": 53},
            "features": {"links_internal": 22, "links_external": 2, "images_total": 4, "images_missing_alt": 0, "h2_count": 3, "h3_count": 3, "jsonld_types": ["BlogPosting", "BreadcrumbList"]},
        },
        {
            "key": "shipping_support",
            "path": "/support/shipping-and-returns",
            "resource_type": "page",
            "resource_id": 103,
            "title": "Shipping and Returns | NovaHome Living",
            "meta_description": "Learn about delivery windows, return eligibility and order support for NovaHome Living purchases.",
            "h1": "Shipping and returns",
            "body": [
                "Most in-stock orders ship within 2 business days, and delivery typically takes 3 to 5 business days depending on the destination.",
                "Eligible items can be returned within 30 days in their original condition. Final-sale and made-to-order items are excluded.",
                "Support requests that include an order number and product name are usually resolved faster because the operations team can route them immediately.",
            ],
            "intent": "support",
            "topics": ["shipping policy", "returns", "order support"],
            "entities": ["NovaHome Living", "returns", "delivery"],
            "gsc": {"clicks": 97, "impressions": 1730, "position": 7.4},
            "seo_score": 90,
            "indexability_status": "INDEXABLE",
            "issues": [
                {"code": "META_DESCRIPTION_REVIEW", "message": "Current meta description is acceptable but was not approved for brand tone reasons", "severity": "low"},
            ],
            "geo": {"answer_first_score": 0.61, "citation_readiness_score": 0.49, "entity_coverage_score": 0.52, "freshness_score": 0.66, "structure_score": 0.81, "geo_total_score": 62},
            "features": {"links_internal": 12, "links_external": 0, "images_total": 1, "images_missing_alt": 0, "h2_count": 3, "h3_count": 2, "jsonld_types": ["WebPage", "BreadcrumbList"]},
        },
        {
            "key": "faq_page",
            "path": "/faq",
            "resource_type": "page",
            "resource_id": 104,
            "title": "Frequently Asked Questions | NovaHome Living",
            "meta_description": "Answers about shipping, returns, catalog support and day-to-day shopping with NovaHome Living.",
            "h1": "Frequently asked questions",
            "body": [
                "Most in-stock orders ship within 2 business days. Delivery usually takes 3 to 5 business days depending on destination.",
                "Eligible items can be returned within 30 days in their original condition. Final-sale and made-to-order items are excluded.",
                "Our team supports larger catalog rollouts and can help coordinate launches, migrations, and merchandising updates.",
            ],
            "intent": "faq",
            "topics": ["faq", "returns", "shipping"],
            "entities": ["NovaHome Living", "shipping", "returns", "catalog"],
            "gsc": {"clicks": 144, "impressions": 2960, "position": 5.8},
            "seo_score": 88,
            "indexability_status": "INDEXABLE",
            "issues": [],
            "geo": {"answer_first_score": 0.74, "citation_readiness_score": 0.69, "entity_coverage_score": 0.71, "freshness_score": 0.64, "structure_score": 0.84, "geo_total_score": 74},
            "features": {"links_internal": 9, "links_external": 0, "images_total": 0, "images_missing_alt": 0, "h2_count": 3, "h3_count": 0, "jsonld_types": ["WebPage"]},
            "companion_faq": True,
        },
        {
            "key": "storage_collection",
            "path": "/collections/storage-solutions",
            "resource_type": "page",
            "resource_id": 105,
            "title": "Storage Solutions for Small Homes | Shelving, Baskets and Entryway Pieces",
            "meta_description": "Shop shelves, baskets and modular storage pieces designed to organize compact apartments and busy family homes.",
            "h1": "Storage solutions for small homes",
            "body": [
                "Our storage collection is built around entryways, narrow living rooms, compact kitchens and rental-friendly organization.",
                "Products are grouped by room problem first so shoppers can scan solutions by use case instead of decorative style alone.",
                "The category performs well when the title and supporting copy clearly match small-space storage intent.",
            ],
            "intent": "category",
            "topics": ["small space storage", "entryway storage", "modular shelving"],
            "entities": ["storage", "entryway", "small apartment"],
            "gsc": {"clicks": 287, "impressions": 7210, "position": 12.1},
            "seo_score": 76,
            "indexability_status": "AT_RISK",
            "issues": [
                {"code": "TITLE_INTENT_GAP", "message": "Title can align better with small-space search intent", "severity": "high"},
            ],
            "geo": {"answer_first_score": 0.22, "citation_readiness_score": 0.31, "entity_coverage_score": 0.35, "freshness_score": 0.52, "structure_score": 0.47, "geo_total_score": 37},
            "features": {"links_internal": 27, "links_external": 0, "images_total": 7, "images_missing_alt": 0, "h2_count": 2, "h3_count": 2, "jsonld_types": ["CollectionPage", "BreadcrumbList"]},
        },
        {
            "key": "small_space_blog",
            "path": "/blog/small-space-storage-ideas",
            "resource_type": "post",
            "resource_id": 703,
            "title": "12 Small-Space Storage Ideas That Still Look Designed",
            "meta_description": "Practical storage ideas for apartments and compact homes with examples for entryways, living rooms and bedrooms.",
            "h1": "12 small-space storage ideas that still look designed",
            "body": [
                "The best small-space storage ideas solve a repeated problem without making the room feel temporary or improvised.",
                "Open shelving works when display zones and hidden bins are layered together so the room keeps visual rhythm.",
                "Content on this topic needs fresher examples and source-backed ideas to stay competitive in generative search surfaces.",
            ],
            "intent": "blog",
            "topics": ["small-space storage ideas", "apartment organization", "open shelving"],
            "entities": ["apartment", "open shelving", "storage bins"],
            "gsc": {"clicks": 173, "impressions": 5910, "position": 18.9},
            "seo_score": 71,
            "indexability_status": "INDEXABLE",
            "issues": [
                {"code": "CONTENT_FRESHNESS", "message": "Examples and stats need a freshness update", "severity": "medium"},
                {"code": "CITATIONS_MISSING", "message": "Page would benefit from stronger citation support", "severity": "medium"},
            ],
            "geo": {"answer_first_score": 0.19, "citation_readiness_score": 0.16, "entity_coverage_score": 0.41, "freshness_score": 0.28, "structure_score": 0.63, "geo_total_score": 33},
            "features": {"links_internal": 17, "links_external": 1, "images_total": 3, "images_missing_alt": 0, "h2_count": 4, "h3_count": 3, "jsonld_types": ["BlogPosting", "BreadcrumbList"]},
        },
    ]
)


def _clear_existing_demo(db):
    users = list(db["users"].find({"email": DEMO_EMAIL}, {"_id": 1}))
    user_ids = [str(doc["_id"]) for doc in users]
    project_query: dict[str, Any] = {"base_url": normalize_url(DEMO_BASE_URL)}
    if user_ids:
        project_query = {"$or": [project_query, {"owner_user_id": {"$in": user_ids}}]}
    projects = list(db["projects"].find(project_query, {"_id": 1}))
    project_ids = [str(doc["_id"]) for doc in projects]
    page_ids = [str(doc["_id"]) for doc in db["pages"].find({"project_id": {"$in": project_ids}}, {"_id": 1})]
    action_ids = [str(doc["_id"]) for doc in db["actions"].find({"project_id": {"$in": project_ids}}, {"_id": 1})]
    job_ids = [str(doc["_id"]) for doc in db["crawl_jobs"].find({"project_id": {"$in": project_ids}}, {"_id": 1})]

    if project_ids:
        for name in [
            "pages",
            "page_features",
            "page_features_history",
            "page_audits",
            "page_audits_history",
            "actions",
            "gsc_metrics_latest",
            "gsc_metrics_history",
            "nlp_signals_latest",
            "nlp_signals_history",
            "geo_signals_latest",
            "geo_signals_history",
            "google_connections",
            "cms_connections",
            "cms_page_mappings",
            "crawl_jobs",
            "demo_cms_resources",
            "demo_cms_media",
        ]:
            db[name].delete_many({"project_id": {"$in": project_ids}})
        db["action_executions"].delete_many({"project_id": {"$in": project_ids}})
    if page_ids:
        db["gsc_metrics_latest"].delete_many({"page_id": {"$in": page_ids}})
        db["gsc_metrics_history"].delete_many({"page_id": {"$in": page_ids}})
    if job_ids:
        db["crawl_job_urls"].delete_many({"job_id": {"$in": job_ids}})
    if action_ids:
        db["action_executions"].delete_many({"action_id": {"$in": action_ids}})
    if projects:
        db["projects"].delete_many({"_id": {"$in": [doc["_id"] for doc in projects]}})
    if users:
        db["users"].delete_many({"_id": {"$in": [doc["_id"] for doc in users]}})


def _build_page_documents(project_id: str) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    pages: dict[str, dict[str, Any]] = {}
    resources: dict[str, dict[str, Any]] = {}
    media: dict[str, dict[str, Any]] = {}
    now = utc_now()

    for index, blueprint in enumerate(PAGE_BLUEPRINTS):
        page_oid = ObjectId()
        full_url = normalize_url(f"{DEMO_BASE_URL}{blueprint['path']}")
        body = list(blueprint["body"])
        content_html = _resource_html(blueprint["title"], blueprint["h1"], body)
        created_at = now - timedelta(days=45 - index * 3)
        updated_at = now - timedelta(days=max(1, 12 - index))

        page_doc = {
            "_id": page_oid,
            "project_id": project_id,
            "url": full_url,
            "html": f"<html lang='en'><head><title>{blueprint['title']}</title></head><body>{content_html}</body></html>",
            "source": "crawler",
            "status_code": 200,
            "url_requested": full_url,
            "url_fetched": full_url,
            "content_type": "text/html; charset=utf-8",
            "content_length": len(content_html),
            "html_truncated": False,
            "html_sha256": _content_hash(content_html),
            "created_at": created_at,
            "updated_at": updated_at,
        }
        pages[blueprint["key"]] = {
            "id": str(page_oid),
            "doc": page_doc,
            "url": full_url,
            "content_html": content_html,
            "text_body": " ".join(body),
            "created_at": created_at,
            "updated_at": updated_at,
            "blueprint": blueprint,
        }

        resource_type = blueprint["resource_type"]
        resource_id = blueprint["resource_id"]
        if resource_type == "product":
            resource_doc = {
                "project_id": project_id,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "source_page_id": str(page_oid),
                "id": resource_id,
                "slug": blueprint["path"].strip("/").split("/")[-1],
                "permalink": full_url,
                "link": full_url,
                "name": blueprint["title"],
                "title": {"rendered": blueprint["title"]},
                "description": content_html,
                "content": {"rendered": content_html},
                "short_description": blueprint["meta_description"],
                "excerpt": {"rendered": blueprint["meta_description"]},
                "meta": {
                    "_yoast_wpseo_metadesc": blueprint["meta_description"],
                    "rank_math_description": blueprint["meta_description"],
                },
                "date_modified_gmt": updated_at.isoformat(),
                "modified_gmt": updated_at.isoformat(),
                "updated_at": updated_at,
            }
        else:
            resource_doc = {
                "project_id": project_id,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "source_page_id": str(page_oid),
                "id": resource_id,
                "slug": blueprint["path"].strip("/") or "home",
                "link": full_url,
                "title": {"rendered": blueprint["title"]},
                "content": {"rendered": content_html},
                "excerpt": {"rendered": blueprint["meta_description"]},
                "meta": {
                    "_yoast_wpseo_metadesc": blueprint["meta_description"],
                    "rank_math_description": blueprint["meta_description"],
                },
                "modified_gmt": updated_at.isoformat(),
                "updated_at": updated_at,
            }
        if blueprint.get("companion_faq"):
            resource_doc["companion_faq"] = {
                "enabled": True,
                "summary": "3 FAQ items rendered via SmartGEO Companion.",
                "faq_candidates": deepcopy(FAQ_PAGE_CANDIDATES),
                "jsonld": _build_faq_jsonld(FAQ_PAGE_CANDIDATES),
                "updated_at": updated_at.isoformat(),
                "source": {"seeded": True},
            }
        resources[blueprint["key"]] = resource_doc

    media["azure-front"] = {
        "project_id": project_id,
        "media_id": 9001,
        "source_url": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-front.jpg",
        "alt_text": "",
        "modified_gmt": _now_minus(8).isoformat(),
        "updated_at": _now_minus(8),
    }
    media["azure-detail"] = {
        "project_id": project_id,
        "media_id": 9002,
        "source_url": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-detail.jpg",
        "alt_text": "",
        "modified_gmt": _now_minus(8).isoformat(),
        "updated_at": _now_minus(8),
    }
    media["azure-room"] = {
        "project_id": project_id,
        "media_id": 9003,
        "source_url": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-room.jpg",
        "alt_text": "",
        "modified_gmt": _now_minus(8).isoformat(),
        "updated_at": _now_minus(8),
    }
    return pages, resources, media


def _seed_features_audits_geo(db, project_id: str, pages: dict[str, dict[str, Any]]) -> None:
    for item in pages.values():
        blueprint = item["blueprint"]
        body = blueprint["body"]
        full_url = item["url"]
        word_count = _word_count(body)
        sentence_count = _sentence_count(body)
        extracted = {
            "title": blueprint["title"],
            "title_length": len(blueprint["title"]),
            "meta_description": blueprint["meta_description"],
            "meta_description_length": len(blueprint["meta_description"]),
            "canonical": full_url,
            "canonical_normalized": full_url,
            "page_url_normalized": full_url,
            "robots_meta": "index,follow",
            "h1": blueprint["h1"],
            "h1_count": 1,
            "h2_count": int(blueprint["features"].get("h2_count", 2)),
            "h3_count": int(blueprint["features"].get("h3_count", 1)),
            "word_count": word_count,
            "links_internal": int(blueprint["features"].get("links_internal", 10)),
            "links_external": int(blueprint["features"].get("links_external", 0)),
            "links_javascript_only": 0,
            "links_images_missing_alt": int(blueprint["features"].get("links_images_missing_alt", 0)),
            "link_image_alt_gaps": deepcopy(blueprint["features"].get("link_image_alt_gaps", [])),
            "images_total": int(blueprint["features"].get("images_total", 0)),
            "images_missing_alt": int(blueprint["features"].get("images_missing_alt", 0)),
            "jsonld_types": deepcopy(blueprint["features"].get("jsonld_types", [])),
            "jsonld_contexts": ["https://schema.org"] if blueprint["features"].get("jsonld_types") else [],
            "jsonld_items_count": len(blueprint["features"].get("jsonld_types", [])),
            "jsonld_objects": [],
            "title_missing": False,
            "meta_description_missing": False,
            "multiple_h1": False,
            "html_lang": "en",
            "charset": "utf-8",
            "viewport": "width=device-width, initial-scale=1",
            "og_tags_count": 6,
            "twitter_tags_count": 4,
            "errors": [],
        }
        upsert_features(page_id=item["id"], url=full_url, project_id=project_id, extracted=extracted, db=db)

        audit = {
            "page_id": item["id"],
            "url": full_url,
            "score": blueprint["seo_score"],
            "indexability_status": blueprint["indexability_status"],
            "issues": deepcopy(blueprint["issues"]),
            "created_at": item["updated_at"],
        }
        upsert_audit(audit=audit, project_id=project_id, db=db)

        nlp_signals = {
            "entities": [{"text": name, "type": "TOPIC"} for name in blueprint["entities"]],
            "entity_type_counts": {"TOPIC": len(blueprint["entities"])},
            "topics": deepcopy(blueprint["topics"]),
            "intent": blueprint["intent"],
            "word_count": word_count,
            "sentence_count": sentence_count,
            "avg_sentence_length": round(word_count / max(sentence_count, 1), 2),
            "language": "en",
            "clean_text_excerpt": _clean_excerpt(body),
        }
        nlp_latest = upsert_nlp_signals_latest(
            project_id=project_id,
            page_id=item["id"],
            url=full_url,
            nlp_signals=nlp_signals,
            embedding=_vector(full_url),
            embedding_model="demo-embedding-v1",
            content_hash=_content_hash(item["text_body"]),
            db=db,
        )
        append_nlp_signals_history(latest_doc=nlp_latest, db=db)

        prompt_test = {
            "prompts_tested": 4,
            "citations_found": 2 if blueprint["geo"]["citation_readiness_score"] >= 0.3 else 1,
            "skip_reason": None,
            "notes": "Seeded demo GEO evaluation",
        }
        geo_latest = upsert_geo_signals_latest(
            project_id=project_id,
            page_id=item["id"],
            url=full_url,
            geo_signals=deepcopy(blueprint["geo"]),
            prompt_test=prompt_test,
            content_hash=_content_hash(item["text_body"]),
            db=db,
        )
        append_geo_signals_history(latest_doc=geo_latest, db=db)


def _seed_gsc(db, project_id: str, pages: dict[str, dict[str, Any]]) -> None:
    latest_rows = []
    history_rows = []
    today = utc_now().date()
    current_week_monday = today - timedelta(days=today.weekday())
    week_starts = [current_week_monday - timedelta(weeks=i) for i in range(3, -1, -1)]
    weekly_weights = [0.64, 0.81, 0.93, 1.0]

    for item in pages.values():
        gsc = item["blueprint"]["gsc"]
        latest_rows.append(
            {
                "project_id": project_id,
                "page_id": item["id"],
                "url": item["url"],
                "clicks": gsc["clicks"],
                "impressions": gsc["impressions"],
                "position": gsc["position"],
                "ctr": round((gsc["clicks"] / gsc["impressions"]) if gsc["impressions"] else 0.0, 4),
                "updated_at": utc_now(),
                "created_at": item["created_at"],
            }
        )
        for index, week_start in enumerate(week_starts):
            clicks = int(round(gsc["clicks"] * weekly_weights[index]))
            impressions = int(round(gsc["impressions"] * weekly_weights[index]))
            history_rows.append(
                {
                    "project_id": project_id,
                    "page_id": item["id"],
                    "url": item["url"],
                    "date": datetime.combine(week_start + timedelta(days=2), datetime.min.time(), tzinfo=UTC),
                    "clicks": clicks,
                    "impressions": impressions,
                    "position": gsc["position"] + (0.7 - index * 0.15),
                    "ctr": round((clicks / impressions) if impressions else 0.0, 4),
                    "created_at": utc_now(),
                }
            )
    db["gsc_metrics_latest"].insert_many(latest_rows)
    db["gsc_metrics_history"].insert_many(history_rows)


def _seed_connections(db, user_id: str, project_id: str, pages: dict[str, dict[str, Any]]) -> None:
    upsert_google_tokens(
        project_id=project_id,
        user_id=user_id,
        access_token="demo-gsc-access-token",
        refresh_token="demo-gsc-refresh-token",
        token_expiry=utc_now() + timedelta(days=60),
        scopes=["https://www.googleapis.com/auth/webmasters.readonly"],
        db=db,
    )
    set_google_property(project_id=project_id, gsc_property_url=DEMO_GSC_PROPERTY, db=db)
    set_google_sync_result(project_id=project_id, success=True, db=db)
    db["google_connections"].update_one(
        {"project_id": project_id},
        {"$set": {"demo_mode": True, "updated_at": utc_now()}},
    )

    upsert_cms_connection(
        project_id=project_id,
        user_id=user_id,
        cms_type="wordpress",
        base_url=normalize_url(DEMO_BASE_URL),
        auth_method="demo_seed",
        credentials={"demo_mode": "true"},
        capabilities=["posts", "pages", "products"],
        companion_installed=True,
        companion_compatible=True,
        companion_version="0.1.0",
        companion_capabilities=COMPANION_CAPABILITIES,
        db=db,
    )
    set_cms_sync_result(project_id=project_id, success=True, db=db)

    for item in pages.values():
        blueprint = item["blueprint"]
        upsert_cms_mapping(
            project_id=project_id,
            page_id=item["id"],
            mapping={
                "url": item["url"],
                "cms_type": "wordpress",
                "cms_resource_type": blueprint["resource_type"],
                "cms_resource_id": str(blueprint["resource_id"]),
                "cms_resource_slug": blueprint["path"].strip("/") or "home",
                "cms_title": blueprint["title"],
                "cms_updated_at": item["updated_at"],
            },
            sync_status="SYNCED",
            db=db,
        )


def _seed_demo_cms(db, resources: dict[str, dict[str, Any]], media: dict[str, dict[str, Any]]) -> None:
    db["demo_cms_resources"].insert_many(list(resources.values()))
    db["demo_cms_media"].insert_many(list(media.values()))


def _geo_context(blueprint: dict[str, Any], score_key: str, threshold: float) -> dict[str, Any]:
    return {
        "score_key": score_key,
        "score_value": float(blueprint["geo"].get(score_key, 0.0)),
        "threshold": threshold,
        "geo_total": int(blueprint["geo"].get("geo_total_score", 0)),
    }


def _seed_actions(db, project_id: str, pages: dict[str, dict[str, Any]]) -> dict[str, str]:
    now = utc_now()
    action_rows: list[dict[str, Any]] = []
    action_ids: dict[str, str] = {}

    def add_action(key: str, page_key: str, action_type: str, status: str, payload: dict[str, Any], rationale: str, source: str, source_rule: dict[str, Any], geo_score_context: dict[str, Any] | None = None, age_days: int = 0) -> None:
        action_oid = ObjectId()
        page = pages[page_key]
        action_rows.append(
            {
                "_id": action_oid,
                "project_id": project_id,
                "page_id": page["id"],
                "url": page["url"],
                "type": action_type,
                "target": {"page_id": page["id"], "url": page["url"]},
                "payload": deepcopy(payload),
                "fingerprint": _content_hash(f"{page['id']}|{action_type}|{payload}"),
                "rationale": rationale,
                "source": source,
                "source_rule": deepcopy(source_rule),
                "geo_score_context": deepcopy(geo_score_context),
                "status": status,
                "created_at": now - timedelta(days=age_days + 5),
                "updated_at": now - timedelta(days=age_days),
                "approved_at": now - timedelta(days=age_days) if status in {"APPROVED", "APPLIED"} else None,
                "applied_at": now - timedelta(days=max(age_days - 1, 0)) if status == "APPLIED" else None,
                "rejected_at": now - timedelta(days=age_days) if status == "REJECTED" else None,
            }
        )
        action_ids[key] = str(action_oid)

    add_action("home_meta", "home", "UPDATE_META_DESCRIPTION", "PROPOSED", {"current": "Shop washable rugs, modular shelving and home decor designed for busy households and small spaces.", "proposed": "Shop washable rugs, modular shelving and storage pieces designed for family homes, apartments and high-traffic living spaces."}, "Homepage message can target stronger family-home intent.", "audit_engine", {"code": "META_DESCRIPTION_LENGTH", "severity": "MEDIUM", "ease_of_fix": "EASY"}, age_days=2)
    add_action("rugs_title", "rugs_collection", "UPDATE_TITLE", "PROPOSED", {"current": "Living Room Rugs | Washable, Textured and Layered Styles", "proposed": "Living Room Rugs | Washable Area Rugs for Busy Family Homes"}, "Category demand is stronger around washable area rugs and family-home phrasing.", "audit_engine", {"code": "TITLE_WEAK", "severity": "HIGH", "ease_of_fix": "EASY"}, age_days=3)
    add_action("azure_alt", "azure_rug_product", "ADD_ALT_TEXT", "APPROVED", {"manual_only": False, "support_mode": "auto_supported", "count": 3, "display_count": 3, "summary": "3 linked gallery images are missing alt text. All 3 are mapped to WordPress media and ready for auto-apply.", "items": deepcopy(PAGE_BLUEPRINTS[2]["features"]["link_image_alt_gaps"]), "targets": [{"media_id": 9001, "img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-front.jpg", "current_alt": "", "proposed_alt": "Hand-Tufted Azure Rug front view", "resolved_by": "wp-image", "image_index": 0}, {"media_id": 9002, "img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-detail.jpg", "current_alt": "", "proposed_alt": "Close-up texture of the Hand-Tufted Azure Rug", "resolved_by": "wp-image", "image_index": 1}, {"media_id": 9003, "img_src": "https://www.novahome-living.com/wp-content/uploads/2026/02/azure-rug-room.jpg", "current_alt": "", "proposed_alt": "Hand-Tufted Azure Rug styled in a bright living room", "resolved_by": "source_url", "image_index": 2}]}, "Gallery images on a revenue-driving product page are missing descriptive alt text.", "audit_engine", {"code": "LINK_IMAGE_MISSING_ALT", "severity": "MEDIUM", "ease_of_fix": "EASY"}, age_days=1)
    add_action("azure_meta", "azure_rug_product", "UPDATE_META_DESCRIPTION", "PROPOSED", {"current": "A washable hand-tufted blue rug designed for busy living rooms, apartment layouts and pet-friendly homes.", "proposed": "Shop the Hand-Tufted Azure Rug, a washable blue area rug built for pet-friendly living rooms and apartment layouts."}, "The meta description should include the product name and a stronger action-oriented lead.", "audit_engine", {"code": "META_DESCRIPTION_WEAK", "severity": "MEDIUM", "ease_of_fix": "EASY"}, age_days=4)
    add_action("oak_title", "oak_shelf_product", "UPDATE_TITLE", "APPLIED", {"current": "Oak Wall Shelf Berlin", "proposed": "Oak Wall Shelf Berlin | Floating Storage for Small Spaces"}, "The updated title aligns better with small-space intent and improved click-through performance.", "audit_engine", {"code": "TITLE_LENGTH", "severity": "LOW", "ease_of_fix": "EASY"}, age_days=12)
    add_action("guide_faq", "washable_rug_guide", "ADD_FAQ_SCHEMA", "APPROVED", {"manual_only": True, "support_mode": "manual_only", "summary": "3 FAQ candidates generated from page content. Manual review required.", "faq_candidates": deepcopy(FAQ_GUIDE_CANDIDATES), "jsonld": _build_faq_jsonld(FAQ_GUIDE_CANDIDATES)}, "The guide answers recurring buyer questions but has no structured FAQ block yet.", "geo_analyzer", {"code": "ADD_FAQ_SCHEMA", "severity": "HIGH", "ease_of_fix": "MEDIUM"}, _geo_context(PAGE_BLUEPRINTS[4], "answer_first_score", 0.30), age_days=1)
    add_action("guide_citations", "washable_rug_guide", "ADD_CITATION_SOURCES", "PROPOSED", {"current": "No source-backed references are included.", "proposed": "Add 2 to 3 source-backed references on rug care, materials and sizing guidance."}, "Adding citations would strengthen trust and citation-readiness.", "geo_analyzer", {"code": "ADD_CITATION_SOURCES", "severity": "MEDIUM", "ease_of_fix": "MEDIUM"}, _geo_context(PAGE_BLUEPRINTS[4], "citation_readiness_score", 0.45), age_days=2)
    add_action("guide_tldr", "washable_rug_guide", "ADD_TLDR_SUMMARY", "PROPOSED", {"current": "No concise answer-first summary exists.", "proposed": "Add a 2-3 sentence TL;DR above the first heading covering size, material and rug-pad advice."}, "A short summary would lift direct-answer quality on this guide.", "geo_analyzer", {"code": "ADD_TLDR_SUMMARY", "severity": "MEDIUM", "ease_of_fix": "EASY"}, _geo_context(PAGE_BLUEPRINTS[4], "answer_first_score", 0.30), age_days=2)
    add_action("spring_meta", "spring_trends_blog", "UPDATE_META_DESCRIPTION", "APPLIED", {"current": "Spring 2026 interior color trends.", "proposed": "See the colors, materials and styling ideas shaping Spring 2026 interior trends across rugs, shelving and soft decor."}, "The revised description improved clarity and click intent on a high-impression blog page.", "audit_engine", {"code": "META_DESCRIPTION_OLD", "severity": "LOW", "ease_of_fix": "EASY"}, age_days=9)
    add_action("shipping_meta", "shipping_support", "UPDATE_META_DESCRIPTION", "REJECTED", {"current": "Learn about delivery windows, return eligibility and order support for NovaHome Living purchases.", "proposed": "Read NovaHome Living shipping timelines, return windows and support expectations before you place an order."}, "The proposal was rejected to preserve the existing support tone.", "audit_engine", {"code": "META_DESCRIPTION_REVIEW", "severity": "LOW", "ease_of_fix": "EASY"}, age_days=6)
    add_action("faq_page_schema", "faq_page", "ADD_FAQ_SCHEMA", "APPLIED", {"manual_only": True, "support_mode": "manual_only", "summary": "3 FAQ candidates generated from page content. Manual review required.", "faq_candidates": deepcopy(FAQ_PAGE_CANDIDATES), "jsonld": _build_faq_jsonld(FAQ_PAGE_CANDIDATES)}, "The FAQ page already uses the SmartGEO Companion render path.", "geo_analyzer", {"code": "ADD_FAQ_SCHEMA", "severity": "HIGH", "ease_of_fix": "MEDIUM"}, _geo_context(PAGE_BLUEPRINTS[7], "answer_first_score", 0.30), age_days=14)
    add_action("storage_title", "storage_collection", "UPDATE_TITLE", "APPROVED", {"current": "Storage Solutions for Small Homes | Shelving, Baskets and Entryway Pieces", "proposed": "Small Space Storage Solutions | Shelving, Baskets and Entryway Organization"}, "This collection can target stronger small-space storage phrasing before the next merch push.", "audit_engine", {"code": "TITLE_INTENT_GAP", "severity": "HIGH", "ease_of_fix": "EASY"}, age_days=1)
    add_action("small_space_meta", "small_space_blog", "UPDATE_META_DESCRIPTION", "APPROVED", {"current": "Practical storage ideas for apartments and compact homes with examples for entryways, living rooms and bedrooms.", "proposed": "12 practical small-space storage ideas for apartments, entryways and living rooms, with product picks and styling tips for 2026."}, "A stronger meta description can improve click-through on this high-impression blog post.", "audit_engine", {"code": "META_DESCRIPTION_WEAK", "severity": "MEDIUM", "ease_of_fix": "EASY"}, age_days=1)

    db["actions"].insert_many(action_rows)
    return action_ids


def _seed_crawl_data(db, project_id: str, pages: dict[str, dict[str, Any]]) -> None:
    now = utc_now()
    job_done = ObjectId()
    job_failed = ObjectId()
    db["crawl_jobs"].insert_many([
        {"_id": job_done, "project_id": project_id, "created_by_user_id": None, "status": "DONE", "strategy": "HYBRID", "config": {"strategy": "HYBRID", "max_urls_total": 120, "max_depth": 3, "concurrency": 4, "allow_subdomains": False, "respect_robots": True, "sitemap_only": False, "crawl_discovery_budget_ratio": 0.65, "mobile": False, "params_policy": {"mode": "allowlist", "allow_params": ["page", "paged"], "pagination_max": 10}}, "stats": {"discovered_total": 42, "queued_total": 42, "fetched_ok": 38, "failed": 2, "skipped": 2, "extracted_done": 38, "audits_done": 38, "actions_created": 21, "sitemap_discovered": 26, "crawl_discovered": 16, "missing_from_sitemap_count": 5, "not_crawlable_from_sitemap_count": 1, "noise_ratio": 0.08, "consecutive_fail": 0, "pending_collector_count": 0, "needs_collector": False, "collector_fetched": 0}, "created_at": now - timedelta(days=11), "updated_at": now - timedelta(days=11, minutes=-8), "started_at": now - timedelta(days=11, minutes=-1), "finished_at": now - timedelta(days=11, minutes=-9), "cancel_requested_at": None, "failure_reason": None},
        {"_id": job_failed, "project_id": project_id, "created_by_user_id": None, "status": "FAILED", "strategy": "HYBRID", "config": {"strategy": "HYBRID", "max_urls_total": 200, "max_depth": 4, "concurrency": 5, "allow_subdomains": False, "respect_robots": True, "sitemap_only": False, "crawl_discovery_budget_ratio": 0.7, "mobile": True, "params_policy": {"mode": "allowlist", "allow_params": ["page", "paged"], "pagination_max": 12}}, "stats": {"discovered_total": 17, "queued_total": 17, "fetched_ok": 9, "failed": 5, "skipped": 3, "extracted_done": 9, "audits_done": 9, "actions_created": 6, "sitemap_discovered": 10, "crawl_discovered": 7, "pending_collector_count": 2, "needs_collector": True, "collector_fetched": 0}, "created_at": now - timedelta(days=3), "updated_at": now - timedelta(days=3, minutes=-17), "started_at": now - timedelta(days=3, minutes=-2), "finished_at": now - timedelta(days=3, minutes=-17), "cancel_requested_at": None, "failure_reason": "Robots and anti-bot defenses blocked several category pages before collector fallback was enabled."},
    ])
    queue_rows = []
    for idx, page in enumerate(pages.values(), start=1):
        queue_rows.append({"job_id": str(job_done), "url": page["url"], "url_normalized": page["url"], "url_key": _content_hash(page["url"]), "state": "ACTIONED" if idx <= 6 else "AUDITED", "sources": ["SITEMAP"] if idx <= 6 else ["CRAWL"], "depth": 1 if idx <= 4 else 2, "attempts": 1, "priority": 100 - idx, "http_status": 200, "content_type": "text/html", "updated_at": now - timedelta(days=11, minutes=-idx)})
    queue_rows.extend([
        {"job_id": str(job_failed), "url": f"{DEMO_BASE_URL}/collections/outdoor-rugs?page=3", "url_normalized": normalize_url(f"{DEMO_BASE_URL}/collections/outdoor-rugs?page=3"), "url_key": _content_hash(f"{DEMO_BASE_URL}/collections/outdoor-rugs?page=3"), "state": "FAILED", "sources": ["CRAWL"], "depth": 2, "attempts": 3, "priority": 80, "http_status": 403, "content_type": "text/html", "error_code": "HTTP_403", "error_detail": "Blocked by anti-bot protection before collector fallback.", "updated_at": now - timedelta(days=3, minutes=-6)},
        {"job_id": str(job_failed), "url": f"{DEMO_BASE_URL}/products/linen-storage-basket", "url_normalized": normalize_url(f"{DEMO_BASE_URL}/products/linen-storage-basket"), "url_key": _content_hash(f"{DEMO_BASE_URL}/products/linen-storage-basket"), "state": "SKIPPED", "sources": ["SITEMAP"], "depth": 1, "attempts": 1, "priority": 76, "http_status": None, "content_type": None, "error_code": "ROBOTS_DISALLOW", "error_detail": "Skipped because the sitemap URL is blocked by robots rules.", "updated_at": now - timedelta(days=3, minutes=-8)},
    ])
    db["crawl_job_urls"].insert_many(queue_rows)


def _seed_executions(db, project_id: str, user_id: str, action_ids: dict[str, str], pages: dict[str, dict[str, Any]]) -> None:
    execution_rows = [
        {"project_id": project_id, "user_id": user_id, "action_id": action_ids["oak_title"], "page_id": pages["oak_shelf_product"]["id"], "url": pages["oak_shelf_product"]["url"], "cms_type": "wordpress", "cms_resource_type": "product", "cms_resource_id": "502", "action_type": "UPDATE_TITLE", "field": "title", "execution_key": _content_hash("oak-title-applied"), "status": "APPLIED", "dry_run": False, "before_snapshot": {"value": "Oak Wall Shelf Berlin", "remote_updated_at": _now_minus(13).isoformat(), "etag": None}, "after_snapshot": {"value": "Oak Wall Shelf Berlin | Floating Storage for Small Spaces", "remote_updated_at": pages["oak_shelf_product"]["updated_at"].isoformat()}, "rollback_safe": True, "rollback_conflict_reason": None, "rolled_back_at": None, "error_detail": None, "warning_detail": None, "attempts": 1, "started_at": _now_minus(12), "applied_at": _now_minus(12), "created_at": _now_minus(12), "updated_at": _now_minus(12)},
        {"project_id": project_id, "user_id": user_id, "action_id": action_ids["spring_meta"], "page_id": pages["spring_trends_blog"]["id"], "url": pages["spring_trends_blog"]["url"], "cms_type": "wordpress", "cms_resource_type": "post", "cms_resource_id": "702", "action_type": "UPDATE_META_DESCRIPTION", "field": "meta_description", "execution_key": _content_hash("spring-meta-applied"), "status": "APPLIED", "dry_run": False, "before_snapshot": {"value": "Spring 2026 interior color trends.", "remote_updated_at": _now_minus(10).isoformat(), "etag": None}, "after_snapshot": {"value": "See the colors, materials and styling ideas shaping Spring 2026 interior trends across rugs, shelving and soft decor.", "remote_updated_at": pages["spring_trends_blog"]["updated_at"].isoformat()}, "rollback_safe": True, "rollback_conflict_reason": None, "rolled_back_at": None, "error_detail": None, "warning_detail": "WordPress meta description fallback also updated the excerpt for compatibility.", "attempts": 1, "started_at": _now_minus(9), "applied_at": _now_minus(9), "created_at": _now_minus(9), "updated_at": _now_minus(9)},
        {"project_id": project_id, "user_id": user_id, "action_id": action_ids["faq_page_schema"], "page_id": pages["faq_page"]["id"], "url": pages["faq_page"]["url"], "cms_type": "wordpress", "cms_resource_type": "page", "cms_resource_id": "104", "action_type": "ADD_FAQ_SCHEMA", "field": "faq_schema", "execution_key": _content_hash("faq-page-applied"), "status": "APPLIED", "dry_run": False, "before_snapshot": {"enabled": False, "faq_candidates": [], "jsonld": None, "summary": "", "remote_updated_at": _now_minus(16).isoformat()}, "after_snapshot": {"enabled": True, "faq_candidates": deepcopy(FAQ_PAGE_CANDIDATES), "jsonld": _build_faq_jsonld(FAQ_PAGE_CANDIDATES), "summary": "3 FAQ items rendered via SmartGEO Companion.", "remote_updated_at": pages["faq_page"]["updated_at"].isoformat()}, "rollback_safe": True, "rollback_conflict_reason": None, "rolled_back_at": None, "error_detail": None, "warning_detail": None, "attempts": 1, "started_at": _now_minus(14), "applied_at": _now_minus(14), "created_at": _now_minus(14), "updated_at": _now_minus(14)},
        {"project_id": project_id, "user_id": user_id, "action_id": action_ids["shipping_meta"], "page_id": pages["shipping_support"]["id"], "url": pages["shipping_support"]["url"], "cms_type": "wordpress", "cms_resource_type": "page", "cms_resource_id": "103", "action_type": "UPDATE_META_DESCRIPTION", "field": "meta_description", "execution_key": _content_hash("shipping-meta-rollback"), "status": "ROLLED_BACK", "dry_run": False, "before_snapshot": {"value": "Learn about delivery windows, return eligibility and order support for NovaHome Living purchases.", "remote_updated_at": _now_minus(8).isoformat(), "etag": None}, "after_snapshot": {"value": "Learn about delivery windows, return eligibility and order support for NovaHome Living purchases.", "remote_updated_at": pages["shipping_support"]["updated_at"].isoformat()}, "rollback_safe": True, "rollback_conflict_reason": None, "rolled_back_at": _now_minus(7), "error_detail": None, "warning_detail": None, "attempts": 1, "started_at": _now_minus(8), "applied_at": _now_minus(8), "created_at": _now_minus(8), "updated_at": _now_minus(7)},
        {"project_id": project_id, "user_id": user_id, "action_id": action_ids["storage_title"], "page_id": pages["storage_collection"]["id"], "url": pages["storage_collection"]["url"], "cms_type": "wordpress", "cms_resource_type": "page", "cms_resource_id": "105", "action_type": "UPDATE_TITLE", "field": "title", "execution_key": _content_hash("storage-title-scheduled"), "status": "SCHEDULED", "dry_run": False, "before_snapshot": {"value": "Storage Solutions for Small Homes | Shelving, Baskets and Entryway Pieces", "remote_updated_at": _now_minus(1).isoformat(), "etag": None}, "after_snapshot": {"value": "Small Space Storage Solutions | Shelving, Baskets and Entryway Organization", "remote_updated_at": pages["storage_collection"]["updated_at"].isoformat()}, "rollback_safe": False, "rollback_conflict_reason": None, "rolled_back_at": None, "error_detail": None, "warning_detail": None, "attempts": 1, "started_at": None, "applied_at": None, "scheduled_at": utc_now() + timedelta(days=1, hours=3), "scheduled_payload": {"type": "UPDATE_TITLE", "proposed": "Small Space Storage Solutions | Shelving, Baskets and Entryway Organization"}, "created_at": _now_minus(1), "updated_at": _now_minus(1)},

    ]
    db["action_executions"].insert_many(execution_rows)


def seed_demo_account() -> dict[str, str]:
    if not ping():
        raise RuntimeError("MongoDB is not reachable on the configured connection")
    ensure_indexes()
    db = get_db()
    _clear_existing_demo(db)
    now = utc_now()
    user_oid = ObjectId()
    project_oid = ObjectId()
    user_id = str(user_oid)
    project_id = str(project_oid)

    db["users"].insert_one({"_id": user_oid, "name": DEMO_NAME, "email": DEMO_EMAIL, "password_hash": hash_password(DEMO_PASSWORD), "created_at": now, "updated_at": now})
    db["projects"].insert_one({"_id": project_oid, "name": DEMO_PROJECT_NAME, "base_url": normalize_url(DEMO_BASE_URL), "owner_user_id": user_id, "created_at": now, "updated_at": now, "is_demo": True, "demo_label": "Landing demo workspace"})

    pages, resources, media = _build_page_documents(project_id)
    db["pages"].insert_many([item["doc"] for item in pages.values()])
    _seed_features_audits_geo(db, project_id, pages)
    _seed_gsc(db, project_id, pages)
    _seed_connections(db, user_id, project_id, pages)
    _seed_demo_cms(db, resources, media)
    action_ids = _seed_actions(db, project_id, pages)
    _seed_crawl_data(db, project_id, pages)
    _seed_executions(db, project_id, user_id, action_ids, pages)

    return {"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "project_id": project_id, "base_url": normalize_url(DEMO_BASE_URL)}


if __name__ == "__main__":
    result = seed_demo_account()
    print("Demo account ready")
    print(f"email={result['email']}")
    print(f"password={result['password']}")
    print(f"project_id={result['project_id']}")
    print(f"base_url={result['base_url']}")
