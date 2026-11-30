"""Read models: documents, exceptions, usage and health (spec AC-59, AC-60, AC-64, AC-70)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import cargomind
from cargomind.adapters.storage.local import LocalStorage
from cargomind.config import Settings
from cargomind.db.enums import (
    ExceptionStatus,
    FieldKind,
    JobStatus,
    ReconciliationStatus,
    ReviewStatus,
    Severity,
)
from cargomind.db.models import (
    Document,
    ExtractedField,
    ModelCall,
    ProcessingJob,
    ReconciliationResult,
    Shipment,
    ShipmentException,
)
from cargomind.services import quota, usage_ledger
from cargomind.services.container import WorkerStatus
from cargomind.services.errors import NotFoundError
from cargomind.services.fields import exception_dict
from cargomind.services.shipments import document_dict
from cargomind.services.versions import PIPELINE_VERSION

MEDIA_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}


def get_document(session: Session, document_id: str) -> dict[str, Any]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    return document_dict(doc)


def document_file(
    session: Session, storage: LocalStorage, document_id: str
) -> tuple[Path, str, str]:
    doc = session.get(Document, document_id)
    if doc is None:
        raise NotFoundError("Document not found")
    path = storage.path_for(doc.stored_name)
    if not path.exists():
        raise NotFoundError("Document file not found", code="file_missing")
    return path, MEDIA_TYPES[doc.detected_type.value], doc.stored_name


def list_exceptions(
    session: Session,
    status: ExceptionStatus | None,
    severity: Severity | None,
    limit: int,
    offset: int,
) -> list[dict[str, Any]]:
    stmt = select(ShipmentException).order_by(
        ShipmentException.created_at.desc(), ShipmentException.id
    )
    if status is not None:
        stmt = stmt.where(ShipmentException.status == status)
    if severity is not None:
        stmt = stmt.where(ShipmentException.severity == severity)
    return [exception_dict(e) for e in session.scalars(stmt.limit(limit).offset(offset))]


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end


def _totals(t: usage_ledger.SourceTotals) -> dict[str, int]:
    return {
        "requests": t.requests,
        "input_tokens": t.input_tokens,
        "output_tokens": t.output_tokens,
        "total_tokens": t.input_tokens + t.output_tokens,
    }


def usage(
    ledger: usage_ledger.UsageLedger, monthly_budget: int, now: datetime | None = None
) -> dict[str, Any]:
    """This month's model use from the shared usage ledger (ADR 0041): every source, with an
    app vs evaluation breakdown. No rows → zeros."""
    start, end = _month_bounds(now or datetime.now(UTC))
    kinds = ledger.totals_by_kind(start, end)
    requests = sum(t.requests for t in kinds.values())
    input_tokens = sum(t.input_tokens for t in kinds.values())
    output_tokens = sum(t.output_tokens for t in kinds.values())
    total = input_tokens + output_tokens
    return {
        "period_start": start,
        "period_end": end,
        "requests": requests,
        "requests_with_unknown_usage": sum(t.unknown_usage for t in kinds.values()),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total,
        "monthly_token_budget": monthly_budget,
        "budget_remaining": max(monthly_budget - total, 0),
        "by_source": {kind: _totals(t) for kind, t in kinds.items()},
        "evaluation_runs": ledger.evaluation_runs(start, end),
        "source": "usage_ledger",
    }


def output_counts(session: Session, model: str, since: datetime) -> dict[str, int]:
    """Extraction output validity for one model since `since` (ADR 0029): first attempts
    split into valid as returned, valid after an allowlisted repair, and invalid; plus the
    number of retry calls (attempt > 1). Calls whose output was never parsed are excluded."""
    base = (ModelCall.model == model, ModelCall.created_at >= since)
    first: dict[str | None, int] = {
        status: count
        for status, count in session.execute(
            select(ModelCall.output_status, func.count())
            .where(*base, ModelCall.attempt == 1, ModelCall.output_status.is_not(None))
            .group_by(ModelCall.output_status)
        )
    }
    retries = session.scalar(
        select(func.count()).where(
            *base, ModelCall.attempt > 1, ModelCall.output_status.is_not(None)
        )
    )
    return {
        "first_attempt_valid_today": first.get("valid", 0),
        "first_attempt_valid_after_repair_today": first.get("valid_after_repair", 0),
        "first_attempt_invalid_today": first.get("invalid", 0),
        "retry_calls_today": int(retries or 0),
    }


def models_today(
    session: Session,
    ledger: usage_ledger.UsageLedger,
    settings: Settings,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Per-model usage for the current Pacific-time day against the limits (AC-76)."""
    now = now or datetime.now(UTC)
    configured = {
        "primary": settings.gemini_primary_model,
        "fallback": settings.gemini_fallback_model,
        "second_arm": settings.gemini_second_arm_model,
    }
    day = quota.day_start(now)
    seen = ledger.models_seen(day)
    models = {m for m in configured.values() if m} | seen
    out = []
    for model in sorted(models):
        used = ledger.usage(model, now)
        limits = quota.limits_for(settings, model)
        kinds = ledger.totals_by_kind(day, quota.next_reset(now), model)
        out.append(
            {
                "model": model,
                "role": quota.role_of(settings, model) if model in configured.values() else "other",
                "requests_today": used.requests_today,
                "requests_per_day_limit": limits.rpd,
                "requests_last_minute": used.requests_minute,
                "requests_per_minute_limit": limits.rpm,
                "input_tokens_last_minute": used.input_tokens_minute,
                "input_tokens_per_minute_limit": limits.tpm,
                "input_tokens_today": used.input_tokens_today,
                "output_tokens_today": used.output_tokens_today,
                "thought_tokens_today": used.thought_tokens_today,
                "cache_hits_today": used.cache_hits_today,
                "requests_today_by_source": {k: t.requests for k, t in kinds.items()},
                **output_counts(session, model, quota.day_start(now)),
                "resets_at": quota.next_reset(now),
            }
        )
    return out


