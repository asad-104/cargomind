"""Pipeline version recorded on jobs and every result row (idempotency key part)."""

from __future__ import annotations

from cargomind.pipeline.prompts import extraction_v2
from cargomind.pipeline.schemas import SCHEMA_VERSION

#: p4b: after dev pass 1 (prompt v2, schema v2; reconciliation rules v2 and the other B1-B8
#: fixes). At most 32 characters (column width).
PIPELINE_VERSION = f"p4b:{extraction_v2.PROMPT_VERSION}:{SCHEMA_VERSION}"
