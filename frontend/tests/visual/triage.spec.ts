import { expect, test } from "@playwright/test";
import type { APIRequestContext, Browser, Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * Reconciliation, Exceptions and Approve (spec AC-94 to AC-96) against the seeded backend:
 * recorded dev-pass results for DEV bundles plus the seed script's review fixtures (a
 * fixture reviewer's correction with a replayed run on dev-08; an approval removed by a
 * later finalization on dev-01). No model key. This file runs after the other seeded specs
 * (alphabetical order, one worker) because it changes exception states and approves dev-01.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });

type Theme = "light" | "dark";
const THEMES = ["light", "dark"] as const;
const VIEWPORTS = [
  { name: "1440", width: 1440, height: 900 },
  { name: "1280", width: 1280, height: 800 },
] as const;
const REVIEWER = "Playwright reviewer";

type Row = {
  id: string;
  kind: string;
  status: string;
  source_changed: boolean;
  fields: string[];
};
const ids: Record<string, string> = {};
const exc: Record<string, string> = {};

async function rows(request: APIRequestContext, sid: string): Promise<Row[]> {
  const r = await request.get(`/api/v1/exception-rows?shipment_id=${sid}`);
  return ((await r.json()) as { items: Row[] }).items;
}

test.beforeAll(async ({ request }) => {
  const page = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of page.items.filter((x) => x.synthetic_example)) ids[s.name] = s.id;
  if (ids["dev-08"]) {
    const all = await rows(request, ids["dev-08"]);
    exc.changed = all.find((r) => r.source_changed)?.id ?? "";
    exc.proposal = all.find((r) => r.kind === "proposal")?.id ?? "";
  }
});

const requireSeed = () => {
  test.skip(
    !ids["dev-02"] || !exc.proposal,
    "The recorded dev-pass-3 run is not on this machine, so the seeded backend started empty.",
  );
};
const masks = (page: Page) => [page.locator("td:has(time)"), page.locator("time")];

async function open(page: Page, path: string, theme: Theme, reviewer = true) {
  await page.addInitScript(
    ([t, r]) => {
      window.localStorage.setItem("cargomind.theme", t);
      if (r) window.localStorage.setItem("cargomind.reviewer", r);
      else window.localStorage.removeItem("cargomind.reviewer");
    },
    [theme, reviewer ? REVIEWER : ""] as const,
  );
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

async function settled(page: Page) {
  // No hover tooltip in the shot: the pointer rests outside the content.
  await page.mouse.move(1, 1);
  await page.waitForFunction(() =>
    Array.from(document.images).every((i) => i.complete && i.naturalWidth > 0),
  );
  await page.waitForTimeout(700);
}

async function context(browser: Browser, width: number, height: number, scale = 1) {
  return browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale });
}

const inspector = (page: Page) => page.getByRole("complementary", { name: /Comparison|Exception/ });

// ---------------------------------------------------------------- Reconciliation

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`reconciliation: failed pages are not comparable, row in inspector — ${theme} ${vp.name}`, async ({
      browser,
    }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(page, `/shipments/${ids["dev-15"] ?? ""}?tab=reconciliation`, theme);
      const grid = page.getByRole("grid", { name: /Reconciliation/ });
      await expect(grid.getByText("Not read · p. 1").first()).toBeVisible();
      await grid.getByRole("row", { name: /Shipper/ }).click();
      await expect(inspector(page).getByText("Needs attention")).toBeVisible();
      await expect(
        inspector(page)
          .getByText(/extraction failed on page 1 of document doc/)
          .first(),
      ).toBeVisible();
      await settled(page);
      await expect(page).toHaveScreenshot(`recon-${theme}-${vp.name}.png`, { mask: masks(page) });
      await ctx.close();
    });
  }

  test(`reconciliation: problems only, mismatch pair side by side — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, `/shipments/${ids["dev-02"] ?? ""}?tab=reconciliation`, theme);
    await page.getByRole("radio", { name: /Problems/ }).click();
    const grid = page.getByRole("grid", { name: /Reconciliation/ });
    await expect(grid.getByRole("row", { name: /Match\b/ })).toHaveCount(0);
    await grid.getByRole("row", { name: /Container/ }).click();
    await expect(inspector(page).getByText("Mismatch").first()).toBeVisible();
    await expect(
      inspector(page)
        .getByRole("link", { name: /^Inspect .+/ })
        .first(),
    ).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`recon-problems-${theme}-1440.png`, { mask: masks(page) });
  });
}

test("reconciliation: keyboard moves the selection; Open in Inspection lands with the highlight", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-02"] ?? ""}?tab=reconciliation`, "light");
  const grid = page.getByRole("grid", { name: /Reconciliation/ });
  const first = grid.locator("tr[data-row]").first();
  await first.focus();
  await expect(first).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("ArrowDown");
  await expect(grid.locator("tr[data-row]").nth(1)).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("Enter");
  await expect(inspector(page)).toBeVisible();
  // The URL keeps the selection, so a reload or a shared link opens the same row.
  expect(new URL(page.url()).searchParams.get("field")).toBeTruthy();
  await inspector(page)
    .getByRole("link", { name: /^Inspect .+/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/documents\/[0-9a-f]+\?field=/);
  await expect(page.getByTestId("evidence-box").first()).toBeVisible();
});

