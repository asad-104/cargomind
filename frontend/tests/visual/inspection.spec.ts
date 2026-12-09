import { expect, test } from "@playwright/test";
import type { APIRequestContext, Browser, Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";

/**
 * Document Inspection against the seeded backend (real recorded dev-pass results for DEV
 * bundles, labelled "Synthetic example"; no model key). Evidence boxes come from the API;
 * these tests check that the UI draws them exactly where the API located the excerpt
 * (the API's own placement is tested in backend/tests/test_inspection_read.py, including
 * real Tesseract word boxes). Loading and error states hold or refuse real requests.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });
test.describe.configure({ mode: "serial" });

type Theme = "light" | "dark";
const THEMES = ["light", "dark"] as const;
type Doc = { id: string; original_filename: string; doc_type: string | null; page_count: number };
type Ref = { sid: string; doc: Doc };

const refs: Record<string, Ref> = {};
const fieldIds: Record<string, string> = {};

async function fieldId(request: APIRequestContext, docId: string, path: string) {
  const fields = (await (await request.get(`/api/v1/documents/${docId}/fields`)).json()) as {
    id: string;
    field_path: string;
  }[];
  return fields.find((f) => f.field_path === path)?.id ?? "";
}

test.beforeAll(async ({ request }) => {
  const page = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of page.items.filter((x) => x.synthetic_example)) {
    const detail = (await (await request.get(`/api/v1/shipments/${s.id}`)).json()) as {
      documents: Doc[];
    };
    for (const d of detail.documents)
      refs[`${s.name}/${d.original_filename}`] = { sid: s.id, doc: d };
  }
  const text = refs["dev-02/doc3.pdf"];
  const ocr = refs["dev-08/doc1.pdf"];
  if (text) fieldIds.text = await fieldId(request, text.doc.id, "invoice_number");
  if (ocr) {
    fieldIds.ocr = await fieldId(request, ocr.doc.id, "po_number");
    fieldIds.unverified = await fieldId(request, ocr.doc.id, "bl_number");
  }
});

// Shipments this file creates are deleted again, so other specs see the seeded data only.
test.afterAll(async ({ request }) => {
  const page = (await (
    await request.get("/api/v1/shipment-summaries?q=Inspection%20check")
  ).json()) as {
    items: { id: string; name: string }[];
  };
  for (const s of page.items.filter((x) => x.name.startsWith("Inspection check"))) {
    expect((await request.delete(`/api/v1/shipments/${s.id}`)).ok()).toBe(true);
  }
});

const requireSeed = () => {
  test.skip(
    !refs["dev-02/doc3.pdf"] || !refs["dev-08/doc1.pdf"],
    "The recorded dev-pass-3 run is not on this machine, so the seeded backend started empty.",
  );
};
const url = (key: string, field?: string) => {
  const r = refs[key];
  return `/shipments/${r?.sid ?? ""}/documents/${r?.doc.id ?? ""}${field ? `?field=${field}` : ""}`;
};
const masks = (page: Page) => [page.locator("time")];

async function open(page: Page, path: string, theme: Theme, reviewer?: string) {
  await page.addInitScript(
    ([t, r]) => {
      window.localStorage.setItem("cargomind.theme", t);
      if (r) window.localStorage.setItem("cargomind.reviewer", r);
    },
    [theme, reviewer] as const,
  );
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

async function settled(page: Page) {
  await page.waitForFunction(() =>
    Array.from(document.images).every((i) => i.complete && i.naturalWidth > 0),
  );
  await page.waitForTimeout(700);
}

async function context(browser: Browser, width: number, height: number, scale = 1) {
  return browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale });
}

// ---------------------------------------------------------------- screens

for (const theme of THEMES) {
  for (const vp of [
    { name: "1440", width: 1440, height: 900 },
    { name: "1280", width: 1280, height: 800 },
  ]) {
    // AC-25: the inspector shows each confidence component (evidence, schema attempt,
    // validation) with its source; checked by the inspected screenshot.
    test(`text-layer page, field selected — ${theme} ${vp.name}`, async ({ browser }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(page, url("dev-02/doc3.pdf", fieldIds.text), theme);
      await expect(page.getByTestId("evidence-box")).toHaveCount(1);
      await settled(page);
      await expect(page).toHaveScreenshot(`inspect-text-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await ctx.close();
    });
  }

  test(`scanned page: OCR box, and unverified excerpt in page text — ${theme}`, async ({
    page,
  }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, url("dev-08/doc1.pdf", fieldIds.ocr), theme);
    await expect(page.getByTestId("locate-status")).toContainText("OCR word boxes");
    await expect(page.getByTestId("evidence-box")).toHaveCount(1);
    await settled(page);
    await expect(page).toHaveScreenshot(`inspect-ocr-${theme}-1440.png`, { mask: masks(page) });
    await page.locator(`[data-field="${fieldIds.unverified ?? ""}"]`).click();
    await expect(page.getByTestId("page-text-view")).toBeVisible();
    await expect(page.getByTestId("evidence-box")).toHaveCount(0);
    await expect(page.getByTestId("page-text-view").locator("mark")).toHaveCount(0);
    await page.waitForTimeout(500);
    await expect(page).toHaveScreenshot(`inspect-unverified-${theme}-1440.png`, {
      mask: masks(page),
    });
  });

  test(`failed page is shown honestly — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    // dev-15 is the seed's simulated failure fixture: doc2.pdf page 1 was not read.
    await open(page, url("dev-15/doc2.pdf"), theme);
    await expect(page.getByText("Not read — extraction failed on page 1.")).toBeVisible();
    await expect(
      page.getByRole("note").filter({ hasText: "Not read — extraction failed on page 1" }).first(),
    ).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`inspect-failed-page-${theme}-1440.png`, {
      mask: masks(page),
    });
  });

  test(`loading, error, not found, not processed — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => {
      release = r;
    });
    await page.route("**/api/v1/documents/**", async (route) => {
      await held;
      await route.continue();
    });
    await open(page, url("dev-02/doc3.pdf"), theme);
    await expect(page.getByRole("status", { name: "Loading pages" })).toBeVisible();
    await expect(page).toHaveScreenshot(`inspect-loading-${theme}-1440.png`);
    await startCls(page);
    release();
    await expect(page.locator("[data-field]").first()).toBeVisible();
    await settled(page);
    expect((await readCls(page)).cls).toBeLessThan(0.001);
    await page.unrouteAll({ behavior: "ignoreErrors" });

    await page.route("**/api/v1/documents/**", (route) => route.abort("connectionrefused"));
    await page.reload();
    await expect(page.getByText("The document could not be loaded")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page).toHaveScreenshot(`inspect-error-${theme}-1440.png`);
    await page.unrouteAll({ behavior: "ignoreErrors" });

    await page.goto(`/shipments/${refs["dev-02/doc3.pdf"]?.sid ?? ""}/documents/0000dead`);
    await expect(page.getByText("This document does not exist")).toBeVisible();
    await expect(page).toHaveScreenshot(`inspect-notfound-${theme}-1440.png`);

    const created = await page.request.post("/api/v1/shipments", {
      data: { name: `Inspection check ${theme}` },
    });
    const sid = ((await created.json()) as { id: string }).id;
    await page.goto(`/shipments/${sid}`);
    await page.locator('input[type="file"]').setInputFiles("../eval/datasets/dev/dev-03/doc1.pdf");
    await expect(page.getByTestId("doc-status").first()).toHaveText("Paused", { timeout: 20_000 });
    await page.locator("tr[data-row]").first().click();
    await expect(page).toHaveURL(/\/documents\//);
    await page.reload(); // a fresh view: the upload toast is not part of this state
    await expect(page.getByText("Not processed yet")).toBeVisible({ timeout: 20_000 });
    await settled(page);
    await expect(page).toHaveScreenshot(`inspect-unprocessed-${theme}-1440.png`, {
      mask: masks(page),
    });
  });

  test(`Quick Look — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, url("dev-01/doc2.pdf"), theme);
    await settled(page);
    await page.getByTestId("page-scroller").focus();
    await page.keyboard.press(" ");
    await expect(page.getByTestId("quick-look")).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`inspect-quicklook-${theme}-1440.png`);
    await page.keyboard.press("Escape");
  });
}

test("text-layer page at 2x", async ({ browser }) => {
  requireSeed();
  const ctx = await context(browser, 1440, 900, 2);
  const page = await ctx.newPage();
  await open(page, url("dev-02/doc3.pdf", fieldIds.text), "light");
  await expect(page.getByTestId("evidence-box")).toHaveCount(1);
  await settled(page);
  await expect(page).toHaveScreenshot("inspect-text-light-1440-2x.png", {
    mask: masks(page),
    scale: "device",
  });
  await ctx.close();
});

// ---------------------------------------------------------------- highlight placement

for (const kind of ["text", "ocr"] as const) {
  // AC-68: the box drawn is the one the API located.
  test(`highlight lands on the API's located excerpt — ${kind} page`, async ({ page, request }) => {
    requireSeed();
    const key = kind === "text" ? "dev-02/doc3.pdf" : "dev-08/doc1.pdf";
    const fid = fieldIds[kind] ?? "";
    const ev = (await (await request.get(`/api/v1/fields/${fid}/evidence`)).json()) as {
      page: number;
      method: string;
      occurrences: { x: number; y: number; w: number; h: number }[][];
    };
    expect(ev.method).toBe(kind === "text" ? "text_layer" : "ocr_words");
    const want = ev.occurrences[0]?.[0];
    expect(want).toBeDefined();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, url(key, fid), "light");
    await settled(page);
    const pageBox = await page.locator(`[data-page="${String(ev.page)}"]`).boundingBox();
    const drawn = await page.getByTestId("evidence-box").first().boundingBox();
    expect(pageBox && drawn && want).toBeTruthy();
    if (!pageBox || !drawn || !want) return;
    // The box is drawn 2px outside the excerpt on every side (padding), so compare centres.
    const cx = pageBox.x + (want.x + want.w / 2) * pageBox.width;
    const cy = pageBox.y + (want.y + want.h / 2) * pageBox.height;
    expect(Math.abs(drawn.x + drawn.width / 2 - cx)).toBeLessThan(1.5);
    expect(Math.abs(drawn.y + drawn.height / 2 - cy)).toBeLessThan(1.5);
    expect(Math.abs(drawn.width - want.w * pageBox.width)).toBeLessThan(6);
    // It is visible: the pane scrolled it into view.
    const pane = await page.getByTestId("page-scroller").boundingBox();
    expect(pane && drawn.y > pane.y && drawn.y + drawn.height < pane.y + pane.height).toBe(true);
  });
}

// ---------------------------------------------------------------- keyboard, Quick Look, scrolling

test("keyboard: j/k and arrows move, Enter opens evidence, E edits", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, url("dev-02/doc3.pdf"), "light");
  const fields = page.locator("[data-field]");
  await fields.first().focus();
  const first = await fields.first().getAttribute("data-field");
  const second = await fields.nth(1).getAttribute("data-field");
  await expect(page).toHaveURL(new RegExp(`field=${first ?? ""}`));
  await page.keyboard.press("j");
  await expect(page).toHaveURL(new RegExp(`field=${second ?? ""}`));
  await expect(fields.nth(1)).toBeFocused();
  await page.keyboard.press("k");
  await expect(page).toHaveURL(new RegExp(`field=${first ?? ""}`));
  await page.keyboard.press("ArrowDown");
  await expect(fields.nth(1)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("field-inspector")).toBeVisible();
  await page.keyboard.press("e");
  await expect(page.getByRole("button", { name: "Save correction" })).toBeVisible();
});

test("Quick Look springs in, moves between pages, closes and returns focus", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, url("dev-01/doc2.pdf"), "light");
  await settled(page);
  const scroller = page.getByTestId("page-scroller");
  await scroller.focus();
  await page.keyboard.press(" ");
  const look = page.getByTestId("quick-look");
  await page.waitForTimeout(50);
  const early = await look.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a);
  await page.waitForTimeout(500);
  const done = await look.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a);
  expect(early).toBeLessThan(1);
  expect(done).toBeCloseTo(1, 2);
  await expect(look).toContainText("Page 1 of 3");
  await page.keyboard.press("ArrowRight");
  await expect(look).toContainText("Page 2 of 3");
  await page.keyboard.press(" ");
  await expect(look).toBeHidden();
  await expect(scroller).toBeFocused();
});

test("scrolling a multi-page document stays smooth (frame timing)", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, url("dev-01/doc2.pdf"), "light");
  await page.getByRole("radio", { name: "100%" }).click();
  await settled(page);
  const deltas = await page.getByTestId("page-scroller").evaluate(async (el) => {
    const times: number[] = [];
    const max = el.scrollHeight - el.clientHeight;
    await new Promise<void>((resolve) => {
      const tick = (t: number) => {
        times.push(t);
        el.scrollTop = Math.min(max, times.length * 30);
        if (times.length < 120) requestAnimationFrame(tick);
        else resolve();
      };
      requestAnimationFrame(tick);
    });
    return { d: times.slice(1).map((t, i) => t - (times[i] ?? t)), max };
  });
  const sorted = [...deltas.d].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? 0;
  test.info().annotations.push({
    type: "inspection-scroll-frame-ms",
    description: `median ${median.toFixed(1)}, p95 ${p95.toFixed(1)}, scroll range ${String(deltas.max)}px`,
  });
  expect(deltas.max).toBeGreaterThan(1500); // three pages at 100%
  expect(median).toBeLessThan(20);
  expect(p95).toBeLessThan(34);
});

// ---------------------------------------------------------------- review (writes; scratch database)

for (const theme of THEMES) {
  test(`correction: the 422 ambiguous-value message is shown kindly — ${theme}`, async ({
    page,
    request,
  }) => {
    requireSeed();
    const invoice = Object.entries(refs).find(
      ([k, r]) => k.startsWith("dev-14/") && r.doc.doc_type === "commercial_invoice",
    )?.[0];
    test.skip(!invoice, "dev-14 has no commercial invoice in the recorded run");
    const fid = await fieldId(request, refs[invoice ?? ""]?.doc.id ?? "", "gross_weight");
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, url(invoice ?? "", fid), theme, "Playwright reviewer");
    await page.locator(`[data-field="${fid}"]`).focus();
    await page.keyboard.press("e");
    await page.getByRole("textbox", { name: "Weight", exact: true }).fill("1,250");
    await page.getByRole("button", { name: "Save correction" }).click();
    await expect(page.getByText("This value can't be read without guessing.")).toBeVisible();
    // Focus stays on the button while the save is pending and after the 422 (a loading button
    // is aria-disabled, not disabled). Before 5c-2 it fell to <body> only when the pending
    // state painted, which made this screenshot alternate between two states.
    await expect(page.getByRole("button", { name: "Save correction" })).toBeFocused();
    // Where the inspector ends up scrolled depends on how it got there (focus moving into the
    // value input, Playwright scrolling the Save button into view, the message growing the
    // form) and on what earlier tests left in the shared database. The shot is about the
    // message, so it is taken at a defined position: the inspector scrolled to its end.
    await page.getByTestId("field-inspector").evaluate((el) => {
      let node: Element | null = el;
      while (node && !(node.scrollHeight > node.clientHeight + 1)) node = node.parentElement;
      if (node) node.scrollTop = node.scrollHeight;
    });
    await page.waitForTimeout(200);
    await expect(page).toHaveScreenshot(`inspect-correct-422-${theme}-1440.png`, {
      mask: masks(page),
    });
  });
}

test("C confirms with the stored reviewer name and the history shows it", async ({
  page,
  request,
}) => {
  requireSeed();
  const key = Object.keys(refs).find((k) => k.startsWith("dev-14/")) ?? "";
  const doc = refs[key]?.doc.id ?? "";
  const fields = (await (await request.get(`/api/v1/documents/${doc}/fields`)).json()) as {
    id: string;
    value: string | null;
  }[];
  const target = fields.find((f) => f.value !== null)?.id ?? "";
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, url(key, target), "light", "Playwright reviewer");
  await page.locator(`[data-field="${target}"]`).focus();
  await page.keyboard.press("c");
  await expect(page.getByText("Value confirmed")).toBeVisible();
  await expect(page.locator(`[data-field="${target}"]`)).toContainText("Human-confirmed");
  await expect(page.getByTestId("field-inspector")).toContainText("Playwright reviewer");
});
