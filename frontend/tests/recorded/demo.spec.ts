import { expect, test, type Page, type Request } from "@playwright/test";
import { readCls, startCls } from "../visual/helpers";

/**
 * The built recorded demo (AC-48 to AC-50, ADR 0042), served as GitHub Pages would serve it
 * (base path /cargomind/). No backend runs here.
 * - No request ever goes to /api or to another host (every request is checked).
 * - Every screen shows the "Recorded demo" label.
 * - Write actions are disabled with the one-line explanation.
 * - No layout shift on load; light and dark screenshots.
 */

const BASE = "http://127.0.0.1:4173/cargomind/";
const THEMES = ["light", "dark"] as const;

type Manifest = { sources: { bundles: { bundle: string; shipment_id: string }[] }[] };
type DocRow = { id: string; shipment_id: string; original_filename: string };
type Ids = { shipment: string; document: string };

/** IDs from the published files themselves (manifest and the recorded document list). */
async function demoIds(page: Page): Promise<Ids> {
  const manifest = (await (await page.request.get(`${BASE}recorded/manifest.json`)).json()) as Manifest;
  const index = (await (await page.request.get(`${BASE}recorded/index.json`)).json()) as {
    bases: Record<string, Record<string, string>>;
  };
  const docs = (await (
    await page.request.get(`${BASE}recorded/r/${index.bases["/document-rows"]?.[""] ?? ""}`)
  ).json()) as { items: DocRow[] };
  const bundles = manifest.sources.flatMap((s) => s.bundles);
  const ho09 = bundles.find((b) => b.bundle === "ho-09") ?? bundles[0];
  if (!ho09) throw new Error("no bundle in the recorded manifest");
  const doc = docs.items.find(
    (d) => d.shipment_id === ho09.shipment_id && d.original_filename === "doc5.pdf",
  );
  return { shipment: ho09.shipment_id, document: doc?.id ?? docs.items[0]?.id ?? "" };
}

/** Records every request the page makes; any request to /api or another host fails. */
function watchNetwork(page: Page): Request[] {
  const seen: Request[] = [];
  page.on("request", (r) => seen.push(r));
  return seen;
}

function assertOnlyStatic(seen: Request[]): void {
  const bad = seen
    .map((r) => new URL(r.url()))
    .filter(
      (u) =>
        u.host !== "127.0.0.1:4173" ||
        u.pathname.startsWith("/api") ||
        u.pathname.includes("/api/v1") ||
        !u.pathname.startsWith("/cargomind/"),
    )
    .map((u) => u.href);
  expect(bad, "requests outside the static demo").toEqual([]);
}

/** The browser clock is fixed one day after the snapshot's time (manifest `as_of`), so
 * relative times ("1 day ago") are the same on every run. */
async function fixClock(page: Page): Promise<void> {
  const manifest = (await (await page.request.get(`${BASE}recorded/manifest.json`)).json()) as {
    as_of: string;
  };
  await page.clock.setFixedTime(new Date(Date.parse(manifest.as_of) + 24 * 3600 * 1000));
}

async function open(page: Page, path: string, theme: (typeof THEMES)[number] = "light") {
  await fixClock(page);
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

const label = (page: Page) => page.locator("[data-recorded-label]");

test.describe("recorded demo", () => {
  test("no request to /api or any model, on every screen", async ({ page }) => {
    // Any request to a model provider or the API would be aborted and listed.
    await page.route(/generativelanguage|googleapis|mistral|\/api\//, (route) => route.abort());
    const seen = watchNetwork(page);
    const ids = await demoIds(page);
    const screens = [
      "",
      "shipments",
      `shipments/${ids.shipment}`,
      `shipments/${ids.shipment}?tab=exceptions`,
      `shipments/${ids.shipment}?tab=reconciliation`,
      `shipments/${ids.shipment}?tab=audit`,
      `shipments/${ids.shipment}/documents/${ids.document}`,
      "exceptions",
      "documents",
      "review",
      "activity",
      "usage",
      "settings",
    ];
    for (const path of screens) {
      await open(page, path);
      await expect(label(page), path || "home").toBeVisible();
      await expect(label(page)).toHaveText("Recorded demo");
      await page.waitForLoadState("networkidle");
      await expect(page.getByText("not part of the recorded demo")).toHaveCount(0);
    }
    expect(seen.length).toBeGreaterThan(screens.length);
    assertOnlyStatic(seen);
  });

  test("a deep link works through the Pages routing fallback", async ({ page }) => {
    const ids = await demoIds(page);
    // vite preview serves index.html for unknown paths, as Pages serves 404.html (a copy).
    const response = await page.request.get(`${BASE}404.html`);
    expect(response.ok()).toBe(true);
    await open(page, `shipments/${ids.shipment}`);
    await expect(page.getByRole("heading", { name: "ho-09", level: 1 })).toBeVisible();
  });

  test("write actions are disabled with the explanation", async ({ page }) => {
    const seen = watchNetwork(page);
    const ids = await demoIds(page);
    const note = page.locator("[data-read-only-note]");

    // New shipment: the sheet opens (a read); creating is disabled.
    await open(page, "shipments");
    await page.getByRole("button", { name: "New shipment" }).click();
    await expect(page.getByRole("button", { name: "Create shipment" })).toBeDisabled();
    await expect(note.first()).toContainText("Recorded demo: read-only");
    await page.keyboard.press("Escape");

    // Upload: disabled on the shipment's documents.
    await open(page, `shipments/${ids.shipment}`);
    await expect(page.getByRole("button", { name: "Choose files…" })).toBeDisabled();
    await expect(note.first()).toBeVisible();

    // Field review: confirm and correct are disabled.
    await open(page, `shipments/${ids.shipment}/documents/${ids.document}`);
    await page.locator("[data-field]").first().click();
    await expect(page.getByRole("button", { name: "Confirm (C)" })).toBeDisabled();
    await expect(page.getByRole("button", { name: "Correct (E)" })).toBeDisabled();
    await expect(note.first()).toBeVisible();

    // Exception actions: disabled.
    await open(page, `shipments/${ids.shipment}?tab=exceptions`);
    await page.locator("tr[data-row]").first().click();
    const start = page.getByRole("button", { name: "Start review" });
    await expect(start).toBeDisabled();
    await expect(note.first()).toBeVisible();

    assertOnlyStatic(seen);
    // Nothing was written: no POST, PATCH or DELETE was even attempted.
    expect(seen.filter((r) => r.method() !== "GET")).toEqual([]);
  });

  for (const theme of THEMES) {
    test(`screens in ${theme}: no layout shift, screenshots`, async ({ page }) => {
      const ids = await demoIds(page);
      await page.setViewportSize({ width: 1440, height: 900 });
      const shots: [string, string][] = [
        ["home", ""],
        ["shipment", `shipments/${ids.shipment}`],
        ["inspection", `shipments/${ids.shipment}/documents/${ids.document}`],
        ["exceptions", "exceptions"],
        ["settings", "settings"],
      ];
      for (const [name, path] of shots) {
        await open(page, path, theme);
        await startCls(page);
        await page.waitForLoadState("networkidle");
        await expect(label(page)).toBeVisible();
        await page.waitForTimeout(600); // reveal and fade-in transitions settle
        const { cls, sources } = await readCls(page);
        expect(cls, `${name} CLS: ${sources.join("\n")}`).toBe(0);
        // Relative times are fixed by the clock; the generator hash line changes with the script.
        await expect(page).toHaveScreenshot(`${name}-${theme}.png`, {
          fullPage: false,
          mask: [page.locator("[data-volatile]")],
        });
      }
    });
  }
});
