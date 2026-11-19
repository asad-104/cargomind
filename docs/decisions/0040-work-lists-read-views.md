# ADR 0040 — Work lists across shipments: activity, documents and review queue (read-only)

**Status:** Accepted (2026-11-19)

## Context
Phase 5b-3b adds an Audit tab and a global Activity view, a global Documents list and a review queue across shipments. The existing audit listings have no filters, and there is no endpoint that lists documents or review work across shipments. Phase 5b leaves the pipeline, services that write, the frozen evaluation files and the dataset unchanged.

## Decision
1. **New read-only module.** `services/worklists.py` serves three GET endpoints (spec AC-97 to AC-99). It only reads and joins stored rows. No pipeline or evaluation code imports it.
2. **Activity.** Audit events with filters by type and actor. The facet counts are taken before those filters, so a selected filter still shows its alternatives. Rows reuse `audit_dict` (identifiers and metadata only, AC-44) plus the shipment and document names.
3. **Documents.** One row per document with its shipment name, status, type, pages, unreviewed uncertain fields and active failed pages. A paused document shows its newest job's pause reason.
4. **Review queue, in a fixed priority order:**
   - **failed pages:** a page with no values at all;
   - **AI proposals** that differ from a human-confirmed value;
   - **comparisons that need review:** Needs-review reconciliation exceptions, pointing at the side whose value is uncertain;
   - **unreviewed uncertain fields.**

   Within a kind, items sort by severity, then shipment, document, page and field. Mismatches and missing values stay on the Exceptions screen, where they are triaged with their lifecycle; the queue lists what needs evidence checking in Inspection. Nothing is resolved from the queue.

## Consequences
- **Overlap.** An uncertain field can appear both as itself and as the reason a comparison needs review. Those are two tasks; reviewing the field resolves the underlying uncertainty for both.
- **Small data.** The queue is assembled and sorted in Python. That suits a single-user local database; a large one would need SQL ordering and pagination.
