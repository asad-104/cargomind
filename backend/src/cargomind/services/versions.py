"""Pipeline version recorded on jobs and every result row (idempotency key part)."""

from __future__ import annotations

from cargomind.pipeline.prompts import extraction_v1
from cargomind.pipeline.schemas import SCHEMA_VERSION

PIPELINE_VERSION = f"p3a:{extraction_v1.PROMPT_VERSION}:{SCHEMA_VERSION}"
