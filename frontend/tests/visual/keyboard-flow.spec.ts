import { expect, test } from "@playwright/test";
import type { Locator, Page } from "@playwright/test";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * The main flow with the keyboard only (docs/accessibility.md): skip link → reviewer name →
 * create a shipment → upload → Inspection → confirm and correct a field → start and resolve
 * an exception → approve (blocked, then allowed after closing every exception) → export. No mouse event is sent: every
 * step is Tab, arrows, Enter, Escape or a documented shortcut, and every Tab stop must show
 * a visible focus indicator. Landmarks, one h1 per screen and focus return after dialogs,
 * sheets and menus are checked on the way (AC-56).
 *
 * Runs on the seeded backend in its own Playwright project, after every other test: it
 * writes (confirms, corrects, resolves, approves), and the screenshots must not see that.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });

const REVIEWER = "Keyboard reviewer";

/** The focused element and whether it shows a focus indicator (outline or box-shadow on
 * itself, or a ring drawn by its wrapper for inputs inside a field). */
async function focusInfo(page: Page) {
  return page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return { name: "<body>", visible: false };
    const shows = (n: Element | null) => {
      if (!n) return false;
      const s = getComputedStyle(n);
      const outline = s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0;
      return outline || (s.boxShadow !== "none" && s.boxShadow !== "");
    };
    const visible =
      el.matches(":focus-visible") &&
      (shows(el) || shows(el.parentElement) || shows(el.closest("[data-focus-ring]")));
    const name =
      el.getAttribute("aria-label") ?? el.textContent.trim().replace(/\s+/g, " ").slice(0, 40);
    return { name: `${el.tagName.toLowerCase()} "${name}"`, visible };
  });
}

/** Tab (or Shift+Tab) until `target` has focus; every stop on the way must show focus. */
async function tabTo(page: Page, target: Locator, { back = false, max = 80 } = {}) {
  await expect(target, "Tab target").toHaveCount(1);
  if (await target.evaluate((n) => n === document.activeElement)) return; // already there
  const missing: string[] = [];
  for (let i = 0; i < max; i++) {
    await page.keyboard.press(back ? "Shift+Tab" : "Tab");
    const info = await focusInfo(page);
    if (!info.visible) missing.push(info.name);
    if (await target.evaluate((n) => n === document.activeElement).catch(() => false)) {
      expect(missing, "Tab stops without a visible focus indicator").toEqual([]);
      return;
    }
  }
  throw new Error(`Tab never reached the target; stops without focus: ${missing.join(", ")}`);
}

/** ⌘K, type, Enter: keyboard navigation to a top-level screen. */
async function go(page: Page, label: string) {
  await page.keyboard.press("Meta+k");
  const palette = page.getByRole("dialog");
  await expect(palette).toBeVisible();
  await page.keyboard.type(label);
  await page.keyboard.press("Enter");
  await expect(palette).toBeHidden();
}

/** Landmarks and heading structure of the current screen. */
async function structure(page: Page) {
  await expect(page.getByRole("main")).toHaveCount(1);
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveCount(1);
  await expect(page.getByRole("banner")).toHaveCount(1);
  await expect(page.locator("h1")).toHaveCount(1);
}

/** Arrow down a grid until the focused row contains `text`; Enter opens it. */
async function openRow(page: Page, grid: Locator, text: string | RegExp) {
  await tabTo(page, grid.locator('tr[data-row][tabindex="0"]'));
  for (let i = 0; i < 60; i++) {
    const row = grid.locator("tr[data-row]:focus");
    if (await row.filter({ hasText: text }).count()) {
      await page.keyboard.press("Enter");
      return;
    }
    await page.keyboard.press("ArrowDown");
  }
  throw new Error(`no row with ${String(text)}`);
}

