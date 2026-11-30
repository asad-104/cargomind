"""Error contract, CORS, rate limiting, health, usage, exceptions (AC-59/60/64/65/66/67/70)."""

from __future__ import annotations

import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from cargomind.api.middleware import SlidingWindowLimiter
from cargomind.db.enums import ExceptionSourceType, ExceptionStatus, Severity
from cargomind.db.models import Shipment, ShipmentException
from cargomind.db.types import utcnow
from cargomind.services.usage_ledger import UsageLedger
from tests.conftest import (
    ClientFactory,
    SettingsFactory,
    assert_error_shape,
    create_shipment,
    upload,
)
from tests.helpers.files import make_pdf

pytestmark = pytest.mark.api
FAKE_ID = "f" * 32


def _add_boom_route(app: FastAPI) -> None:
    async def boom() -> None:
        raise RuntimeError("unexpected failure")

    app.add_api_route("/api/v1/_test/boom", boom, methods=["GET"])


# --- AC-67: one error shape everywhere ---


def test_every_route_errors_use_the_single_shape(client_factory: ClientFactory) -> None:
    client = client_factory(raise_server_exceptions=False, configure_app=_add_boom_route)
    spec = client.get("/api/openapi.json").json()
    checked: dict[str, int] = {}
    for path, operations in spec["paths"].items():
        concrete = re.sub(r"\{[^}]+\}", FAKE_ID, path)
        for method in operations:
            probes: list[Any] = [
                client.request(method.upper(), concrete),
                client.request(method.upper(), concrete, params={"limit": -1, "status": "zz"}),
                client.request(method.upper(), concrete, json={"__unexpected__": 1}),
            ]
            errors = [r for r in probes if r.status_code >= 400]
            for response in errors:
                assert_error_shape(response)
            checked[f"{method.upper()} {path}"] = len(errors)
        wrong = client.request("PUT", concrete)
        assert_error_shape(wrong, 405, "method_not_allowed")
    # Every operation that takes input produced at least one error response.
    for op, count in checked.items():
        # Input-free reads cannot produce a client error.
        if op not in {
            "GET /api/v1/health",
            "GET /api/v1/queue",
            "GET /api/v1/usage",
            "GET /api/v1/overview",
        }:
            assert count > 0, op
    assert len(checked) >= 15
    assert_error_shape(client.get("/api/v1/does-not-exist"), 404, "not_found")
    assert_error_shape(client.get("/nowhere"), 404, "not_found")
    crash = client.get("/api/v1/_test/boom")
    assert_error_shape(crash, 500, "internal_error")
    assert "unexpected failure" not in crash.text and "Traceback" not in crash.text
    assert crash.json()["error"]["request_id"] == crash.headers["x-request-id"]


def test_validation_errors_do_not_echo_input(client: TestClient) -> None:
    marker = "ECHO-MARKER-7731"
    response = client.post("/api/v1/shipments", json={"name": "ok", "extra_field": marker})
    assert_error_shape(response, 422, "validation_error")
    assert "extra_field" in response.text  # location is reported
    assert marker not in response.text  # the submitted value is not echoed


# --- AC-65: CORS allowlist ---


