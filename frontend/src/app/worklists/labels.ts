/**
 * Plain-words labels for the work lists (Activity, Documents, Review queue). Every label
 * describes a stored value (event type, details key, queue kind); nothing is inferred.
 */
import type { ActivityEvent, QueueItem, QueueKind } from "../../api/types";
import type { Status } from "../../tokens/tokens";
import { humanize } from "../home/format";
import { canonicalLabel } from "../review/labels";
import { inspectionHref } from "../review/Evidence";

export const EVENT_LABELS: Record<string, string> = {
  shipment_created: "Shipment created",
  shipment_updated: "Shipment edited",
  shipment_deleted: "Shipment deleted",
  shipment_approved: "Shipment approved",
  shipment_approval_invalidated: "Approval removed",
  upload_accepted: "Document uploaded",
  upload_duplicate: "Duplicate upload refused",
  upload_rejected: "Upload rejected",
  job_enqueued: "Queued for processing",
  job_claimed: "Processing started",
  job_succeeded: "Processing finished",
  job_cancelled: "Processing cancelled",
  job_resumed: "Processing resumed",
  job_reset_on_startup: "Processing reset at startup",
  document_classified: "Document classified",
  document_finalized: "Results saved",
  document_failed: "Document failed",
  document_deleted: "Document deleted",
  document_reprocess_requested: "Reprocess requested",
  page_extraction_failed: "Page not read",
  extraction_repaired: "Model output repaired",
  field_reviewed: "Field reviewed",
  exception_created: "Exception raised",
  exception_status_changed: "Exception status changed",
  exception_source_changed: "Exception condition no longer present",
  exception_source_restored: "Exception condition present again",
  synthetic_example_seeded: "Seeded as a synthetic example",
  fixture_simulated_failure: "Simulated failure fixture made",
};
export const eventLabel = (type: string): string => EVENT_LABELS[type] ?? humanize(type);

/** Approval events stand out in the timeline: badge plus text, never colour alone. */
export const EVENT_BADGES: Record<string, { tone: Status; label: string }> = {
  shipment_approved: { tone: "confirmed", label: "Approved" },
  shipment_approval_invalidated: { tone: "review", label: "Approval removed" },
  page_extraction_failed: { tone: "failed", label: "Not read" },
  document_failed: { tone: "failed", label: "Failed" },
  upload_rejected: { tone: "failed", label: "Rejected" },
};

const STATUS_WORDS: Record<string, string> = {
  open: "Open",
  in_review: "In review",
  resolved: "Resolved",
  dismissed: "Dismissed",
};

/** A short, content-free summary of an event's details (identifiers and metadata only). */
export function eventSummary(e: ActivityEvent): string | null {
  const d = e.details;
  const str = (key: string): string | null => {
    const v = d[key];
    return typeof v === "string" || typeof v === "number" ? String(v) : null;
  };
  switch (e.event_type) {
    case "field_reviewed": {
      const path = str("field_path");
      const action = str("action");
      return path ? `${canonicalLabel(path)}${action ? ` · ${humanize(action)}` : ""}` : null;
    }
    case "exception_status_changed": {
      const from = str("from");
      const to = str("to");
      return from && to ? `${STATUS_WORDS[from] ?? from} → ${STATUS_WORDS[to] ?? to}` : null;
    }
    case "exception_created":
      return str("severity") ? `${humanize(str("severity") ?? "")} severity` : null;
    case "document_classified":
      return str("doc_type") ? humanize(str("doc_type") ?? "") : null;
    case "page_extraction_failed":
      return str("page") ? `Page ${str("page") ?? ""}` : null;
    case "upload_accepted":
      return str("page_count")
        ? `${str("page_count") ?? ""} ${str("page_count") === "1" ? "page" : "pages"}`
        : null;
    case "shipment_approval_invalidated":
      return str("reason") ? humanize(str("reason") ?? "") : null;
    case "fixture_simulated_failure":
      return str("failed_page");
    default:
      return null;
  }
}

/** Where an event's entity can be opened, if it still exists in the app. */
export function eventLink(e: ActivityEvent): { to: string; label: string } | null {
  const sid = e.shipment_id;
  // No name means the shipment no longer exists (its audit events are kept): no link.
  if (!sid || !e.shipment_name || e.event_type === "shipment_deleted") return null;
  if (e.entity_type === "exception" && e.entity_id) {
    return { to: `/shipments/${sid}?tab=exceptions&exception=${e.entity_id}`, label: "Exception" };
  }
  if (e.entity_type === "field" && e.entity_id && e.document_id) {
    return { to: inspectionHref(sid, e.document_id, e.entity_id), label: "Field" };
  }
  if (e.document_id && e.event_type !== "document_deleted") {
    return { to: inspectionHref(sid, e.document_id), label: "Document" };
  }
  return { to: `/shipments/${sid}`, label: "Shipment" };
}

type KindMeta = { label: string; tone: Status; hint: string };
const QUEUE_META: Record<QueueKind, KindMeta> = {
  failed_page: {
    label: "Page not read",
    tone: "failed",
    hint: "No values were extracted from this page. Check it and reprocess, or record why it is not needed.",
  },
  proposal: {
    label: "AI proposal",
    tone: "review",
    hint: "A reprocess produced an AI value that differs from the human-confirmed one. The human value is kept.",
  },
  needs_review: {
    label: "Needs review",
    tone: "review",
    hint: "Two documents could not be compared reliably because one value is uncertain.",
  },
  uncertain_field: {
    label: "Uncertain value",
    tone: "review",
    hint: "The value's evidence could not be verified on its page. Confirm or correct it.",
  },
};
/** In the queue's priority order (the API's order). */
const ORDER: QueueKind[] = ["failed_page", "proposal", "needs_review", "uncertain_field"];
export const QUEUE_KINDS = ORDER.map((id) => ({ id, ...QUEUE_META[id] }));
export const queueKind = (id: QueueKind): KindMeta & { id: QueueKind } => ({
  id,
  ...QUEUE_META[id],
});

/** Inspection at the item's field (or the document, for a page that was not read). */
export function queueHref(item: QueueItem): string | null {
  if (!item.document_id) return null;
  const base = inspectionHref(item.shipment_id, item.document_id, item.field_id);
  if (item.kind === "failed_page" && item.page) {
    return `${base}${base.includes("?") ? "&" : "?"}page=${String(item.page)}`;
  }
  return base;
}

export const queueSubject = (item: QueueItem): string =>
  item.field_path
    ? canonicalLabel(item.field_path)
    : item.page
      ? `Page ${String(item.page)}`
      : "Document";
