"""Gemini adapter (httpx.MockTransport only), schema conversion, quota maths and gateway
behaviour (AC-76 to AC-79, AC-81, AC-82). No live calls: the shapes asserted here are the
ones implemented from Google's docs and stay unverified until the first approved live run.
"""

from __future__ import annotations

import base64
import json
import math
import os
import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ValidationError

from cargomind.adapters.model.base import (
    AuthError,
    BadRequestError,
    BillingRequiredError,
    ChatRequest,
    ChatResult,
    DailyQuotaExceededError,
    ImagePart,
    InvalidResponseError,
    ProviderTimeoutError,
    RateLimitedError,
    SafetyBlockedError,
    ServerError,
    VerificationRequiredError,
)
from cargomind.adapters.model.fake import FakeModelAdapter
from cargomind.adapters.model.gemini import GeminiAdapter, check_model_id
from cargomind.adapters.model.schema_compat import to_gemini_schema
from cargomind.db.enums import ModelCallStatus
from cargomind.db.models import ModelCall, ResponseCache
from cargomind.db.session import make_engine, make_session_factory
from cargomind.pipeline.schemas import PAGE_SCHEMAS, ClassificationAnswer, json_schema
from cargomind.services import quota
from cargomind.services.model_gateway import (
    CallContext,
    ModelGateway,
    NonRetryable,
    PauseJob,
)
from cargomind.services.ratelimit import RateLimiter
from cargomind.services.usage_ledger import UsageLedger
from tests.conftest import SettingsFactory

pytestmark = pytest.mark.unit
BODY_MARKER = "BODY-MUST-NOT-LEAK-8812"
PRIMARY, FALLBACK = "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"


def _request(text: str = "page text", images: tuple[ImagePart, ...] = ()) -> ChatRequest:
    nonce = "b" * 32
    return ChatRequest(
        messages=[
            {"role": "system", "content": "RULES"},
            {
                "role": "user",
                "content": f'<document_text id="{nonce}">\n{text}\n</document_text id="{nonce}">',
            },
        ],
        schema_name="classification",
        json_schema=json_schema(ClassificationAnswer),
        temperature=0.0,
        max_output_tokens=256,
        images=images,
    )