def test_cors_allowlist(client: TestClient) -> None:
    allowed = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = client.get("/api/v1/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in denied.headers
    preflight = client.options(
        "/api/v1/shipments",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 400
    assert_error_shape(preflight, 400, "cors_rejected")
    assert "access-control-allow-origin" not in preflight.headers


# --- AC-66: our own rate limits ---


def test_general_and_upload_rate_limits(
    client_factory: ClientFactory, make_settings: SettingsFactory
) -> None:
    now = [1000.0]
    limiter = SlidingWindowLimiter(clock=lambda: now[0])
    client = client_factory(
        make_settings(api_rate_limit_per_min=8, api_upload_rate_limit_per_min=2), limiter=limiter
    )
    sid = create_shipment(client)  # 1
    assert upload(client, sid, make_pdf(1, text="a")).status_code == 201  # 2
    assert upload(client, sid, make_pdf(1, text="b")).status_code == 201  # 3
    limited_upload = upload(client, sid, make_pdf(1, text="c"))  # 4 (upload limit 2)
    assert_error_shape(limited_upload, 429, "rate_limited")
    assert int(limited_upload.headers["retry-after"]) >= 1
    for _ in range(4):  # 5..8
        assert client.get("/api/v1/health").status_code == 200
    limited = client.get("/api/v1/health")  # 9
    assert_error_shape(limited, 429, "rate_limited")
    assert limited.json()["error"]["request_id"] == limited.headers["x-request-id"]
    now[0] += 61
    assert client.get("/api/v1/health").status_code == 200


# --- AC-59: health ---


def test_health_reports_db_worker_and_version(client: TestClient) -> None:
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["database"] == {"reachable": True}
    assert body["worker"] == {"state": "disabled", "paused_jobs": 0, "pause_reasons": {}}
    assert re.fullmatch(r"\d+\.\d+\.\d+", body["version"])


# --- AC-60 / AC-70: usage from the shared usage ledger (ADR 0041) ---


def test_usage_is_computed_from_the_shared_ledger(client: TestClient) -> None:
    empty = client.get("/api/v1/usage").json()
    assert (empty["requests"], empty["total_tokens"], empty["requests_with_unknown_usage"]) == (
        0,
        0,
        0,
    )
    assert empty["budget_remaining"] == empty["monthly_token_budget"]
    assert empty["source"] == "usage_ledger"
    assert (
        empty["by_source"]["app"]["requests"] == empty["by_source"]["evaluation"]["requests"] == 0
    )

    ledger = UsageLedger(Path(os.environ["USAGE_LEDGER_PATH"]))
    now = utcnow()

    def call(source: str, status: str = "succeeded", **kw: Any) -> None:
        values: dict[str, Any] = {"input_tokens": None, "output_tokens": None}
        values.update(kw)
        when = values.pop("at", now)
        ledger.record(source=source, provider="test", model="m", status=status, now=when, **values)

    call("app", input_tokens=100, output_tokens=20)
    call("app", status="rate_limited")
    call("app", input_tokens=999, output_tokens=999, at=now - timedelta(days=40))
    call("app", status="cache_hit")  # never counts
    call("evaluation:dev-pass-9", input_tokens=50, output_tokens=5)
    body = client.get("/api/v1/usage").json()
    assert body["requests"] == 3
    assert (body["input_tokens"], body["output_tokens"], body["total_tokens"]) == (150, 25, 175)
    assert body["requests_with_unknown_usage"] == 1
    assert body["budget_remaining"] == body["monthly_token_budget"] - 175
    assert body["by_source"]["app"] == {
        "requests": 2,
        "input_tokens": 100,
        "output_tokens": 20,
        "total_tokens": 120,
    }
    assert body["by_source"]["evaluation"]["requests"] == 1
    assert body["evaluation_runs"] == [{"run_id": "dev-pass-9", "requests": 1, "input_tokens": 50}]
    (model,) = [m for m in body["models_today"] if m["model"] == "m"]
    assert model["requests_today_by_source"] == {"app": 2, "evaluation": 1}


# --- AC-64: global exceptions filter ---


def test_global_exceptions_filter(client: TestClient, db_session: Session) -> None:
    a, b = Shipment(name="a"), Shipment(name="b")
    db_session.add_all([a, b])
    db_session.flush()
    rows = [
        (a.id, "1", Severity.high, ExceptionStatus.open, None),
        (a.id, "2", Severity.low, ExceptionStatus.open, None),
        (b.id, "3", Severity.high, ExceptionStatus.resolved, "Reviewer"),
    ]
    for shipment_id, source, severity, status, reviewer in rows:
        db_session.add(
            ShipmentException(
                shipment_id=shipment_id,
                source_type=ExceptionSourceType.validation_result,
                source_id=source,
                severity=severity,
                status=status,
                reviewer=reviewer,
                title="t",
                explanation="e",
            )
        )
    db_session.commit()

    def sources(**params: str) -> set[str]:
        response = client.get("/api/v1/exceptions", params=params)
        assert response.status_code == 200
        return {e["source_id"] for e in response.json()}

    assert sources() == {"1", "2", "3"}
    assert sources(severity="high") == {"1", "3"}
    assert sources(status="open", severity="high") == {"1"}
    assert sources(status="dismissed") == set()
    assert_error_shape(client.get("/api/v1/exceptions", params={"severity": "urgent"}), 422)