def health(
    session: Session, worker: WorkerStatus, model_status: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """No model call is made (AC-59). Model version status comes from the startup
    models.list check (AC-85); `checked` is false when that check did not run."""
    database_ok = True
    paused_jobs = 0
    reasons: dict[str, int] = {}
    try:
        session.execute(text("SELECT 1"))
        for reason, count in session.execute(
            select(ProcessingJob.pause_reason, func.count())
            .where(ProcessingJob.status == JobStatus.paused)
            .group_by(ProcessingJob.pause_reason)
        ):
            reasons[str(reason)] = int(count)
            paused_jobs += int(count)
    except Exception:  # noqa: BLE001 - health must report, not raise
        database_ok = False
    return {
        "status": "ok" if database_ok and worker.state != "stopped" else "degraded",
        "version": cargomind.__version__,
        "database": {"reachable": database_ok},
        "worker": {"state": worker.state, "paused_jobs": paused_jobs, "pause_reasons": reasons},
        "models": {"checked": model_status is not None, "items": model_status or []},
    }


def overview(session: Session) -> dict[str, Any]:
    """Workspace counts for the Home page (AC-87). Every number is a query over current rows;
    an empty database returns zeros from the queries, not constants."""

    def by(column: Any, *where: Any) -> dict[str, int]:
        stmt = select(column, func.count()).group_by(column)
        for clause in where:
            stmt = stmt.where(clause)
        return {str(getattr(k, "value", k)): int(n) for k, n in session.execute(stmt)}

    shipments = by(Shipment.status)
    documents = by(Document.status)
    open_statuses = (ExceptionStatus.open, ExceptionStatus.in_review)
    exceptions_open = by(ShipmentException.severity, ShipmentException.status.in_(open_statuses))
    reconciliation = by(
        ReconciliationResult.status, ReconciliationResult.pipeline_version == PIPELINE_VERSION
    )
    # "Needs review" = the `uncertain` value kind (spec §4): current extracted fields that are
    # flagged uncertain and not yet reviewed by a person.
    needing_review = session.scalar(
        select(func.count())
        .select_from(ExtractedField)
        .where(
            ExtractedField.kind == FieldKind.extracted,
            ExtractedField.pipeline_version == PIPELINE_VERSION,
            ExtractedField.uncertain.is_(True),
            ExtractedField.review_status == ReviewStatus.unreviewed,
        )
    )
    return {
        "shipments": {"total": sum(shipments.values()), "by_status": shipments},
        "documents": {"total": sum(documents.values()), "by_status": documents},
        "fields_needing_review": int(needing_review or 0),
        "exceptions_open": {
            "total": sum(exceptions_open.values()),
            "by_severity": {s.value: exceptions_open.get(s.value, 0) for s in Severity},
        },
        "reconciliation": {
            "total": sum(reconciliation.values()),
            "by_status": {s.value: reconciliation.get(s.value, 0) for s in ReconciliationStatus},
        },
    }