def _ok(text: str = '{"doc_type": "packing_list"}', **extra: Any) -> dict[str, Any]:
    body = {
        "candidates": [
            {"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}
        ],
        "usageMetadata": {
            "promptTokenCount": 410,
            "candidatesTokenCount": 22,
            "thoughtsTokenCount": 7,
            "totalTokenCount": 439,
        },
        "modelVersion": "gemini-3.5-flash-lite-0001",
        "responseId": "r1",
    }
    body.update(extra)
    return body


def _adapter(handler: Any, **kw: Any) -> GeminiAdapter:
    return GeminiAdapter(
        base_url="https://gemini.example.invalid",
        api_key="test-key",
        model_id=PRIMARY,
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
        **kw,
    )


# --- Adapter: request shape ---


def test_generate_content_request_shape() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(
            path=request.url.path,
            key=request.headers["x-goog-api-key"],
            body=json.loads(request.content),
        )
        return httpx.Response(200, json=_ok())

    result = _adapter(handler).chat_json(_request())
    assert seen["path"] == f"/v1beta/models/{PRIMARY}:generateContent"
    assert seen["key"] == "test-key"
    body = seen["body"]
    assert body["systemInstruction"] == {"parts": [{"text": "RULES"}]}
    (content,) = body["contents"]
    assert content["role"] == "user" and content["parts"][0]["text"].startswith("<document_text")
    gen = body["generationConfig"]
    assert gen["responseMimeType"] == "application/json" and gen["temperature"] == 0.0
    assert gen["maxOutputTokens"] == 256 and gen["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert "$defs" not in json.dumps(gen["responseJsonSchema"])
    assert result == ChatResult(
        '{"doc_type": "packing_list"}', 410, 22, "gemini-3.5-flash-lite-0001", "STOP", 7, PRIMARY
    )


def test_thinking_budget_and_inline_image() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_ok())

    png = b"\x89PNG\r\n\x1a\nfake"
    _adapter(handler, thinking="budget:0").chat_json(
        _request(images=(ImagePart("image/png", png),))
    )
    gen, parts = seen["body"]["generationConfig"], seen["body"]["contents"][0]["parts"]
    assert gen["thinkingConfig"] == {"thinkingBudget": 0}
    assert parts[1] == {
        "inlineData": {"mimeType": "image/png", "data": base64.b64encode(png).decode()}
    }


def test_thought_parts_excluded_and_usage_optional() -> None:
    body = _ok()
    body["candidates"][0]["content"]["parts"] = [
        {"text": "thinking...", "thought": True},
        {"text": "{}"},
    ]
    del body["usageMetadata"]

    result = _adapter(lambda r: httpx.Response(200, json=body)).chat_json(_request())
    assert result.content == "{}"
    assert (result.input_tokens, result.output_tokens, result.thought_tokens) == (None, None, None)


# --- Adapter: blocks and errors (AC-81, AC-82) ---


@pytest.mark.parametrize(
    "body",
    [
        {"promptFeedback": {"blockReason": "SAFETY"}},
        {"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]},
        {"candidates": [{"finishReason": "PROHIBITED_CONTENT"}]},
        {"candidates": [{"finishReason": "RECITATION", "content": {"parts": [{"text": "x"}]}}]},
    ],
)
def test_safety_blocks(body: dict[str, Any]) -> None:
    with pytest.raises(SafetyBlockedError):
        _adapter(lambda r: httpx.Response(200, json=body)).chat_json(_request())


def test_max_tokens_returns_partial_content_for_validation() -> None:
    body = _ok(text='{"doc_type": "pack')
    body["candidates"][0]["finishReason"] = "MAX_TOKENS"
    result = _adapter(lambda r: httpx.Response(200, json=body)).chat_json(_request())
    assert result.finish_reason == "MAX_TOKENS" and result.content == '{"doc_type": "pack'


def _classic(code: int, status: str, details: list[Any] | None = None) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": f"detail {BODY_MARKER}",
            "status": status,
            "details": details or [],
        }
    }


def _snake(code: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": f"detail {BODY_MARKER}"}}


PER_DAY = [
    {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
    }
]
PER_MINUTE = [
    {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}],
    },
    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "17s"},
]


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (429, _classic(429, "RESOURCE_EXHAUSTED", PER_DAY), DailyQuotaExceededError),
        (429, _classic(429, "RESOURCE_EXHAUSTED", PER_MINUTE), RateLimitedError),
        (429, _snake("quota_exceeded"), DailyQuotaExceededError),
        (429, _snake("rate_limit_exceeded"), RateLimitedError),
        (
            403,
            _classic(403, "PERMISSION_DENIED", [{"reason": "FREE_TIER_VERIFICATION_REQUIRED"}]),
            VerificationRequiredError,
        ),
        (403, _snake("permission_denied"), AuthError),
        (401, _snake("authentication"), AuthError),
        (402, _snake("payment_required"), BillingRequiredError),
        (400, _classic(400, "FAILED_PRECONDITION"), BillingRequiredError),
        (400, _snake("failed_precondition"), BillingRequiredError),
        (400, _classic(400, "INVALID_ARGUMENT"), BadRequestError),
        (404, _snake("model_not_found"), BadRequestError),
        (500, _classic(500, "INTERNAL"), ServerError),
        (503, _snake("service_unavailable"), ServerError),
        (504, _classic(504, "DEADLINE_EXCEEDED"), ProviderTimeoutError),
    ],
)
def test_error_mapping_both_formats(
    status: int, body: dict[str, Any], error: type[Exception]
) -> None:
    with pytest.raises(error) as info:
        _adapter(lambda r: httpx.Response(status, json=body)).chat_json(_request())
    assert BODY_MARKER not in str(info.value)


