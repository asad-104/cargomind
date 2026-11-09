"""Canary tests: no secret or document text in logs, audit, errors (AC-44, AC-58, AC-61)."""

from __future__ import annotations

import io
import json
import logging
import secrets
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from cargomind.db.models import AuditEvent
from cargomind.logging_config import configure_logging
from tests.conftest import ClientFactory, SettingsFactory, create_shipment, upload, wait_for
from tests.helpers.files import make_pdf

pytestmark = pytest.mark.api

# Generated per run so no static key-like string exists in the repo.
KEY_CANARY = "canary-" + secrets.token_hex(12)
DOC_CANARY = "CANARYDOCUMENTTEXT4242"


@pytest.fixture
def log_buffer() -> Iterator[io.StringIO]:
    buf = io.StringIO()
    handler = configure_logging("DEBUG", [KEY_CANARY], stream=buf)
    yield buf
    logging.getLogger().removeHandler(handler)


def _leaky_route(app: FastAPI) -> None:
    async def leak() -> None:
        logging.getLogger("cargomind.test").error("about to fail with key %s", KEY_CANARY)
        raise RuntimeError(f"failure that mentions {KEY_CANARY}")

    app.add_api_route("/api/v1/_test/leak", leak, methods=["GET"])


def test_no_secret_or_document_text_leaks(
    client_factory: ClientFactory,
    make_settings: SettingsFactory,
    db_session: Session,
    log_buffer: io.StringIO,
) -> None:
    settings = make_settings(mistral_api_key=KEY_CANARY, worker_enabled=True)
    client = client_factory(settings, raise_server_exceptions=False, configure_app=_leaky_route)
    sid = create_shipment(client)
    pdf = make_pdf(1, text=DOC_CANARY)
    assert DOC_CANARY.encode() in pdf
    doc = upload(client, sid, pdf, f"{DOC_CANARY}.pdf").json()
    wait_for(lambda: client.get(f"/api/v1/documents/{doc['id']}").json()["status"] == "paused")
    responses = [
        client.get(f"/api/v1/shipments/{sid}"),
        client.get("/api/v1/health"),
        client.get("/api/v1/queue"),
        client.get("/api/v1/usage"),
        client.get("/api/v1/nope"),
        client.post("/api/v1/shipments", json={"bad": KEY_CANARY}),
        client.get("/api/v1/_test/leak"),
    ]
    assert responses[-1].status_code == 500

    logs = log_buffer.getvalue()
    assert logs, "expected log output"
    assert KEY_CANARY not in logs
    assert DOC_CANARY not in logs
    for response in responses:
        assert KEY_CANARY not in response.text
    db_session.expire_all()
    audit_dump = json.dumps(
        [(e.event_type, e.details) for e in db_session.query(AuditEvent).all()], default=str
    )
    assert KEY_CANARY not in audit_dump and DOC_CANARY not in audit_dump

    # AC-58: API lines carry request_id; worker lines carry job_id.
    lines = [json.loads(line) for line in logs.splitlines() if line.startswith("{")]
    api_lines = [line for line in lines if line.get("event") == "http_request"]
    worker_lines = [line for line in lines if line.get("event") in {"job_started", "job_paused"}]
    assert api_lines and all("request_id" in line for line in api_lines)
    assert worker_lines and all("job_id" in line for line in worker_lines)
