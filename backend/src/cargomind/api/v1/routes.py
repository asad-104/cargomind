"""Routes for /api/v1."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from cargomind.api.deps import ContainerDep, SessionDep
from cargomind.api.v1 import schemas
from cargomind.api.v1.uploads import stream_upload
from cargomind.db.enums import ExceptionStatus, JobStatus, Severity
from cargomind.services import ingestion, jobs, reads, shipments
from cargomind.services.errors import AppError

router = APIRouter(prefix="/api/v1")

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/health", response_model=schemas.HealthOut, tags=["health"])
def health(session: SessionDep, container: ContainerDep) -> dict[str, Any]:
    return reads.health(session, container.worker_status())


# --- Shipments ---


@router.post("/shipments", response_model=schemas.ShipmentOut, status_code=201, tags=["shipments"])
def create_shipment(body: schemas.ShipmentCreate, session: SessionDep) -> dict[str, Any]:
    return shipments.create_shipment(session, body.name, body.reference, body.notes)


@router.get("/shipments", response_model=list[schemas.ShipmentOut], tags=["shipments"])
def list_shipments(
    session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[dict[str, Any]]:
    return shipments.list_shipments(session, limit, offset)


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
        with container.session() as session:
            await run_in_threadpool(
                ingestion.record_rejection,
                session,
                shipment_id,
                exc.code,
                exc.status_code,
                sink.size,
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
    return reads.usage(session, container.settings.model_monthly_token_budget)