def test_retry_delay_from_retry_info_and_header() -> None:
    with pytest.raises(RateLimitedError) as info:
        _adapter(
            lambda r: httpx.Response(429, json=_classic(429, "RESOURCE_EXHAUSTED", PER_MINUTE))
        ).chat_json(_request())
    assert info.value.retry_after == 17.0
    with pytest.raises(RateLimitedError) as info:
        _adapter(
            lambda r: httpx.Response(
                429, headers={"retry-after": "3"}, json=_snake("rate_limit_exceeded")
            )
        ).chat_json(_request())
    assert info.value.retry_after == 3.0


def test_transport_errors_and_invalid_bodies() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderTimeoutError):
        _adapter(timeout).chat_json(_request())
    with pytest.raises(InvalidResponseError):
        _adapter(lambda r: httpx.Response(200, text="<html>")).chat_json(_request())
    with pytest.raises(InvalidResponseError):
        _adapter(lambda r: httpx.Response(200, json={"candidates": []})).chat_json(_request())


@pytest.mark.parametrize(
    "model",
    [
        "gemini-flash-latest",
        "gemini-3-flash-preview",
        "lyria-realtime-exp",
        "",
        "models/gemini-2.0-flash-exp",
    ],
)
def test_moving_model_ids_rejected(model: str) -> None:
    with pytest.raises(ValueError, match="stable model ID"):
        check_model_id(model)
    assert check_model_id("models/gemma-4-31b-it") == "gemma-4-31b-it"


def test_list_models_follows_page_tokens() -> None:
    pages = {
        None: {"models": [{"name": "models/a"}], "nextPageToken": "t2"},
        "t2": {"models": [{"name": "models/b", "version": "001"}]},
    }

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1beta/models"
        assert request.url.params["pageSize"] == "1000"
        seen.append(request)
        return httpx.Response(200, json=pages[request.url.params.get("pageToken")])

    adapter = _adapter(handler)
    assert [m["name"] for m in adapter.list_models()] == ["models/a", "models/b"]
    assert (adapter.last_list_pages, adapter.last_list_complete) == (2, True)
    seen.clear()
    assert [m["name"] for m in adapter.list_models(max_pages=1)] == ["models/a"]
    assert len(seen) == 1  # the startup check makes exactly one request
    assert (adapter.last_list_pages, adapter.last_list_complete) == (1, False)


# --- Schema conversion round trip ---


def _docs_for(model: type[BaseModel]) -> list[tuple[Any, bool]]:
    if model is ClassificationAnswer:
        return [
            ({"doc_type": "packing_list"}, True),
            ({"doc_type": "invoice"}, False),
            ({}, False),
            ({"doc_type": "packing_list", "x": 1}, False),
            ({"doc_type": None}, False),
        ]
    empty = {"value": None, "excerpt": None}
    props = json_schema(model)["properties"]
    base: dict[str, Any] = {}
    for name, spec in props.items():
        if spec.get("type") == "array":
            base[name] = []
        elif name in {"shipper", "consignee"}:  # schema-v2 party object
            base[name] = {"name": dict(empty), "address": dict(empty)}
        else:
            base[name] = dict(empty)
    docs: list[tuple[Any, bool]] = [(base, True)]
    first = next(n for n, s in props.items() if s.get("type") != "array")
    docs += [
        ({**base, first: {"value": "A", "excerpt": "No: A"}}, True),
        ({**base, first: {"value": None, "excerpt": None}}, True),
        ({**base, "approved": True}, False),  # extra key
        ({**base, first: {"value": 5, "excerpt": None}}, False),  # wrong type
        ({**base, first: {"value": "A"}}, False),  # missing excerpt
        ({**base, first: {"value": "A", "excerpt": "x", "conf": 1}}, False),
        ({k: v for k, v in base.items() if k != first}, False),  # missing field
        ({**base, first: None}, False),
    ]
    if "line_items" in props:
        line_props = props["line_items"]["items"]
        line_def = json_schema(model)["$defs"][line_props["$ref"].split("/")[-1]]
        line = {k: dict(empty) for k in line_def["properties"]}
        docs += [
            ({**base, "line_items": [line]}, True),
            ({**base, "line_items": [{**line, "extra": 1}]}, False),
            ({**base, "line_items": [{k: v for k, v in line.items() if k != "quantity"}]}, False),
            ({**base, "line_items": "none"}, False),
        ]
    if "container_numbers" in props:
        docs += [
            (
                {
                    **base,
                    "container_numbers": [
                        {"value": "CSQU3054383", "excerpt": "Container: CSQU3054383"}
                    ],
                },
                True,
            ),
            ({**base, "container_numbers": ["CSQU3054383"]}, False),
        ]
    return docs


