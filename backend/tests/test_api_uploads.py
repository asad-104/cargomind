"""Upload validation through the API (spec AC-01 to AC-08, AC-42)."""

from __future__ import annotations

import re
import secrets
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.requests import Request

from cargomind.adapters.storage.local import LocalStorage
from cargomind.api.v1.uploads import stream_upload
from cargomind.config import Settings
from cargomind.db.models import AuditEvent
from cargomind.services.errors import PayloadTooLargeError
from cargomind.services.ingestion import UploadSink
from tests.conftest import (
    ClientFactory,
    SettingsFactory,
    assert_error_shape,
    create_shipment,
    upload,
)
from tests.helpers.files import (
    make_flate_bomb_pdf,
    make_jpeg,
    make_pdf,
    make_png,
    malformed_pdf,
    multipart_body,
)

pytestmark = pytest.mark.api
STORED = re.compile(r"^[0-9a-f]{32}\.(pdf|png|jpeg)$")


def _stored_files(settings: Settings) -> list[Path]:
    return sorted(p for p in settings.uploads_dir.glob("*") if p.is_file())


def _temp_files(settings: Settings) -> list[Path]:
    return sorted(settings.tmp_dir.glob("*")) if settings.tmp_dir.exists() else []


def _events(session: Session, event_type: str) -> list[AuditEvent]:
    session.expire_all()
    return session.query(AuditEvent).filter_by(event_type=event_type).all()


def test_valid_uploads_are_stored_and_queued(client: TestClient, settings: Settings) -> None:
    sid = create_shipment(client)
    for content, name, ctype, detected, pages in [
        (make_pdf(2), "invoice.pdf", "application/pdf", "pdf", 2),
        (make_png(), "scan.png", "image/png", "png", 1),
        (make_jpeg(), "photo.jpg", "image/jpeg", "jpeg", 1),
    ]:
        response = upload(client, sid, content, name, ctype)
        assert response.status_code == 201, response.text
        doc = response.json()
        assert doc["detected_type"] == detected and doc["page_count"] == pages
        assert doc["status"] == "queued" and doc["original_filename"] == name
    files = _stored_files(settings)
    assert len(files) == 3 and all(STORED.fullmatch(p.name) for p in files)
    assert _temp_files(settings) == []


@pytest.mark.parametrize(
    ("content", "filename", "ctype"),
    [
        (b"GIF89a" + b"\x00" * 100, "image.pdf", "application/pdf"),
        (b"MZ\x90\x00 fake executable", "doc.pdf", "application/pdf"),
        (b"<html><script>alert(1)</script></html>", "page.png", "image/png"),
        (b"PK\x03\x04 zip archive", "archive.jpeg", "image/jpeg"),
    ],
)
def test_wrong_magic_bytes_rejected_415(
    client: TestClient,
    settings: Settings,
    db_session: Session,
    content: bytes,
    filename: str,
    ctype: str,
) -> None:  # AC-01
    sid = create_shipment(client)
    response = upload(client, sid, content, filename, ctype)
    assert_error_shape(response, 415, "unsupported_media_type")
    assert _stored_files(settings) == [] and _temp_files(settings) == []
    (event,) = _events(db_session, "upload_rejected")
    assert event.shipment_id == sid and event.details["status_code"] == 415


def test_renamed_png_detected_by_bytes(client: TestClient) -> None:  # AC-02
    sid = create_shipment(client)
    response = upload(client, sid, make_png(), "renamed.pdf", "application/pdf")
    assert response.status_code == 201
    assert response.json()["detected_type"] == "png"


def test_oversized_upload_rejected_413(
    client: TestClient, settings: Settings, db_session: Session
) -> None:  # AC-03
    sid = create_shipment(client)
    big = b"%PDF-1.7\n" + b"0" * (settings.max_upload_bytes + 10)
    response = upload(client, sid, big)
    assert_error_shape(response, 413, "payload_too_large")
    assert _stored_files(settings) == [] and _temp_files(settings) == []
    assert _events(db_session, "upload_rejected")[0].details["status_code"] == 413


