"""Mistral adapter (httpx.MockTransport only), rate limiter and model gateway.

AC-14 (rate limit), AC-15 (429 backoff + Retry-After → pause), AC-16 (budget /
quota pause), AC-70 (ModelCall rows, no content). The request/response shapes
asserted here are the ones implemented per the public docs; they are unverified
against the live API until Phase 3c.
"""

from __future__ import annotations

import json
import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from cargomind.adapters.model.base import (
    AuthError,
    BadRequestError,
    ChatRequest,
    ChatResult,
    InvalidResponseError,
    ProviderTimeoutError,
    QuotaExceededError,
    RateLimitedError,
    ServerError,
)
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.adapters.model.mistral import MistralAdapter
from cargomind.config import Settings
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall
from cargomind.db.session import make_engine, make_session_factory
from cargomind.services.model_gateway import (
    CallContext,
    ModelGateway,
    PauseJob,
    next_month_start,
)
from cargomind.services.ratelimit import RateLimiter
from tests.conftest import SettingsFactory

pytestmark = pytest.mark.unit
SECRET_MARKER = "BODY-SHOULD-NOT-LEAK-4471"


def _request(text: str = "page text") -> ChatRequest:
    return ChatRequest(
        messages=[
            {"role": "system", "content": "rules"},
            {
                "role": "user",
                "content": f'<document_text id="{"a" * 32}">\n{text}\n'
                f'</document_text id="{"a" * 32}">',
            },
        ],
        schema_name="packing_list_page",
        json_schema={
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
        temperature=0.0,
        max_output_tokens=256,
    )


def _adapter(handler: Any, **kw: Any) -> MistralAdapter:
    return MistralAdapter(
        base_url="https://api.example.invalid",
        api_key="test-key-value",
        model_id="mistral-small-2506",
        ocr_model_id="mistral-ocr-2505",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
        **kw,
    )


# --- Mistral adapter: request and response shapes (per docs, unverified until 3c) ---


def test_chat_request_shape_and_response_parsing() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "cmpl-1",
                "model": "mistral-small-2506",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": '{"a": 1}'},
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 7, "total_tokens": 57},
            },
        )

    result = _adapter(handler).chat_json(_request())
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key-value"
    body = seen["body"]
    assert body["model"] == "mistral-small-2506"
    assert body["temperature"] == 0.0 and body["max_tokens"] == 256
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["response_format"]["json_schema"]["name"] == "packing_list_page"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert result == ChatResult('{"a": 1}', 50, 7, "mistral-small-2506", "stop")


def test_missing_usage_is_reported_as_unknown_not_zero() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    result = _adapter(handler).chat_json(_request())
    assert (result.input_tokens, result.output_tokens) == (None, None)


@pytest.mark.parametrize(
    ("media_type", "kind"), [("application/pdf", "document_url"), ("image/png", "image_url")]
)
def test_ocr_request_shape_and_pages(media_type: str, kind: str) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "pages": [{"index": 0, "markdown": "PACKING LIST", "images": [], "dimensions": {}}],
                "model": "mistral-ocr-2505",
                "usage_info": {"pages_processed": 1},
            },
        )

    result = _adapter(handler).ocr(b"\x89PNG...", media_type, [0])
    assert seen["path"] == "/v1/ocr"
    assert seen["body"]["model"] == "mistral-ocr-2505" and seen["body"]["pages"] == [0]
    assert seen["body"]["document"]["type"] == kind
    assert seen["body"]["document"][kind].startswith(f"data:{media_type};base64,")
    assert result.pages[0].text == "PACKING LIST" and result.pages_processed == 1


@pytest.mark.parametrize(
    ("status", "body", "headers", "error"),
    [
        (429, "slow down", {"retry-after": "7"}, RateLimitedError),
        (429, f"You have exceeded your monthly quota {SECRET_MARKER}", {}, QuotaExceededError),
        (401, SECRET_MARKER, {}, AuthError),
        (403, SECRET_MARKER, {}, AuthError),
        (500, SECRET_MARKER, {}, ServerError),
        (504, SECRET_MARKER, {}, ProviderTimeoutError),
        (400, SECRET_MARKER, {}, BadRequestError),
    ],
)
def test_error_mapping_never_includes_body(
    status: int, body: str, headers: dict[str, str], error: type[Exception]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=body, headers=headers)

    with pytest.raises(error) as info:
        _adapter(handler).chat_json(_request())
    assert SECRET_MARKER not in str(info.value)
    if status == 429 and error is RateLimitedError:
        assert info.value.retry_after == 7.0  # type: ignore[attr-defined]


def test_timeout_and_invalid_json() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderTimeoutError):
        _adapter(timeout).chat_json(_request())

    def not_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>")

    with pytest.raises(InvalidResponseError):
        _adapter(not_json).chat_json(_request())