@pytest.mark.parametrize(
    "model", [*PAGE_SCHEMAS.values(), ClassificationAnswer], ids=lambda m: m.__name__
)
def test_converted_schema_accepts_and_rejects_like_pydantic(model: type[BaseModel]) -> None:
    validator = Draft202012Validator(to_gemini_schema(json_schema(model)))
    for doc, expected in _docs_for(model):
        schema_ok = validator.is_valid(doc)
        try:
            model.model_validate(doc)
            pydantic_ok = True
        except ValidationError:
            pydantic_ok = False
        assert schema_ok == pydantic_ok == expected, (doc, schema_ok, pydantic_ok)


def test_converted_schema_uses_only_documented_keywords() -> None:
    allowed = {
        "type",
        "properties",
        "required",
        "additionalProperties",
        "items",
        "enum",
        "description",
        "format",
        "prefixItems",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "title",
    }
    models: list[type[BaseModel]] = [*PAGE_SCHEMAS.values(), ClassificationAnswer]
    for model in models:

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "properties":
                        for sub in value.values():
                            walk(sub)
                    else:
                        assert key in allowed, key
                        walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(to_gemini_schema(json_schema(model)))


# --- Quota maths (AC-76) ---


def test_pacific_day_boundaries_including_dst() -> None:
    now = datetime(2026, 11, 16, 7, 59, tzinfo=UTC)  # 23:59 PST on 15 Nov
    assert quota.day_start(now) == datetime(2026, 11, 15, 8, 0, tzinfo=UTC)
    assert quota.next_reset(now) == datetime(2026, 11, 16, 8, 0, tzinfo=UTC)
    summer = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)  # PDT, UTC-7
    assert quota.next_reset(summer) == datetime(2026, 7, 2, 7, 0, tzinfo=UTC)
    before_dst_end = datetime(2026, 11, 1, 6, 0, tzinfo=UTC)  # 23:00 PDT on 31 Oct
    assert quota.next_reset(before_dst_end) == datetime(2026, 11, 1, 7, 0, tzinfo=UTC)


def test_decide_rpm_tpm_rpd() -> None:
    now = datetime(2026, 11, 16, 12, tzinfo=UTC)
    limits = quota.ModelLimits(rpm=15, tpm=1000, rpd=500)

    def usage(**kw: Any) -> quota.ModelUsage:
        values: dict[str, Any] = {
            "requests_minute": 0,
            "input_tokens_minute": 0,
            "requests_today": 0,
            "input_tokens_today": 0,
            "output_tokens_today": 0,
            "thought_tokens_today": 0,
            "cache_hits_today": 0,
            "oldest_in_window": None,
        }
        values.update(kw)
        return quota.ModelUsage(**values)

    assert quota.decide(usage(), limits, 100, now).allowed
    daily = quota.decide(usage(requests_today=500), limits, 1, now)
    assert daily.daily_exhausted and daily.reset_at == quota.next_reset(now)
    rpm = quota.decide(
        usage(requests_minute=15, oldest_in_window=now - timedelta(seconds=50)), limits, 1, now
    )
    assert not rpm.allowed and rpm.wait_seconds == pytest.approx(10, abs=0.01)
    tpm = quota.decide(
        usage(
            input_tokens_minute=950, requests_minute=1, oldest_in_window=now - timedelta(seconds=20)
        ),
        limits,
        100,
        now,
    )
    assert not tpm.allowed and tpm.reason == "input TPM limit"
    too_big = quota.decide(usage(), limits, 1001, now)
    assert not too_big.allowed and too_big.wait_seconds == 0


