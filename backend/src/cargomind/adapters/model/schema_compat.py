"""Convert Pydantic JSON Schemas to the subset documented for Gemini structured output.

Per Google's structured-output docs (accessed 2026-11-16), supported keywords include
types (with "null" in type arrays for nullable fields), properties, required,
additionalProperties, enum, format, items, prefixItems, min/maxItems, minimum,
maximum, title and description. `$ref`/`$defs` are only mentioned for recursion and
`anyOf` is not listed, so this converter:

- inlines every `$ref` into `#/$defs/...` and drops `$defs`
- turns `anyOf: [X, {"type": "null"}]` into X with `type: [X.type, "null"]`
- drops `title` and `default` (not needed, and they enlarge the schema)

The converted schema must accept and reject the same documents as the Pydantic
model (round-trip tests). Responses are still validated by Pydantic regardless of
what the provider enforces.
"""

from __future__ import annotations

import copy
from typing import Any

_DROP = {"title", "default"}


class SchemaConversionError(ValueError):
    pass


def _resolve(ref: str, defs: dict[str, Any]) -> dict[str, Any]:
    prefix = "#/$defs/"
    if not ref.startswith(prefix) or ref[len(prefix) :] not in defs:
        raise SchemaConversionError(f"unsupported $ref: {ref}")
    resolved: dict[str, Any] = defs[ref[len(prefix) :]]
    return resolved


def _convert(node: Any, defs: dict[str, Any], depth: int) -> Any:
    if depth > 32:
        raise SchemaConversionError("schema nesting too deep (recursive $ref?)")
    if isinstance(node, list):
        return [_convert(item, defs, depth + 1) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        merged = {
            **copy.deepcopy(_resolve(node["$ref"], defs)),
            **{k: v for k, v in node.items() if k != "$ref"},
        }
        return _convert(merged, defs, depth + 1)
    if "anyOf" in node:
        options = node["anyOf"]
        non_null = [o for o in options if o != {"type": "null"}]
        if len(options) == 2 and len(non_null) == 1:
            inner = _convert(non_null[0], defs, depth + 1)
            base_type = inner.get("type")
            if isinstance(base_type, str):
                rest = {k: v for k, v in node.items() if k not in ("anyOf", *_DROP)}
                return {**inner, **_convert(rest, defs, depth + 1), "type": [base_type, "null"]}
        raise SchemaConversionError("only nullable anyOf ([X, null]) is supported")
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _DROP or key == "$defs":
            continue
        if key == "properties":
            out[key] = {name: _convert(sub, defs, depth + 1) for name, sub in value.items()}
        else:
            out[key] = _convert(value, defs, depth + 1)
    return out


def to_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    defs = schema.get("$defs", {})
    converted = _convert(schema, defs, 0)
    if not isinstance(converted, dict):
        raise SchemaConversionError("schema root must be an object")
    return converted
