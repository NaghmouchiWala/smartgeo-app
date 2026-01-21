from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup


_WS_RE = re.compile(r"\s+")


def _norm_text(s: str | None) -> str | None:
    if not s:
        return None
    t = _WS_RE.sub(" ", s).strip()
    return t or None


def _is_internal_link(base_url: str, href: str) -> bool:
    try:
        base = urlparse(base_url)
        target = urlparse(href if "://" in href else f"{base.scheme}://{base.netloc}{href}")
        return target.netloc == base.netloc and target.netloc != ""
    except Exception:
        return False


def extract_features(html: str, url: str) -> dict:
    """
    Pure function: parse HTML -> structured SEO features.
    No DB, no IO.
    """
    errors: list[str] = []
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception as e:
        # fallback parser
        errors.append(f"parser_error:{type(e).__name__}")
        soup = BeautifulSoup(html, "html.parser")

    # Title
    title = _norm_text(soup.title.string if soup.title and soup.title.string else None)
    title_length = len(title) if title else 0

    # Meta description
    meta_desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_description = _norm_text(meta_desc_tag.get("content") if meta_desc_tag else None)
    meta_description_length = len(meta_description) if meta_description else 0

    # Canonical
    canonical_tag = soup.find("link", rel=re.compile(r"\bcanonical\b", re.I))
    canonical = canonical_tag.get("href") if canonical_tag else None
    canonical = _norm_text(canonical)

    # Robots meta
    robots_tag = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    robots_meta = _norm_text(robots_tag.get("content") if robots_tag else None)

    # Headings
    h1_tags = soup.find_all("h1")
    h1_count = len(h1_tags)
    h1 = _norm_text(h1_tags[0].get_text(" ", strip=True)) if h1_tags else None
    h2_count = len(soup.find_all("h2"))
    h3_count = len(soup.find_all("h3"))

    # Word count (simple)
    body_text = soup.get_text(" ", strip=True)
    body_text = _WS_RE.sub(" ", body_text).strip()
    word_count = len(body_text.split()) if body_text else 0

    # Links
    links_internal = 0
    links_external = 0
    for a in soup.find_all("a", href=True):
        href = a.get("href", "").strip()
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        if _is_internal_link(url, href):
            links_internal += 1
        else:
            links_external += 1

    # Images
    imgs = soup.find_all("img")
    images_total = len(imgs)
    images_missing_alt = 0
    for img in imgs:
        alt = img.get("alt")
        if alt is None or not str(alt).strip():
            images_missing_alt += 1

    # JSON-LD types
    jsonld_types: list[str] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string
        if not raw:
            continue
        try:
            data = json.loads(raw)
            # data can be dict or list
            candidates = data if isinstance(data, list) else [data]
            for obj in candidates:
                if isinstance(obj, dict):
                    t = obj.get("@type")
                    if isinstance(t, list):
                        for x in t:
                            if isinstance(x, str):
                                jsonld_types.append(x)
                    elif isinstance(t, str):
                        jsonld_types.append(t)
        except Exception:
            errors.append("jsonld_parse_error")

    # Deduplicate types while preserving order
    seen = set()
    jsonld_types_unique = []
    for t in jsonld_types:
        if t not in seen:
            seen.add(t)
            jsonld_types_unique.append(t)

    return {
        "title": title,
        "title_length": title_length,
        "meta_description": meta_description,
        "meta_description_length": meta_description_length,
        "canonical": canonical,
        "robots_meta": robots_meta,
        "h1": h1,
        "h1_count": h1_count,
        "h2_count": h2_count,
        "h3_count": h3_count,
        "word_count": word_count,
        "links_internal": links_internal,
        "links_external": links_external,
        "images_total": images_total,
        "images_missing_alt": images_missing_alt,
        "jsonld_types": jsonld_types_unique,
        "errors": errors,
    }
