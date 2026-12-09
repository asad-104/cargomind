"""Confidence comes from evidence only (ADR 0009; AC-25, AC-26).

The schema keeps a nullable `self_reported_confidence` column from the initial migration,
but nothing asks the model for a confidence, writes the column, returns it from the API or
exports it. So no self-reported number can be shown as calibrated or used to confirm a value.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel

from cargomind.api.v1 import schemas as api_schemas
from cargomind.pipeline import schemas as extraction_schemas
from cargomind.services import export

SRC = Path(__file__).resolve().parents[1] / "src" / "cargomind"


def test_no_extraction_schema_asks_the_model_for_a_confidence() -> None:  # AC-26
    for name in dir(extraction_schemas):
        model = getattr(extraction_schemas, name)
        if (
            isinstance(model, type)
            and issubclass(model, BaseModel)
            and model is not BaseModel
            and model.__module__ == extraction_schemas.__name__
        ):
            text = json.dumps(model.model_json_schema()).lower()
            assert "confidence" not in text, name
            assert "probability" not in text, name
    for prompt in (SRC / "pipeline" / "prompts").rglob("*"):
        if prompt.is_file() and "__pycache__" not in prompt.parts:
            assert "confidence" not in prompt.read_text().lower(), prompt.name


def test_self_reported_confidence_is_never_written_or_exposed() -> None:  # AC-26
    users = [
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if "self_reported_confidence" in p.read_text()
    ]
    assert users == ["db/models.py"], users  # declared only; no code path writes or reads it
    for name in ("FieldOut", "FieldRecOut", "FieldEvidenceOut"):
        assert not any("confidence" in f for f in getattr(api_schemas, name).model_fields), name
    assert "confidence" not in Path(export.__file__).read_text().lower()


def test_ui_never_shows_a_confidence_percentage() -> None:  # AC-26
    frontend = Path(__file__).resolve().parents[2] / "frontend" / "src" / "app"
    pattern = re.compile(r"confidence", re.IGNORECASE)
    hits = [p.name for p in frontend.rglob("*.tsx") if pattern.search(p.read_text())]
    assert hits == [], hits
