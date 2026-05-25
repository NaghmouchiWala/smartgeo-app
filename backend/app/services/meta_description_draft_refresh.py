from __future__ import annotations

import asyncio
import hashlib
import re
import unicodedata
import uuid
from collections import Counter
from collections.abc import Mapping
from html import unescape
from typing import Any, Awaitable, Callable, TypedDict
from urllib.parse import urlparse

import httpx
from pymongo.database import Database

from app.models.page_features import utc_now
from app.services.action_payloads import build_action_payload
from app.services.actions import (
    PRIORITIZED_SCAN_SCOPES,
    SCAN_SCOPE_LATEST_COMPLETED,
    _build_scan_scope_filter,
)
from app.services.apply_v0 import apply_v0_text_suggestion_block_reason, strong_apply_v0_text_suggestion
from app.services.llm_provider import extract_json_object, get_llm_client, get_llm_config
from app.services.meta_description_quality_policy import (
    META_DESCRIPTION_MIN_CANDIDATE_SCORE,
    META_DESCRIPTION_MIN_REVIEW_SCORE,
    META_DESCRIPTION_SKIP_LLM_SCORE,
    meta_description_text_artifact_reason,
)
from app.services.mongo import get_db
from app.services.utils import validate_object_id


REFRESH_VERSION = "meta_description_draft_refresh_2026_05_20"
LLM_REFRESH_VERSION = "meta_description_llm_rewrite_2026_05_24_entity_terms"
DEFAULT_LLM_MAX_ATTEMPTS = 8
DEFAULT_LLM_TIMEOUT_SECONDS = 25.0
MAX_META_BATCH_SKELETON_REPETITIONS = 4
MetaDescriptionGenerator = Callable[[str], Awaitable[str]]
_GENERATED_META_SOURCES = {"extractive_candidate", "deterministic_meta_candidate", "llm_rewrite"}


def _candidate_score_value(payload: Mapping[str, Any]) -> float | None:
    try:
        return float(payload.get("candidate_score"))
    except (TypeError, ValueError):
        return None


class MetaDescriptionFactPack(TypedDict):
    language: str
    site_name: str
    page_type: str
    main_entity: str
    title: str
    h1: str
    url: str
    current_meta: str
    current_draft: str
    schema_types: list[str]
    category_path: list[str]
    safe_topics: list[str]
    safe_entities: list[str]
    safe_source_sentences: list[str]
    safe_description_terms: list[str]
    allowed_numbers: list[str]
    forbidden_entities: list[str]
    content_depth: dict[str, int]


class MetaDescriptionReadiness(TypedDict):
    score: float
    status: str
    reasons: list[str]


class MetaDescriptionCandidateScore(TypedDict):
    score: float
    valid: bool
    reasons: list[str]
    gate_results: dict[str, str | None]


class MetaDescriptionCandidate(TypedDict):
    text: str
    source: str
    generation_mode: str
    uses_source_sentence: bool
    score: MetaDescriptionCandidateScore


_TOKEN_STOPWORDS = {
    "avec",
    "chez",
    "dans",
    "des",
    "details",
    "for",
    "four",
    "from",
    "guide",
    "informations",
    "les",
    "marketplace",
    "pour",
    "product",
    "produit",
    "produits",
    "sur",
    "the",
    "tunis",
    "tunisie",
    "tdiscount",
    "vous",
    "your",
}


def _db(db: Database | None = None) -> Database:
    return db if db is not None else get_db()


def _payload(action: Mapping[str, Any]) -> dict[str, Any]:
    value = action.get("payload")
    return dict(value) if isinstance(value, dict) else {}


def _proposed_text(payload: Mapping[str, Any]) -> str:
    proposed = payload.get("proposed")
    if proposed is None:
        proposed = payload.get("value")
    return str(proposed or "").strip()


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _folded_text(value: Any) -> str:
    text = _clean_text(value).lower()
    text = (
        text.replace("\u00c3\u00a9", "e")
        .replace("\u00c3\u00a8", "e")
        .replace("\u00c3\u00aa", "e")
        .replace("\u00c3\u00a0", "a")
        .replace("\u00c3\u00a2", "a")
        .replace("\u00c3\u00b9", "u")
        .replace("\u00c3\u00bb", "u")
        .replace("\u00c3\u00ae", "i")
        .replace("\u00c3\u00b4", "o")
        .replace("\u00c3\u00a7", "c")
        .replace("\u00e2\u20ac\u201c", " ")
        .replace("\u00e2\u20ac\u201d", " ")
    )
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text).strip()


def _language_hint(features: Mapping[str, Any]) -> str:
    raw = str(features.get("html_lang") or "").strip().lower()
    if raw.startswith("fr"):
        return "French"
    if raw.startswith("en"):
        return "English"
    context = _folded_text(
        " ".join(
            _clean_text(features.get(key))
            for key in ("url", "title", "h1", "page_type", "category_name")
            if _clean_text(features.get(key))
        )
    )
    if re.search(r"\b(produit|categorie|electromenager|informatique|telephonie|livraison)\b", context):
        return "French"
    if re.search(r"\b(product|category|shop|shipping|delivery|electronics)\b", context):
        return "English"
    return "the page language"


