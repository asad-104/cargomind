"""Hostile upload corpus through the real upload path and worker (Phase 6; AC-01 to AC-08, AC-13).

Each generated file (tests/helpers/hostile.py) is uploaded through the API with the worker
running and a fake model. Every case must be rejected at upload, stored as failed with a
reason, or settled by the worker; never an HTTP 500, a hang, or a file outside the storage
root. After the whole corpus the worker is still running and processes a valid document.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cargomind.adapters.model.fake import FakeModelAdapter
from tests.conftest import ClientFactory, SettingsFactory, create_shipment, wait_for
from tests.helpers.fake_model import HonestFake
from tests.helpers.files import make_text_pdf, multipart_body
from tests.helpers.hostile import HostileCase, corpus

pytestmark = [pytest.mark.api, pytest.mark.slow]

CASES = corpus()
SETTLED = {"processed", "failed", "paused"}


def _post(client: TestClient, sid: str, case: HostileCase) -> Any:
    body, ctype = multipart_body(case.filename.encode("utf-8"), case.content)
    body = body.replace(
        b"Content-Type: application/octet-stream", f"Content-Type: {case.content_type}".encode()
    )
    return client.post(
        f"/api/v1/shipments/{sid}/documents", content=body, headers={"Content-Type": ctype}
    )


def test_corpus_has_every_attack_class() -> None:
    attacks = {c.attack for c in CASES}
    assert {
        "truncated",
        "corrupt",
        "magic",
        "oversized image",
        "nesting",
        "compression bomb",
        "path traversal",
        "active content",
    } <= attacks
    assert len({c.id for c in CASES}) == len(CASES)


def test_hostile_corpus_is_rejected_or_fails_safely(
    client_factory: ClientFactory, make_settings: SettingsFactory, tmp_path: Path
) -> None:
    settings = make_settings(
        worker_enabled=True,
        max_upload_bytes=2_000_000,
        pdf_parse_timeout_seconds=15.0,
        pdf_parse_memory_mb=256,
    )
    client = client_factory(settings, model_adapter=FakeModelAdapter(HonestFake()))
    sid = create_shipment(client)
    uploads_dir = settings.uploads_dir.resolve()

    results: dict[str, tuple[str, str | None]] = {}
    accepted: dict[str, str] = {}
    for case in CASES:
        started = time.monotonic()
        response = _post(client, sid, case)
        assert time.monotonic() - started < 60, f"{case.id}: upload took too long"
        assert response.status_code != 500, f"{case.id}: {response.text}"
        if response.status_code == 201:
            doc = response.json()
            if doc["status"] == "failed":
                results[case.id] = ("failed", doc["failure_reason"])
            else:
                assert doc["status"] == "queued", (case.id, doc)
                accepted[case.id] = doc["id"]
        else:
            body = response.json()
            assert set(body) == {"error"}, (case.id, body)
            assert response.status_code in {409, 413, 415, 422}, (case.id, response.status_code)
            results[case.id] = ("rejected", body["error"]["code"])

    def docs() -> dict[str, dict[str, Any]]:
        rows = client.get(f"/api/v1/shipments/{sid}").json()["documents"]
        return {d["id"]: d for d in rows}

    wait_for(lambda: all(docs()[i]["status"] in SETTLED for i in accepted.values()), timeout=240)
    final = docs()
    for case_id, doc_id in accepted.items():
        results[case_id] = ("worker", final[doc_id]["status"])

    # The outcome table (shown with `pytest -s`; summarised in docs/threat-model.md §5).
    for case in CASES:
        print(f"{case.id:34} {case.attack:18} {results[case.id][0]:9} {results[case.id][1]}")

    problems = []
    for case in CASES:
        kind, detail = results[case.id]
        label = "worker" if kind == "worker" else f"{kind}:{detail}"
        if label not in case.allowed:
            problems.append(
                f"{case.id} ({case.attack}): got {kind} {detail}, allowed {sorted(case.allowed)}"
            )
    assert not problems, "\n".join(problems)

    # No accepted document was left paused for a reason other than a model condition.
    for case_id, doc_id in accepted.items():
        assert final[doc_id]["status"] in {"processed", "failed"}, (case_id, final[doc_id])

    # Every stored file sits directly in the storage root under a generated name.
    for path in settings.data_dir.rglob("*"):
        if path.is_file() and path.suffix in {".pdf", ".png", ".jpeg"}:
            assert path.parent.resolve() == uploads_dir, path
            assert len(path.stem) == 32 and path.stem.isalnum(), path
    assert not any(p.is_file() for p in settings.tmp_dir.rglob("*")), "temporary files left"

    # The worker is still alive: health reports it and a valid document is processed.
    health = client.get("/api/v1/health").json()
    assert health["worker"]["state"] == "running", health
    ok = _post(
        client,
        sid,
        HostileCase(
            "valid",
            "control",
            make_text_pdf([["Packing List", "Packages: 2", "Gross Weight: 520.0 kg"]]),
            "valid.pdf",
            "application/pdf",
            frozenset({"worker"}),
        ),
    )
    assert ok.status_code == 201 and ok.json()["status"] == "queued", ok.text
    wait_for(lambda: docs()[ok.json()["id"]]["status"] == "processed", timeout=60)

    # Stored active content is served as a download, never rendered by the browser.
    active = accepted["pdf-javascript-launch-embedded"]
    file_response = client.get(f"/api/v1/documents/{active}/file")
    assert file_response.status_code == 200
    assert file_response.headers["x-content-type-options"] == "nosniff"
    assert file_response.headers["content-type"] == "application/pdf"
