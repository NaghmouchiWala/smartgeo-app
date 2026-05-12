from __future__ import annotations

import re
from urllib.parse import urlparse


_UTILITY_PATH_TOKENS = {
    "account",
    "cart",
    "category",
    "checkout",
    "compte",
    "connexion",
    "identifiant",
    "liste-de-souhait",
    "login",
    "mon-compte",
    "panier",
    "register",
    "reset-password",
    "sign-in",
    "sign-up",
    "signin",
    "signup",
    "wishlist",
    "wishlists",
    "compare",
    "comparison",
    "comparaison",
    "comparaisons",
    "comparateur",
    "comparateurs",
    "blog",
    "blog-2",
    "home-mobile-with-ajax",
    "home-with-ajax",
    "page-d-exemple",
    "shop",
    "shop-2",
    "shop-3",
    "shop-carousel",
    "store-listing",
    "tag",
    "your-recent-viewed",
}

_UTILITY_COMPOUND_RE = re.compile(
    r"^(?:my|user|account|product|products|produit|produits)?"
    r"(?:wishlist|wishlists|compare|comparison|comparaison|comparaisons|comparateur|comparateurs)$"
)


def _normalize_segment(segment: str) -> str:
    normalized = re.sub(r"[^a-z0-9-]+", "-", (segment or "").strip().lower())
    normalized = re.sub(r"-+", "-", normalized).strip("-")
    return normalized


def _looks_like_utility_segment(segment: str) -> bool:
    normalized = _normalize_segment(segment)
    if not normalized:
        return False
    if normalized in _UTILITY_PATH_TOKENS:
        return True
    compact = normalized.replace("-", "")
    return bool(_UTILITY_COMPOUND_RE.fullmatch(compact))


def should_suppress_action_recommendations(url: str | None) -> bool:
    if not url:
        return False
    try:
        path = (urlparse(url).path or "").lower()
    except Exception:
        path = str(url).lower()
    segments = [_normalize_segment(segment) for segment in path.strip("/").split("/") if segment]
    if len(segments) >= 3 and segments[0].isdigit() and segments[1].isdigit() and segments[2].isdigit():
        return True
    return any(_looks_like_utility_segment(segment) for segment in segments)
