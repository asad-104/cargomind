"""Per-model RPM, input-token TPM and RPD from `model_calls` rows (ADR 0026, AC-76).

- Daily windows follow the Pacific-time day: Google's docs say daily quotas "reset at
  midnight Pacific time" (accessed 2026-11-16).
- Every request that reached the provider counts (including 429s and failures);
  cache hits do not.
- TPM counts input tokens only, as the docs label it "Tokens per minute (input)".
  Before a call, its estimated input tokens are reserved; after the call the recorded
  provider-reported count replaces the estimate (single worker, one call at a time).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from cargomind.config import Settings
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall

PACIFIC = ZoneInfo("America/Los_Angeles")
WINDOW = timedelta(seconds=60)


def day_start(now: datetime) -> datetime:
    local = now.astimezone(PACIFIC)
    return datetime.combine(local.date(), time(0), tzinfo=PACIFIC).astimezone(UTC)


def next_reset(now: datetime) -> datetime:
    local = now.astimezone(PACIFIC)
    tomorrow = local.date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(0), tzinfo=PACIFIC).astimezone(UTC)


@dataclass(frozen=True)
class ModelLimits:
    rpm: int
    tpm: int
    rpd: int


@dataclass(frozen=True)
class ModelUsage:
    requests_minute: int
    input_tokens_minute: int
    requests_today: int
    input_tokens_today: int
    output_tokens_today: int
    thought_tokens_today: int
    cache_hits_today: int
    oldest_in_window: datetime | None


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    wait_seconds: float = 0.0
    daily_exhausted: bool = False
    reset_at: datetime | None = None
    reason: str | None = None


def role_of(settings: Settings, model_id: str) -> str:
    if model_id and model_id == settings.gemini_fallback_model:
        return "fallback"
    if model_id and model_id == settings.gemini_second_arm_model:
        return "second_arm"
    return "primary"


def limits_for(settings: Settings, model_id: str) -> ModelLimits:
    role = role_of(settings, model_id)
    return ModelLimits(
        getattr(settings, f"gemini_{role}_rpm"),
        getattr(settings, f"gemini_{role}_tpm"),
        getattr(settings, f"gemini_{role}_rpd"),
    )


def usage_for(session: Session, model_id: str, now: datetime) -> ModelUsage:
    start = day_start(now)
    window_start = now - WINDOW
    sent = (ModelCall.model == model_id) & (ModelCall.status != ModelCallStatus.cache_hit)
    today = session.execute(
        select(
            func.count(ModelCall.id),
            func.coalesce(func.sum(ModelCall.input_tokens), 0),
            func.coalesce(func.sum(ModelCall.output_tokens), 0),
            func.coalesce(func.sum(ModelCall.thought_tokens), 0),
        ).where(sent, ModelCall.created_at >= start)
    ).one()
    minute = session.execute(
        select(
            func.count(ModelCall.id),
            func.coalesce(func.sum(ModelCall.input_tokens), 0),
            func.min(ModelCall.created_at),
        ).where(sent, ModelCall.created_at > window_start)
    ).one()
    hits = (
        session.scalar(
            select(func.count(ModelCall.id)).where(
                ModelCall.model == model_id,
                ModelCall.status == ModelCallStatus.cache_hit,
                ModelCall.created_at >= start,
            )
        )
        or 0
    )
    return ModelUsage(
        requests_minute=int(minute[0] or 0),
        input_tokens_minute=int(minute[1] or 0),
        requests_today=int(today[0] or 0),
        input_tokens_today=int(today[1] or 0),
        output_tokens_today=int(today[2] or 0),
        thought_tokens_today=int(today[3] or 0),
        cache_hits_today=int(hits),
        oldest_in_window=minute[2],
    )


def decide(
    usage: ModelUsage, limits: ModelLimits, estimated_input_tokens: int, now: datetime
) -> QuotaDecision:
    if usage.requests_today >= limits.rpd:
        return QuotaDecision(
            False,
            daily_exhausted=True,
            reset_at=next_reset(now),
            reason=f"{usage.requests_today}/{limits.rpd} requests today",
        )
    if estimated_input_tokens > limits.tpm:
        return QuotaDecision(False, reason="request alone exceeds the model's input TPM")
    over_rpm = usage.requests_minute >= limits.rpm
    over_tpm = usage.input_tokens_minute + estimated_input_tokens > limits.tpm
    if over_rpm or over_tpm:
        oldest = usage.oldest_in_window or now
        wait = max((oldest + WINDOW - now).total_seconds(), 0.05)
        return QuotaDecision(
            False, wait_seconds=wait, reason="RPM limit" if over_rpm else "input TPM limit"
        )
    return QuotaDecision(True)


def check(
    session: Session, settings: Settings, model_id: str, estimated_input_tokens: int, now: datetime
) -> QuotaDecision:
    return decide(
        usage_for(session, model_id, now),
        limits_for(settings, model_id),
        estimated_input_tokens,
        now,
    )
