from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup


_WS_RE = re.compile(r"\s+")
_MEDIA_ID_RE = re.compile(r"\bwp-image-(\d+)\b")
_TEXT_HAS_LETTERS_RE = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]")
_TECHNICAL_TEXT_RE = re.compile(r"^[a-z0-9_-]{1,24}(?:\.[a-z0-9]{2,5})?$", re.IGNORECASE)
_MAX_LINK_IMAGE_ALT_GAPS = 30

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
            items.extend(node for node in graph if isinstance(node, dict))
            return items

        items.append(data)

    return items


def _norm_text(s: str | None) -> str | None:
    if not s:
        return None
    t = _WS_RE.sub(" ", s).strip()
    return t or None


def _candidate_alt_text(value: str | None) -> str | None:
    text = _norm_text(value)
    if not text:
        return None
    if len(text) < 4:
        return None
    if not _TEXT_HAS_LETTERS_RE.search(text):
        return None
    if _TECHNICAL_TEXT_RE.fullmatch(text):
        return None
    return text


def _extract_wp_media_id(img) -> str | None:
    classes = img.get("class") or []
    if isinstance(classes, str):
        classes = classes.split()
    for item in classes:
        match = _MEDIA_ID_RE.search(str(item))
        if match:
            return match.group(1)
    return None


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


def _normalize_canonical(url: str | None, page_url: str) -> str | None:
    """Normalize a canonical URL for comparison with the current page URL.

    Strips fragments, lowercases scheme/host, and removes default ports
    so that trivial formatting differences don't cause false positives.
    """
    if not url:
        return None
    raw = url.strip()
    if not raw:
        return None
    # Make absolute if relative
    if not raw.startswith(("http://", "https://", "//")):
        base = urlparse(page_url)
        raw = f"{base.scheme}://{base.netloc}{raw}"
    elif raw.startswith("//"):
        base = urlparse(page_url)
        raw = f"{base.scheme}:{raw}"
    try:
        p = urlparse(raw)
        scheme = (p.scheme or "https").lower()
        netloc = (p.hostname or "").lower()
        port = p.port
        if port and ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            port = None
        if port:
            netloc = f"{netloc}:{port}"
        path = p.path.rstrip("/") or "/"
        # Drop fragment, keep query
        return urlunparse((scheme, netloc, path, p.params, p.query, ""))
    except Exception:
        return raw


