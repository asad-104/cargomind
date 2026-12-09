/**
 * Plain-words labels for the Shipments screens. Every label describes a real API value
 * (status, pause reason, error code); nothing here invents state.
 */
import { ApiError } from "../../api/client";
import type { Status } from "../../tokens/tokens";
import { humanize, relativeTime } from "../home/format";

export type Badge = { tone: Status; label: string };

export const SHIPMENT_STATUS: Record<string, Badge> = {
  open: { tone: "validated", label: "Open" },
  processing: { tone: "extracted", label: "Processing" },
  needs_review: { tone: "review", label: "Needs review" },
  approved: { tone: "confirmed", label: "Approved" },
};
export const shipmentBadge = (status: string): Badge =>
  SHIPMENT_STATUS[status] ?? { tone: "validated", label: humanize(status) };

export const SHIPMENT_FILTERS = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "processing", label: "Processing" },
  { id: "needs_review", label: "Needs review" },
  { id: "approved", label: "Approved" },
] as const;

const DOCUMENT_STATUS: Record<string, Badge> = {
  uploaded: { tone: "extracted", label: "Uploaded" },
  queued: { tone: "extracted", label: "Queued" },
  processing: { tone: "extracted", label: "Processing" },
  paused: { tone: "paused", label: "Paused" },
  processed: { tone: "validated", label: "Processed" },
  failed: { tone: "failed", label: "Failed" },
  rejected: { tone: "failed", label: "Rejected" },
};
export const documentBadge = (status: string): Badge =>
  DOCUMENT_STATUS[status] ?? { tone: "extracted", label: humanize(status) };

const DOC_TYPES: Record<string, string> = {
  commercial_invoice: "Commercial invoice",
  packing_list: "Packing list",
  bill_of_lading: "Bill of lading",
  purchase_order: "Purchase order",
  delivery_instruction: "Delivery instruction",
  supporting_certificate: "Supporting certificate",
  other_unknown: "Other or unknown",
};
export const docTypeLabel = (t: string | null): string =>
  t ? (DOC_TYPES[t] ?? humanize(t)) : "Not classified yet";

/** Why a document (or the whole queue) is waiting, in plain words. */
const PAUSES: Record<string, { title: string; text: string }> = {
  daily_quota_exhausted: {
    title: "Daily model limit reached",
    text: "The model's free daily request limit is used up. Processing continues on its own after the daily reset.",
  },
  rate_limited: {
    title: "Per-minute limit reached",
    text: "The model's per-minute request limit was reached. Processing continues on its own shortly.",
  },
  model_unavailable: {
    title: "Model service unavailable",
    text: "The model service returned errors. CargoMind waits and tries again; nothing has failed.",
  },
  budget_exhausted: {
    title: "Monthly token budget used",
    text: "This month's token budget is used up. Processing continues when the next month starts.",
  },
  provider_quota: {
    title: "Provider quota reached",
    text: "The model provider reported a quota limit. Processing continues after it resets.",
  },
  model_unconfigured: {
    title: "No model set up",
    text: "No AI model is configured for this workspace, so documents wait here until one is set up.",
  },
  model_version_changed: {
    title: "Model version changed",
    text: "The model's version differs from the one that was checked. Processing waits until a person confirms the new version.",
  },
  model_version_unverified: {
    title: "Model version not checked",
    text: "The model's version has not been checked yet. Processing waits until a person confirms it.",
  },
  provider_auth: {
    title: "Model key rejected",
    text: "The model provider did not accept the API key. Processing waits until the key is fixed.",
  },
  free_tier_verification_required: {
    title: "Provider account needs verification",
    text: "The model provider asks for account verification before it accepts requests.",
  },
  billing_required: {
    title: "Provider asks for billing",
    text: "The model provider asks for billing details. CargoMind uses the free tier only, so processing waits.",
  },
  ocr_unavailable: {
    title: "Text recognition unavailable",
    text: "The OCR engine could not run, so scanned pages wait until it is available.",
  },
  delimiter_collision: {
    title: "Document text needs a look",
    text: "The document's text could not be safely wrapped for the model. A person should check it.",
  },
  database_busy: {
    title: "Database busy",
    text: "The database was locked by another task. CargoMind tries again in about 30 seconds; nothing has failed.",
  },
  storage_full: {
    title: "Disk full",
    text: "The disk is full, so results could not be saved. Free some space; CargoMind tries again every 10 minutes.",
  },
  worker_disabled: {
    title: "Processing is switched off",
    text: "The background worker is not enabled for this workspace, so documents stay queued.",
  },
  worker_stopped: {
    title: "Processing has stopped",
    text: "The background worker is not running, so documents stay queued until it restarts.",
  },
};
export const pauseExplanation = (code: string | null): { title: string; text: string } =>
  (code ? PAUSES[code] : undefined) ?? {
    title: code ? humanize(code) : "Paused",
    text: "Processing is waiting. It continues when the reason is resolved.",
  };

const FAILURES: Record<string, string> = {
  unreadable_pdf: "The PDF could not be read (it may be damaged or encrypted).",
  decompression_limit_exceeded: "The PDF expands to more data than allowed, so it was not opened.",
  parse_timeout: "Reading the PDF took too long and was stopped.",
  parse_memory_exceeded: "Reading the PDF needed more memory than allowed.",
  parse_crashed: "The PDF reader stopped unexpectedly on this file.",
  too_many_pages: "The document has more pages than allowed.",
};
export const failureText = (code: string | null): string =>
  code ? (FAILURES[code] ?? humanize(code)) : "No reason was recorded.";

/** Kind upload feedback from the API's single error shape (415/413/422/409). */
export function uploadErrorText(name: string, error: unknown): { title: string; text: string } {
  if (!(error instanceof ApiError)) {
    return { title: `${name} was not uploaded`, text: "Something went wrong. Try again." };
  }
  switch (error.code) {
    case "unsupported_media_type":
      return {
        title: `${name} is not a PDF, PNG or JPEG`,
        text: "CargoMind reads PDF, PNG and JPEG files. The type is checked from the file's content, not its name.",
      };
    case "payload_too_large":
      return { title: `${name} is too large`, text: `${error.message}. Try a smaller file.` };
    case "duplicate_document":
      return {
        title: `${name} is already in this shipment`,
        text: "The same file was uploaded before, so it was not added again.",
      };
    case "empty_file":
      return { title: `${name} is empty`, text: "The file has no content." };
    case "too_many_pages":
      return { title: `${name} has too many pages`, text: error.message };
    case "too_many_pixels":
      return { title: `${name} is too large an image`, text: error.message };
    case "unreadable_image":
      return { title: `${name} could not be read`, text: "The image file appears to be damaged." };
    case "network_error":
      return { title: `${name} was not uploaded`, text: "The CargoMind API could not be reached." };
    default:
      return { title: `${name} was not uploaded`, text: error.message };
  }
}

/** "about 3 min", "about 40 s" — an estimate from the configured limits, never a promise. */
export function waitText(seconds: number): string {
  if (seconds < 60) return `about ${String(Math.max(Math.round(seconds / 5) * 5, 5))} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 120) return `about ${String(minutes)} min`;
  return `about ${String(Math.round(minutes / 60))} h`;
}

/** A future time in words: "in under a minute", "in 9 hours" (never "just now"). */
export function untilText(iso: string, now = Date.now()): string {
  const seconds = (new Date(iso).getTime() - now) / 1000;
  if (seconds <= 0) return "shortly";
  if (seconds < 60) return "in under a minute";
  return relativeTime(iso, now);
}
