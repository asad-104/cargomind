# ADR 0025 — Exceptions whose source condition no longer holds

**Status:** Accepted
**Supersedes:** the lifecycle part of ADR 0012 for the case below. Severities and the rest of the lifecycle in ADR 0012 are unchanged.

## Context
Exceptions are created once per source and never resolved automatically (ADR 0012, spec AC-38). After a reprocess, or after another document arrives, the condition that raised an exception may no longer hold. For example, a corrected value now matches, or a page that failed now extracts. ADR 0012 did not say what happens then. Silently closing the exception would be an automated resolution, and leaving it unmarked hides that the evidence changed.

## Decision
- After each document finalization, the system re-derives the set of current exception sources for the shipment, using the same natural keys as ADR 0012.
- An existing exception whose source is no longer present in that set, and which is still Open or In review:
  - **stays in its current status** (no automated resolution; AC-38 unchanged)
  - gets `source_changed = true` and `source_changed_at`
  - gets one `exception_source_changed` audit event (actor `system`)
- If the source condition appears again later, `source_changed` returns to `false`, with an `exception_source_restored` audit event.
- Closed exceptions (Resolved or Dismissed) are not modified.
- **Approval stays blocked** until every exception, including those with `source_changed = true`, is closed by a human (AC-41).
- The flag is shown in the API and export so the reviewer sees that the evidence changed.

## Alternatives considered
- **Auto-resolve when the source disappears:** violates AC-38 and hides a change from the reviewer.
- **Delete the exception:** loses history; audit events would point at nothing.
- **Do nothing:** the reviewer cannot tell stale exceptions from current ones.

## Consequences
- Reprocessing can never lower the review burden on its own; a human always closes exceptions.
- The exception table gains `source_changed` (boolean, default false) and `source_changed_at`.