// ---------------------------------------------------------------- Exceptions (shipment tab)

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`exceptions tab: source changed — ${theme} ${vp.name}`, async ({ browser }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(
        page,
        `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions&exception=${exc.changed ?? ""}`,
        theme,
      );
      await expect(
        inspector(page).getByText("Condition no longer present — review to resolve."),
      ).toBeVisible();
      await expect(page.getByTestId("source-changed").first()).toBeVisible();
      await expect(
        inspector(page).getByText("Condition no longer present (a later run)"),
      ).toBeVisible();
      await settled(page);
      await expect(page).toHaveScreenshot(`exceptions-tab-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await ctx.close();
    });
  }

  test(`exceptions: the AI proposal beside the human value — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(
      page,
      `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions&exception=${exc.proposal ?? ""}`,
      theme,
    );
    const panel = inspector(page);
    await expect(panel.getByText("AI proposal (not applied)")).toBeVisible();
    await expect(panel.getByText("Port Antwerp, Belgium", { exact: true })).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`exceptions-proposal-${theme}-1440.png`, {
      mask: masks(page),
    });
  });
}

test("exceptions tab at 2x", async ({ browser }) => {
  requireSeed();
  const ctx = await context(browser, 1440, 900, 2);
  const page = await ctx.newPage();
  await open(
    page,
    `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions&exception=${exc.changed ?? ""}`,
    "light",
  );
  await expect(inspector(page)).toBeVisible();
  await settled(page);
  await expect(page).toHaveScreenshot("exceptions-tab-light-1440-2x.png", { mask: masks(page) });
  await ctx.close();
});

// ---------------------------------------------------------------- Exceptions (global page)

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`global exceptions page — ${theme} ${vp.name}`, async ({ browser }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(page, "/exceptions", theme);
      await expect(page.getByRole("heading", { name: "Exceptions", level: 1 })).toBeVisible();
      await expect(page.getByRole("columnheader", { name: "Shipment" })).toBeVisible();
      await page.getByRole("combobox", { name: "Severity" }).selectOption("critical");
      await expect(page.getByRole("grid").locator("tr[data-row]").first()).toContainText(
        "Critical",
      );
      await settled(page);
      await expect(page).toHaveScreenshot(`exceptions-global-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await ctx.close();
    });
  }
}

test("global exceptions: search, and an honest empty result", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/exceptions", "light");
  const search = page.getByRole("textbox", { name: "Search exceptions" });
  const grid = page.getByRole("grid");
  await expect(grid.locator("tr[data-row]").first()).toBeVisible();
  await search.pressSequentially("container");
  await expect(grid.locator("tr[data-row]").filter({ hasNotText: /Container/ })).toHaveCount(0);
  await search.fill("");
  await search.pressSequentially("zz-nothing");
  await expect(search).toHaveValue("zz-nothing");
  await expect(page.getByText("None match these filters")).toBeVisible();
  await page.waitForTimeout(300);
  await expect(page).toHaveScreenshot("exceptions-global-nomatch-light-1440.png", {
    mask: masks(page),
  });
});

for (const theme of THEMES) {
  test(`exceptions: loading and error states — ${theme}`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => {
      release = r;
    });
    await page.route("**/api/v1/exception-rows**", async (route) => {
      await held;
      await route.continue();
    });
    await open(page, `/shipments/${ids["dev-02"] ?? ""}?tab=exceptions`, theme);
    await expect(page.getByRole("grid", { name: /Exceptions/ })).toHaveAttribute(
      "aria-busy",
      "true",
    );
    await page.waitForTimeout(300);
    await expect(page).toHaveScreenshot(`exceptions-loading-${theme}-1440.png`, {
      mask: masks(page),
    });
    release();
    await page.unrouteAll({ behavior: "wait" });
    await page.route("**/api/v1/exception-rows**", (route) =>
      route.fulfill({
        status: 503,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "service_unavailable", message: "Down" } }),
      }),
    );
    await page.reload();
    await expect(page.getByText("Exceptions could not be loaded")).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(300);
    await expect(page).toHaveScreenshot(`exceptions-error-${theme}-1440.png`, {
      mask: masks(page),
    });
  });
}

// ---------------------------------------------------------------- Approve

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`approve blocked: every reason, each a link — ${theme} ${vp.name}`, async ({
      browser,
    }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(page, `/shipments/${ids["dev-08"] ?? ""}`, theme);
      await expect(page.getByTestId("approval-line")).toContainText("open exceptions");
      await page.getByTestId("approve-button").click();
      const dialog = page.getByRole("dialog", { name: "This shipment can't be approved yet" });
      await expect(dialog.getByText("Exceptions still open or in review")).toBeVisible();
      await expect(
        dialog.getByText("Exceptions whose condition is no longer present"),
      ).toBeVisible();
      await expect(dialog.getByText(/HTTP 409 · open_exceptions/)).toBeVisible();
      await page.waitForTimeout(500);
      await expect(page).toHaveScreenshot(`approve-blocked-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await ctx.close();
    });
  }
}

