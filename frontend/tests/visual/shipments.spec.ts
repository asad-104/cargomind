import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * Shipments screens against the seeded backend (playwright.config.ts): a scratch database
 * holding real recorded dev-pass results for DEV bundles, labelled "Synthetic example", and
 * no model key (uploads pause with model_unconfigured). Loading and error states hold or
 * refuse the real requests in the browser; no response is ever fabricated. States a
 * backend without a model cannot reach (queued with an estimate, daily-limit pause) are
 * shown with labelled demo rows in the /design gallery instead.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });

type Theme = "light" | "dark";
const THEMES = ["light", "dark"] as const;
const VIEWPORTS = [
  { name: "1440", width: 1440, height: 900 },
  { name: "1280", width: 1280, height: 800 },
] as const;
const DEV_PDF = "../eval/datasets/dev/dev-03/doc1.pdf";

const ids: Record<string, string> = {};
test.beforeAll(async ({ request }) => {
  const body = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of body.items) if (s.synthetic_example) ids[s.name] = s.id;
});
const requireSeed = () => {
  test.skip(
    !ids["dev-02"],
    "The recorded dev-pass-3 run is not on this machine, so the seeded backend started empty.",
  );
};

// Relative times are masked by their whole (fixed-width) table cell, so a time whose text
// length changes ("Just now" after a review) does not change the mask.
const masks = (page: Page) => [
  page.locator("td:has(time)"),
  page.locator("time"),
  page.locator("[data-id]"),
];

async function open(page: Page, path: string, theme: Theme) {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

async function settled(page: Page) {
  await page.waitForFunction(() => Array.from(document.images).every((i) => i.complete));
  await page.waitForTimeout(450);
}

async function contextFor(browser: Browser, vp: { width: number; height: number }, scale = 1) {
  return browser.newContext({
    viewport: { width: vp.width, height: vp.height },
    deviceScaleFactor: scale,
  });
}

async function newShipment(page: Page, name: string): Promise<string> {
  const res = await page.request.post("/api/v1/shipments", { data: { name } });
  expect(res.status()).toBe(201);
  return ((await res.json()) as { id: string }).id;
}

// ---------------------------------------------------------------- list

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`list populated — ${theme} ${vp.name}`, async ({ browser }) => {
      requireSeed();
      const context = await contextFor(browser, vp);
      const page = await context.newPage();
      await open(page, "/shipments", theme);
      await expect(page.getByText("Synthetic example").first()).toBeVisible();
      await settled(page);
      await expect(page).toHaveScreenshot(`shipments-list-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await context.close();
    });
  }

  test(`list populated at 2x — ${theme}`, async ({ browser }) => {
    requireSeed();
    const context = await contextFor(browser, VIEWPORTS[0], 2);
    const page = await context.newPage();
    await open(page, "/shipments", theme);
    await expect(page.getByText("Synthetic example").first()).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`shipments-list-${theme}-1440-2x.png`, {
      mask: masks(page),
      scale: "device",
    });
    await context.close();
  });

  test(`list: no match, loading, error — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, "/shipments", theme);
    await page.getByRole("searchbox", { name: "Search shipments" }).fill("no-such-shipment");
    await expect(page.getByText("No shipments match")).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`shipments-list-nomatch-${theme}-1440.png`);

    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => {
      release = r;
    });
    await page.route("**/api/v1/shipment-summaries**", async (route) => {
      await held;
      await route.continue();
    });
    await page.reload();
    await expect(page.locator("table[aria-busy='true']")).toBeVisible();
    await expect(page).toHaveScreenshot(`shipments-list-loading-${theme}-1440.png`);
    await startCls(page);
    release();
    await expect(page.getByText("Synthetic example").first()).toBeVisible();
    await page.waitForTimeout(400);
    expect((await readCls(page)).cls).toBeLessThan(0.001);

    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.route("**/api/v1/shipment-summaries**", (route) => route.abort("connectionrefused"));
    await page.reload();
    await expect(page.getByText("Shipments could not be loaded")).toBeVisible({ timeout: 15_000 });
    await expect(page).toHaveScreenshot(`shipments-list-error-${theme}-1440.png`);
  });

  for (const vp of VIEWPORTS) {
    test(`new shipment sheet and validation — ${theme} ${vp.name}`, async ({ browser }) => {
      const context = await contextFor(browser, vp);
      const page = await context.newPage();
      await open(page, "/shipments", theme);
      await page.getByRole("button", { name: "New shipment" }).first().click();
      const sheet = page.getByRole("dialog", { name: "New shipment" });
      await expect(sheet).toBeVisible();
      await page.waitForTimeout(500);
      await expect(page).toHaveScreenshot(`shipment-sheet-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await sheet.getByRole("button", { name: "Create shipment" }).click();
      await expect(sheet.getByText("Enter a name for the shipment")).toBeVisible();
      await expect(page).toHaveScreenshot(`shipment-sheet-invalid-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await context.close();
    });
  }
}

