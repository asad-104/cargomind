/**
 * Recorded demo data layer (AC-48 to AC-50, ADR 0042).
 * - The recorded filters reproduce the real API's filtered answers exactly: each probe was
 *   saved by the export script from the real API on the same data.
 * - Request keys match the export script's normalisation.
 * - In recorded mode the client answers reads from snapshots and refuses writes, without
 *   ever calling fetch on /api.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import index from "../../recorded/public/recorded/index.json";
import probes from "../../recorded/probes.json";
import { FILTERS, type Page } from "../recorded/filters";
import { pathOf, requestKey } from "../recorded/keys";

const files = import.meta.glob<Page>("../../recorded/public/recorded/r/*.json", {
  import: "default",
});
const load = async (file: string): Promise<Page> => {
  const loader = files[`../../recorded/public/recorded/r/${file}`];
  if (!loader) throw new Error(`missing recorded file ${file}`);
  return loader();
};

type Probe = { key: string; body: unknown };

describe("recorded filters", () => {
  it("has probes for every filtered list", () => {
    const paths = new Set((probes as Probe[]).map((p) => pathOf(p.key)));
    expect([...paths].sort()).toEqual(Object.keys(FILTERS).sort());
  });

  for (const probe of probes as Probe[]) {
    it(`reproduces the API for ${probe.key.replace(/[0-9a-f]{32}/g, "<id>")}`, async () => {
      const path = pathOf(probe.key);
      const filter = FILTERS[path];
      expect(filter).toBeDefined();
      const params = new URLSearchParams(probe.key.split("?", 2)[1] ?? "");
      const scope = filter?.scope ? (params.get(filter.scope) ?? "") : "";
      const bases = (index.bases as Record<string, Record<string, string>>)[path] ?? {};
      const file = bases[scope];
      expect(file).toBeDefined();
      const base = await load(file ?? "");
      expect(filter?.apply(base, params)).toEqual(probe.body);
    });
  }
});

describe("request keys", () => {
  it("sort the query by name, then value, like the export script", () => {
    expect(requestKey("/exception-rows?status=open&limit=200&status=in_review")).toBe(
      "/exception-rows?limit=200&status=in_review&status=open",
    );
    expect(requestKey("/overview")).toBe("/overview");
  });
});

describe("client in recorded mode", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.resetModules();
    vi.doUnmock("../recorded/mode");
  });

  it("reads snapshots and refuses writes without calling the API", async () => {
    vi.doMock("../recorded/mode", () => ({ RECORDED: true, READ_ONLY_REASON: "read-only" }));
    const fetchMock = vi.fn((url: string) => {
      const file = /\/r\/(.+)$/.exec(url)?.[1];
      return file
        ? load(file).then((body) => new Response(JSON.stringify(body)))
        : Promise.resolve(new Response("not found", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);
    const source = await import("../recorded/source");
    source.setRecordedIndex(index);
    const client = await import("../api/client");

    const queue = await client.api<{ counts_total: number }>("/review-queue?limit=1");
    expect(queue.counts_total).toBeGreaterThan(0);
    await expect(
      client.api("/shipments", { method: "POST", body: JSON.stringify({ name: "x" }) }),
    ).rejects.toMatchObject({ status: 403, code: "recorded_read_only" });
    await expect(client.api("/not-recorded")).rejects.toMatchObject({ code: "not_recorded" });
    expect(client.apiUrl("/documents/x/pages/1/thumbnail")).toBe("");

    const urls = fetchMock.mock.calls.map(([u]) => u);
    expect(urls.length).toBeGreaterThan(0);
    expect(urls.every((u) => u.startsWith("/recorded/r/"))).toBe(true);
    expect(urls.some((u) => u.includes("/api"))).toBe(false);
  });
});
