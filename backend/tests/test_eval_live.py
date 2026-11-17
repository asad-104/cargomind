"""Hard caps for live dev runs (eval/live.py), tested offline with a mock transport."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from cargomind.adapters.model.base import ChatRequest
from cargomind.adapters.model.gemini import GeminiAdapter
from eval.live import Cap, CappedAdapter, CapReachedError, Usage

pytestmark = pytest.mark.unit
PRIMARY, GEMMA, FALLBACK = "gemini-3.5-flash-lite", "gemma-4-31b-it", "gemini-3.1-flash-lite"


def _inner(
    status: int = 200, tokens: int | None = 120
) -> tuple[GeminiAdapter, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [{"name": f"models/{PRIMARY}", "version": "v"}],
                    "nextPageToken": "more",
                },
            )
        if status != 200:
            return httpx.Response(
                status, json={"error": {"code": status, "message": "x", "status": "UNAVAILABLE"}}
            )
        usage: dict[str, Any] = {"candidatesTokenCount": 5}
        if tokens is not None:
            usage["promptTokenCount"] = tokens
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
                "usageMetadata": usage,
                "modelVersion": PRIMARY,
            },
        )

    adapter = GeminiAdapter(
        base_url="https://gemini.example.invalid",
        api_key="k",
        model_id=PRIMARY,
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )
    return adapter, seen


def _req(model: str, text: str = "x" * 40) -> ChatRequest:
    return ChatRequest(
        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": text}],
        schema_name="t",
        json_schema={"type": "object"},
        temperature=0,
        max_output_tokens=10,
        model_id=model,
    )


def test_request_cap_refuses_before_sending(tmp_path: Path) -> None:
    inner, seen = _inner()
    capped = CappedAdapter(inner, {PRIMARY: Cap(2, 10_000)}, Usage(tmp_path / "u.json"))
    capped.chat_json(_req(PRIMARY))
    capped.chat_json(_req(PRIMARY))
    with pytest.raises(CapReachedError, match="request cap"):
        capped.chat_json(_req(PRIMARY))
    assert len(seen) == 2


def test_token_cap_uses_reported_tokens_plus_estimate(tmp_path: Path) -> None:
    inner, seen = _inner(tokens=900)
    capped = CappedAdapter(inner, {PRIMARY: Cap(100, 1000)}, Usage(tmp_path / "u.json"))
    capped.chat_json(_req(PRIMARY))  # 900 reported
    with pytest.raises(CapReachedError, match="input-token cap"):
        capped.chat_json(_req(PRIMARY, "y" * 800))  # estimate > 100 remaining
    assert len(seen) == 1


def test_uncapped_model_is_refused(tmp_path: Path) -> None:
    inner, seen = _inner()
    capped = CappedAdapter(
        inner, {PRIMARY: Cap(10, 10_000), GEMMA: Cap(10, 10_000)}, Usage(tmp_path / "u.json")
    )
    with pytest.raises(CapReachedError, match="no approved cap"):
        capped.chat_json(_req(FALLBACK))
    assert not seen


def test_failed_requests_count_and_totals_persist(tmp_path: Path) -> None:
    inner, _ = _inner(status=503)
    path = tmp_path / "u.json"
    capped = CappedAdapter(inner, {PRIMARY: Cap(3, 10_000)}, Usage(path))
    for _ in range(2):
        with pytest.raises(Exception):  # noqa: B017, PT011 - provider error type is not the point
            capped.chat_json(_req(PRIMARY))
    resumed = Usage.load(path)
    assert resumed.requests[PRIMARY] == 2 and resumed.http_errors[PRIMARY] == 2
    again = CappedAdapter(_inner()[0], {PRIMARY: Cap(3, 10_000)}, resumed)
    again.chat_json(_req(PRIMARY))
    with pytest.raises(CapReachedError):
        again.chat_json(_req(PRIMARY))


def test_unknown_usage_counts_the_estimate(tmp_path: Path) -> None:
    inner, _ = _inner(tokens=None)
    usage = Usage(tmp_path / "u.json")
    CappedAdapter(inner, {PRIMARY: Cap(5, 10_000)}, usage).chat_json(_req(PRIMARY))
    assert usage.input_tokens[PRIMARY] > 0 and usage.reported_missing[PRIMARY] == 1


def test_models_list_is_one_request(tmp_path: Path) -> None:
    inner, seen = _inner()
    usage = Usage(tmp_path / "u.json")
    CappedAdapter(inner, {}, usage).list_models_once()
    assert len(seen) == 1 and usage.models_list_requests == 1
