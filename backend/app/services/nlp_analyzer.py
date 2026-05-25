from __future__ import annotations

import os
import re
import threading
from collections import Counter
from typing import Any

from bs4 import BeautifulSoup

from app.services.utils import get_logger


logger = get_logger(__name__)


def _max_nlp_text_chars() -> int:
    raw = os.getenv("MAX_NLP_TEXT_CHARS", "30000").strip()
    try:
        value = int(raw)
    except ValueError:
        logger.warning("Invalid MAX_NLP_TEXT_CHARS=%r, using default 30000", raw)
        return 30_000
    return max(5_000, min(value, 100_000))


MAX_NLP_TEXT_CHARS = _max_nlp_text_chars()
MAX_CLEAN_TEXT_EXCERPT_CHARS = 4_000
MAX_ENTITIES = 100
MAX_TOPICS = 20

_NLP_MODELS: dict[str, Any | None] = {}
_NLP_MODEL_LOCK = threading.Lock()


def _fallback_sentences(text: str) -> list[str]:
    segments = re.split(r"(?<=[.!?])\s+", text)
    return [part.strip() for part in segments if part.strip()]


def _language_hint(text: str, url: str, features: dict[str, Any] | None = None) -> str:
    raw = ""
    if features:
        raw = str(features.get("html_lang") or features.get("language") or "").strip().lower()
    if raw.startswith("fr"):
        return "fr"
    if raw.startswith("en"):
        return "en"

    lowered_url = url.lower()
    if "/fr/" in lowered_url or lowered_url.endswith("/fr"):
        return "fr"
    if "/en/" in lowered_url or lowered_url.endswith("/en"):
        return "en"

    lowered_text = text.lower()
    french_markers = (" le ", " la ", " les ", " des ", " pour ", " avec ", " produit ", " catégorie ", " prix ")
    english_markers = (" the ", " and ", " for ", " with ", " product ", " category ", " price ", " buy ")
    french_score = sum(lowered_text.count(marker) for marker in french_markers)
    english_score = sum(lowered_text.count(marker) for marker in english_markers)
    if french_score > english_score:
        return "fr"
    if english_score > french_score:
        return "en"
    return "default"


def _spacy_model_candidates(language: str) -> list[str]:
    override = os.getenv("SPACY_MODEL", "").strip()
    fr_model = os.getenv("SPACY_MODEL_FR", "fr_core_news_md").strip()
    en_model = os.getenv("SPACY_MODEL_EN", "en_core_web_md").strip()
    if override:
        return [override, fr_model, en_model]
    if language == "en":
        return [en_model, fr_model]
    return [fr_model, en_model]


def _load_spacy_model(language: str = "default"):
    cache_key = language or "default"
    if cache_key in _NLP_MODELS:
        return _NLP_MODELS[cache_key]
    with _NLP_MODEL_LOCK:
        if cache_key in _NLP_MODELS:
            return _NLP_MODELS[cache_key]
        try:
            import spacy  # type: ignore
        except Exception:
            logger.info("spaCy unavailable, using fallback NLP analyzer")
            _NLP_MODELS[cache_key] = None
            return None

        for candidate in _spacy_model_candidates(cache_key):
            if not candidate:
                continue
            try:
                model = spacy.load(candidate)
                logger.info("NLP model loaded for %s: %s", cache_key, candidate)
                _NLP_MODELS[cache_key] = model
                return model
            except Exception:
                continue

        logger.warning("No spaCy model available for %s, using fallback NLP analyzer", cache_key)
        _NLP_MODELS[cache_key] = None
        return None


def _extract_main_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_NLP_TEXT_CHARS]


def _build_clean_text_excerpt(text: str, *, max_chars: int = MAX_CLEAN_TEXT_EXCERPT_CHARS) -> str:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    if not normalized:
        return ""
    if len(normalized) <= max_chars:
        return normalized

    candidate = normalized[:max_chars]
    for separator in (".", "\n"):
        last_index = candidate.rfind(separator)
        if last_index >= max_chars // 2:
            return candidate[: last_index + 1].strip()

    last_space = candidate.rfind(" ")
    if last_space >= max_chars // 2:
        return candidate[:last_space].strip()
    return candidate.strip()


# Schema.org @type → intent mapping.  The JSON-LD type declared by the site
# itself is the most reliable signal for page intent — more trustworthy than
# URL patterns or keyword heuristics.
_SCHEMA_INTENT_MAP: dict[str, str] = {
    "product": "product",
    "offer": "product",
    "itempage": "product",
    "faqpage": "faq",
    "qapage": "faq",
    "question": "faq",
    "article": "blog",
    "newsarticle": "blog",
    "blogposting": "blog",
    "technicalarticle": "guide",
    "howto": "guide",
    "recipe": "guide",
    "collectionpage": "category",
    "searchresultspage": "category",
    "contactpage": "support",
    "aboutpage": "support",
}


