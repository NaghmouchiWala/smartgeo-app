from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Tag

from app.services.embedding_service import compute_similarity
from app.services.url_policy import is_host_in_scope


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# GEO research (2025): LLMs extract and cite "answer capsules" — short,
# self-contained paragraphs of 40-60 words placed right after section headings.
_CAPSULE_MIN_WORDS = 30
_CAPSULE_MAX_WORDS = 80


def _extract_text(soup: BeautifulSoup) -> str:
    text = soup.get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip().lower()


def _is_internal_link(href: str, *, base_host: str, allow_subdomains: bool) -> bool:
    raw = (href or "").strip()
    if not raw:
        return False
    if raw.startswith(("/", "#")):
        return True
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return False
    allowed_hosts = {base_host.lower().strip(".")}
    return is_host_in_scope(host, allowed_hosts, allow_subdomains)


def _count_answer_capsules(soup: BeautifulSoup) -> int:
    """Count paragraphs of ~40-60 words immediately following H2/H3 headings.

    These "answer capsules" are the text blocks that LLMs are most likely to
    extract verbatim when synthesising a response.  The ideal capsule is a
    concise, self-contained statement that can stand on its own.
    """
    capsule_count = 0
    for heading in soup.find_all(["h2", "h3"]):
        sibling = heading.find_next_sibling()
        if sibling and isinstance(sibling, Tag) and sibling.name == "p":
            words = sibling.get_text(" ", strip=True).split()
            if _CAPSULE_MIN_WORDS <= len(words) <= _CAPSULE_MAX_WORDS:
                capsule_count += 1
    return capsule_count


def _score_answer_first(soup: BeautifulSoup, features: dict[str, Any]) -> float:
    score = 0.0
    max_score = 7.0  # increased to accommodate capsule signals

    # --- Existing signals ---
    if int(features.get("jsonld_items_count") or 0) > 0 and any(
        "faq" in str(item).lower() for item in (features.get("jsonld_types") or [])
    ):
        score += 1.5
    if len(soup.find_all("details")) >= 2:
        score += 1.0
    if soup.find("dl"):
        score += 0.5
    first_paragraph = soup.find("p")
    if first_paragraph:
        first_text = first_paragraph.get_text(" ", strip=True).lower()
        if any(keyword in first_text for keyword in ("tl;dr", "en résumé", "in summary", "en bref", "key takeaway")):
            score += 1.0
    if len(soup.find_all("table")) >= 1:
        score += 1.0

    # --- NEW: Answer capsule detection (40-60 word paragraphs after H2/H3) ---
    capsules = _count_answer_capsules(soup)
    if capsules >= 3:
        score += 2.0
    elif capsules >= 1:
        score += 1.0

    return round(min(score / max_score, 1.0), 4)


def _score_citation_readiness(
    soup: BeautifulSoup,
    lowered_text: str,
    *,
    base_host: str,
    allow_subdomains: bool,
) -> float:
    score = 0.0
    max_score = 5.0

    trusted_domains = (
        "wikipedia.org",
        ".gouv.fr",
        ".gov",
        ".edu",
        "who.int",
        "nih.gov",
        "pubmed",
        "scholar.google",
    )
    external_links = []
    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href", "")
        if not _is_internal_link(href, base_host=base_host, allow_subdomains=allow_subdomains):
            external_links.append(href.lower())

    trusted_count = sum(any(domain in link for domain in trusted_domains) for link in external_links)
    if trusted_count >= 3:
        score += 1.5
    elif trusted_count >= 1:
        score += 0.75

    stats_count = len(re.findall(r"\d+[.,]?\d*\s*%", lowered_text))
    if stats_count >= 3:
        score += 1.0
    elif stats_count >= 1:
        score += 0.5

    reference_keywords = ("selon", "d'après", "according to", "study", "étude", "source:", "ref:", "reference")
    if sum(marker in lowered_text for marker in reference_keywords) >= 2:
        score += 1.0

    if soup.find("meta", attrs={"name": "author"}):
        score += 0.5
    if len(soup.find_all("time")) > 0:
        score += 1.0

    # --- NEW: Key-value / structured data patterns ---
    # LLMs preferentially cite content in key:value, definition, or step formats.
    kv_score = 0.0

    # Definition lists (<dl> with <dt>/<dd> pairs) are ideal for citation
    for dl in soup.find_all("dl"):
        dt_count = len(dl.find_all("dt"))
        if dt_count >= 2:
            kv_score += 0.5
            break  # one well-formed DL is enough

    # List items with colon-separated patterns ("Key: Value" or "Key - Value")
    kv_list_items = 0
    for li in soup.find_all("li"):
        li_text = li.get_text(" ", strip=True)
        if re.match(r"^[^:–—-]{2,40}\s*[:–—-]\s+.{3,}", li_text):
            kv_list_items += 1
    if kv_list_items >= 3:
        kv_score += 0.5

    # Tables with header rows (<th>) are highly citable
    for table in soup.find_all("table"):
        if table.find("th"):
            kv_score += 0.5
            break

    score += min(kv_score, 1.0)

    return round(min(score / (max_score + 1.0), 1.0), 4)  # max_score bumped by 1