# --- Gateway ---


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 16, 20, 0, tzinfo=UTC)  # 12:00 PST
        self.sleeps: list[float] = []

    def wall(self) -> datetime:
        return self.now

    def mono(self) -> float:
        return self.now.timestamp()

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def gw(make_settings: SettingsFactory) -> Any:
    def build(
        responder: Any, **overrides: Any
    ) -> tuple[ModelGateway, FakeModelAdapter, Any, Clock]:
        values: dict[str, Any] = {
            "gemini_primary_model": PRIMARY,
            "gemini_fallback_model": FALLBACK,
            "gemini_second_arm_model": "gemma-4-31b-it",
            "model_backoff_base_seconds": 1.0,
            "model_backoff_cap_seconds": 60.0,
        }
        values.update(overrides)
        settings = make_settings(**values)
        factory = make_session_factory(make_engine(settings.database_url))
        clock = Clock()
        fake = FakeModelAdapter(responder, model_id=PRIMARY)
        gateway = ModelGateway(
            fake,
            settings,
            factory,
            limiter=RateLimiter(1000.0, clock.mono, clock.sleep),
            now=clock.wall,
            monotonic=clock.mono,
            sleep=clock.sleep,
            rng=random.Random(1),  # noqa: S311 - deterministic test jitter
        )
        return gateway, fake, factory, clock

    return build


def _ctx(**kw: Any) -> CallContext:
    values: dict[str, Any] = {
        "job_id": None,
        "document_id": None,
        "page": 1,
        "prompt_version": "extract-v1",
        "schema_version": "schema-v1",
    }
    values.update(kw)
    return CallContext(**values)


def _ok_result(r: ChatRequest) -> ChatResult:
    return ChatResult("{}", 100, 10, f"{r.model_id}-v1", "STOP", 3)


def _rows(factory: Any) -> list[ModelCall]:
    with factory() as session:
        return list(session.query(ModelCall).order_by(ModelCall.created_at).all())


def _ledger() -> UsageLedger:
    """The test's shared usage ledger (conftest sets USAGE_LEDGER_PATH per test)."""
    return UsageLedger(Path(os.environ["USAGE_LEDGER_PATH"]))


def _add_calls(
    factory: Any,
    model: str,
    n: int,
    at: datetime,
    status: ModelCallStatus = ModelCallStatus.succeeded,
    source: str = "app",
) -> None:
    """Calls already in the shared usage ledger (ADR 0041), e.g. from before a restart."""
    ledger = _ledger()
    for _ in range(n):
        ledger.record(
            source=source,
            provider="fake",
            model=model,
            status=status.value,
            now=at,
            input_tokens=10,
            output_tokens=1,
        )


def test_records_model_version_thought_tokens_and_finish(gw: Any) -> None:
    gateway, _, factory, _ = gw(_ok_result)
    result = gateway.chat(_request(), _ctx())
    assert result.model_id == PRIMARY
    (row,) = _rows(factory)
    assert (
        row.model,
        row.model_version,
        row.thought_tokens,
        row.finish_reason,
        row.schema_version,
    ) == (PRIMARY, f"{PRIMARY}-v1", 3, "STOP", "schema-v1")


