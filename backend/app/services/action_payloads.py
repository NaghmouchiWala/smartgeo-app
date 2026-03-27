from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


_PUNCTUATION_RE = re.compile(r"[.!?,;:]")
_MIN_META_LENGTH = 55
_MAX_ALT_ACTION_ITEMS = 10
_MIN_ALT_AUTO_SUPPORT_RATIO = 0.5
_SEP_RE = re.compile(r"\s*[-|:–—]\s*")
_PROMO_SUFFIX_PATTERNS = [
    re.compile(
        r"\s*(?:[:|\-]\s*)?(?:au\s+meilleur\s+prix|meilleur\s+prix|prix\s+pas\s+cher|pas\s+chers?|best\s+price)s?\s*$",
        re.IGNORECASE,
    ),
]
_DANGLING_TITLE_WORDS = {
    "a",
    "an",
    "and",
    "au",
    "aux",
    "de",
    "des",
    "du",
    "en",
    "for",
    "le",
    "les",
    "meilleur",
    "meilleure",
    "or",
    "pas",
    "pour",
    "chez",
    "sur",
    "via",
    "the",
    "with",
}


def _brand_from_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = urlparse(url).netloc
        if not host:
            return None
        host = host.lower()
        if host.startswith("www."):
            host = host[4:]
        brand = host.split(".")[0].strip()
        return brand.capitalize() if brand else None
    except Exception:
        return None


def _truncate_words(text: str, max_len: int) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= max_len:
        return t
    cut = t[: max_len + 1]
    i = cut.rfind(" ")
    if i <= 0:
        return t[:max_len].strip()
    return cut[:i].strip()


def _clean_title_candidate(text: str | None) -> str | None:
    if not text:
        return None

    candidate = re.sub(r"\s+", " ", text).strip(" -|:;,")
    if not candidate:
        return None

    parts = candidate.split()
    while parts and parts[-1].lower() in _DANGLING_TITLE_WORDS:
        parts.pop()

    candidate = " ".join(parts).strip(" -|:;,")
    return candidate or None


def _strip_promotional_suffix(text: str, max_len: int) -> str | None:
    for pattern in _PROMO_SUFFIX_PATTERNS:
        candidate = _clean_title_candidate(pattern.sub("", text))
        if candidate and candidate != text and 15 <= len(candidate) <= max_len:
            return candidate
    return None


def _strip_brand_suffix(text: str, brand: str | None, max_len: int) -> str | None:
    if not brand:
        return None

    patterns = [
        re.compile(rf"\s+(?:chez|sur|via)\s+{re.escape(brand)}\s*$", re.IGNORECASE),
        re.compile(rf"\s*[-|:]\s*{re.escape(brand)}\s*$", re.IGNORECASE),
    ]
    for pattern in patterns:
        candidate = _clean_title_candidate(pattern.sub("", text))
        if candidate and candidate != text and 15 <= len(candidate) <= max_len:
            return candidate
    return None


def propose_title(current: str | None, url: str | None) -> str | None:
    if not current:
        return None

    t = re.sub(r"\s+", " ", current).strip()
    if not t:
        return None

    brand = _brand_from_url(url)

    if len(t) > 60:
        stripped = _strip_promotional_suffix(t, 60)
        if stripped:
            return stripped

        stripped_brand = _strip_brand_suffix(t, brand, 60)
        if stripped_brand:
            return stripped_brand

        for sep in [" | ", " - ", " -- ", " : "]:
            if sep in t:
                left = _clean_title_candidate(t.split(sep)[0].strip())
                if left and 15 <= len(left) <= 60:
                    return left

        truncated = _clean_title_candidate(_truncate_words(t, 60))
        return truncated if truncated and truncated != t else None

    if len(t) < 15:
        if brand and brand.lower() not in t.lower():
            candidate = f"{t} | {brand}"
            candidate = _clean_title_candidate(candidate if len(candidate) <= 60 else _truncate_words(candidate, 60))
            return candidate if candidate and candidate != t else None
        return None

    return None


def _clean_truncated_sentence(text: str) -> str:
    if not text:
        return text

    if text[-1] in ".!?":
        return text

    cut_at = next((i for i in range(len(text) - 1, -1, -1) if _PUNCTUATION_RE.search(text[i])), -1)

    if cut_at != -1:
        text = text[: cut_at + 1]
    elif " " in text:
        text = text.rsplit(" ", 1)[0]

    text = text.rstrip(" ,;:")
    if text and text[-1] not in ".!?":
        text += "."

    return text


