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
  input_tokens_today: number;
  output_tokens_today: number;
  cache_hits_today: number;
  resets_at: string;
};
export type Usage = {
  models_today: ModelUsage[];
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
