from __future__ import annotations

from typing import Any

from app.services.fact_bank import build_fact_bank, strong_fact_values


def _first_text(features: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = features.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if value not in (None, "") and not isinstance(value, (dict, list)):
            return str(value).strip()
    return None


def _fact_source(fact_bank: dict[str, Any], field: str) -> dict[str, str] | None:
    facts = fact_bank.get("facts") if isinstance(fact_bank, dict) else {}
    fact = facts.get(field) if isinstance(facts, dict) else None
    if not isinstance(fact, dict):
        return None
    return {
        "field": field,
        "source": str(fact.get("source") or "unknown"),
        "confidence": str(fact.get("confidence") or "unknown"),
    }


def _record_field_source(
    field_sources: dict[str, dict[str, str]],
    schema_field: str,
    fact_bank: dict[str, Any],
    fact_field: str,
) -> None:
    source = _fact_source(fact_bank, fact_field)
    if source:
        field_sources[schema_field] = source


def build_product_jsonld_preview(*, features: dict[str, Any]) -> dict[str, Any]:
    """Build a conservative Product/Offer JSON-LD preview from verified page and read-only CMS facts."""
    fact_bank = features.get("fact_bank") if isinstance(features.get("fact_bank"), dict) else build_fact_bank(features)
    facts = strong_fact_values(fact_bank)
    name = _first_text(facts, "product_name") or _first_text(features, "title", "h1")
    image = _first_text(features, "primary_image_url", "og_image", "twitter_image")
    price = _first_text(facts, "price")
    currency = _first_text(facts, "price_currency")
    availability = _first_text(facts, "availability")
    brand = _first_text(facts, "brand")
    sku = _first_text(facts, "sku")
    gtin = _first_text(facts, "gtin")
    url = _first_text(features, "url")

    blockers: list[str] = []
    included_fields: list[str] = []
    excluded_fields: list[dict[str, str]] = []
    field_sources: dict[str, dict[str, str]] = {}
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
    if not gtin:
        excluded_fields.append({"field": "Product.gtin", "reason": "GTIN is never inferred without a verified product identifier."})
    excluded_fields.extend(
        [
            {"field": "AggregateRating", "reason": "Ratings are never inferred without trusted review data."},
            {"field": "Review", "reason": "Reviews are never inferred without trusted review data."},
        ]
    )

    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
    }
    if name:
        payload["name"] = name
        included_fields.append("Product.name")
        _record_field_source(field_sources, "Product.name", fact_bank, "product_name")
    if image:
        payload["image"] = [image]
        included_fields.append("Product.image")
    if brand:
        payload["brand"] = {"@type": "Brand", "name": brand}
        included_fields.append("Product.brand")
        _record_field_source(field_sources, "Product.brand", fact_bank, "brand")
    if sku:
        payload["sku"] = sku
        included_fields.append("Product.sku")
        _record_field_source(field_sources, "Product.sku", fact_bank, "sku")
    if gtin:
        payload["gtin"] = gtin
        included_fields.append("Product.gtin")
        _record_field_source(field_sources, "Product.gtin", fact_bank, "gtin")

    offer: dict[str, Any] = {"@type": "Offer"}
    if url:
        offer["url"] = url
        included_fields.append("Offer.url")
    if price:
        offer["price"] = price
        included_fields.append("Offer.price")
        _record_field_source(field_sources, "Offer.price", fact_bank, "price")
    if currency:
        offer["priceCurrency"] = currency
        included_fields.append("Offer.priceCurrency")
        _record_field_source(field_sources, "Offer.priceCurrency", fact_bank, "price_currency")
    if availability:
        offer["availability"] = availability if availability.startswith("http") else f"https://schema.org/{availability}"
        included_fields.append("Offer.availability")
        _record_field_source(field_sources, "Offer.availability", fact_bank, "availability")
    if len(offer) > 1:
        payload["offers"] = offer

    review_state = "ready_for_schema_review" if not blockers else "needs_verified_product_data"
    offer_preview_available = bool(price and currency)
    # Full means the preview has the core Offer fields we can verify today.
    # It never means Product Schema can be written or published.
    offer_preview_full = bool(price and currency and availability)
    offer_fields_partial = bool((price or currency or availability) and not offer_preview_available)

    return {
        "jsonld": payload,
        "publishable": False,
        "preview_only": True,
        "write_path_available": False,
        "schema_write_ready": False,
        "offer_preview_available": offer_preview_available,
        "offer_preview_full": offer_preview_full,
        "offer_fields_verified": offer_preview_available,
        "offer_fields_partial": offer_fields_partial,
        "blockers": blockers,
        "review_state": review_state,
        "included_fields": included_fields,
        "excluded_fields": excluded_fields,
        "field_sources": field_sources,
        "source": "verified_product_signals",
    }
