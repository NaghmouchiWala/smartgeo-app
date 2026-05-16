from __future__ import annotations

from typing import Any

from app.services.fact_bank import strong_fact_values


def _first_text(features: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = features.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value not in (None, "") and not isinstance(value, (dict, list)):
            return str(value).strip()
    return None


def build_product_jsonld_preview(*, features: dict[str, Any]) -> dict[str, Any]:
    """Build a conservative Product/Offer JSON-LD preview from verified page and read-only CMS facts."""
    facts = strong_fact_values(features.get("fact_bank") if isinstance(features.get("fact_bank"), dict) else {})
    name = _first_text(features, "title", "h1")
    image = _first_text(features, "primary_image_url", "og_image", "twitter_image")
    price = _first_text(features, "price_value", "price") or _first_text(facts, "price")
    currency = _first_text(features, "price_currency", "currency") or _first_text(facts, "price_currency")
    availability = _first_text(features, "availability") or _first_text(facts, "availability")
    brand = _first_text(features, "brand")
    sku = _first_text(features, "sku")
    url = _first_text(features, "url")

    blockers: list[str] = []
    if not name:
        blockers.append("missing_visible_product_name")
    if not price:
        blockers.append("missing_visible_price")
    if not currency:
        blockers.append("missing_visible_currency")

    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
    }
    if name:
        payload["name"] = name
    if image:
        payload["image"] = [image]
    if brand:
        payload["brand"] = {"@type": "Brand", "name": brand}
    if sku:
        payload["sku"] = sku

    offer: dict[str, Any] = {"@type": "Offer"}
    if url:
        offer["url"] = url
    if price:
        offer["price"] = price
    if currency:
        offer["priceCurrency"] = currency
    if availability:
        offer["availability"] = availability if availability.startswith("http") else f"https://schema.org/{availability}"
    if len(offer) > 1:
        payload["offers"] = offer

    return {
        "jsonld": payload,
        "publishable": False,
        "preview_only": True,
        "blockers": blockers,
        "source": "verified_product_signals",
    }
