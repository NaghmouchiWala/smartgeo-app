from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlparse

from app.services.page_type_inference import infer_page_type
from app.services.recommendation_gate import lost_protected_title_tokens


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
_DROPPABLE_SUFFIX_MARKERS = {
    "boutique",
    "marketplace",
    "official",
    "officiel",
    "shop",
    "store",
}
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
_TITLE_TOKEN_STOPWORDS = _DANGLING_TITLE_WORDS | {
    "blog",
    "complete",
    "complet",
    "guide",
    "marketplace",
    "official",
    "officiel",
    "review",
    "reviews",
    "shop",
    "store",
}
_GENERIC_H1_SUFFIX_MARKERS = _DROPPABLE_SUFFIX_MARKERS | {"blog", "news"}
_TITLE_MAX_LEN_BY_PAGE_TYPE = {
    "product": 75,
    "category": 70,
    "landing": 65,
    "article": 65,
    "guide": 65,
    "support": 65,
    "other": 60,
    "utility": 60,
}
_TITLE_THRESHOLD_KEYS_BY_PAGE_TYPE = {
    "product": "title_max_len_product",
    "category": "title_max_len_category",
    "landing": "title_max_len_landing",
    "article": "title_max_len_article",
    "guide": "title_max_len_guide",
    "support": "title_max_len_support",
    "other": "title_max_len_other",
    "utility": "title_max_len_other",
}
_META_TEMPLATE_KEYS_BY_PAGE_TYPE = {
    "product": "product",
    "category": "category",
    "landing": "landing",
    "article": "article",
    "guide": "guide",
    "support": "support",
    "other": "category",
    "utility": "support",
}
_DEFAULT_META_MAX_LENGTH = 160
_SUPPORT_MULTI_TOPIC_MARKERS = {
    "account",
    "billing",
    "delivery",
    "livraison",
    "order",
    "orders",
    "paiement",
    "password",
    "payment",
    "returns",
    "shipping",
}
_LANDING_REJECT_MARKERS = {"blog", "news", "support", "help", "faq", "guide", "account", "delivery", "billing"}
_EMAIL_SUBJECT_PREFIX_RE = re.compile(r"^\s*(?:re|fw|fwd)\s*:\s*", re.IGNORECASE)
_TITLE_SIGNAL_PHRASE_MIN_LEN = 3
_TITLE_CHANGE_CLASS_CLEANUP_ONLY = "cleanup_only"
_TITLE_CHANGE_CLASS_COMPRESSION = "compression"
_TITLE_CHANGE_CLASS_SEMANTIC = "semantic_enrichment"
_TRANSACTIONAL_TITLE_PATTERNS = (
    re.compile(r"\b(?:votre|your)\s+commande\b", re.IGNORECASE),
    re.compile(r"\b(?:order\s+confirmation|confirmation\s+de\s+commande)\b", re.IGNORECASE),
    re.compile(r"\b(?:order\s+shipped|commande\s+exp[ée]di[ée]e)\b", re.IGNORECASE),
    re.compile(r"\b(?:tracking\s+(?:number|details?)|suivi\s+de\s+commande)\b", re.IGNORECASE),
    re.compile(r"\b(?:invoice|facture)\s*(?:#|n[°o])\s*\w+", re.IGNORECASE),
    re.compile(r"\b(?:payment|paiement)\s+(?:confirmation|confirmed|accept[ée])\b", re.IGNORECASE),
)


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


def _title_from_url_slug(url: str | None, brand: str | None = None, max_len: int = 60) -> str | None:
    """Derive a human-readable title from the last URL path segment.

    Converts slugs like 'apple-macbook-air-m3-13-2024' into
    'Apple Macbook Air M3 13 2024 | Brand'.
    Returns None if the slug is too short or generic.
    """
    if not url:
        return None
    try:
        path = urlparse(url).path or "/"
    except Exception:
        return None
    path = path.strip("/")
    if not path:
        return None
    slug = path.split("/")[-1]
    if not slug or slug in {"index", "index.html", "index.php"}:
        return None
    # Convert slug to words
    words = re.sub(r"[-_]+", " ", slug).strip()
    words = re.sub(r"\s+", " ", words).strip()
    if not words or len(words) < 5:
        return None
    # Title-case each word
    title = words.title()
    # Append brand if room
    if brand and brand.lower() not in title.lower():
        candidate = f"{title} | {brand}"
        if len(candidate) <= max_len:
            title = candidate
    # Truncate to max_len respecting word boundaries
    if len(title) > max_len:
        title = title[:max_len].rsplit(" ", 1)[0].rstrip(" |,-")
    if len(title) < 10:
        return None
    return title