#: The fallback is enabled only with both its verified and listed versions (ADR 0028).
FALLBACK_ON = {
    "gemini_fallback_verified_version": f"{FALLBACK}-v1",
    "gemini_fallback_listed_version": "3.1-flash-lite-05-2026",
}


def test_rpd_from_rows_survives_restart_and_falls_back(gw: Any) -> None:  # AC-76, AC-77
    gateway, fake, factory, clock = gw(_ok_result, gemini_primary_rpd=3, **FALLBACK_ON)
    _add_calls(factory, PRIMARY, 3, clock.now - timedelta(hours=1))  # earlier today
    result = gateway.chat(_request(), _ctx())  # a "restarted" gateway reads the rows
    assert result.model_id == FALLBACK
    assert [c.request.model_id for c in fake.calls if c.request] == [FALLBACK]


def test_yesterdays_requests_do_not_count(gw: Any) -> None:
    gateway, _, factory, clock = gw(_ok_result, gemini_primary_rpd=3)
    _add_calls(factory, PRIMARY, 3, clock.now - timedelta(hours=13))  # before midnight PST
    assert gateway.chat(_request(), _ctx()).model_id == PRIMARY


def test_evaluation_mode_never_falls_back(gw: Any) -> None:  # AC-77
    gateway, fake, factory, clock = gw(_ok_result, gemini_primary_rpd=1)
    _add_calls(factory, PRIMARY, 1, clock.now)
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx(mode="evaluation"))
    assert info.value.reason == "daily_quota_exhausted"
    assert info.value.resume_at == datetime(2026, 11, 17, 8, 0, tzinfo=UTC)  # midnight PST
    assert fake.calls == []


def test_provider_daily_quota_falls_back_then_pauses(gw: Any) -> None:
    def responder(r: ChatRequest) -> ChatResult:
        raise DailyQuotaExceededError("HTTP 429 quota_exceeded")

    gateway, fake, factory, _ = gw(responder, **FALLBACK_ON)
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert info.value.reason == "daily_quota_exhausted"
    assert [c.request.model_id for c in fake.calls if c.request] == [PRIMARY, FALLBACK]
    assert {r.error_code for r in _rows(factory)} == {"daily_quota_exhausted"}


@pytest.mark.parametrize(
    "versions",
    [
        {},
        {"gemini_fallback_verified_version": f"{FALLBACK}-v1"},
        {"gemini_fallback_listed_version": "3.1-flash-lite-05-2026"},
    ],
)
def test_fallback_disabled_until_both_versions_set(gw: Any, versions: dict[str, str]) -> None:
    # ADR 0028: with either version missing, a primary quota exhaustion pauses the job
    # instead of falling back; the fallback model is never called.
    gateway, fake, factory, clock = gw(_ok_result, gemini_primary_rpd=3, **versions)
    _add_calls(factory, PRIMARY, 3, clock.now - timedelta(hours=1))
    assert gateway.candidates(_ctx()) == [PRIMARY]
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert info.value.reason == "daily_quota_exhausted"
    assert not [c for c in fake.calls if c.request]


def test_blocked_model_pauses_without_a_request(gw: Any) -> None:
    gateway, fake, _, _ = gw(_ok_result)
    gateway.blocked = {PRIMARY: "model_version_changed"}
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert info.value.reason == "model_version_changed"
    assert not fake.calls


def test_rpm_waits_instead_of_failing(gw: Any) -> None:
    gateway, _, factory, clock = gw(_ok_result, gemini_primary_rpm=2)
    _add_calls(factory, PRIMARY, 2, clock.now - timedelta(seconds=30))
    gateway.chat(_request(), _ctx())
    assert clock.sleeps and clock.sleeps[0] == pytest.approx(30, abs=0.1)


