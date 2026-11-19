# ADR 0039 — Review triage: read-only matrix, exception and approval views

**Status:** Accepted (2026-11-19)

## Context
The Reconciliation tab, the Exceptions screens and the Approve action need joined views of stored results: pairwise reconciliation rows grouped per field and document, exceptions with the fields and documents behind their natural source keys, and every reason approval would be refused. The approve endpoint returns one 409 code (the first failing check), so a button that explains all of its blockers needs them listed before the request. Phase 5b leaves the pipeline, services that write, and evaluation code unchanged.

## Decision
1. **New read-only module.** `services/triage.py` serves four GET endpoints (spec AC-94 to AC-96). It only reads and joins stored rows. No pipeline or evaluation code imports it.
2. **Matrix from stored pairs.** Rows are canonical fields; a row's status is its worst pair (Mismatch, then Missing value, Needs review, Not comparable, Match). A cell shows the stored field linked to that side of a pair; with no field it is "missing", or "not comparable" when the stored explanation names a failed page of that document. Internal document IDs in stored explanations are shown as filenames.
3. **Exception context from natural keys.** Kind, fields and documents come from the exception's source key (ADR 0025): validation results by document, rule and subject; reconciliation by document pair and field; page failures by document and page; proposals by field. The detail shows the source result as it is now, so a source-changed exception shows the condition that no longer holds.
4. **Order.** Exception rows list active (open or in review) before closed, then by severity and age, so starting a review does not move the row during keyboard triage. Each row's documents are sorted by filename.
5. **Approval mirror.** The approval view applies `approve_shipment`'s conditions in its order (no documents; open or in-review exceptions; documents queued, processing, paused or failed), reusing its document-status constant, and reports all of them at once. Each exception item carries its kind, fields and documents, and each document item its failure or newest job pause reason, so the UI can say exactly what blocks approval. Source-changed exceptions are listed separately because they need a review to close, but the API counts them as open, and `api_code` says so. A test checks that `api_code` equals the 409 code the approve endpoint returns, in every blocking state and after approval.
6. **No automatic lifecycle.** The UI changes exception status only through the existing write endpoint, one user action at a time, with a reviewer name. An open exception must be started (In review) before it can be resolved or dismissed, as the lifecycle (AC-37) requires.

## Consequences
- **Duplicated rules.** The approval conditions now exist in two places. The test fails if they drift, and the UI still shows the API's own 409 message if a request is refused.
- **Small data.** Exception rows are filtered and searched in Python after one query per table. This suits a single-user local database; a large one would need SQL filtering and an index on status and severity.
- **Explanations as text.** The failed-page reason is read from the stored explanation's fixed wording. If that wording changes, the cell falls back to "missing" and the pair keeps the full explanation.