test("approve blocked: a reason links to the exception it names", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-08"] ?? ""}`, "light");
  await page.getByTestId("approve-button").click();
  const dialog = page.getByRole("dialog");
  const item = dialog.locator("[data-code=source_changed] button").first();
  await item.click();
  await expect(page).toHaveURL(/tab=exceptions&exception=/);
  await expect(page.getByRole("tab", { name: /Exceptions/, selected: true })).toBeVisible();
  await expect(
    inspector(page).getByText("Condition no longer present — review to resolve."),
  ).toBeVisible();
});

/** A new shipment holding one DEV document uploaded through the app; with no model
 * configured, the document waits (paused), so it is never processed. */
async function notProcessedShipment(
  page: Page,
  request: APIRequestContext,
  theme: Theme,
): Promise<string> {
  const created = await request.post("/api/v1/shipments", {
    data: { name: "Triage check (not processed)" },
  });
  const id = ((await created.json()) as { id: string }).id;
  await open(page, `/shipments/${id}`, theme);
  await page.locator('input[type="file"]').setInputFiles("../eval/datasets/dev/dev-03/doc1.pdf");
  await expect(page.getByTestId("doc-status").first()).toContainText(/Paused|Queued/, {
    timeout: 20_000,
  });
  return id;
}

for (const theme of THEMES) {
  test(`approve blocked by a document that is not processed — ${theme}`, async ({
    page,
    request,
  }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    const scratch = await notProcessedShipment(page, request, theme);
    await open(page, `/shipments/${scratch}`, theme);
    await expect(page.getByTestId("approval-line")).toContainText("1 document not ready");
    await page.getByTestId("approve-button").click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Documents not ready")).toBeVisible();
    await expect(dialog.getByText(/HTTP 409 · documents_not_ready/)).toBeVisible();
    await page.waitForTimeout(500);
    await expect(page).toHaveScreenshot(`approve-notready-${theme}-1440.png`, {
      mask: masks(page),
    });
  });
}

test("reconciliation: honest empty state for a shipment with nothing compared", async ({
  page,
  request,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  const scratch = await notProcessedShipment(page, request, "light");
  await open(page, `/shipments/${scratch}?tab=reconciliation`, "light");
  await expect(page.getByText("Nothing compared yet")).toBeVisible();
  await expect(page.getByText(/at least two processed documents; 0 are processed/)).toBeVisible();
  await page.waitForTimeout(300);
  await expect(page).toHaveScreenshot("recon-empty-light-1440.png", { mask: masks(page) });
});

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    test(`approval removed by a later run; approve allowed — ${theme} ${vp.name}`, async ({
      browser,
    }) => {
      requireSeed();
      const ctx = await context(browser, vp.width, vp.height);
      const page = await ctx.newPage();
      await open(page, `/shipments/${ids["dev-01"] ?? ""}`, theme);
      await expect(page.getByTestId("approval-line")).toContainText(
        "Approval removed: doc1.pdf was processed again",
      );
      await page.getByTestId("approve-button").click();
      const dialog = page.getByRole("dialog", { name: "Approve this shipment?" });
      await expect(dialog.getByText(/Approved earlier by Fixture reviewer/)).toBeVisible();
      await page.waitForTimeout(500);
      await expect(page).toHaveScreenshot(`approve-allowed-${theme}-${vp.name}.png`, {
        mask: masks(page),
      });
      await ctx.close();
    });
  }
}

