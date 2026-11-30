/** Response shapes of the CargoMind API (`/api/v1`), mirrored from backend schemas.py. */

export type HealthModel = {
  role: string;
  model: string;
  status: "verified" | "changed" | "unverified" | "disabled";
};
export type Health = {
  status: string;
  version: string;
  database: { reachable: boolean };
  worker: { state: string; paused_jobs: number; pause_reasons: Record<string, number> };
  models: { checked: boolean; items: HealthModel[] };
};

export type ModelUsage = {
  model: string;
  role: string;
  requests_today: number;
  requests_per_day_limit: number;
  requests_last_minute: number;
  requests_per_minute_limit: number;
  input_tokens_last_minute: number;
  input_tokens_per_minute_limit: number;
  input_tokens_today: number;
  output_tokens_today: number;
  thought_tokens_today: number;
  cache_hits_today: number;
  /** Requests today by source kind, from the shared usage ledger (ADR 0041). */
  requests_today_by_source?: Partial<Record<UsageSource, number>>;
  first_attempt_valid_today?: number;
  resets_at: string;
};
export type UsageSource = "app" | "evaluation";
export type SourceUsage = {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
};
export type Usage = {
  models_today: ModelUsage[];
  /** App vs evaluation this month (one ledger, written by both; ADR 0041). */
  by_source?: Partial<Record<UsageSource, SourceUsage>>;
  evaluation_runs?: { run_id: string; requests: number; input_tokens: number }[];
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  monthly_token_budget: number;
  budget_remaining: number;
};

export type Overview = {
  shipments: { total: number; by_status: Record<string, number> };
  documents: { total: number; by_status: Record<string, number> };
  fields_needing_review: number;
  exceptions_open: { total: number; by_severity: Record<string, number> };
  reconciliation: { total: number; by_status: Record<string, number> };
};

export type PausedJob = {
  job_id: string;
  document_id: string;
  pause_reason: string | null;
  resume_at: string | null;
};
export type Queue = {
  worker: { state: string };
  counts: Record<string, number>;
  running_job_id: string | null;
  paused: PausedJob[];
  next_resume_at: string | null;
};

export type Job = {
  id: string;
  document_id: string;
  status: string;
  attempts: number;
  pause_reason: string | null;
  error_code: string | null;
  created_at: string;
  updated_at: string;
};

export type Shipment = {
  id: string;
  name: string;
  reference: string | null;
  notes: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  documents?: DocumentDetail[] | null;
};

export type AuditEvent = {
  id: string;
  event_type: string;
  actor: string;
  shipment_id: string | null;
  document_id: string | null;
  job_id: string | null;
  entity_type: string | null;
  entity_id: string | null;
  details: Record<string, unknown>;
  created_at: string;
};
export type AuditPage = { items: AuditEvent[]; total: number; limit: number; offset: number };

/** GET /activity (AC-97): facet counts are taken before the type and actor filters. */
export type ActivityEvent = AuditEvent & {
  shipment_name: string | null;
  document_name: string | null;
};
export type ActivityPage = {
  items: ActivityEvent[];
  total: number;
  limit: number;
  offset: number;
  event_types: Record<string, number>;
  actors: Record<string, number>;
};

/** GET /document-rows (AC-98). */
export type DocumentRow = {
  id: string;
  shipment_id: string;
  shipment_name: string;
  original_filename: string;
  detected_type: string;
  doc_type: string | null;
  status: string;
  failure_reason: string | null;
  pause_reason: string | null;
  page_count: number | null;
  fields_uncertain: number;
  pages_failed: number;
  created_at: string;
};
export type DocumentRows = {
  items: DocumentRow[];
  total: number;
  limit: number;
  offset: number;
  by_status: Record<string, number>;
  by_type: Record<string, number>;
};

/** GET /review-queue (AC-99), most urgent first. */
export type QueueKind = "failed_page" | "proposal" | "needs_review" | "uncertain_field";
export type QueueItem = {
  id: string;
  kind: QueueKind;
  shipment_id: string;
  shipment_name: string | null;
  document_id: string | null;
  document_name: string | null;
  page: number | null;
  field_id: string | null;
  field_path: string | null;
  exception_id: string | null;
  exception_status: string | null;
  severity: string | null;
  reason: string | null;
  created_at: string;
};
export type ReviewQueue = {
  items: QueueItem[];
  total: number;
  limit: number;
  offset: number;
  counts: Record<QueueKind, number>;
  counts_total: number;
};