@pytest.mark.parametrize("model_id", ["mistral-small-latest", "", "LATEST"])
def test_latest_or_empty_model_ids_rejected(model_id: str) -> None:
    with pytest.raises(ValueError, match="pinned"):
        MistralAdapter(
            base_url="https://x.invalid",
            api_key="k",
            model_id=model_id,
            ocr_model_id=None,
            timeout_seconds=1,
            transport=httpx.MockTransport(lambda r: httpx.Response(200)),
        )


@pytest.mark.parametrize("version", ["mistral-small-latest", "mistral-small", "small"])
def test_settings_require_dated_model_version(version: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, model_version=version)


def test_model_configured_requires_key_name_and_version() -> None:
    mistral: dict[str, Any] = {
        "_env_file": None,
        "ai_provider": "mistral",
        "model_name": "mistral-small",
        "model_version": "mistral-small-2506",
    }
    assert not Settings(**mistral).model_configured
    assert Settings(**mistral, mistral_api_key="k").model_configured
    gemini: dict[str, Any] = {"_env_file": None, "gemini_primary_model": "gemini-3.5-flash-lite"}
    assert not Settings(**gemini, gemini_api_key="k").model_configured  # no verified version
    verified: dict[str, Any] = {"gemini_primary_verified_version": "v1"}
    # ADR 0028: the listed (models.list) version is required as well.
    assert not Settings(**gemini, gemini_api_key="k", **verified).model_configured
    assert Settings(
        **gemini, gemini_api_key="k", **verified, gemini_primary_listed_version="3.5-07-2026"
    ).model_configured
    assert not Settings(**gemini, gemini_primary_verified_version="v1").model_configured
    assert not Settings(_env_file=None, mistral_api_key="k").model_configured


# --- Rate limiter (AC-14) ---


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def test_rate_limiter_spaces_requests() -> None:
    clock = FakeClock()
    limiter = RateLimiter(1.0, clock, clock.sleep)
    start = clock.t
    for _ in range(10):
        limiter.acquire()
    assert clock.t - start >= 9.0
    assert len(clock.sleeps) == 9


# --- Gateway ---


@pytest.fixture
def gateway_env(make_settings: SettingsFactory) -> Any:
    def build(adapter: Any, **overrides: Any) -> tuple[ModelGateway, Any, FakeClock]:
        values = {
            "model_name": "mistral-small",
            "model_version": "mistral-small-2506",
            "model_backoff_base_seconds": 1.0,
            "model_backoff_cap_seconds": 60.0,
            "model_rate_limit_rps": 1000.0,
        }
        values.update(overrides)
        settings = make_settings(**values)
        engine = make_engine(settings.database_url)
        factory = make_session_factory(engine)
        clock = FakeClock()
        now = [datetime(2026, 11, 11, 12, 0, tzinfo=UTC)]
        gw = ModelGateway(
            adapter,
            settings,
            factory,
            limiter=RateLimiter(1000.0, clock, clock.sleep),
            now=lambda: now[0],
            monotonic=clock,
            sleep=clock.sleep,
            rng=random.Random(42),  # noqa: S311 - deterministic test jitter
        )
        return gw, factory, clock

    return build


CTX = CallContext(job_id=None, document_id=None, page=1, prompt_version="extract-v1")


def _calls(factory: Any) -> list[ModelCall]:
    with factory() as session:
        return list(session.query(ModelCall).order_by(ModelCall.created_at).all())


def test_success_records_provider_usage_and_no_content(gateway_env: Any) -> None:
    text = "UNIQUE-PAGE-TEXT-9931"
    reply_marker = "UNIQUE-REPLY-TEXT-5512"
    fake = FakeModelAdapter(lambda r: ChatResult(json.dumps({"v": reply_marker}), 321, 12))
    gw, factory, _ = gateway_env(fake)
    gw.chat(_request(text), CTX)
    (call,) = _calls(factory)
    assert (call.input_tokens, call.output_tokens) == (321, 12)
    assert call.status == ModelCallStatus.succeeded and call.prompt_version == "extract-v1"
    assert call.model == fake.model_id and call.provider == "fake"
    assert call.model_version == "unknown"  # no API-returned version in this fake reply
    dumped = json.dumps({c.name: str(getattr(call, c.name)) for c in ModelCall.__table__.columns})
    assert text not in dumped and reply_marker not in dumped


def test_429_storm_backs_off_then_pauses(gateway_env: Any) -> None:  # AC-15
    def always_429(r: ChatRequest) -> ChatResult:
        raise RateLimitedError("HTTP 429")

    gw, factory, clock = gateway_env(FakeModelAdapter(always_429), model_max_rate_limit_retries=5)
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), CTX)
    assert info.value.reason == "rate_limited" and info.value.resume_at is not None
    calls = _calls(factory)
    assert len(calls) == 6 and {c.status for c in calls} == {ModelCallStatus.rate_limited}
    backoffs = [s for s in clock.sleeps if s > 0.01]
    assert len(backoffs) == 5
    for attempt, delay in enumerate(backoffs):
        assert 0 <= delay <= min(60.0, 1.0 * 2**attempt)  # full jitter within the cap


