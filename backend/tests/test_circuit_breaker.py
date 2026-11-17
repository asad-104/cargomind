"""Per-model circuit breaker on provider 5xx, and the HTTP status recorded per call."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from cargomind.adapters.model.base import ChatRequest, ChatResult, ServerError
from cargomind.adapters.model.gemini import raise_for_status
from cargomind.services.circuit_breaker import CircuitBreaker
from cargomind.services.model_gateway import MODEL_UNAVAILABLE, PauseJob
from tests.test_gemini import PRIMARY, _ctx, _request, _rows, gw  # noqa: F401 - fixture

pytestmark = pytest.mark.unit


class Clock:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 18, 8, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t


def test_opens_after_more_than_half_of_last_ten_are_5xx() -> None:
    clock = Clock()
    b = CircuitBreaker(now=clock)
    for ok in [True] * 4 + [False] * 5:  # 5 of 9 is not more than 5
        assert b.record("m", not ok) is None
    until = b.record("m", True)  # 6 of 10
    assert until == clock.t + timedelta(minutes=10)
    assert b.check("m") == until and b.consecutive["m"] == 1
    assert b.check("other") is None


def test_probe_after_cooldown_reopens_or_closes() -> None:
    clock = Clock()
    b = CircuitBreaker(now=clock)
    for _ in range(6):
        b.record("m", True)
    clock.t += timedelta(minutes=10)
    assert b.check("m") is None  # one probe allowed
    assert b.record("m", True) is not None  # probe failed: paused again
    assert b.consecutive["m"] == 2 and len(b.events) == 2
    clock.t += timedelta(minutes=10)
    assert b.check("m") is None
    assert b.record("m", False) is None  # probe succeeded: closed
    assert b.consecutive["m"] == 0 and b.check("m") is None


def test_raise_for_status_keeps_http_status() -> None:
    with pytest.raises(ServerError) as info:
        raise_for_status(
            httpx.Response(503, json={"error": {"code": 503, "status": "UNAVAILABLE"}})
        )
    assert info.value.http_status == 503


def test_gateway_pauses_model_on_repeated_5xx_and_records_http_status(gw: Any) -> None:
    calls = {"n": 0}

    def responder(r: ChatRequest) -> ChatResult:
        calls["n"] += 1
        raise ServerError("HTTP 503", http_status=503)

    gateway, _fake, factory, _clock = gw(responder, model_max_rate_limit_retries=20)
    with pytest.raises(PauseJob) as info:
        gateway.chat(_request(), _ctx())
    assert info.value.reason == MODEL_UNAVAILABLE
    assert calls["n"] == 6  # opened on the 6th 5xx of the window, before more retries
    assert {r.http_status for r in _rows(factory)} == {503}
    sent = calls["n"]
    with pytest.raises(PauseJob):  # still paused: no request is sent
        gateway.chat(_request(), _ctx())
    assert calls["n"] == sent


def test_success_records_200(gw: Any) -> None:
    gateway, _, factory, _ = gw(lambda r: ChatResult("{}", 10, 2, PRIMARY, "STOP", None))
    gateway.chat(_request(), _ctx())
    assert [r.http_status for r in _rows(factory)] == [200]
