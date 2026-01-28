from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup


_WS_RE = re.compile(r"\s+")

# Schemes that are NOT SEO hyperlinks
_NON_HTTP_SCHEMES = ("mailto:", "tel:", "sms:", "data:", "javascript:")


def _flatten_jsonld(data: object) -> list[dict]:
    """Return a flat list of JSON-LD objects (dicts), handling list and @graph."""
    items: list[dict] = []

    if isinstance(data, list):
        for x in data:
            items.extend(_flatten_jsonld(x))
        return items

    if isinstance(data, dict):
        graph = data.get("@graph")
        if isinstance(graph, list):
            for node in graph:
                if isinstance(node, dict):
                    items.append(node)
            return items

        items.append(data)

    return items


def _norm_text(s: str | None) -> str | None:
    if not s:
        return None
    t = _WS_RE.sub(" ", s).strip()
    return t or None


def _remove_noise_tags(soup: BeautifulSoup) -> None:
    for tag_name in ("script", "style", "noscript"):
        for t in soup.find_all(tag_name):
            t.decompose()


def _extract_charset(soup: BeautifulSoup) -> str | None:
    # <meta charset="utf-8">
    meta_charset = soup.find("meta", attrs={"charset": True})
    if meta_charset:
        return _norm_text(meta_charset.get("charset"))

    # <meta http-equiv="Content-Type" content="text/html; charset=utf-8">
    meta_ct = soup.find("meta", attrs={"http-equiv": re.compile(r"content-type", re.I)})
    if meta_ct:
        content = (meta_ct.get("content") or "").strip()
        m = re.search(r"charset=([^\s;]+)", content, flags=re.I)
        if m:
            return _norm_text(m.group(1))

    return None


def _is_internal_link(base_url: str, href: str) -> bool:
    """
    Internal if same netloc as base_url.
    Supports:
    - absolute
    - relative
    - protocol-relative (//example.com/path)
    """
    try:
        base = urlparse(base_url)

        if href.startswith("//"):
            target = urlparse(f"{base.scheme}:{href}")
        elif "://" in href:
            target = urlparse(href)
        else:
            target = urlparse(f"{base.scheme}://{base.netloc}{href}")

        return target.netloc == base.netloc and target.netloc != ""
    except Exception:
        return False


def _is_countable_href(href: str) -> bool:
    if not href:
        return False

    h = href.strip()
    if not h or h.startswith("#"):
        return False

    hl = h.lower()
    if hl.startswith(_NON_HTTP_SCHEMES):
        return False

    return True


def extract_features(html: str, url: str) -> dict:
    """
    Pure function: parse HTML -> structured SEO features.
    No DB, no IO.
    """
    errors: list[str] = []
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception as e:
        errors.append(f"parser_error:{type(e).__name__}")
        soup = BeautifulSoup(html, "html.parser")

    # --- Must-have technical signals (cheap) ---
    html_lang = _norm_text(soup.html.get("lang") if soup.html else None)
    charset = _extract_charset(soup)

    viewport_tag = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    viewport = _norm_text(viewport_tag.get("content") if viewport_tag else None)

    og_tags_count = len(soup.find_all("meta", attrs={"property": re.compile(r"^og:", re.I)}))
    twitter_tags_count = len(soup.find_all("meta", attrs={"name": re.compile(r"^twitter:", re.I)}))

    # --- Title ---
    title = _norm_text(soup.title.string if soup.title and soup.title.string else None)
    title_length = len(title) if title else 0

    # --- Meta description ---
    meta_desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_description = _norm_text(meta_desc_tag.get("content") if meta_desc_tag else None)
    meta_description_length = len(meta_description) if meta_description else 0

    # --- Canonical ---
    canonical_tag = soup.find("link", rel=re.compile(r"\bcanonical\b", re.I))
    canonical = _norm_text(canonical_tag.get("href") if canonical_tag else None)

    # --- Robots meta ---
    robots_tag = soup.find("meta", attrs={"name": re.compile(r"^robots$", re.I)})
    robots_meta = _norm_text(robots_tag.get("content") if robots_tag else None)

    # --- Headings ---
    h1_tags = soup.find_all("h1")
    h1_count = len(h1_tags)
    h1 = _norm_text(h1_tags[0].get_text(" ", strip=True)) if h1_tags else None
    h2_count = len(soup.find_all("h2"))
    h3_count = len(soup.find_all("h3"))

    # Flags (useful later for scoring)
    title_missing = title is None
    meta_description_missing = meta_description is None
    multiple_h1 = h1_count > 1

    # --- Word count (de-noised) ---
    _remove_noise_tags(soup)
    body = soup.body if soup.body else soup
    body_text = body.get_text(" ", strip=True)
    body_text = _WS_RE.sub(" ", body_text).strip()
    word_count = len(body_text.split()) if body_text else 0

    # --- Links (filtered) ---
    links_internal = 0
    links_external = 0
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not _is_countable_href(href):
            continue

        if _is_internal_link(url, href):
            links_internal += 1
        else:
            links_external += 1

    # --- Images ---
    imgs = soup.find_all("img")
    images_total = len(imgs)
    images_missing_alt = 0
    for img in imgs:
        alt = img.get("alt")
        if alt is None or not str(alt).strip():
            images_missing_alt += 1

    # --- JSON-LD types ---
    jsonld_types: list[str] = []
    jsonld_contexts: list[str] = []
    jsonld_items_count = 0
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string
        if not raw:
            continue
        try:
            data = json.loads(raw)
            # context at root level
            if isinstance(data, dict):
                ctx = data.get("@context")
                if isinstance(ctx, str):
                    jsonld_contexts.append(ctx)
                elif isinstance(ctx, list):
                    for c in ctx:
                        if isinstance(c, str):
                            jsonld_contexts.append(c)
                elif isinstance(ctx, dict):
                    jsonld_contexts.append(json.dumps(ctx, ensure_ascii=False))

            nodes = _flatten_jsonld(data)
            jsonld_items_count += len(nodes)

            for obj in nodes:
                # context at node level (rare)
                ctx = obj.get("@context")
                if isinstance(ctx, str):
                    jsonld_contexts.append(ctx)
                elif isinstance(ctx, list):
                    for c in ctx:
                        if isinstance(c, str):
                            jsonld_contexts.append(c)
                elif isinstance(ctx, dict):
                    jsonld_contexts.append(json.dumps(ctx, ensure_ascii=False))

                t = obj.get("@type")
                if isinstance(t, list):
                    for x in t:
                        if isinstance(x, str):
                            jsonld_types.append(x)
                elif isinstance(t, str):
                    jsonld_types.append(t)
        except Exception:
            errors.append("jsonld_parse_error")

    seen = set()
    jsonld_types_unique = []
    for t in jsonld_types:
        if t not in seen:
            seen.add(t)
            jsonld_types_unique.append(t)

    seen_ctx = set()
    jsonld_contexts_unique: list[str] = []
    for c in jsonld_contexts:
        if c not in seen_ctx:
            seen_ctx.add(c)
            jsonld_contexts_unique.append(c)

    return {
        # must-have signals
        "html_lang": html_lang,
        "charset": charset,
        "viewport": viewport,
        "og_tags_count": og_tags_count,
        "twitter_tags_count": twitter_tags_count,

        # core SEO features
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
        "jsonld_contexts": jsonld_contexts_unique,
        "jsonld_items_count": jsonld_items_count,

        # flags
        "title_missing": title_missing,
        "meta_description_missing": meta_description_missing,
        "multiple_h1": multiple_h1,

        # errors
        "errors": errors,
    }
