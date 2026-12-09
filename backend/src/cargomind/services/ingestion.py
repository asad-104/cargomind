"""Upload ingestion: streaming size cap, magic bytes, type checks, dedup, enqueue.

Spec AC-01 to AC-08; ADR 0016. A rejected upload stores no file and writes an
`upload_rejected` audit event. A stored PDF that cannot be read is kept as a
`failed` document (AC-06, AC-08) and is not queued.
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from cargomind.adapters.storage.local import LocalStorage
from cargomind.adapters.uploads.images import inspect_image
from cargomind.adapters.uploads.sandbox import run_sandboxed
from cargomind.adapters.uploads.sniff import HEAD_BYTES, detect_file_type
from cargomind.config import Settings
from cargomind.db.enums import DetectedFileType, DocumentStatus
from cargomind.db.models import Document
from cargomind.logging_config import log_event
from cargomind.services import audit, queue
from cargomind.services.errors import (
    AppError,
    ConflictError,
    InsufficientStorageError,
    PayloadTooLargeError,
    UnprocessableError,
    UnsupportedMediaTypeError,
)
from cargomind.services.resource_errors import is_storage_full
from cargomind.services.shipments import document_dict, get_shipment_model

logger = logging.getLogger(__name__)

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_FILENAME_CHARS = 200

_PDF_FAILURES = {
    "encrypted": "unreadable_pdf",
    "malformed": "unreadable_pdf",
    "decompression_limit": "decompression_limit_exceeded",
}


def sanitize_filename(raw: str | None) -> str:
    """Display-only name: no path components, control characters or NUL."""
    if not raw:
        return "upload"
    name = unicodedata.normalize("NFKC", raw)
    name = name.replace("\\", "/").split("/")[-1]
    name = _CONTROL.sub("", name).strip().lstrip(".")
    return name[:MAX_FILENAME_CHARS] or "upload"


@dataclass
class UploadSink:
    """Receives the file body chunk by chunk; enforces the size cap while streaming."""

    storage: LocalStorage
    max_bytes: int
    path: Path = field(init=False)
    _fh: BinaryIO = field(init=False)
    size: int = 0
    head: bytes = b""
    _hash: Any = field(default_factory=hashlib.sha256)
    closed: bool = False

    def __post_init__(self) -> None:
        self.path, self._fh = self.storage.open_temp()

    def write(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.size += len(chunk)
        if self.size > self.max_bytes:
            raise PayloadTooLargeError(f"File exceeds the upload limit of {self.max_bytes} bytes")
        if len(self.head) < HEAD_BYTES:
            self.head += chunk[: HEAD_BYTES - len(self.head)]
        self._hash.update(chunk)
        try:
            self._fh.write(chunk)
        except OSError as exc:
            if is_storage_full(exc):
                raise InsufficientStorageError("The disk is full; the file was not stored") from exc
            raise

    def finish(self) -> str:
        try:
            self._fh.close()
        except OSError as exc:
            self.closed = True
            if is_storage_full(exc):
                raise InsufficientStorageError("The disk is full; the file was not stored") from exc
            raise
        self.closed = True
        return str(self._hash.hexdigest())

    def discard(self) -> None:
        if not self.closed:
            self._fh.close()
            self.closed = True
        self.storage.discard_temp(self.path)


def record_rejection(
    session: Session, shipment_id: str, reason: str, status_code: int, size: int | None = None
) -> None:
    audit.record(
        session,
        "upload_rejected",
        actor="user",
        shipment_id=shipment_id,
        details={"reason": reason, "status_code": status_code, "size_bytes": size},
    )
    session.commit()
    log_event(
        logger, "upload_rejected", shipment_id=shipment_id, reason=reason, status_code=status_code
    )


def _reject(session: Session, sink: UploadSink, shipment_id: str, error: AppError) -> AppError:
    sink.discard()
    record_rejection(session, shipment_id, error.code, error.status_code, sink.size)
    return error


def ingest(
    session: Session,
    settings: Settings,
    storage: LocalStorage,
    shipment_id: str,
    sink: UploadSink,
    original_filename: str | None,
) -> dict[str, Any]:
    """Validate a fully received upload and store it. Raises AppError on rejection."""
    get_shipment_model(session, shipment_id)
    sha256 = sink.finish()
    if sink.size == 0:
        raise _reject(
            session, sink, shipment_id, UnprocessableError("Empty file", code="empty_file")
        )

    detected = detect_file_type(sink.head)
    if detected is None:
        raise _reject(
            session,
            sink,
            shipment_id,
            UnsupportedMediaTypeError(
                "Only PDF, PNG and JPEG files are accepted (detected from file content)"
            ),
        )

    existing = session.scalar(
        select(Document.id).where(Document.shipment_id == shipment_id, Document.sha256 == sha256)
    )
    if existing is not None:
        sink.discard()
        audit.record(
            session,
            "upload_duplicate",
            actor="user",
            shipment_id=shipment_id,
            document_id=existing,
            details={"sha256": sha256},
        )
        session.commit()
        raise ConflictError(
            f"Duplicate of document {existing} in this shipment", code="duplicate_document"
        )

    page_count: int | None = None
    failure_reason: str | None = None
    if detected in (DetectedFileType.png, DetectedFileType.jpeg):
        inspection = inspect_image(sink.path, settings.max_image_pixels)
        if not inspection.ok:
            message = (
                f"Image exceeds the pixel limit of {settings.max_image_pixels}"
                if inspection.reason == "too_many_pixels"
                else "Image file could not be read"
            )
            raise _reject(
                session,
                sink,
                shipment_id,
                UnprocessableError(message, code=inspection.reason or "unreadable_image"),
            )
        page_count = 1
    else:
        outcome = run_sandboxed(
            "cargomind.adapters.uploads.pdf_probe:probe_pdf",
            {
                "path": str(sink.path),
                "max_pages": settings.max_pdf_pages,
                "decompression_limit_bytes": settings.pdf_decompression_limit_bytes,
            },
            timeout_seconds=settings.pdf_parse_timeout_seconds,
            memory_mb=settings.pdf_parse_memory_mb,
        )
        if outcome.status == "timeout":
            failure_reason = "parse_timeout"
        elif outcome.status == "memory_exceeded":
            failure_reason = "parse_memory_exceeded"
        elif outcome.status == "crashed" or outcome.result is None:
            failure_reason = "parse_crashed"
        else:
            probe_status = str(outcome.result.get("status"))
            if probe_status == "too_many_pages":
                raise _reject(
                    session,
                    sink,
                    shipment_id,
                    UnprocessableError(
                        f"PDF exceeds the page limit of {settings.max_pdf_pages}",
                        code="too_many_pages",
                    ),
                )
            if probe_status == "ok":
                page_count = int(outcome.result["pages"])
            else:
                failure_reason = _PDF_FAILURES.get(probe_status, "unreadable_pdf")

    stored_name = storage.commit(sink.path, detected.value)
    try:
        return _record_document(
            session,
            sink,
            shipment_id,
            original_filename,
            stored_name,
            detected,
            sha256,
            page_count,
            failure_reason,
        )
    except BaseException:
        # A database failure (locked, disk full) must not leave an orphan file in storage.
        session.rollback()
        storage.delete(stored_name)
        raise


def _record_document(
    session: Session,
    sink: UploadSink,
    shipment_id: str,
    original_filename: str | None,
    stored_name: str,
    detected: DetectedFileType,
    sha256: str,
    page_count: int | None,
    failure_reason: str | None,
) -> dict[str, Any]:
    document = Document(
        shipment_id=shipment_id,
        original_filename=sanitize_filename(original_filename),
        stored_name=stored_name,
        detected_type=detected,
        size_bytes=sink.size,
        sha256=sha256,
        page_count=page_count,
        status=DocumentStatus.failed if failure_reason else DocumentStatus.queued,
        failure_reason=failure_reason,
    )
    session.add(document)
    session.flush()
    audit.record(
        session,
        "upload_accepted",
        actor="user",
        shipment_id=shipment_id,
        document_id=document.id,
        entity_type="document",
        entity_id=document.id,
        details={
            "detected_type": detected.value,
            "size_bytes": sink.size,
            "sha256": sha256,
            "page_count": page_count,
        },
    )
    if failure_reason:
        audit.record(
            session,
            "document_failed",
            shipment_id=shipment_id,
            document_id=document.id,
            details={"failure_reason": failure_reason},
        )
    else:
        queue.enqueue(session, document.id, shipment_id)
    session.commit()
    log_event(
        logger,
        "upload_accepted",
        shipment_id=shipment_id,
        document_id=document.id,
        detected_type=detected.value,
        size_bytes=sink.size,
        failure_reason=failure_reason,
    )
    return document_dict(document)