def _score_entity_coverage(nlp_signals: dict[str, Any]) -> float:
    entities = nlp_signals.get("entities") or []
    entity_type_counts = nlp_signals.get("entity_type_counts") or {}
    topics = nlp_signals.get("topics") or []
    word_count = int(nlp_signals.get("word_count") or 0)

    if word_count <= 0:
        return 0.0

    score = 0.0
    max_score = 4.0

    density = len(entities) / max(word_count / 100.0, 1)
    if density >= 5:
        score += 1.5
    elif density >= 2:
        score += 1.0
    elif density >= 1:
        score += 0.5

    distinct_types = len(entity_type_counts.keys())
    if distinct_types >= 5:
        score += 1.0
    elif distinct_types >= 3:
        score += 0.5

    high_value = {"PERSON", "ORG", "PRODUCT", "GPE", "EVENT"}
    high_value_count = sum(int(entity_type_counts.get(label, 0)) for label in high_value)
    if high_value_count >= 5:
        score += 1.0
    elif high_value_count >= 2:
        score += 0.5

    if len(topics) >= 10:
        score += 0.5

    return round(min(score / max_score, 1.0), 4)


def _score_freshness(soup: BeautifulSoup, lowered_text: str) -> float:
    score = 0.0
    max_score = 3.0

    date_patterns = (
        r"20[2-3]\d",
        r"\d{1,2}[/.-]\d{1,2}[/.-]20[2-3]\d",
        r"(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+20[2-3]\d",
        r"(january|february|march|april|may|june|july|august|september|october|november|december)\s+20[2-3]\d",
    )
    if any(re.search(pattern, lowered_text, re.IGNORECASE) for pattern in date_patterns):
        score += 1.5

    if any(marker in lowered_text for marker in ("mis à jour", "updated", "last updated", "publié le", "modifié le")):
        score += 1.0

    now = datetime.now(timezone.utc)
    for tag in soup.find_all("time"):
        raw = tag.get("datetime")
        if not raw:
            continue
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            if (now - parsed).days < 365:
                score += 0.5
                break
        except Exception:
            continue

    return round(min(score / max_score, 1.0), 4)


def _score_structure(features: dict[str, Any], soup: BeautifulSoup) -> float:
    score = 0.0
    max_score = 5.0

    heading_levels = 0
    if int(features.get("h1_count") or 0) > 0:
        heading_levels += 1
    if int(features.get("h2_count") or 0) > 0:
        heading_levels += 1
    if int(features.get("h3_count") or 0) > 0:
        heading_levels += 1
    if heading_levels >= 3:
        score += 1.0
    elif heading_levels >= 2:
        score += 0.5

    list_count = len(soup.find_all(["ul", "ol"]))
    if list_count >= 3:
        score += 1.0
    elif list_count >= 1:
        score += 0.5

    if len(soup.find_all("table")) >= 1:
        score += 1.0
    if int(features.get("jsonld_items_count") or 0) > 0:
        score += 1.0
    if (features.get("meta_description") or "") and int(features.get("meta_description_length") or 0) >= 50:
        score += 1.0

    return round(min(score / max_score, 1.0), 4)


def _score_semantic_coherence(features: dict[str, Any], body_text: str) -> float:
    """Measure how well the page title/H1 aligns with the body content.

    A high score means the content delivers on the promise of its heading —
    a key signal for Perplexity's "semantic density" ranking factor.
    Uses the existing sentence-transformers model (all-MiniLM-L6-v2).
    """
    title = (features.get("title") or features.get("h1") or "").strip()
    if not title or len(body_text.split()) < 30:
        return 0.0
    # Take a representative sample (first ~2000 chars) for efficiency
    sample = body_text[:2000]
    # compute_similarity returns a 0-1 normalised score
    return compute_similarity(title, sample)


def compute_geo_total_score(signals: dict[str, Any]) -> int:
    weights = {
        "answer_first_score": 0.20,
        "citation_readiness_score": 0.25,
        "entity_coverage_score": 0.15,
        "freshness_score": 0.15,
        "structure_score": 0.15,
        "semantic_coherence_score": 0.10,
    }
    weighted = sum(float(signals.get(key, 0.0)) * weight * 100 for key, weight in weights.items())
    return int(round(max(0.0, min(100.0, weighted))))


def compute_geo_signals(
    html: str,
    nlp_signals: dict[str, Any],
    features: dict[str, Any],
    *,
    base_host: str,
    allow_subdomains: bool = False,
) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    lowered_text = _extract_text(soup)

    # Extract a clean body text for semantic coherence (not lowered, for embeddings).
    # Remove script/style/nav/noise tags first so JSON-LD and CSS don't pollute
    # the embedding fed to compute_similarity.
    # Reuse the already-parsed tree instead of re-parsing the same HTML.
    clean_soup = copy.copy(soup)
    for tag in clean_soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        tag.decompose()
    body_text = clean_soup.get_text(separator=" ", strip=True)
    body_text = re.sub(r"\s+", " ", body_text).strip()

    signals = {
        "answer_first_score": _score_answer_first(soup, features),
        "citation_readiness_score": _score_citation_readiness(
            soup,
            lowered_text,
            base_host=base_host,
            allow_subdomains=allow_subdomains,
        ),
        "entity_coverage_score": _score_entity_coverage(nlp_signals),
        "freshness_score": _score_freshness(soup, lowered_text),
        "structure_score": _score_structure(features, soup),
        "semantic_coherence_score": _score_semantic_coherence(features, body_text),
    }
    signals["geo_total_score"] = compute_geo_total_score(signals)
    return signals
