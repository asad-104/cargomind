"""Every model call goes through the gateway (ADR 0006, 0014, 0024; AC-14 to AC-16, AC-70).

Per attempt: monthly-budget check → rate limiter → adapter → one ModelCall row
(provider-reported usage, latency, status, error code; never prompt text,
response text or document content).

- HTTP 429: exponential backoff with full jitter, honouring Retry-After; after the
  last retry the job pauses with `rate_limited` and a resume time.
- Provider quota: pause `provider_quota` (resume at Retry-After or next month).
- Monthly budget would be exceeded: pause `budget_exhausted` until next month (UTC).
- Auth errors: pause `provider_auth` (no automatic resume).
- Timeouts, server errors, bad requests, invalid responses: `AttemptFailed`; the
  caller counts it against the page budget.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from cargomind.adapters.model.base import (
    AuthError,
    ChatRequest,
    ChatResult,
    ModelAdapter,
    ModelError,
    OcrResult,
    ProviderTimeoutError,
    QuotaExceededError,
    RateLimitedError,
)
from cargomind.config import Settings
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall
from cargomind.logging_config import log_event
from cargomind.services.ratelimit import RateLimiter

logger = logging.getLogger(__name__)


class PauseJob(Exception):  # noqa: N818 - control-flow signal, not an error
    def __init__(self, reason: str, resume_at: datetime | None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.resume_at = resume_at


class AttemptFailed(Exception):  # noqa: N818 - control-flow signal
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


@dataclass(frozen=True)
class CallContext:
    job_id: str | None
    document_id: str | None
    page: int | None
    prompt_version: str


def next_month_start(now: datetime) -> datetime:
    start = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        return start.replace(year=start.year + 1, month=1)
    return start.replace(month=start.month + 1)


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def tokens_used_this_month(session: Session, now: datetime) -> int:
    used = session.scalar(
        select(
            func.coalesce(func.sum(ModelCall.input_tokens), 0)
            + func.coalesce(func.sum(ModelCall.output_tokens), 0)
        ).where(ModelCall.created_at >= month_start(now))
    )
    return int(used or 0)


def estimate_input_tokens(messages: list[dict[str, str]]) -> int:
    """Rough pre-call estimate (≈4 characters per token) used only for the budget check.

    Recorded usage always comes from the provider's response, never from this estimate.
    """
    return sum(len(m.get("content", "")) for m in messages) // 4 + 1


class ModelGateway:
    def __init__(
        self,
        adapter: ModelAdapter,
        settings: Settings,
        session_factory: sessionmaker[Session],
        *,
        limiter: RateLimiter | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self.adapter = adapter
        self.settings = settings
        self._session_factory = session_factory
        self._limiter = limiter or RateLimiter(settings.model_rate_limit_rps, monotonic, sleep)
        self._now = now
        self._monotonic = monotonic
        self._sleep = sleep
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not security

    # --- public API ---

    def chat(self, request: ChatRequest, ctx: CallContext) -> ChatResult:
        projected = estimate_input_tokens(request.messages) + request.max_output_tokens
        result = self._with_retries(
            lambda: self.adapter.chat_json(request), ctx, projected, self.adapter.model_id
        )
        assert isinstance(result, ChatResult)  # noqa: S101
        return result

    def ocr(
        self, content: bytes, media_type: str, pages: list[int] | None, ctx: CallContext
    ) -> OcrResult:
        model_id = self.adapter.ocr_model_id or "unconfigured"
        result = self._with_retries(
            lambda: self.adapter.ocr(content, media_type, pages), ctx, 0, model_id
        )
        assert isinstance(result, OcrResult)  # noqa: S101
        return result

    # --- internals ---

    def _check_budget(self, projected: int) -> None:
        now = self._now()
        with self._session_factory() as session:
            used = tokens_used_this_month(session, now)
        if used + projected > self.settings.model_monthly_token_budget:
            log_event(
                logger,
                "model_budget_exhausted",
                logging.WARNING,
                used=used,
                projected=projected,
                budget=self.settings.model_monthly_token_budget,
            )
            raise PauseJob("budget_exhausted", next_month_start(now))

    def _record(
        self,
        ctx: CallContext,
        model_id: str,
        status: ModelCallStatus,
        latency_ms: int,
        error_code: str | None,
        result: object | None,
    ) -> None:
        input_tokens = output_tokens = None
        if isinstance(result, ChatResult):
            input_tokens, output_tokens = result.input_tokens, result.output_tokens
        with self._session_factory() as session:
            session.add(
                ModelCall(
                    job_id=ctx.job_id,
                    document_id=ctx.document_id,
                    page=ctx.page,
                    provider=self.adapter.provider,
                    model=self.settings.model_name or model_id,
                    model_version=model_id,
                    prompt_version=ctx.prompt_version,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=max(latency_ms, 0),
                    status=status,
                    error_code=error_code,
                    created_at=self._now(),
                )
            )
            session.commit()

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        cap = self.settings.model_backoff_cap_seconds
        exp = min(cap, self.settings.model_backoff_base_seconds * (2**attempt))
        jittered = self._rng.uniform(0, exp)  # full jitter
        return min(max(retry_after, jittered), cap) if retry_after is not None else jittered

    def _with_retries(
        self, call: Callable[[], object], ctx: CallContext, projected: int, model_id: str
    ) -> object:
        retries = 0
        while True:
            self._check_budget(projected)
            self._limiter.acquire()
            started = self._monotonic()
            try:
                result = call()
            except RateLimitedError as exc:
                latency = int((self._monotonic() - started) * 1000)
                self._record(ctx, model_id, ModelCallStatus.rate_limited, latency, exc.code, None)
                if retries >= self.settings.model_max_rate_limit_retries:
                    wait = exc.retry_after or self._backoff(retries, None)
                    raise PauseJob("rate_limited", self._now() + timedelta(seconds=wait)) from exc
                delay = self._backoff(retries, exc.retry_after)
                retries += 1
                log_event(
                    logger,
                    "model_rate_limited",
                    logging.WARNING,
                    retry=retries,
                    delay_s=round(delay, 3),
                )
                self._sleep(delay)
                continue
            except QuotaExceededError as exc:
                latency = int((self._monotonic() - started) * 1000)
                self._record(ctx, model_id, ModelCallStatus.failed, latency, exc.code, None)
                resume = (
                    self._now() + timedelta(seconds=exc.retry_after)
                    if exc.retry_after
                    else next_month_start(self._now())
                )
                raise PauseJob("provider_quota", resume) from exc
            except AuthError as exc:
                latency = int((self._monotonic() - started) * 1000)
                self._record(ctx, model_id, ModelCallStatus.failed, latency, exc.code, None)
                raise PauseJob("provider_auth", None) from exc
            except ModelError as exc:
                latency = int((self._monotonic() - started) * 1000)
                status = (
                    ModelCallStatus.timeout
                    if isinstance(exc, ProviderTimeoutError)
                    else ModelCallStatus.failed
                )
                self._record(ctx, model_id, status, latency, exc.code, None)
                raise AttemptFailed(exc.code) from exc
            latency = int((self._monotonic() - started) * 1000)
            self._record(ctx, model_id, ModelCallStatus.succeeded, latency, None, result)
            return result
