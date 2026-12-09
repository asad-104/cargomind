"""ASGI middleware: request IDs + access log, CORS with JSON errors, and our own rate limiter."""

from __future__ import annotations

import json
import logging
import math
import re
import time
import uuid
from collections import deque
from collections.abc import Callable
from typing import Any

from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from cargomind.api.errors import error_body, resource_error
from cargomind.logging_config import log_event, request_id_var

logger = logging.getLogger("cargomind.access")

_INBOUND_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
UPLOAD_PATH = re.compile(r"^/api/v1/shipments/[^/]+/documents/?$")


class RequestIdMiddleware:
    """Assigns a request ID (state, context var, X-Request-ID) and logs one access line."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        inbound = None
        for name, value in scope.get("headers", []):
            if name == b"x-request-id":
                candidate = value.decode("latin-1")
                inbound = candidate if _INBOUND_ID.fullmatch(candidate) else None
        request_id = inbound or uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                status_holder["started"] = 1
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            # Render unhandled errors here so they carry X-Request-ID and the error shape.
            # Errors raised after the route returns (e.g. the session commit in a dependency's
            # teardown) arrive here rather than at the app's exception handlers.
            resource = resource_error(exc)
            if resource is None:
                log_event(
                    logger,
                    "unhandled_error",
                    logging.ERROR,
                    error_type=type(exc).__name__,
                    path=scope.get("path"),
                )
            if status_holder.get("started"):
                raise
            status, code, message, extra = resource or (
                500,
                "internal_error",
                "Internal server error",
                None,
            )
            body = json.dumps(error_body(code, message, request_id)).encode()
            headers = [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ]
            headers += [(k.lower().encode(), v.encode()) for k, v in (extra or {}).items()]
            await send_wrapper(
                {"type": "http.response.start", "status": status, "headers": headers}
            )
            await send_wrapper({"type": "http.response.body", "body": body})
        finally:
            log_event(
                logger,
                "http_request",
                method=scope.get("method"),
                path=scope.get("path"),
                status=status_holder["status"],
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
            )
            request_id_var.reset(token)


class JsonCORSMiddleware(CORSMiddleware):
    """Starlette CORS with explicit origins; rejected preflights use the error shape (AC-67)."""

    def preflight_response(self, request_headers: Headers) -> Response:
        response = super().preflight_response(request_headers)
        if response.status_code < 400:
            return response
        message = bytes(response.body).decode("utf-8", "replace") or "CORS request rejected"
        headers = {k: v for k, v in response.headers.items() if k.lower() == "vary"}
        return JSONResponse(
            error_body("cors_rejected", message, request_id_var.get()),
            status_code=response.status_code,
            headers=headers,
        )


class SlidingWindowLimiter:
    """In-memory sliding-window limiter keyed by (bucket, client)."""

    def __init__(self, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.window = window_seconds
        self.clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def check(self, bucket: str, client: str, limit: int) -> float | None:
        """Record a hit; return None if allowed, else seconds until a slot frees."""
        now = self.clock()
        key = (bucket, client)
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= limit:
            return max(hits[0] + self.window - now, 0.0)
        hits.append(now)
        if len(self._hits) > 10_000:
            self._prune(now)
        return None

    def _prune(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
            del self._hits[key]


class RateLimitMiddleware:
    """Per-client limits on /api/: a general limit and a separate upload limit (AC-66)."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        general_per_min: int,
        upload_per_min: int,
        limiter: SlidingWindowLimiter | None = None,
    ) -> None:
        self.app = app
        self.general = general_per_min
        self.upload = upload_per_min
        self.limiter = limiter or SlidingWindowLimiter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not str(scope.get("path", "")).startswith("/api/"):
            await self.app(scope, receive, send)
            return
        client = (scope.get("client") or ("unknown", 0))[0]
        path = str(scope.get("path", ""))
        retry = self.limiter.check("general", client, self.general)
        if retry is None and scope.get("method") == "POST" and UPLOAD_PATH.match(path):
            retry = self.limiter.check("upload", client, self.upload)
        if retry is None:
            await self.app(scope, receive, send)
            return
        state: dict[str, Any] = scope.get("state") or {}
        body = json.dumps(
            error_body("rate_limited", "Too many requests; retry later", state.get("request_id"))
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"retry-after", str(max(1, math.ceil(retry))).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
