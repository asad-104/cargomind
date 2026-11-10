"""Excerpt verification against the cited page (ADR 0009, spec AC-24).

Match types, tried in order:
- "verbatim": the excerpt occurs in the page text exactly.
- "normalized": it occurs after Unicode NFKC, case-folding and collapsing all
  whitespace runs to one space, on both sides. No other normalization is applied.

A field is uncertain when its excerpt is missing, not found on the cited page,
or does not contain the extracted value (compared with the same normalization).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_WS = re.compile(r"\s+")


def normalize_for_match(text: str) -> str:
    return _WS.sub(" ", unicodedata.normalize("NFKC", text).casefold()).strip()


@dataclass(frozen=True)
class ExcerptCheck:
    excerpt_verified: bool
    match_type: str | None  # "verbatim" | "normalized" | None
    value_in_excerpt: bool | None
    uncertain: bool
    reason: str | None


def check_excerpt(value: str | None, excerpt: str | None, page_text: str) -> ExcerptCheck:
    if value is None or not value.strip():
        # Absent value: nothing to verify, not uncertain.
        return ExcerptCheck(False, None, None, False, None)
    if excerpt is None or not excerpt.strip():
        return ExcerptCheck(False, None, None, True, "no source excerpt")
    if excerpt in page_text:
        match_type: str | None = "verbatim"
    elif normalize_for_match(excerpt) in normalize_for_match(page_text):
        match_type = "normalized"
    else:
        return ExcerptCheck(False, None, None, True, "excerpt not found on the cited page")
    in_excerpt = normalize_for_match(value) in normalize_for_match(excerpt)
    if not in_excerpt:
        return ExcerptCheck(True, match_type, False, True, "value not contained in its excerpt")
    return ExcerptCheck(True, match_type, True, False, None)