def _normalized_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().lower()


def _has_repetition(text: str) -> bool:
    """Detect repeated segments in a candidate meta description.

    Catches patterns like 'Product comparison - ExampleShop - Product comparison'.
    """
    parts = [p.strip().lower() for p in _SEP_RE.split(text) if p.strip()]
    return len(parts) != len(set(parts))


_VERB_HINT_RE = re.compile(
    r"\b(?:connectez|identifi|inscri|créer|créez|register|sign|log\s*in|mot\s+de\s+passe|"
    r"compare|comparez|comparer|ajouter|supprimer|modifier|valider|confirmer|réinitialiser)\b",
    re.IGNORECASE,
)


def _primary_lang(html_lang: str | None) -> str | None:
    value = re.sub(r"[_\s]+", "-", (html_lang or "").strip().lower())
    if not value:
        return None
    return value.split("-", 1)[0] or None


def _descriptive_meta_sentence(base: str, brand: str, lang: str | None) -> str | None:
    base_lower = base.lower()
    brand_lower = brand.lower()

    if lang == "fr":
        brand_phrase = f" chez {brand}" if brand_lower not in base_lower else ""
        return (
            f"Découvrez notre sélection de {base}{brand_phrase}. "
            "Comparez les options et trouvez le bon choix."
        )

    if lang == "en":
        brand_phrase = f" at {brand}" if brand_lower not in base_lower else ""
        return (
            f"Explore our selection of {base}{brand_phrase}. "
            "Compare options and find the right choice."
        )

    return None


def _describe_page(
    h1: str | None,
    title: str | None,
    brand: str | None,
    html_lang: str | None = None,
) -> str | None:
    """Build a descriptive sentence from h1/title when no meta description exists.

    Uses a descriptive template for short noun-phrase-like headings on supported
    languages and a simple brand suffix for everything else.
    """
    base = (h1 or title or "").strip()
    if not base:
        return None

    base_lower = base.lower()
    brand_suffix = f" - {brand}" if brand and brand.lower() not in base_lower else ""
    primary_lang = _primary_lang(html_lang)

    words = base.split()
    has_verb = bool(_VERB_HINT_RE.search(base_lower))
    is_short_noun_phrase = (
        len(words) <= 6
        and not base_lower.endswith((".", "!", "?"))
        and not has_verb
    )

    if is_short_noun_phrase and brand:
        candidate = _descriptive_meta_sentence(base, brand, primary_lang)
        if candidate:
            candidate = re.sub(r"\s+", " ", candidate).strip()
            if len(candidate) <= 160:
                return candidate

    candidate = f"{base}{brand_suffix}"
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if len(candidate) > 160:
        candidate = _truncate_words(candidate, 160)
    return candidate


def propose_meta_description(
    current: str | None,
    title: str | None,
    h1: str | None,
    url: str | None,
    html_lang: str | None = None,
) -> str | None:
    brand = _brand_from_url(url)

    if current:
        d = re.sub(r"\s+", " ", current).strip()
        if len(d) > 160:
            raw = _truncate_words(d, 160)
            return _clean_truncated_sentence(raw)
        if len(d) < 50:
            suffix = title or h1 or brand
            d_norm = _normalized_text(d)
            suffix_norm = _normalized_text(suffix)
            if (
                suffix
                and suffix.lower() not in d.lower()
                and d_norm
                and suffix_norm
                and d_norm not in suffix_norm
                and suffix_norm not in d_norm
            ):
                candidate = f"{d} - {suffix}"
                candidate = re.sub(r"\s+", " ", candidate).strip()
                if not _has_repetition(candidate):
                    candidate = _truncate_words(candidate, 160)
                    if len(candidate) >= _MIN_META_LENGTH:
                        return candidate

            descriptive = _describe_page(h1, title, brand, html_lang)
            if descriptive and descriptive.strip() != d and len(descriptive) >= _MIN_META_LENGTH:
                return descriptive
            return d
        return d

    return _describe_page(h1, title, brand, html_lang)


def _looks_like_wordpress_media_source(src: str | None) -> bool:
    value = (src or "").lower()
    return "/wp-content/uploads/" in value


