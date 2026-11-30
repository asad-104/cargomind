"""FastAPI application factory and lifespan (worker start, stale-job reset)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import inspect, select

import cargomind
from cargomind.adapters.model.base import ModelAdapter, ModelError
from cargomind.adapters.model.gemini import GeminiAdapter
from cargomind.adapters.model.mistral import MistralAdapter
from cargomind.adapters.storage.local import LocalStorage
from cargomind.adapters.text.tesseract import OcrEngine
from cargomind.api.errors import install_error_handlers
from cargomind.api.middleware import (
    JsonCORSMiddleware,
    RateLimitMiddleware,
    RequestIdMiddleware,
    SlidingWindowLimiter,
)
from cargomind.api.v1.routes import router
from cargomind.config import Settings, get_settings
from cargomind.db.models import ModelCall
from cargomind.db.session import make_engine, make_session_factory
from cargomind.db.types import utcnow
from cargomind.logging_config import configure_logging, log_event
from cargomind.services import model_versions, queue, usage_ledger
from cargomind.services.container import Container, WorkerStatus
from cargomind.services.job_outcomes import Handler
from cargomind.services.model_gateway import ModelGateway, tokens_used_this_month
from cargomind.services.processing import MODEL_UNCONFIGURED, OCR_UNAVAILABLE, PipelineHandler
from cargomind.worker.runner import Worker

logger = logging.getLogger(__name__)


class DatabaseNotMigratedError(RuntimeError):
    pass


def build_adapter(settings: Settings) -> ModelAdapter | None:
    """The configured provider's adapter, or None if it is not configured (ADR 0026)."""
    if not settings.model_configured:
        return None
    if settings.ai_provider == "gemini" and settings.gemini_api_key is not None:
        return GeminiAdapter(
            base_url=settings.gemini_base_url,
            api_key=settings.gemini_api_key.get_secret_value(),
            model_id=settings.gemini_primary_model,
            timeout_seconds=settings.model_timeout_seconds,
            thinking=settings.thinking_for,
        )
    if settings.ai_provider == "mistral" and settings.mistral_api_key is not None:
        return MistralAdapter(  # dormant, unverified (ADR 0005 superseded)
            base_url=settings.model_base_url,
            api_key=settings.mistral_api_key.get_secret_value(),
            model_id=settings.model_version,
            ocr_model_id=settings.ocr_model_version or None,
            timeout_seconds=settings.model_timeout_seconds,
        )
    return None


def check_listed_versions(gateway: ModelGateway, settings: Settings) -> None:
    """ADR 0028: compare models.list versions with the stored values; block on mismatch."""
    adapter = gateway.adapter
    complete = True
    try:
        # One request (pageSize 1000) at start; an incomplete list never counts as "changed".
        models = adapter.list_models(max_pages=1) if isinstance(adapter, GeminiAdapter) else None
        if isinstance(adapter, GeminiAdapter):
            complete = adapter.last_list_complete
            log_event(
                logger,
                "models_list_done",
                requests=adapter.last_list_pages,
                complete=complete,
                models=len(models or []),
            )
    except ModelError as exc:
        log_event(logger, "models_list_failed", logging.WARNING, error_code=exc.code)
        models = None
    gateway.blocked = model_versions.blocked_models(settings, models, complete)
    for model, reason in gateway.blocked.items():
        log_event(logger, "model_blocked", logging.WARNING, model=model, reason=reason)


def build_gateway(container: Container, adapter: ModelAdapter | None) -> ModelGateway | None:
    """A gateway only when a model is usable: an injected adapter, or a configured provider."""
    adapter = adapter or build_adapter(container.settings)
    if adapter is None:
        return None
    return ModelGateway(
        adapter, container.settings, container.session_factory, ledger=container.ledger
    )


def create_app(
    settings: Settings | None = None,
    *,
    handler: Handler | None = None,
    limiter: SlidingWindowLimiter | None = None,
    configure_logs: bool = True,
    model_adapter: ModelAdapter | None = None,
    ocr_engine: OcrEngine | None = None,
) -> FastAPI:
    """Build the app. `model_adapter` and `ocr_engine` (tests) override the defaults."""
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
    pipeline = PipelineHandler(container, lambda: gateway, ocr_engine=ocr_engine)
    job_handler = handler or pipeline

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not inspect(engine).has_table("processing_jobs"):
            raise DatabaseNotMigratedError("Database is not migrated; run `make migrate`")
        storage.ensure_dirs()
        if gateway is not None and isinstance(gateway.adapter, GeminiAdapter):
            await asyncio.to_thread(check_listed_versions, gateway, settings)
            container.model_status = model_versions.status_table(settings, gateway.blocked)
        with container.session() as session:
            # This app's calls made before the shared ledger existed (ADR 0041), once.
            since = utcnow() - usage_ledger.IMPORT_WINDOW
            usage_ledger.import_model_calls(
                container.ledger,
                list(session.scalars(select(ModelCall).where(ModelCall.created_at >= since))),
                since,
            )
            reset = queue.reset_stale_running(session)
            requeued: list[str] = []
            if gateway is not None:
                requeued += queue.requeue_paused(session, MODEL_UNCONFIGURED)
                # A person updated the verified version (CLAUDE.md "Model IDs"): retry,
                # unless the listed-version check still blocks a model.
                if not gateway.blocked:
                    requeued += queue.requeue_paused(session, "model_version_changed")
                    requeued += queue.requeue_paused(session, "model_version_unverified")
                if (
                    tokens_used_this_month(container.ledger, utcnow())
                    < settings.model_monthly_token_budget
                ):
                    requeued += queue.requeue_paused(session, "budget_exhausted")
            if pipeline.ocr.available():
                requeued += queue.requeue_paused(session, OCR_UNAVAILABLE)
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
