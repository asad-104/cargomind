import type { DocumentDetail, QueueDocument, ShipmentQueue } from "../../api/types";
import { DocumentsTable } from "../../app/shipments/DocumentsTab";
import type { Row } from "../../app/shipments/DocumentsTab";
import { DemoLabel, Group, Section } from "../parts";

/** Demo rows (labelled): states a scratch backend without a model cannot produce. */
const at = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

function row(
  id: string,
  file: string,
  docType: string | null,
  pages: number,
  q: Partial<QueueDocument> & { document_status: string },
): Row {
  const doc: DocumentDetail = {
    id,
    shipment_id: "demo",
    created_at: at(-12),
    updated_at: at(-1),
    original_filename: file,
    status: q.document_status,
    doc_type: docType,
    page_count: pages,
    detected_type: "pdf",
    size_bytes: 1,
    sha256: "demo",
    failure_reason: q.document_status === "failed" ? "unreadable_pdf" : null,
    classification_method: docType ? "rule" : null,
  };
  return {
    doc,
    queue: {
      document_id: id,
      failure_reason: doc.failure_reason,
      page_count: pages,
      job_id: `job-${id}`,
      job_status: null,
      position: null,
      pages_ahead: null,
      pause_reason: null,
      resume_at: null,
      error_code: null,
      estimated_wait_seconds: null,
      updated_at: at(-1),
      ...q,
    },
  };
}

const QUEUE: ShipmentQueue = {
  worker: { state: "running" },
  model: { configured: true, requests_per_minute: 15, seconds_per_request: 4 },
  blocked_reason: null,
  held_until: null,
  basis:
    "one model request per page, paced at the primary model's requests-per-minute limit; retries, cache hits and pauses change the real time",
  documents: [],
};

const MOVING = [
  row("d1", "invoice.pdf", "commercial_invoice", 2, { document_status: "processed" }),
  row("d2", "packing-list.pdf", "packing_list", 2, {
    document_status: "processing",
    estimated_wait_seconds: 8,
  }),
  row("d3", "bill-of-lading.pdf", "bill_of_lading", 1, {
    document_status: "queued",
    position: 2,
    pages_ahead: 2,
    estimated_wait_seconds: 12,
  }),
  row("d4", "certificate.pdf", null, 3, { document_status: "failed" }),
];
const PAUSED = [
  row("p1", "purchase-order.pdf", "purchase_order", 1, {
    document_status: "paused",
    pause_reason: "daily_quota_exhausted",
    resume_at: at(9 * 60),
  }),
  row("p2", "delivery-note.pdf", "delivery_instruction", 1, {
    document_status: "paused",
    pause_reason: "model_unavailable",
    resume_at: at(1),
  }),
];

export function QueueSection() {
  return (
    <Section
      id="queue"
      title="Live queue states"
      lede="The Documents tab's table in each queue state. On a shipment these values come from GET /shipments/{id}/queue and change only when the API reports a change; the rows here are labelled demo data."
    >
      <DemoLabel>Demo data — not from the API</DemoLabel>
      <Group title="Processed, processing, queued with an estimate, failed" wide>
        <div style={{ gridColumn: "1 / -1" }}>
          <DocumentsTable rows={MOVING} queue={QUEUE} thumbnails={false} />
        </div>
      </Group>
      <Group title="Paused: daily limit (resumes after reset) and provider errors" wide>
        <div style={{ gridColumn: "1 / -1" }}>
          <DocumentsTable rows={PAUSED} queue={QUEUE} thumbnails={false} />
        </div>
      </Group>
    </Section>
  );
}
