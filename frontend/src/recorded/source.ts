/**
 * The recorded data source (recorded mode only; AC-48 to AC-50, ADR 0042). It answers the
 * app's API reads from static files exported from real recorded evaluation outputs
 * (`frontend/recorded/public/recorded/`, written by backend/scripts/export_recorded_demo.py):
 * - an exact snapshot of the request, when one was saved;
 * - otherwise, for the filterable lists, the full recorded list of that scope with the
 *   server's own filters applied (filters.ts);
 * - otherwise a "not in the recorded demo" error, shown by the screen's error state.
 * Every file is fetched from this site (BASE_URL), never from `/api` or a model provider.
 */
import { FILTERS, type Page } from "./filters";
import { pathOf, requestKey } from "./keys";

type Entry = { file: string; type: string; disposition?: string };
type Index = { keys: Record<string, Entry>; bases: Record<string, Record<string, string>> };
export type RecordedSource = {
  run_id: string;
  split: string;
  run_git_commit: string;
  dataset_manifest_sha256: string;
  bundles: { bundle: string; documents: { file: string; model_versions: string[] }[] }[];
};
export type RecordedManifest = {
  generator: string;
  /** SHA-256 of the export script: with the sources, it fixes every file byte for byte. */
  generator_sha256: string;
  /** The snapshot's time: the latest recorded event, not the time of the export. */
  as_of: string;
  note: string;
  sources: RecordedSource[];
};

const ROOT = `${import.meta.env.BASE_URL}recorded/`;
let index: Index | null = null;
let manifest: RecordedManifest | null = null;

export class NotRecordedError extends Error {
  constructor(readonly path: string) {
    super("This view is not part of the recorded demo.");
    this.name = "NotRecordedError";
  }
}

async function json<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`recorded file missing: ${url}`);
  return (await response.json()) as T;
}

/** Load the index and manifest once, before the app renders. */
export async function loadRecorded(): Promise<void> {
  [index, manifest] = await Promise.all([
    json<Index>(`${ROOT}index.json`),
    json<RecordedManifest>(`${ROOT}manifest.json`),
  ]);
}

/** For tests: use an index without fetching it. */
export function setRecordedIndex(value: Index, value2: RecordedManifest | null = null): void {
  index = value;
  manifest = value2;
}

export const recordedManifest = (): RecordedManifest | null => manifest;

const fileUrl = (file: string) => `${ROOT}r/${file}`;

function entry(url: string): Entry | undefined {
  return index?.keys[requestKey(url)];
}

/** The static URL of a recorded image or file (an `<img src>`), or null if not recorded. */
export function recordedFileUrl(apiPath: string): string | null {
  const e = entry(apiPath);
  return e ? fileUrl(e.file) : null;
}

/** The nearest recorded page-image width at or above `need` (else the widest). */
export function recordedImageUrl(documentId: string, page: number, widths: readonly number[]) {
  const base = `/documents/${documentId}/pages/${String(page)}/image?width=`;
  const recorded = widths.filter((w) => entry(base + String(w)));
  return (need: number): string | null => {
    const width = recorded.find((w) => w >= need) ?? recorded[recorded.length - 1];
    return width === undefined ? null : recordedFileUrl(base + String(width));
  };
}

export async function recordedGet<T>(url: string): Promise<T> {
  const e = entry(url);
  if (e) return json<T>(fileUrl(e.file));
  const path = pathOf(url);
  const filter = FILTERS[path];
  if (filter && index) {
    const params = new URLSearchParams(url.split("?", 2)[1] ?? "");
    const scope = filter.scope ? (params.get(filter.scope) ?? "") : "";
    const file = index.bases[path]?.[scope];
    if (file) return filter.apply(await json<Page>(fileUrl(file)), params) as T;
  }
  throw new NotRecordedError(path);
}

export async function recordedDownload(url: string): Promise<{ blob: Blob; filename: string }> {
  const e = entry(url);
  if (!e) throw new NotRecordedError(pathOf(url));
  const response = await fetch(fileUrl(e.file));
  if (!response.ok) throw new NotRecordedError(pathOf(url));
  const filename = /filename="([^"]+)"/.exec(e.disposition ?? "")?.[1] ?? "export";
  return { blob: new Blob([await response.blob()], { type: e.type }), filename };
}
