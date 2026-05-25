from __future__ import annotations

import re
from typing import Any

META_DESCRIPTION_MIN_REVIEW_SCORE = 0.88
META_DESCRIPTION_SKIP_LLM_SCORE = 0.90
META_DESCRIPTION_MIN_CANDIDATE_SCORE = META_DESCRIPTION_MIN_REVIEW_SCORE

META_DESCRIPTION_TEXT_ARTIFACT_PATTERNS = (
    r"\blasere[a-z]*\b",
    r"\bcanone[a-z]*\b",
    r"\bdeangle\b",
    r"\bdeaffichage\b",
    r"\bleecran\b",
    r"\bfaeade\b",
    r"\bjusqu[' ]?e\b",
    r"\bretro\s*-\s*clairage\b",
    r"\be\s+cran\b",
    r"\b[a-z]{4,}\s+e(?:\s|,|\.|$)",
    r"\b(?:ecran|affichage)\s+e\b",
    r"\bzoom\s+optique\s+\d+x\s+e\b",
    r"\bcapacite\s+\d+\s+dynamique\b",
    r"\b\d+\s*e\b",
    r"\b\d+e[a-z]{2,}\b",
    r"\breflexe\d+\b",
)


def meta_description_text_artifact_reason(*, text: Any, folded_text: str) -> str | None:
    raw_text = str(text or "")
    if any(marker in raw_text for marker in ("�", "\ufffd")):
        return "text_replacement_character"
    if any(marker in folded_text for marker in ("aƒ", "a‚", "i¿1⁄2")):
        return "text_mojibake_marker"
    if re.search(r"\b([a-z]{4,})\s+\1\b", folded_text):
        return "text_duplicate_word"
    if any(re.search(pattern, folded_text) for pattern in META_DESCRIPTION_TEXT_ARTIFACT_PATTERNS):
        return "text_artifact_french_encoding"
    return None
