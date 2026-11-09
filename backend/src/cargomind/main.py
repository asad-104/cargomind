"""FastAPI application factory and lifespan (worker start, stale-job reset)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import inspect

import cargomind
from cargomind.adapters.storage.local import LocalStorage
from cargomind.api.errors import install_error_handlers
from cargomind.api.middleware import (
    JsonCORSMiddleware,
    RateLimitMiddleware,
    RequestIdMiddleware,
    SlidingWindowLimiter,
)
from cargomind.api.v1.routes import router
from cargomind.config import Settings, get_settings
from cargomind.db.session import make_engine, make_session_factory
from cargomind.logging_config import configure_logging, log_event
from cargomind.services import queue
from cargomind.services.container import Container, WorkerStatus
from cargomind.worker.handlers import Handler, pipeline_unavailable_handler
from cargomind.worker.runner import Worker

logger = logging.getLogger(__name__)


class DatabaseNotMigratedError(RuntimeError):
    pass


def create_app(
    settings: Settings | None = None,
    *,
    handler: Handler | None = None,
    limiter: SlidingWindowLimiter | None = None,
    configure_logs: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    if configure_logs:
        configure_logging(settings.log_level, settings.secret_values())

    engine = make_engine(settings.database_url)
    storage = LocalStorage(settings.uploads_dir, settings.tmp_dir)
    container = Container(
        settings=settings,
        engine=engine,
        session_factory=make_session_factory(engine),
        storage=storage,
    )
    job_handler = handler or pipeline_unavailable_handler

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not inspect(engine).has_table("processing_jobs"):
            raise DatabaseNotMigratedError("Database is not migrated; run `make migrate`")
        storage.ensure_dirs()
        with container.session() as session:
            reset = queue.reset_stale_running(session)
        log_event(logger, "startup", version=cargomind.__version__, stale_jobs_reset=len(reset))
        worker: Worker | None = None
        if settings.worker_enabled:
            worker = Worker(container.session_factory, job_handler, settings.worker_poll_seconds)
            worker.start()
            container.notify_job_enqueued = worker.notify
            container.worker_status = lambda: worker.status if worker else WorkerStatus("stopped")
        try:
            yield
        finally:
            if worker is not None:
                await worker.stop()
            engine.dispose()

    app = FastAPI(
        title="CargoMind API",
        version=cargomind.__version__,
        lifespan=lifespan,
        docs_url="/api/docs" if settings.app_env != "prod" else None,
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.container = container
    install_error_handlers(app)
    app.include_router(router)
    # Added innermost first: RateLimit → CORS → RequestId (outermost).
    app.add_middleware(
        RateLimitMiddleware,
        general_per_min=settings.api_rate_limit_per_min,
        upload_per_min=settings.api_upload_rate_limit_per_min,
        limiter=limiter,
    )
    app.add_middleware(
        JsonCORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestIdMiddleware)
    return app
