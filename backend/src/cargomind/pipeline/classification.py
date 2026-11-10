"""Deterministic document classification from keyword and layout cues (ADR 0008).

Returns a document type only when the evidence is clear; otherwise
`inconclusive`, and only then may a model be asked. The matched cues are
returned so the decision is explainable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cargomind.pipeline.types import DocType

RULES_VERSION = "cls-rules-v1"

#: A title cue found within this many characters of the start counts as a layout cue.
TITLE_ZONE_CHARS = 400
TITLE_WEIGHT = 4
TITLE_ZONE_BONUS = 3
MIN_SCORE = 6
MIN_MARGIN = 3


@dataclass(frozen=True)
class Cue:
    name: str
    pattern: re.Pattern[str]
    weight: int
    is_title: bool = False
    head_only: bool = False  # must appear in the title zone (layout cue)


def _cue(
    name: str, regex: str, weight: int = 1, *, title: bool = False, head_only: bool = False
) -> Cue:
    return Cue(
        name,
        re.compile(regex, re.IGNORECASE | re.MULTILINE),
        TITLE_WEIGHT if title else weight,
        title,
        head_only,
    )


CUES: dict[DocType, list[Cue]] = {
    DocType.commercial_invoice: [
        _cue("title:commercial invoice", r"\bcommercial\s+invoice\b", title=True),
        _cue("title:invoice", r"^\s*(tax\s+)?invoice\s*$", title=True, head_only=True),
        _cue("invoice number", r"\binvoice\s*(no\.?|number|#)", 2),
        _cue("invoice date", r"\binvoice\s+date\b", 2),
        _cue("unit price", r"\bunit\s+price\b", 2),
        _cue("total amount", r"\b(total\s+amount|amount\s+due|invoice\s+total)\b", 2),
    ],
    DocType.packing_list: [
        _cue("title:packing list", r"\bpacking\s+(list|slip)\b", title=True),
        _cue("net weight", r"\bnet\s+(weight|wt)\b", 1),
        _cue("gross weight", r"\bgross\s+(weight|wt)\b", 1),
        _cue("cartons", r"\b(cartons?|ctns?)\b", 1),
        _cue("dimensions", r"\b(dimensions?|measurements?|cbm)\b", 1),
        _cue("packages", r"\b(no\.?\s+of\s+)?packages\b", 1),
    ],
    DocType.bill_of_lading: [
        _cue("title:bill of lading", r"\b(bill\s+of\s+lading|sea\s+waybill)\b", title=True),
        _cue("b/l number", r"\bb\s*/\s*l\s*(no\.?|number)", 2),
        _cue("notify party", r"\bnotify\s+party\b", 2),
        _cue("port of loading", r"\bport\s+of\s+loading\b", 2),
        _cue("port of discharge", r"\bport\s+of\s+discharge\b", 2),
        _cue("vessel", r"\b(vessel|voyage)\b", 1),
    ],
    DocType.purchase_order: [
        _cue("title:purchase order", r"\bpurchase\s+order\b", title=True),
        _cue("order date", r"\border\s+date\b", 2),
        _cue("vendor", r"\b(vendor|supplier)\b", 1),
        _cue("ship to", r"\bship\s+to\b", 1),
        _cue("delivery date", r"\b(requested\s+)?delivery\s+date\b", 1),
    ],
    DocType.delivery_instruction: [
        _cue(
            "title:delivery instruction",
            r"\bdelivery\s+(instructions?|order)\b",
            title=True,
        ),
        _cue("deliver to", r"\bdeliver\s+to\b", 2),
        _cue("delivery address", r"\bdelivery\s+address\b", 2),
        _cue("release", r"\b(release|collection)\s+(to|of)\b", 1),
    ],
    DocType.supporting_certificate: [
        _cue(
            "title:certificate",
            r"\bcertificate\s+of\s+(origin|analysis|conformity|inspection)\b",
            title=True,
        ),
        _cue("certify", r"\b(hereby\s+)?certif(y|ies)\b", 2),
        _cue("issuing authority", r"\b(issuing\s+authority|chamber\s+of\s+commerce)\b", 2),
        _cue("certificate number", r"\bcertificate\s*(no\.?|number)", 2),
    ],
}


@dataclass(frozen=True)
class ClassificationResult:
    doc_type: DocType | None  # None means inconclusive
    scores: dict[str, int] = field(default_factory=dict)
    matched_cues: dict[str, list[str]] = field(default_factory=dict)
    reason: str = ""

    @property
    def inconclusive(self) -> bool:
        return self.doc_type is None


def classify(page_texts: list[str]) -> ClassificationResult:
    """Score every document type; decide only with a clear winner."""
    text = "\n".join(page_texts)
    head = text.lstrip()[:TITLE_ZONE_CHARS]
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}
    for doc_type, cues in CUES.items():
        score = 0
        hits: list[str] = []
        for cue in cues:
            if cue.pattern.search(head if cue.head_only else text):
                score += cue.weight
                hits.append(cue.name)
                if cue.is_title and cue.pattern.search(head):
                    score += TITLE_ZONE_BONUS
                    hits.append(f"layout:{cue.name} in title zone")
        scores[doc_type.value] = score
        matched[doc_type.value] = hits
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    (best, best_score), (_, second_score) = ranked[0], ranked[1]
    if best_score < MIN_SCORE:
        return ClassificationResult(None, scores, matched, f"top score {best_score} < {MIN_SCORE}")
    if best_score - second_score < MIN_MARGIN:
        return ClassificationResult(
            None, scores, matched, f"margin {best_score - second_score} < {MIN_MARGIN}"
        )
    return ClassificationResult(DocType(best), scores, matched, "clear winner")