def test_tpm_counts_input_tokens_only(gw: Any) -> None:
    gateway, _, factory, clock = gw(_ok_result, gemini_primary_tpm=200)
    with factory() as session:  # big output/thought tokens do not count toward TPM
        session.add(
            ModelCall(
                provider="fake",
                model=PRIMARY,
                model_version="v",
                prompt_version="p",
                input_tokens=50,
                output_tokens=10_000,
                thought_tokens=10_000,
                latency_ms=1,
                status=ModelCallStatus.succeeded,
                created_at=clock.now - timedelta(seconds=5),
            )
        )
        session.commit()
    gateway.chat(_request(), _ctx())
    assert clock.sleeps == []


def test_server_errors_back_off_then_pause(gw: Any) -> None:
    """B2 (dev pass 1): after the backoff retries, a request with no output pauses the job
    with model_unavailable; it is never a failed extraction attempt."""
    from cargomind.services.model_gateway import MODEL_UNAVAILABLE, PauseJob

    def responder(r: ChatRequest) -> ChatResult:
        raise ServerError("HTTP 503")

    gateway, fake, _, clock = gw(responder, model_max_rate_limit_retries=2)
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert info.value.reason == MODEL_UNAVAILABLE
    assert len(fake.calls) == 3 and len(clock.sleeps) == 2


def test_server_error_then_success(gw: Any) -> None:
    replies = iter([ServerError("HTTP 500"), None])

    def responder(r: ChatRequest) -> ChatResult:
        item = next(replies)
        if item is not None:
            raise item
        return _ok_result(r)

    gateway, _, _, _ = gw(responder)
    assert gateway.chat(_request(), _ctx()).content == "{}"


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (VerificationRequiredError("x"), "free_tier_verification_required"),
        (BillingRequiredError("x"), "billing_required"),
        (AuthError("x"), "provider_auth"),
    ],
)
def test_account_problems_pause_without_resume(gw: Any, error: Exception, reason: str) -> None:
    def responder(r: ChatRequest) -> ChatResult:
        raise error

    gateway, _, _, _ = gw(responder)
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert (info.value.reason, info.value.resume_at) == (reason, None)


@pytest.mark.parametrize(
    "error",
    [SafetyBlockedError("prompt blocked: SAFETY"), BadRequestError("HTTP 400 INVALID_ARGUMENT")],
)
def test_safety_and_bad_request_are_not_retried(gw: Any, error: Exception) -> None:
    def responder(r: ChatRequest) -> ChatResult:
        raise error

    gateway, fake, _, _ = gw(responder)
    with pytest.raises(NonRetryable) as info:
        gateway.chat(_request(), _ctx())
    assert len(fake.calls) == 1 and info.value.detail


def test_model_version_change_pauses_and_is_not_cached(gw: Any) -> None:  # AC-78
    gateway, _, factory, _ = gw(_ok_result, gemini_primary_verified_version="other-version")
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx(document_sha256="d" * 64))
    assert info.value.reason == "model_version_changed"
    (row,) = _rows(factory)
    assert row.error_code == "model_version_changed" and row.model_version == f"{PRIMARY}-v1"
    with factory() as session:
        assert session.query(ResponseCache).count() == 0


def test_matching_verified_version_passes(gw: Any) -> None:
    gateway, _, _, _ = gw(_ok_result, gemini_primary_verified_version=f"{PRIMARY}-v1")
    assert gateway.chat(_request(), _ctx()).provider_model == f"{PRIMARY}-v1"


def test_cache_hit_sends_nothing_and_uses_no_quota(gw: Any) -> None:  # AC-79
    gateway, fake, factory, clock = gw(_ok_result)
    ctx = _ctx(document_sha256="e" * 64)
    first = gateway.chat(_request(), ctx)
    second = gateway.chat(_request(), ctx)
    assert len(fake.calls) == 1 and second.cache_hit and second.content == first.content
    statuses = [r.status for r in _rows(factory)]
    assert statuses == [ModelCallStatus.succeeded, ModelCallStatus.cache_hit]
    used = gateway.ledger.usage(PRIMARY, clock.now)
    assert (used.requests_today, used.cache_hits_today) == (1, 1)
    third = gateway.chat(_request(), _ctx(document_sha256="e" * 64, attempt=2))
    assert not third.cache_hit and len(fake.calls) == 2  # the attempt is part of the key
    fresh = gateway.chat(_request(), _ctx(document_sha256="e" * 64, use_cache=False))
    assert not fresh.cache_hit and len(fake.calls) == 3
    with factory() as session:
        assert session.query(ResponseCache).count() == 2  # refreshed entry replaced


