from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse


_PUNCTUATION_RE = re.compile(r"[.!?,;:]")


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
        # take first label: galylio.com -> galylio
        brand = host.split(".")[0].strip()
        return brand.capitalize() if brand else None
    except Exception:
        return None


def _truncate_words(text: str, max_len: int) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= max_len:
        return t
    cut = t[: max_len + 1]
    # cut at last space to avoid mid-word
    i = cut.rfind(" ")
    if i <= 0:
        return t[:max_len].strip()
    return cut[:i].strip()


def propose_title(current: str | None, url: str | None) -> str | None:
    if not current:
        return None

    t = re.sub(r"\s+", " ", current).strip()
    if not t:
        return None

    # if too long, try to shorten smartly by separators
    if len(t) > 60:
        for sep in [" | ", " - ", " — ", " – "]:
            if sep in t:
                left = t.split(sep)[0].strip()
                if 15 <= len(left) <= 60:
                    return left
        return _truncate_words(t, 60)

    # if too short, enrich with brand if available
    if len(t) < 15:
        brand = _brand_from_url(url)
        if brand and brand.lower() not in t.lower():
            candidate = f"{t} | {brand}"
            return candidate if len(candidate) <= 60 else _truncate_words(candidate, 60)
        return t

    return t


def _clean_truncated_sentence(text: str) -> str:
    """
    Ensure truncated text ends cleanly:
    - Prefer ending on punctuation.
    - Otherwise cut at last full word.
    """
    if not text:
        return text

    # If already ends cleanly, keep it
    if text[-1] in ".!?":
        return text

    # Try to cut at last punctuation
    cut_at = -1
    for i in range(len(text) - 1, -1, -1):
        if _PUNCTUATION_RE.search(text[i]):
            cut_at = i
            break

    if cut_at != -1:
        text = text[: cut_at + 1]
    else:
        # Fallback: cut at last space
        if " " in text:
            text = text.rsplit(" ", 1)[0]

    text = text.rstrip(" ,;:")
    if text and text[-1] not in ".!?":
        text += "."

    return text


def propose_meta_description(current: str | None, title: str | None, h1: str | None, url: str | None) -> str | None:
    # If current exists and too long -> trim
    if current:
        d = re.sub(r"\s+", " ", current).strip()
        if len(d) > 160:
            raw = _truncate_words(d, 160)
            return _clean_truncated_sentence(raw)
        if len(d) < 50:
            # too short: try to expand with title/brand lightly
            brand = _brand_from_url(url)
            base = d
            suffix = title or h1 or brand
            if suffix and suffix.lower() not in base.lower():
                candidate = f"{base} - {suffix}"
                candidate = re.sub(r"\s+", " ", candidate).strip()
                return _truncate_words(candidate, 160)
            return d
        return d

    # Missing: build a minimal description from h1/title (deterministic)
    base = (h1 or title or "").strip()
    if not base:
        return None
    brand = _brand_from_url(url)
    candidate = f"{base} - {brand}" if brand and brand.lower() not in base.lower() else base
    candidate = re.sub(r"\s+", " ", candidate).strip()
    # Ensure not absurdly short: if very short, keep as is (still better than empty)
    return _clean_truncated_sentence(_truncate_words(candidate, 160))


def build_action_payload(action_type: str, features: dict[str, Any]) -> dict[str, Any]:
    url = features.get("url")

    if action_type == "UPDATE_TITLE":
        current = features.get("title")
        proposed = propose_title(current=current, url=url)
        return {"current": current, "proposed": proposed}

    if action_type == "UPDATE_META_DESCRIPTION":
        current = features.get("meta_description")
        proposed = propose_meta_description(
            current=current,
            title=features.get("title"),
            h1=features.get("h1"),
            url=url,
        )
        return {"current": current, "proposed": proposed}

    if action_type == "SET_CANONICAL":
        current = features.get("canonical")
        proposed = url
        return {"current": current, "proposed": proposed}

    if action_type == "ADD_H1":
        title = (features.get("title") or "").strip()
        proposed: str | None
        if title:
            # Keep the left-most part before common branding separators
            proposed = re.split(r"\s(?:-|–|—|•|\|)\s", title, maxsplit=1)[0].strip()
        else:
            proposed = None

        if proposed and len(proposed) > 80:
            proposed = proposed[:80].rsplit(" ", 1)[0]

        return {"proposed": proposed}

    # Default: keep payload empty (we enrich only safe actions for now)
    return {}
