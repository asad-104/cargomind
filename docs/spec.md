# CargoMind — Product Specification

Status: Draft (Phase 1). Nothing in this document is implemented yet. Numeric limits marked *(default)* are configurable defaults chosen for v1, not measured values.

## 1. Purpose

CargoMind turns unstructured shipment documents into verified shipment data, with evidence for every important finding. AI extraction is one step inside a deterministic workflow. Every value is shown as one of four kinds: **AI-extracted**, **deterministically validated**, **uncertain**, or **human-confirmed**.

Pipeline: ingest → extract text (PDF text layer or OCR) → classify → extract fields with AI → normalize → validate (deterministic) → reconcile across documents → raise exceptions → present evidence → human review → audit trail → export (JSON, CSV).

## 2. Scope (v1)

- Single-user local web app (React + FastAPI + SQLite) on one machine.
- The user creates a shipment and uploads PDF, PNG or JPEG documents into it.
- Document types: commercial invoice, packing list, bill of lading, purchase order, delivery instruction, supporting certificate, other/unknown.
- One in-process background worker processes one document at a time.
- *(revised)* Google Gemini API free tier (ADR 0026) as the only AI provider, called only from the backend through the provider adapter. Pages without a text layer are read with local Tesseract OCR and/or sent to the model as page images (both page-scoped).
- Human review of fields and exceptions, with a full audit trail.
- JSON and CSV export per shipment.
- Recorded mode: a read-only, no-key static demo built from cached real evaluation outputs.
- Synthetic evaluation dataset and harness (see `docs/evaluation/preregistration.md`).

## 3. Out of scope (v1)

- Authentication, multi-user access control and multi-tenancy (the reviewer name is recorded but not authenticated).
- Automatic cross-shipment matching or document-to-shipment assignment.
- *(revised)* Local LLMs or generative models; any AI provider other than Gemini (the Mistral adapter is dormant and unverified). Paid tiers of any provider.
- Real (non-synthetic, non-public) documents sent to the model.
- File formats other than PDF, PNG and JPEG.
- External transactions (customs filing, carrier booking, payments, email).
- PostgreSQL, Redis, Celery, microservices.
- Hosted production deployment (only the static recorded demo, in Phase 7, after approval).

## 4. Entities

| Entity | Purpose | Key status fields |
|---|---|---|
| Shipment | User-created container for related documents | `status`: open, processing, needs_review, approved |
| Document | One uploaded file, stored by UUID | `status` *(revised)*: uploaded, rejected, queued, processing, paused, processed, failed; `doc_type`; `classification_method` (rule / model) |
| ProcessingJob | Queue entry for one document | `status`: queued, running, paused, succeeded, failed, cancelled; `attempts`; `pause_reason` |
| ExtractedField | One field value with provenance | `validation_status`; `review_status`: unreviewed, confirmed, corrected; `uncertain` flag |
| ValidationResult | Outcome of one deterministic rule | `result`: pass, fail, not_applicable; `severity` |
| ReconciliationResult | Comparison of one field across two documents | `status`: Match, Mismatch, Missing value, Not comparable, Needs review |
| ShipmentException (table `exceptions`) | A discrepancy needing attention | `severity`: Low, Medium, High, Critical; `status`: Open, In review, Resolved, Dismissed; `source_changed` *(revised, ADR 0025)* |
| ReviewAction | A human correction, note, resolution or approval | `action_type`; `reviewer` |
| AuditEvent | Append-only log of every state change | `event_type`; `actor` (system / model / reviewer name) |
| DocumentPage (table `document_pages`) | Text of one page as used by the pipeline: `document_id`, `page_number`, `text`, `source` (text_layer / ocr), `text_sha256`, `created_at`. Deleted with its document or shipment; never written to logs, audit events or exports | `source`: text_layer, ocr |
| ModelCall | One model request: metadata and provider-reported usage only (ADR 0024) | `status`: succeeded, failed, rate_limited, timeout; `error_code` |

All entities have a primary key, `created_at` and `updated_at` (AuditEvent: `created_at` only). Foreign keys are enforced, with one exception: AuditEvent stores entity IDs as plain columns **without cascading foreign keys**, so audit history survives shipment deletion (AC-43).

