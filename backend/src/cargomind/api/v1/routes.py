"""Routes for /api/v1."""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from sqlalchemy.exc import SQLAlchemyError

from cargomind.api.deps import ContainerDep, SessionDep
from cargomind.api.v1 import schemas
from cargomind.api.v1.uploads import stream_upload
from cargomind.db.enums import (
    DocumentStatus,
    ExceptionStatus,
    JobStatus,
    Severity,
    ShipmentStatus,
)
from cargomind.logging_config import log_event
from cargomind.services import (
    export,
    fields,
    ingestion,
    inspection,
    jobs,
    reads,
    review,
    shipments,
    summaries,
    thumbnails,
    triage,
    worklists,
)
from cargomind.services.errors import AppError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/health", response_model=schemas.HealthOut, tags=["health"])
def health(session: SessionDep, container: ContainerDep) -> dict[str, Any]:
    return reads.health(session, container.worker_status(), container.model_status)


# --- Shipments ---


@router.post("/shipments", response_model=schemas.ShipmentOut, status_code=201, tags=["shipments"])
def create_shipment(body: schemas.ShipmentCreate, session: SessionDep) -> dict[str, Any]:
    return shipments.create_shipment(session, body.name, body.reference, body.notes)


@router.get("/shipments", response_model=list[schemas.ShipmentOut], tags=["shipments"])
def list_shipments(
    session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[dict[str, Any]]:
    return shipments.list_shipments(session, limit, offset)


@router.get("/shipment-summaries", response_model=schemas.ShipmentSummaryPage, tags=["shipments"])
def list_shipment_summaries(
    session: SessionDep,
    status: ShipmentStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Shipments with document counts, open exceptions and last activity (read-only)."""
    return summaries.shipment_summaries(session, status, q, limit, offset)


@router.get(
    "/shipments/{shipment_id}/summary",
    response_model=schemas.ShipmentSummaryOut,
    tags=["shipments"],
)
def get_shipment_summary(shipment_id: str, session: SessionDep) -> dict[str, Any]:
    return summaries.shipment_summary(session, shipment_id)


@router.get(
    "/shipments/{shipment_id}/queue", response_model=schemas.ShipmentQueueOut, tags=["jobs"]
)
def get_shipment_queue(
    shipment_id: str, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    """Each document's newest job, place in the queue and estimated wait (read-only)."""
    return summaries.shipment_queue(
        session, container.settings, container.worker_status(), shipment_id
    )


@router.get("/shipments/{shipment_id}", response_model=schemas.ShipmentOut, tags=["shipments"])
def get_shipment(shipment_id: str, session: SessionDep) -> dict[str, Any]:
    return shipments.get_shipment(session, shipment_id)


@router.patch("/shipments/{shipment_id}", response_model=schemas.ShipmentOut, tags=["shipments"])
def update_shipment(
    shipment_id: str, body: schemas.ShipmentUpdate, session: SessionDep
) -> dict[str, Any]:
    return shipments.update_shipment(session, shipment_id, body.model_dump(exclude_unset=True))


@router.delete(
    "/shipments/{shipment_id}", response_model=schemas.ShipmentDeleted, tags=["shipments"]
)
def delete_shipment(
    shipment_id: str, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    return shipments.delete_shipment(session, container.storage, shipment_id)


# --- Documents ---


@router.post(
    "/shipments/{shipment_id}/documents",
    response_model=schemas.DocumentOut,
    status_code=201,
    tags=["documents"],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def upload_document(
    shipment_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    settings = container.settings
    with container.session() as session:
        await run_in_threadpool(shipments.get_shipment_model, session, shipment_id)
    sink = ingestion.UploadSink(container.storage, settings.max_upload_bytes)
    try:
        parsed = await stream_upload(request, sink, settings.max_upload_bytes)
    except AppError as exc:
        sink.discard()
        try:
            with container.session() as session:
                await run_in_threadpool(
                    ingestion.record_rejection,
                    session,
                    shipment_id,
                    exc.code,
                    exc.status_code,
                    sink.size,
                )
        except SQLAlchemyError as audit_exc:
            # The rejection still reaches the client when its audit row cannot be written
            # (a full disk or a locked database); the log records that the event is missing.
            log_event(
                logger,
                "audit_write_failed",
                logging.ERROR,
                event_type="upload_rejected",
                error_type=type(audit_exc).__name__,
            )
        raise

    def _ingest() -> dict[str, Any]:
        with container.session() as session:
            return ingestion.ingest(
                session, settings, container.storage, shipment_id, sink, parsed.filename
            )

    try:
        document = await run_in_threadpool(_ingest)
    finally:
        if sink.path.exists():
            sink.discard()
    if document["status"] == "queued":
        container.notify_job_enqueued()
    return document


@router.get(
    "/documents/{document_id}/pages/{page}/thumbnail",
    tags=["documents"],
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, 304: {"description": "Not modified"}},
)
def get_page_thumbnail(
    document_id: str, page: int, request: Request, session: SessionDep, container: ContainerDep
) -> Response:
    """A small PNG of one page, rendered in the sandbox (AC-88). Read-only."""
    thumb = thumbnails.page_thumbnail(
        session, container.storage, container.settings, document_id, page
    )
    headers = {
        "ETag": thumb.etag,
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'",
    }
    if request.headers.get("if-none-match") == thumb.etag:
        return Response(status_code=304, headers=headers)
    return Response(content=thumb.png, media_type="image/png", headers=headers)


@router.get(
    "/documents/{document_id}/pages/{page}/image",
    tags=["documents"],
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, 304: {"description": "Not modified"}},
)
def get_page_image(
    document_id: str,
    page: int,
    request: Request,
    session: SessionDep,
    container: ContainerDep,
    width: int = 1200,
) -> Response:
    """A page as a PNG at one of the allowed widths, rendered in the sandbox (AC-91)."""
    image = inspection.page_image(
        session, container.storage, container.settings, document_id, page, width
    )
    headers = {
        "ETag": image.etag,
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'",
    }
    if request.headers.get("if-none-match") == image.etag:
        return Response(status_code=304, headers=headers)
    return Response(content=image.png, media_type="image/png", headers=headers)


@router.get(
    "/documents/{document_id}/pages",
    response_model=schemas.DocumentPagesOut,
    tags=["documents"],
)
def get_document_pages(
    document_id: str, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    """Per-page source, size, field count and extraction failure (AC-91). Read-only."""
    return inspection.document_pages(session, container.storage, container.settings, document_id)


@router.get(
    "/documents/{document_id}/pages/{page}/text",
    response_model=schemas.PageTextOut,
    tags=["documents"],
)
def get_page_text(document_id: str, page: int, session: SessionDep) -> dict[str, Any]:
    """The stored page text the pipeline used, for the evidence text view (AC-92)."""
    return inspection.page_text(session, document_id, page)


@router.get("/documents/{document_id}", response_model=schemas.DocumentOut, tags=["documents"])
def get_document(document_id: str, session: SessionDep) -> dict[str, Any]:
    return reads.get_document(session, document_id)


@router.get(
    "/documents/{document_id}/file",
    tags=["documents"],
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}}}},
)
def get_document_file(
    document_id: str, session: SessionDep, container: ContainerDep
) -> FileResponse:
    path, media_type, stored_name = reads.document_file(session, container.storage, document_id)
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{stored_name}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "no-store",
        },
    )