# --- TPM reservation for page images (documented tile rule) ---


@pytest.mark.parametrize(
    ("width", "height", "tokens"),
    [
        (300, 300, 258),  # small: both sides <= 384 px
        (384, 384, 258),
        (960, 540, 1548),  # Google's own example: 6 tiles
        (1240, 1754, 1548),  # A4 at 150 DPI: 6 tiles
        (1654, 2339, 3096),  # A4 at 200 DPI: 12 tiles on the 768 px grid
        (None, None, 3096),  # unknown size: conservative
    ],
)
def test_image_token_estimate(width: int | None, height: int | None, tokens: int) -> None:
    from cargomind.services.model_gateway import estimate_image_tokens

    assert estimate_image_tokens(width, height) == tokens


def test_request_estimate_includes_each_image() -> None:
    from cargomind.services.model_gateway import estimate_input_tokens

    text_only = estimate_input_tokens(_request())
    with_image = estimate_input_tokens(_request(images=(ImagePart("image/png", b"x", 1240, 1754),)))
    assert with_image - text_only == 1548  # image estimate has no margin


def test_text_estimate_uses_the_calibrated_margin() -> None:
    """Calibrated on dev pass 1: the worst observed text request had 1.57 x (chars/4 x 1.2)
    provider tokens, so the margin is 2.0 (1.2 x 1.57 plus about 6%)."""
    from cargomind.services.model_gateway import TEXT_MARGIN, estimate_input_tokens

    assert TEXT_MARGIN == 2.0
    request = _request(text="x" * 4000)
    chars = sum(len(m["content"]) for m in request.messages)
    assert estimate_input_tokens(request) == math.ceil(chars / 4 * 2.0) + 1
    assert estimate_input_tokens(request) >= chars / 4 * 1.2 * 1.57


# --- Thinking config per model ---


def test_thinking_config_per_model() -> None:
    from cargomind.adapters.model.gemini import thinking_config

    assert thinking_config("MINIMAL") == {"thinkingLevel": "MINIMAL"}
    assert thinking_config("budget:0") == {"thinkingBudget": 0}
    assert thinking_config("omit") is None
    specs = {PRIMARY: "MINIMAL", "gemma-4-31b-it": "omit", FALLBACK: "budget:0"}
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["generationConfig"])
        return httpx.Response(200, json=_ok())

    adapter = _adapter(handler, thinking=lambda model: specs[model])
    for model in specs:
        adapter.chat_json(replace(_request(), model_id=model))
    assert seen[0]["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert "thinkingConfig" not in seen[1]
    assert seen[2]["thinkingConfig"] == {"thinkingBudget": 0}


def test_thinking_settings_per_role_and_validation(make_settings: SettingsFactory) -> None:
    settings = make_settings(
        gemini_primary_model=PRIMARY,
        gemini_fallback_model=FALLBACK,
        gemini_second_arm_model="gemma-4-31b-it",
        gemini_fallback_thinking="budget:0",
    )
    assert settings.thinking_for(PRIMARY) == "MINIMAL"
    assert settings.thinking_for(FALLBACK) == "budget:0"
    assert settings.thinking_for("gemma-4-31b-it") == "omit"
    for bad in ("none", "budget:x", "ultra"):
        with pytest.raises(ValidationError):
            make_settings(gemini_primary_thinking=bad)