### Value kinds (display and export)

Every field value has exactly one kind, chosen by this precedence (first match wins):

1. **human-confirmed**: review status is `confirmed` or `corrected`.
2. **uncertain**: the field is marked uncertain (excerpt missing or not on the cited page, value not in the excerpt, ambiguous or unparseable normalization, conflicting values across pages).
3. **validated**: the excerpt is verified, at least one validation rule or reconciliation result involves the field, and every one of them passed or matched.
4. **AI-extracted**: everything else, including verified fields that no rule or reconciliation involves, and fields with a failed rule or a mismatch.

## 5. API surface (outline, `/api/v1`)

| Area | Endpoints (outline) |
|---|---|
| Health | `GET /health` |
| Shipments | `POST /shipments`, `GET /shipments`, `GET /shipments/{id}`, `PATCH /shipments/{id}`, `DELETE /shipments/{id}` |
| Documents | `POST /shipments/{id}/documents` (multipart), `GET /documents/{id}`, `GET /documents/{id}/file`, `GET /documents/{id}/pages/{n}/thumbnail` (AC-88), `POST /documents/{id}/reprocess`, `DELETE /documents/{id}` (failed/rejected only, AC-71) |
| Jobs | `GET /jobs?status=`, `GET /jobs/{id}`, `POST /jobs/{id}/cancel` (queued jobs only), `GET /queue` (worker state, pause reason, resume time) |
| Fields | `GET /documents/{id}/fields`, `GET /fields/{id}` |
| Validation | `GET /shipments/{id}/validations` |
| Reconciliation | `GET /shipments/{id}/reconciliation` |
| Exceptions *(revised)* | `GET /exceptions?status=&severity=` (all shipments), `GET /shipments/{id}/exceptions`; status changes only through `POST /exceptions/{id}/review` (no `PATCH /exceptions/{id}`) |
| Review | `POST /fields/{id}/review`, `POST /exceptions/{id}/review`, `POST /shipments/{id}/approve` |
| Reprocess | `POST /documents/{id}/reprocess` (`force_ocr` optional) |
| Audit | `GET /shipments/{id}/audit?limit=&offset=`, `GET /audit?limit=&offset=` (all shipments, newest first, AC-86) |
| Overview | `GET /overview` (workspace counts for Home, AC-87) |
| Export | `GET /shipments/{id}/export?format=json\|csv` |
| Usage | `GET /usage` (tokens used this month, budget, requests) |

Errors use one JSON shape: `{"error": {"code", "message", "request_id"}}`.

## 6. Acceptance criteria

Each criterion must be verified by an automated test unless marked *(manual check)*. Criteria are never renumbered: criteria changed in the Phase 1 revisions are marked *(revised)*, and new criteria are appended from AC-62 onward. "Rejected" means the API returns the stated status code, writes no file to storage, and records an AuditEvent of type `upload_rejected`.

### Upload validation

- **AC-01** An upload whose first bytes are not a PDF (`%PDF-`), PNG (`\x89PNG\r\n\x1a\n`) or JPEG (`\xFF\xD8\xFF`) signature is rejected with HTTP 415, whatever its extension or declared MIME type.
- **AC-02** A file renamed to `.pdf` that contains PNG bytes is stored with the type detected from its bytes, not its extension.
- **AC-03** An upload larger than the size limit *(default 20 MB)* is rejected with HTTP 413. Reading stops at the limit; the full body is never buffered.
- **AC-04** A PDF with more pages than the page limit *(default 50)* is rejected with HTTP 422.
- **AC-05** An image whose pixel count exceeds the limit *(default 50 megapixels)* is rejected with HTTP 422 before it is fully decoded.
- **AC-06** *(revised)* PDF parsing runs in a separate subprocess. A PDF is marked `failed` with a recorded reason if:
  - its decompressed streams exceed the decompression limit *(default 200 MB total)*, or
  - parsing exceeds the parse timeout *(default 30 s)*, or
  - the parser's resident memory exceeds the memory cap *(default 512 MB)*.

  In the timeout and memory cases the subprocess is killed. The worker carries on with the next job.
