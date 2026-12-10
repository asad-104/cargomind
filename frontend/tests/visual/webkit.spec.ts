import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * Safari's engine (WebKit, Phase 5c-2): the key screens on the seeded backend, with the
 * features the design relies on checked where they are used. Runs in the `webkit` project
 * only; its screenshots are WebKit baselines (visual-baseline/webkit/). Motion checks run
 * from motion.spec.ts in the same project. Safari-specific findings: docs/browser-support.md.
 */
test.use({ baseURL: "http://127.0.0.1:5198" });

const THEMES = ["light", "dark"] as const;
const ids: Record<string, string> = {};
let docId = "";

test.beforeAll(async ({ request }) => {
  const page = (await (await request.get("/api/v1/shipment-summaries")).json()) as {
    items: { id: string; name: string; synthetic_example: boolean }[];
  };
  for (const s of page.items.filter((x) => x.synthetic_example)) ids[s.name] = s.id;
  const detail = (await (await request.get(`/api/v1/shipments/${ids["dev-01"] ?? ""}`)).json()) as {
    documents?: { id: string; original_filename: string }[];
  };
  docId = detail.documents?.find((d) => d.original_filename === "doc2.pdf")?.id ?? "";
});

const requireSeed = () => {
  test.skip(!ids["dev-01"] || !docId, "The recorded dev-pass-3 run is not on this machine.");
};

async function open(page: Page, path: string, theme: (typeof THEMES)[number]) {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

async function settled(page: Page) {
  await page.mouse.move(1, 1);
  await page.waitForLoadState("networkidle");
  // Images in view only: WebKit reports lazy images below the fold as not complete until
  // they are scrolled to (Chromium reports them complete).
  await page.waitForFunction(() =>
    Array.from(document.images)
      .filter((i) => {
        const r = i.getBoundingClientRect();
        return r.bottom > 0 && r.top < window.innerHeight && r.width > 0;
      })
      .every((i) => i.complete && i.naturalWidth > 0),
  );
  await page.waitForTimeout(700);
}

test("WebKit supports what the design relies on", async ({ page }) => {
  await page.goto("/");
  const support = await page.evaluate(() => ({
    backdropFilter:
      CSS.supports("backdrop-filter", "blur(1px)") ||
      CSS.supports("-webkit-backdrop-filter", "blur(1px)"),
    linearEasing: CSS.supports("transition-timing-function", "linear(0, 0.5 50%, 1)"),
    viewTransitions: typeof document.startViewTransition === "function",
    containerQueries: CSS.supports("container-type", "inline-size"),
    colorMix: CSS.supports("color", "color-mix(in srgb, red 50%, blue)"),
    clipPathInset: CSS.supports("clip-path", "inset(50%)"),
  }));
  test.info().annotations.push({ type: "webkit-support", description: JSON.stringify(support) });
  // Every one is used directly; a missing one would need a fallback (docs/browser-support.md).
  expect(support).toEqual({
    backdropFilter: true,
    linearEasing: true,
    viewTransitions: true,
    containerQueries: true,
    colorMix: true,
    clipPathInset: true,
  });
});

test("materials: toolbar and sidebar are translucent with a blur", async ({ page }) => {
  requireSeed();
  await open(page, "/exceptions", "light");
  await settled(page);
  // The toolbar's material appears once content scrolls under it.
  await page.locator("#main-content").evaluate((el) => {
    el.scrollTop = 200;
  });
  await page.waitForTimeout(400);
  // The material is on the element or its ::before (the toolbar's); "none" counts as absent.
  const blur = await page.evaluate(() =>
    ["aside[aria-label='Sidebar']", "header[data-scrolled]"].map((sel) => {
      const el = document.querySelector(sel);
      const read = (s: CSSStyleDeclaration | null) => {
        const v =
          s?.getPropertyValue("backdrop-filter") || s?.getPropertyValue("-webkit-backdrop-filter");
        return v && v !== "none" ? v : "";
      };
      const value = el ? read(getComputedStyle(el)) || read(getComputedStyle(el, "::before")) : "";
      return `${sel}: ${value || "none"}`;
    }),
  );
  test.info().annotations.push({ type: "materials", description: blur.join("; ") });
  for (const line of blur) expect(line, line).toMatch(/blur\(/);
});

for (const theme of THEMES) {
  test(`key screens — ${theme}: no layout shift, screenshots`, async ({ page }) => {
    requireSeed();
    const screens: [string, string][] = [
      ["home", "/"],
      ["shipments", "/shipments"],
      ["shipment", `/shipments/${ids["dev-01"] ?? ""}`],
      ["inspection", `/shipments/${ids["dev-01"] ?? ""}/documents/${docId}`],
      ["exceptions", "/exceptions"],
      ["review", "/review"],
    ];
    for (const [name, path] of screens) {
      await open(page, path, theme);
      await startCls(page);
      await settled(page);
      const { cls, sources } = await readCls(page);
      expect(cls, `${name}: ${sources.join("\n")}`).toBe(0);
      await expect(page).toHaveScreenshot(`${name}-${theme}-1440.png`, {
        mask: [page.locator("td:has(time)"), page.locator("time:not(td time)")],
      });
    }
  });
}

test("Quick Look springs in, moves between pages, closes and returns focus", async ({ page }) => {
  requireSeed();
  await open(page, `/shipments/${ids["dev-01"] ?? ""}/documents/${docId}`, "light");
  await settled(page);
  const scroller = page.getByTestId("page-scroller");
  await scroller.focus();
  await page.keyboard.press(" ");
  const look = page.getByTestId("quick-look");
  await page.waitForTimeout(50);
  const early = await look.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a);
  await page.waitForTimeout(600);
  const done = await look.evaluate((el) => new DOMMatrix(getComputedStyle(el).transform).a);
  expect(early).toBeLessThan(1);
  expect(done).toBeCloseTo(1, 2);
  await expect(look).toContainText("Page 1 of 3");
  await page.keyboard.press("ArrowRight");
  await expect(look).toContainText("Page 2 of 3");
  await page.keyboard.press("Escape");
  await expect(look).toBeHidden();
  await expect(scroller).toBeFocused();
});

test("reduced motion: Quick Look and the inspector appear without movement", async ({ page }) => {
  requireSeed();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, `/shipments/${ids["dev-01"] ?? ""}/documents/${docId}`, "light");
  await settled(page);
  const scroller = page.getByTestId("page-scroller");
  await scroller.focus();
  await page.keyboard.press(" ");
  const look = page.getByTestId("quick-look");
  // In the first frame where the panel is visible at all, it is already at full size: no
  // scale-in, only (at most) an instant opacity change. Sampled every frame until visible.
  const firstVisible = await page.evaluate(
    () =>
      new Promise<{ opacity: number; scale: number }>((resolve) => {
        const tick = () => {
          const el = document.querySelector<HTMLElement>('[data-testid="quick-look"]');
          const panel = el?.querySelector<HTMLElement>("[class*='panel']") ?? el;
          const s = panel ? getComputedStyle(panel) : null;
          const opacity = s ? Number(s.opacity) : 0;
          if (s && opacity > 0) {
            resolve({ opacity, scale: new DOMMatrix(s.transform).a });
          } else requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }),
  );
  expect(firstVisible.scale).toBeCloseTo(1, 2);
  await page.keyboard.press("Escape");
  await expect(look).toBeHidden();
  const durations = await page.evaluate(() =>
    document.getAnimations().map((a) => {
      const d = a.effect?.getComputedTiming().duration;
      return typeof d === "number" ? d : 0;
    }),
  );
  expect(durations.every((d) => d <= 200)).toBe(true);
});