// ---------------------------------------------------------------- detail

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`detail documents — ${theme} ${vp.name}`, async ({ browser }) => {
      requireSeed();
      const context = await contextFor(browser, vp);
      const page = await context.newPage();
      await open(page, `/shipments/${ids["dev-02"] ?? ""}`, theme);
      await expect(page.getByRole("heading", { name: "dev-02" })).toBeVisible();
      await expect(page.getByTestId("queue-line")).toContainText("processed");
      await settled(page);
      await expect(page).toHaveScreenshot(`shipment-detail-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      for (const tab of ["Reconciliation", "Exceptions", "Audit"]) {
        await page.getByRole("tab", { name: new RegExp(`^${tab}`) }).click();
        await page.waitForTimeout(350);
        await expect(page).toHaveScreenshot(
          `shipment-detail-${tab.toLowerCase()}-${theme}-${vp.name}.png`,
          { mask: masks(page) },
        );
      }
      await context.close();
    });
  }

  test(`detail: edit sheet, loading, error, not found — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, `/shipments/${ids["dev-02"] ?? ""}`, theme);
    await page.getByRole("button", { name: "Edit" }).click();
    await expect(page.getByRole("dialog", { name: "Edit shipment" })).toBeVisible();
    await page.waitForTimeout(500);
    await expect(page).toHaveScreenshot(`shipment-edit-${theme}-1440.png`, { mask: masks(page) });
    await page.keyboard.press("Escape");

    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => {
      release = r;
    });
    await page.route("**/api/v1/shipments/**", async (route) => {
      await held;
      await route.continue();
    });
    await page.reload();
    await expect(page.getByRole("status", { name: "Loading shipment" })).toBeVisible();
    await expect(page).toHaveScreenshot(`shipment-detail-loading-${theme}-1440.png`);
    await startCls(page);
    release();
    await expect(page.getByRole("heading", { name: "dev-02" })).toBeVisible();
    await page.waitForTimeout(400);
    const cls = await readCls(page);
    expect(cls.cls, cls.sources.join("\n")).toBeLessThan(0.001); // skeletons hold the layout
    await page.unrouteAll({ behavior: "ignoreErrors" });

    await page.route("**/api/v1/shipments/**", (route) => route.abort("connectionrefused"));
    await page.reload();
    await expect(page.getByText("The shipment could not be loaded")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page).toHaveScreenshot(`shipment-detail-error-${theme}-1440.png`);
    await page.unroute("**/api/v1/shipments/**");

    await open(page, "/shipments/0000000000000000000000000000dead", theme);
    await expect(page.getByText("This shipment does not exist")).toBeVisible();
    await expect(page).toHaveScreenshot(`shipment-notfound-${theme}-1440.png`);
  });

  test(`upload: real API feedback and live queue — ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const id = await newShipment(page, `Upload check ${theme}`);
    await open(page, `/shipments/${id}`, theme);
    await expect(page.getByText("No documents yet")).toBeVisible();
    await expect(page).toHaveScreenshot(`upload-empty-${theme}-1440.png`, { mask: masks(page) });

    const zone = page.getByTestId("drop-zone");
    await zone.dispatchEvent("dragenter", {
      dataTransfer: await page.evaluateHandle(() => new DataTransfer()),
    });
    await page.waitForTimeout(300);
    await expect(zone).toHaveAttribute("data-over", "true");
    await expect(page).toHaveScreenshot(`upload-dragover-${theme}-1440.png`, { mask: masks(page) });
    await zone.dispatchEvent("drop", {
      dataTransfer: await page.evaluateHandle(() => new DataTransfer()),
    });

    await page.locator('input[type="file"]').setInputFiles([
      DEV_PDF,
      DEV_PDF,
      "../README.md", // not a PDF, PNG or JPEG
    ]);
    await startCls(page);
    await expect(
      page.getByRole("list", { name: "Uploads" }).getByText("doc1.pdf added"),
    ).toBeVisible({ timeout: 20_000 });
    await expect(
      page.getByRole("list", { name: "Uploads" }).getByText("doc1.pdf is already in this shipment"),
    ).toBeVisible();
    await expect(
      page.getByRole("list", { name: "Uploads" }).getByText("README.md is not a PDF, PNG or JPEG"),
    ).toBeVisible();
    await expect(page.getByTestId("doc-status").first()).toHaveText("Paused", { timeout: 20_000 });
    await expect(page.getByTestId("queue-line")).toContainText("No model set up");
    await expect(page.getByTestId("approval-line")).toContainText("1 document not ready");
    // Answers and queue updates arrived after the input: nothing moved.
    expect((await readCls(page)).cls).toBeLessThan(0.001);
    await page.waitForTimeout(5_600); // toasts dismiss on their own
    await settled(page);
    await expect(page).toHaveScreenshot(`upload-result-${theme}-1440.png`, { mask: masks(page) });
  });
}

// ---------------------------------------------------------------- motion and keyboard

test("row → detail: the title moves as a shared element (View Transition)", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/shipments", "light");
  const id = ids["dev-02"] ?? "";
  await expect(page.getByRole("link", { name: "dev-02" })).toBeVisible();
  await page.evaluate(() => {
    const w = window as unknown as { __pseudo: Set<string>; __stop: boolean };
    w.__pseudo = new Set();
    w.__stop = false;
    const tick = () => {
      for (const a of document.getAnimations()) {
        const p = (a.effect as KeyframeEffect | null)?.pseudoElement;
        if (p) w.__pseudo.add(p);
      }
      if (!w.__stop) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.getByRole("link", { name: "dev-02" }).click();
  await expect(page.getByRole("heading", { name: "dev-02" })).toBeVisible();
  await page.waitForTimeout(500);
  const pseudo = await page.evaluate(() => {
    const w = window as unknown as { __pseudo: Set<string>; __stop: boolean };
    w.__stop = true;
    return [...w.__pseudo];
  });
  expect(page.url()).toContain(`/shipments/${id}`);
  expect(pseudo.some((p) => p.includes(`shipment-title-${id}`) && p.includes("group"))).toBe(true);
});

test("sheet springs in on transform, reverses when closed mid-way, app restores", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/shipments", "light");
  await page.getByRole("button", { name: "New shipment" }).first().click();
  const sheet = page.getByRole("dialog", { name: "New shipment" });
  const props = await sheet.evaluate((el) => getComputedStyle(el).transitionProperty);
  expect(props).toContain("transform");
  await page.waitForTimeout(60);
  const early = await sheet.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).f);
  await page.waitForTimeout(500);
  const done = await sheet.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).f);
  expect(early).toBeLessThan(done); // it travelled down from under the toolbar
  expect(await page.evaluate(() => document.documentElement.dataset.modal)).toBe("open");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(60);
  const leaving = await sheet.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).f);
  expect(leaving).toBeLessThan(done); // reversing from where it was, not jumping
  await expect(sheet).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.dataset.modal)).toBeUndefined();
});

test("drop feedback fades in and out on opacity only", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = await newShipment(page, "Drop feedback check");
  await open(page, `/shipments/${id}`, "light");
  const zone = page.getByTestId("drop-zone");
  const opacity = () => zone.evaluate((el) => getComputedStyle(el, "::after").opacity);
  expect(await opacity()).toBe("0");
  await zone
    .evaluate((el) => getComputedStyle(el, "::after").transitionProperty)
    .then((p) => {
      expect(p).toBe("opacity");
    });
  const dt = await page.evaluateHandle(() => new DataTransfer());
  await zone.dispatchEvent("dragenter", { dataTransfer: dt });
  await page.waitForTimeout(250);
  expect(await opacity()).toBe("1");
  await zone.dispatchEvent("dragleave", { dataTransfer: dt });
  await page.waitForTimeout(250);
  expect(await opacity()).toBe("0");
});

test("queue updates come only from the API, polled faster while documents move", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = await newShipment(page, "Queue polling check");
  await open(page, `/shipments/${id}`, "light");
  const seen: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes(`/api/v1/shipments/${id}/queue`)) seen.push(new Date().toISOString());
  });
  await page.locator('input[type="file"]').setInputFiles(DEV_PDF);
  await expect(page.getByTestId("doc-status").first()).toHaveText("Paused", { timeout: 20_000 });
  const before = seen.length;
  await page.waitForTimeout(6_500);
  expect(seen.length - before).toBeGreaterThanOrEqual(2); // ~2 s while active
  // The badge changes only with the data: no animation is running at rest.
  const running = await page.evaluate(
    () => document.getAnimations().filter((a) => a.playState === "running").length,
  );
  expect(running).toBe(0);
});

test("keyboard: table rows move with arrows and open with Enter; upload by keyboard", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/shipments", "light");
  await expect(page.getByText("Synthetic example").first()).toBeVisible();
  const rows = page.locator("tr[data-row]");
  await rows.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(rows.first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/shipments\/[0-9a-f]+$/);

  const id = await newShipment(page, "Keyboard upload check");
  await open(page, `/shipments/${id}`, "light");
  const choose = page.getByRole("button", { name: "Choose files…" });
  for (let i = 0; i < 20 && !(await choose.evaluate((el) => el === document.activeElement)); i++) {
    await page.keyboard.press("Tab");
  }
  await expect(choose).toBeFocused();
  // Data still arriving could re-render the tab: wait for the page to settle, then check the
  // button still has focus before Enter (a failure says so, instead of a silent timeout).
  await page.waitForLoadState("networkidle");
  await expect(choose).toBeFocused();
  const chooser = page.waitForEvent("filechooser", { timeout: 10_000 });
  await page.keyboard.press("Enter");
  await (await chooser).setFiles(DEV_PDF);
  await expect(page.getByRole("list", { name: "Uploads" }).getByText("doc1.pdf added")).toBeVisible(
    { timeout: 20_000 },
  );
});

test("reduced motion: the sheet and route change are instant", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/shipments", "light");
  await page.getByRole("button", { name: "New shipment" }).first().click();
  const sheet = page.getByRole("dialog", { name: "New shipment" });
  const durations = await sheet.evaluate((el) => getComputedStyle(el).transitionDuration);
  expect(durations.split(",").every((d) => Number.parseFloat(d) === 0)).toBe(true);
});