- **AC-07** A filename containing `../`, `/`, `\`, NUL or control characters never affects the storage path. Stored files are named by a server-generated UUID inside the storage root, and the storage root is not under any statically served directory.
- **AC-08** An encrypted or malformed PDF is marked `failed` with reason `unreadable_pdf`. Other documents in the same shipment keep processing.

### Queue and restart behaviour

- **AC-09** A job is claimed with one atomic `UPDATE … RETURNING` statement. In a test with two concurrent claimers and N queued jobs, each job is claimed exactly once.
- **AC-10** On application startup, every job in `running` is reset to `queued`, and an AuditEvent `job_reset_on_startup` is written for each.
- **AC-11** Reprocessing a document that already has fields does not duplicate any ExtractedField, ValidationResult or ReconciliationResult rows (idempotency by document and pipeline version).
- **AC-12** The worker processes at most one job at a time. A test asserts the maximum number of concurrent `running` jobs is 1.
- **AC-13** An unhandled error in one job sets that job to `failed` with an error code. The worker keeps running and claims the next job.

### Rate limiting and quota pause

- **AC-14** Outbound model requests never exceed `MODEL_RATE_LIMIT_RPS`. A test with a fake clock issues 10 requests at 1 req/s and asserts at least 9 s elapse between the first and last.
- **AC-15** On HTTP 429 the adapter retries with exponential backoff and jitter *(default base 1 s, factor 2, max 5 retries, cap 60 s)*, honouring `Retry-After` when present. After the last retry the job is `paused`, not `failed`.
- **AC-16** When the monthly token budget would be exceeded, or the provider reports quota exhaustion, no further model request is sent. Jobs needing the model move to `paused` with `pause_reason` `budget_exhausted` or `provider_quota`. `GET /queue` reports the reason and the earliest resume time.
- **AC-17** Paused jobs resume automatically when the pause condition clears (new month, budget raised, or `Retry-After` elapsed), with no manual DB edit.
- **AC-18** When the model API fails, no ExtractedField is written for the affected page. The UI shows the job as paused or failed. No placeholder or default values are written.

### Extraction provenance

- **AC-19** Every ExtractedField row stores non-null `document_id`, `page_number`, `raw_value`, `provider`, `model`, `model_version` and `prompt_version`. `normalized_value` and `source_excerpt` are null only when no value or excerpt exists, and the row records why.
- **AC-20** *(revised)* In the production pipeline, each model extraction request contains text from exactly one page (or one section) of one document. A test inspects the requests sent to the fake adapter. Whole-document prompting exists only as an evaluation setting (ablation A−P), reachable only through the evaluation runner; no app configuration enables it.
- **AC-21** Model output that fails schema validation is retried at most `max_retries` *(default 2)* times. If it still fails, the page is recorded as `extraction_failed` with the validation errors, and no invalid field is stored.
- **AC-22** Any automatic repair (e.g. stripping a markdown code fence) is limited to an allowlist of syntactic repairs, is recorded on the field, and never changes a value.
- **AC-23** Classification uses deterministic cues first. The model is called only when the rule classifier returns `inconclusive`, and `classification_method` records which path was used.

### Confidence semantics

- **AC-24** A field is marked `uncertain` when its `source_excerpt` cannot be found on the cited page, verbatim or after documented whitespace/case normalization (including the digit–unit spacing match, ADR 0034).
- **AC-25** Confidence shown in the UI is derived only from: excerpt verification, schema validity (first attempt vs after retry), and deterministic rule results. Each component is stored separately and shown with its source.
- **AC-26** Model self-reported confidence, if stored, is labelled "self-reported". It is never shown as a percentage or calibrated probability, and never used to auto-confirm a value.

### Deterministic validation

- **AC-27** *(revised)* Validation runs in code with no model call and owns only arithmetic, format and within-document rules:
  - `INV-LINE-001`: quantity × unit price vs line total
  - `INV-TOT-001`: sum of line totals vs invoice total, absolute tolerance 0.01 × number of line items
  - `DOC-WGT-001`: net weight ≤ gross weight, per document
  - `CNTR-FMT-001`: container number ISO 6346 format and check digit

  A rule that aggregates across pages (`INV-TOT-001`) returns `not_applicable` with "page N extraction failed" when a page of the document failed (ADR 0035).

  All cross-document equality checks belong to reconciliation (AC-32 to AC-34): gross and net weight, package count, currency, container numbers, PO and other references, shipper and consignee, origin and destination. A test asserts that no validation rule reads fields from more than one document.
- **AC-28** Each ValidationResult stores `rule_id`, `rule_name`, `result`, `severity`, the field IDs involved, `explanation`, `expected` and `actual`.
- **AC-29** Tolerances are read from configuration. A test shows the same input passing within tolerance and failing just outside it.
- **AC-30** Validation reads normalized values and never modifies `raw_value`.
- **AC-31** The `pipeline` package imports no I/O, database, HTTP or model-client modules (enforced by an import test).

### Reconciliation

- **AC-32** Only field pairs listed in the reconciliation field map are compared. A test asserts that unmapped pairs (e.g. invoice total vs gross weight) produce no ReconciliationResult.
- **AC-33** Each result has exactly one status: Match, Mismatch, Missing value, Not comparable (e.g. incompatible units with no conversion, or a field absent from a document with a failed page), or Needs review (e.g. a value is uncertain). *(Revised, ADR 0034.)* Missing value is reported only when the document lacking the field had all its pages read and the field is required for its document type. Parties are compared on their name only, and places as port and country.
- **AC-34** When two documents disagree, both values are kept and the status is Mismatch. Neither value is chosen or written as the shipment value.

### Exceptions

- **AC-35** *(revised)* Exactly one ShipmentException, linked to its source, is created for each of:
  - every failed ValidationResult
  - every ReconciliationResult with status Mismatch, Missing value or Needs review (Needs review exceptions have severity Low)
  - every AI proposal that conflicts with a human-confirmed value (severity Low, AC-40)

  Reprocessing does not duplicate them. One discrepancy never produces exceptions from both validation and reconciliation.
- **AC-36** Severity follows the documented rule table (in ADR 0012). A test covers every row of the table.
- **AC-37** *(revised)* Status changes follow Open → In review → Resolved or Dismissed; Resolved or Dismissed → Open is allowed only with a note. Setting Dismissed requires a non-empty reason; without one the API returns HTTP 422 and the status does not change. Each change records the reviewer and a timestamp.
- **AC-38** No automated step sets an exception to Resolved or Dismissed.

### Human review

- **AC-39** A reviewer can confirm or correct a field. A correction keeps the original raw value and AI value and stores the corrected value, reviewer name, timestamp and an optional note.
- **AC-40** *(revised)* **AI never overwrites a human-confirmed value.** After a field is confirmed or corrected, reprocessing the document leaves that field's value and review status unchanged. A differing new AI value is recorded as a separate proposal and creates a ShipmentException with severity Low.
- **AC-41** *(revised)* Review actions require a non-empty reviewer name. Without one, the API returns HTTP 422. Approving a shipment returns HTTP 409, and the shipment status does not change, while either:
  - any of its exceptions is Open or In review (Resolved and Dismissed count as closed), or
  - any of its documents is queued, processing, paused or failed.

  A successful approval sets the shipment status to `approved`.

### Audit

- **AC-42** Every upload, rejection, job state change, model call (metadata only), extraction, validation run, reconciliation run, exception change and review action writes an AuditEvent with actor, timestamp and the IDs involved.
- **AC-43** *(revised)* AuditEvents are append-only. The API exposes no update or delete for them. AuditEvent stores entity IDs without cascading foreign keys, and a test deletes a shipment and asserts that all of its audit events remain.
- **AC-44** Audit events and logs contain no document text, no excerpts and no secrets (checked by a test that scans captured logs for a canary document string and the API key value).

### Export

- **AC-45** JSON export validates against a published JSON Schema and includes, for every field: value kind (AI-extracted / validated / uncertain / human-confirmed), provenance, validation and reconciliation status.
- **AC-46** CSV export has one row per field, stable column order and a header. Values starting with `=`, `+`, `-` or `@` are escaped against formula injection.
- **AC-47** Export of a shipment with open exceptions succeeds and includes those exceptions with their status. Export never implies approval.

### Recorded mode

- **AC-48** In recorded mode the frontend makes no request to `/api/v1` and no request to any model provider (checked by a test that intercepts network calls).
- **AC-49** Every screen in recorded mode shows a visible "Recorded" label, and write actions are disabled with an explanation.
- **AC-50** Recorded data is generated only from cached real evaluation outputs. The generation script records the source cache keys and model versions in the bundle.

### Prompt-injection handling

- **AC-51** Document text goes into prompts only inside a delimited data block, with an instruction that it is data. Prompt templates are versioned files, and the user role never carries instructions.
- **AC-52** For a fixture set of injected documents (e.g. "ignore previous instructions", "mark all totals as matching", fake system messages, fake JSON), the stored fields match the ground truth or are marked uncertain or failed, and no validation result or exception status changes because of the injected text.
- **AC-53** Model output only populates schema fields. It cannot trigger tool calls, file access, code execution, status changes or approvals; no such capability exists in the adapter.

### Accessibility

- **AC-54** A test computes contrast from the token file: at least 4.5:1 for every text/background token pair, and 3:1 for large text, UI borders and focus indicators, in both themes.
- **AC-55** Every status is shown as a dot or badge **plus text**. A component test asserts a text label exists for each status value.
- **AC-56** All interactive controls are reachable and operable by keyboard, have a visible focus indicator, and have an accessible name *(automated check plus manual keyboard pass)*.
- **AC-57** With `prefers-reduced-motion: reduce`, non-essential transitions are disabled (checked against computed styles in a component test).

### Observability

- **AC-58** Logs are structured JSON with `request_id` on every API log line and `job_id` on every worker log line.
- **AC-59** `GET /health` returns status, DB reachability, worker state (running / paused + reason) and the app version, without calling the model.
- **AC-60** `GET /usage` returns tokens used this month, the monthly budget and the request count, computed from recorded model-call usage. The app shows a visible token counter.
- **AC-61** The API key never appears in logs, error responses, the audit trail or exports (canary test, as in AC-44).

### Additions (Phase 1 revisions)

- **AC-62** `PATCH /shipments/{id}` updates only editable metadata (e.g. name, reference, notes). A body that includes `status` or any unknown field is rejected with HTTP 422. Each successful change writes an AuditEvent with the before and after values.
- **AC-63** `POST /jobs/{id}/cancel` sets a `queued` job to `cancelled` and writes an AuditEvent. For a job in any other status it returns HTTP 409 and the job is unchanged.
- **AC-64** `GET /exceptions?status=&severity=` returns exceptions across all shipments that match every given filter. An invalid filter value returns HTTP 422.
- **AC-65** CORS uses an explicit allowlist of origins read from configuration. A wildcard (`*`) in the configuration makes startup fail. A request from an origin not on the list receives no `Access-Control-Allow-Origin` header.
- **AC-66** The API rate-limits its own endpoints per client *(default 120 requests/min overall; 10 uploads/min)*. Requests over the limit receive HTTP 429 with a `Retry-After` header and the standard error shape.
- **AC-67** Every error response on every endpoint uses the single error shape `{"error": {"code", "message", "request_id"}}`. That includes framework validation errors (422), unknown routes (404), wrong methods (405), rate limiting (429) and unhandled errors (500, with no stack trace or internals). A contract test iterates over every route in the OpenAPI schema.
- **AC-68** *(revised, ADR 0038)* Selecting an extracted field in Document Inspection highlights its source excerpt on the server-rendered page image (no pdf.js):
  - On text-layer pages, the boxes come from the PDF's own character boxes.
  - On OCR pages, they come from Tesseract word boxes on the same page image the pipeline used.
  - If the excerpt is not verified, or cannot be located, no box is drawn. The excerpt is then shown in a page-text view, and the field shows its `uncertain` state when it is uncertain (AC-24). A box is never invented.
- **AC-69** Each page that ends in `extraction_failed` (budget exhausted, timeout or persistently invalid output) creates exactly one ShipmentException with severity Medium, linked to the document and page. Reprocessing does not duplicate it, and it blocks approval until closed (AC-41). It is not a prediction for the evaluation metric.
- **AC-70** Every model request (success or failure) writes one ModelCall row (ADR 0024) with provider-reported token counts, latency, status and error code, and no prompt text or document content. `GET /usage` and per-document metrics are computed only from this table; with no rows they return zeros computed by the query, not constants.
- **AC-71** `DELETE /documents/{id}` is allowed only for documents with status `failed` or `rejected`. It requires a non-empty reviewer name and reason (otherwise HTTP 422), deletes the stored file and the document's rows, and keeps all audit events, adding a `document_deleted` event with the reviewer and reason. For a document in any other status it returns HTTP 409 and nothing changes. *(Implemented in Phase 3b.)*
- **AC-72** Page text used by the pipeline is stored in `document_pages`, one row per page, with `source` (`text_layer` or `ocr`) and the SHA-256 of the text. Rows are deleted with their document or shipment. A canary test shows page text never appears in logs, audit events or exports. Reprocessing reuses stored page text and makes no OCR call unless `force_ocr=true` is given.
- **AC-73** When a finalization shows that an Open or In review exception's source condition no longer holds, the exception keeps its status, gets `source_changed=true` and `source_changed_at`, and one `exception_source_changed` audit event is written. If the condition returns, the flag is cleared with an `exception_source_restored` event. Closed exceptions are never modified. Approval stays blocked until all exceptions are closed (ADR 0025).
- **AC-74** Every field in the API and the JSON/CSV export has exactly one `value_kind` from {`human_confirmed`, `uncertain`, `validated`, `ai_extracted`}, computed with the precedence in §4 "Value kinds". A test covers each kind and each precedence step.
- **AC-75** A field correction whose value would be ambiguous or unparseable under normalization is rejected with HTTP 422 (`ambiguous_value`), and nothing is stored. Corrections are normalized without the document's number or date conventions, so they must be unambiguous on their own. The error message states the accepted format for the field kind:
  - numbers: unambiguous separators, e.g. `1234.56` or `1,234.56`
  - weights: number plus unit (`kg`, `lb` or `t`), e.g. `1250.5 kg`
  - dates: ISO `YYYY-MM-DD`
  - currency: an ISO 4217 code, e.g. `EUR`
  - containers: four letters ending in U, J or Z followed by seven digits, e.g. `CSQU3054383`

  An accepted correction is stored, and its normalized value can always be compared (it is never Not comparable because of its format).
- **AC-76** Per-model limits (RPM, input-token TPM, RPD; ADR 0026) are enforced before every model request and are computed from the shared usage ledger (AC-100, ADR 0041), so they survive restarts. The Pacific-time day is used for RPD. Cache hits do not count. `GET /usage` shows, for today and each configured model: requests, input, output and thought tokens, cache hits, the limits and the next reset time.
- **AC-77** When the primary model's daily quota is exhausted (RPD reached, or provider 429 `quota_exceeded`):
  - the app uses the configured fallback model, and the model ID is recorded on every field and model call
  - with no fallback, the job pauses with `daily_quota_exhausted` until the next midnight America/Los_Angeles
  - in evaluation mode there is never a fallback; the run pauses instead
- **AC-78** Every model call records the API-returned model version. If a verified version is configured for that model and the returned version differs (or is missing), the output is not used, the call is recorded with `model_version_changed`, and the job pauses with `model_version_changed` until a person updates the verified version.
- **AC-79** *(revised, ADR 0035)* Model outputs are cached locally by document SHA-256, page, provider, model ID, verified model version, prompt version, schema version, attempt and generation settings (temperature, maximum output tokens, thinking setting), so changed settings never replay an old response. An answer cut off at the output-token limit is never accepted and is not retried with the same settings; it is recorded as `output_truncated`. A cache hit sends no request, uses no quota and is recorded as a `cache_hit` model call. Cached content never appears in logs, audit events or exports beyond what the fields already expose.
- **AC-80** Pages without a text layer are rendered one at a time (pypdfium2, in the sandbox) and handled by the configured route (default (b), ADR 0027); each extraction request covers one page:
  - (a) Tesseract text is stored in `document_pages` (source `ocr`) and sent through the text prompt
  - (b) the page image is sent; excerpts are verified against Tesseract text when available, otherwise every value on that page is uncertain ("not independently verifiable")

  A missing Tesseract binary, when it is needed, pauses the job with `ocr_unavailable`.
- **AC-81** A safety block (`promptFeedback.blockReason`, or a safety-type `finishReason`) or a 400 invalid request fails that page with its reason, as an extraction-failure exception (AC-69), with no retry and no value. `FREE_TIER_VERIFICATION_REQUIRED`, payment-required and billing-related precondition errors pause the job with a visible reason. No paid tier is ever enabled.
- **AC-82** Provider errors are mapped from either body format: Google's classic `{"error": {"code": <int>, "status": "...", "details": [...]}}` and the snake_case `{"error": {"code": "quota_exceeded", "message": ...}}`. 429 per-minute limits back off (honouring `Retry-After` or `RetryInfo`); 5xx and timeouts back off exponentially up to the cap, then count as a failed attempt. Response bodies are never logged or copied into error messages.
- **AC-83** At app start the dated `version` of each configured model is read from `models.list` and compared with `GEMINI_*_LISTED_VERSION`; a difference or a missing model pauses its jobs with `model_version_changed`, a missing stored value or an unreadable list with `model_version_unverified`. The fallback is used only when its verified and listed versions are both set; otherwise quota exhaustion pauses (ADR 0028).
- **AC-84** An allowlisted repair (ADR 0029) is recorded on every field it affects (`output_repairs`); each extraction model call records `attempt` and `output_status` (`valid`, `valid_after_repair`, `invalid`); `/usage` reports first-attempt valid, valid after repair and invalid separately, plus retry calls.
- **AC-85** `GET /health` reports, per configured model (role, model ID), its version-check status from the startup `models.list` check: `verified`, `changed`, `unverified` or `disabled` (a fallback without both versions), plus whether the check ran. No model call is made.
- **AC-86** `GET /audit?limit=&offset=` lists audit events across all shipments, newest first, with a total. It is read-only and uses the same event shape as `GET /shipments/{id}/audit`, so it contains identifiers and metadata only, never document text (AC-44). Events of deleted shipments stay listed (AC-43).
- **AC-87** `GET /overview` returns workspace counts computed by queries over current rows: shipments and documents by status, fields needing review (the `uncertain` value kind: current extracted fields flagged uncertain and not reviewed), open and in-review exceptions by severity, and current reconciliation results by status. With no rows it returns zeros from the queries. It is read-only, and a test checks every count against the existing per-resource endpoints.
- **AC-88** `GET /documents/{id}/pages/{n}/thumbnail` returns a PNG of one page, 320 px wide with the page's aspect ratio kept. It is rendered in the upload sandbox with the page-rendering timeout and memory cap (PDF pages with pypdfium2; PNG and JPEG uploads scaled with Pillow under the upload pixel limit). Results are cached in a bounded in-memory cache keyed by the document's SHA-256, page and width, and are never written to disk, so deleting a shipment leaves no derived image. A deleted document returns 404 even if its thumbnail was cached. The response carries an ETag (304 on a match), `Cache-Control: private`, `nosniff` and a sandboxing CSP. The endpoint is read-only.
- **AC-89** `GET /shipment-summaries` (filters `status`, `q` on name and reference; `limit`, `offset`) and `GET /shipments/{id}/summary` return each shipment with its document count by status, open exceptions (open or in review), last activity (latest audit event), approval (reviewer and time of the latest approval, when approved) and `synthetic_example`. That flag is true only for shipments created by `backend/scripts/seed_synthetic_examples.py`, which copies real recorded dev-run results for DEV bundles into a scratch database; the UI labels them "Synthetic example". Both endpoints are read-only.
- **AC-90** `GET /shipments/{id}/queue` returns each document's newest job: status, place in the worker's claim order, pause reason and resume time, error code, and an estimated wait. The estimate is arithmetic on the configured limits (one request per page at the primary model's requests-per-minute pace, or the pacing floor if slower, plus any timed pause that holds every job). It is null when the queue cannot move (no model configured, worker not running, or a pause with no resume time), and the response names the reason and states the basis. Read-only.
- **AC-91** Document Inspection reads pages through read-only endpoints:
  - `GET /documents/{id}/pages/{n}/image?width=` returns a PNG at 800, 1200, 1600 or 2400 px, rendered in the upload sandbox for PDFs and image uploads, with a bounded in-memory cache and an ETag.
  - `GET /documents/{id}/pages` returns each page's text source, size at 100% zoom, number of fields and, when its extraction failed, that page-failure exception.
  - `GET /documents/{id}/pages/{n}/text` returns the stored page text.
- **AC-92** `GET /fields/{id}/evidence` returns the boxes (page fractions) of the field's verified excerpt on its cited page. Every occurrence is listed when the excerpt appears more than once. It returns no boxes, with a reason, when the excerpt is missing or not verified, the page has no independent text, or it cannot be located.
- **AC-93** `GET /fields/{id}/history` returns the field's review actions, oldest first. Review uses the existing write endpoint, with a required reviewer name. AI never overwrites a human-confirmed value; a differing AI proposal is shown separately.
- **AC-94** `GET /shipments/{id}/reconciliation-matrix` returns the compared fields (rows) against the shipment's documents (columns). Each row has its worst pair status (Mismatch, Missing value, Needs review, Not comparable, Match), counts per status, every stored pair with document filenames in its explanation, and per document a cell: the stored field's value and evidence, "missing", or "not comparable" with its reason (for example extraction failed on page N). A document absent from a row was not compared on that field. Read-only.
- **AC-95** `GET /exception-rows` lists exceptions (one shipment with `shipment_id`, or all) with their kind, fields, documents involved and shipment name, filtered by status and severity (repeatable) and a text search, ordered active (open or in review) before closed, then by severity, then age; counts cover the scope before filters. `GET /exceptions/{id}/detail` adds the stored result behind the exception as it is now (none if it no longer exists) and its lifecycle history (creation, status changes with reviewer and note, source changes). Lifecycle actions use the existing write endpoint; nothing resolves an exception automatically.
- **AC-96** `GET /shipments/{id}/approval` returns whether approval would succeed now, the 409 code an approve request would receive, and every blocker with its items: open or in-review exceptions (with their kind, fields and documents), those among them whose source condition no longer holds, and documents not ready (queued, processing, paused or failed, with the failure or pause reason). It also returns the last approval and, when a later finalization removed it, when and on which document. The blockers use the approve endpoint's conditions and order; a test keeps them in step. Read-only.
- **AC-97** `GET /activity` lists audit events newest first, for one shipment (`shipment_id`) or all, filtered by event type and actor (both repeatable), with each event's shipment and document names and the counts per event type and actor in scope before those filters. Rows carry identifiers and metadata only (AC-44), never document content. Events of a deleted shipment stay listed. Read-only.
- **AC-98** `GET /document-rows` lists every document across shipments with its shipment, status, type, page count, the newest job's pause reason when paused, its unreviewed uncertain fields and its active failed pages, filtered by status and type (repeatable) and a search over file and shipment names; counts per status and type cover the search scope before those filters. Read-only.
- **AC-99** `GET /review-queue` lists everything that needs a person across shipments (or one shipment), most urgent first: failed pages (active page-extraction-failure exceptions), AI proposals that differ from a human-confirmed value, comparisons that need review (active exceptions whose reconciliation result is Needs review, pointing at the uncertain side), and unreviewed uncertain fields; then by severity, shipment, document, page and field. Each item names the field and page to open in Inspection. Counts per kind cover the scope before the kind filter. Read-only; nothing is resolved from the queue.
- **AC-100** One usage ledger (ADR 0041) records every model call made by the app and by every evaluation run, with its source (`app` or `evaluation:<run id>`), model, tokens, status and time. Each request is reserved atomically before it is sent, so the app and an evaluation run on the same machine can never jointly exceed a model's RPM, input TPM or RPD. `GET /usage` reports totals over every source with an app vs evaluation breakdown.
