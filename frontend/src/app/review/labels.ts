/**
 * Plain-words labels for review triage: reconciliation statuses, exception severities,
 * lifecycle statuses and kinds, and approval blockers. Each describes a real API value.
 */
import type { ExceptionRow } from "../../api/types";
import type { Status } from "../../tokens/tokens";
import { humanize } from "../home/format";
import { fieldLabel } from "../inspection/fieldModel";

export type Badge = { tone: Status; label: string };

export const REC_STATUS: Record<string, Badge> = {
  mismatch: { tone: "mismatch", label: "Mismatch" },
  missing_value: { tone: "review", label: "Missing value" },
  needs_review: { tone: "review", label: "Needs review" },
  not_comparable: { tone: "paused", label: "Not comparable" },
  match: { tone: "validated", label: "Match" },
};
export const recBadge = (s: string): Badge =>
  REC_STATUS[s] ?? { tone: "paused", label: humanize(s) };

export const SEVERITY: Record<string, Badge> = {
  critical: { tone: "failed", label: "Critical" },
  high: { tone: "mismatch", label: "High" },
  medium: { tone: "review", label: "Medium" },
  low: { tone: "extracted", label: "Low" },
};
export const severityBadge = (s: string): Badge =>
  SEVERITY[s] ?? { tone: "extracted", label: humanize(s) };

export const EXC_STATUS: Record<string, Badge> = {
  open: { tone: "review", label: "Open" },
  in_review: { tone: "extracted", label: "In review" },
  resolved: { tone: "resolved", label: "Resolved" },
  dismissed: { tone: "paused", label: "Dismissed" },
};
export const exceptionBadge = (s: string): Badge =>
  EXC_STATUS[s] ?? { tone: "paused", label: humanize(s) };

/** Canonical reconciliation fields ("shipper", "gross_weight") as row labels. */
export const canonicalLabel = (name: string): string =>
  name === "shipper" || name === "consignee" ? humanize(name) : fieldLabel(name);

/** "Rule INV-TOT-001", "Mismatch", "Page not read", "AI proposal". */
export function kindLabel(e: Pick<ExceptionRow, "kind" | "title" | "rule_id">): string {
  if (e.kind === "validation") return `Rule ${e.rule_id ?? ""}`.trim();
  if (e.kind === "page_failure") return "Page not read";
  if (e.kind === "proposal") return "AI proposal";
  return e.title.split(":")[0] ?? "Reconciliation";
}

/** "Gross weight", "Page 2", "Line 1 · Quantity +1". */
export function fieldsLabel(e: Pick<ExceptionRow, "kind" | "fields" | "page">): string {
  if (e.kind === "page_failure") return e.page ? `Page ${String(e.page)}` : "Page";
  const [first, ...rest] = e.fields;
  if (!first) return "—";
  const label = e.kind === "reconciliation" ? canonicalLabel(first) : fieldLabel(first);
  return rest.length ? `${label} +${String(rest.length)}` : label;
}

/** The inspector heading: what is wrong, and with which field. */
export function headingFor(
  e: Pick<ExceptionRow, "kind" | "title" | "fields" | "page" | "rule_id">,
): string {
  if (e.kind === "validation" || e.kind === "page_failure") return e.title;
  return `${kindLabel(e)}: ${fieldsLabel(e)}`;
}

export const SOURCE_CHANGED_TEXT = "Condition no longer present — review to resolve";

export const BLOCKER_TEXT: Record<string, { title: string; text: string }> = {
  no_documents: {
    title: "No documents",
    text: "A shipment needs at least one processed document before it can be approved.",
  },
  open_exceptions: {
    title: "Exceptions still open or in review",
    text: "Resolve or dismiss each one. Approval never closes an exception for you.",
  },
  source_changed: {
    title: "Exceptions whose condition is no longer present",
    text: "A later run no longer shows the problem, but a person has to review and close each one.",
  },
  documents_not_ready: {
    title: "Documents not ready",
    text: "Every document must be processed. Queued, processing, paused and failed documents block approval.",
  },
};

/** Kind messages for the lifecycle endpoint's refusals. */
export const LIFECYCLE_ERRORS: Record<string, string> = {
  reason_required: "Dismissing needs a reason. It is kept in the audit trail.",
  note_required: "Reopening needs a note saying why. It is kept in the audit trail.",
  invalid_transition:
    "This exception changed since it was shown (someone else may have moved it). It has been refreshed.",
  reviewer_required: "Enter your name first. Every review action records who made it.",
};
