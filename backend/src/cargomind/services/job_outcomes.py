"""Job handler interface and outcomes (shared by services and the worker).

Lives in services so pipeline code in services can return outcomes without
importing the worker package (ADR 0002 layering: worker → services).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime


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
