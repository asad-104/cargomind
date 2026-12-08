/**
 * How Document Inspection groups and labels fields. Everything here describes real field
 * data from GET /documents/{id}/fields; nothing is invented.
 */
import type { Field, FieldValueKind } from "../../api/types";
import type { ValueKind } from "../../components/ValueKindTag/ValueKindTag";
import type { Status } from "../../tokens/tokens";
import { humanize } from "../home/format";

export const KIND_TAG: Record<FieldValueKind, ValueKind> = {
  ai_extracted: "ai",
  validated: "validated",
  uncertain: "uncertain",
  human_confirmed: "human",
};

/** Field kinds as the backend's normalizer sees them (pipeline/schemas.py FIELD_KINDS). */
const LEAF_KINDS: Record<string, string> = {
  invoice_total: "money",
  total_amount: "money",
  unit_price: "money",
  line_total: "money",
  gross_weight: "weight",
  net_weight: "weight",
  package_count: "count",
  quantity: "quantity",
  total_quantity: "quantity",
  invoice_date: "date",
  order_date: "date",
  currency: "currency",
  container_numbers: "container",
};
export function fieldKind(path: string): string {
  if (path.endsWith(".name") && /^(shipper|consignee)\./.test(path)) return "party";
  if (path.endsWith(".address")) return "address";
  const leaf = path.split(".").pop()?.split("[")[0] ?? path;
  return LEAF_KINDS[leaf] ?? "text";
}

const LABELS: Record<string, string> = {
  invoice_number: "Invoice number",
  packing_list_number: "Packing list number",
  bl_number: "B/L number",
  po_number: "PO number",
  reference_number: "Reference",
  certificate_number: "Certificate number",
  invoice_date: "Invoice date",
  order_date: "Order date",
  currency: "Currency",
  "shipper.name": "Shipper",
  "shipper.address": "Shipper address",
  "consignee.name": "Consignee",
  "consignee.address": "Consignee address",
  origin: "Origin (loading)",
  destination: "Destination (discharge)",
  invoice_total: "Invoice total",
  total_amount: "Total amount",
  total_quantity: "Total quantity",
  package_count: "Packages",
  gross_weight: "Gross weight",
  net_weight: "Net weight",
  unit_price: "Unit price",
  line_total: "Line total",
};

export function fieldLabel(path: string): string {
  const container = /^container_numbers\[(\d+)\]$/.exec(path);
  if (container) return `Container ${String(Number(container[1]) + 1)}`;
  const line = /^line_items\[(\d+)\]\.(.+)$/.exec(path);
  if (line?.[2]) return `Line ${String(Number(line[1]) + 1)} · ${fieldLabel(line[2])}`;
  return LABELS[path] ?? humanize(path.replace(/\./g, " "));
}

export type GroupId =
  "document" | "parties" | "places" | "totals" | "containers" | "lines" | "other";
export const GROUPS: { id: GroupId; title: string }[] = [
  { id: "document", title: "Document" },
  { id: "parties", title: "Parties" },
  { id: "places", title: "Places" },
  { id: "totals", title: "Totals and weights" },
  { id: "containers", title: "Containers" },
  { id: "lines", title: "Line items" },
  { id: "other", title: "Other" },
];

const GROUP_OF: Record<string, GroupId> = {
  invoice_number: "document",
  packing_list_number: "document",
  bl_number: "document",
  po_number: "document",
  reference_number: "document",
  certificate_number: "document",
  invoice_date: "document",
  order_date: "document",
  currency: "document",
  "shipper.name": "parties",
  "shipper.address": "parties",
  "consignee.name": "parties",
  "consignee.address": "parties",
  origin: "places",
  destination: "places",
  invoice_total: "totals",
  total_amount: "totals",
  total_quantity: "totals",
  package_count: "totals",
  gross_weight: "totals",
  net_weight: "totals",
};

export function groupOf(path: string): GroupId {
  if (path.startsWith("line_items[")) return "lines";
  if (path.startsWith("container_numbers[")) return "containers";
  return GROUP_OF[path] ?? "other";
}

const ORDER = Object.keys(GROUP_OF);
const rank = (path: string) => {
  const i = ORDER.indexOf(path);
  return i === -1 ? ORDER.length : i;
};
const index = (path: string) => Number(/\[(\d+)\]/.exec(path)?.[1] ?? 0);

export type LineRow = { index: number; cells: Record<string, Field> };

export type Grouped = {
  groups: { id: GroupId; title: string; fields: Field[] }[];
  lines: { columns: string[]; rows: LineRow[] };
  /** Fields in the order the keyboard moves through them (groups, then line cells). */
  order: Field[];
};

const LINE_COLUMNS = ["description", "quantity", "unit_price", "line_total"];