# --- Jobs and queue ---


@router.get("/jobs", response_model=list[schemas.JobOut], tags=["jobs"])
def list_jobs(
    session: SessionDep, status: JobStatus | None = None, limit: Limit = 50, offset: Offset = 0
) -> list[dict[str, Any]]:
    return jobs.list_jobs(session, status, limit, offset)


@router.get("/jobs/{job_id}", response_model=schemas.JobOut, tags=["jobs"])
def get_job(job_id: str, session: SessionDep) -> dict[str, Any]:
    return jobs.get_job(session, job_id)


@router.post("/jobs/{job_id}/cancel", response_model=schemas.JobOut, tags=["jobs"])
def cancel_job(job_id: str, session: SessionDep) -> dict[str, Any]:
    return jobs.cancel_job(session, job_id)


@router.get("/queue", response_model=schemas.QueueOut, tags=["jobs"])
def get_queue(session: SessionDep, container: ContainerDep) -> dict[str, Any]:
    return jobs.queue_overview(session, container.worker_status())


# --- Exceptions ---


@router.get("/exceptions", response_model=list[schemas.ExceptionOut], tags=["exceptions"])
def list_exceptions(
    session: SessionDep,
    status: ExceptionStatus | None = None,
    severity: Severity | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> list[dict[str, Any]]:
    return reads.list_exceptions(session, status, severity, limit, offset)


# --- Usage ---


@router.get("/usage", response_model=schemas.UsageOut, tags=["usage"])
def get_usage(session: SessionDep, container: ContainerDep) -> dict[str, Any]:
    data = reads.usage(container.ledger, container.settings.model_monthly_token_budget)
    data["models_today"] = reads.models_today(session, container.ledger, container.settings)
    return data


# --- Fields and review (AC-39, AC-40, AC-74) ---


@router.get(
    "/documents/{document_id}/fields", response_model=list[schemas.FieldOut], tags=["fields"]
)
def list_document_fields(document_id: str, session: SessionDep) -> list[dict[str, Any]]:
    return fields.document_fields(session, document_id)


@router.get("/fields/{field_id}/evidence", response_model=schemas.FieldEvidenceOut, tags=["fields"])
def get_field_evidence(
    field_id: str, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    """Boxes of the field's verified excerpt on its cited page, or none with a reason."""
    return inspection.field_evidence(session, container.storage, container.settings, field_id)


@router.get(
    "/fields/{field_id}/history", response_model=list[schemas.FieldHistoryOut], tags=["fields"]
)
def get_field_history(field_id: str, session: SessionDep) -> list[dict[str, Any]]:
    """The field's review actions, oldest first (AC-93). Read-only."""
    return inspection.field_history(session, field_id)


@router.get("/fields/{field_id}", response_model=schemas.FieldOut, tags=["fields"])
def get_field(field_id: str, session: SessionDep) -> dict[str, Any]:
    return fields.get_field(session, field_id)


@router.post("/fields/{field_id}/review", response_model=schemas.FieldOut, tags=["review"])
def review_field(field_id: str, body: schemas.FieldReview, session: SessionDep) -> dict[str, Any]:
    return review.review_field(session, field_id, body.reviewer, body.action, body.value, body.note)


# --- Shipment results ---


@router.get(
    "/shipments/{shipment_id}/exceptions",
    response_model=list[schemas.ExceptionOut],
    tags=["exceptions"],
)
def list_shipment_exceptions(shipment_id: str, session: SessionDep) -> list[dict[str, Any]]:
    return fields.shipment_exceptions(session, shipment_id)


@router.get(
    "/shipments/{shipment_id}/validations",
    response_model=list[schemas.ValidationOut],
    tags=["results"],
)
def list_validations(shipment_id: str, session: SessionDep) -> list[dict[str, Any]]:
    return fields.shipment_validations(session, shipment_id)


@router.get(
    "/shipments/{shipment_id}/reconciliation",
    response_model=list[schemas.ReconciliationOut],
    tags=["results"],
)
def list_reconciliation(shipment_id: str, session: SessionDep) -> list[dict[str, Any]]:
    return fields.shipment_reconciliation(session, shipment_id)


# --- Review triage, read-only (AC-94 to AC-96; ADR 0039) ---


@router.get(
    "/shipments/{shipment_id}/reconciliation-matrix",
    response_model=schemas.ReconciliationMatrixOut,
    tags=["results"],
)
def get_reconciliation_matrix(shipment_id: str, session: SessionDep) -> dict[str, Any]:
    """Compared fields x documents, each row with its worst pair status and every pair."""
    return triage.reconciliation_matrix(session, shipment_id)


@router.get("/exception-rows", response_model=schemas.ExceptionRowsOut, tags=["exceptions"])
def list_exception_rows(
    session: SessionDep,
    shipment_id: str | None = None,
    status: Annotated[list[ExceptionStatus] | None, Query()] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Exceptions with kind, fields, documents and shipment; worst and oldest first."""
    return triage.exception_rows(
        session, shipment_id, status or [], severity or [], q, limit, offset
    )


@router.get(
    "/exceptions/{exception_id}/detail",
    response_model=schemas.ExceptionDetailOut,
    tags=["exceptions"],
)
def get_exception_detail(exception_id: str, session: SessionDep) -> dict[str, Any]:
    """The exception, the stored result behind it (as it is now) and its lifecycle."""
    return triage.exception_detail(session, exception_id)


@router.get(
    "/shipments/{shipment_id}/approval",
    response_model=schemas.ApprovalStateOut,
    tags=["review"],
)
def get_approval_state(shipment_id: str, session: SessionDep) -> dict[str, Any]:
    """Whether approval would succeed now, and every reason it would not."""
    return triage.approval_state(session, shipment_id)


# --- Exception lifecycle and approval (AC-37, AC-41) ---


@router.post(
    "/exceptions/{exception_id}/review", response_model=schemas.ExceptionOut, tags=["review"]
)
def review_exception(
    exception_id: str, body: schemas.ExceptionReview, session: SessionDep
) -> dict[str, Any]:
    return review.review_exception(
        session, exception_id, body.reviewer, body.status, body.note, body.reason
    )


@router.post(
    "/shipments/{shipment_id}/approve", response_model=schemas.ShipmentOut, tags=["review"]
)
def approve_shipment(
    shipment_id: str, body: schemas.ShipmentApprove, session: SessionDep
) -> dict[str, Any]:
    return review.approve_shipment(session, shipment_id, body.reviewer, body.note)


# --- Reprocess and delete (AC-11, AC-71, AC-72) ---


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=schemas.JobOut,
    status_code=202,
    tags=["documents"],
)
def reprocess_document(
    document_id: str, body: schemas.ReprocessRequest, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    job = review.reprocess_document(session, document_id, body.reviewer, body.force_ocr)
    container.notify_job_enqueued()
    return job


@router.delete(
    "/documents/{document_id}", response_model=schemas.DocumentDeleted, tags=["documents"]
)
def delete_document(
    document_id: str, body: schemas.DocumentDelete, session: SessionDep, container: ContainerDep
) -> dict[str, Any]:
    return review.delete_document(
        session, container.storage, document_id, body.reviewer, body.reason
    )


# --- Audit and export (AC-42, AC-45 to AC-47) ---


@router.get("/shipments/{shipment_id}/audit", response_model=schemas.AuditPage, tags=["audit"])
def shipment_audit(
    shipment_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> dict[str, Any]:
    return review.list_audit(session, shipment_id, limit, offset)


@router.get("/audit", response_model=schemas.AuditPage, tags=["audit"])
def recent_audit(session: SessionDep, limit: Limit = 50, offset: Offset = 0) -> dict[str, Any]:
    """Global audit feed, newest first (AC-86). Read-only."""
    return review.list_recent_audit(session, limit, offset)


@router.get("/activity", response_model=schemas.ActivityOut, tags=["audit"])
def list_activity(
    session: SessionDep,
    shipment_id: str | None = None,
    event_type: Annotated[list[str] | None, Query(max_length=64)] = None,
    actor: Annotated[list[str] | None, Query(max_length=100)] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Audit events, newest first, filtered by type and actor, with facet counts (AC-97)."""
    return worklists.activity(session, shipment_id, event_type or [], actor or [], limit, offset)


@router.get("/document-rows", response_model=schemas.DocumentRowsOut, tags=["documents"])
def list_document_rows(
    session: SessionDep,
    status: Annotated[list[DocumentStatus] | None, Query()] = None,
    doc_type: Annotated[list[str] | None, Query(max_length=64)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Every document across shipments with status, type, pages and review counts (AC-98)."""
    return worklists.document_rows(session, status or [], doc_type or [], q, limit, offset)


@router.get("/review-queue", response_model=schemas.ReviewQueueOut, tags=["review"])
def get_review_queue(
    session: SessionDep,
    kind: Annotated[list[str] | None, Query(max_length=32)] = None,
    shipment_id: str | None = None,
    limit: Limit = 100,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Everything that needs a person across shipments, most urgent first (AC-99)."""
    return worklists.review_queue(session, kind or [], shipment_id, limit, offset)


@router.get("/overview", response_model=schemas.OverviewOut, tags=["overview"])
def get_overview(session: SessionDep) -> dict[str, Any]:
    """Workspace counts for Home (AC-87). Read-only."""
    return reads.overview(session)


@router.get(
    "/shipments/{shipment_id}/export",
    tags=["export"],
    response_class=Response,
    responses={200: {"content": {"application/json": {}, "text/csv": {}}}},
)
def export_shipment(
    shipment_id: str, session: SessionDep, format: Literal["json", "csv"] = "json"
) -> Response:
    if format == "csv":
        body, media, ext = export.export_csv(session, shipment_id), "text/csv; charset=utf-8", "csv"
    else:
        body, media, ext = export.export_json(session, shipment_id), "application/json", "json"
    return Response(
        content=body,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="shipment-{shipment_id}.{ext}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
