"""Every model call goes through the gateway (ADR 0006, 0014, 0024, 0026; AC-14 to AC-16,
AC-70, AC-76 to AC-82).

Per model attempt:
1. response cache (a hit sends nothing and uses no quota; recorded as `cache_hit`)
2. monthly token budget (overall guard)
3. per-model RPM / input TPM / RPD from the shared usage ledger (ADR 0041): one request is
   reserved atomically across the app and every evaluation run (wait, or daily exhausted)
4. pacing limiter → adapter → one ModelCall row (provider-reported usage, thought
   tokens, latency, finish reason, status, error code; never prompt or response text),
   and the ledger row completed with the same usage and outcome
5. returned model version checked against the verified version

Outcomes:
- 429 per-minute: backoff with full jitter, honouring Retry-After/RetryInfo; then pause
  `rate_limited` with a resume time.
- Daily quota: the app falls back to the fallback model if configured; otherwise (and
  always in evaluation mode) pause `daily_quota_exhausted` until midnight Pacific.
- Monthly budget: pause `budget_exhausted` until next month (UTC).
- Auth / free-tier verification / billing: pause with a visible reason, no resume time.
- 5xx and timeouts: exponential backoff up to the cap, then the job pauses with
  `model_unavailable` (B2, dev pass 1): a request that returned no output is never a
  failed extraction attempt and never fails a document. The pause ends when the circuit
  breaker clears, or after `model_unavailable_retry_seconds` if it is closed.
- Safety block or 400 invalid request: `NonRetryable` (the page fails with the reason).
- Model version differs from the verified version: pause `model_version_changed`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from cargomind.adapters.model.base import (
    AuthError,
    BadRequestError,
    BillingRequiredError,
    ChatRequest,
    ChatResult,
    DailyQuotaExceededError,
    ModelAdapter,
    ModelError,
    OcrResult,
    ProviderTimeoutError,
    QuotaExceededError,
    RateLimitedError,
    SafetyBlockedError,
    ServerError,
    VerificationRequiredError,
)
from cargomind.config import Settings
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall, ResponseCache
from cargomind.logging_config import log_event
from cargomind.services import quota, usage_ledger
from cargomind.services.circuit_breaker import CircuitBreaker
from cargomind.services.ratelimit import RateLimiter
from cargomind.services.usage_ledger import UsageLedger

logger = logging.getLogger(__name__)

Mode = Literal["app", "evaluation"]
#: Pause reason while a model's circuit breaker is open (repeated provider 5xx).
MODEL_UNAVAILABLE = "model_unavailable"


class PauseJob(Exception):  # noqa: N818 - control-flow signal, not an error
    def __init__(self, reason: str, resume_at: datetime | None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.resume_at = resume_at


class AttemptFailed(Exception):  # noqa: N818 - control-flow signal
    def __init__(self, error_code: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code


class NonRetryable(Exception):  # noqa: N818 - control-flow signal: fail the page now
    def __init__(self, error_code: str, detail: str) -> None:
        super().__init__(error_code)
        self.error_code = error_code
        self.detail = detail


class _DailyExhausted(Exception):  # noqa: N818 - internal
    def __init__(self, reset_at: datetime) -> None:
        super().__init__("daily quota exhausted")
        self.reset_at = reset_at


@dataclass(frozen=True)
class CallContext:
    job_id: str | None
    document_id: str | None
    page: int | None
    prompt_version: str
    schema_version: str | None = None
    #: With a document hash the response cache is used (AC-79).
    document_sha256: str | None = None
    attempt: int = 1
    mode: Mode = "app"
    #: Fixed model for an evaluation arm; never combined with fallback.
    model_id: str | None = None
    #: False: skip the cache lookup (a fresh call replaces the cached entry).
    use_cache: bool = True


def next_month_start(now: datetime) -> datetime:
    start = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        return start.replace(year=start.year + 1, month=1)
    return start.replace(month=start.month + 1)


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def tokens_used_this_month(ledger: UsageLedger, now: datetime) -> int:
    """Tokens of every source this month (ADR 0041: the budget covers app and evaluation)."""
    return ledger.tokens_between(month_start(now), next_month_start(now))


IMAGE_TILE_TOKENS = 258
#: Calibrated on dev pass 1 (2026-11-18; 223 text requests rebuilt offline and compared with
#: provider-reported input tokens): actual / (chars/4 x 1.2) had median 1.18 and maximum
#: 1.57 (page text 1.52, whole-document text 1.57, checker 1.29). 2.0 = 1.2 x 1.57 plus
#: about 6% margin, so no observed text request is underestimated. Images are estimated
#: separately by the tile rule, which overestimated by about 40% (ratio 0.71).
TEXT_MARGIN = 2.0
SMALL_IMAGE_MAX_SIDE = 384
TILE_SIDE = 768
#: Used only when an image's pixel size is unknown (conservative: 12 tiles).
UNKNOWN_IMAGE_TOKENS = 12 * IMAGE_TILE_TOKENS


def estimate_image_tokens(width: int | None, height: int | None) -> int:
    """Input tokens reserved for one image, from Google's documented rule (accessed 2026-11-16):
    258 tokens if both sides are <= 384 px; otherwise 258 per tile. The docs describe tiles
    of 768x768 px and give a crop-unit formula (crop = min(w, h) / 1.5; 960x540 → 6 tiles).
    For large pages these differ, so the reservation takes the larger of the two counts.
    Recorded usage always comes from the provider."""
    if not width or not height:
        return UNKNOWN_IMAGE_TOKENS
    if width <= SMALL_IMAGE_MAX_SIDE and height <= SMALL_IMAGE_MAX_SIDE:
        return IMAGE_TILE_TOKENS
    crop = max(int(min(width, height) / 1.5), 1)
    crop_tiles = math.ceil(width / crop) * math.ceil(height / crop)
    grid_tiles = math.ceil(width / TILE_SIDE) * math.ceil(height / TILE_SIDE)
    return IMAGE_TILE_TOKENS * max(crop_tiles, grid_tiles)


def estimate_input_tokens(request: ChatRequest) -> int:
    """Conservative pre-call estimate used only for budget and TPM reservation: 4 characters
    per token for text times TEXT_MARGIN (calibrated, see above), and the tile rule per
    image. Recorded usage always comes from the provider."""
    chars = sum(len(m.get("content", "")) for m in request.messages)
    text = math.ceil(chars / 4 * TEXT_MARGIN) + 1
    return text + sum(estimate_image_tokens(i.width, i.height) for i in request.images)


def generation_config(temperature: float, max_output_tokens: int, thinking: str) -> dict[str, Any]:
    """The generation settings that shape a response; part of the cache key (a1, dev pass 2)
    so a response is never replayed after the output limit, temperature or thinking change."""
    return {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
        "thinking": thinking,
    }


def cache_key(
    provider: str,
    model: str,
    verified_version: str,
    ctx: CallContext,
    generation: dict[str, Any],
) -> str:
    parts = {
        "generation": generation,
        "document_sha256": ctx.document_sha256,
        "page": ctx.page,
        "provider": provider,
        "model": model,
        "model_version": verified_version,
        "prompt_version": ctx.prompt_version,
        "schema_version": ctx.schema_version,
        "attempt": ctx.attempt,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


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
        breaker: CircuitBreaker | None = None,
        ledger: UsageLedger | None = None,
        source: str = usage_ledger.APP,
    ) -> None:
        self.adapter = adapter
        self.settings = settings
        #: Shared with every other gateway and evaluation run on this machine (ADR 0041).
        self.ledger = ledger or UsageLedger(settings.ledger_path)
        #: `app`, or `evaluation:<run id>`.
        self.source = source
        self._session_factory = session_factory
        self._limiter = limiter or RateLimiter(settings.model_rate_limit_rps, monotonic, sleep)
        self._now = now
        self._monotonic = monotonic
        self._sleep = sleep
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not security
        #: model ID → pause reason, set by the listed-version check (ADR 0028).
        self.blocked: dict[str, str] = {}
        #: Per-model circuit breaker on 5xx; may be shared by several gateways.
        self.breaker = breaker or CircuitBreaker(
            settings.model_breaker_window,
            settings.model_breaker_threshold,
            settings.model_breaker_cooldown_seconds,
            now,
        )

    # --- model selection ---

    @property
    def primary_model(self) -> str:
        return self.settings.gemini_primary_model or self.adapter.model_id

    def candidates(self, ctx: CallContext) -> list[str]:
        if ctx.mode == "evaluation":
            return [ctx.model_id or self.primary_model]  # never falls back
        if ctx.model_id:
            return [ctx.model_id]
        primary = self.primary_model
        fallback = self.settings.gemini_fallback_model
        # ADR 0028: the fallback is used only once its verified and listed versions are set.
        enabled = bool(
            fallback
            and self.settings.gemini_fallback_verified_version
            and self.settings.gemini_fallback_listed_version
        )
        return [primary] + ([fallback] if enabled and fallback != primary else [])

    def response_key(
        self, model: str, ctx: CallContext, temperature: float, max_output_tokens: int
    ) -> str:
        """Response-cache key for a call to `model` with these generation settings."""
        generation = generation_config(
            temperature, max_output_tokens, self.settings.thinking_for(model)
        )
        return cache_key(
            self.adapter.provider, model, self.verified_version(model), ctx, generation
        )

    def verified_version(self, model: str) -> str:
        role = quota.role_of(self.settings, model)
        if role == "primary" and model != self.primary_model:
            return ""
        return str(getattr(self.settings, f"gemini_{role}_verified_version"))

    # --- public API ---

    def chat(self, request: ChatRequest, ctx: CallContext) -> ChatResult:
        reset_at: datetime | None = None
        for model in self.candidates(ctx):
            try:
                return self._chat_model(request, ctx, model)
            except _DailyExhausted as exhausted:
                reset_at = exhausted.reset_at
                log_event(
                    logger,
                    "model_daily_quota_exhausted",
                    logging.WARNING,
                    model=model,
                    mode=ctx.mode,
                )
        raise PauseJob("daily_quota_exhausted", reset_at)

    def ocr(
        self, content: bytes, media_type: str, pages: list[int] | None, ctx: CallContext
    ) -> OcrResult:
        """Dormant Mistral OCR path only (Gemini has no OCR endpoint)."""
        return self.adapter.ocr(content, media_type, pages)

    # --- internals ---

    def _cached(self, key: str, model: str, ctx: CallContext) -> ChatResult | None:
        with self._session_factory() as session:
            row = session.scalar(select(ResponseCache).where(ResponseCache.cache_key == key))
            if row is None:
                return None
            result = ChatResult(
                row.content,
                row.input_tokens,
                row.output_tokens,
                row.api_model_version,
                row.finish_reason,
                row.thought_tokens,
                model,
                cache_hit=True,
            )
        call_id = self._record(
            ctx, model, ModelCallStatus.cache_hit, 0, None, None, row.api_model_version
        )
        self.ledger.record(
            source=self.source,
            provider=self.adapter.provider,
            model=model,
            status=usage_ledger.CACHE_HIT,
            now=self._now(),
            ref=usage_ledger.model_call_ref(call_id),
        )
        return replace(result, model_call_id=call_id)

    def _store(
        self, key: str, model: str, verified: str, ctx: CallContext, result: ChatResult
    ) -> None:
        with self._session_factory() as session:
            session.execute(delete(ResponseCache).where(ResponseCache.cache_key == key))
            session.add(
                ResponseCache(
                    cache_key=key,
                    document_sha256=ctx.document_sha256 or "",
                    page=ctx.page,
                    provider=self.adapter.provider,
                    model=model,
                    model_version=verified,
                    prompt_version=ctx.prompt_version,
                    schema_version=ctx.schema_version or "",
                    attempt=ctx.attempt,
                    content=result.content,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    thought_tokens=result.thought_tokens,
                    finish_reason=result.finish_reason,
                    api_model_version=result.provider_model,
                    created_at=self._now(),
                )
            )
            session.commit()

    def _record(
        self,
        ctx: CallContext,
        model: str,
        status: ModelCallStatus,
        latency_ms: int,
        error_code: str | None,
        result: ChatResult | None,
        returned_version: str | None = None,
        http_status: int | None = None,
        reservation: int | None = None,
    ) -> str:
        """One ModelCall row; with a ledger reservation, also completes that ledger row with
        the same outcome and usage, linked by the call's ID."""
        version = returned_version or (result.provider_model if result else None) or "unknown"
        with self._session_factory() as session:
            row = ModelCall(
                job_id=ctx.job_id,
                document_id=ctx.document_id,
                page=ctx.page,
                provider=self.adapter.provider,
                model=model,
                model_version=version[:100],
                prompt_version=ctx.prompt_version,
                schema_version=ctx.schema_version,
                input_tokens=result.input_tokens if result else None,
                output_tokens=result.output_tokens if result else None,
                thought_tokens=result.thought_tokens if result else None,
                finish_reason=(result.finish_reason or None) if result else None,
                latency_ms=max(latency_ms, 0),
                status=status,
                error_code=error_code,
                attempt=ctx.attempt,  # every call, incl. whole-document and checker (B6)
                http_status=http_status,
                created_at=self._now(),
            )
            session.add(row)
            session.commit()
            call_id = row.id
        if reservation is not None:
            self.ledger.complete(
                reservation,
                status=status.value,
                now=self._now(),
                ref=usage_ledger.model_call_ref(call_id),
                input_tokens=result.input_tokens if result else None,
                output_tokens=result.output_tokens if result else None,
                thought_tokens=result.thought_tokens if result else None,
                http_status=http_status,
            )
        return call_id

    def _check_budget(self, projected: int) -> None:
        now = self._now()
        used = tokens_used_this_month(self.ledger, now)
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

    def _reserve(self, model: str, estimate: int) -> int:
        """Wait until the shared ledger allows one more request, and reserve it."""
        limits = quota.limits_for(self.settings, model)
        for _ in range(100):
            now = self._now()
            decision = self.ledger.reserve(
                source=self.source,
                provider=self.adapter.provider,
                model=model,
                estimated_input_tokens=estimate,
                limits=limits,
                now=now,
            )
            if isinstance(decision, usage_ledger.Reservation):
                return decision.id
            if decision.daily_exhausted:
                raise _DailyExhausted(decision.reset_at or quota.next_reset(now))
            if decision.wait_seconds <= 0:
                raise NonRetryable("request_too_large", decision.reason or "quota")
            self._sleep(decision.wait_seconds)
        raise PauseJob("rate_limited", self._now() + timedelta(seconds=60))

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        cap = self.settings.model_backoff_cap_seconds
        exp = min(cap, self.settings.model_backoff_base_seconds * (2**attempt))
        jittered = self._rng.uniform(0, exp)  # full jitter
        return min(max(retry_after, jittered), cap) if retry_after is not None else jittered

    def _chat_model(self, request: ChatRequest, ctx: CallContext, model: str) -> ChatResult:
        if model in self.blocked:  # never switch models silently: pause instead
            raise PauseJob(self.blocked[model], None)
        verified = self.verified_version(model)
        key = None
        if ctx.document_sha256:
            key = self.response_key(model, ctx, request.temperature, request.max_output_tokens)
            hit = self._cached(key, model, ctx) if ctx.use_cache else None
            if hit is not None:
                return hit
        request = replace(request, model_id=model)
        estimate = estimate_input_tokens(request)
        rate_retries = transient_retries = 0
        while True:
            self._check_budget(estimate + request.max_output_tokens)
            paused_until = self.breaker.check(model)
            if paused_until is not None:
                raise PauseJob(MODEL_UNAVAILABLE, paused_until)
            reservation = self._reserve(model, estimate)
            self._limiter.acquire()
            started = self._monotonic()
            try:
                result = self.adapter.chat_json(request)
            except ModelError as exc:
                latency = int((self._monotonic() - started) * 1000)
                opened = self.breaker.record(
                    model, exc.http_status is not None and exc.http_status >= 500
                )
                status = (
                    ModelCallStatus.rate_limited
                    if isinstance(exc, RateLimitedError | DailyQuotaExceededError)
                    else ModelCallStatus.timeout
                    if isinstance(exc, ProviderTimeoutError)
                    else ModelCallStatus.failed
                )
                self._record(
                    ctx,
                    model,
                    status,
                    latency,
                    exc.code,
                    None,
                    None,
                    exc.http_status,
                    reservation=reservation,
                )
                if isinstance(exc, DailyQuotaExceededError):
                    raise _DailyExhausted(quota.next_reset(self._now())) from exc
                if isinstance(exc, RateLimitedError):
                    if rate_retries >= self.settings.model_max_rate_limit_retries:
                        wait = exc.retry_after or self._backoff(rate_retries, None)
                        raise PauseJob(
                            "rate_limited", self._now() + timedelta(seconds=wait)
                        ) from exc
                    delay = self._backoff(rate_retries, exc.retry_after)
                    rate_retries += 1
                    log_event(
                        logger,
                        "model_rate_limited",
                        logging.WARNING,
                        retry=rate_retries,
                        delay_s=round(delay, 3),
                    )
                    self._sleep(delay)
                    continue
                if isinstance(exc, QuotaExceededError):
                    resume = (
                        self._now() + timedelta(seconds=exc.retry_after)
                        if exc.retry_after
                        else next_month_start(self._now())
                    )
                    raise PauseJob("provider_quota", resume) from exc
                if isinstance(exc, VerificationRequiredError):
                    raise PauseJob("free_tier_verification_required", None) from exc
                if isinstance(exc, BillingRequiredError):
                    raise PauseJob("billing_required", None) from exc
                if isinstance(exc, AuthError):
                    raise PauseJob("provider_auth", None) from exc
                if isinstance(exc, SafetyBlockedError | BadRequestError):
                    raise NonRetryable(exc.code, str(exc)[:200]) from exc
                if opened is not None:
                    log_event(logger, "model_circuit_open", logging.WARNING, model=model)
                    raise PauseJob(MODEL_UNAVAILABLE, opened) from exc
                if isinstance(exc, ServerError | ProviderTimeoutError):
                    if transient_retries < self.settings.model_max_rate_limit_retries:
                        self._sleep(self._backoff(transient_retries, exc.retry_after))
                        transient_retries += 1
                        continue
                    resume = self.breaker.check(model) or self._now() + timedelta(
                        seconds=self.settings.model_unavailable_retry_seconds
                    )
                    raise PauseJob(MODEL_UNAVAILABLE, resume) from exc
                raise AttemptFailed(exc.code) from exc
            except BaseException as exc:
                # Not a provider answer. A request refused before sending (an evaluation
                # cap) does not count; anything else may have reached the provider.
                if getattr(exc, "request_sent", True):
                    self.ledger.complete(
                        reservation, status=ModelCallStatus.failed.value, now=self._now()
                    )
                else:
                    self.ledger.cancel(reservation)
                raise
            latency = int((self._monotonic() - started) * 1000)
            self.breaker.record(model, False)
            returned = result.provider_model
            if verified and returned != verified:
                self._record(
                    ctx,
                    model,
                    ModelCallStatus.succeeded,
                    latency,
                    "model_version_changed",
                    result,
                    http_status=200,
                    reservation=reservation,
                )
                log_event(logger, "model_version_changed", logging.ERROR, model=model)
                raise PauseJob("model_version_changed", None)
            call_id = self._record(
                ctx,
                model,
                ModelCallStatus.succeeded,
                latency,
                None,
                result,
                http_status=200,
                reservation=reservation,
            )
            result = replace(result, model_id=model, model_call_id=call_id)
            if key is not None:
                self._store(key, model, verified, ctx, result)
            return result
