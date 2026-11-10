"""FastAPI application factory and lifespan (worker start, stale-job reset)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import inspect

import cargomind
from cargomind.adapters.model.base import ModelAdapter
from cargomind.adapters.model.mistral import MistralAdapter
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
from cargomind.db.types import utcnow
from cargomind.logging_config import configure_logging, log_event
from cargomind.services import queue
from cargomind.services.container import Container, WorkerStatus
from cargomind.services.job_outcomes import Handler
from cargomind.services.model_gateway import ModelGateway, tokens_used_this_month
from cargomind.services.processing import MODEL_UNCONFIGURED, PipelineHandler
from cargomind.worker.runner import Worker

logger = logging.getLogger(__name__)


class DatabaseNotMigratedError(RuntimeError):
    pass


def build_gateway(container: Container, adapter: ModelAdapter | None) -> ModelGateway | None:
    """A gateway only when a model is usable: an injected adapter, or a configured provider."""
    settings = container.settings
    if adapter is None:
        if not settings.model_configured or settings.mistral_api_key is None:
            return None
        adapter = MistralAdapter(
            base_url=settings.model_base_url,
            api_key=settings.mistral_api_key.get_secret_value(),
            model_id=settings.model_version,
            ocr_model_id=settings.ocr_model_version or None,
            timeout_seconds=settings.model_timeout_seconds,
        )
    return ModelGateway(adapter, settings, container.session_factory)


def create_app(
    settings: Settings | None = None,
    *,
    handler: Handler | None = None,
    limiter: SlidingWindowLimiter | None = None,
    configure_logs: bool = True,
    model_adapter: ModelAdapter | None = None,
) -> FastAPI:
    """Build the app. `model_adapter` (tests) overrides the configured provider."""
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
    gateway = build_gateway(container, model_adapter)
    job_handler = handler or PipelineHandler(container, lambda: gateway)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not inspect(engine).has_table("processing_jobs"):
            raise DatabaseNotMigratedError("Database is not migrated; run `make migrate`")
        storage.ensure_dirs()
        with container.session() as session:
            reset = queue.reset_stale_running(session)
            requeued: list[str] = []
            if gateway is not None:
                requeued += queue.requeue_paused(session, MODEL_UNCONFIGURED)
                if tokens_used_this_month(session, utcnow()) < settings.model_monthly_token_budget:
                    requeued += queue.requeue_paused(session, "budget_exhausted")
        log_event(
            logger,
            "startup",
            version=cargomind.__version__,
            stale_jobs_reset=len(reset),
            paused_jobs_requeued=len(requeued),
            model_configured=gateway is not None,
        )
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