/**
 * A field read on every page of a multi-page document has one row per page, and the pages
 * that do not state it say "Not stated". When another page states the value, those empty
 * rows are left out (they repeated the label two or three times with nothing to check); a
 * field stated on no page keeps one "Not stated" row, and any row a person has reviewed
 * always stays. The API still holds every page's row.
 */
export function withoutRedundantEmpty(fields: Field[]): Field[] {
  const stated = new Set(fields.filter((f) => f.value !== null).map((f) => f.field_path));
  const keptEmpty = new Set<string>();
  return fields.filter((f) => {
    if (f.value !== null || f.review_status !== "unreviewed") return true;
    if (stated.has(f.field_path) || keptEmpty.has(f.field_path)) return false;
    keptEmpty.add(f.field_path);
    return true;
  });
}

export function groupFields(all: Field[]): Grouped {
  const fields = withoutRedundantEmpty(all);
  const byGroup = new Map<GroupId, Field[]>();
  for (const f of fields) {
    const g = groupOf(f.field_path);
    byGroup.set(g, [...(byGroup.get(g) ?? []), f]);
  }
  const groups = GROUPS.filter((g) => g.id !== "lines")
    .map((g) => ({
      ...g,
      fields: [...(byGroup.get(g.id) ?? [])].sort(
        (a, b) =>
          rank(a.field_path) - rank(b.field_path) ||
          index(a.field_path) - index(b.field_path) ||
          a.page_number - b.page_number,
      ),
    }))
    .filter((g) => g.fields.length > 0);

  const rows = new Map<number, LineRow>();
  const seen = new Set<string>();
  for (const f of byGroup.get("lines") ?? []) {
    const m = /^line_items\[(\d+)\]\.(.+)$/.exec(f.field_path);
    if (!m?.[2]) continue;
    const i = Number(m[1]);
    const row = rows.get(i) ?? { index: i, cells: {} };
    row.cells[m[2]] = f;
    rows.set(i, row);
    seen.add(m[2]);
  }
  const columns = [
    ...LINE_COLUMNS.filter((c) => seen.has(c)),
    ...[...seen].filter((c) => !LINE_COLUMNS.includes(c)).sort(),
  ];
  const lineRows = [...rows.values()].sort((a, b) => a.index - b.index);
  const order = [
    ...groups.flatMap((g) => g.fields),
    ...lineRows.flatMap((r) => columns.map((c) => r.cells[c]).filter((f): f is Field => !!f)),
  ];
  return { groups, lines: { columns, rows: lineRows }, order };
}

/** Validation status of a field as a badge (status always icon or dot plus text). */
export function validationBadge(status: string): { tone: Status; label: string } | null {
  if (status === "passed") return { tone: "validated", label: "Rules passed" };
  if (status === "failed") return { tone: "mismatch", label: "Rule failed" };
  return null; // not_validated / not_applicable: nothing to show in the row
}

const REC: Record<string, { tone: Status; label: string; weight: number }> = {
  mismatch: { tone: "mismatch", label: "Mismatch", weight: 5 },
  missing_value: { tone: "review", label: "Missing elsewhere", weight: 4 },
  needs_review: { tone: "review", label: "Needs review", weight: 3 },
  not_comparable: { tone: "paused", label: "Not comparable", weight: 2 },
  match: { tone: "validated", label: "Matches", weight: 1 },
};
export const reconciliationBadge = (status: string) =>
  REC[status] ?? { tone: "paused" as Status, label: humanize(status), weight: 0 };

/** The most important reconciliation status of a field (mismatch first). */
export function worstReconciliation(field: Field): { tone: Status; label: string } | null {
  let best: { tone: Status; label: string; weight: number } | null = null;
  for (const r of field.reconciliation) {
    const b = reconciliationBadge(r.status);
    if (!best || b.weight > best.weight) best = b;
  }
  return best;
}

export const MATCH_TYPES: Record<string, string> = {
  verbatim: "Found exactly as written on the page.",
  normalized: "Found on the page after ignoring case and spacing.",
  normalized_spacing:
    "Found on the page after ignoring case and spacing, including the space between a number and its unit.",
};

export const LOCATE_REASONS: Record<string, string> = {
  no_excerpt: "The model gave no excerpt for this value, so there is nothing to highlight.",
  excerpt_not_verified:
    "The excerpt was not found on the cited page, so it is not highlighted. The value stays uncertain.",
  no_page_text:
    "This page has no independent text (no text layer and no OCR), so the excerpt cannot be located.",
  ocr_unavailable: "Text recognition is not available, so word positions cannot be read.",
  positions_unavailable: "The page's text positions could not be read.",
  not_located:
    "The excerpt is verified in the page text, but its position on the image could not be found.",
};
