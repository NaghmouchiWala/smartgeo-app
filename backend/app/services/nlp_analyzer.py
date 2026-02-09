from __future__ import annotations

import os
import re
from collections import Counter
from typing import Any

from bs4 import BeautifulSoup

from app.services.utils import get_logger


logger = get_logger(__name__)

MAX_NLP_TEXT_CHARS = 100_000
MAX_ENTITIES = 100
MAX_TOPICS = 20

_NLP_MODEL = None


def _fallback_sentences(text: str) -> list[str]:
    segments = re.split(r"(?<=[.!?])\s+", text)
    return [part.strip() for part in segments if part.strip()]


def _load_spacy_model():
    global _NLP_MODEL
    if _NLP_MODEL is not None:
        return _NLP_MODEL
    try:
        import spacy  # type: ignore
    except Exception:
        logger.info("spaCy unavailable, using fallback NLP analyzer")
        _NLP_MODEL = None
        return None

    model_candidates = [
        os.getenv("SPACY_MODEL", "").strip(),
        "fr_core_news_md",
        "en_core_web_md",
    ]
    for candidate in model_candidates:
        if not candidate:
            continue
        try:
            _NLP_MODEL = spacy.load(candidate)
            logger.info("NLP model loaded: %s", candidate)
            return _NLP_MODEL
        except Exception:
            continue

    logger.warning("No spaCy model available, using fallback NLP analyzer")
    _NLP_MODEL = None
    return None


def _extract_main_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_NLP_TEXT_CHARS]


def _detect_intent(text: str, url: str) -> str:
    lowered_text = text.lower()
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

    if lowered_text.count("?") >= 5:
        return "faq"
    if any(marker in lowered_text for marker in ("add to cart", "ajouter au panier", "prix", "price", "buy now")):
        return "product"
    if any(marker in lowered_text for marker in ("guide", "how to", "étape", "tutorial")):
        return "guide"
    return "other"


def _fallback_extract(text: str, url: str) -> dict[str, Any]:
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
        "intent": _detect_intent(text, url),
        "word_count": word_count,
        "sentence_count": sentence_count,
        "avg_sentence_length": round(word_count / max(sentence_count, 1), 1),
        "language": "unknown",
        "clean_text": text,
    }


def extract_nlp_signals(html: str, url: str) -> dict[str, Any]:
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
        }

    nlp = _load_spacy_model()
    if nlp is None:
        return _fallback_extract(text, url)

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
        "intent": _detect_intent(text, url),
        "word_count": len(words),
        "sentence_count": sentence_count,
        "avg_sentence_length": round(len(words) / max(sentence_count, 1), 1),
        "language": getattr(doc, "lang_", "unknown") or "unknown",
        "clean_text": text,
    }