export type ShipmentDocument = {
  id: string;
  shipment_id: string;
  created_at: string;
  original_filename: string;
  status: string;
  doc_type: string | null;
  page_count: number | null;
};

export type DocumentDetail = ShipmentDocument & {
  detected_type: string;
  size_bytes: number;
  sha256: string;
  failure_reason: string | null;
  classification_method: string | null;
  updated_at: string;
};

export type ShipmentStatus = "open" | "processing" | "needs_review" | "approved";

/** GET /shipment-summaries and /shipments/{id}/summary (AC-89). */
export type ShipmentSummary = Shipment & {
  documents_total: number;
  documents_by_status: Record<string, number>;
  exceptions_open: number;
  last_activity_at: string | null;
  /** True only for shipments created by the synthetic-example seed script. */
  synthetic_example: boolean;
  /** A seed-script fixture whose failed page was made by a fake model (labelled). */
  simulated_failure_fixture: boolean;
  approved_by: string | null;
  approved_at: string | null;
};
export type ShipmentSummaryPage = {
  items: ShipmentSummary[];
  total: number;
  limit: number;
  offset: number;
};

/** GET /shipments/{id}/queue (AC-90). */
export type QueueDocument = {
  document_id: string;
  document_status: string;
  failure_reason: string | null;
  page_count: number | null;
  job_id: string | null;
  job_status: string | null;
  position: number | null;
  pages_ahead: number | null;
  pause_reason: string | null;
  resume_at: string | null;
  error_code: string | null;
  estimated_wait_seconds: number | null;
  updated_at: string | null;
};
export type ShipmentQueue = {
  worker: { state: string };
  model: { configured: boolean; requests_per_minute: number; seconds_per_request: number };
  blocked_reason: string | null;
  held_until: string | null;
  basis: string;
  documents: QueueDocument[];
};

// --- Document Inspection (AC-91 to AC-93) ------------------------------------------------

export type FieldValueKind = "human_confirmed" | "uncertain" | "validated" | "ai_extracted";

export type Field = {
  id: string;
  document_id: string;
  page_number: number;
  field_path: string;
  value: string | null;
  value_kind: FieldValueKind;
  raw_value: string | null;
  normalized_value: string | null;
  human_value: string | null;
  uncertain: boolean;
  uncertain_reason: string | null;
  null_reason: string | null;
  source_excerpt: string | null;
  excerpt_verified: boolean | null;
  excerpt_match_type: string | null;
  value_in_excerpt: boolean | null;
  schema_attempt: number | null;
  validation_status: string;
  review_status: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  provider: string;
  model: string;
  model_version: string;
  prompt_version: string;
  pipeline_version: string;
  reconciliation: { result_id: string; canonical_field: string; status: string }[];
  proposal_value: string | null;
};

export type PageInfo = {
  page: number;
  source: string | null;
  has_text: boolean;
  width: number | null;
  height: number | null;
  fields: number;
  failure: { exception_id: string; status: string; explanation: string } | null;
};
export type DocumentPages = { document_id: string; page_count: number; pages: PageInfo[] };
export type PageText = {
  document_id: string;
  page: number;
  source: string | null;
  text: string | null;
};

export type EvidenceBox = { x: number; y: number; w: number; h: number };
export type FieldEvidence = {
  field_id: string;
  document_id: string;
  page: number;
  page_source: string | null;
  excerpt: string | null;
  excerpt_verified: boolean | null;
  match_type: string | null;
  method: string | null;
  occurrences: EvidenceBox[][];
  reason: string | null;
};

export type FieldHistoryEntry = {
  id: string;
  action: string;
  reviewer: string;
  note: string | null;
  before_value: string | null;
  after_value: string | null;
  created_at: string;
};

export type ValidationResult = {
  id: string;
  document_id: string;
  rule_id: string;
  rule_name: string;
  subject_key: string;
  result: string;
  severity: string;
  field_ids: string[];
  explanation: string;
  expected: string | null;
  actual: string | null;
};

export type ReconciliationResult = {
  id: string;
  canonical_field: string;
  document_a_id: string;
  document_b_id: string;
  value_a: string | null;
  value_b: string | null;
  status: string;
  explanation: string;
};