def test_oversized_without_content_length_rejected_while_streaming(
    client: TestClient, settings: Settings
) -> None:  # AC-03 (chunked body)
    sid = create_shipment(client)
    body, ctype = multipart_body(b"x.pdf", b"%PDF-1.7\n" + b"0" * (settings.max_upload_bytes + 10))

    def chunks() -> Any:
        for i in range(0, len(body), 8192):
            yield body[i : i + 8192]

    response = client.post(
        f"/api/v1/shipments/{sid}/documents", content=chunks(), headers={"Content-Type": ctype}
    )
    assert_error_shape(response, 413, "payload_too_large")
    assert _stored_files(settings) == [] and _temp_files(settings) == []


@pytest.mark.anyio
async def test_stream_stops_reading_at_the_cap(tmp_path: Path) -> None:  # AC-03 (not buffered)
    max_bytes = 100_000
    body, ctype = multipart_body(b"x.pdf", b"%PDF-" + b"0" * (max_bytes * 10))
    chunk_size = 4096
    chunks = [body[i : i + chunk_size] for i in range(0, len(body), chunk_size)]
    consumed = 0

    async def receive() -> dict[str, Any]:
        nonlocal consumed
        chunk = chunks[consumed]
        consumed += 1
        return {"type": "http.request", "body": chunk, "more_body": consumed < len(chunks)}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/",
        "headers": [(b"content-type", ctype.encode())],
        "query_string": b"",
    }
    sink = UploadSink(LocalStorage(tmp_path / "u", tmp_path / "t"), max_bytes)
    with pytest.raises(PayloadTooLargeError):
        await stream_upload(Request(scope, receive), sink, max_bytes)
    sink.discard()
    assert consumed * chunk_size < max_bytes * 1.2  # stopped near the cap, not at the end
    assert consumed < len(chunks) / 5


def test_pdf_page_limit_rejected_422(client: TestClient, settings: Settings) -> None:  # AC-04
    sid = create_shipment(client)
    response = upload(client, sid, make_pdf(settings.max_pdf_pages + 1))
    assert_error_shape(response, 422, "too_many_pages")
    assert _stored_files(settings) == []


def test_image_pixel_limit_rejected_422(client: TestClient, settings: Settings) -> None:  # AC-05
    sid = create_shipment(client)
    response = upload(client, sid, make_png(1200, 1000, mode="1"), "big.png", "image/png")
    assert_error_shape(response, 422, "too_many_pixels")
    assert _stored_files(settings) == []


@pytest.mark.parametrize(
    ("overrides", "content", "reason"),
    [
        (
            {"pdf_decompression_limit_bytes": 1_000_000},
            make_flate_bomb_pdf(3_000_000),
            "decompression_limit_exceeded",
        ),
        ({"pdf_parse_timeout_seconds": 0.001}, make_pdf(1), "parse_timeout"),
        ({"pdf_parse_memory_mb": 5}, make_pdf(1), "parse_memory_exceeded"),
    ],
)
def test_pdf_resource_limits_mark_document_failed(
    client_factory: ClientFactory,
    make_settings: SettingsFactory,
    overrides: dict[str, Any],
    content: bytes,
    reason: str,
) -> None:  # AC-06
    settings = make_settings(**overrides)
    client = client_factory(settings)
    sid = create_shipment(client)
    response = upload(client, sid, content)
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "failed"
    assert response.json()["failure_reason"] == reason
    # The service keeps working: the next upload is handled normally.
    ok = upload(client, sid, make_png(), "next.png", "image/png")
    assert ok.status_code == 201 and ok.json()["status"] == "queued"


