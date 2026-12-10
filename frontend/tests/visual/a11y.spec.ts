import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * Automated accessibility checks (axe-core, WCAG 2.2 A and AA plus axe best practices) on
 * every screen and every overlay state, in light and dark, against the seeded backend
 * (recorded dev-pass-3 results; docs/accessibility.md). Any violation fails the test, except
 * the documented exceptions in ALLOWED (each with its reason). Runs first (alphabetical
 * order, one worker), on the freshly seeded database. AC-56 (automated part).
 */
test.use({ baseURL: "http://127.0.0.1:5198" });

const THEMES = ["light", "dark"] as const;
type Theme = (typeof THEMES)[number];
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"];

/** Rules switched off, each with the reason (also in docs/accessibility.md). */
const ALLOWED: Record<string, string> = {};

const ids: Record<string, string> = {};
let docId = "";
let excId = "";

test.beforeAll(async ({ request }) => {
  const page = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of page.items.filter((x) => x.synthetic_example)) ids[s.name] = s.id;
  const docs = (await (await request.get(`/api/v1/shipments/${ids["dev-08"] ?? ""}`)).json()) as {
    documents?: { id: string; original_filename: string }[];
  };
  docId = docs.documents?.find((d) => d.original_filename === "doc3.pdf")?.id ?? "";
  const rows = (await (
    await request.get(`/api/v1/exception-rows?shipment_id=${ids["dev-08"] ?? ""}&limit=1`)
  ).json()) as { items: { id: string }[] };
  excId = rows.items[0]?.id ?? "";
});

const requireSeed = () => {
  test.skip(!ids["dev-08"] || !docId, "The recorded dev-pass-3 run is not on this machine.");
};

async function open(page: Page, path: string, theme: Theme) {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(500); // entrance transitions finish (contrast is read from pixels)
}

type Violation = {
  id: string;
  impact: string | null;
  help: string;
  nodes: { target: unknown; failureSummary?: string }[];
};

async function audit(page: Page): Promise<Violation[]> {
  const result = await new AxeBuilder({ page })
    .withTags(TAGS)
    .disableRules(Object.keys(ALLOWED))
    .analyze();
  return result.violations as Violation[];
}

const describe = (vs: Violation[]) =>
  vs.map(
    (v) =>
      `${v.id} (${v.impact ?? "?"}): ${v.help} — ${v.nodes
        .slice(0, 4)
        .map(
          (n) =>
            JSON.stringify(n.target) +
            (v.id === "color-contrast"
              ? ` [${(n.failureSummary ?? "").replace(/\s+/g, " ")}]`
              : ""),
        )
        .join(", ")}${v.nodes.length > 4 ? ` +${String(v.nodes.length - 4)}` : ""}`,
  );

const SCREENS: { name: string; path: () => string; then?: (page: Page) => Promise<void> }[] = [
  { name: "home", path: () => "/" },
  { name: "shipments", path: () => "/shipments" },
  { name: "shipment documents", path: () => `/shipments/${ids["dev-08"] ?? ""}` },
  {
    name: "shipment reconciliation",
    path: () => `/shipments/${ids["dev-08"] ?? ""}?tab=reconciliation`,
  },
  { name: "shipment exceptions", path: () => `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions` },
  { name: "shipment audit", path: () => `/shipments/${ids["dev-08"] ?? ""}?tab=audit` },
  {
    name: "exception inspector",
    path: () => `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions&exception=${excId}`,
  },
  { name: "inspection", path: () => `/shipments/${ids["dev-08"] ?? ""}/documents/${docId}` },
  {
    name: "inspection, field inspector",
    path: () => `/shipments/${ids["dev-08"] ?? ""}/documents/${docId}`,
    then: async (page) => {
      await page.locator("[data-field]").first().click();
      await expect(page.getByRole("complementary", { name: /Field/ })).toBeVisible();
      await page.waitForTimeout(400);
    },
  },
  { name: "exceptions", path: () => "/exceptions" },
  { name: "documents", path: () => "/documents" },
  { name: "review queue", path: () => "/review" },
  { name: "activity", path: () => "/activity" },
  { name: "usage", path: () => "/usage" },
  { name: "settings", path: () => "/settings" },
  {
    name: "new shipment sheet",
    path: () => "/shipments",
    then: async (page) => {
      await page.getByRole("button", { name: "New shipment" }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.waitForTimeout(400);
    },
  },
  {
    name: "approve dialog",
    path: () => `/shipments/${ids["dev-08"] ?? ""}`,
    then: async (page) => {
      await page.getByTestId("approve-button").click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.waitForTimeout(400);
    },
  },
  {
    name: "export menu",
    path: () => `/shipments/${ids["dev-08"] ?? ""}`,
    then: async (page) => {
      await page.getByRole("button", { name: "Export" }).click();
      await expect(page.getByRole("menu")).toBeVisible();
      await page.waitForTimeout(300);
    },
  },
  {
    name: "command palette",
    path: () => "/",
    then: async (page) => {
      await page.keyboard.press("Meta+k");
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.waitForTimeout(300);
    },
  },
];

for (const theme of THEMES) {
  for (const screen of SCREENS) {
    test(`axe: ${screen.name} — ${theme}`, async ({ page }) => {
      requireSeed();
      await open(page, screen.path(), theme);
      if (screen.then) await screen.then(page);
      const violations = await audit(page);
      expect(describe(violations), `${screen.name} (${theme})`).toEqual([]);
    });
  }
}

// ---------------------------------------------------------------- accessibility-tree snapshots

/** Times change with the clock; everything else in the tree is recorded data. */
const normalize = (tree: string) =>
  tree
    .replace(
      /\b(\d+ (second|minute|hour|day|week|month|year)s? ago|yesterday|just now|today)\b/gi,
      "<time>",
    )
    .replace(/\b\d{1,2} [A-Z][a-z]{2} \d{4}(, \d{2}:\d{2})?/g, "<date>");

/** Roles, names and states of the review screens (docs/accessibility.md). A change to any
 * of them fails here, so it is seen and reviewed, never silent. */
const TREES: { name: string; path: () => string; region: (page: Page) => Promise<string> }[] = [
  {
    name: "inspection",
    path: () => `/shipments/${ids["dev-08"] ?? ""}/documents/${docId}`,
    region: async (page) => {
      await page.locator("[data-field]").first().click();
      await expect(page.getByTestId("field-inspector")).toBeVisible();
      return (
        (await page.getByRole("main").ariaSnapshot()) +
        "\n--- inspector\n" +
        (await page.getByTestId("field-inspector").ariaSnapshot())
      );
    },
  },
  {
    name: "exceptions",
    path: () => `/shipments/${ids["dev-08"] ?? ""}?tab=exceptions&exception=${excId}`,
    region: async (page) => {
      await expect(page.getByRole("complementary", { name: "Exception" })).toBeVisible();
      return (
        (await page.getByRole("tabpanel").ariaSnapshot()) +
        "\n--- inspector\n" +
        (await page.getByRole("complementary", { name: "Exception" }).ariaSnapshot())
      );
    },
  },
  {
    name: "review-queue",
    path: () => "/review",
    region: async (page) => page.getByRole("main").ariaSnapshot(),
  },
];

for (const tree of TREES) {
  test(`accessibility tree: ${tree.name}`, async ({ page }) => {
    requireSeed();
    await open(page, tree.path(), "light");
    expect(normalize(await tree.region(page))).toMatchSnapshot(`a11y-tree-${tree.name}.txt`);
  });
}
