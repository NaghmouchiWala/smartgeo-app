from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from app.services.url_policy import is_host_in_scope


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


def _score_answer_first(soup: BeautifulSoup, features: dict[str, Any]) -> float:
    score = 0.0
    max_score = 5.0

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

    trusted_count = sum(1 for link in external_links if any(domain in link for domain in trusted_domains))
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
    if sum(1 for marker in reference_keywords if marker in lowered_text) >= 2:
        score += 1.0

    if soup.find("meta", attrs={"name": "author"}):
        score += 0.5
    if len(soup.find_all("time")) > 0:
        score += 1.0

    return round(min(score / max_score, 1.0), 4)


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


def compute_geo_total_score(signals: dict[str, Any]) -> int:
    weights = {
        "answer_first_score": 0.25,
        "citation_readiness_score": 0.25,
        "entity_coverage_score": 0.20,
        "freshness_score": 0.15,
        "structure_score": 0.15,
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
    }
    signals["geo_total_score"] = compute_geo_total_score(signals)
    return signals