@pytest.mark.parametrize(
    "raw_name",
    [
        b"../../../../etc/passwd.pdf",
        b"..\\..\\evil.pdf",
        b"/abs/path.pdf",
        b"nul\x00byte.pdf",
        b"ctrl\x01\x1fchars.pdf",
        b"....pdf",
    ],
)
def test_path_traversal_names_never_reach_storage(
    client: TestClient, settings: Settings, tmp_path: Path, raw_name: bytes
) -> None:  # AC-07
    sid = create_shipment(client)
    before = {p for p in tmp_path.rglob("*")}
    body, ctype = multipart_body(raw_name, make_pdf(1, text=raw_name.hex()))
    response = client.post(
        f"/api/v1/shipments/{sid}/documents", content=body, headers={"Content-Type": ctype}
    )
    assert response.status_code == 201, response.text
    name = response.json()["original_filename"]
    assert not any(c in name for c in ("/", "\\", "\x00", "\x01", "\x1f")) and ".." not in name[:2]
    new = {p for p in tmp_path.rglob("*")} - before
    new_files = [p for p in new if p.is_file()]
    assert len(new_files) == 1 and new_files[0].parent == settings.uploads_dir.resolve()
    assert STORED.fullmatch(new_files[0].name)


@pytest.mark.parametrize(
    "content",
    [make_pdf(1, encrypt_password=secrets.token_hex(16)), malformed_pdf()],
    ids=["encrypted", "malformed"],
)
def test_unreadable_pdf_marked_failed_others_continue(
    client: TestClient, content: bytes
) -> None:  # AC-08
    sid = create_shipment(client)
    bad = upload(client, sid, content, "bad.pdf")
    assert bad.status_code == 201
    assert bad.json()["status"] == "failed" and bad.json()["failure_reason"] == "unreadable_pdf"
    good = upload(client, sid, make_pdf(1, text="second"), "good.pdf")
    assert good.status_code == 201 and good.json()["status"] == "queued"


def test_duplicate_within_shipment_not_stored_twice(
    client: TestClient, settings: Settings, db_session: Session
) -> None:
    sid = create_shipment(client)
    content = make_pdf(1)
    first = upload(client, sid, content)
    assert first.status_code == 201
    second = upload(client, sid, content, "copy.pdf")
    assert_error_shape(second, 409, "duplicate_document")
    assert first.json()["id"] in second.json()["error"]["message"]
    assert len(_stored_files(settings)) == 1
    assert len(_events(db_session, "upload_duplicate")) == 1
    other = create_shipment(client, "other")
    assert upload(client, other, content).status_code == 201  # dedup is per shipment


def test_upload_audit_events(client: TestClient, db_session: Session) -> None:  # AC-42
    sid = create_shipment(client)
    doc_id = upload(client, sid, make_pdf(1)).json()["id"]
    (accepted,) = _events(db_session, "upload_accepted")
    assert accepted.document_id == doc_id and accepted.shipment_id == sid
    assert set(accepted.details) == {"detected_type", "size_bytes", "sha256", "page_count"}
    (enqueued,) = _events(db_session, "job_enqueued")
    assert enqueued.document_id == doc_id


def test_upload_to_unknown_shipment_404(client: TestClient) -> None:
    assert_error_shape(upload(client, "0" * 32, make_pdf(1)), 404, "not_found")


@pytest.mark.parametrize(
    ("body", "ctype"),
    [(b"plain", "text/plain"), (b"--x\r\n\r\n--x--\r\n", "multipart/form-data; boundary=x")],
)
def test_invalid_upload_bodies_422(client: TestClient, body: bytes, ctype: str) -> None:
    sid = create_shipment(client)
    response = client.post(
        f"/api/v1/shipments/{sid}/documents", content=body, headers={"Content-Type": ctype}
    )
    assert_error_shape(response, 422, "invalid_upload")


def test_document_metadata_and_file_download(client: TestClient) -> None:
    sid = create_shipment(client)
    content = make_pdf(1)
    doc = upload(client, sid, content).json()
    meta = client.get(f"/api/v1/documents/{doc['id']}")
    assert meta.status_code == 200 and meta.json()["sha256"] == doc["sha256"]
    file = client.get(f"/api/v1/documents/{doc['id']}/file")
    assert file.status_code == 200 and file.content == content
    assert file.headers["content-type"] == "application/pdf"
    assert file.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in file.headers["content-security-policy"]
    assert_error_shape(client.get(f"/api/v1/documents/{'0' * 32}/file"), 404)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
