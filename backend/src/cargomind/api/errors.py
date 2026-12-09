"""One error shape for every error response (spec AC-67).

Shape: {"error": {"code": str, "message": str, "request_id": str | null}}
Validation messages list field locations and reasons only, never input values.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from cargomind.logging_config import log_event
from cargomind.services.errors import AppError
from cargomind.services.resource_errors import (
    DATABASE_BUSY_RETRY_SECONDS,
    is_database_busy,
    is_storage_full,
)

logger = logging.getLogger(__name__)

_HTTP_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    406: "not_acceptable",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
}


def request_id_of(scope_or_request: Any) -> str | None:
    state = getattr(scope_or_request, "state", None)
    if state is not None:
        return getattr(state, "request_id", None)
    if isinstance(scope_or_request, dict):
        st = scope_or_request.get("state") or {}
        value = st.get("request_id") if isinstance(st, dict) else None
        return value if isinstance(value, str) else None
    return None


def error_body(code: str, message: str, request_id: str | None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "request_id": request_id}}


def error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str | None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        error_body(code, message, request_id), status_code=status_code, headers=headers
    )


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors()[:10]:
        loc = ".".join(str(p) for p in err.get("loc", ()))
        parts.append(f"{loc}: {err.get('msg', 'invalid')}")
    return "Invalid request: " + "; ".join(parts) if parts else "Invalid request"


def resource_error(exc: BaseException) -> tuple[int, str, str, dict[str, str] | None] | None:
    """A locked database (503 with Retry-After) or a full disk (507): resource conditions,
    not bugs (docs/failure-modes.md). None for anything else."""
    if is_database_busy(exc):
        log_event(logger, "database_busy", logging.WARNING)
        return (
            503,
            "database_busy",
            "The database is busy; try again shortly",
            {"Retry-After": str(DATABASE_BUSY_RETRY_SECONDS)},
        )
    if is_storage_full(exc):
        log_event(logger, "storage_full", logging.ERROR)
        return 507, "insufficient_storage", "The disk is full; nothing was stored", None
    return None


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, request_id_of(request))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else code.replace("_", " ")
        headers = dict(exc.headers) if exc.headers else None
        return error_response(exc.status_code, code, message, request_id_of(request), headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            422, "validation_error", _validation_message(exc), request_id_of(request)
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        resource = resource_error(exc)
        if resource is not None:
            status, code, message, headers = resource
            return error_response(status, code, message, request_id_of(request), headers)
        log_event(
            logger,
            "unhandled_error",
            logging.ERROR,
            error_type=type(exc).__name__,
            path=request.url.path,
        )
        return error_response(
            500, "internal_error", "Internal server error", request_id_of(request)
        )
