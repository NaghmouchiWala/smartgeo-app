from __future__ import annotations

import re
from typing import Any, Literal, TypedDict


PageType = Literal["product", "category", "article", "guide", "support", "landing", "utility", "other"]

PAGE_TYPE_VALUES: set[str] = {
    "product",
    "category",
    "article",
    "guide",
    "support",
    "landing",
    "utility",
    "other",
}


class PageTypeDetails(TypedDict):
    page_type: PageType
    source: str
    confirmed: bool


_JSONLD_PAGE_TYPE_MAP: dict[str, tuple[PageType, bool]] = {
    "product": ("product", True),
    "offer": ("product", True),
    "itempage": ("product", True),
    "collectionpage": ("category", True),
    "searchresultspage": ("category", True),
    "article": ("article", True),
    "blogposting": ("article", True),
    "newsarticle": ("article", True),
    "technicalarticle": ("guide", True),
    "howto": ("guide", True),
    "faqpage": ("support", True),
    "qapage": ("support", True),
    "question": ("support", True),
    "contactpage": ("support", True),
    "aboutpage": ("support", True),
    "webpage": ("landing", False),
}

_JSONLD_SPECIFICITY: dict[str, int] = {
    "product": 100,
    "offer": 95,
    "itempage": 90,
    "collectionpage": 80,
    "searchresultspage": 75,
    "article": 70,
    "blogposting": 70,
    "newsarticle": 70,
    "technicalarticle": 68,
    "howto": 68,
    "faqpage": 65,
    "qapage": 65,
    "question": 60,
    "contactpage": 55,
    "aboutpage": 55,
    "webpage": 10,
}

_CMS_RESOURCE_TYPE_MAP: dict[str, tuple[PageType, bool]] = {
    "product": ("product", True),
    "collection": ("category", True),
    "category": ("category", True),
    "post": ("article", True),
    "article": ("article", True),
    "blog": ("article", True),
    "page": ("other", False),
}

_NLP_INTENT_PAGE_TYPE_MAP: dict[str, PageType] = {
    "product": "product",
    "category": "category",
    "blog": "article",
    "guide": "guide",
    "faq": "support",
    "support": "support",
    "other": "other",
}

_UTILITY_URL_MARKERS = (
    "/login",
    "/signin",
    "/sign-in",
    "/signup",
    "/sign-up",
    "/register",
    "/logout",
    "/account",
    "/my-account",
    "/myaccount",
    "/mon-compte",
    "/password",
    "/reset-password",
    "/lost-password",
    "/order",
    "/orders",
    "/panier",
    "/cart",
    "/checkout",
    "/wishlist",
    "/search",
    "/vendor",
    "/seller",
    "/become-a-vendor",
    "/privacy",
    "/terms",
    "/conditions",
    "/mentions-legales",
    "/cgv",
)
_SUPPORT_URL_MARKERS = ("/faq", "/help", "/aide", "/support", "/contact", "/sav")
_GUIDE_URL_MARKERS = ("/guide", "/how-to", "/tutorial", "/conseils", "/learn")
_ARTICLE_URL_MARKERS = ("/blog", "/article", "/news", "/post")
_CATEGORY_URL_MARKERS = ("/category", "/categorie", "/collection", "/collections", "/catalog", "/shop")
_PRODUCT_URL_MARKERS = ("/product", "/produit", "/products", "/p/")
_LANDING_URL_MARKERS = ("/landing", "/lp/", "/offer", "/pricing", "/demo")

_LANDING_TITLE_HINTS = (
    "demo",
    "pricing",
    "tarif",
    "essai",
    "trial",
    "solution",
    "services",
    "service",
)
_EMAIL_SUBJECT_PREFIX_RE = re.compile(r"^\s*(?:re|fw|fwd)\s*:\s*", re.IGNORECASE)
_UTILITY_TITLE_PATTERNS = (
    re.compile(r"\b(?:votre|your)\s+commande\b", re.IGNORECASE),
    re.compile(r"\b(?:order\s+confirmation|confirmation\s+de\s+commande)\b", re.IGNORECASE),
    re.compile(r"\b(?:order\s+shipped|commande\s+exp[ée]di[ée]e)\b", re.IGNORECASE),
    re.compile(r"\b(?:tracking\s+(?:number|details?)|suivi\s+de\s+commande)\b", re.IGNORECASE),
    re.compile(r"\b(?:invoice|facture)\s*(?:#|n[°o])\s*\w+", re.IGNORECASE),
    re.compile(r"\b(?:payment|paiement)\s+(?:confirmation|confirmed|accept[ée])\b", re.IGNORECASE),
)


def _normalized_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_jsonld_type(value: Any) -> str:
    text = _normalized_text(value)
    if not text:
        return ""
    for prefix in ("https://schema.org/", "http://schema.org/"):
        if text.lower().startswith(prefix):
            text = text[len(prefix) :]
            break
    if ":" in text:
        text = text.rsplit(":", 1)[-1]
    return text.lower()


def _match_url_markers(url: str, markers: tuple[str, ...]) -> bool:
    lowered = _normalized_text(url).lower()
    return any(marker in lowered for marker in markers)


