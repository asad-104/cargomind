# ADR 0013 — Human review, audit trail, and protection of human-confirmed values

**Status:** Accepted
**Revised:** 2026-11-09 (Phase 1 revisions, before implementation): approval conditions; human-conflict proposals raise Low exceptions; audit references without cascading foreign keys.

## Context
Human decisions are the final authority. Re-processing must never erase them, and every change must be traceable.

## Decision
- **Review actions:** confirm field, correct field (new value plus optional note), add note, change exception status (Dismissed requires a reason), approve shipment.
- **Approval** is allowed only when every exception is closed (Resolved or Dismissed) and no document in the shipment is queued, processing, paused or failed. Otherwise the API returns HTTP 409. The shipment status becomes `approved`.
- A correction keeps the raw value, the AI value and the corrected value. `review_status` becomes `confirmed` or `corrected`.
- **Protection:** the services layer refuses to update value fields of an ExtractedField whose `review_status` is not `unreviewed`. This is enforced in the repository update method and by a DB trigger as a second guard. A new AI value that conflicts with a protected field is stored as a separate proposal and creates a ShipmentException with severity Low (AC-40).
- **Audit:** an append-only `audit_events` table with actor (`system`, `model`, or reviewer name), event type, entity references, a before/after summary of values (no document text), and timestamp.
  - Entity references are stored as plain ID columns **without cascading foreign keys**, so audit history survives shipment deletion (AC-43).
  - The API has no update or delete for audit events, and a DB trigger blocks UPDATE and DELETE.

## Alternatives considered
- **Overwrite and keep history in audit only:** a human value could be lost from the current state.
- **Event sourcing for everything:** more complexity than needed.
- **Foreign keys with `ON DELETE CASCADE` from audit events:** deleting a shipment would erase its history.

## Consequences
- Some reprocessing results are proposals rather than updates, so the UI must show them.
- Audit rows may reference entities that no longer exist, so the audit view must handle deleted entities.
- Reviewer identity is unauthenticated (ADR 0023).