def _truncate_words(text: str, max_len: int) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= max_len:
        return t
    cut = t[: max_len + 1]
    i = cut.rfind(" ")
    if i <= 0:
        return t[:max_len].strip()
    return cut[:i].strip()


# Public aliases for cross-service reuse.
brand_from_url = _brand_from_url
title_from_url_slug = _title_from_url_slug
truncate_to_chars = _truncate_words


def _threshold_int(project_config: dict[str, Any] | None, key: str, default: int) -> int:
    thresholds = (project_config or {}).get("custom_thresholds") or {}
    raw_value = thresholds.get(key)
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return default
    return max(1, min(value, default * 3))


def _title_max_len(page_type: str, project_config: dict[str, Any] | None) -> int:
    normalized_page_type = page_type if page_type in _TITLE_MAX_LEN_BY_PAGE_TYPE else "other"
    threshold_key = _TITLE_THRESHOLD_KEYS_BY_PAGE_TYPE.get(normalized_page_type, "title_max_len_other")
    return _threshold_int(project_config, threshold_key, _TITLE_MAX_LEN_BY_PAGE_TYPE[normalized_page_type])


def _meta_min_length(project_config: dict[str, Any] | None) -> int:
    return _threshold_int(project_config, "meta_min_length", _MIN_META_LENGTH)


def _meta_max_length(project_config: dict[str, Any] | None) -> int:
    configured = _threshold_int(project_config, "meta_max_length", _DEFAULT_META_MAX_LENGTH)
    return max(_meta_min_length(project_config), configured)


def _clean_title_candidate(text: str | None) -> str | None:
    if not text:
        return None

    candidate = re.sub(r"\s+", " ", text).strip(" -|:;,.")
    if not candidate:
        return None

    parts = candidate.split()
    while parts and parts[-1].lower() in _DANGLING_TITLE_WORDS:
        parts.pop()

    candidate = " ".join(parts).strip(" -|:;,.")
    return candidate or None


def _looks_like_transactional_email_title(text: str | None) -> bool:
    value = re.sub(r"\s+", " ", (text or "")).strip().lower()
    if not value:
        return False
    if _EMAIL_SUBJECT_PREFIX_RE.match(value):
        return True
    return any(pattern.search(value) for pattern in _TRANSACTIONAL_TITLE_PATTERNS)


