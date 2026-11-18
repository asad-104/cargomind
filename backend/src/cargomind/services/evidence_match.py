"""Locate a verified excerpt on a page from positioned text (read-only; spec AC-92).

Input is positioned text taken from the page itself: PDF text-layer characters, or
Tesseract words. The excerpt is matched with the same normalization the pipeline used
to verify it (Unicode NFKC and case folding), and with whitespace ignored, so line breaks
and the spacing differences allowed by `normalized_spacing` do not prevent a match.
Spaces are not part of the positioned text, so ignoring them never matches characters
that are not on the page.

Boxes are only ever unions of the matched glyphs' own boxes: if the excerpt is not found,
the result is empty. A box is never invented. When the excerpt occurs more than once on
the page, every occurrence is returned (the pipeline's check cannot tell which one the
model read either).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Glyph:
    """Positioned text: one character (text layer) or one word (OCR), with its box as
    page fractions, top-left origin."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float


def _norm(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def _lines(glyphs: list[Glyph]) -> list[Box]:
    """Union the glyphs line by line (a new line starts when a glyph does not overlap the
    current line vertically, or runs backwards)."""
    boxes: list[Box] = []
    line: list[Glyph] = []

    def flush() -> None:
        if line:
            x0 = min(g.x0 for g in line)
            y0 = min(g.y0 for g in line)
            x1 = max(g.x1 for g in line)
            y1 = max(g.y1 for g in line)
            boxes.append(Box(round(x0, 5), round(y0, 5), round(x1 - x0, 5), round(y1 - y0, 5)))
            line.clear()

    for g in glyphs:
        if line:
            last = line[-1]
            overlap = min(last.y1, g.y1) - max(last.y0, g.y0)
            height = min(last.y1 - last.y0, g.y1 - g.y0)
            if overlap < 0.5 * height or g.x0 < last.x0 - 1e-6:
                flush()
        line.append(g)
    flush()
    return boxes


def match_excerpt(glyphs: list[Glyph], excerpt: str) -> list[list[Box]]:
    """Every occurrence of `excerpt` on the page, each as its line boxes."""
    target = _norm(excerpt)
    if not target:
        return []
    chars: list[str] = []
    owner: list[int] = []
    for index, glyph in enumerate(glyphs):
        for ch in _norm(glyph.text):
            chars.append(ch)
            owner.append(index)
    text = "".join(chars)
    found: list[list[Box]] = []
    start = text.find(target)
    while start != -1:
        members = sorted(set(owner[start : start + len(target)]))
        found.append(_lines([glyphs[i] for i in members]))
        start = text.find(target, start + len(target))
    return found
