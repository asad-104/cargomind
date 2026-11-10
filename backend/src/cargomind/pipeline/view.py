"""Document-level resolution of page-level field records.

- A scalar field that appears on several pages resolves to one value when all
  canonical values agree; if they conflict, the result is uncertain (both raw
  values listed), never a silent pick.
- Line items are concatenated across pages in page order.
- List fields (container numbers) are the union across pages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from cargomind.pipeline.types import DocumentView, FieldRecord

_LINE = re.compile(r"^line_items\[(\d+)\]\.(\w+)$")
_LIST = re.compile(r"^(\w+)\[(\d+)\]$")


@dataclass(frozen=True)
class Resolved:
    record: FieldRecord | None  # None: no record with a value
    conflict: bool = False


def scalar(view: DocumentView, name: str) -> Resolved:
    records = [r for r in view.fields if r.field_path == name and r.present]
    if not records:
        return Resolved(None)
    human = [r for r in records if r.human]
    if human:
        return Resolved(human[0])
    values = {r.canonical for r in records if not r.uncertain}
    if len(values) <= 1 and not any(r.uncertain for r in records):
        return Resolved(sorted(records, key=lambda r: r.page)[0])
    if len({r.canonical for r in records}) == 1:
        # Same value but at least one uncertain record: uncertain overall.
        first = sorted(records, key=lambda r: r.page)[0]
        reason = next((r.reason for r in records if r.uncertain), None)
        return Resolved(replace(first, uncertain=True, reason=reason))
    raws = "; ".join(f"page {r.page}: {r.raw!r}" for r in sorted(records, key=lambda r: r.page))
    first = sorted(records, key=lambda r: r.page)[0]
    return Resolved(
        replace(first, uncertain=True, reason=f"conflicting values across pages ({raws})"),
        conflict=True,
    )


def has_field(view: DocumentView, name: str) -> bool:
    """True if any page reported this field (with or without a value)."""
    return any(r.field_path == name or r.field_path.startswith(f"{name}[") for r in view.fields)


def list_values(view: DocumentView, name: str) -> list[FieldRecord]:
    seen: dict[str | None, FieldRecord] = {}
    for record in sorted(view.fields, key=lambda r: (r.page, r.field_path)):
        m = _LIST.match(record.field_path)
        if m and m.group(1) == name and record.present:
            key = record.canonical if not record.uncertain else f"raw:{record.raw}"
            seen.setdefault(key, record)
    return list(seen.values())


def line_items(view: DocumentView) -> list[dict[str, FieldRecord]]:
    """Line items in document order: page, then index on the page."""
    lines: dict[tuple[int, int], dict[str, FieldRecord]] = {}
    for record in view.fields:
        m = _LINE.match(record.field_path)
        if m:
            lines.setdefault((record.page, int(m.group(1))), {})[m.group(2)] = record
    return [lines[key] for key in sorted(lines)]