def _display_site_label(value: str) -> str:
    cleaned = _clean_text(value)
    if not cleaned:
        return ""
    cleaned = re.sub(r"^https?://", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.split("/", 1)[0].split(":", 1)[0]
    cleaned = re.sub(r"^www\.", "", cleaned, flags=re.IGNORECASE)
    if "." in cleaned:
        cleaned = cleaned.split(".", 1)[0]
    words = [word for word in re.split(r"[-_\s]+", cleaned) if word]
    if not words:
        return ""
    display_words = [
        word.upper() if len(word) <= 3 and word.isalpha() else word[:1].upper() + word[1:].lower()
        for word in words
    ]
    return _clean_text(" ".join(display_words))


def _site_name_from_features(features: Mapping[str, Any]) -> str:
    for key in ("site_name", "website_name", "brand_name", "project_name"):
        label = _display_site_label(str(features.get(key) or ""))
        if label:
            return label

    title = _clean_text(features.get("title"))
    marketplace_match = re.search(r"\|\s*Marketplace\s+([^|]{2,80})$", title, flags=re.IGNORECASE)
    if marketplace_match:
        label = _display_site_label(marketplace_match.group(1))
        if label and _folded_text(label) not in {"marketplace", "shop", "store"}:
            return label

    raw_url = _clean_text(features.get("url"))
    if raw_url:
        host = urlparse(raw_url).netloc or urlparse(f"https://{raw_url}").netloc
        label = _display_site_label(host)
        if label:
            return label
    return "the site"


def _is_french_language(language: str) -> bool:
    folded = _folded_text(language)
    return folded.startswith("french") or folded.startswith("francais")


def _page_type_from_features(features: Mapping[str, Any]) -> str:
    page_type = _folded_text(features.get("page_type"))
    if page_type and page_type not in {"unknown", "n/a", "none"}:
        return page_type

    schema_types = features.get("jsonld_types") if isinstance(features.get("jsonld_types"), list) else []
    folded_schema_types = {_folded_text(item) for item in schema_types}
    if "product" in folded_schema_types:
        return "product"
    if any(item in folded_schema_types for item in ("collectionpage", "itemlist")):
        return "category"
    return "unknown"


def _anchor_tokens(features: Mapping[str, Any]) -> list[str]:
    source = " ".join(
        _clean_text(features.get(key))
        for key in ("h1", "title", "primary_entity", "product_name", "category_name")
        if _clean_text(features.get(key))
    )
    tokens = []
    for token in re.split(r"[^a-z0-9]+", _folded_text(source)):
        if len(token) < 4 or token in _TOKEN_STOPWORDS:
            continue
        if token.isdigit():
            continue
        tokens.append(token)
    counts = Counter(tokens)
    return [token for token, _ in counts.most_common(8)]


def _last_slug_tokens(features: Mapping[str, Any]) -> list[str]:
    raw_url = _clean_text(features.get("url"))
    if not raw_url:
        return []
    path = urlparse(raw_url).path.strip("/")
    if not path:
        return []
    slug = path.rsplit("/", 1)[-1]
    tokens = []
    for token in re.split(r"[^a-z0-9]+", _folded_text(slug)):
        if len(token) < 4 or token in _TOKEN_STOPWORDS or token.isdigit():
            continue
        tokens.append(token)
    return tokens


def _url_path_segments(features: Mapping[str, Any]) -> list[str]:
    raw_url = _clean_text(features.get("url"))
    if not raw_url:
        return []
    path = urlparse(raw_url).path.strip("/")
    if not path:
        return []
    return [_folded_text(segment) for segment in path.split("/") if _folded_text(segment)]


def _display_path_segment(segment: str) -> str:
    value = re.sub(r"\s+", " ", segment.replace("-", " ")).strip()
    value = re.sub(r"\s+\d+$", "", value).strip()
    replacements = {
        "accessoires": "accessoires",
        "appareil a gaufre donuts cupcake pizza": "appareil à gaufre, donuts, cupcake et pizza",
        "autre petit electromenager": "autre petit électroménager",
        "autres categories": "autres catégories",
        "bureautique": "bureautique",
        "cables adaptateurs": "câbles adaptateurs",
        "composants informatique": "composants informatique",
        "electromenager": "électroménager",
        "gros electromenager": "gros électroménager",
        "hygiene soin maison": "hygiène soin maison",
        "impression": "impression",
        "imprimante jet dencre": "imprimante jet d'encre",
        "informatique": "informatique",
        "barrette memoire": "barrette mémoire",
        "chargeur cable": "chargeur câble",
        "lave vaisselle": "lave-vaisselle",
        "maison et bricolage": "maison et bricolage",
        "mobilier de jardin": "mobilier de jardin",
        "refrigerateurs": "réfrigérateurs",
        "selection imprimante a petit prix": "sélection imprimante à petit prix",
        "telephonie tablette": "téléphonie tablette",
        "accessoire telephonie": "accessoire téléphonie",
        "montre connectee": "montre connectée",
        "accessoire montre connectee": "accessoire montre connectée",
        "support telephone": "support téléphone",
        "vetements bebe": "vêtements bébé",
        "vetements et accessoires": "vêtements et accessoires",
    }
    return replacements.get(value, value)


def _category_label_for_meta(category_path: list[str]) -> str:
    if not category_path:
        return ""
    category = category_path[-1]
    if len(category) > 34 and len(category_path) >= 2:
        return category_path[-2]
    return category


def _conflicting_slug_tokens(features: Mapping[str, Any]) -> list[str]:
    page_type = _folded_text(features.get("page_type"))
    if page_type != "product":
        return []

    slug_tokens = _last_slug_tokens(features)
    anchor_tokens = _anchor_tokens(features)
    if not slug_tokens or not anchor_tokens:
        return []

    conflicts: list[str] = []
    for slug_token in slug_tokens:
        for anchor_token in anchor_tokens:
            if slug_token == anchor_token:
                continue
            if len(slug_token) >= 6 and len(anchor_token) >= 6 and slug_token[:4] == anchor_token[:4]:
                conflicts.append(slug_token)
    return sorted(set(conflicts))


def _is_bad_main_entity_label(value: Any) -> bool:
    folded = _folded_text(value)
    if not folded or folded == "n/a":
        return True
    bad_labels = {
        "retour a categorie",
        "back to category",
        "retour boutique",
        "back to shop",
    }
    return any(folded == label or folded.startswith(f"{label} ") for label in bad_labels)


def _main_entity_from_features(*, title: str, h1: str, features: Mapping[str, Any]) -> str:
    candidates = [
        _clean_text(features.get("product_name")),
        _clean_text(features.get("primary_entity")),
        h1,
        title,
    ]
    for candidate in candidates:
        if candidate and not _is_bad_main_entity_label(candidate):
            return candidate
    return "n/a"


def _page_fact_conflict_reason(features: Mapping[str, Any]) -> str | None:
    segments = _url_path_segments(features)
    if segments and segments[0] in {"store", "vendor", "vendeur", "boutique"}:
        return "meta_description_unsupported_page_context"

    entity_candidates = [
        _clean_text(features.get(key))
        for key in ("title", "h1", "primary_entity", "product_name")
        if _clean_text(features.get(key))
    ]
    if entity_candidates and all(_is_bad_main_entity_label(candidate) for candidate in entity_candidates):
        return "meta_description_entity_mismatch"

    if _conflicting_slug_tokens(features):
        return "meta_description_page_fact_conflict"

    category_context = _folded_text(
        " ".join(
            [
                _clean_text(features.get("category_name")),
                *_category_path_from_url(features),
            ]
        )
    )
    page_context = _folded_text(
        " ".join(
            _clean_text(features.get(key))
            for key in ("title", "h1", "primary_entity", "product_name", "cms_visible_description")
            if _clean_text(features.get(key))
        )
    )
    if "monochrome" in page_context and re.search(r"\b(couleur|color)\b", category_context):
        return "meta_description_page_fact_conflict"
    return None


def _sensitive_personal_care_context(features: Mapping[str, Any]) -> bool:
    context = _folded_text(
        " ".join(
            [
                _clean_text(features.get(key))
                for key in ("url", "title", "h1", "category_name", "primary_entity", "product_name")
                if _clean_text(features.get(key))
            ]
            + _category_path_from_url(features)
        )
    )
    sensitive_markers = (
        "anti age",
        "anti tache",
        "beaute",
        "contour des yeux",
        "creme",
        "ecran solaire",
        "exfoliant",
        "hydrat",
        "peau",
        "sante",
        "serum",
        "soin du visage",
        "spf",
        "sunscreen",
        "skincare",
    )
    return any(marker in context for marker in sensitive_markers)


def _safe_text_tokens(value: Any, *, max_items: int = 12) -> list[str]:
    tokens: list[str] = []
    for token in re.split(r"[^a-z0-9]+", _folded_text(value)):
        if len(token) < 4 or token in _TOKEN_STOPWORDS or token.isdigit():
            continue
        tokens.append(token)
    return list(dict.fromkeys(tokens))[:max_items]


def _display_word_tokens(value: Any) -> list[str]:
    return re.findall(r"[^\W_][\w'/-]*", _clean_text(value), re.UNICODE)


def _combine_with_phrase(match: re.Match[str]) -> str:
    left = _clean_text(match.group(1))
    right = _clean_text(match.group(2))
    if " and " in left.lower():
        left = re.sub(r"\s+and\s+", ", ", left, flags=re.IGNORECASE)
    return f"with {left} and {right}"


def _strip_repeated_entity_prefix(
    fragment: str,
    *,
    entity: str,
    min_remaining_chars: int = 24,
    min_remaining_words: int = 4,
) -> str:
    text = _clean_text(fragment)
    entity_tokens = [_folded_text(token) for token in _display_word_tokens(entity)]
    fragment_words = _display_word_tokens(text)
    if len(entity_tokens) < 2 or len(fragment_words) < len(entity_tokens):
        return text

    fragment_tokens = [_folded_text(token) for token in fragment_words]
    max_prefix = min(len(entity_tokens), len(fragment_tokens))
    prefix_len = 0
    for index in range(max_prefix):
        if fragment_tokens[index] != entity_tokens[index]:
            break
        prefix_len += 1
    if prefix_len < max(2, min(3, len(entity_tokens))):
        return text

    pattern = r"^\s*" + r"\s+".join(re.escape(word) for word in fragment_words[:prefix_len]) + r"\b[\s,;:-]*"
    stripped = re.sub(pattern, "", text, count=1, flags=re.IGNORECASE)
    if len(stripped) < min_remaining_chars or _meta_word_count(stripped) < min_remaining_words:
        return text
    return _trim_source_fragment(stripped) or text


def _strip_leading_entity_words_from_numeric_spec(fragment: str, *, entity: str) -> str:
    if not _numeric_tokens(fragment):
        return _clean_text(fragment)
    words = _display_word_tokens(fragment)
    if len(words) < 4:
        return _clean_text(fragment)
    entity_tokens = {
        *(_folded_text(token) for token in _display_word_tokens(entity)),
        *_safe_text_tokens(entity, max_items=30),
    }
    strip_count = 0
    for word in words:
        folded = _folded_text(word)
        if folded not in entity_tokens or any(char.isdigit() for char in folded):
            break
        strip_count += 1
    if strip_count < 2 or strip_count >= len(words) - 2:
        return _clean_text(fragment)
    stripped = _trim_source_fragment(" ".join(words[strip_count:]))
    if len(stripped) < 18 or not _numeric_tokens(stripped):
        return _clean_text(fragment)
    return stripped


_DESCRIPTION_FIELD_NAMES = (
    "cms_visible_description",
    "cms_excerpt",
    "cms_short_description",
    "short_description",
    "visible_description",
    "product_description",
    "category_description",
    "excerpt",
    "description",
)

_DESCRIPTION_TERM_BANNED_FRAGMENTS = {
    "acheter",
    "ajouter",
    "appliquez",
    "appliquer",
    "avis",
    "cart",
    "checkout",
    "collagene",
    "collagène",
    "commande",
    "commentaire",
    "compatible",
    "compatibilite",
    "compatibilité",
    "contact",
    "contour des yeux",
    "delivery",
    "discount",
    "disponible",
    "different de la photo",
    "différent de la photo",
    "elastine",
    "env",
    "env.",
    "fini le souci",
    "élastine",
    "garantie",
    "gouttes",
    "hydratante",
    "eclaircissante",
    "éclaircissante",
    "antioxydante",
    "livraison",
    "meilleur",
    "molecule",
    "molécule",
    "nettoie la peau",
    "nous vous recommandons",
    "offre un",
    "offre une",
    "panier",
    "payment",
    "paiement",
    "peaux sensibles",
    "peut etre un peut different",
    "peut être un peu différent",
    "polyvalence",
    "prix",
    "promo",
    "rapidement",
    "rapide",
    "rating",
    "reduction",
    "rendent",
    "regulant",
    "régulant",
    "review",
    "recommandons",
    "shipping",
    "stimule",
    "stock",
    "superbe",
    "hors pair",
    "intelligent",
    "capturer l'action",
    "tdiscount",
    "utilisation",
    "utiliser",
    "wishlist",
}


def _strip_html(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"</(?:p|li|br|div|tr|h[1-6])\s*>", ". ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return _clean_text(unescape(text))


def _description_source_text(features: Mapping[str, Any]) -> str:
    snippets: list[str] = []
    for field_name in _DESCRIPTION_FIELD_NAMES:
        raw = features.get(field_name)
        if isinstance(raw, Mapping):
            raw = raw.get("rendered") or raw.get("raw") or raw.get("value")
        text = _strip_html(raw)
        if text:
            snippets.append(text)
    return " ".join(snippets)


def _description_clauses(text: str) -> list[str]:
    text = re.sub(
        r"\s*[-\u2013\u2014]\s*(?=[A-Za-zÀ-ÿ][^.;|•\n]{0,40}:)",
        ". ",
        text,
    )
    clauses: list[str] = []
    for raw in re.split(r"(?<=[.!?])\s+|\s+[–—-]\s+|\s+\|\s+|[\n\r;•]+", text):
        clause = _clean_text(raw).strip(" -–—:;,.")
        if clause:
            clauses.append(clause)
    return clauses


def _short_source_sentence_for_scan(sentence: str) -> str:
    text = _clean_text(sentence).strip(" -–—:;,.")
    if len(text) <= 140:
        return text

    variants: list[str] = []
    for pattern in (
        r",\s+gr[âaà]ce\b",
        r",\s+avec\b",
        r",\s+pour\b",
        r"\s+afin\s+",
    ):
        prefix = re.split(pattern, text, maxsplit=1, flags=re.IGNORECASE)[0]
        if prefix != text:
            variants.append(prefix)
    variants.append(_safe_sentence_fragment(text, max_words=14))
    variants.append(_safe_sentence_fragment(text, max_words=12))

    for candidate in variants:
        candidate = _trim_source_fragment(candidate)
        folded = _folded_text(candidate)
        if not (40 <= len(candidate) <= 140):
            continue
        if _meta_word_count(candidate) < 6:
            continue
        if _text_artifact_reason(candidate):
            continue
        if any(fragment in folded for fragment in _DESCRIPTION_TERM_BANNED_FRAGMENTS):
            continue
        return candidate
    return ""


def _sentence_tokens(value: Any) -> set[str]:
    return set(_safe_text_tokens(value, max_items=80))


def _meta_word_count(value: Any) -> int:
    return len(re.findall(r"[^\W\d_][\w'-]*", _clean_text(value), re.UNICODE))


def _source_sentence_is_title_like(sentence: str, *, features: Mapping[str, Any]) -> bool:
    folded_sentence = _folded_text(sentence)
    for key in ("h1", "title", "primary_entity", "product_name"):
        folded_anchor = _folded_text(str(features.get(key) or "").split("|", 1)[0])
        if folded_anchor and (
            folded_sentence == folded_anchor
            or folded_sentence.startswith(f"{folded_anchor} /")
            or folded_sentence.startswith(f"{folded_anchor} -")
        ):
            return True
    sentence_tokens = _sentence_tokens(sentence)
    if not sentence_tokens:
        return True
    anchor_tokens = set(_anchor_tokens(features))
    if not anchor_tokens:
        return False
    overlap = sentence_tokens & anchor_tokens
    extra_tokens = sentence_tokens - anchor_tokens
    if len(sentence_tokens) <= 12 and len(overlap) >= max(3, int(len(sentence_tokens) * 0.75)) and len(extra_tokens) < 2:
        return True
    return len(sentence_tokens) <= 6 and len(overlap) >= max(1, len(sentence_tokens) - 1)


_SAFE_SOURCE_IDENTIFIER_TOKENS = {
    "ddr",
    "hdd",
    "hdmi",
    "led",
    "lcd",
    "oled",
    "ram",
    "rgb",
    "ssd",
    "usb",
    "wifi",
}


def _source_sentence_foreign_identifiers(sentence: str, *, features: Mapping[str, Any]) -> list[str]:
    context = _folded_text(
        " ".join(
            [
                *(
                    _clean_text(features.get(key))
                    for key in ("title", "h1", "primary_entity", "product_name", "category_name", "url")
                    if _clean_text(features.get(key))
                ),
                *_category_path_from_url(features),
            ]
        )
    )
    compact_context = re.sub(r"[^a-z0-9]+", "", context)
    foreign: list[str] = []
    for raw_token in re.findall(r"\b[A-Za-z0-9][A-Za-z0-9/-]{2,}\b", sentence):
        folded = _folded_text(raw_token)
        compact = re.sub(r"[^a-z0-9]+", "", folded)
        if len(compact) < 4 or compact in _SAFE_SOURCE_IDENTIFIER_TOKENS:
            continue
        if folded in context or compact in compact_context:
            continue
        has_letter = any(char.isalpha() for char in raw_token)
        has_digit = any(char.isdigit() for char in raw_token)
        is_code_like = has_letter and has_digit and (raw_token.upper() == raw_token or "-" in raw_token or "/" in raw_token)
        is_brand_like = raw_token.isalpha() and raw_token.upper() == raw_token and len(raw_token) >= 4
        if is_code_like or is_brand_like:
            foreign.append(raw_token)
    return list(dict.fromkeys(foreign))


def _source_sentence_scan(features: Mapping[str, Any]) -> tuple[list[str], Counter[str]]:
    text = _description_source_text(features)
    if not text:
        return [], Counter({"missing_source_description": 1})

    context_tokens = _fact_context_tokens(features)
    anchor_tokens = set(_anchor_tokens(features))
    categories = {_folded_text(item) for item in _category_path_from_url(features)}
    candidates = _description_clauses(text)
    sentences: list[str] = []
    rejected_reasons: Counter[str] = Counter()
    accepted_from_source = False
    for raw_sentence in candidates:
        sentence = _clean_text(raw_sentence).strip(" -–—:;,.")
        if not sentence:
            continue
        sentence = _short_source_sentence_for_scan(sentence)
        if not sentence:
            rejected_reasons["source_sentence_length"] += 1
            continue
        folded = _folded_text(sentence)
        if _text_artifact_reason(sentence):
            rejected_reasons["source_sentence_text_artifact"] += 1
            continue
        min_length = 6 if accepted_from_source else 12
        if len(sentence) < min_length or len(sentence) > 140:
            rejected_reasons["source_sentence_length"] += 1
            continue
        if any(fragment in folded for fragment in _DESCRIPTION_TERM_BANNED_FRAGMENTS):
            rejected_reasons["source_sentence_forbidden_claim"] += 1
            continue
        if not re.search(r"[^\W\d_]{4,}", sentence, re.UNICODE):
            rejected_reasons["source_sentence_no_words"] += 1
            continue
        sentence_tokens = _sentence_tokens(sentence)
        if not sentence_tokens:
            rejected_reasons["source_sentence_no_safe_tokens"] += 1
            continue
        if _source_sentence_is_title_like(sentence, features=features):
            if not accepted_from_source and sentence_tokens and not sentence_tokens.isdisjoint(anchor_tokens):
                accepted_from_source = True
            rejected_reasons["source_sentence_title_like"] += 1
            continue

        has_anchor = bool(anchor_tokens and not sentence_tokens.isdisjoint(anchor_tokens))
        has_category = bool(categories and not sentence_tokens.isdisjoint(categories))
        has_context = bool(context_tokens and len(sentence_tokens & context_tokens) >= 2)
        if not (accepted_from_source or has_anchor or has_category or has_context):
            rejected_reasons["source_sentence_not_grounded"] += 1
            continue
        if _source_sentence_foreign_identifiers(sentence, features=features):
            rejected_reasons["source_sentence_foreign_identifier"] += 1
            continue
        sentences.append(sentence)
        accepted_from_source = True
        if len(sentences) >= 3:
            break
    if not sentences and not rejected_reasons:
        rejected_reasons["source_sentence_none_found"] += 1
    return sentences, rejected_reasons


def _safe_source_sentences(features: Mapping[str, Any]) -> list[str]:
    sentences, _ = _source_sentence_scan(features)
    return sentences


def _source_sentence_rejected_reasons(features: Mapping[str, Any]) -> dict[str, int]:
    _, rejected_reasons = _source_sentence_scan(features)
    return dict(rejected_reasons)


def _safe_description_terms(features: Mapping[str, Any]) -> list[str]:
    sentence_terms: list[str] = []
    for sentence in _safe_source_sentences(features):
        sentence_terms.extend(_safe_text_tokens(sentence, max_items=12))
    if sentence_terms:
        return list(dict.fromkeys(sentence_terms))[:10]

    text = _description_source_text(features)
    if not text:
        return []
    folded = _folded_text(text)
    if any(fragment in folded for fragment in _DESCRIPTION_TERM_BANNED_FRAGMENTS):
        return []

    values: list[str] = []
    for token in re.split(r"[^a-z0-9]+", folded):
        if len(token) < 4 or token in _TOKEN_STOPWORDS or token.isdigit():
            continue
        if any(fragment in token for fragment in _DESCRIPTION_TERM_BANNED_FRAGMENTS):
            continue
        if any(char.isdigit() for char in token):
            continue
        values.append(token)
    return list(dict.fromkeys(values))[:10]


def _category_path_from_url(features: Mapping[str, Any]) -> list[str]:
    segments = _url_path_segments(features)
    ignored = {"categorie-produit", "produit", "product", "products", "category", "categories", "store", "vendor"}
    if _page_type_from_features(features) == "category":
        category_segments = [segment for segment in segments if segment not in ignored]
    else:
        category_segments = [segment for segment in segments[:-1] if segment not in ignored]
    return [_display_path_segment(segment) for segment in category_segments[-4:]]


def _fact_context_tokens(features: Mapping[str, Any]) -> set[str]:
    context_parts = [
        _clean_text(features.get(key))
        for key in ("title", "h1", "primary_entity", "product_name", "category_name", "url")
        if _clean_text(features.get(key))
    ]
    context_parts.extend(_category_path_from_url(features))
    return set(_safe_text_tokens(" ".join(context_parts), max_items=80))


def _jsonld_product_objects(features: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    objects = features.get("jsonld_objects")
    if not isinstance(objects, list):
        return []
    products: list[Mapping[str, Any]] = []
    for item in objects:
        if not isinstance(item, Mapping):
            continue
        raw_type = item.get("@type")
        types = raw_type if isinstance(raw_type, list) else [raw_type]
        if any(str(kind).lower() == "product" for kind in types):
            products.append(item)
    return products


def _jsonld_brand(features: Mapping[str, Any]) -> str:
    for product in _jsonld_product_objects(features):
        brand = product.get("brand")
        if isinstance(brand, Mapping):
            value = brand.get("name")
        else:
            value = brand
        text = _clean_text(value)
        if text and len(text) <= 80:
            return text
    return ""


def _safe_nlp_topics(nlp_signals: Mapping[str, Any] | None, *, features: Mapping[str, Any]) -> list[str]:
    if not isinstance(nlp_signals, Mapping):
        return []
    topics = nlp_signals.get("topics")
    if not isinstance(topics, list):
        return []
    values: list[str] = []
    context_tokens = _fact_context_tokens(features)
    banned = {
        "acheter",
        "ajouter",
        "choix",
        "disponible",
        "garantie",
        "livraison",
        "meilleur",
        "option",
        "page",
        "panier",
        "prix",
        "promo",
        "store",
        "tdiscount",
        "variation",
        "vendu",
    }
    site_tokens = set(_safe_text_tokens(_site_name_from_features(features), max_items=6))
    for item in topics:
        raw = item.get("topic") if isinstance(item, Mapping) else item
        value = _folded_text(raw)
        if len(value) < 4 or value in banned or value in _TOKEN_STOPWORDS or value in site_tokens:
            continue
        if any(char.isdigit() for char in value):
            continue
        if context_tokens and value not in context_tokens:
            continue
        values.append(value)
    return list(dict.fromkeys(values))[:8]


def _safe_nlp_entities(nlp_signals: Mapping[str, Any] | None, *, features: Mapping[str, Any]) -> list[str]:
    if not isinstance(nlp_signals, Mapping):
        return []
    entities = nlp_signals.get("entities")
    if not isinstance(entities, list):
        return []
    values: list[str] = []
    context_tokens = _fact_context_tokens(features)
    allowed_labels = {"ORG", "PRODUCT", "MISC"}
    banned_fragments = {
        "ajouter",
        "avis",
        "brand",
        "commentaire",
        "compare",
        "compare sku",
        "disponible",
        "email",
        "garantie",
        "gt store",
        "livraison",
        "marketplace",
        "mega",
        "name",
        "note",
        "nom du magasin",
        "our press",
        "panier",
        "parfait",
        "pauvre",
        "prix",
        "products found",
        "quantite",
        "review",
        "sku",
        "statut",
        "stock",
        "soyez",
        "taux",
        "tdiscount",
        "tri",
        "tunisie",
        "vendu",
        "vue filter",
    }
    site_tokens = set(_safe_text_tokens(_site_name_from_features(features), max_items=6))
    for item in entities:
        if not isinstance(item, Mapping):
            continue
        label = str(item.get("label") or "").upper()
        text = _clean_text(item.get("text"))
        folded = _folded_text(text)
        if label not in allowed_labels or len(text) < 3 or len(text) > 80:
            continue
        if any(char.isdigit() for char in folded):
            continue
        if any(fragment in folded for fragment in banned_fragments):
            continue
        entity_tokens = set(_safe_text_tokens(text, max_items=8))
        if site_tokens and entity_tokens and not entity_tokens.isdisjoint(site_tokens):
            continue
        if context_tokens and entity_tokens and entity_tokens.isdisjoint(context_tokens):
            continue
        values.append(text)
    return list(dict.fromkeys(values))[:8]


def build_meta_description_fact_pack(
    *,
    features: Mapping[str, Any],
    current_draft: str,
    nlp_signals: Mapping[str, Any] | None = None,
) -> MetaDescriptionFactPack:
    page_type = _page_type_from_features(features)
    title = _clean_text(features.get("title")) or "n/a"
    h1 = _clean_text(features.get("h1")) or "n/a"
    main_entity = _main_entity_from_features(title=title, h1=h1, features=features)
    current_meta = _clean_text(features.get("meta_description")) or "missing"
    url = _clean_text(features.get("url")) or "n/a"
    schema_types = features.get("jsonld_types") if isinstance(features.get("jsonld_types"), list) else []
    safe_entities = _safe_nlp_entities(nlp_signals, features=features)
    verified_brand = _jsonld_brand(features)
    if verified_brand:
        safe_entities.insert(0, verified_brand)
    safe_entities = list(dict.fromkeys(safe_entities))[:8]
    safe_source_sentences = _safe_source_sentences(features)
    safe_description_terms = _safe_description_terms(features)
    source_for_numbers = " ".join(
        _clean_text(value)
        for value in (title, h1, url, current_meta, current_draft, *safe_source_sentences)
        if _clean_text(value) and _clean_text(value) != "n/a"
    )
    return {
        "language": _language_hint(features),
        "site_name": _site_name_from_features(features),
        "page_type": page_type,
        "main_entity": main_entity,
        "title": title,
        "h1": h1,
        "url": url,
        "current_meta": current_meta,
        "current_draft": _clean_text(current_draft) or "n/a",
        "schema_types": [str(item) for item in schema_types[:8]],
        "category_path": _category_path_from_url(features),
        "safe_topics": _safe_nlp_topics(nlp_signals, features=features),
        "safe_entities": safe_entities,
        "safe_source_sentences": safe_source_sentences,
        "safe_description_terms": safe_description_terms,
        "allowed_numbers": sorted(_numeric_tokens(source_for_numbers)),
        "forbidden_entities": _conflicting_slug_tokens(features),
        "content_depth": {
            "word_count": int(features.get("word_count") or (nlp_signals or {}).get("word_count") or 0),
            "h2_count": int(features.get("h2_count") or 0),
            "h3_count": int(features.get("h3_count") or 0),
        },
    }


def _fact_pack_lines(fact_pack: MetaDescriptionFactPack) -> str:
    lines = [
        f"Language: {fact_pack['language']}",
        f"Site name: {fact_pack['site_name']}",
        f"Page type: {fact_pack['page_type']}",
        f"Main entity: {fact_pack['main_entity']}",
        f"URL: {fact_pack['url']}",
        f"Title: {fact_pack['title']}",
        f"H1: {fact_pack['h1']}",
        f"Current meta description: {fact_pack['current_meta']}",
        f"Current weak draft to improve: {fact_pack['current_draft']}",
        f"Schema types: {', '.join(fact_pack['schema_types']) or 'none'}",
        f"Category path: {', '.join(fact_pack['category_path']) or 'none'}",
        f"Safe topics: {', '.join(fact_pack['safe_topics']) or 'none'}",
        f"Safe entities: {', '.join(fact_pack['safe_entities']) or 'none'}",
        f"Safe source sentences: {' | '.join(fact_pack['safe_source_sentences']) or 'none'}",
        f"Visible description terms: {', '.join(fact_pack['safe_description_terms']) or 'none'}",
        f"Allowed numeric facts: {', '.join(fact_pack['allowed_numbers']) or 'none'}",
        f"Forbidden entities: {', '.join(fact_pack['forbidden_entities']) or 'none'}",
        (
            "Content depth: "
            f"{fact_pack['content_depth']['word_count']} words, "
            f"{fact_pack['content_depth']['h2_count']} H2, "
            f"{fact_pack['content_depth']['h3_count']} H3"
        ),
    ]
    return "\n".join(lines)


def _fact_pack_summary(fact_pack: MetaDescriptionFactPack) -> dict[str, Any]:
    return {
        "main_entity": fact_pack["main_entity"],
        "site_name": fact_pack["site_name"],
        "page_type": fact_pack["page_type"],
        "category_path": fact_pack["category_path"],
        "safe_topics": fact_pack["safe_topics"],
        "safe_entities": fact_pack["safe_entities"],
        "safe_source_sentences": fact_pack["safe_source_sentences"],
        "safe_description_terms": fact_pack["safe_description_terms"],
        "forbidden_entities": fact_pack["forbidden_entities"],
        "allowed_numbers": fact_pack["allowed_numbers"],
        "schema_types": fact_pack["schema_types"],
    }


def _display_main_entity(value: str) -> str:
    text = _clean_text(value)
    text = re.sub(r"\s*\|\s*Marketplace\s+[^|]+$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^Archives\s+des?\s+", "", text, flags=re.IGNORECASE)
    return _clean_text(text)


def _restore_verified_entity_casing(text: str, fact_pack: MetaDescriptionFactPack) -> str:
    restored = _clean_text(text)
    for entity in fact_pack.get("safe_entities", []):
        value = _clean_text(entity)
        if len(value) < 3 or not value.isupper():
            continue
        folded = _folded_text(value)
        if folded in _TOKEN_STOPWORDS or folded in {"tunis", "tunisie"}:
            continue
        restored = re.sub(rf"\b{re.escape(value)}\b", value, restored, flags=re.IGNORECASE)
    return _clean_text(restored)


_FRENCH_PRODUCT_TYPE_NORMALIZATIONS = (
    {
        "english": "refrigerator",
        "french": "Réfrigérateur",
        "category_cues": {"refrigerateur", "refrigerateurs"},
    },
    {
        "english": "dishwasher",
        "french": "Lave-vaisselle",
        "category_cues": {"lave vaisselle"},
    },
    {
        "english": "washing machine",
        "french": "Lave-linge",
        "category_cues": {"lave linge"},
    },
)


def _normalize_french_entity_terms(entity: str, fact_pack: MetaDescriptionFactPack) -> str:
    """Keep product names readable in French without inventing new facts.

    Some stores keep English product-type nouns in WooCommerce titles while
    their URL/category is French. We only translate those type nouns when the
    category path confirms the same product family.
    """
    text = _clean_text(entity)
    if not text or not _is_french_language(fact_pack["language"]):
        return text

    category_context = _folded_text(" ".join(fact_pack.get("category_path", [])))
    for mapping in _FRENCH_PRODUCT_TYPE_NORMALIZATIONS:
        cues = mapping["category_cues"]
        if cues and not any(cue in category_context for cue in cues):
            continue
        english = str(mapping["english"])
        french = str(mapping["french"])

        brand_first_pattern = re.compile(
            rf"^([A-Z0-9][A-Z0-9&.-]{{1,24}})\s+{re.escape(english)}\b",
            flags=re.IGNORECASE,
        )

        def replace_brand_first(match: re.Match[str]) -> str:
            return f"{french} {match.group(1)}"

        text = brand_first_pattern.sub(replace_brand_first, text, count=1)
        text = re.sub(rf"\b{re.escape(english)}\b", french, text, flags=re.IGNORECASE)

    text = re.sub(
        r"\s*,\s*(NOIR|BLANC|ROUGE|BLEU|VERT|GRIS|INOX)\b",
        lambda match: f" {match.group(1).lower()}",
        text,
    )
    text = re.sub(r"\bMonochome\b", "Monochrome", text, flags=re.IGNORECASE)
    return _clean_text(text)


def _verified_brand_label(fact_pack: MetaDescriptionFactPack) -> str:
    raw_source = " ".join(
        _clean_text(fact_pack.get(key))
        for key in ("main_entity", "title", "h1")
        if _clean_text(fact_pack.get(key))
    )
    source = _folded_text(raw_source)
    for entity in fact_pack.get("safe_entities", []):
        value = _clean_text(entity)
        folded = _folded_text(value)
        if not value.isupper() or len(value) < 3:
            continue
        if folded in _TOKEN_STOPWORDS or folded in {"tunis", "tunisie"}:
            continue
        if not re.fullmatch(r"[A-Z0-9&.-]{3,24}", value):
            continue
        if folded and folded in source:
            return value

    uppercase_words: list[str] = []
    for match in re.finditer(r"\b[A-Z][A-Z0-9&.-]{2,24}\b", raw_source):
        value = match.group(0)
        folded = _folded_text(value)
        if not value.isalpha() or folded in _TOKEN_STOPWORDS:
            continue
        if folded in {"noir", "blanc", "rouge", "bleu", "vert", "gris", "inox"}:
            continue
        if value not in uppercase_words:
            uppercase_words.append(value)
    if len(uppercase_words) == 1:
        return uppercase_words[0]
    return ""


def _french_product_family_entity(entity: str, fact_pack: MetaDescriptionFactPack) -> str:
    """Build a cleaner French product label from verified family context.

    This avoids copying noisy WooCommerce title fragments into publishable meta
    descriptions when the category and safe facts already identify the product
    family. It is intentionally conservative and only emits labels for families
    with reliable extraction rules.
    """
    if not _is_french_language(fact_pack["language"]):
        return ""
    category_context = _folded_text(" ".join(fact_pack.get("category_path", [])))
    source_context = _folded_text(
        " ".join(
            [
                entity,
                fact_pack.get("title", ""),
                fact_pack.get("h1", ""),
                *fact_pack.get("safe_source_sentences", []),
            ]
        )
    )

    if "plaque de cuisson" not in category_context:
        return ""

    brand = _verified_brand_label(fact_pack)
    if not brand:
        return ""

    specs: list[str] = []
    burner_match = re.search(r"\b(\d{1,2})\s*(?:feux?|bruleurs?)\b", source_context)
    if burner_match:
        specs.append(f"{burner_match.group(1)} feux")
    if re.search(r"\bgaz\b", source_context):
        specs.append("gaz")
    size_match = re.search(r"\b(\d{2,3})\s*cm\b", source_context)
    if size_match:
        specs.append(f"{size_match.group(1)} cm")

    if not specs:
        return ""
    return _clean_text(" ".join(["la plaque de cuisson", brand, *specs]))


def _product_display_entity(fact_pack: MetaDescriptionFactPack) -> str:
    entity = _restore_verified_entity_casing(_display_main_entity(fact_pack["main_entity"]), fact_pack)
    entity = _normalize_french_entity_terms(entity, fact_pack)
    entity = _polish_spec_fragment(entity)
    return _french_product_family_entity(entity, fact_pack) or entity


def _join_display_terms(values: list[str], *, max_items: int = 3) -> str:
    cleaned: list[str] = []
    for value in values:
        text = _clean_text(value)
        if not text:
            continue
        if text.lower() in {item.lower() for item in cleaned}:
            continue
        cleaned.append(text)
        if len(cleaned) >= max_items:
            break
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    return f"{', '.join(cleaned[:-1])} et {cleaned[-1]}"


def _title_spec_fragment(fact_pack: MetaDescriptionFactPack) -> str:
    source = _clean_text(f"{fact_pack.get('main_entity', '')} {fact_pack.get('title', '')}")
    folded = _folded_text(source)
    is_french = _is_french_language(fact_pack["language"])
    fragments: list[str] = []

    def add_fragment(value: str) -> None:
        text = _clean_text(value)
        if text and text.lower() not in {item.lower() for item in fragments}:
            fragments.append(text)

    if re.search(r"\bso[-\s]?dimm\b", folded):
        add_fragment("format SO-DIMM" if is_french else "SO-DIMM format")
    elif re.search(r"\bdimm\b", folded):
        add_fragment("format DIMM" if is_french else "DIMM format")

    ddr_match = re.search(r"\bddr\s*([3-6])\b", folded)
    if ddr_match:
        add_fragment(f"DDR{ddr_match.group(1)}")

    capacity_match = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(go|gb)\b", folded)
    if capacity_match:
        value = capacity_match.group(1).replace(",", ".")
        unit = "Go" if capacity_match.group(2) == "go" else "GB"
        add_fragment(f"capacit\u00e9 {value} {unit}" if is_french else f"{value} {unit} capacity")

    memory_speed_match = re.search(r"\b(\d{3,5})\s*mhz\b", folded)
    if memory_speed_match:
        value = memory_speed_match.group(1)
        add_fragment(f"fr\u00e9quence {value} MHz" if is_french else f"{value} MHz frequency")

    if "no frost" in folded or "nofrost" in folded:
        add_fragment("No Frost")

    litre_match = re.search(r"\b(\d{2,4})\s*(?:l|litres?)\b", folded)
    if litre_match and not any(re.search(r"\b(go|gb|mhz)\b", _folded_text(item)) for item in fragments):
        value = litre_match.group(1)
        add_fragment(f"capacit\u00e9 {value} L" if is_french else f"{value} L capacity")

    power_match = re.search(r"\b(\d{2,5})\s*w(?:\s*/\s*(\d{2,5})\s*va)?\b", folded)
    if power_match:
        if power_match.group(2):
            add_fragment(f"{power_match.group(1)}W / {power_match.group(2)}VA")
        else:
            add_fragment(f"{power_match.group(1)}W")

    if len(fragments) < 2:
        return ""
    return _join_display_terms(fragments, max_items=4)


def _source_sentence_too_close_to_entity(sentence: str, *, fact_pack: MetaDescriptionFactPack | None) -> bool:
    if fact_pack is None:
        return False
    entity_tokens = _sentence_tokens(fact_pack.get("main_entity"))
    sentence_tokens = _sentence_tokens(sentence)
    if len(entity_tokens) < 3 or len(sentence_tokens) < 3:
        return False
    overlap = sentence_tokens & entity_tokens
    overlap_ratio = len(overlap) / max(len(sentence_tokens), 1)
    extra_tokens = sentence_tokens - entity_tokens
    return overlap_ratio >= 0.65 and len(extra_tokens) <= 3


def _source_sentences_for_fragment(
    sentences: list[str],
    *,
    fact_pack: MetaDescriptionFactPack | None,
) -> list[str]:
    if len(sentences) <= 1:
        return sentences
    filtered = [
        sentence
        for sentence in sentences
        if not _source_sentence_too_close_to_entity(sentence, fact_pack=fact_pack)
    ]
    return filtered or sentences


def _safe_sentence_fragment(sentence: str, *, max_words: int = 8) -> str:
    text = _clean_text(sentence)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Ý])", " ", text)
    text = _strip_unverified_claim_words(text)
    text = re.sub(r"\bCapacit[eé]\s+brut\b", "Capacité brute", text, flags=re.IGNORECASE)
    text = re.sub(
        r"(\d+\s+br[ûu]leurs?\s+[àa]\s+gaz),?\s+l'un\s+triple\s+couronnes?",
        r"\1 dont un brûleur triple couronne",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b(\d+)\s*m\s+Ah\b", r"\1mAh", text)
    text = re.sub(r"\b(\d+)\s*mm\b", r"\1mm", text, flags=re.IGNORECASE)
    words = re.findall(r"[^\W_][\w'/-]*", text, re.UNICODE)
    if not words:
        return ""
    if (
        len(words) > max_words
        and _folded_text(words[max_words - 1]) == "triple"
        and _folded_text(words[max_words]) == "couronne"
    ):
        max_words += 1
    if len(words) > max_words and _folded_text(words[max_words]) in {"avec", "pendant", "pour", "via"}:
        max_words = min(len(words), max_words + 3)
    fragment = " ".join(words[:max_words]).rstrip(" .!?;:")
    return _trim_source_fragment(_polish_spec_fragment(fragment))


def _strip_unverified_claim_words(value: str) -> str:
    text = _clean_text(value)
    risky_word_patterns = (
        r"\br[eé]sistant(?:e|es|s)?\b",
        r"\brobuste(?:s)?\b",
        r"\bdurable(?:s)?\b",
        r"\bperformant(?:e|es|s)?\b",
        r"\bpratique(?:s)?\b",
        r"\bfiable(?:s)?\b",
        r"\befficace(?:s)?\b",
    )
    for pattern in risky_word_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\s)/\s*|\s*/(?=\s)", " ", text)
    text = re.sub(r"\s+([,.;:/])", r"\1", text)
    text = re.sub(r"([:/])\s*([,.;])", r"\2", text)
    text = re.sub(r"\s*/\s*$", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return _clean_text(text).strip(" ,.;:/")


def _polish_spec_fragment(fragment: str) -> str:
    text = _clean_text(fragment)
    replacements = {
        r"\bCapacite\b": "Capacit\u00e9",
        r"\bDebit\b": "d\u00e9bit",
        r"\bdebit\b": "d\u00e9bit",
        r"\bDuree\b": "dur\u00e9e",
        r"\bduree\b": "dur\u00e9e",
        r"\bEcran\b": "\u00e9cran",
        r"\becran\b": "\u00e9cran",
        r"\bmemoire\b": "m\u00e9moire",
        r"\bNumerisation\b": "num\u00e9risation",
        r"\bnumerisation\b": "num\u00e9risation",
        r"\bTelecopie\b": "t\u00e9l\u00e9copie",
        r"\btelecopie\b": "t\u00e9l\u00e9copie",
        r"\bTemoin\b": "t\u00e9moin",
        r"\btemoin\b": "t\u00e9moin",
        r"\busee\b": "us\u00e9e",
        r"\bPave\b": "pav\u00e9",
        r"\bpave\b": "pav\u00e9",
        r"\bNumerique\b": "num\u00e9rique",
        r"\bnumerique\b": "num\u00e9rique",
        r"\baere\b": "a\u00e9r\u00e9",
        r"\bArret\b": "arr\u00eat",
        r"\barret\b": "arr\u00eat",
        r"\bboetier\b": "bo\u00eetier",
        r"\bBoetier\b": "Bo\u00eetier",
        r"\bcamescope\b": "cam\u00e9scope",
        r"\bCamescope\b": "Cam\u00e9scope",
        r"\bdecimale\b": "d\u00e9cimale",
        r"\bDecimale\b": "D\u00e9cimale",
        r"\belements\b": "\u00e9l\u00e9ments",
        r"\bElements\b": "\u00c9l\u00e9ments",
        r"\bselecteur\b": "s\u00e9lecteur",
        r"\bSelecteur\b": "S\u00e9lecteur",
        r"\bprotegees\b": "prot\u00e9g\u00e9es",
        r"\bprotegee\b": "prot\u00e9g\u00e9e",
        r"\bproteges\b": "prot\u00e9g\u00e9s",
        r"\bprotege\b": "prot\u00e9g\u00e9",
        r"\bRegulation\b": "R\u00e9gulation",
        r"\bregulation\b": "r\u00e9gulation",
        r"\bRev[e\u00e9]tement\b": "Rev\u00eatement",
        r"\brev[e\u00e9]tement\b": "rev\u00eatement",
    }
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"\bAir\s+Pods\b", "AirPods", text, flags=re.IGNORECASE)
    text = re.sub(r"\bde\s+AirPods\b", "d'AirPods", text, flags=re.IGNORECASE)
    text = re.sub(r"\bi\s+Phone\b", "iPhone", text, flags=re.IGNORECASE)
    text = re.sub(r"\bi\s+Pad\b", "iPad", text, flags=re.IGNORECASE)
    text = re.sub(r"\bi\s+Pod\b", "iPod", text, flags=re.IGNORECASE)
    text = re.sub(r"^Shop\s+the\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^Shop\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^It\s+combines\s+", "combines ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bcombines\s+(.{3,60}?)\s+with\s+(.{3,60})$", _combine_with_phrase, text, flags=re.IGNORECASE)
    text = re.sub(
        r"\bCapacit\u00e9\s+de\s+[A-Za-z\u00c0-\u017f]+\b",
        "Capacit\u00e9",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bVitesse de l['\u2019]horloge de la m\u00e9moire\b",
        "fr\u00e9quence m\u00e9moire",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^Format de l['\u2019][A-Za-z\u00c0-\u017f]+\s+",
        "format ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"^Format (?:du|de la|de l['\u2019])\s*[A-Za-z\u00c0-\u017f]+\s+",
        "format ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b(\d+)\s*x\s+Programmes?\b", r"\1 programmes", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(\d+)\s*x\s+Programs?\b", r"\1 programs", text, flags=re.IGNORECASE)
    text = re.sub(r"\bBluetooth\s+Auxiliaire\b", "Bluetooth et auxiliaire", text, flags=re.IGNORECASE)
    text = re.sub(r"\bMonochome\b", "Monochrome", text, flags=re.IGNORECASE)
    text = re.sub(r"\bdencre\b", "d'encre", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\bImpression\s+copie\s+num\u00e9risation\s+envoi\s+et\s+t\u00e9l\u00e9copie\b",
        "impression, copie, num\u00e9risation, envoi et t\u00e9l\u00e9copie",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"\bFonctions?\s+arr\u00eat automatique\s+Fonctions?\s+de correction\b",
        "arr\u00eat automatique et fonction de correction",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^Type\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bFormat\s+(?:a|\u00e0)\s+classer\s+", "format ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+(format\s+[A-Z0-9])", r", \1", text)
    text = re.sub(
        r"\s+(?:epaisseur|\u00e9paisseur|largeur|hauteur|profondeur|longueur)"
        r"(?:\s+(?:du|de|des|la|le|l'))?(?:\s+[A-Za-z\u00c0-\u017f]+){0,3}\s+\d+$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return _clean_text(text)


def _trim_source_fragment(fragment: str) -> str:
    text = _clean_text(fragment).rstrip(" ,.;:!?")
    incomplete_phrase_patterns = (
        r"\b[Dd]ur[eé]e\s+de\s+vie(?:\s+de\s+la\s+batterie)?$",
        r"\b[Aa]utonomie\s+de\s+la\s+batterie$",
        r"\bsans\s+(?:la|le|les|un|une)?$",
        r"\b(?:[aà])\s+\d+$",
        r"\btr[eè]s\s+(?:[aà]|de|d')?$",
    )
    changed = True
    while changed:
        changed = False
        for pattern in incomplete_phrase_patterns:
            next_text = re.sub(pattern, "", text, flags=re.IGNORECASE).rstrip(" ,.;:!?")
            if next_text != text:
                text = next_text
                changed = True
    trailing_words = {
        "a",
        "an",
        "and",
        "à",
        "avec",
        "chez",
        "dans",
        "de",
        "des",
        "du",
        "en",
        "et",
        "for",
        "of",
        "ou",
        "pour",
        "sur",
        "the",
        "to",
        "with",
    }
    while text:
        words = text.split()
        if not words or _folded_text(words[-1]) not in trailing_words:
            break
        text = " ".join(words[:-1]).rstrip(" ,.;:!?")
    return text


def _shorten_followup_fragment(fragment: str, *, max_chars: int) -> str:
    text = _trim_source_fragment(fragment)
    if len(text) <= max_chars:
        return text
    source_numbers = _numeric_tokens(text)
    variants = [
        re.sub(r"^[^,;:]{3,35}\s+et\s+", "", text, count=1, flags=re.IGNORECASE),
        " ".join(text.split()[:4]),
    ]
    for variant in variants:
        candidate = _trim_source_fragment(variant)
        if source_numbers and not _numeric_tokens(candidate):
            continue
        if 10 <= len(candidate) <= max_chars and len(candidate.split()) >= 2:
            return candidate
    return ""


def _safe_source_fragment(
    sentences: list[str],
    *,
    max_words: int = 12,
    max_chars: int = 90,
    fact_pack: MetaDescriptionFactPack | None = None,
) -> str:
    parts: list[str] = []
    for sentence in _source_sentences_for_fragment(sentences, fact_pack=fact_pack):
        part = _safe_sentence_fragment(sentence, max_words=max_words)
        if fact_pack is not None:
            is_french = _is_french_language(fact_pack["language"])
            has_numeric_spec = bool(_numeric_tokens(part))
            if has_numeric_spec:
                part = _strip_leading_entity_words_from_numeric_spec(
                    part,
                    entity=_product_display_entity(fact_pack),
                )
            part = _strip_repeated_entity_prefix(
                part,
                entity=_product_display_entity(fact_pack),
                min_remaining_chars=18 if has_numeric_spec else (32 if is_french else 24),
                min_remaining_words=3 if has_numeric_spec else (5 if is_french else 4),
            )
        if not part:
            continue
        candidate = ", ".join([*parts, part]).strip()
        if len(candidate) > max_chars:
            if not parts:
                return _trim_source_fragment(part[:max_chars].rsplit(" ", 1)[0])
            remaining_chars = max_chars - len(", ".join(parts)) - 2
            if remaining_chars >= 18:
                short_part = _shorten_followup_fragment(part, max_chars=remaining_chars)
                if short_part:
                    parts.append(short_part)
            break
        parts.append(part)
    return _trim_source_fragment(", ".join(parts))


def _product_meta_template(
    *,
    fact_pack: MetaDescriptionFactPack,
    verb: str,
    source_fragment: str,
) -> str:
    category_path = [item for item in fact_pack["category_path"] if item]
    category = _category_label_for_meta(category_path)
    entity = _product_display_entity(fact_pack)
    site_name = fact_pack["site_name"]
    if not entity or not source_fragment:
        return ""

    def compact_entity(value: str) -> str:
        spaced_separator = r"\s[-\u2013\u2014]\s"
        compact_code_separator = r"(?<=[A-Z0-9])[-\u2013\u2014](?=[A-Z0-9])"
        multi_segment_code = re.search(r"\b[A-Z0-9]{2,}(?:[-\u2013\u2014][A-Z0-9]{2,}){2,}\b", value)
        separator = compact_code_separator if not re.search(spaced_separator, value) and multi_segment_code else spaced_separator
        first_segment = re.split(separator, value, maxsplit=1)[0]
        has_compactable_suffix = bool(re.search(separator, value))
        if (len(value) > 42 or has_compactable_suffix) and _meta_word_count(first_segment) >= 2 and len(first_segment) >= 18:
            return _clean_text(first_segment)
        return value

    def needs_better_shape(value: str) -> bool:
        compacted_entity = compact_entity(entity)
        return (
            len(value) > 170
            or len(value) < 135
            or _meta_word_count(value) < 16
            or (compacted_entity != entity and len(value) > 145)
        )

    if _is_french_language(fact_pack["language"]):
        category_label = category
        if len(category_path) >= 2 and category == category_path[-1]:
            category_label = f"{category}, {category_path[-2]}"

        def build(label: str, *, compact: bool = False, short_entity: bool = False) -> str:
            display_entity = compact_entity(entity) if short_entity else entity
            if not label:
                return f"{verb} {display_entity} sur {site_name} : {source_fragment}."
            if compact:
                return f"{verb} {display_entity} : {source_fragment}. Rayon : {label}."
            return f"{verb} {display_entity} sur {site_name} : {source_fragment}. Rayon : {label}."

        candidate = build(category)
        if needs_better_shape(candidate) and category_label != category:
            candidate = build(category_label)
        if needs_better_shape(candidate):
            short = build(category, short_entity=True)
            if needs_better_shape(short) and category_label != category:
                short = build(category_label, short_entity=True)
            if len(short) <= 170:
                return short
        if needs_better_shape(candidate):
            compact = build(category, compact=True, short_entity=True)
            if needs_better_shape(compact) and category_label != category:
                compact = build(category_label, compact=True, short_entity=True)
            if len(compact) <= 170:
                return compact
        return candidate

    category_label = category
    if len(category_path) >= 2 and category == category_path[-1]:
        category_label = f"{category}, {category_path[-2]}"

    def build_en(label: str, *, compact: bool = False, short_entity: bool = False) -> str:
        display_entity = compact_entity(entity) if short_entity else entity
        if not label:
            if _folded_text(source_fragment).startswith(("for ", "with ")):
                return f"{verb} {display_entity} on {site_name} {source_fragment}."
            return f"{verb} {display_entity} on {site_name}: {source_fragment}."
        if compact:
            return f"{verb} {display_entity}: {source_fragment}. Category: {label}."
        return f"{verb} {display_entity} on {site_name}: {source_fragment}. Category: {label}."

    candidate = build_en(category)
    if needs_better_shape(candidate) and category_label != category:
        candidate = build_en(category_label)
    if needs_better_shape(candidate):
        short = build_en(category, short_entity=True)
        if needs_better_shape(short) and category_label != category:
            short = build_en(category_label, short_entity=True)
        if len(short) <= 170:
            return short
    if needs_better_shape(candidate):
        compact = build_en(category, compact=True, short_entity=True)
        if needs_better_shape(compact) and category_label != category:
            compact = build_en(category_label, compact=True, short_entity=True)
        if len(compact) <= 170:
            return compact
    return candidate


def _category_meta_template(
    *,
    fact_pack: MetaDescriptionFactPack,
    verb: str,
    source_fragment: str,
) -> str:
    category = _category_label_for_meta(fact_pack["category_path"])
    site_name = fact_pack["site_name"]
    if not category or not source_fragment:
        return ""
    if _is_french_language(fact_pack["language"]):
        return f"{verb} le rayon {category} sur {site_name} : {source_fragment}."
    return f"{verb} the {category} category on {site_name}: {source_fragment}."


def _deterministic_meta_candidates(fact_pack: MetaDescriptionFactPack) -> list[str]:
    entity = (
        _product_display_entity(fact_pack)
        if fact_pack["page_type"] == "product"
        else _display_main_entity(fact_pack["main_entity"])
    )
    category = _category_label_for_meta(fact_pack["category_path"])
    candidates: list[str] = []
    if fact_pack["page_type"] == "product" and entity:
        is_french = _is_french_language(fact_pack["language"])
        verb = "Comparez" if is_french else "Compare"
        category_label = "Rayon" if is_french else "Category"
        prefix = f"{verb} {entity} {'sur' if is_french else 'on'} {fact_pack['site_name']}: "
        suffix = f". {category_label} {' :' if is_french else ':'} {category}."
        if fact_pack["safe_source_sentences"]:
            source_fragment = _safe_source_fragment(
                fact_pack["safe_source_sentences"],
                max_words=12,
                max_chars=max(40, 168 - len(prefix) - len(suffix)),
                fact_pack=fact_pack,
            )
            candidates.append(_product_meta_template(fact_pack=fact_pack, verb=verb, source_fragment=source_fragment))
        title_fragment = _title_spec_fragment(fact_pack)
        if title_fragment:
            candidates.append(_product_meta_template(fact_pack=fact_pack, verb=verb, source_fragment=title_fragment))
    if fact_pack["page_type"] == "category" and category and fact_pack["safe_source_sentences"]:
        is_french = _is_french_language(fact_pack["language"])
        verb = "Consultez" if is_french else "Browse"
        prefix = (
            f"{verb} le rayon {category} sur {fact_pack['site_name']} : "
            if is_french
            else f"{verb} the {category} category on {fact_pack['site_name']}: "
        )
        suffix = "."
        source_fragment = _safe_source_fragment(
            fact_pack["safe_source_sentences"],
            max_words=10,
            max_chars=max(40, 168 - len(prefix) - len(suffix)),
            fact_pack=fact_pack,
        )
        candidates.append(_category_meta_template(fact_pack=fact_pack, verb=verb, source_fragment=source_fragment))
    return [_clean_text(candidate) for candidate in candidates if _clean_text(candidate)]


def _extractive_meta_candidates(fact_pack: MetaDescriptionFactPack) -> list[str]:
    entity = _display_main_entity(fact_pack["main_entity"])
    category = _category_label_for_meta(fact_pack["category_path"])
    source_fragment = _safe_source_fragment(
        fact_pack["safe_source_sentences"],
        max_words=12,
        max_chars=95,
        fact_pack=fact_pack,
    )
    candidates: list[str] = []
    if fact_pack["page_type"] == "product" and entity and source_fragment:
        verb = "Consultez" if _is_french_language(fact_pack["language"]) else "View"
        candidates.append(_product_meta_template(fact_pack=fact_pack, verb=verb, source_fragment=source_fragment))
    if fact_pack["page_type"] == "category" and category and source_fragment:
        verb = "Consultez" if _is_french_language(fact_pack["language"]) else "Browse"
        candidates.append(_category_meta_template(fact_pack=fact_pack, verb=verb, source_fragment=source_fragment))
    return [_clean_text(candidate) for candidate in candidates if _clean_text(candidate)]


def build_deterministic_meta_candidate(fact_pack: MetaDescriptionFactPack) -> str | None:
    for text in _deterministic_meta_candidates(fact_pack):
        if apply_v0_text_suggestion_block_reason(text, action_type="UPDATE_META_DESCRIPTION") is None:
            return text
    return None


def generation_readiness(fact_pack: MetaDescriptionFactPack, *, features: Mapping[str, Any]) -> MetaDescriptionReadiness:
    page_conflict = _page_fact_conflict_reason(features)
    if page_conflict:
        return {"score": 0.0, "status": "diagnostic_only", "reasons": [page_conflict]}
    if _sensitive_personal_care_context(features):
        return {"score": 0.0, "status": "diagnostic_only", "reasons": ["sensitive_personal_care_context"]}
    if fact_pack["forbidden_entities"]:
        return {"score": 0.0, "status": "diagnostic_only", "reasons": ["forbidden_entity_conflict"]}

    score = 0.0
    reasons: list[str] = []
    if fact_pack["main_entity"] and fact_pack["main_entity"] != "n/a":
        score += 0.35
    else:
        reasons.append("missing_main_entity")

    if fact_pack["page_type"] in {"product", "category"}:
        score += 0.10
    else:
        reasons.append("unsupported_page_type")

    if fact_pack["category_path"]:
        score += 0.15
    else:
        reasons.append("missing_category_context")

    if fact_pack["schema_types"]:
        score += 0.10
    else:
        reasons.append("missing_schema_context")

    if len(fact_pack["safe_topics"]) >= 2:
        score += 0.15
    elif fact_pack["safe_topics"]:
        score += 0.08
    else:
        reasons.append("few_safe_topics")

    if len(fact_pack["safe_description_terms"]) >= 2:
        score += 0.10
    elif fact_pack["safe_description_terms"]:
        score += 0.05

    if fact_pack["safe_entities"]:
        score += 0.10
    else:
        reasons.append("few_safe_entities")

    if fact_pack["allowed_numbers"]:
        score += 0.05

    score = round(min(score, 1.0), 2)
    if score >= 0.65:
        status = "llm_eligible"
    elif score >= 0.45:
        status = "deterministic_only"
    else:
        status = "diagnostic_only"
    return {"score": score, "status": status, "reasons": reasons}


def _accepted_style_examples(fact_pack: MetaDescriptionFactPack) -> str:
    site_name = fact_pack["site_name"] if fact_pack["site_name"] != "the site" else "ExampleShop"
    if _is_french_language(fact_pack["language"]):
        return (
            f"- Consultez le lave-vaisselle ARISTON LFO3P31WLX 15 couverts sur {site_name}: "
            "10 programmes, finition inox et format inverter.\n"
            f"- Comparez la barrette m\u00e9moire SK Hynix SODIMM 4 Go DDR4 sur {site_name}: "
            "format SODIMM, DDR4 et fr\u00e9quence 3200MHz.\n\n"
        )
    return (
        f"- Review the ARISTON LFO3P31WLX 15-place dishwasher on {site_name}: "
        "10 programs, stainless finish and inverter format.\n"
        f"- Compare the SK Hynix SODIMM 4GB DDR4 memory module on {site_name}: "
        "SODIMM format, DDR4 and 3200MHz frequency.\n\n"
    )


META_DESCRIPTION_SYSTEM_PROMPT = (
    "You are a careful e-commerce SEO copywriter. You write factual meta descriptions from provided facts only. "
    "Never invent price, stock, delivery, warranty, quality, performance, compatibility, ratings, reviews, GTIN, SKU, "
    "or brand claims. If the facts are too weak or conflicting, return an empty variants list."
)


def build_meta_description_rewrite_prompt(
    *,
    features: Mapping[str, Any],
    current_draft: str,
    nlp_signals: Mapping[str, Any] | None = None,
    fact_pack: MetaDescriptionFactPack | None = None,
    deterministic_candidate: str | None = None,
) -> str:
    if fact_pack is None:
        fact_pack = build_meta_description_fact_pack(
            features=features,
            current_draft=current_draft,
            nlp_signals=nlp_signals,
        )
    return (
        "Rewrite an SEO meta description for a commerce website using only the verified fact pack.\n"
        "Return JSON only with this exact shape: {\"variants\":[\"...\",\"...\"]}\n"
        "If there are not enough concrete facts to write safely, return {\"variants\":[]}.\n"
        "Rules:\n"
        "- Write 2 variants maximum.\n"
        "- Stay in the requested language.\n"
        "- Each variant must be one complete sentence, not a title, slogan, bullet, or fragment.\n"
        "- Each variant must be between 120 and 155 characters and use at least 16 words. Count the words before answering.\n"
        "- Do not return a variant shorter than 120 characters. If you cannot write 120 safe characters from the facts, return an empty variants list.\n"
        "- Include the main entity exactly or near-exactly.\n"
        "- Prefer concrete safe topics, safe entities, category path, and allowed numeric facts.\n"
        "- Never mention forbidden entities.\n"
        "- Do not claim compatibility, performance, quality, benefits, robustness, easy installation, easy use, stock, price, delivery, warranty, or promotions unless the exact fact appears below.\n"
        "- Do not use weak phrases like product page, product sheet, more information, comparator, specialized, key features, verified characteristics, category context, useful benchmarks, discover, full details, in stock, for sale, ideal for, or buying decision.\n"
        "- Do not write in first person; avoid our, ours, notre, and nos.\n"
        "- In French, avoid phrases like decouvrez, choix ideal, option ideale, adaptee a vos besoins, fiche produit, informations importantes, details cles, caracteristiques verifiees, contexte de categorie, specifications verifiees, reperes utiles, disponible, compatible, or livraison.\n"
        "- Avoid generic filler such as key details, important information, learn more, or make an informed choice.\n"
        "- Never output placeholders, brackets, template labels, or unknown facts.\n"
        "- Do not add markdown fences.\n\n"
        "Safe deterministic draft to polish without adding facts:\n"
        f"{deterministic_candidate or 'none'}\n\n"
        "Accepted style examples using only visible facts:\n"
        f"{_accepted_style_examples(fact_pack)}"
        "Rejected styles: short fragments, discover/select ideal wording, unverified compatibility, invented performance, price, stock, delivery, warranty, or placeholders.\n\n"
        "Verified fact pack:\n"
        f"{_fact_pack_lines(fact_pack)}\n"
    )


def _extract_llm_variants(raw: str) -> list[str]:
    parsed = extract_json_object(raw)
    raw_variants = parsed.get("variants")
    if raw_variants is None:
        raw_variants = parsed.get("meta_descriptions")
    if not isinstance(raw_variants, list):
        raise ValueError("LLM response must include a variants list")

    variants: list[str] = []
    for item in raw_variants:
        if isinstance(item, dict):
            item = item.get("text") or item.get("value") or item.get("description")
        text = _clean_text(item)
        if text:
            variants.append(text)
    return variants


def _variant_grounding_reason(candidate: str, features: Mapping[str, Any]) -> str | None:
    anchors = _anchor_tokens(features)
    if not anchors:
        return "meta_description_missing_page_anchor"
    folded = _folded_text(candidate)
    if any(re.search(rf"\b{re.escape(token)}\b", folded) for token in anchors):
        return None
    return "meta_description_missing_page_anchor"


def _numeric_tokens(value: Any) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", _folded_text(value)))


def _code_like_tokens(value: Any) -> set[str]:
    folded = _folded_text(value)
    return set(re.findall(r"\b[a-z]{2,}[a-z0-9]*[-_/]\d+[a-z0-9-]*\b", folded))


def _number_contexts(value: Any) -> dict[str, list[set[str]]]:
    folded = _folded_text(value)
    tokens = re.findall(r"[a-z0-9]+(?:[.,]\d+)?", folded)
    contexts: dict[str, list[set[str]]] = {}
    for index, token in enumerate(tokens):
        numbers = re.findall(r"\d+(?:[.,]\d+)?", token)
        if not numbers:
            continue
        window = tokens[max(index - 2, 0) : index + 3]
        context = {
            item
            for item in window
            if item != token and item not in _TOKEN_STOPWORDS and not re.fullmatch(r"\d+(?:[.,]\d+)?", item)
        }
        for unit in re.findall(r"\d+(?:[.,]\d+)?([a-z]{1,5})\b", token):
            if unit in {"cm", "gb", "go", "l", "mah", "mhz", "min", "mm", "va", "w"}:
                context.add(unit)
        for number in numbers:
            contexts.setdefault(number, []).append(context)
    return contexts


def _unverified_numeric_fact_reason(candidate: str, features: Mapping[str, Any], current_draft: str = "") -> str | None:
    candidate_numbers = _numeric_tokens(candidate)
    if not candidate_numbers:
        return None

    source = " ".join(
        _clean_text(features.get(key))
        for key in ("url", "title", "h1", "primary_entity", "product_name", "category_name", "meta_description")
        if _clean_text(features.get(key))
    )
    source = f"{source} {_description_source_text(features)}"
    source = f"{source} {_clean_text(current_draft)}"
    source_numbers = _numeric_tokens(source)
    if candidate_numbers - source_numbers:
        return "meta_description_unverified_numeric_fact"
    source_contexts = _number_contexts(source)
    candidate_contexts = _number_contexts(candidate)
    for number, candidate_occurrences in candidate_contexts.items():
        source_occurrences = source_contexts.get(number) or []
        source_context = set().union(*source_occurrences) if source_occurrences else set()
        for candidate_context in candidate_occurrences:
            if candidate_context and source_context and candidate_context.isdisjoint(source_context):
                return "meta_description_unverified_numeric_context"
    return None


def _unverified_code_fact_reason(candidate: str, features: Mapping[str, Any], current_draft: str = "") -> str | None:
    candidate_codes = _code_like_tokens(candidate)
    if not candidate_codes:
        return None
    source = " ".join(
        _clean_text(features.get(key))
        for key in ("url", "title", "h1", "primary_entity", "product_name", "category_name", "meta_description")
        if _clean_text(features.get(key))
    )
    source = f"{source} {_description_source_text(features)}"
    source = f"{source} {_clean_text(current_draft)}"
    if candidate_codes - _code_like_tokens(source):
        return "meta_description_unverified_code_fact"
    return None


def _llm_meta_quality_block_reason(candidate: str, *, fact_pack: MetaDescriptionFactPack) -> str | None:
    text = _clean_text(candidate)
    if not 120 <= len(text) <= 170:
        return "meta_description_too_short"
    words = re.findall(r"[^\W\d_][\w'-]*", text, re.UNICODE)
    if len(words) < 16:
        return "meta_description_too_short"
    if not re.search(r"[.!?]$", text):
        return "meta_description_title_like"

    folded = _folded_text(text)
    for forbidden in fact_pack.get("forbidden_entities", []):
        if forbidden and re.search(rf"\b{re.escape(_folded_text(forbidden))}\b", folded):
            return "meta_description_forbidden_entity"

    allowed_numbers = set(fact_pack.get("allowed_numbers", []))
    candidate_numbers = _numeric_tokens(text)
    if candidate_numbers - allowed_numbers:
        return "meta_description_unverified_numeric_fact"
    return None


def _repair_short_llm_variant(candidate: str, *, fact_pack: MetaDescriptionFactPack) -> str | None:
    text = _clean_text(candidate).rstrip(" .!?;:")
    if len(text) < 95:
        return None

    category_path = [item for item in fact_pack.get("category_path", []) if item]
    suffixes: list[str] = []
    folded = _folded_text(text)
    has_category_context = bool(
        category_path
        and (
            "categorie" in folded
            or "category" in folded
            or "rayon" in folded
        )
    )
    if category_path and not has_category_context:
        if _is_french_language(fact_pack["language"]):
            suffixes.append(f". Rayon : {category_path[-1]}.")
        else:
            suffixes.append(f". Category: {category_path[-1]}.")

    for suffix in suffixes:
        repaired = f"{text}{suffix}"
        if _llm_meta_quality_block_reason(repaired, fact_pack=fact_pack) is None:
            return repaired
    return None


def _title_copy_reason(candidate: str, features: Mapping[str, Any]) -> str | None:
    candidate_tokens = _sentence_tokens(candidate)
    title_tokens = _sentence_tokens(features.get("title"))
    if not candidate_tokens or not title_tokens:
        return None
    overlap_ratio = len(candidate_tokens & title_tokens) / max(len(candidate_tokens), 1)
    if overlap_ratio >= 0.88:
        return "meta_description_title_copy"
    return None


def _mojibake_reason(candidate: str) -> str | None:
    if _text_artifact_reason(candidate):
        return "meta_description_mojibake"
    return None


def _text_artifact_reason(value: Any) -> str | None:
    text = _clean_text(value)
    return meta_description_text_artifact_reason(text=text, folded_text=_folded_text(text))


def _template_repetition_reason(candidate: str) -> str | None:
    folded = _folded_text(candidate)
    repetitive_patterns = (
        r"^retrouvez .+ chez [a-z0-9 -]+ avec",
        r"^comparez les offres de\b",
        r"^consultez .+ details essentiels",
    )
    if any(re.search(pattern, folded) for pattern in repetitive_patterns):
        return "meta_description_repetitive_template"
    return None


def _weak_or_incomplete_phrase_reason(candidate: str) -> str | None:
    folded = _folded_text(candidate)
    weak_patterns = (
        r"\bpage produit\b",
        r"\bavec mention\b",
        r"\bduree de vie(?:\.|,|$)",
        r"\bautonomie de la batterie(?:\.|,|$)",
        r"\bsans (?:la|le|les|un|une)(?:\.|,|$)",
        r"\bserum a \d+(?:\.|,|$)",
        r"\btres a l interieur\b",
    )
    if any(re.search(pattern, folded) for pattern in weak_patterns):
        return "meta_description_incomplete_or_weak_phrase"
    return None


def _candidate_batch_skeleton(candidate: str) -> str:
    folded = _folded_text(candidate)
    folded = re.sub(
        r"^(compare|view)\s+.+?\s+on\s+.+?\s+(?=(?:for|with)\b|:)",
        r"\1 {entity} on {site} ",
        folded,
    )
    folded = re.sub(
        r"^(comparez|consultez)\s+.+?\s+sur\s+.+?\s+(?=(?:pour|avec|dans)\b|:)",
        r"\1 {entity} sur {site} ",
        folded,
    )
    folded = re.sub(r"\b(for|pour)\s+[^,.]+", r"\1 {context}", folded)
    folded = re.sub(r"\b(with|avec)\s+[^,.]+", r"\1 {facts}", folded)
    folded = re.sub(r"\b[a-z0-9]{6,}(?:[-_/][a-z0-9]+)+\b", "{code}", folded)
    tokens = [token for token in re.findall(r"[a-z0-9]+", folded) if token not in _TOKEN_STOPWORDS]
    normalized: list[str] = []
    for token in tokens[:12]:
        if any(char.isdigit() for char in token):
            normalized.append("{number}")
        elif len(token) >= 8:
            normalized.append("{term}")
        else:
            normalized.append(token)
    return " ".join(normalized[:10])


def _quality_score_candidate(
    candidate: str,
    *,
    features: Mapping[str, Any],
    fact_pack: MetaDescriptionFactPack,
    source: str,
) -> MetaDescriptionCandidateScore:
    text = _clean_text(candidate)
    editorial_gate = _llm_meta_quality_block_reason(text, fact_pack=fact_pack)
    page_fact_conflict_reason = _page_fact_conflict_reason(features)
    gate_results: dict[str, str | None] = {
        "deterministic_gate": editorial_gate if source != "llm_rewrite" else None,
        "llm_gate": editorial_gate if source == "llm_rewrite" else None,
        "apply_v0": apply_v0_text_suggestion_block_reason(text, action_type="UPDATE_META_DESCRIPTION"),
        "page_fact_conflict": page_fact_conflict_reason,
        "numeric_context": _unverified_numeric_fact_reason(text, features, current_draft=fact_pack["current_draft"]),
        "code_context": _unverified_code_fact_reason(text, features, current_draft=fact_pack["current_draft"]),
        "grounding": _variant_grounding_reason(text, features),
        "forbidden_entities": _forbidden_entity_reason(text, fact_pack),
        "title_copy": _title_copy_reason(text, features),
        "mojibake": _mojibake_reason(text),
        "template_repetition": _template_repetition_reason(text),
        "weak_or_incomplete_phrase": _weak_or_incomplete_phrase_reason(text),
    }
    if (
        source == "llm_rewrite"
        and not any(gate_results.values())
        and not fact_pack["safe_source_sentences"]
        and not _title_spec_fragment(fact_pack)
    ):
        gate_results["llm_gate"] = "meta_description_insufficient_source_evidence"
    hard_failures = [reason for reason in gate_results.values() if reason]
    if hard_failures:
        return {
            "score": 0.0,
            "valid": False,
            "reasons": list(dict.fromkeys(hard_failures)),
            "gate_results": gate_results,
        }

    folded = _folded_text(text)
    anchor_hits = sum(1 for token in _anchor_tokens(features) if re.search(rf"\b{re.escape(token)}\b", folded))
    category_tokens = set(_safe_text_tokens(" ".join(fact_pack["category_path"]), max_items=20))
    safe_fact_tokens = set(_safe_text_tokens(" ".join(fact_pack["safe_topics"] + fact_pack["safe_entities"]), max_items=30))
    source_tokens = set(_safe_text_tokens(" ".join(fact_pack["safe_source_sentences"]), max_items=40))
    title_spec_tokens = set(_safe_text_tokens(_title_spec_fragment(fact_pack), max_items=20))
    candidate_tokens = _sentence_tokens(text)
    allowed_numbers_used = _numeric_tokens(text) & set(fact_pack.get("allowed_numbers", []))

    score = 0.0
    if 120 <= len(text) <= 170:
        score += 0.20
    if 135 <= len(text) <= 158:
        score += 0.05
    if anchor_hits >= 2:
        score += 0.18
    elif anchor_hits == 1:
        score += 0.12
    if category_tokens and not candidate_tokens.isdisjoint(category_tokens):
        score += 0.15
    elif any(
        marker in folded
        for marker in (
            "browse",
            "category",
            "compare",
            "comparez",
            "consultez",
            "modele",
            "review",
            "selection",
            "shop",
            "tunis",
            "tunisie",
        )
    ):
        score += 0.08
    if source_tokens and len(candidate_tokens & source_tokens) >= 2:
        score += 0.15
        if len(fact_pack["safe_source_sentences"]) >= 2 and len(candidate_tokens & source_tokens) >= 4:
            score += 0.03
    elif title_spec_tokens and len(candidate_tokens & title_spec_tokens) >= 2:
        score += 0.12
    elif safe_fact_tokens and len(candidate_tokens & safe_fact_tokens) >= 2:
        score += 0.12
    if source in {"extractive_candidate", "deterministic_meta_candidate"}:
        score += 0.08
    if source == "llm_rewrite":
        score += 0.04
    if allowed_numbers_used:
        score += 0.03
    if len(candidate_tokens) >= 16:
        score += 0.08
    if not _title_copy_reason(text, features):
        score += 0.06
    if not _template_repetition_reason(text):
        score += 0.05

    score = round(min(score, 1.0), 2)
    reasons: list[str] = []
    if score < META_DESCRIPTION_MIN_CANDIDATE_SCORE:
        reasons.append("meta_description_quality_score_low")
    return {
        "score": score,
        "valid": score >= META_DESCRIPTION_MIN_CANDIDATE_SCORE,
        "reasons": reasons,
        "gate_results": gate_results,
    }


def _forbidden_entity_reason(candidate: str, fact_pack: MetaDescriptionFactPack) -> str | None:
    folded = _folded_text(candidate)
    for forbidden in fact_pack.get("forbidden_entities", []):
        if forbidden and re.search(rf"\b{re.escape(_folded_text(forbidden))}\b", folded):
            return "meta_description_forbidden_entity"
    return None


def _rejected_candidate(
    candidate: str,
    *,
    source: str,
    score: MetaDescriptionCandidateScore,
) -> dict[str, Any]:
    first_gate = "candidate_score"
    first_reason = score["reasons"][0] if score["reasons"] else "rejected"
    for gate, reason in score["gate_results"].items():
        if reason:
            first_gate = gate
            first_reason = reason
            break
    return {
        "variant": candidate,
        "candidate_source": source,
        "reason": first_reason,
        "gate": first_gate,
        "candidate_score": score["score"],
        "gate_results": score["gate_results"],
    }


def select_best_meta_description_candidate(
    *,
    candidates: list[dict[str, Any]],
    features: Mapping[str, Any],
    fact_pack: MetaDescriptionFactPack,
    batch_skeleton_counts: Counter[str] | None = None,
    max_batch_skeleton_repetitions: int = MAX_META_BATCH_SKELETON_REPETITIONS,
) -> tuple[MetaDescriptionCandidate | None, list[dict[str, Any]]]:
    rejected: list[dict[str, Any]] = []
    accepted: list[MetaDescriptionCandidate] = []
    seen: set[str] = set()
    for candidate in candidates:
        text = _clean_text(candidate.get("text"))
        if not text:
            continue
        normalized = _folded_text(text)
        source = str(candidate.get("source") or "unknown")
        if normalized in seen:
            score: MetaDescriptionCandidateScore = {
                "score": 0.0,
                "valid": False,
                "reasons": ["duplicate_variant"],
                "gate_results": {"llm_gate": "duplicate_variant" if source == "llm_rewrite" else None},
            }
            rejected.append(_rejected_candidate(text, source=source, score=score))
            continue
        seen.add(normalized)

        score = _quality_score_candidate(text, features=features, fact_pack=fact_pack, source=source)
        if not score["valid"]:
            rejected.append(_rejected_candidate(text, source=source, score=score))
            continue
        accepted.append(
            {
                "text": text,
                "source": source,
                "generation_mode": str(candidate.get("generation_mode") or source),
                "uses_source_sentence": bool(candidate.get("uses_source_sentence")),
                "score": score,
            }
        )

    if not accepted:
        return None, rejected

    source_priority = {"extractive_candidate": 2, "deterministic_meta_candidate": 1, "llm_rewrite": 0}
    accepted.sort(
        key=lambda item: (
            item["score"]["score"],
            source_priority.get(item["source"], 0),
            len(item["text"]),
        ),
        reverse=True,
    )
    if batch_skeleton_counts is None:
        return accepted[0], rejected

    for item in accepted:
        skeleton = _candidate_batch_skeleton(item["text"])
        if not skeleton or batch_skeleton_counts[skeleton] < max_batch_skeleton_repetitions:
            return item, rejected
        score: MetaDescriptionCandidateScore = {
            "score": 0.0,
            "valid": False,
            "reasons": ["meta_description_batch_repetitive_template"],
            "gate_results": {"template_repetition": "meta_description_batch_repetitive_template"},
        }
        rejected.append(_rejected_candidate(item["text"], source=item["source"], score=score))

    return None, rejected


def select_meta_description_variant(
    *,
    variants: list[str],
    features: Mapping[str, Any],
    fact_pack: MetaDescriptionFactPack | None = None,
) -> tuple[str | None, list[dict[str, Any]]]:
    if fact_pack is None:
        fact_pack = build_meta_description_fact_pack(features=features, current_draft="")
    candidate_items: list[dict[str, Any]] = []
    for variant in variants:
        repaired = _repair_short_llm_variant(variant, fact_pack=fact_pack)
        candidate_items.append(
            {
                "text": repaired or variant,
                "source": "llm_rewrite",
                "generation_mode": "deterministic_then_llm_rewrite",
                "uses_source_sentence": False,
            }
        )
    selected, rejected = select_best_meta_description_candidate(
        candidates=candidate_items,
        features=features,
        fact_pack=fact_pack,
    )
    return (selected["text"] if selected else None), rejected


def _llm_error_reason(exc: Exception) -> str:
    if isinstance(exc, TimeoutError):
        return "llm_timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        if "does not support" in exc.response.text.lower():
            return "llm_model_unsupported"
        return f"llm_http_{exc.response.status_code}"
    if isinstance(exc, httpx.TimeoutException):
        return "llm_timeout"
    if isinstance(exc, httpx.RequestError):
        return "llm_request_error"
    return type(exc).__name__


def refresh_meta_description_drafts(
    *,
    project_id: str,
    apply: bool = False,
    db: Database | None = None,
    limit: int | None = None,
    scan_scope: str = SCAN_SCOPE_LATEST_COMPLETED,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]
    features_col = database["page_features"]
    nlp_col = database["nlp_signals_latest"]
    migration_log = database["migration_logs"]

    normalized_scan_scope = scan_scope if scan_scope in PRIORITIZED_SCAN_SCOPES else SCAN_SCOPE_LATEST_COMPLETED
    scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=normalized_scan_scope,
        db=database,
    )
    query = {
        "project_id": project_id,
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
    }
    query.update(scope_filter)
    cursor = actions.find(query).sort("_id", 1)
    if limit:
        cursor = cursor.limit(int(limit))

    scanned = 0
    already_ready = 0
    missing_features = 0
    no_candidate = 0
    still_weak = 0
    changed = 0
    samples: list[dict[str, Any]] = []

    for action in cursor:
        scanned += 1
        action_id = action.get("_id")
        payload = _payload(action)
        current_proposed = _proposed_text(payload)
        is_current_generation = str(payload.get("generation_version") or "") == LLM_REFRESH_VERSION
        current_score = _candidate_score_value(payload)
        if (
            strong_apply_v0_text_suggestion(current_proposed, action_type="UPDATE_META_DESCRIPTION")
            and is_current_generation
            and current_score is not None
            and current_score >= META_DESCRIPTION_MIN_CANDIDATE_SCORE
        ):
            already_ready += 1
            continue

        page_id = action.get("page_id") or ((action.get("target") or {}).get("page_id"))
        features = features_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        if not features:
            missing_features += 1
            continue

        refreshed_payload = build_action_payload("UPDATE_META_DESCRIPTION", features)
        if not refreshed_payload:
            no_candidate += 1
            continue

        refreshed_proposed = _proposed_text(refreshed_payload)
        if not strong_apply_v0_text_suggestion(refreshed_proposed, action_type="UPDATE_META_DESCRIPTION"):
            still_weak += 1
            continue
        if refreshed_proposed == current_proposed:
            still_weak += 1
            continue

        changed += 1
        if len(samples) < 20:
            samples.append(
                {
                    "action_id": str(action_id),
                    "url": action.get("url") or (features or {}).get("url"),
                    "before": current_proposed,
                    "after": refreshed_proposed,
                }
            )

        if apply and action_id is not None:
            next_payload = dict(payload)
            next_payload["proposed"] = refreshed_proposed
            actions.update_one(
                {"_id": action_id, "project_id": project_id},
                {
                    "$set": {
                        "payload": next_payload,
                        "updated_at": utc_now(),
                    }
                },
            )

    report = {
        "version": REFRESH_VERSION,
        "project_id": project_id,
        "mode": "apply" if apply else "dry-run",
        "scan_scope": normalized_scan_scope,
        "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
        "scanned": scanned,
        "already_ready": already_ready,
        "missing_features": missing_features,
        "no_candidate": no_candidate,
        "still_weak": still_weak,
        "changed": changed,
        "samples": samples,
    }
    if apply:
        migration_log.insert_one(
            {
                "version": REFRESH_VERSION,
                "project_id": project_id,
                "mode": report["mode"],
                "counts": {
                    key: report[key]
                    for key in ("scanned", "already_ready", "missing_features", "no_candidate", "still_weak", "changed")
                },
                "created_at": utc_now(),
            }
        )
    return report


def apply_meta_description_draft_refresh_changes(
    *,
    project_id: str,
    changes: list[Mapping[str, Any]],
    apply: bool = False,
    db: Database | None = None,
    limit: int | None = None,
    scan_scope: str = SCAN_SCOPE_LATEST_COMPLETED,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]
    features_col = database["page_features"]
    nlp_col = database["nlp_signals_latest"]
    migration_log = database["migration_logs"]
    apply_run_id = str(uuid.uuid4())
    source_refresh_run_id = _clean_text(changes[0].get("refresh_run_id")) if changes else ""
    requested = 0
    applied = 0
    skipped_reasons: Counter[str] = Counter()
    applied_changes: list[dict[str, Any]] = []
    skipped_changes: list[dict[str, Any]] = []
    normalized_scan_scope = scan_scope if scan_scope in PRIORITIZED_SCAN_SCOPES else SCAN_SCOPE_LATEST_COMPLETED
    scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=normalized_scan_scope,
        db=database,
    )

    for raw_change in changes:
        if limit is not None and requested >= int(limit):
            break
        requested += 1
        action_id_text = _clean_text(raw_change.get("action_id"))
        after_draft = _clean_text(raw_change.get("after_draft"))
        before_draft = _clean_text(raw_change.get("before_draft"))
        generation_source = _clean_text(raw_change.get("generation_source")) or "deterministic_meta_candidate"
        if not action_id_text or not after_draft:
            skipped_reasons["invalid_change_trace"] += 1
            skipped_changes.append({"action_id": action_id_text, "reason": "invalid_change_trace"})
            continue

        action_id = validate_object_id(action_id_text, "action_id")
        action_query = {
            "_id": action_id,
            "project_id": project_id,
            "type": "UPDATE_META_DESCRIPTION",
            "status": "PROPOSED",
        }
        action_query.update(scope_filter)
        action = actions.find_one(action_query)
        if not action:
            skipped_reasons["action_not_found"] += 1
            skipped_changes.append({"action_id": action_id_text, "reason": "action_not_found"})
            continue

        payload = _payload(action)
        current_proposed = _proposed_text(payload)
        if before_draft and current_proposed != before_draft:
            if current_proposed != after_draft:
                skipped_reasons["current_draft_mismatch"] += 1
                skipped_changes.append({"action_id": action_id_text, "reason": "current_draft_mismatch"})
                continue

        page_id = action.get("page_id") or ((action.get("target") or {}).get("page_id"))
        features = features_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        if not features:
            skipped_reasons["missing_features"] += 1
            skipped_changes.append({"action_id": action_id_text, "reason": "missing_features"})
            continue

        nlp_signals = nlp_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        fact_pack = build_meta_description_fact_pack(
            features=features,
            current_draft=current_proposed,
            nlp_signals=nlp_signals,
        )
        score = _quality_score_candidate(
            after_draft,
            features=features,
            fact_pack=fact_pack,
            source=generation_source,
        )
        if not score["valid"]:
            reason = score["reasons"][0] if score["reasons"] else "candidate_invalid"
            skipped_reasons[reason] += 1
            skipped_changes.append(
                {
                    "action_id": action_id_text,
                    "reason": reason,
                    "candidate_score": score["score"],
                    "gate_results": score["gate_results"],
                }
            )
            continue

        trace = {
            "apply_run_id": apply_run_id,
            "source_refresh_run_id": source_refresh_run_id,
            "action_id": action_id_text,
            "before_draft": current_proposed,
            "after_draft": after_draft,
            "generation_mode": _clean_text(raw_change.get("generation_mode")) or generation_source,
            "generation_source": generation_source,
            "candidate_score": score["score"],
            "gate_results": score["gate_results"],
            "fact_pack_summary": _fact_pack_summary(fact_pack),
        }
        applied_changes.append(trace)
        applied += 1
        if not apply:
            continue

        next_payload = dict(payload)
        next_payload["proposed"] = after_draft
        next_payload["generation_source"] = generation_source
        next_payload["generation_mode"] = trace["generation_mode"]
        next_payload["candidate_score"] = score["score"]
        next_payload["generation_version"] = LLM_REFRESH_VERSION
        actions.update_one(
            {"_id": action_id, "project_id": project_id},
            {
                "$set": {
                    "payload": next_payload,
                    "updated_at": utc_now(),
                }
            },
        )

    report = {
        "version": LLM_REFRESH_VERSION,
        "project_id": project_id,
        "mode": "apply-report" if apply else "dry-run-report",
        "scan_scope": normalized_scan_scope,
        "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
        "source_refresh_run_id": source_refresh_run_id,
        "apply_run_id": apply_run_id,
        "requested": requested,
        "applied": applied,
        "skipped": sum(skipped_reasons.values()),
        "skipped_reasons": dict(skipped_reasons),
        "changes": applied_changes[:50],
        "skipped_changes": skipped_changes[:50],
    }
    if apply and applied_changes:
        migration_log.insert_one(
            {
                "version": LLM_REFRESH_VERSION,
                "project_id": project_id,
                "mode": report["mode"],
                "source_refresh_run_id": source_refresh_run_id,
                "apply_run_id": apply_run_id,
                "counts": {
                    "requested": requested,
                    "applied": applied,
                    "skipped": report["skipped"],
                },
                "changes": applied_changes,
                "skipped_changes": skipped_changes,
                "created_at": utc_now(),
            }
        )
    return report


async def refresh_meta_description_drafts_with_llm(
    *,
    project_id: str,
    apply: bool = False,
    db: Database | None = None,
    limit: int | None = 30,
    generator: MetaDescriptionGenerator | None = None,
    max_llm_attempts: int | None = DEFAULT_LLM_MAX_ATTEMPTS,
    llm_timeout_seconds: float = DEFAULT_LLM_TIMEOUT_SECONDS,
    scan_scope: str = SCAN_SCOPE_LATEST_COMPLETED,
    allow_provider_fallback: bool = False,
) -> dict[str, Any]:
    validate_object_id(project_id, "project_id")
    database = _db(db)
    actions = database["actions"]
    features_col = database["page_features"]
    nlp_col = database["nlp_signals_latest"]
    migration_log = database["migration_logs"]

    configured_model: str | None = None
    configured_provider: str | None = None
    client = None
    if generator is None:
        llm_config = get_llm_config()
        if llm_config is not None:
            configured_model = llm_config.model
            configured_provider = llm_config.provider
            client = get_llm_client(num_predict=450, allow_provider_fallback=allow_provider_fallback)

            async def configured_chat_generator(prompt: str) -> str:
                if client is None:
                    raise RuntimeError("LLM provider is configured but unavailable")
                return await client.chat(system_prompt=META_DESCRIPTION_SYSTEM_PROMPT, user_prompt=prompt)

            generator = configured_chat_generator

    normalized_scan_scope = scan_scope if scan_scope in PRIORITIZED_SCAN_SCOPES else SCAN_SCOPE_LATEST_COMPLETED
    scope_filter, latest_completed_job = _build_scan_scope_filter(
        project_id=project_id,
        scan_scope=normalized_scan_scope,
        db=database,
    )
    query = {
        "project_id": project_id,
        "type": "UPDATE_META_DESCRIPTION",
        "status": "PROPOSED",
    }
    query.update(scope_filter)
    cursor = actions.find(query).sort("_id", 1)
    if limit:
        cursor = cursor.limit(int(limit))

    scanned = 0
    already_ready = 0
    eligible_weak = 0
    missing_features = 0
    llm_skipped = 0
    llm_errors = 0
    llm_rejected = 0
    llm_valid = 0
    llm_timeout = 0
    changed = 0
    eligible_for_llm = 0
    deterministic_only = 0
    diagnostic_only = 0
    deterministic_candidates = 0
    deterministic_selected = 0
    extractive_candidates = 0
    extractive_selected = 0
    llm_candidates = 0
    valid_candidates = 0
    llm_rewrite_selected = 0
    with_safe_source_sentence = 0
    without_safe_source_sentence = 0
    with_main_entity = 0
    with_category = 0
    with_cms_visible_description = 0
    llm_attempted = 0
    llm_cache_hits = 0
    llm_skipped_due_to_low_readiness = 0
    llm_skipped_due_to_attempt_limit = 0
    accepted_by_automatic_gates = 0
    best_valid_candidate_selected = 0
    source_sentence_rejected_reasons: Counter[str] = Counter()
    refresh_run_id = str(uuid.uuid4())
    change_traces: list[dict[str, Any]] = []
    rejected_reasons: Counter[str] = Counter()
    rejected_reasons_by_gate: dict[str, Counter[str]] = {}
    llm_skipped_reasons: Counter[str] = Counter()
    llm_provider_counts: Counter[str] = Counter()
    selected_skeleton_counts: Counter[str] = Counter()
    llm_response_cache: dict[str, str] = {}
    samples: list[dict[str, Any]] = []
    rejected_samples: list[dict[str, Any]] = []

    def record_rejection(reason: str, gate: str) -> None:
        rejected_reasons[reason] += 1
        rejected_reasons_by_gate.setdefault(gate, Counter())[reason] += 1

    def append_changed_sample(
        *,
        action_id: Any,
        action: Mapping[str, Any],
        features: Mapping[str, Any],
        before: str,
        after: str,
        generation_source: str,
        deterministic_candidate: str | None,
        readiness: MetaDescriptionReadiness,
        rejected: list[dict[str, Any]],
        fact_pack: MetaDescriptionFactPack,
        selected_candidate: MetaDescriptionCandidate | None = None,
        candidate_pool_counts: dict[str, int] | None = None,
        llm_skipped_reason: str | None = None,
        llm_used_provider: str | None = None,
        llm_provider_fallback_used: bool = False,
    ) -> None:
        if len(samples) >= 20:
            return
        samples.append(
            {
                "action_id": str(action_id),
                "url": action.get("url") or features.get("url"),
                "page_type": fact_pack["page_type"],
                "before": before,
                "after": after,
                "generation_source": generation_source,
                "generation_mode": selected_candidate["generation_mode"] if selected_candidate else generation_source,
                "deterministic_candidate": deterministic_candidate,
                "candidate_score": selected_candidate["score"]["score"] if selected_candidate else None,
                "selected_candidate_type": selected_candidate["source"] if selected_candidate else None,
                "selected_candidate_score": selected_candidate["score"]["score"] if selected_candidate else None,
                "selected_candidate_gate_status": (
                    "passed"
                    if selected_candidate and not any(selected_candidate["score"]["gate_results"].values())
                    else "not_selected"
                ),
                "candidate_pool_counts": candidate_pool_counts or {},
                "llm_skipped_reason": llm_skipped_reason,
                "llm_used_provider": llm_used_provider,
                "llm_provider_fallback_used": llm_provider_fallback_used,
                "accepted_by_automatic_gates": bool(selected_candidate),
                "gate_results": selected_candidate["score"]["gate_results"] if selected_candidate else {},
                "generation_readiness": readiness,
                "rejected_variants": rejected[:3],
                "fact_pack_summary": _fact_pack_summary(fact_pack),
            }
        )

    def persist_selected_payload(
        *,
        action_id: Any,
        payload: Mapping[str, Any],
        selected: str,
        generation_source: str,
        before_draft: str,
        selected_candidate: MetaDescriptionCandidate,
        fact_pack: MetaDescriptionFactPack,
    ) -> None:
        change_traces.append(
            {
                "refresh_run_id": refresh_run_id,
                "action_id": str(action_id),
                "before_draft": before_draft,
                "after_draft": selected,
                "generation_mode": selected_candidate["generation_mode"],
                "generation_source": generation_source,
                "candidate_score": selected_candidate["score"]["score"],
                "selected_candidate_type": selected_candidate["source"],
                "selected_candidate_score": selected_candidate["score"]["score"],
                "selected_candidate_gate_status": (
                    "passed" if not any(selected_candidate["score"]["gate_results"].values()) else "failed"
                ),
                "accepted_by_automatic_gates": True,
                "gate_results": selected_candidate["score"]["gate_results"],
                "fact_pack_summary": _fact_pack_summary(fact_pack),
            }
        )
        if not apply or action_id is None:
            return
        next_payload = dict(payload)
        next_payload["proposed"] = selected
        next_payload["generation_source"] = generation_source
        next_payload["generation_mode"] = selected_candidate["generation_mode"]
        next_payload["candidate_score"] = selected_candidate["score"]["score"]
        next_payload["generation_version"] = LLM_REFRESH_VERSION
        actions.update_one(
            {"_id": action_id, "project_id": project_id},
            {
                "$set": {
                    "payload": next_payload,
                    "updated_at": utc_now(),
                }
            },
        )

    def build_candidate_items(
        *,
        fact_pack: MetaDescriptionFactPack,
        llm_variants: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for text in _extractive_meta_candidates(fact_pack):
            items.append(
                {
                    "text": text,
                    "source": "extractive_candidate",
                    "generation_mode": "extractive_source_sentence",
                    "uses_source_sentence": True,
                }
            )
        for text in _deterministic_meta_candidates(fact_pack):
            items.append(
                {
                    "text": text,
                    "source": "deterministic_meta_candidate",
                    "generation_mode": "deterministic_extract",
                    "uses_source_sentence": bool(fact_pack["safe_source_sentences"]),
                }
            )
        for text in llm_variants or []:
            repaired = _repair_short_llm_variant(text, fact_pack=fact_pack)
            items.append(
                {
                    "text": repaired or text,
                    "source": "llm_rewrite",
                    "generation_mode": "deterministic_then_llm_rewrite",
                    "uses_source_sentence": bool(fact_pack["safe_source_sentences"]),
                }
            )
        return items

    def candidate_pool_diagnostics(
        *,
        candidate_items: list[dict[str, Any]],
        features: Mapping[str, Any],
        fact_pack: MetaDescriptionFactPack,
    ) -> dict[str, int]:
        counts = {
            "extractive_candidates_count": 0,
            "deterministic_candidates_count": 0,
            "llm_candidates_count": 0,
            "valid_candidates_count": 0,
        }
        seen: set[str] = set()
        for item in candidate_items:
            text = _clean_text(item.get("text"))
            if not text:
                continue
            source = str(item.get("source") or "unknown")
            if source == "extractive_candidate":
                counts["extractive_candidates_count"] += 1
            elif source == "deterministic_meta_candidate":
                counts["deterministic_candidates_count"] += 1
            elif source == "llm_rewrite":
                counts["llm_candidates_count"] += 1
            normalized = _folded_text(text)
            if normalized in seen:
                continue
            seen.add(normalized)
            score = _quality_score_candidate(text, features=features, fact_pack=fact_pack, source=source)
            if score["valid"]:
                counts["valid_candidates_count"] += 1
        return counts

    def record_llm_skip(reason: str) -> None:
        nonlocal llm_skipped
        llm_skipped += 1
        llm_skipped_reasons[reason] += 1

    def prompt_cache_key(*, prompt: str, fact_pack: MetaDescriptionFactPack, deterministic_candidate: str | None) -> str:
        provider = configured_provider or "custom"
        model = configured_model or "custom"
        payload = "|".join(
            [
                provider,
                model,
                LLM_REFRESH_VERSION,
                prompt,
                deterministic_candidate or "",
                fact_pack["main_entity"],
                ",".join(fact_pack["category_path"]),
            ]
        )
        return hashlib.sha256(payload.encode("utf-8", errors="ignore")).hexdigest()

    def select_deterministic_candidate(
        *,
        action_id: Any,
        action: Mapping[str, Any],
        payload: Mapping[str, Any],
        features: Mapping[str, Any],
        current_proposed: str,
        fact_pack: MetaDescriptionFactPack,
        readiness: MetaDescriptionReadiness,
        candidate_items: list[dict[str, Any]],
        candidate_pool_counts: dict[str, int] | None = None,
        llm_skipped_reason: str | None = None,
        llm_used_provider: str | None = None,
        llm_provider_fallback_used: bool = False,
    ) -> tuple[bool, list[dict[str, Any]]]:
        nonlocal changed, deterministic_selected, extractive_selected, llm_rewrite_selected
        nonlocal best_valid_candidate_selected, accepted_by_automatic_gates
        if not candidate_items:
            return False, []
        selected_candidate, rejected = select_best_meta_description_candidate(
            candidates=candidate_items,
            features=features,
            fact_pack=fact_pack,
            batch_skeleton_counts=selected_skeleton_counts,
        )
        for item in rejected:
            record_rejection(str(item.get("reason") or "rejected"), str(item.get("gate") or "unknown"))
        if not selected_candidate or selected_candidate["text"] == current_proposed:
            return False, rejected

        selected = selected_candidate["text"]
        selected_skeleton_counts[_candidate_batch_skeleton(selected)] += 1
        changed += 1
        accepted_by_automatic_gates += 1
        best_valid_candidate_selected += 1
        if selected_candidate["source"] == "extractive_candidate":
            extractive_selected += 1
        if selected_candidate["source"] == "deterministic_meta_candidate":
            deterministic_selected += 1
        if selected_candidate["source"] == "llm_rewrite":
            llm_rewrite_selected += 1
        append_changed_sample(
            action_id=action_id,
            action=action,
            features=features,
            before=current_proposed,
            after=selected,
            generation_source=selected_candidate["source"],
            deterministic_candidate=next(
                (str(item["text"]) for item in candidate_items if item.get("source") == "deterministic_meta_candidate"),
                None,
            ),
            readiness=readiness,
            rejected=rejected,
            fact_pack=fact_pack,
            selected_candidate=selected_candidate,
            candidate_pool_counts=candidate_pool_counts,
            llm_skipped_reason=llm_skipped_reason,
            llm_used_provider=llm_used_provider,
            llm_provider_fallback_used=llm_provider_fallback_used,
        )
        persist_selected_payload(
            action_id=action_id,
            payload=payload,
            selected=selected,
            generation_source=selected_candidate["source"],
            before_draft=current_proposed,
            selected_candidate=selected_candidate,
            fact_pack=fact_pack,
        )
        return True, rejected

    for action in cursor:
        scanned += 1
        action_id = action.get("_id")
        payload = _payload(action)
        current_proposed = _proposed_text(payload)
        is_current_generation = str(payload.get("generation_version") or "") == LLM_REFRESH_VERSION
        current_score = _candidate_score_value(payload)
        if (
            strong_apply_v0_text_suggestion(current_proposed, action_type="UPDATE_META_DESCRIPTION")
            and is_current_generation
            and current_score is not None
            and current_score >= META_DESCRIPTION_MIN_CANDIDATE_SCORE
        ):
            already_ready += 1
            continue

        page_id = action.get("page_id") or ((action.get("target") or {}).get("page_id"))
        features = features_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        if not features:
            missing_features += 1
            continue

        eligible_weak += 1
        nlp_signals = nlp_col.find_one({"project_id": project_id, "page_id": page_id}) if page_id else None
        fact_pack = build_meta_description_fact_pack(
            features=features,
            current_draft=current_proposed,
            nlp_signals=nlp_signals,
        )
        if fact_pack["safe_source_sentences"]:
            with_safe_source_sentence += 1
        else:
            without_safe_source_sentence += 1
        source_reasons = _source_sentence_rejected_reasons(features)
        source_sentence_rejected_reasons.update(source_reasons)
        for reason, count in source_reasons.items():
            rejected_reasons_by_gate.setdefault("source_sentence", Counter())[reason] += count
        if fact_pack["main_entity"] and fact_pack["main_entity"] != "n/a":
            with_main_entity += 1
        if fact_pack["category_path"]:
            with_category += 1
        if _description_source_text(features):
            with_cms_visible_description += 1

        readiness = generation_readiness(fact_pack, features=features)
        candidate_items = build_candidate_items(fact_pack=fact_pack)
        local_candidate_pool_counts = candidate_pool_diagnostics(
            candidate_items=candidate_items,
            features=features,
            fact_pack=fact_pack,
        )
        deterministic_candidate = next(
            (str(item["text"]) for item in candidate_items if item.get("source") == "deterministic_meta_candidate"),
            None,
        )
        deterministic_candidates += local_candidate_pool_counts["deterministic_candidates_count"]
        extractive_candidates += local_candidate_pool_counts["extractive_candidates_count"]
        valid_candidates += local_candidate_pool_counts["valid_candidates_count"]

        if readiness["status"] == "llm_eligible":
            eligible_for_llm += 1

        if readiness["status"] != "llm_eligible":
            if readiness["status"] == "deterministic_only":
                deterministic_only += 1
            else:
                diagnostic_only += 1
            llm_skipped_due_to_low_readiness += 1
            skip_reason = (
                "low_readiness_score"
                if readiness["status"] == "deterministic_only"
                else (readiness["reasons"][0] if readiness["reasons"] else "low_readiness_score")
            )
            if "missing_main_entity" in readiness["reasons"]:
                skip_reason = "missing_main_entity"
            elif "missing_category_context" in readiness["reasons"]:
                skip_reason = "missing_safe_source_sentence"
            elif "unsupported_page_type" in readiness["reasons"]:
                skip_reason = "page_type_uncertain"
            elif any("conflict" in reason for reason in readiness["reasons"]):
                skip_reason = "entity_conflict"
            record_llm_skip(skip_reason)

            deterministic_rejected: list[dict[str, Any]] = []
            if readiness["status"] in {"deterministic_only", "llm_eligible"}:
                deterministic_handled, deterministic_rejected = select_deterministic_candidate(
                    action_id=action_id,
                    action=action,
                    payload=payload,
                    features=features,
                    current_proposed=current_proposed,
                    fact_pack=fact_pack,
                    readiness=readiness,
                    candidate_items=candidate_items,
                    candidate_pool_counts=local_candidate_pool_counts,
                    llm_skipped_reason=skip_reason,
                )
                if deterministic_handled:
                    continue

            llm_rejected += 1
            for reason in readiness["reasons"] or [readiness["status"]]:
                record_rejection(reason, "generation_readiness")
            if len(rejected_samples) < 10:
                rejected_samples.append(
                    {
                        "action_id": str(action_id),
                        "url": action.get("url") or (features or {}).get("url"),
                        "page_type": fact_pack["page_type"],
                        "before": current_proposed,
                        "generation_readiness": readiness,
                        "deterministic_candidate": deterministic_candidate,
                        "candidate_pool_counts": local_candidate_pool_counts,
                        "llm_skipped_reason": skip_reason,
                        "rejected_variants": deterministic_rejected[:3],
                        "fact_pack_summary": _fact_pack_summary(fact_pack),
                    }
                )
            continue
        if generator is None:
            deterministic_handled, _ = select_deterministic_candidate(
                action_id=action_id,
                action=action,
                payload=payload,
                features=features,
                current_proposed=current_proposed,
                fact_pack=fact_pack,
                readiness=readiness,
                candidate_items=candidate_items,
                candidate_pool_counts=local_candidate_pool_counts,
                llm_skipped_reason="llm_provider_not_configured",
            )
            if deterministic_handled:
                continue
            record_llm_skip("llm_provider_not_configured")
            continue

        preselected_candidate, preselected_rejected = select_best_meta_description_candidate(
            candidates=candidate_items,
            features=features,
            fact_pack=fact_pack,
            batch_skeleton_counts=selected_skeleton_counts,
        )
        if preselected_candidate and preselected_candidate["score"]["score"] >= META_DESCRIPTION_SKIP_LLM_SCORE:
            skip_reason = "deterministic_candidate_passed"
            record_llm_skip(skip_reason)
            for item in preselected_rejected:
                record_rejection(str(item.get("reason") or "rejected"), str(item.get("gate") or "unknown"))
            selected = preselected_candidate["text"]
            generation_source = preselected_candidate["source"]
            if selected != current_proposed:
                selected_skeleton_counts[_candidate_batch_skeleton(selected)] += 1
                changed += 1
                accepted_by_automatic_gates += 1
                best_valid_candidate_selected += 1
                if generation_source == "deterministic_meta_candidate":
                    deterministic_selected += 1
                if generation_source == "extractive_candidate":
                    extractive_selected += 1
                if generation_source == "llm_rewrite":
                    llm_rewrite_selected += 1
                append_changed_sample(
                    action_id=action_id,
                    action=action,
                    features=features,
                    before=current_proposed,
                    after=selected,
                    generation_source=generation_source,
                    deterministic_candidate=deterministic_candidate,
                    readiness=readiness,
                    rejected=preselected_rejected,
                    fact_pack=fact_pack,
                    selected_candidate=preselected_candidate,
                    candidate_pool_counts=local_candidate_pool_counts,
                    llm_skipped_reason=skip_reason,
                )
            else:
                already_ready += 1
            if selected != current_proposed:
                persist_selected_payload(
                    action_id=action_id,
                    payload=payload,
                    selected=selected,
                    generation_source=generation_source,
                    before_draft=current_proposed,
                    selected_candidate=preselected_candidate,
                    fact_pack=fact_pack,
                )
            continue

        prompt = build_meta_description_rewrite_prompt(
            features=features,
            current_draft=current_proposed,
            nlp_signals=nlp_signals,
            fact_pack=fact_pack,
            deterministic_candidate=deterministic_candidate,
        )
        if max_llm_attempts is not None and llm_attempted >= max(0, int(max_llm_attempts)):
            skip_reason = "max_llm_attempts_reached"
            record_llm_skip(skip_reason)
            llm_skipped_due_to_attempt_limit += 1
            record_rejection("max_llm_attempts_reached", "llm_budget")
            if preselected_candidate and preselected_candidate["score"]["score"] >= META_DESCRIPTION_MIN_REVIEW_SCORE:
                deterministic_handled, _ = select_deterministic_candidate(
                    action_id=action_id,
                    action=action,
                    payload=payload,
                    features=features,
                    current_proposed=current_proposed,
                    fact_pack=fact_pack,
                    readiness=readiness,
                    candidate_items=candidate_items,
                    candidate_pool_counts=local_candidate_pool_counts,
                    llm_skipped_reason=skip_reason,
                )
                if deterministic_handled:
                    continue
            if len(rejected_samples) < 10:
                rejected_samples.append(
                    {
                        "action_id": str(action_id),
                        "url": action.get("url") or (features or {}).get("url"),
                        "page_type": fact_pack["page_type"],
                        "before": current_proposed,
                        "generation_readiness": readiness,
                        "deterministic_candidate": deterministic_candidate,
                        "candidate_pool_counts": local_candidate_pool_counts,
                        "llm_skipped_reason": skip_reason,
                        "rejected_variants": preselected_rejected[:3],
                        "fact_pack_summary": _fact_pack_summary(fact_pack),
                        "reason": skip_reason,
                    }
                )
            continue

        provider_used = str(configured_provider or "custom")
        provider_fallback_used = False
        combined_candidate_pool_counts = local_candidate_pool_counts
        try:
            cache_key = prompt_cache_key(
                prompt=prompt,
                fact_pack=fact_pack,
                deterministic_candidate=deterministic_candidate,
            )
            if cache_key in llm_response_cache:
                llm_cache_hits += 1
                raw_response = llm_response_cache[cache_key]
            else:
                llm_attempted += 1
                timeout = max(1.0, float(llm_timeout_seconds or DEFAULT_LLM_TIMEOUT_SECONDS))
                raw_response = await asyncio.wait_for(generator(prompt), timeout=timeout)
                llm_response_cache[cache_key] = raw_response
                provider_used = str(getattr(client, "last_provider", configured_provider or "custom") or "custom")
                provider_fallback_used = bool(
                    getattr(client, "last_fallback_reason", None)
                    or (configured_provider and provider_used != configured_provider)
                )
                llm_provider_counts[provider_used] += 1
                if provider_fallback_used:
                    llm_provider_counts["fallback_used"] += 1
            variants = _extract_llm_variants(raw_response)
            combined_candidate_items = build_candidate_items(fact_pack=fact_pack, llm_variants=variants)
            combined_candidate_pool_counts = candidate_pool_diagnostics(
                candidate_items=combined_candidate_items,
                features=features,
                fact_pack=fact_pack,
            )
            llm_candidates += combined_candidate_pool_counts["llm_candidates_count"]
            valid_candidates += max(
                0,
                combined_candidate_pool_counts["valid_candidates_count"]
                - local_candidate_pool_counts["valid_candidates_count"],
            )
            if combined_candidate_pool_counts["llm_candidates_count"]:
                llm_valid += max(
                    0,
                    combined_candidate_pool_counts["valid_candidates_count"]
                    - local_candidate_pool_counts["valid_candidates_count"],
                )
            selected_candidate, rejected = select_best_meta_description_candidate(
                candidates=combined_candidate_items,
                features=features,
                fact_pack=fact_pack,
                batch_skeleton_counts=selected_skeleton_counts,
            )
        except Exception as exc:
            llm_errors += 1
            error_reason = _llm_error_reason(exc)
            if error_reason == "llm_timeout":
                llm_timeout += 1
            record_rejection(error_reason, "llm_error")
            if preselected_candidate and preselected_candidate["score"]["score"] >= META_DESCRIPTION_MIN_REVIEW_SCORE:
                deterministic_handled, _ = select_deterministic_candidate(
                    action_id=action_id,
                    action=action,
                    payload=payload,
                    features=features,
                    current_proposed=current_proposed,
                    fact_pack=fact_pack,
                    readiness=readiness,
                    candidate_items=candidate_items,
                    candidate_pool_counts=local_candidate_pool_counts,
                    llm_skipped_reason=error_reason,
                    llm_used_provider=str(configured_provider or "custom"),
                )
                if deterministic_handled:
                    continue
            continue

        for item in rejected:
            record_rejection(str(item.get("reason") or "rejected"), str(item.get("gate") or "unknown"))

        if not selected_candidate or selected_candidate["text"] == current_proposed:
            llm_rejected += 1
            if len(rejected_samples) < 10:
                rejected_samples.append(
                    {
                        "action_id": str(action_id),
                        "url": action.get("url") or (features or {}).get("url"),
                        "page_type": fact_pack["page_type"],
                        "before": current_proposed,
                        "generation_readiness": readiness,
                        "candidate_pool_counts": combined_candidate_pool_counts,
                        "llm_used_provider": provider_used,
                        "llm_provider_fallback_used": provider_fallback_used,
                        "rejected_variants": rejected[:3],
                        "fact_pack_summary": _fact_pack_summary(fact_pack),
                        "reason": (
                            str(rejected[0].get("reason") or "no_valid_candidate")
                            if rejected
                            else "no_valid_candidate"
                        ),
                    }
                )
            continue

        selected = selected_candidate["text"]
        selected_skeleton_counts[_candidate_batch_skeleton(selected)] += 1
        changed += 1
        accepted_by_automatic_gates += 1
        best_valid_candidate_selected += 1
        generation_source = selected_candidate["source"]
        if generation_source == "deterministic_meta_candidate":
            deterministic_selected += 1
        if generation_source == "extractive_candidate":
            extractive_selected += 1
        if generation_source == "llm_rewrite":
            llm_rewrite_selected += 1
        append_changed_sample(
            action_id=action_id,
            action=action,
            features=features,
            before=current_proposed,
            after=selected,
            generation_source=generation_source,
            deterministic_candidate=deterministic_candidate,
            readiness=readiness,
            rejected=rejected,
            fact_pack=fact_pack,
            selected_candidate=selected_candidate,
            candidate_pool_counts=combined_candidate_pool_counts,
            llm_used_provider=provider_used,
            llm_provider_fallback_used=provider_fallback_used,
        )

        persist_selected_payload(
            action_id=action_id,
            payload=payload,
            selected=selected,
            generation_source=generation_source,
            before_draft=current_proposed,
            selected_candidate=selected_candidate,
            fact_pack=fact_pack,
        )

    report = {
        "version": LLM_REFRESH_VERSION,
        "project_id": project_id,
        "mode": "apply" if apply else "dry-run",
        "scan_scope": normalized_scan_scope,
        "latest_completed_job_id": latest_completed_job.get("id") if latest_completed_job else None,
        "llm_configured": generator is not None,
        "llm_provider": configured_provider,
        "llm_model": configured_model,
        "llm_provider_fallback_allowed": allow_provider_fallback,
        "llm_provider_counts": dict(llm_provider_counts),
        "llm_provider_fallback_used": bool(llm_provider_counts.get("fallback_used")),
        "scanned": scanned,
        "already_ready": already_ready,
        "eligible_weak": eligible_weak,
        "missing_features": missing_features,
        "llm_skipped": llm_skipped,
        "llm_skipped_reasons": dict(llm_skipped_reasons),
        "llm_errors": llm_errors,
        "llm_rejected": llm_rejected,
        "llm_valid": llm_valid,
        "llm_timeout": llm_timeout,
        "eligible_for_llm": eligible_for_llm,
        "deterministic_only": deterministic_only,
        "diagnostic_only": diagnostic_only,
        "with_safe_source_sentence": with_safe_source_sentence,
        "without_safe_source_sentence": without_safe_source_sentence,
        "source_sentence_rejected_reasons": dict(source_sentence_rejected_reasons),
        "with_main_entity": with_main_entity,
        "with_category": with_category,
        "with_cms_visible_description": with_cms_visible_description,
        "llm_attempted": llm_attempted,
        "llm_called": llm_attempted,
        "llm_cache_hits": llm_cache_hits,
        "llm_skipped_due_to_low_readiness": llm_skipped_due_to_low_readiness,
        "llm_skipped_due_to_attempt_limit": llm_skipped_due_to_attempt_limit,
        "llm_budget_exhausted": (
            max_llm_attempts is not None
            and llm_attempted >= max(0, int(max_llm_attempts))
            and llm_skipped_due_to_attempt_limit > 0
        ),
        "llm_max_attempts": max_llm_attempts,
        "llm_timeout_seconds": llm_timeout_seconds,
        "deterministic_candidates": deterministic_candidates,
        "deterministic_selected": deterministic_selected,
        "extractive_candidates": extractive_candidates,
        "extractive_selected": extractive_selected,
        "llm_candidates": llm_candidates,
        "valid_candidates": valid_candidates,
        "llm_rewrite_selected": llm_rewrite_selected,
        "accepted_by_automatic_gates": accepted_by_automatic_gates,
        "best_valid_candidate_selected": best_valid_candidate_selected,
        "refresh_run_id": refresh_run_id,
        "changed": changed,
        "rejected_reasons": dict(rejected_reasons),
        "rejected_reasons_by_gate": {
            gate: dict(counter)
            for gate, counter in sorted(rejected_reasons_by_gate.items())
        },
        "samples": samples,
        "rejected_samples": rejected_samples,
        "change_traces": change_traces[:50],
    }
    if apply:
        migration_log.insert_one(
            {
                "version": LLM_REFRESH_VERSION,
                "project_id": project_id,
                "mode": report["mode"],
                "counts": {
                    key: report[key]
                    for key in (
                        "scanned",
                        "already_ready",
                        "eligible_weak",
                        "missing_features",
                        "llm_skipped",
                        "llm_errors",
                        "llm_rejected",
                        "llm_valid",
                        "llm_timeout",
                        "eligible_for_llm",
                        "deterministic_only",
                        "diagnostic_only",
                        "with_safe_source_sentence",
                        "without_safe_source_sentence",
                        "with_main_entity",
                        "with_category",
                        "with_cms_visible_description",
                        "llm_attempted",
                        "llm_cache_hits",
                        "llm_skipped_due_to_low_readiness",
                        "llm_skipped_due_to_attempt_limit",
                        "deterministic_candidates",
                        "deterministic_selected",
                        "extractive_candidates",
                        "extractive_selected",
                        "llm_candidates",
                        "valid_candidates",
                        "llm_rewrite_selected",
                        "accepted_by_automatic_gates",
                        "best_valid_candidate_selected",
                        "changed",
                    )
                },
                "refresh_run_id": refresh_run_id,
                "changes": change_traces,
                "created_at": utc_now(),
            }
        )
    return report
