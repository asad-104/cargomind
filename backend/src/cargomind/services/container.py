"""Runtime dependencies shared by API routes and the worker."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from cargomind.adapters.storage.local import LocalStorage
from cargomind.config import Settings


@dataclass
class WorkerStatus:
    state: str  # "running", "stopped" or "disabled"


def _noop() -> None:
    return None


def _disabled() -> WorkerStatus:
    return WorkerStatus(state="disabled")


@dataclass
class Container:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    storage: LocalStorage
    notify_job_enqueued: Callable[[], None] = field(default=_noop)
    worker_status: Callable[[], WorkerStatus] = field(default=_disabled)
    #: Startup models.list version check per model (AC-85); None = the check did not run.
    model_status: list[dict[str, str]] | None = None

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()
