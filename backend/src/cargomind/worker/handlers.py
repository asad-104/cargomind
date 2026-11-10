"""Job handler types (re-exported from services.job_outcomes) and the no-pipeline handler.

`pipeline_unavailable_handler` is kept for tests and diagnostics; the app uses the
pipeline handler (services.processing.PipelineHandler) by default from Phase 3a.
"""

from __future__ import annotations

from cargomind.services.job_outcomes import (
    Failed,
    Handler,
    JobContext,
    Outcome,
    Paused,
    Succeeded,
)

__all__ = [
    "Failed",
    "Handler",
    "JobContext",
    "Outcome",
    "Paused",
    "Succeeded",
    "pipeline_unavailable_handler",
]

PIPELINE_UNAVAILABLE = "pipeline_unavailable"


def pipeline_unavailable_handler(_ctx: JobContext) -> Outcome:
    return Paused(reason=PIPELINE_UNAVAILABLE, resume_at=None)