def _normalized_phrase(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def _title_tokenize(value: str | None) -> list[str]:
    return [token for token in re.split(r"[^a-z0-9]+", _normalized_phrase(value)) if token]


def _semantic_title_tokens(value: str | None, *, brand: str | None = None) -> set[str]:
    brand_tokens = set(_title_tokenize(brand))
    return {
        token
        for token in _title_tokenize(value)
        if len(token) >= 3 and token not in _TITLE_TOKEN_STOPWORDS and token not in brand_tokens
    }


def _title_similarity(current: str, proposed: str, *, brand: str | None = None) -> float:
    current_tokens = _semantic_title_tokens(current, brand=brand)
    proposed_tokens = _semantic_title_tokens(proposed, brand=brand)
    if not current_tokens and not proposed_tokens:
        return 1.0
    union = current_tokens | proposed_tokens
    if not union:
        return 1.0
    return round(len(current_tokens & proposed_tokens) / len(union), 4)


def _title_signal_phrases(nlp_signals: dict[str, Any] | None) -> list[str]:
    phrases: list[str] = []
    seen: set[str] = set()
    if not isinstance(nlp_signals, dict):
        return phrases

    for entity in nlp_signals.get("entities") or []:
        raw_value = entity.get("text") if isinstance(entity, dict) else entity
        phrase = _normalized_phrase(raw_value)
        if len(phrase) < _TITLE_SIGNAL_PHRASE_MIN_LEN or phrase in seen:
            continue
        seen.add(phrase)
        phrases.append(phrase)
        if len(phrases) >= 6:
            return phrases

    for topic in nlp_signals.get("topics") or []:
        raw_value = topic.get("topic") if isinstance(topic, dict) else topic
        phrase = _normalized_phrase(raw_value)
        if len(phrase) < _TITLE_SIGNAL_PHRASE_MIN_LEN or phrase in seen:
            continue
        seen.add(phrase)
        phrases.append(phrase)
        if len(phrases) >= 6:
            break
    return phrases


def _title_signal_coverage(text: str | None, signal_phrases: list[str]) -> float:
    normalized = _normalized_phrase(text)
    if not normalized or not signal_phrases:
        return 0.0
    covered = sum(1 for phrase in signal_phrases if phrase in normalized)
    return round(covered / len(signal_phrases), 4)


def _classify_title_change(
    current: str,
    proposed: str,
    *,
    page_type: str,
    brand: str | None,
) -> tuple[str, str]:
    current_tokens = _semantic_title_tokens(current, brand=brand)
    proposed_tokens = _semantic_title_tokens(proposed, brand=brand)
    added_tokens = proposed_tokens - current_tokens
    removed_tokens = current_tokens - proposed_tokens

    if len(current) < 15 and len(proposed) > len(current):
        return _TITLE_CHANGE_CLASS_SEMANTIC, "brand_completion"
    if added_tokens:
        return _TITLE_CHANGE_CLASS_SEMANTIC, "entity_completion"
    if removed_tokens:
        return _TITLE_CHANGE_CLASS_COMPRESSION, "safe_compression"
    if len(proposed) < len(current):
        if page_type in {"article", "guide", "support", "landing"}:
            return _TITLE_CHANGE_CLASS_CLEANUP_ONLY, "safe_cleanup"
        return _TITLE_CHANGE_CLASS_COMPRESSION, "safe_compression"
    return _TITLE_CHANGE_CLASS_CLEANUP_ONLY, "safe_cleanup"


def assess_title_payload(
    *,
    current: str | None,
    proposed: str | None,
    url: str | None,
    page_type: str,
    max_len: int,
    nlp_signals: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    current_value = re.sub(r"\s+", " ", str(current or "")).strip()
    proposed_value = re.sub(r"\s+", " ", str(proposed or "")).strip()
    if not current_value or not proposed_value or current_value == proposed_value:
        return None

    brand = _brand_from_url(url)
    change_class, strategy = _classify_title_change(
        current_value,
        proposed_value,
        page_type=page_type,
        brand=brand,
    )
    similarity = _title_similarity(current_value, proposed_value, brand=brand)
    signal_phrases = _title_signal_phrases(nlp_signals)
    current_signal_coverage = _title_signal_coverage(current_value, signal_phrases)
    proposed_signal_coverage = _title_signal_coverage(proposed_value, signal_phrases)
    entity_coverage_gain = round(max(proposed_signal_coverage - current_signal_coverage, 0.0), 4)

    readability_gain = 0.0
    if len(current_value) > max_len:
        readability_gain = min(1.0, (len(current_value) - max_len) / max(max_len, 1))
    elif len(proposed_value) < len(current_value):
        readability_gain = min(0.4, (len(current_value) - len(proposed_value)) / max(max_len, 1))
    elif len(current_value) < 15 and len(proposed_value) > len(current_value):
        readability_gain = min(0.35, (len(proposed_value) - len(current_value)) / max(max_len, 1))

    has_structural_issue = (
        len(current_value) > max_len
        or _has_repetition(current_value)
        or bool(re.search(r"[|:;,.]\s*$", str(current or "")))
    )

    if change_class == _TITLE_CHANGE_CLASS_CLEANUP_ONLY:
        score = 16.0
    elif change_class == _TITLE_CHANGE_CLASS_COMPRESSION:
        score = 38.0
    else:
        score = 58.0

    score += readability_gain * 20.0
    score += entity_coverage_gain * 20.0
    if len(current_value) < 15 and len(proposed_value) > len(current_value):
        score += 10.0
    if has_structural_issue:
        score += 16.0
    if not has_structural_issue and entity_coverage_gain == 0.0:
        if similarity >= 0.98:
            score -= 16.0
        elif similarity >= 0.94:
            score -= 8.0

    should_surface = True
    if change_class == _TITLE_CHANGE_CLASS_CLEANUP_ONLY and not has_structural_issue:
        should_surface = False
    elif score < 30.0:
        should_surface = False
    elif page_type in {"product", "category"} and lost_protected_title_tokens(current_value, proposed_value):
        should_surface = False

    return {
        "title_change_class": change_class,
        "title_strategy": strategy,
        "title_value_score": round(max(0.0, min(score, 100.0)), 1),
        "entity_coverage_gain": entity_coverage_gain,
        "should_surface": should_surface,
    }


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


def _strip_safe_suffix_segment(text: str, brand: str | None, max_len: int) -> str | None:
    normalized_brand = (brand or "").strip().lower()
    for sep in [" | ", " -- ", " - ", " : "]:
        if sep not in text:
            continue
        left, right = text.rsplit(sep, 1)
        left_candidate = _clean_title_candidate(left)
        if not left_candidate or not (15 <= len(left_candidate) <= max_len):
            continue

        right_normalized = re.sub(r"\s+", " ", right).strip().lower()
        right_tokens = {token for token in re.split(r"[\s|:,\-/]+", right_normalized) if token}
        if not right_tokens:
            continue

        looks_like_branding = (
            (normalized_brand and normalized_brand in right_normalized)
            or bool(right_tokens & _DROPPABLE_SUFFIX_MARKERS)
            or right_normalized.startswith("marketplace ")
            or right_normalized.endswith(" officiel")
        )
        if looks_like_branding:
            return left_candidate
    return None


def _looks_like_attribute_heavy_label(text: str | None) -> bool:
    value = re.sub(r"\s+", " ", (text or "")).strip()
    if not value:
        return False

    slash_count = value.count("/")
    quote_like_count = value.count('"') + value.count("'") + value.count("”") + value.count("“")
    digit_chunks = re.findall(r"\b\d+(?:[.,]\d+)?\b", value)
    uppercase_words = re.findall(r"\b[A-Z][A-Z0-9-]{2,}\b", value)
    return (
        slash_count >= 2
        or quote_like_count >= 1
        or len(digit_chunks) >= 3
        or len(uppercase_words) >= 3
    )


def _is_clean_canonical_candidate(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    if parsed.query or parsed.fragment:
        return False
    return True


def _normalize_canonical_candidate(url: str | None) -> str | None:
    if not _is_clean_canonical_candidate(url):
        return None
    parsed = urlparse(str(url))
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _token_set(value: str | None) -> set[str]:
    return {token for token in re.split(r"[\s|:,\-/()]+", re.sub(r"\s+", " ", (value or "")).strip().lower()) if token}


def _has_separator_ambiguity(value: str) -> bool:
    return any(sep in value for sep in (" | ", " - ", " : ", " -- "))


def _support_heading_is_multi_topic(value: str) -> bool:
    lowered = re.sub(r"\s+", " ", (value or "")).strip().lower()
    matched = {marker for marker in _SUPPORT_MULTI_TOPIC_MARKERS if re.search(rf"\b{re.escape(marker)}\b", lowered)}
    if len(matched) >= 2:
        return True
    if len(matched) == 1 and re.search(r"\b(?:and|et|or|ou|/)\b", lowered):
        return True
    return False


def _landing_heading_allowed(candidate: str) -> bool:
    return not bool(_token_set(candidate) & _LANDING_REJECT_MARKERS)


def propose_h1(title: str | None, url: str | None, *, page_type: str = "other") -> str | None:
    current = re.sub(r"\s+", " ", (title or "")).strip()
    if not current:
        # Title is empty — derive H1 from URL slug (without brand suffix).
        # Utility pages don't need an H1; product and category pages do.
        if page_type == "utility":
            return None
        return _title_from_url_slug(url, brand=None, max_len=80)
    if page_type in {"product", "utility", "category"}:
        return None

    normalized_page_type = page_type if page_type in _TITLE_MAX_LEN_BY_PAGE_TYPE else "other"
    min_len = 15
    max_len = 80
    if normalized_page_type == "support":
        min_len = 18
        max_len = 70
    elif normalized_page_type == "landing":
        min_len = 8
        max_len = 70

    brand = _brand_from_url(url)
    candidate = (
        _strip_promotional_suffix(current, max_len)
        or _strip_brand_suffix(current, brand, max_len)
        or _strip_safe_suffix_segment(current, brand, max_len)
    )

    if candidate:
        if normalized_page_type == "support" and _support_heading_is_multi_topic(candidate):
            return None
        if normalized_page_type == "landing" and not _landing_heading_allowed(candidate):
            return None
        return candidate

    if _has_separator_ambiguity(current):
        return None

    cleaned = _clean_title_candidate(current)
    if not cleaned:
        return None

    if not (min_len <= len(cleaned) <= max_len):
        return None

    lowered = cleaned.lower()
    token_set = {token for token in re.split(r"[\s|:,\-/]+", lowered) if token}
    if token_set & _GENERIC_H1_SUFFIX_MARKERS:
        return None
    if normalized_page_type == "support" and _support_heading_is_multi_topic(cleaned):
        return None
    if normalized_page_type == "landing" and not _landing_heading_allowed(cleaned):
        return None

    return cleaned


def propose_title(
    current: str | None,
    url: str | None,
    *,
    page_type: str = "other",
    project_config: dict[str, Any] | None = None,
) -> str | None:
    if not current:
        # Title is completely missing — derive from URL slug.
        # This is the most common case on e-commerce sites with SEO debt.
        brand = _brand_from_url(url)
        normalized_page_type = page_type if page_type in _TITLE_MAX_LEN_BY_PAGE_TYPE else "other"
        max_len = _title_max_len(normalized_page_type, project_config)
        return _title_from_url_slug(url, brand, max_len)

    t = re.sub(r"\s+", " ", current).strip()
    if not t:
        return None
    if _looks_like_transactional_email_title(t):
        return None

    brand = _brand_from_url(url)
    normalized_page_type = page_type if page_type in _TITLE_MAX_LEN_BY_PAGE_TYPE else "other"
    max_len = _title_max_len(normalized_page_type, project_config)

    if normalized_page_type == "product" and _looks_like_attribute_heavy_label(t):
        return None

    if normalized_page_type in {"article", "guide", "support", "landing"}:
        stripped_brand = _strip_brand_suffix(t, brand, max_len)
        if stripped_brand:
            return stripped_brand
        stripped_suffix = _strip_safe_suffix_segment(t, brand, max_len)
        if stripped_suffix:
            return stripped_suffix

    if len(t) > max_len:
        stripped = _strip_promotional_suffix(t, max_len)
        if stripped:
            return stripped

        stripped_brand = _strip_brand_suffix(t, brand, max_len)
        if stripped_brand:
            return stripped_brand

        stripped_suffix = _strip_safe_suffix_segment(t, brand, max_len)
        if stripped_suffix:
            return stripped_suffix

        return None

    if len(t) < 15:
        if normalized_page_type in {"category", "landing", "article", "guide", "support"} and brand and brand.lower() not in t.lower():
            candidate = f"{t} | {brand}"
            candidate = _clean_title_candidate(candidate if len(candidate) <= max_len else _truncate_words(candidate, max_len))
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
_WORDPRESS_ARCHIVE_PREFIX_RE = re.compile(
    r"^\s*archives?\s+(?:des?|du|de\s+la|de\s+l'|of)\s+",
    re.IGNORECASE,
)
_MARKETPLACE_SUFFIX_RE = re.compile(r"\s*(?:[-|:]\s*)?marketplace\s+[\w.-]+\s*$", re.IGNORECASE)


def _primary_lang(html_lang: str | None) -> str | None:
    value = re.sub(r"[_\s]+", "-", (html_lang or "").strip().lower())
    if not value:
        return None
    return value.split("-", 1)[0] or None


def _clean_meta_base(value: str | None) -> str | None:
    base = re.sub(r"\s+", " ", (value or "")).strip(" -|:;,.")
    if not base:
        return None
    previous = None
    while previous != base:
        previous = base
        base = _WORDPRESS_ARCHIVE_PREFIX_RE.sub("", base).strip(" -|:;,.")
    base = _MARKETPLACE_SUFFIX_RE.sub("", base).strip(" -|:;,.")
    return base or None


_LOCALE_META_TEMPLATES: dict[str, dict[str, str | list[str]]] = {
    "fr": {
        "brand_at": "chez {brand}",
        "product": [
            "Consultez {base}{brand_phrase} : caractéristiques et informations utiles pour choisir en confiance.",
            "Retrouvez {base}{brand_phrase} avec les détails essentiels pour comparer et acheter plus sereinement.",
            "Comparez {base}{brand_phrase} et vérifiez les informations importantes avant de faire votre choix.",
            "{base}{brand_phrase} : fiche détaillée et informations clés pour un achat en toute sérénité.",
            "Tout savoir sur {base}{brand_phrase} : spécifications, compatibilité et conseils d'achat.",
            "Découvrez les détails de {base}{brand_phrase} et faites un choix éclairé.",
            "{base}{brand_phrase} — consultez les caractéristiques complètes et les options disponibles.",
            "Besoin d'informations sur {base}{brand_phrase} ? Retrouvez les détails clés ici.",
        ],
        "category": [
            "Parcourez {base}{brand_phrase} : comparez les produits disponibles et trouvez l'option adaptée à vos besoins.",
            "Trouvez facilement {base}{brand_phrase} avec une sélection claire de produits, marques et options.",
            "Comparez les offres de {base}{brand_phrase} et identifiez rapidement les produits qui correspondent à votre recherche.",
            "{base}{brand_phrase} : explorez les produits, comparez les options et trouvez le meilleur choix.",
            "Sélection de {base}{brand_phrase} — parcourez, comparez et trouvez le produit idéal.",
            "Découvrez notre gamme {base}{brand_phrase} avec toutes les options pour un choix adapté.",
            "Recherchez parmi {base}{brand_phrase} : filtrez par marque, usage et caractéristiques.",
            "{base}{brand_phrase} — les meilleurs produits réunis pour faciliter votre choix.",
        ],
        "article": [
            "Découvrez {base}{brand_phrase}. Accédez rapidement aux points clés et aux informations utiles.",
            "{base}{brand_phrase} : les informations essentielles résumées pour aller à l'essentiel.",
            "Lisez notre article sur {base}{brand_phrase} et retrouvez les conseils pratiques.",
            "Tout ce qu'il faut savoir sur {base}{brand_phrase}, expliqué simplement.",
        ],
        "guide": [
            "Guide complet sur {base}{brand_phrase} : conseils, astuces et informations pratiques.",
            "{base}{brand_phrase} — notre guide pour comprendre l'essentiel et faire les bons choix.",
            "Consultez notre guide {base}{brand_phrase} pour des conseils détaillés et des recommandations utiles.",
            "Notre guide sur {base}{brand_phrase} : tout ce qu'il faut savoir pour bien choisir.",
        ],
        "support": [
            "Consultez {base}{brand_phrase}. Trouvez rapidement l'aide et les réponses importantes.",
            "{base}{brand_phrase} : trouvez les réponses à vos questions et l'aide dont vous avez besoin.",
            "Besoin d'aide sur {base}{brand_phrase} ? Consultez nos solutions et réponses fréquentes.",
            "Assistance {base}{brand_phrase} — retrouvez les solutions et les contacts utiles.",
        ],
        "landing": [
            "{base}{brand_phrase} : découvrez nos offres et trouvez ce qui vous correspond.",
            "Explorez {base}{brand_phrase} — les meilleures options réunies en un seul endroit.",
            "{base}{brand_phrase} : offres, sélections et informations utiles pour bien choisir.",
        ],
    },
    "en": {
        "brand_at": "at {brand}",
        "product": [
            "Review {base}{brand_phrase}: key details and useful information before choosing.",
            "Compare {base}{brand_phrase} with the essential details you need to choose confidently.",
            "Find {base}{brand_phrase} with clear product information to support a faster buying decision.",
            "{base}{brand_phrase}: full specs and the details that matter for your purchase.",
            "Everything you need to know about {base}{brand_phrase} — specifications, options, and more.",
            "Get the details on {base}{brand_phrase} and make a confident, informed choice.",
            "{base}{brand_phrase} — view complete specifications and available options.",
            "Looking for {base}{brand_phrase}? Find the key details and make your decision here.",
        ],
        "category": [
            "Browse {base}{brand_phrase}: compare available products and find the option that fits your needs.",
            "Explore {base}{brand_phrase} with a clear selection of products, brands, and useful options.",
            "Compare {base}{brand_phrase} and identify the products that best match your search.",
            "{base}{brand_phrase}: explore products, compare options, and find the best fit.",
            "Shop {base}{brand_phrase} — browse, compare, and find the right product for you.",
            "Discover our {base}{brand_phrase} range with all the options to make the right choice.",
            "Search {base}{brand_phrase}: filter by brand, use case, and key features.",
            "{base}{brand_phrase} — top products gathered to make your choice easier.",
        ],
        "article": [
            "Explore {base}{brand_phrase}. Get the key takeaways and useful details quickly.",
            "{base}{brand_phrase}: the essential information summarized for a quick read.",
            "Read our article on {base}{brand_phrase} and find practical advice.",
            "Everything you need to know about {base}{brand_phrase}, explained simply.",
        ],
        "guide": [
            "Complete guide to {base}{brand_phrase}: tips, advice, and practical information.",
            "{base}{brand_phrase} — our guide to understanding the essentials and making smart choices.",
            "Check out our {base}{brand_phrase} guide for detailed advice and useful recommendations.",
            "Our guide to {base}{brand_phrase}: everything you need to know to choose well.",
        ],
        "support": [
            "Review {base}{brand_phrase}. Find the help and answers you need quickly.",
            "{base}{brand_phrase}: find answers to your questions and the help you need.",
            "Need help with {base}{brand_phrase}? Check our solutions and frequently asked questions.",
            "{base}{brand_phrase} support — find solutions and useful contacts.",
        ],
        "landing": [
            "{base}{brand_phrase}: discover our offers and find what suits you.",
            "Explore {base}{brand_phrase} — the best options gathered in one place.",
            "{base}{brand_phrase}: deals, selections, and useful info to help you choose.",
        ],
    },
}


def _choose_meta_template(template: str | list[str] | None, *, base: str, page_type: str) -> str | None:
    if isinstance(template, str):
        return template
    if not isinstance(template, list) or not template:
        return None
    key = f"{page_type}:{base}".strip().lower().encode("utf-8", errors="ignore")
    index = int(hashlib.sha1(key).hexdigest()[:8], 16) % len(template)
    return template[index]


def _descriptive_meta_sentence(base: str, brand: str, lang: str | None, *, page_type: str = "other") -> str | None:
    base_lower = base.lower()
    brand_lower = brand.lower()
    templates = _LOCALE_META_TEMPLATES.get(lang or "")
    if not templates:
        return None

    brand_phrase = ""
    if brand and brand_lower not in base_lower:
        brand_at_template = templates.get("brand_at")
        brand_phrase = f" {brand_at_template.format(brand=brand)}" if isinstance(brand_at_template, str) else ""

    template_key = _META_TEMPLATE_KEYS_BY_PAGE_TYPE.get(page_type, "category")

    template = _choose_meta_template(templates.get(template_key), base=base, page_type=page_type)
    return template.format(base=base, brand_phrase=brand_phrase) if template else None


def _describe_page(
    h1: str | None,
    title: str | None,
    brand: str | None,
    html_lang: str | None = None,
    *,
    page_type: str = "other",
    max_len: int = _DEFAULT_META_MAX_LENGTH,
) -> str | None:
    """Build a descriptive sentence from h1/title when no meta description exists.

    Uses a descriptive template for short noun-phrase-like headings on supported
    languages and a simple brand suffix for everything else.
    """
    base = _clean_meta_base(h1) or _clean_meta_base(title)
    if not base:
        return None

    base_lower = base.lower()
    brand_suffix = f" - {brand}" if brand and brand.lower() not in base_lower else ""
    primary_lang = _primary_lang(html_lang)

    words = base.split()
    has_verb = bool(_VERB_HINT_RE.search(base_lower))
    attribute_heavy = _looks_like_attribute_heavy_label(base)
    max_template_words = 12 if page_type in {"product", "category"} else 6
    is_template_safe_noun_phrase = (
        len(words) <= max_template_words
        and not base_lower.endswith((".", "!", "?"))
        and not has_verb
        and not attribute_heavy
    )

    if is_template_safe_noun_phrase and brand:
        candidate = _descriptive_meta_sentence(base, brand, primary_lang, page_type=page_type)
        if candidate:
            candidate = re.sub(r"\s+", " ", candidate).strip()
            if len(candidate) <= max_len:
                return candidate

    if attribute_heavy:
        return None

    candidate = f"{base}{brand_suffix}"
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if len(candidate) > max_len:
        candidate = _truncate_words(candidate, max_len)
    return candidate


def propose_meta_description(
    current: str | None,
    title: str | None,
    h1: str | None,
    url: str | None,
    html_lang: str | None = None,
    *,
    page_type: str = "other",
    project_config: dict[str, Any] | None = None,
) -> str | None:
    brand = _brand_from_url(url)
    min_len = _meta_min_length(project_config)
    max_len = _meta_max_length(project_config)

    if current:
        d = re.sub(r"\s+", " ", current).strip()
        if len(d) > max_len:
            raw = _truncate_words(d, max_len)
            candidate = _clean_truncated_sentence(raw)
            if lost_protected_title_tokens(d, candidate):
                return None
            return candidate
        if len(d) < min_len:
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
                    candidate = _truncate_words(candidate, max_len)
                    if len(candidate) >= min_len:
                        return candidate

            descriptive = _describe_page(h1, title, brand, html_lang, page_type=page_type, max_len=max_len)
            if descriptive and descriptive.strip() != d and len(descriptive) >= min_len:
                return descriptive
            return d
        return d

    if page_type == "product" and _looks_like_attribute_heavy_label(title or h1):
        return None
    return _describe_page(h1, title, brand, html_lang, page_type=page_type, max_len=max_len)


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
    trusted_sources = {"image_title", "nearby_text", "context_text", "linked_page_title", "media_title"}

    for item in gaps:
        if not isinstance(item, dict):
            continue
        raw_alt = str(item.get("suggested_alt") or "").strip()
        suggested_source = str(item.get("suggested_alt_source") or "").strip()
        if not suggested_source and item.get("context_text"):
            suggested_source = "context_text"
        suggested_alt = raw_alt if _normalized_text(raw_alt) and suggested_source in trusted_sources else None
        if suggested_alt:
            suggested_count += 1

        normalized_item = {
            "img_src": item.get("img_src"),
            "link_href": item.get("link_href"),
            "anchor_text": item.get("anchor_text"),
            "context_text": item.get("context_text"),
            "img_alt": item.get("img_alt"),
            "suggested_alt": suggested_alt,
            "suggested_alt_source": suggested_source or None,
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
                    "suggested_alt_source": suggested_source,
                    "resolved_by": "wp-image-class" if wp_media_id else "source_url",
                    "image_index": int(item.get("image_index") or 0),
                }
            )

    display_items = normalized_items[:_MAX_ALT_ACTION_ITEMS]
    if suggested_count <= 0 or not display_items:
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


def build_action_payload(
    action_type: str,
    features: dict[str, Any],
    *,
    nlp_signals: dict[str, Any] | None = None,
    cms_mapping: dict[str, Any] | None = None,
    project_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    url = features.get("url")
    page_type = infer_page_type(features=features, cms_mapping=cms_mapping, nlp_signals=nlp_signals)
    preferred_locale = str((project_config or {}).get("locale_preference") or features.get("html_lang") or "")

    if page_type == "utility" and action_type in {"UPDATE_TITLE", "UPDATE_META_DESCRIPTION", "SET_CANONICAL", "ADD_H1"}:
        return {}

    if action_type == "UPDATE_TITLE":
        current = features.get("title")
        proposed = propose_title(current=current, url=url, page_type=page_type, project_config=project_config)
        if not proposed or proposed == current:
            return {}
        # When title is completely missing, skip the diff-based assessment
        # which requires a non-empty current value — and surface directly.
        # Score is proportional to slug quality (word count, length).
        if not current:
            slug_words = proposed.split()
            slug_quality = min(1.0, len(slug_words) / 6)  # 6+ words = full quality
            base_score = 55.0 + slug_quality * 30.0  # Range: 55–85
            return {
                "current": current,
                "proposed": proposed,
                "title_change_class": "missing_title",
                "title_strategy": "url_slug_derived",
                "title_value_score": round(base_score, 1),
                "entity_coverage_gain": round(slug_quality, 2),
            }
        title_analysis = assess_title_payload(
            current=current,
            proposed=proposed,
            url=url,
            page_type=page_type,
            max_len=_title_max_len(page_type, project_config),
            nlp_signals=nlp_signals,
        )
        if not title_analysis or not title_analysis.get("should_surface"):
            return {}
        return {
            "current": current,
            "proposed": proposed,
            "title_change_class": title_analysis["title_change_class"],
            "title_strategy": title_analysis["title_strategy"],
            "title_value_score": title_analysis["title_value_score"],
            "entity_coverage_gain": title_analysis["entity_coverage_gain"],
        }

    if action_type == "UPDATE_META_DESCRIPTION":
        if page_type in {"article", "landing", "support", "utility"}:
            return {}
        current = features.get("meta_description")
        # When title and h1 are both missing, use URL-derived title as fallback
        # so _describe_page has something to work with.
        effective_title = features.get("title") or _title_from_url_slug(url, brand=None, max_len=80)
        effective_h1 = features.get("h1") or effective_title
        proposed = propose_meta_description(
            current=current,
            title=effective_title,
            h1=effective_h1,
            url=url,
            html_lang=preferred_locale,
            page_type=page_type,
            project_config=project_config,
        )
        # Last-resort fallback: when title was missing and _describe_page failed
        # (e.g. attribute-heavy product slugs), build a simple brand description.
        if not proposed and not features.get("title") and effective_title:
            brand = _brand_from_url(url)
            if brand:
                proposed = f"{effective_title} - {brand}"
            else:
                proposed = effective_title
        if not proposed:
            return {}
        if proposed == (current or "").strip():
            return {}
        if len(proposed) < _meta_min_length(project_config):
            return {}
        return {"current": current, "proposed": proposed}

    if action_type == "SET_CANONICAL":
        if page_type in {"utility", "category", "product"}:
            return {}
        current = features.get("canonical")
        proposed = (
            _normalize_canonical_candidate(features.get("page_url_normalized"))
            or _normalize_canonical_candidate(url)
        )
        if not proposed:
            return {}
        return {"current": current, "proposed": proposed}

    if action_type == "ADD_ALT_TEXT":
        return _build_add_alt_text_payload(features)

    if action_type == "ADD_H1":
        if page_type == "utility":
            return {}
        title = (features.get("title") or "").strip()
        proposed = propose_h1(title, url, page_type=page_type)
        if not proposed:
            return {}
        return {"proposed": proposed}

    return {}