// --- Review triage (AC-94 to AC-96) -------------------------------------------------------

/** One stored field's value and evidence. */
export type Evidence = {
  field_id: string;
  document_id: string;
  document_name: string;
  page: number;
  field_path: string;
  value: string | null;
  normalized_value: string | null;
  raw_value: string | null;
  human_value: string | null;
  value_kind: "ai_extracted" | "validated" | "uncertain" | "human_confirmed";
  review_status: string;
  source_excerpt: string | null;
  excerpt_verified: boolean | null;
  excerpt_match_type: string | null;
  uncertain_reason: string | null;
};

export type MatrixDocument = {
  id: string;
  filename: string;
  doc_type: string | null;
  status: string;
};
export type MatrixCell = {
  state: "value" | "missing" | "not_comparable";
  evidence?: Evidence | null;
  reason?: string | null;
};
export type MatrixPair = {
  result_id: string;
  status: string;
  explanation: string;
  document_a_id: string;
  document_b_id: string;
  value_a: string | null;
  value_b: string | null;
  a: Evidence | null;
  b: Evidence | null;
};
export type MatrixRow = {
  canonical_field: string;
  status: string;
  counts: Record<string, number>;
  cells: Record<string, MatrixCell>;
  pairs: MatrixPair[];
};
export type ReconciliationMatrix = {
  shipment_id: string;
  documents: MatrixDocument[];
  rows: MatrixRow[];
};

export type ExceptionStatus = "open" | "in_review" | "resolved" | "dismissed";
export type ExceptionRow = {
  id: string;
  shipment_id: string;
  document_id: string | null;
  source_type: string;
  source_id: string;
  severity: "critical" | "high" | "medium" | "low";
  status: ExceptionStatus;
  title: string;
  explanation: string;
  reviewer: string | null;
  status_changed_at: string | null;
  resolution_note: string | null;
  dismiss_reason: string | null;
  source_changed: boolean;
  source_changed_at: string | null;
  created_at: string;
  kind: "validation" | "reconciliation" | "page_failure" | "proposal";
  fields: string[];
  page: number | null;
  rule_id: string | null;
  documents: { id: string; filename: string }[];
  shipment_name: string;
};
export type ExceptionRows = {
  items: ExceptionRow[];
  total: number;
  counts: {
    status: Record<ExceptionStatus, number>;
    severity: Record<string, number>;
    source_changed: number;
  };
};
export type ExceptionSource = {
  kind: "validation" | "reconciliation" | "proposal" | "page_failure";
  rule_id?: string | null;
  rule_name?: string | null;
  result?: string | null;
  severity?: string | null;
  explanation?: string | null;
  expected?: string | null;
  actual?: string | null;
  fields?: Evidence[];
  canonical_field?: string | null;
  status?: string | null;
  value_a?: string | null;
  value_b?: string | null;
  document_a_id?: string | null;
  document_b_id?: string | null;
  a?: Evidence | null;
  b?: Evidence | null;
  field?: Evidence | null;
  proposal_value?: string | null;
  document_id?: string | null;
  document_name?: string | null;
  page?: number | null;
};
export type ExceptionHistory = {
  at: string;
  event: "created" | "status_changed" | "source_changed" | "source_restored";
  actor: string;
  note: string | null;
  from_status: string | null;
  to_status: string | null;
};
export type ExceptionDetail = ExceptionRow & {
  source: ExceptionSource | null;
  history: ExceptionHistory[];
};

export type ApprovalItem = {
  kind: "exception" | "document";
  id: string;
  label: string;
  status: string;
  severity: string | null;
  reason?: string | null;
  pause_reason?: string | null;
  exception_kind?: ExceptionRow["kind"] | null;
  fields?: string[];
  page?: number | null;
  rule_id?: string | null;
  documents?: string[];
};
export type ApprovalBlocker = {
  code: "no_documents" | "open_exceptions" | "source_changed" | "documents_not_ready";
  items: ApprovalItem[];
};
export type ApprovalState = {
  shipment_id: string;
  status: string;
  approved: boolean;
  ready: boolean;
  api_code: string | null;
  blockers: ApprovalBlocker[];
  last_approval: { reviewer: string; at: string; note: string | null } | null;
  approval_removed: {
    at: string;
    document_id: string | null;
    document_name: string | null;
    reason: string;
  } | null;
};