// ---------------------------------------------------------------- triage (writes)

test("keyboard triage: S starts review, R resolves, D needs a reason, the list moves on", async ({
  page,
  request,
}) => {
  requireSeed();
  const sid = ids["dev-16"] ?? "";
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${sid}?tab=exceptions`, "light");
  const grid = page.getByRole("grid", { name: /Exceptions/ });
  const before = (await rows(request, sid)).filter((r) => r.status === "open").length;
  const first = grid.locator("tr[data-row]").first();
  await first.focus();
  const firstId = new URL(page.url()).searchParams.get("exception") ?? "";
  expect(firstId).toBeTruthy();

  // D on an open exception explains the lifecycle instead of acting.
  await page.keyboard.press("d");
  await expect(page.getByText("Start review first")).toBeVisible();
  // S: Open → In review.
  await page.keyboard.press("s");
  await expect(first.getByText("In review")).toBeVisible();
  // R: resolve with a note, submitted with Enter; under "Active" it stays (In review → Resolved
  // leaves the list) and the next exception is selected.
  await first.focus();
  await page.keyboard.press("r");
  const note = inspector(page).getByRole("textbox", { name: "Note (optional)" });
  await expect(note).toBeFocused();
  await note.fill("Checked against the packing list");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Exception resolved")).toBeVisible();
  await expect(grid.locator(`tr[aria-current="true"]`)).toHaveCount(1);
  const resolved = (await rows(request, sid)).find((r) => r.id === firstId);
  expect(resolved?.status).toBe("resolved");

  // Next one: S, then D with an empty reason is refused by the API kindly (422), then saved.
  const next = grid.locator(`tr[aria-current="true"]`);
  await next.focus();
  await page.keyboard.press("s");
  await expect(next.getByText("In review")).toBeVisible();
  await next.focus();
  await page.keyboard.press("d");
  const reason = inspector(page).getByRole("textbox", { name: /Reason for dismissing/ });
  await expect(reason).toBeFocused();
  await reason.fill("   ");
  await page.keyboard.press("Enter");
  await expect(inspector(page).getByText("Dismissing needs a reason.")).toBeVisible();
  // Close the earlier toasts so the shot shows the inline 422 message.
  for (const close of await page.getByRole("button", { name: "Dismiss notification" }).all()) {
    await close.click();
  }
  await expect(page.getByRole("button", { name: "Dismiss notification" })).toHaveCount(0);
  await page.waitForTimeout(300);
  await expect(page).toHaveScreenshot("triage-dismiss-422-light-1440.png", { mask: masks(page) });
  await reason.fill("Duplicate of the resolved weight check");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Exception dismissed")).toBeVisible();
  const after = await rows(request, sid);
  expect(after.filter((r) => r.status === "open").length).toBe(before - 2);
  expect(after.filter((r) => r.status === "dismissed").length).toBe(1);
});

test("reopen needs a note; the lifecycle history records every step", async ({ page, request }) => {
  requireSeed();
  const sid = ids["dev-16"] ?? "";
  // This test dismisses an open exception itself (through the API), then reopens it in the UI.
  const open1 = (await rows(request, sid)).find((r) => r.status === "open");
  expect(open1, "dev-16 has an open exception in the seed").toBeTruthy();
  for (const step of [
    { status: "in_review" },
    { status: "dismissed", reason: "Set up by the reopen test" },
  ]) {
    const r = await request.post(`/api/v1/exceptions/${open1?.id ?? ""}/review`, {
      data: { reviewer: REVIEWER, ...step },
    });
    expect(r.ok(), await r.text()).toBe(true);
  }
  const closed = (await rows(request, sid)).find((r) => r.status === "dismissed");
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${sid}?tab=exceptions&exception=${closed?.id ?? ""}`, "light");
  await page.getByRole("radio", { name: /All/ }).click();
  const panel = inspector(page);
  await panel.getByRole("button", { name: "Reopen" }).click();
  // Without a note the API refuses (422), shown in plain words.
  await panel.getByRole("button", { name: "Reopen" }).click();
  await expect(panel.getByText("Reopening needs a note saying why.")).toBeVisible();
  await panel.getByRole("textbox", { name: /why reopen/ }).fill("The carrier sent a new weight");
  await panel.getByRole("button", { name: "Reopen" }).click();
  await expect(page.getByText("Exception open")).toBeVisible();
  await expect(panel.getByText(`${REVIEWER}: Dismissed → Open`)).toBeVisible();
  await expect(panel.getByText("“The carrier sent a new weight”")).toBeVisible();
});

