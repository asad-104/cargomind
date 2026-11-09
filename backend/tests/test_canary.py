"""Canary tests: no secret or document text in logs, audit, errors (AC-44, AC-58, AC-61).

All canary values are generated at runtime per test, so the repository holds no
secret-looking literals. The API key canary is injected through Settings; the
document-text canary is written into a generated PDF and its filename.
"""

from __future__ import annotations

import io
import json
import logging
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from cargomind.db.models import AuditEvent
from cargomind.logging_config import REDACTED, configure_logging
from tests.conftest import ClientFactory, SettingsFactory, create_shipment, upload, wait_for
from tests.helpers.files import make_pdf

pytestmark = pytest.mark.api


@dataclass(frozen=True)
class Canaries:
    api_key: str
    document_text: str


def new_canary(prefix: str = "canary-") -> str:
    return prefix + secrets.token_hex(16)


@pytest.fixture
def canaries() -> Canaries:
    # Document text uses letters and digits only, so it survives PDF encoding unchanged.
    return Canaries(api_key=new_canary(), document_text=new_canary("canarydoc"))


@pytest.fixture
def log_buffer(canaries: Canaries) -> Iterator[io.StringIO]:
    buf = io.StringIO()
    handler = configure_logging("DEBUG", [canaries.api_key], stream=buf)
    yield buf
    logging.getLogger().removeHandler(handler)


def _leaky_route(api_key: str) -> Callable[[FastAPI], None]:
    def configure(app: FastAPI) -> None:
        async def leak() -> None:
            logging.getLogger("cargomind.test").error("about to fail with key %s", api_key)
            raise RuntimeError(f"failure that mentions {api_key}")

        app.add_api_route("/api/v1/_test/leak", leak, methods=["GET"])

    return configure


def test_no_secret_or_document_text_leaks(
    client_factory: ClientFactory,
    make_settings: SettingsFactory,
    db_session: Session,
    log_buffer: io.StringIO,
    canaries: Canaries,
) -> None:
    key, doc_text = canaries.api_key, canaries.document_text
    settings = make_settings(mistral_api_key=key, worker_enabled=True)
    assert settings.mistral_api_key is not None
    assert settings.mistral_api_key.get_secret_value() == key
    client = client_factory(
        settings, raise_server_exceptions=False, configure_app=_leaky_route(key)
    )
    sid = create_shipment(client)
    pdf = make_pdf(1, text=doc_text)
    assert doc_text.encode() in pdf
    doc = upload(client, sid, pdf, f"{doc_text}.pdf").json()
    wait_for(lambda: client.get(f"/api/v1/documents/{doc['id']}").json()["status"] == "paused")
    responses = [
        client.get(f"/api/v1/shipments/{sid}"),
        client.get("/api/v1/health"),
        client.get("/api/v1/queue"),
        client.get("/api/v1/usage"),
        client.get("/api/v1/nope"),
        client.post("/api/v1/shipments", json={"bad": key}),
        client.get("/api/v1/_test/leak"),
    ]
    assert responses[-1].status_code == 500

    # Logs: neither the key nor document text appears; the leak attempt was redacted.
    logs = log_buffer.getvalue()
    assert logs, "expected log output"
    assert key not in logs
    assert doc_text not in logs
    assert REDACTED in logs

    # Error responses (and all other responses) never contain the key.
    for response in responses:
        assert key not in response.text

    # Audit events contain neither the key nor document text.
    db_session.expire_all()
    audit_dump = json.dumps(
        [(e.event_type, e.details) for e in db_session.query(AuditEvent).all()], default=str
    )
    assert key not in audit_dump
    assert doc_text not in audit_dump

    # Exports (AC-45/46) do not exist until Phase 3; the same canary check is added then.

    # AC-58: API lines carry request_id; worker lines carry job_id.
    lines = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
    api_lines = [line for line in lines if line.get("event") == "http_request"]
    worker_lines = [line for line in lines if line.get("event") in {"job_started", "job_paused"}]
    assert api_lines and all("request_id" in line for line in api_lines)
    assert worker_lines and all("job_id" in line for line in worker_lines)
