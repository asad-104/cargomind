import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";

/**
 * Phase 5b-3b screens against the seeded backend (recorded dev pass 3 results for DEV
 * bundles, the seed's labelled "Simulated failure (fixture)" on dev-15 and the review
 * fixtures): Audit tab and Activity, Export, Settings, Usage, Documents and the Review
 * queue. No model key. Runs after triage.spec.ts (alphabetical order, one worker), so
 * counts are read from the API, never assumed.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });
test.describe.configure({ mode: "serial" });

type Theme = "light" | "dark";
const THEMES = ["light", "dark"] as const;
const VIEWPORTS = [
  { name: "1440", width: 1440, height: 900 },
  { name: "1280", width: 1280, height: 800 },
] as const;
const ids: Record<string, string> = {};

test.beforeAll(async ({ request }) => {
  const page = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of page.items.filter((x) => x.synthetic_example)) ids[s.name] = s.id;
});

const requireSeed = () => {
  test.skip(
    !ids["dev-01"] || !ids["dev-15"],
    "The recorded dev-pass-3 run is not on this machine, so the seeded backend started empty.",
  );
};
const masks = (page: Page) => [page.locator("td:has(time)"), page.locator("time")];

async function open(page: Page, path: string, theme: Theme) {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

async function settled(page: Page) {
  await page.mouse.move(1, 1);
  await page.waitForFunction(() =>
    Array.from(document.images).every((i) => i.complete && i.naturalWidth > 0),
  );
  await page.waitForTimeout(700);
}

async function context(browser: Browser, width: number, height: number, scale = 1) {
  return browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale });
}

const SCREENS = [
  { name: "documents", path: () => "/documents", ready: "Documents in all shipments" },
  { name: "review", path: () => "/review", ready: "Review queue" },
  // The global list also holds other spec files' events, whose number depends on timing;
  // the shot shows one actor's events (the seed's fixture reviewer), which never change.
  {
    name: "activity",
    path: () => "/activity",
    ready: "Activity in all shipments",
    actor: "Fixture reviewer (seed script)",
  },
  {
    name: "audit",
    path: () => `/shipments/${ids["dev-01"] ?? ""}?tab=audit`,
    ready: "Audit trail for this shipment",
  },
] as const;

// ---------------------------------------------------------------- every screen, both themes

for (const theme of THEMES) {
  for (const vp of VIEWPORTS) {
    for (const screen of SCREENS) {
      test(`${screen.name} — ${theme} ${vp.name}`, async ({ browser }) => {
        requireSeed();
        const ctx = await context(browser, vp.width, vp.height);
        const page = await ctx.newPage();
        await open(page, screen.path(), theme);
        if ("actor" in screen) {
          await page.getByRole("combobox", { name: "Actor" }).selectOption(screen.actor);
        }
        const grid = page.getByRole("grid", { name: screen.ready });
        await expect(grid.locator("tr[data-row]").first()).toBeVisible();
        await settled(page);
        await expect(page).toHaveScreenshot(`${screen.name}-${theme}-${vp.name}.png`, {
          // Seeded fixture events can share a timestamp, so their order (and with it the
          // Document column) may differ between seeds; the rest of the row is identical.
          mask:
            "actor" in screen
              ? [...masks(page), page.locator("tr[data-row] td:nth-child(5)")]
              : masks(page),
        });
        await ctx.close();
      });
    }
    for (const name of ["settings", "usage"] as const) {
      test(`${name} — ${theme} ${vp.name}`, async ({ browser }) => {
        requireSeed();
        const ctx = await context(browser, vp.width, vp.height);
        const page = await ctx.newPage();
        await open(page, `/${name}`, theme);
        await expect(
          page.getByRole("heading", { name: name === "settings" ? "Settings" : "Usage" }),
        ).toBeVisible();
        await expect(
          page.getByText(name === "settings" ? "Processing worker" : "This month"),
        ).toBeVisible();
        await settled(page);
        await expect(page).toHaveScreenshot(`${name}-${theme}-${vp.name}.png`, {
          mask: masks(page),
        });
        await ctx.close();
      });
    }
  }
}

test("review queue at 2x, with an item in the inspector", async ({ browser }) => {
  requireSeed();
  const ctx = await context(browser, 1440, 900, 2);
  const page = await ctx.newPage();
  await open(page, "/review", "light");
  const grid = page.getByRole("grid", { name: "Review queue" });
  await grid.locator("tr[data-row]").first().click();
  const panel = page.getByRole("complementary", { name: "Review item" });
  await expect(panel.getByRole("link", { name: "Open in Inspection" })).toBeVisible();
  await settled(page);
  await expect(page).toHaveScreenshot("review-inspector-light-1440@2x.png", { mask: masks(page) });
  await ctx.close();
});

// ---------------------------------------------------------------- review queue

test("review queue: counts match the API, failed page first, sidebar count", async ({
  page,
  request,
}) => {
  requireSeed();
  const api = (await (await request.get("/api/v1/review-queue?limit=1")).json()) as {
    counts: Record<string, number>;
    counts_total: number;
  };
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/review", "light");
  await expect(page.getByText(`${String(api.counts_total)} items need a person`)).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: /Review queue/ })).toContainText(
    String(api.counts_total),
  );
  const first = page.getByRole("grid", { name: "Review queue" }).locator("tr[data-row]").first();
  await expect(first).toContainText("Page not read");
  await expect(first).toContainText("dev-15");
  for (const [kind, label] of [
    ["failed_page", "Page not read"],
    ["proposal", "AI proposal"],
    ["needs_review", "Needs review"],
    ["uncertain_field", "Uncertain value"],
  ] as const) {
    await expect(page.getByRole("radio", { name: new RegExp(label) })).toContainText(
      String(api.counts[kind] ?? 0),
    );
  }
});

test("review queue: keyboard — arrows move, Enter opens Inspection at the field", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/review", "light");
  await page.getByRole("radio", { name: /Uncertain value/ }).click();
  const rows = page.getByRole("grid", { name: "Review queue" }).locator("tr[data-row]");
  await rows.first().focus();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toHaveAttribute("aria-current", "true");
  await expect(page.getByRole("complementary", { name: "Review item" })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/documents\/[0-9a-f]+\?field=[0-9a-f]+/);
  const field = new URL(page.url()).searchParams.get("field") ?? "";
  await expect(page.locator(`[data-field="${field}"]`)).toHaveAttribute("aria-current", "true");
});

test("review queue: a page not read opens Inspection on that page", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/review", "light");
  await page.getByRole("radio", { name: /Page not read/ }).click();
  const row = page.getByRole("grid", { name: "Review queue" }).locator("tr[data-row]").first();
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\?page=1$/);
  await expect(page.getByRole("note").filter({ hasText: "Not read" }).first()).toBeInViewport();
  await expect(page.getByText("Simulated failure (fixture)")).toBeVisible();
});

// ---------------------------------------------------------------- documents

test("documents: filters, Quick Look on Space, Enter opens Inspection", async ({
  page,
  request,
}) => {
  requireSeed();
  const api = (await (await request.get("/api/v1/document-rows?limit=1")).json()) as {
    by_status: Record<string, number>;
    by_type: Record<string, number>;
  };
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/documents", "light");
  const grid = page.getByRole("grid", { name: "Documents in all shipments" });
  await expect(page.getByRole("radio", { name: /Processed/ })).toContainText(
    String(api.by_status.processed ?? 0),
  );
  await page.getByRole("combobox", { name: "Document type" }).selectOption("packing_list");
  await expect(grid.locator("tr[data-row]")).toHaveCount(api.by_type.packing_list ?? 0);
  await page.getByRole("textbox", { name: "Search documents" }).fill("dev-15");
  await expect(grid.locator("tr[data-row]")).toHaveCount(1);
  const row = grid.locator("tr[data-row]").first();
  await expect(row).toContainText("dev-15");
  await row.focus();
  await page.keyboard.press(" ");
  const look = page.getByRole("dialog");
  await expect(look).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(look).toBeHidden();
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/shipments\/[0-9a-f]+\/documents\/[0-9a-f]+$/);
});

test("documents: the failed page is counted and labelled on its row", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/documents", "light");
  await page.getByRole("textbox", { name: "Search documents" }).fill("dev-15");
  const grid = page.getByRole("grid", { name: "Documents in all shipments" });
  await expect(grid.locator("tr[data-row]")).toHaveCount(4); // dev-15's four documents
  await expect(grid.getByRole("row", { name: /doc2\.pdf/ })).toContainText("1 page not read");
});

// ---------------------------------------------------------------- activity and audit

test("audit tab: approval and approval-removed events are visible and filterable", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-01"] ?? ""}?tab=audit`, "light");
  const grid = page.getByRole("grid", { name: "Audit trail for this shipment" });
  await expect(grid.getByText("Shipment approved").first()).toBeVisible();
  await expect(grid.getByText("Approval removed").first()).toBeVisible();
  const type = page.getByRole("combobox", { name: "Event type" });
  const option = await type
    .locator("option", { hasText: "Approval removed" })
    .getAttribute("value");
  await type.selectOption(option ?? "");
  await expect(grid.locator("tr[data-row]").first()).toContainText("Approval removed");
  for (const r of await grid.locator("tr[data-row]").all()) {
    await expect(r).toContainText("Approval removed");
  }
});

test("activity: Enter opens the event's entity; no document text in the rows", async ({
  page,
  request,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/activity", "light");
  const actor = page.getByRole("combobox", { name: "Actor" });
  const fixture = await actor
    .locator("option", { hasText: "Fixture reviewer" })
    .first()
    .getAttribute("value");
  await actor.selectOption(fixture ?? "");
  const grid = page.getByRole("grid", { name: "Activity in all shipments" });
  const reviewed = grid.getByRole("row", { name: /Field reviewed/ }).first();
  await reviewed.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/documents\/[0-9a-f]+\?field=[0-9a-f]+/);
  // The API carries identifiers and metadata only: no page text reaches the timeline.
  const body = await (await request.get("/api/v1/activity?limit=200")).text();
  expect(body).not.toContain("418 Mill Street");
});

// ---------------------------------------------------------------- export

test("export: JSON download states the schema and the approval state", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-08"] ?? ""}`, "light");
  await page.getByRole("button", { name: "Export" }).click();
  const wait = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "JSON (export-v1)" }).click();
  const file = await wait;
  expect(file.suggestedFilename()).toMatch(/^shipment-[0-9a-f]+\.json$/);
  const toast = page.getByRole("status").filter({ hasText: "export-v1" });
  await expect(toast).toContainText("Not approved");
  await expect(toast).toContainText("open exceptions included");
  await expect(toast).toContainText("not an approval");
  await settled(page);
  await expect(page).toHaveScreenshot("export-toast-light-1440.png", { mask: masks(page) });
});

test("export: CSV download", async ({ page }) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, `/shipments/${ids["dev-08"] ?? ""}`, "light");
  await page.getByRole("button", { name: "Export" }).click();
  const wait = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "CSV (export-v1)" }).click();
  expect((await wait).suggestedFilename()).toMatch(/\.csv$/);
  await expect(page.getByRole("status").filter({ hasText: "export-v1" })).toContainText(
    "not an approval",
  );
});

// ---------------------------------------------------------------- settings

test("settings: theme, density, reduced motion and reviewer name apply and persist", async ({
  page,
}) => {
  requireSeed();
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "/settings", "light");
  await page.getByRole("radio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("radio", { name: "Comfortable" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
  await page.getByRole("radio", { name: "On" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduced");
  await page.getByRole("textbox", { name: "Reviewer name" }).fill("Settings check");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Reviewer name saved" })).toBeVisible();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
  await expect(page.locator("html")).toHaveAttribute("data-motion", "reduced");
  await expect(page.getByRole("textbox", { name: "Reviewer name" })).toHaveValue("Settings check");
  // Comfortable density: dense table rows use the standard row height.
  await page.goto("/documents");
  const row = page
    .getByRole("grid", { name: "Documents in all shipments" })
    .locator("tr[data-row] td")
    .first();
  await expect(row).toBeVisible();
  const comfortable = await row.evaluate((el) => el.getBoundingClientRect().height);
  await page.goto("/settings");
  await page.getByRole("radio", { name: "Compact" }).click();
  await page.getByRole("radio", { name: "System" }).last().click();
  await page.getByRole("textbox", { name: "Reviewer name" }).fill("");
  await page.getByRole("button", { name: "Save" }).click();
  await page.goto("/documents");
  const compact = await page
    .getByRole("grid", { name: "Documents in all shipments" })
    .locator("tr[data-row] td")
    .first()
    .evaluate((el) => el.getBoundingClientRect().height);
  expect(comfortable).toBeGreaterThan(compact);
});

// ---------------------------------------------------------------- motion: no layout shift

for (const path of ["/documents", "/review", "/activity", "/settings", "/usage"]) {
  test(`CLS 0 while ${path} loads and its filters change`, async ({ page }) => {
    requireSeed();
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(() => {
      const w = window as unknown as { __cls: number };
      w.__cls = 0;
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as unknown as {
          value: number;
          hadRecentInput: boolean;
        }[]) {
          if (!e.hadRecentInput) w.__cls += e.value;
        }
      }).observe({ type: "layout-shift", buffered: true });
    });
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(800);
    const onLoad = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
    test.info().annotations.push({ type: "cls-load", description: String(onLoad) });
    expect(onLoad).toBe(0);
    if (path === "/review" || path === "/documents") {
      await startCls(page);
      await page.getByRole("radio").nth(1).click();
      await page.waitForTimeout(800);
      const cls = await readCls(page);
      test.info().annotations.push({ type: "cls-filter", description: JSON.stringify(cls) });
      expect(cls.cls).toBe(0);
    }
  });
}
