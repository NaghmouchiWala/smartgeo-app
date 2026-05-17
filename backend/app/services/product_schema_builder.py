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
    included_fields: list[str] = []
    excluded_fields: list[dict[str, str]] = []
    if not name:
        blockers.append("missing_visible_product_name")
    if not price:
        blockers.append("missing_visible_price")
        excluded_fields.append({"field": "Offer.price", "reason": "Price was not verified from visible or CMS facts."})
    if not currency:
        blockers.append("missing_visible_currency")
        excluded_fields.append({"field": "Offer.priceCurrency", "reason": "Currency was not verified from visible or CMS facts."})
    if not availability:
        excluded_fields.append({"field": "Offer.availability", "reason": "Availability was not verified from visible or CMS facts."})
    if not brand:
        excluded_fields.append({"field": "Product.brand", "reason": "Brand was not verified from trusted product facts."})
    if not sku:
        excluded_fields.append({"field": "Product.sku", "reason": "SKU was not verified from trusted product facts."})
    excluded_fields.extend(
        [
            {"field": "AggregateRating", "reason": "Ratings are never inferred without trusted review data."},
            {"field": "Review", "reason": "Reviews are never inferred without trusted review data."},
            {"field": "gtin", "reason": "GTIN is never inferred without a verified product identifier."},
        ]
    )

    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
    }
    if name:
        payload["name"] = name
        included_fields.append("Product.name")
    if image:
        payload["image"] = [image]
        included_fields.append("Product.image")
    if brand:
        payload["brand"] = {"@type": "Brand", "name": brand}
        included_fields.append("Product.brand")
    if sku:
        payload["sku"] = sku
        included_fields.append("Product.sku")

    offer: dict[str, Any] = {"@type": "Offer"}
    if url:
        offer["url"] = url
        included_fields.append("Offer.url")
    if price:
        offer["price"] = price
        included_fields.append("Offer.price")
    if currency:
        offer["priceCurrency"] = currency
        included_fields.append("Offer.priceCurrency")
    if availability:
        offer["availability"] = availability if availability.startswith("http") else f"https://schema.org/{availability}"
        included_fields.append("Offer.availability")
    if len(offer) > 1:
        payload["offers"] = offer

    review_state = "ready_for_schema_review" if not blockers else "needs_verified_product_data"

    return {
        "jsonld": payload,
        "publishable": False,
        "preview_only": True,
        "blockers": blockers,
        "review_state": review_state,
        "included_fields": included_fields,
        "excluded_fields": excluded_fields,
        "source": "verified_product_signals",
    }