def _best_jsonld_page_type(raw_types: Any) -> tuple[PageType, bool, str] | None:
    best: tuple[int, PageType, bool, str] | None = None
    for raw in raw_types or []:
        normalized = _normalize_jsonld_type(raw)
        mapped = _JSONLD_PAGE_TYPE_MAP.get(normalized)
        if not mapped:
            continue
        priority = _JSONLD_SPECIFICITY.get(normalized, 0)
        page_type, confirmed = mapped
        candidate = (priority, page_type, confirmed, normalized)
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        return None
    _priority, page_type, confirmed, normalized = best
    return page_type, confirmed, normalized


def _word_count(features: dict[str, Any], nlp_signals: dict[str, Any] | None) -> int:
    raw = (nlp_signals or {}).get("word_count")
    if raw is None:
        raw = features.get("word_count")
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0


def infer_page_type_details(
    features: dict[str, Any],
    cms_mapping: dict[str, Any] | None = None,
    nlp_signals: dict[str, Any] | None = None,
) -> PageTypeDetails:
    explicit = str(features.get("page_type") or "").strip().lower()
    if explicit in PAGE_TYPE_VALUES:
        source = str(features.get("page_type_source") or "features").strip() or "features"
        confirmed = bool(features.get("page_type_confirmed"))
        if source in {"jsonld", "cms_mapping"}:
            confirmed = True
        return {"page_type": explicit, "source": source, "confirmed": confirmed}

    cms_resource_type = str((cms_mapping or {}).get("cms_resource_type") or features.get("cms_resource_type") or "").strip().lower()
    if cms_resource_type in _CMS_RESOURCE_TYPE_MAP:
        page_type, confirmed = _CMS_RESOURCE_TYPE_MAP[cms_resource_type]
        if confirmed:
            return {"page_type": page_type, "source": "cms_mapping", "confirmed": True}

    url = str(features.get("url") or "")
    if _match_url_markers(url, _UTILITY_URL_MARKERS):
        return {"page_type": "utility", "source": "url", "confirmed": False}

    jsonld_best = _best_jsonld_page_type(features.get("jsonld_types"))
    if jsonld_best is not None and jsonld_best[2] != "webpage":
        page_type, confirmed, _normalized = jsonld_best
        return {"page_type": page_type, "source": "jsonld", "confirmed": confirmed}

    if _match_url_markers(url, _SUPPORT_URL_MARKERS):
        return {"page_type": "support", "source": "url", "confirmed": False}
    if _match_url_markers(url, _GUIDE_URL_MARKERS):
        return {"page_type": "guide", "source": "url", "confirmed": False}
    if _match_url_markers(url, _ARTICLE_URL_MARKERS):
        return {"page_type": "article", "source": "url", "confirmed": False}
    if _match_url_markers(url, _PRODUCT_URL_MARKERS):
        return {"page_type": "product", "source": "url", "confirmed": False}
    if _match_url_markers(url, _CATEGORY_URL_MARKERS):
        return {"page_type": "category", "source": "url", "confirmed": False}
    if _match_url_markers(url, _LANDING_URL_MARKERS):
        return {"page_type": "landing", "source": "url", "confirmed": False}

    if jsonld_best is not None:
        page_type, confirmed, _normalized = jsonld_best
        return {"page_type": page_type, "source": "jsonld", "confirmed": confirmed}

    title = _normalized_text(features.get("title") or features.get("h1")).lower()
    if title:
        if _EMAIL_SUBJECT_PREFIX_RE.match(title):
            return {"page_type": "utility", "source": "title", "confirmed": False}
        if any(pattern.search(title) for pattern in _UTILITY_TITLE_PATTERNS):
            return {"page_type": "utility", "source": "title", "confirmed": False}

    intent = str((nlp_signals or {}).get("intent") or features.get("intent") or "").strip().lower()
    mapped = _NLP_INTENT_PAGE_TYPE_MAP.get(intent)
    if mapped and mapped != "other":
        return {"page_type": mapped, "source": "nlp_intent", "confirmed": False}

    if any(marker in title for marker in _LANDING_TITLE_HINTS):
        return {"page_type": "landing", "source": "title", "confirmed": False}

    word_count = _word_count(features, nlp_signals)
    h2_count = int(features.get("h2_count") or 0)
    h3_count = int(features.get("h3_count") or 0)

    if cms_resource_type == "page":
        if word_count >= 600 and h2_count >= 2:
            return {"page_type": "guide", "source": "structure", "confirmed": False}
        if word_count <= 180:
            return {"page_type": "landing", "source": "structure", "confirmed": False}

    if word_count >= 700 and h2_count + h3_count >= 4:
        return {"page_type": "guide", "source": "structure", "confirmed": False}

    return {"page_type": "other", "source": "fallback", "confirmed": False}


def infer_page_type(
    features: dict[str, Any],
    cms_mapping: dict[str, Any] | None = None,
    nlp_signals: dict[str, Any] | None = None,
) -> PageType:
    return infer_page_type_details(features=features, cms_mapping=cms_mapping, nlp_signals=nlp_signals)["page_type"]


def page_type_confidence(details: dict[str, Any]) -> float:
    source = str(details.get("source") or "").strip()
    page_type = str(details.get("page_type") or "").strip()
    if bool(details.get("confirmed")):
        return 1.0
    if source == "url" and page_type in {"product", "category"}:
        return 0.82
    if source == "url":
        return 0.72
    if source == "title":
        return 0.68
    if source in {"nlp_intent", "structure"}:
        return 0.55
    if source == "jsonld":
        return 0.5
    return 0.35
