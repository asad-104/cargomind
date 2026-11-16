"""Parse and validate model output; allowlisted syntactic repairs only (spec AC-21, AC-22).

Allowed repairs, applied only when the raw text is not valid JSON:
- "strip_code_fence": remove a surrounding ```json … ``` / ``` … ``` fence
- "strip_trailing_code_fence": remove a single unpaired ``` at the very end (ADR 0029;
  seen from Gemma in the 2026-11-16 feasibility test)
- "strip_bom": remove a leading byte-order mark
- "remove_trailing_commas": drop commas directly before `}` or `]` outside strings

None of these can change a value: they touch only characters outside JSON
strings. Everything else is a failure, recorded with its errors.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

_FENCE = re.compile(r"^\s*```(?:json|JSON)?\s*\n(.*)\n\s*```\s*$", re.DOTALL)
_TRAILING_FENCE = re.compile(r"\s*```\s*$")


@dataclass
class ParseResult:
    ok: bool
    value: BaseModel | None = None
    error_kind: str | None = None  # invalid_json | schema_invalid
    errors: list[str] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)


def _remove_trailing_commas(text: str) -> str:
    out: list[str] = []
    in_string = escape = False
    i = 0
    while i < len(text):
        ch = text[i]
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            out.append(ch)
        elif ch == ",":
            j = i + 1
            while j < len(text) and text[j] in " \t\r\n":
                j += 1
            if j < len(text) and text[j] in "}]":
                i += 1
                continue
            out.append(ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _loads(text: str) -> tuple[Any, list[str], str | None]:
    try:
        return json.loads(text), [], None
    except json.JSONDecodeError:
        pass
    repairs: list[str] = []
    candidate = text
    if candidate.startswith("﻿"):
        candidate = candidate[1:]
        repairs.append("strip_bom")
    if m := _FENCE.match(candidate):
        candidate = m.group(1)
        repairs.append("strip_code_fence")
    elif (
        not candidate.lstrip().startswith("```")
        and candidate.count("```") == 1
        and (m := _TRAILING_FENCE.search(candidate))
    ):
        # Exactly one fence, at the very end, with no opening fence: drop it.
        candidate = candidate[: m.start()]
        repairs.append("strip_trailing_code_fence")
    try:
        return json.loads(candidate), repairs, None
    except json.JSONDecodeError:
        pass
    fixed = _remove_trailing_commas(candidate)
    if fixed != candidate:
        repairs.append("remove_trailing_commas")
        try:
            return json.loads(fixed), repairs, None
        except json.JSONDecodeError as exc:
            return None, repairs, f"invalid JSON after repairs: {exc.msg} at {exc.pos}"
    return None, repairs, "invalid JSON"


def parse_output(text: str, model: type[BaseModel]) -> ParseResult:
    data, repairs, error = _loads(text)
    if error is not None:
        return ParseResult(False, error_kind="invalid_json", errors=[error], repairs=repairs)
    try:
        value = model.model_validate(data)
    except ValidationError as exc:
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        return ParseResult(False, error_kind="schema_invalid", errors=errors[:20], repairs=repairs)
    return ParseResult(True, value=value, repairs=repairs)