test("no reviewer name: actions wait for one", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions`, "light", false);
  const first = page
    .getByRole("grid", { name: /Exceptions/ })
    .locator("tr[data-row]")
    .first();
  await first.focus();
  await page.keyboard.press("s");
  await expect(page.getByText("Enter your name to review")).toBeVisible();
  await expect(inspector(page).getByRole("button", { name: "Start review" })).toBeDisabled();
});

test("approve: recorded with the reviewer, visible in the header and the audit trail", async ({
  page,
  request,
}) => {
  requireSeed();
  const sid = ids["dev-01"] ?? "";
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${sid}`, "light");
  await page.getByTestId("approve-button").click();
  await page.getByRole("dialog").getByRole("button", { name: "Approve shipment" }).click();
  await expect(page.getByText("Shipment approved")).toBeVisible();
  await expect(page.getByTestId("approval-line")).toContainText(`Approved by ${REVIEWER}`);
  await expect(page.getByTestId("approve-button")).toHaveCount(0);
  const audit = (await (await request.get(`/api/v1/shipments/${sid}/audit?limit=50`)).json()) as {
    items: { event_type: string; actor: string }[];
  };
  const types = audit.items.map((e) => `${e.event_type}:${e.actor}`);
  expect(types).toContain(`shipment_approved:${REVIEWER}`);
  expect(types).toContain("shipment_approval_invalidated:system");
  await page.waitForTimeout(500);
  await expect(page).toHaveScreenshot("approve-approved-light-1440.png", { mask: masks(page) });
});

// ---------------------------------------------------------------- motion

