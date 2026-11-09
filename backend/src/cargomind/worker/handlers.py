"""Job handler interface and the Phase 2 default handler.

The default handler runs no pipeline: it pauses the job with
`pause_reason="pipeline_unavailable"` and never marks documents processed or
writes any field. The real pipeline handler arrives in Phase 3.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

PIPELINE_UNAVAILABLE = "pipeline_unavailable"


@dataclass(frozen=True)
class JobContext:
    job_id: str
    document_id: str
    attempt: int


@dataclass(frozen=True)
class Succeeded:
    pass


@dataclass(frozen=True)
class Paused:
    reason: str
    resume_at: datetime | None = None


@dataclass(frozen=True)
class Failed:
    error_code: str


Outcome = Succeeded | Paused | Failed
Handler = Callable[[JobContext], Outcome]


def pipeline_unavailable_handler(_ctx: JobContext) -> Outcome:
    return Paused(reason=PIPELINE_UNAVAILABLE, resume_at=None)
