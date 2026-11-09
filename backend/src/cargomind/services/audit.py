"""Append-only audit trail (spec AC-42, AC-43).

`details` must contain identifiers and metadata only, never document content.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from cargomind.db.models import AuditEvent

SYSTEM_ACTOR = "system"


def record(
    session: Session,
    event_type: str,
    *,
    actor: str = SYSTEM_ACTOR,
    shipment_id: str | None = None,
    document_id: str | None = None,
    job_id: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        event_type=event_type,
        actor=actor,
        shipment_id=shipment_id,
        document_id=document_id,
        job_id=job_id,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
    )
    session.add(event)
    return event