def _resolve_url(value: str | None, page_url: str) -> str | None:
    text = _norm_text(value)
    if not text:
        return None
    if text.startswith("//"):
        base = urlparse(page_url)
        return f"{base.scheme}:{text}"
    if text.startswith(("http://", "https://")):
        return text
    try:
        return urljoin(page_url, text)
    except Exception:
        return text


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
    og_image_tag = soup.find("meta", attrs={"property": re.compile(r"^og:image(?:$|:)", re.I)})
    og_image = _resolve_url(og_image_tag.get("content") if og_image_tag else None, url)
    twitter_image_tag = soup.find("meta", attrs={"name": re.compile(r"^twitter:image(?:$|:)", re.I)})
    twitter_image = _resolve_url(twitter_image_tag.get("content") if twitter_image_tag else None, url)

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

    # --- JSON-LD types + full objects ---
    # MUST be extracted BEFORE _remove_noise_tags() which destroys <script> elements
    jsonld_types: list[str] = []
    jsonld_contexts: list[str] = []
    jsonld_objects: list[dict] = []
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
                    jsonld_contexts.extend(c for c in ctx if isinstance(c, str))
                elif isinstance(ctx, dict):
                    jsonld_contexts.append(json.dumps(ctx, ensure_ascii=False))

            nodes = _flatten_jsonld(data)
            jsonld_items_count += len(nodes)

            for obj in nodes:
                jsonld_objects.append(obj)
                # context at node level (rare)
                ctx = obj.get("@context")
                if isinstance(ctx, str):
                    jsonld_contexts.append(ctx)
                elif isinstance(ctx, list):
                    jsonld_contexts.extend(c for c in ctx if isinstance(c, str))
                elif isinstance(ctx, dict):
                    jsonld_contexts.append(json.dumps(ctx, ensure_ascii=False))

                t = obj.get("@type")
                if isinstance(t, list):
                    jsonld_types.extend(x for x in t if isinstance(x, str))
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

    # --- Word count (de-noised) ---
    # _remove_noise_tags destroys <script>/<style>/<noscript> — must come AFTER JSON-LD extraction
    _remove_noise_tags(soup)
    body = soup.body if soup.body else soup
    body_text = body.get_text(" ", strip=True)
    body_text = _WS_RE.sub(" ", body_text).strip()
    word_count = len(body_text.split()) if body_text else 0

    # --- Links (filtered) ---
    links_internal = 0
    links_external = 0
    links_javascript_only = 0
    links_images_missing_alt = 0
    link_image_alt_gaps: list[dict] = []
    linked_image_index = 0

    for a in soup.find_all("a"):
        href = (a.get("href") or "").strip()
        has_onclick = bool(a.get("onclick"))

        # Detect JS-only links: no valid href but has onclick, or href is javascript:
        href_lower = href.lower()
        is_js_href = href_lower.startswith("javascript:") if href else False
        if (not href or is_js_href or href == "#") and has_onclick:
            links_javascript_only += 1
            continue

        if not _is_countable_href(href):
            continue

        if _is_internal_link(url, href):
            links_internal += 1
        else:
            links_external += 1

        # Check for <a><img> without descriptive alt (anchor text signal loss)
        imgs_in_link = a.find_all("img")
        if imgs_in_link:
            anchor_text = (a.get_text(" ", strip=True) or "").strip()
            for img in imgs_in_link:
                current_index = linked_image_index
                linked_image_index += 1
                alt = img.get("alt")
                if (alt is None or not str(alt).strip()) and not anchor_text:
                    links_images_missing_alt += 1
                    if len(link_image_alt_gaps) < _MAX_LINK_IMAGE_ALT_GAPS:
                        img_src = _norm_text(img.get("src"))
                        context_text = _candidate_alt_text(img.get("title"))
                        if context_text:
                            suggested_alt = context_text
                            suggested_alt_source = "image_title"
                        else:
                            suggested_alt = None
                            suggested_alt_source = None
                        link_image_alt_gaps.append(
                            {
                                "img_src": img_src,
                                "link_href": _norm_text(href),
                                "anchor_text": _candidate_alt_text(anchor_text),
                                "context_text": context_text,
                                "img_alt": _norm_text(str(alt)) if alt is not None else None,
                                "suggested_alt": suggested_alt,
                                "suggested_alt_source": suggested_alt_source,
                                "image_index": current_index,
                                "wp_media_id": _extract_wp_media_id(img),
                            }
                        )

    # --- Images ---
    imgs = soup.find_all("img")
    images_total = len(imgs)
    images_missing_alt = 0
    first_image_url = None
    for img in imgs:
        alt = img.get("alt")
        # Only count truly missing alt (alt=None), not intentional alt="" on decorative images
        if alt is None:
            images_missing_alt += 1
        if first_image_url is None:
            first_image_url = _resolve_url(img.get("src"), url)

    # --- Canonical normalization ---
    canonical_normalized = _normalize_canonical(canonical, url)
    page_url_normalized = _normalize_canonical(url, url)

    return {
        # must-have signals
        "html_lang": html_lang,
        "charset": charset,
        "viewport": viewport,
        "og_tags_count": og_tags_count,
        "twitter_tags_count": twitter_tags_count,
        "og_image": og_image,
        "twitter_image": twitter_image,
        "primary_image_url": og_image or twitter_image or first_image_url,

        # core SEO features
        "title": title,
        "title_length": title_length,
        "meta_description": meta_description,
        "meta_description_length": meta_description_length,
        "canonical": canonical,
        "canonical_normalized": canonical_normalized,
        "page_url_normalized": page_url_normalized,
        "robots_meta": robots_meta,
        "h1": h1,
        "h1_count": h1_count,
        "h2_count": h2_count,
        "h3_count": h3_count,
        "word_count": word_count,
        "links_internal": links_internal,
        "links_external": links_external,
        "links_javascript_only": links_javascript_only,
        "links_images_missing_alt": links_images_missing_alt,
        "link_image_alt_gaps": link_image_alt_gaps,
        "images_total": images_total,
        "images_missing_alt": images_missing_alt,
        "jsonld_types": jsonld_types_unique,
        "jsonld_contexts": jsonld_contexts_unique,
        "jsonld_items_count": jsonld_items_count,
        "jsonld_objects": jsonld_objects,

        # flags
        "title_missing": title_missing,
        "meta_description_missing": meta_description_missing,
        "multiple_h1": multiple_h1,

        # errors
        "errors": errors,
    }