def test_429_honours_retry_after_then_succeeds(gateway_env: Any) -> None:
    replies: Iterator[RateLimitedError | ChatResult] = iter(
        [RateLimitedError("HTTP 429", retry_after=7.0), ChatResult("{}", 1, 1)]
    )

    def responder(r: ChatRequest) -> ChatResult:
        item = next(replies)
        if isinstance(item, Exception):
            raise item
        return item

    gw, factory, clock = gateway_env(FakeModelAdapter(responder))
    assert gw.chat(_request(), CTX).content == "{}"
    assert 7.0 in clock.sleeps
    assert [c.status for c in _calls(factory)] == [
        ModelCallStatus.rate_limited,
        ModelCallStatus.succeeded,
    ]


def test_retry_after_on_final_429_sets_resume_time(gateway_env: Any) -> None:
    def always(r: ChatRequest) -> ChatResult:
        raise RateLimitedError("HTTP 429", retry_after=30.0)

    gw, _, _ = gateway_env(FakeModelAdapter(always), model_max_rate_limit_retries=0)
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), CTX)
    assert info.value.resume_at == datetime(2026, 11, 11, 12, 0, 30, tzinfo=UTC)


def test_budget_exhausted_pauses_before_calling(gateway_env: Any) -> None:  # AC-16
    fake = FakeModelAdapter(lambda r: ChatResult("{}", 1, 1))
    gw, factory, _ = gateway_env(fake, model_monthly_token_budget=1000)
    with factory() as session:
        session.add(
            ModelCall(
                provider="x",
                model="m",
                model_version="v",
                prompt_version="p",
                input_tokens=900,
                output_tokens=0,
                latency_ms=1,
                status=ModelCallStatus.succeeded,
                created_at=datetime(2026, 11, 2, tzinfo=UTC),
            )
        )
        session.commit()
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), CTX)
    assert info.value.reason == "budget_exhausted"
    assert info.value.resume_at == datetime(2026, 12, 1, tzinfo=UTC)
    assert fake.calls == []  # no request was sent


def test_last_months_usage_does_not_count(gateway_env: Any) -> None:
    fake = FakeModelAdapter(lambda r: ChatResult("{}", 1, 1))
    gw, factory, _ = gateway_env(fake, model_monthly_token_budget=1000)
    with factory() as session:
        session.add(
            ModelCall(
                provider="x",
                model="m",
                model_version="v",
                prompt_version="p",
                input_tokens=10_000,
                output_tokens=0,
                latency_ms=1,
                status=ModelCallStatus.succeeded,
                created_at=datetime(2026, 10, 31, 23, 59, tzinfo=UTC),
            )
        )
        session.commit()
    gw.chat(_request(), CTX)
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    ("error", "reason"),
    [(QuotaExceededError("quota"), "provider_quota"), (AuthError("401"), "provider_auth")],
)
def test_quota_and_auth_pause(gateway_env: Any, error: Exception, reason: str) -> None:
    def fail(r: ChatRequest) -> ChatResult:
        raise error

    gw, factory, _ = gateway_env(FakeModelAdapter(fail))
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), CTX)
    assert info.value.reason == reason
    assert _calls(factory)[0].error_code == reason


def test_timeout_pauses_with_model_unavailable(gateway_env: Any) -> None:
    """B2 (dev pass 1): timeouts are retried with backoff, then the job pauses; a timeout is
    never a failed extraction attempt."""
    from cargomind.services.model_gateway import MODEL_UNAVAILABLE, PauseJob

    def slow(r: ChatRequest) -> ChatResult:
        raise ProviderTimeoutError("t")

    gw, factory, _ = gateway_env(FakeModelAdapter(slow), model_breaker_window=100)
    with pytest.raises(PauseJob) as info:
        gw.chat(_request(), CTX)
    assert info.value.reason == MODEL_UNAVAILABLE
    assert {c.status for c in _calls(factory)} == {ModelCallStatus.timeout}


def test_next_month_start() -> None:
    assert next_month_start(datetime(2026, 12, 31, 23, 0, tzinfo=UTC)) == datetime(
        2027, 1, 1, tzinfo=UTC
    )
    assert next_month_start(datetime(2026, 11, 11, tzinfo=UTC)) - timedelta(days=20) == datetime(
        2026, 11, 11, tzinfo=UTC
    )


def test_db_session_unused(db_session: Session) -> None:
    assert db_session.query(ModelCall).count() == 0
