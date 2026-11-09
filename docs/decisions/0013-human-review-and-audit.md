# ADR 0013 — Human review, audit trail, and protection of human-confirmed values

**Status:** Accepted

## Context
Human decisions are the final authority. Re-processing must never erase them, and every change must be traceable.

## Decision
- **Review actions:** confirm field, correct field (new value plus optional note), add note, change exception status, approve shipment (allowed only with no Open or In review exceptions).
- A correction keeps the raw value, the AI value and the corrected value. `review_status` becomes `confirmed` or `corrected`.
- **Protection:** the services layer refuses to update value fields of an ExtractedField whose `review_status` is not `unreviewed`. This is enforced in the repository update method and by a DB trigger as a second guard. A new AI value for a protected field is stored as a separate proposal and creates a Needs review item (AC-40).
- **Audit:** an append-only `audit_events` table with actor (`system`, `model`, or reviewer name), event type, entity references, a before/after summary of values (no document text), and timestamp. The API has no update or delete for audit events, and a DB trigger blocks UPDATE and DELETE.

## Alternatives considered
- **Overwrite and keep history in audit only:** a human value could be lost from the current state.
- **Event sourcing for everything:** more complexity than needed.

## Consequences
- Some reprocessing results are proposals rather than updates, so the UI must show them.
- Reviewer identity is unauthenticated (ADR 0023).