test("the main flow works with the keyboard only", async ({ page, request }) => {
  test.setTimeout(180_000);
  const seeded = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  test.skip(
    !seeded.items.some((s) => s.name === "dev-16"),
    "The recorded dev-pass-3 run is not on this machine, so the seeded backend started empty.",
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.evaluate(() => document.fonts.ready);

  await test.step("skip link is the first Tab stop and moves focus to the content", async () => {
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    expect((await focusInfo(page)).visible).toBe(true);
    await page.keyboard.press("Enter");
    await expect(page.locator("#main-content")).toBeFocused();
    await structure(page);
  });

  await test.step("reviewer name in Settings", async () => {
    await go(page, "Settings");
    await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
    await structure(page);
    const name = page.getByRole("textbox", { name: "Reviewer name" });
    await tabTo(page, name);
    await page.keyboard.type(REVIEWER);
    await page.keyboard.press("Enter");
    await expect(page.getByText(`recorded as ${REVIEWER}`)).toBeVisible();
  });

  let shipmentUrl = "";
  await test.step("create a shipment in the sheet; focus returns when it closes", async () => {
    await go(page, "Shipments");
    await structure(page);
    const create = page.getByRole("button", { name: "New shipment" });
    await tabTo(page, create);
    await page.keyboard.press("Enter");
    const sheet = page.getByRole("dialog", { name: "New shipment" });
    await expect(sheet).toBeVisible();
    // Escape closes the sheet and focus returns to the button that opened it.
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(create).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(sheet).toBeVisible();
    await expect(sheet.getByRole("textbox", { name: "Shipment name" })).toBeFocused();
    await page.keyboard.type("Keyboard flow");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "Keyboard flow", level: 1 })).toBeVisible();
    shipmentUrl = page.url();
  });

  await test.step("upload a document with the file chooser", async () => {
    await structure(page);
    const choose = page.getByRole("button", { name: "Choose files…" });
    await tabTo(page, choose);
    const chooser = page.waitForEvent("filechooser");
    await page.keyboard.press("Enter");
    await (await chooser).setFiles("../eval/datasets/dev/dev-03/doc1.pdf");
    await expect(page.getByText("doc1.pdf added")).toBeVisible();
    expect(shipmentUrl).toMatch(/\/shipments\/[0-9a-f]+/);
  });

  await test.step("open a seeded document in Inspection", async () => {
    await go(page, "Shipments");
    await openRow(page, page.getByRole("grid", { name: /Shipments/ }), "dev-16");
    await expect(page.getByRole("heading", { name: "dev-16", level: 1 })).toBeVisible();
    await openRow(page, page.getByRole("grid", { name: /Documents/ }), "doc1.pdf");
    await expect(page.getByRole("heading", { name: "doc1.pdf", level: 1 })).toBeVisible();
    await structure(page);
  });

  await test.step("confirm one field and correct another", async () => {
    const fields = page.locator("[data-field]");
    await tabTo(page, fields.first());
    // Down the list to a value that can be confirmed (not empty), C confirms it.
    for (let i = 0; i < 40; i++) {
      const text = (await page.locator("[data-field]:focus").textContent()) ?? "";
      if (/AI-extracted/.test(text) && !/Not found|No value/.test(text)) break;
      await page.keyboard.press("ArrowDown");
    }
    await page.keyboard.press("c");
    await expect(page.getByText("Value confirmed")).toBeVisible();
    await expect(page.locator("[data-field]:focus")).toContainText("Human-confirmed");
    // A text field: E opens the correction with focus in its input; Tab to Save, Enter.
    for (let i = 0; i < 40; i++) {
      const text = (await page.locator("[data-field]:focus").textContent()) ?? "";
      if (/number|Reference/i.test(text) && !/Human-confirmed/.test(text)) break;
      await page.keyboard.press("ArrowDown");
    }
    await page.keyboard.press("e");
    const value = page.getByRole("textbox", { name: "Corrected value" });
    await expect(value).toBeFocused();
    await page.keyboard.press("ControlOrMeta+a");
    await page.keyboard.type("KB-0001");
    await tabTo(page, page.getByRole("button", { name: "Save correction" }));
    await page.keyboard.press("Enter");
    await expect(page.getByText("Correction saved")).toBeVisible();
  });

  await test.step("start and resolve an exception", async () => {
    // The breadcrumb leads back to the shipment.
    await tabTo(page, page.getByRole("link", { name: "dev-16" }), { back: true });
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "dev-16", level: 1 })).toBeVisible();
    const tab = page.getByRole("tab", { name: /Exceptions/ });
    await tabTo(page, page.getByRole("tab", { selected: true }));
    for (let i = 0; i < 4 && !(await tab.evaluate((n) => n === document.activeElement)); i++) {
      await page.keyboard.press("ArrowRight");
    }
    await page.keyboard.press("Enter");
    await expect(tab).toHaveAttribute("aria-selected", "true");
    const grid = page.getByRole("grid", { name: /Exceptions/ });
    await expect(grid.locator("tr[data-row]").first()).toBeVisible();
    await tabTo(page, grid.locator('tr[data-row][tabindex="0"]'));
    // Other specs work on dev-16 too: arrow down to an exception that is still Open.
    const focused = grid.locator("tr[data-row]:focus");
    for (let i = 0; i < 30 && !/\bOpen\b/.test((await focused.textContent()) ?? ""); i++) {
      await page.keyboard.press("ArrowDown");
    }
    await expect(focused).toContainText("Open");
    await page.keyboard.press("s");
    await expect(focused).toContainText("In review");
    await page.keyboard.press("r");
    const note = page.getByRole("textbox", { name: "Note (optional)" });
    await expect(note).toBeFocused();
    await page.keyboard.type("Checked with the keyboard");
    await page.keyboard.press("Enter");
    await expect(page.getByText("Exception resolved")).toBeVisible();
  });

  await test.step("approve while blocked: the dialog explains; Escape returns focus", async () => {
    const approve = page.getByTestId("approve-button");
    await tabTo(page, approve, { back: true });
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: /can't be approved yet/ });
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(approve).toBeFocused();
  });

  await test.step("close every exception by keyboard, then approve (dev-14)", async () => {
    // dev-14: every exception is closed here, then the shipment is approved.
    await go(page, "Shipments");
    await openRow(page, page.getByRole("grid", { name: /Shipments/ }), "dev-14");
    await expect(page.getByRole("heading", { name: "dev-14", level: 1 })).toBeVisible();
    const tab = page.getByRole("tab", { name: /Exceptions/ });
    await tabTo(page, page.getByRole("tab", { selected: true }));
    for (let i = 0; i < 4 && !(await tab.evaluate((n) => n === document.activeElement)); i++) {
      await page.keyboard.press("ArrowRight");
    }
    await page.keyboard.press("Enter");
    const grid = page.getByRole("grid", { name: /Exceptions/ });
    const rows = grid.locator("tr[data-row]");
    await expect(rows.first()).toBeVisible(); // loaded before counting
    const total = await rows.count();
    expect(total).toBeGreaterThan(0);
    for (let n = 0; n < 30 && (await rows.count()) > 0; n++) {
      await tabTo(page, grid.locator('tr[data-row][tabindex="0"]'));
      const before = await rows.count();
      await page.keyboard.press("s");
      await expect(grid.locator("tr[data-row]:focus")).toContainText("In review");
      await page.keyboard.press("d");
      const reason = page.getByRole("textbox", { name: /Reason for dismissing/ });
      await expect(reason).toBeFocused();
      await page.keyboard.type("Reviewed with the keyboard; accepted as is");
      await page.keyboard.press("Enter");
      await expect(rows).toHaveCount(before - 1);
    }
    await expect(rows).toHaveCount(0);
    // With no row left, focus goes to the selected status filter, not to <body>.
    await expect(page.getByRole("radio", { name: /Active/, checked: true })).toBeFocused();

    const approve = page.getByTestId("approve-button");
    await tabTo(page, approve, { back: true });
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Approve this shipment?" });
    await expect(dialog).toBeVisible();
    await tabTo(page, dialog.getByRole("button", { name: "Approve shipment" }));
    await page.keyboard.press("Enter");
    await expect(page.getByText("Shipment approved")).toBeVisible();
    await expect(dialog).toBeHidden();
    // The button is gone once approved; focus moves to the line that says who approved.
    await expect(approve).toHaveCount(0);
    await expect(page.getByTestId("approval-line")).toBeFocused();
    await expect(page.getByTestId("approval-line")).toContainText(`Approved by ${REVIEWER}`);
  });

  await test.step("export from the menu; focus returns to the menu button", async () => {
    const exportButton = page.getByRole("button", { name: "Export" });
    await tabTo(page, exportButton);
    await page.keyboard.press("Enter");
    const menu = page.getByRole("menu");
    await expect(menu).toBeVisible();
    await expect(menu.getByRole("menuitem").first()).toBeFocused();
    const download = page.waitForEvent("download");
    await page.keyboard.press("Enter");
    expect((await download).suggestedFilename()).toMatch(/\.(json|csv)$/);
    await expect(menu).toBeHidden();
    await expect(exportButton).toBeFocused();
  });
});