def _normalise_schema_type(raw: str) -> str:
    """Strip common Schema.org prefixes and normalise to a bare type name.

    Handles formats like:
      - "FAQPage"                          → "faqpage"
      - "https://schema.org/FAQPage"       → "faqpage"
      - "http://schema.org/Product"        → "product"
      - "schema:Product"                   → "product"
    """
    cleaned = raw.strip()
    # Full URL prefix
    for prefix in ("https://schema.org/", "http://schema.org/"):
        if cleaned.lower().startswith(prefix):
            cleaned = cleaned[len(prefix):]
            break
    # Compact prefix ("schema:Product")
    if ":" in cleaned:
        cleaned = cleaned.rsplit(":", 1)[-1]
    return cleaned.lower().strip()


def _detect_intent(
    text: str,
    url: str,
    features: dict[str, Any] | None = None,
) -> str:
    # --- Priority 1: Schema.org JSON-LD @type (most reliable) ---
    if features:
        jsonld_types = features.get("jsonld_types") or []
        for jtype in jsonld_types:
            normalised = _normalise_schema_type(jtype)
            intent = _SCHEMA_INTENT_MAP.get(normalised)
            if intent:
                return intent

    # --- Priority 2: URL path patterns ---
    lowered_url = url.lower()
    url_rules = [
        ("product", ("/product", "/produit", "/p/")),
        ("category", ("/category", "/categorie", "/collection", "/c/")),
        ("faq", ("/faq", "/help", "/questions-frequentes")),
        ("guide", ("/guide", "/how-to", "/tutorial", "/conseils")),
        ("support", ("/support", "/contact", "/sav", "/aide")),
        ("blog", ("/blog", "/article", "/news", "/post")),
    ]
    for intent, markers in url_rules:
        if any(marker in lowered_url for marker in markers):
            return intent

    # --- Priority 3: Content keyword heuristics ---
    lowered_text = text.lower()
    if any(marker in lowered_text for marker in ("add to cart", "ajouter au panier", "prix", "price", "buy now")):
        return "product"
    if any(marker in lowered_text for marker in ("guide", "how to", "étape", "tutorial")):
        return "guide"
    return "other"


def _fallback_extract(
    text: str,
    url: str,
    features: dict[str, Any] | None = None,
) -> dict[str, Any]:
    words = re.findall(r"\b[\w\-]{3,}\b", text.lower())
    topics_counter = Counter(words)
    topics = [{"topic": topic, "count": count} for topic, count in topics_counter.most_common(MAX_TOPICS)]
    sentences = _fallback_sentences(text)
    word_count = len(words)
    sentence_count = len(sentences)
    return {
        "entities": [],
        "entity_type_counts": {},
        "topics": topics,
        "intent": _detect_intent(text, url, features),
        "word_count": word_count,
        "sentence_count": sentence_count,
        "avg_sentence_length": round(word_count / max(sentence_count, 1), 1),
        "language": "unknown",
        "clean_text": text,
        "clean_text_excerpt": _build_clean_text_excerpt(text),
    }


def extract_nlp_signals(
    html: str,
    url: str,
    features: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract NLP signals from HTML.

    Parameters
    ----------
    html : Raw HTML string.
    url  : Canonical / normalised URL of the page.
    features : Optional SEO features dict (from ``extract_features``).  When
        provided, JSON-LD ``@type`` values are used for intent detection
        before falling back to URL / keyword heuristics.
    """
    text = _extract_main_text(html)
    if not text:
        return {
            "entities": [],
            "entity_type_counts": {},
            "topics": [],
            "intent": "other",
            "word_count": 0,
            "sentence_count": 0,
            "avg_sentence_length": 0.0,
            "language": "unknown",
            "clean_text": "",
            "clean_text_excerpt": "",
        }

    nlp = _load_spacy_model(_language_hint(text, url, features))
    if nlp is None:
        return _fallback_extract(text, url, features)

    doc = nlp(text)
    entity_counts = Counter()
    entities: list[dict[str, Any]] = []
    for ent in doc.ents:
        entity_counts[ent.label_] += 1
        if len(entities) < MAX_ENTITIES:
            entities.append(
                {
                    "text": ent.text,
                    "label": ent.label_,
                    "start": int(ent.start_char),
                    "end": int(ent.end_char),
                }
            )

    topic_tokens = [
        token.lemma_.lower()
        for token in doc
        if token.pos_ in {"NOUN", "PROPN"} and not token.is_stop and len(token.text) > 2
    ]
    topics = [{"topic": topic, "count": count} for topic, count in Counter(topic_tokens).most_common(MAX_TOPICS)]

    words = [token for token in doc if not token.is_space and not token.is_punct]
    sentence_count = sum(1 for _ in doc.sents)

    return {
        "entities": entities,
        "entity_type_counts": dict(entity_counts),
        "topics": topics,
        "intent": _detect_intent(text, url, features),
        "word_count": len(words),
        "sentence_count": sentence_count,
        "avg_sentence_length": round(len(words) / max(sentence_count, 1), 1),
        "language": getattr(doc, "lang_", "unknown") or "unknown",
        "clean_text": text,
        "clean_text_excerpt": _build_clean_text_excerpt(text),
    }
