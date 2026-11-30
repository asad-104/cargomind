/**
 * The server's list filters, applied to a recorded list (recorded mode only). Each mirrors
 * its endpoint, including which counts are taken before which filter:
 * - `/shipment-summaries` (services/summaries.py): status; q in name or reference.
 * - `/exception-rows` (services/triage.py): counts before every filter; status, severity, q.
 * - `/activity` (services/worklists.py): facets before the type and actor filters.
 * - `/document-rows`: q (file or shipment name) first, then the status and type counts,
 *   then the status and type filters.
 * - `/review-queue`: counts before the kind filter.
 * Lists keep the server's order (filters only remove rows); then limit and offset apply.
 * `src/test/recorded.test.ts` checks these against real filtered API answers (probes).
 */

type Row = Record<string, unknown>;
type Page = Record<string, unknown> & { items: Row[] };

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const lower = (v: unknown): string => str(v).toLowerCase();

function slice(base: Page, rows: Row[], params: URLSearchParams): Page {
  const limit = Number(params.get("limit") ?? 50);
  const offset = Number(params.get("offset") ?? 0);
  const out: Page = { ...base, items: rows.slice(offset, offset + limit), total: rows.length };
  if ("limit" in base) out.limit = limit;
  if ("offset" in base) out.offset = offset;
  return out;
}

function anyOf(params: URLSearchParams, name: string): Set<string> | null {
  const values = params.getAll(name).filter((v) => v !== "");
  return values.length ? new Set(values) : null;
}

const summaries = (base: Page, p: URLSearchParams): Page => {
  const status = p.get("status");
  const q = (p.get("q") ?? "").trim().toLowerCase();
  const rows = base.items.filter(
    (r) =>
      (!status || r.status === status) &&
      (!q || lower(r.name).includes(q) || lower(r.reference).includes(q)),
  );
  return slice(base, rows, p);
};

function exceptionText(r: Row): string {
  const fields = Array.isArray(r.fields) ? (r.fields as unknown[]).map(str) : [];
  const docs = Array.isArray(r.documents) ? (r.documents as Row[]).map((d) => str(d.filename)) : [];
  return [
    str(r.title),
    str(r.explanation),
    str(r.shipment_name),
    str(r.rule_id),
    ...fields,
    ...docs,
  ]
    .join(" ")
    .toLowerCase();
}

const exceptionRows = (base: Page, p: URLSearchParams): Page => {
  const statuses = anyOf(p, "status");
  const severities = anyOf(p, "severity");
  const q = (p.get("q") ?? "").trim().toLowerCase();
  const rows = base.items.filter(
    (r) =>
      (!statuses || statuses.has(str(r.status))) &&
      (!severities || severities.has(str(r.severity))) &&
      (!q || exceptionText(r).includes(q)),
  );
  return slice(base, rows, p);
};

const activity = (base: Page, p: URLSearchParams): Page => {
  const types = anyOf(p, "event_type");
  const actors = anyOf(p, "actor");
  const rows = base.items.filter(
    (r) => (!types || types.has(str(r.event_type))) && (!actors || actors.has(str(r.actor))),
  );
  return slice(base, rows, p);
};

const documentRows = (base: Page, p: URLSearchParams): Page => {
  const raw = p.get("q");
  const q = (raw ?? "").trim().toLowerCase();
  const searched = raw
    ? base.items.filter(
        (r) => lower(r.original_filename).includes(q) || lower(r.shipment_name).includes(q),
      )
    : base.items;
  const byStatus: Record<string, number> = {};
  const byType: Record<string, number> = {};
  for (const r of searched) {
    const s = str(r.status);
    const t = r.doc_type == null ? "unclassified" : str(r.doc_type);
    byStatus[s] = (byStatus[s] ?? 0) + 1;
    byType[t] = (byType[t] ?? 0) + 1;
  }
  const statuses = anyOf(p, "status");
  const types = anyOf(p, "doc_type");
  const rows = searched.filter(
    (r) =>
      (!statuses || statuses.has(str(r.status))) &&
      (!types || types.has(r.doc_type == null ? "unclassified" : str(r.doc_type))),
  );
  return { ...slice(base, rows, p), by_status: byStatus, by_type: byType };
};

const reviewQueue = (base: Page, p: URLSearchParams): Page => {
  const kinds = anyOf(p, "kind");
  return slice(
    base,
    base.items.filter((r) => !kinds || kinds.has(str(r.kind))),
    p,
  );
};

/** Lists the recorded data source filters itself, with the scope parameter (if any). */
export const FILTERS: Record<
  string,
  { scope?: string; apply: (base: Page, params: URLSearchParams) => Page }
> = {
  "/shipment-summaries": { apply: summaries },
  "/exception-rows": { scope: "shipment_id", apply: exceptionRows },
  "/activity": { scope: "shipment_id", apply: activity },
  "/document-rows": { apply: documentRows },
  "/review-queue": { scope: "shipment_id", apply: reviewQueue },
};

export type { Page };