test("motion: inspector, tab changes and list updates keep CLS at 0 and frames smooth", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-08"] ?? ""}`, "light");
  await expect(page.getByRole("tab", { name: /Documents/, selected: true })).toBeVisible();
  await settled(page);
  await startCls(page);
  await page.getByRole("tab", { name: /Reconciliation/ }).click();
  await expect(
    page
      .getByRole("grid", { name: /Reconciliation/ })
      .locator("tr[data-row]")
      .first(),
  ).toBeVisible();
  await page.waitForTimeout(400);
  // Frame times while the inspector springs in.
  await page.evaluate(() => {
    const w = window as unknown as { __frames: number[] };
    w.__frames = [];
    let last = performance.now();
    const tick = (t: number) => {
      w.__frames.push(t - last);
      last = t;
      if (w.__frames.length < 40) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page
    .getByRole("grid", { name: /Reconciliation/ })
    .locator("tr[data-row]")
    .first()
    .click();
  await expect(inspector(page)).toBeVisible();
  await page.waitForTimeout(800);
  const frames = await page.evaluate(() =>
    (window as unknown as { __frames: number[] }).__frames.slice(1),
  );
  const sorted = [...frames].sort((a, b) => a - b);
  const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? 0;
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  test.info().annotations.push({
    type: "frames",
    description: `inspector open: median ${median.toFixed(1)} ms, p95 ${p95.toFixed(1)} ms over ${String(frames.length)} frames`,
  });
  expect(median).toBeLessThan(20);
  // The inspector panel animates only transform and opacity (View Transition snapshots).
  await page.getByRole("radio", { name: /Problems/ }).click();
  await page.waitForTimeout(400);
  await page.getByRole("tab", { name: /Exceptions/ }).click();
  await expect(
    page
      .getByRole("grid", { name: /Exceptions/ })
      .locator("tr[data-row]")
      .first(),
  ).toBeVisible();
  await page.getByRole("combobox", { name: "Severity" }).selectOption("low");
  await page.waitForTimeout(600);
  await page.getByRole("tab", { name: /Documents/ }).click();
  await page.waitForTimeout(600);
  const cls = await readCls(page);
  test.info().annotations.push({ type: "cls", description: JSON.stringify(cls) });
  expect(cls.cls).toBe(0);
});

test("motion: a live list update (status change from another client) causes no shift", async ({
  page,
  request,
}) => {
  requireSeed();
  const sid = ids["dev-08"] ?? "";
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${sid}?tab=exceptions`, "light");
  const grid = page.getByRole("grid", { name: /Exceptions/ });
  await expect(grid.locator("tr[data-row]").first()).toBeVisible();
  await settled(page);
  await startCls(page);
  const target = (await rows(request, sid)).find((r) => r.status === "open");
  expect(target).toBeTruthy();
  await request.post(`/api/v1/exceptions/${target?.id ?? ""}/review`, {
    data: { reviewer: "Another client", status: "in_review" },
  });
  // The list refreshes on its own (polling); the row's badge changes in place.
  await expect(grid.getByText("In review").first()).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(400);
  const cls = await readCls(page);
  test.info().annotations.push({ type: "cls", description: JSON.stringify(cls) });
  expect(cls.cls).toBe(0);
});

// ---------------------------------------------------------------- 5b-2 follow-ups: Inspection

/** dev-08 doc6.pdf's destination: corrected by the fixture reviewer, AI proposal kept. */
async function corrected(request: APIRequestContext): Promise<{ doc: string; field: string }> {
  const detail = (await (await request.get(`/api/v1/shipments/${ids["dev-08"] ?? ""}`)).json()) as {
    documents: { id: string; original_filename: string }[];
  };
  const doc = detail.documents.find((d) => d.original_filename === "doc6.pdf")?.id ?? "";
  const fields = (await (await request.get(`/api/v1/documents/${doc}/fields`)).json()) as {
    id: string;
    field_path: string;
  }[];
  return { doc, field: fields.find((f) => f.field_path === "destination")?.id ?? "" };
}

for (const theme of THEMES) {
  test(`inspection: human-confirmed field with the AI proposal shown separately — ${theme}`, async ({
    page,
    request,
  }) => {
    requireSeed();
    const { doc, field } = await corrected(request);
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, `/shipments/${ids["dev-08"] ?? ""}/documents/${doc}?field=${field}`, theme);
    const row = page.locator(`[data-field="${field}"]`);
    await expect(row).toContainText("Human-confirmed");
    await expect(row).toContainText("Port Antwerp, Belgium");
    const panel = page.getByTestId("field-inspector");
    await expect(panel.getByText("AI proposal (not applied)")).toBeVisible();
    await expect(panel.getByText("Ningbo", { exact: true })).toBeVisible();
    await settled(page);
    await expect(page).toHaveScreenshot(`inspect-proposal-${theme}-1440.png`, {
      mask: masks(page),
    });
    // The human-confirmed row as it looks when not selected (the next row is).
    await row.focus();
    await page.keyboard.press("ArrowDown");
    await expect(row).not.toHaveAttribute("aria-current", "true");
    await page.mouse.move(1, 1);
    await page.waitForTimeout(400);
    await expect(page.getByRole("group", { name: "Places" })).toHaveScreenshot(
      `inspect-human-row-${theme}.png`,
    );
  });
}

test("inspection: reduced motion draws the highlight static (no pulse)", async ({
  page,
  request,
}) => {
  requireSeed();
  const detail = (await (await request.get(`/api/v1/shipments/${ids["dev-02"] ?? ""}`)).json()) as {
    documents: { id: string; original_filename: string }[];
  };
  const doc = detail.documents.find((d) => d.original_filename === "doc3.pdf")?.id ?? "";
  const fields = (await (await request.get(`/api/v1/documents/${doc}/fields`)).json()) as {
    id: string;
    field_path: string;
  }[];
  const field = fields.find((f) => f.field_path === "invoice_number")?.id ?? "";
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-02"] ?? ""}/documents/${doc}?field=${field}`, "light");
  const box = page.getByTestId("evidence-box").first();
  await expect(box).toBeVisible();
  const style = await box.evaluate((el) => {
    const s = getComputedStyle(el);
    return { animation: s.animationName, opacity: s.opacity };
  });
  expect(style.animation).toBe("none");
  expect(style.opacity).toBe("1");
  await settled(page);
  // Compared without disabling animations, so a pulse would show as a difference.
  await expect(page).toHaveScreenshot("inspect-reduced-motion-light-1440.png", {
    mask: masks(page),
    animations: "allow",
  });
});