def _build_add_alt_text_payload(features: dict[str, Any]) -> dict[str, Any]:
    gaps = features.get("link_image_alt_gaps") or []
    if not isinstance(gaps, list):
        gaps = []

    total_count = int(features.get("links_images_missing_alt") or len(gaps) or 0)
    if total_count <= 0:
        return {}

    normalized_items: list[dict[str, Any]] = []
    suggested_count = 0
    auto_targets: list[dict[str, Any]] = []

    for item in gaps:
        if not isinstance(item, dict):
            continue
        raw_alt = str(item.get("suggested_alt") or "").strip()
        suggested_alt = raw_alt if _normalized_text(raw_alt) else None
        if suggested_alt:
            suggested_count += 1

        normalized_item = {
            "img_src": item.get("img_src"),
            "link_href": item.get("link_href"),
            "anchor_text": item.get("anchor_text"),
            "context_text": item.get("context_text"),
            "img_alt": item.get("img_alt"),
            "suggested_alt": suggested_alt,
            "image_index": int(item.get("image_index") or 0),
        }
        normalized_items.append(normalized_item)

        wp_media_id = item.get("wp_media_id")
        img_src = item.get("img_src")
        if suggested_alt and (wp_media_id or _looks_like_wordpress_media_source(img_src)):
            auto_targets.append(
                {
                    "media_id": str(wp_media_id) if wp_media_id else None,
                    "img_src": img_src,
                    "current_alt": item.get("img_alt"),
                    "proposed_alt": suggested_alt,
                    "resolved_by": "wp-image-class" if wp_media_id else "source_url",
                    "image_index": int(item.get("image_index") or 0),
                }
            )

    display_items = normalized_items[:_MAX_ALT_ACTION_ITEMS]
    if not display_items:
        return {}

    inspected_count = len(normalized_items)
    auto_support_ratio = (len(auto_targets) / max(inspected_count, 1))
    support_mode = "auto_supported" if auto_support_ratio >= _MIN_ALT_AUTO_SUPPORT_RATIO else "manual_only"
    manual_only = support_mode != "auto_supported"
    hidden_count = max(total_count - len(display_items), 0)

    summary = f"{total_count} linked image"
    summary += "s are" if total_count != 1 else " is"
    summary += f" missing alt text; {suggested_count} suggestion"
    summary += "s were" if suggested_count != 1 else " was"
    summary += " generated for review."
    if hidden_count > 0:
        summary += f" Showing {len(display_items)} example"
        summary += "s" if len(display_items) != 1 else ""
        summary += "."

    payload: dict[str, Any] = {
        "manual_only": manual_only,
        "support_mode": support_mode,
        "count": total_count,
        "display_count": len(display_items),
        "items": display_items,
        "summary": summary,
    }
    if support_mode == "auto_supported":
        payload["targets"] = auto_targets
    return payload


def build_action_payload(action_type: str, features: dict[str, Any]) -> dict[str, Any]:
    url = features.get("url")

    if action_type == "UPDATE_TITLE":
        current = features.get("title")
        proposed = propose_title(current=current, url=url)
        if not proposed or proposed == current:
            return {}
        return {"current": current, "proposed": proposed}

    if action_type == "UPDATE_META_DESCRIPTION":
        current = features.get("meta_description")
        proposed = propose_meta_description(
            current=current,
            title=features.get("title"),
            h1=features.get("h1"),
            url=url,
            html_lang=features.get("html_lang"),
        )
        if not proposed:
            return {}
        if proposed == (current or "").strip():
            return {}
        if len(proposed) < _MIN_META_LENGTH:
            return {}
        return {"current": current, "proposed": proposed}

    if action_type == "SET_CANONICAL":
        current = features.get("canonical")
        proposed = url
        return {"current": current, "proposed": proposed}

    if action_type == "ADD_ALT_TEXT":
        return _build_add_alt_text_payload(features)

    if action_type == "ADD_H1":
        title = (features.get("title") or "").strip()
        proposed: str | None
        if title:
            proposed = re.split(r"\s(?:-|--|\|)\s", title, maxsplit=1)[0].strip()
        else:
            proposed = None

        if proposed and len(proposed) > 80:
            proposed = proposed[:80].rsplit(" ", 1)[0]

        return {"proposed": proposed}

    return {}
