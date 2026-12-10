import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { readCls, startCls } from "./helpers";
import { resetBackends } from "./reset";

// Every test starts from the seeded (or empty) state, whatever ran before it.
test.beforeEach(async ({ request }) => {
  await resetBackends(request);
});

/**
 * Home and app shell against the real backend (playwright.config.ts starts it on an empty
 * scratch database with no model API key). Order matters: the empty-database state is shot
 * first, then shipments are seeded through the real API. Loading and error states hold or
 * refuse the real requests in the browser; no response is ever fabricated.
 */

type Theme = "light" | "dark";
const VIEWPORTS = [
  { name: "1440", width: 1440, height: 900, scale: 1 },
  { name: "1280", width: 1280, height: 800, scale: 1 },
  { name: "1440-2x", width: 1440, height: 900, scale: 2 },
] as const;

/** Volatile values (relative times, IDs) are masked in screenshot comparisons. */
// IDs are masked with their row, so the mask does not change size with the ID's text.
const masks = (page: Page) => [page.locator("time"), page.locator("[data-id]").locator("..")];

async function open(page: Page, path: string, theme: Theme) {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.goto(path);
  await page.evaluate(() => document.fonts.ready);
}

const scroller = (page: Page) => page.locator("[data-shell-scroller]");

async function scrollTo(page: Page, top: number) {
  await scroller(page).evaluate((el, y) => {
    el.scrollTo({ top: y, behavior: "instant" });
  }, top);
  await page.waitForTimeout(600); // reveals and the toolbar material settle
}

/** Viewport screenshots down the page (the content scrolls inside the shell). */
/** Retina runs keep device pixels, so 0.5px hairlines are visible in the image. */
const scaleOf = (page: Page) =>
  page.evaluate(() => (window.devicePixelRatio > 1 ? ("device" as const) : ("css" as const)));

async function shootPage(page: Page, prefix: string, max = 6) {
  const scale = await scaleOf(page);
  const { height, client } = await scroller(page).evaluate((el) => ({
    height: el.scrollHeight,
    client: el.clientHeight,
  }));
  const step = client - 160;
  for (let i = 0, y = 0; i < max; i++, y += step) {
    const top = Math.min(y, height - client);
    await scrollTo(page, top);
    await expect(page).toHaveScreenshot(`${prefix}-${String(i + 1)}.png`, {
      mask: masks(page),
      scale,
    });
    if (top >= height - client) break;
  }
  await scrollTo(page, 0);
}

/** A minimal text-layer PDF (synthetic content), built in the browser. */
function pdfSource(lines: string[]): string {
  const esc = (s: string) => s.replace(/[\\()]/g, (c) => `\\${c}`);
  const text = lines.map((l, i) => `${i ? "0 -16 Td " : ""}(${esc(l)}) Tj`).join(" ");
  const stream = `BT /F1 11 Tf 72 740 Td ${text} ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${String(stream.length)} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => {
    offsets.push(out.length);
    out += `${String(i + 1)} 0 obj\n${body}\nendobj\n`;
  });
  const xref = out.length;
  out += `xref\n0 ${String(objects.length + 1)}\n0000000000 65535 f \n`;
  for (const o of offsets) out += `${String(o).padStart(10, "0")} 00000 n \n`;
  out += `trailer\n<< /Size ${String(objects.length + 1)} /Root 1 0 R >>\nstartxref\n${String(xref)}\n%%EOF\n`;
  return out;
}

async function pausedJobs(page: Page): Promise<number> {
  return page.evaluate(async () => {
    const q = (await (await fetch("/api/v1/queue")).json()) as { counts: Record<string, number> };
    return q.counts.paused ?? 0;
  });
}

async function seed(page: Page) {
  const invoice = pdfSource([
    "COMMERCIAL INVOICE",
    "Invoice No: SYN-INV-0042",
    "Invoice Date: 2026-11-02",
    "Currency: EUR",
    "Synthetic document for CargoMind tests",
  ]);
  const packing = pdfSource([
    "PACKING LIST",
    "Packing List No: SYN-PL-0042",
    "Gross Weight: 12480.5 kg",
    "Synthetic document for CargoMind tests",
  ]);
  const post = (body: object) =>
    page.evaluate(async (b) => {
      const r = await fetch("/api/v1/shipments", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(b),
      });
      return ((await r.json()) as { id: string }).id;
    }, body);
  const upload = (id: string, name: string, pdf: string) =>
    page.evaluate(
      async ({ id, name, pdf }) => {
        const form = new FormData();
        form.append("file", new Blob([pdf], { type: "application/pdf" }), name);
        await fetch(`/api/v1/shipments/${id}/documents`, { method: "POST", body: form });
      },
      { id, name, pdf },
    );
  await post({ name: "SYN-0040 Brass valves, Singapore", reference: "PO-SYN-0040" });
  await post({ name: "SYN-0041 Copper wire, Valencia" });
  const a = await post({ name: "SYN-0042 Ceramic tiles, Rotterdam", reference: "PO-SYN-0042" });
  // One document at a time, so the audit trail has the same order on every run. Real
  // processing: with no model configured, each job pauses with model_unconfigured.
  await upload(a, "syn-0042-invoice.pdf", invoice);
  await expect.poll(() => pausedJobs(page), { timeout: 30_000 }).toBe(1);
  await upload(a, "syn-0042-packing.pdf", packing);
  await expect.poll(() => pausedJobs(page), { timeout: 30_000 }).toBe(2);
  await post({ name: "SYN-0043 Garden hoses, Savannah", reference: "BK-SYN-0043" });
}

/** Home with the SYN-004x shipments, created by this test through the real API (the
 * backend was reset before the test, so nothing else is there). */
async function openSeeded(page: Page, path: string, theme: Theme) {
  await open(page, path, theme);
  await seed(page);
  await page.reload();
  await page.evaluate(() => document.fonts.ready);
}

// ---------------------------------------------------------------- empty database

for (const theme of ["light", "dark"] as const) {
  for (const vp of VIEWPORTS) {
    test(`home empty — ${theme} ${vp.name}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        deviceScaleFactor: vp.scale,
      });
      const page = await context.newPage();
      await open(page, "/", theme);
      await expect(
        page.getByRole("heading", { name: "Start with your first shipment." }),
      ).toBeVisible();
      await shootPage(page, `home-empty-${theme}-${vp.name}`, 3);
      await context.close();
    });
  }
}

// The Shipments list on the same empty database (the seeded backend always has data).
for (const theme of ["light", "dark"] as const) {
  for (const vp of VIEWPORTS.filter((v) => v.scale === 1)) {
    test(`shipments empty — ${theme} ${vp.name}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
      });
      const page = await context.newPage();
      await open(page, "/shipments", theme);
      await expect(page.getByText("No shipments yet")).toBeVisible();
      await expect(page).toHaveScreenshot(`shipments-empty-${theme}-${vp.name}.png`);
      await context.close();
    });
  }
}

// ---------------------------------------------------------------- loading and error

for (const theme of ["light", "dark"] as const) {
  test(`home loading (requests held) — ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    let release: () => void = () => undefined;
    const held = new Promise<void>((r) => {
      release = r;
    });
    await page.route("**/api/v1/**", async (route) => {
      await held;
      await route.continue();
    });
    await open(page, "/", theme);
    await expect(page.getByRole("status", { name: "Loading status" })).toBeVisible();
    await expect(page).toHaveScreenshot(`home-loading-${theme}-1440-1.png`);
    // Skeletons hold the final layout: nothing moves when the data arrives.
    await startCls(page);
    release();
    await expect(
      page.getByRole("heading", { name: "Start with your first shipment." }),
    ).toBeVisible();
    await page.waitForTimeout(300);
    expect((await readCls(page)).cls).toBe(0);
  });

  test(`home error (API refused) — ${theme}`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.route("**/api/v1/**", (route) => route.abort("connectionrefused"));
    await open(page, "/", theme);
    await expect(page.getByText("CargoMind could not reach its API")).toBeVisible({
      timeout: 15_000,
    });
    await expect(page).toHaveScreenshot(`home-error-${theme}-1440-1.png`);
  });
}

// ---------------------------------------------------------------- populated (seeded via the API)

for (const theme of ["light", "dark"] as const) {
  for (const vp of VIEWPORTS) {
    test(`home populated — ${theme} ${vp.name}`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        deviceScaleFactor: vp.scale,
      });
      const page = await context.newPage();
      await openSeeded(page, "/", theme);
      await expect(page.getByText("SYN-0042 Ceramic tiles, Rotterdam")).toBeVisible();
      await expect(page.getByText("Model not configured (2)")).toBeVisible();
      await shootPage(page, `home-${theme}-${vp.name}`);
      await context.close();
    });
  }
}

for (const theme of ["light", "dark"] as const) {
  test(`shell: unfinished route and inspector — ${theme}`, async ({ browser }) => {
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({
        viewport: { width: vp.width, height: vp.height },
        deviceScaleFactor: vp.scale,
      });
      const page = await context.newPage();
      // Every sidebar route has a screen now; an unknown address shows the same shell state.
      await open(page, "/no-such-page", theme);
      await expect(page.getByText("This page does not exist")).toBeVisible();
      await expect(page).toHaveScreenshot(`shell-route-${theme}-${vp.name}.png`, {
        scale: await scaleOf(page),
      });
      await context.close();
    }
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await openSeeded(page, "/", theme);
    await page.getByRole("button", { name: /SYN-0042 Ceramic tiles/ }).click();
    const inspector = page.getByRole("complementary", { name: "Shipment" });
    await expect(inspector.getByText("syn-0042-invoice.pdf")).toBeVisible();
    await page.waitForTimeout(500);
    await expect(page).toHaveScreenshot(`shell-inspector-${theme}-1440.png`, { mask: masks(page) });
    await page.close();
  });
}

// ---------------------------------------------------------------- motion on Home and the shell

test("toolbar material and compact title appear only after content scrolls", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openSeeded(page, "/", "light");
  const toolbar = page.locator("header").first();
  const material = () => toolbar.evaluate((el) => Number(getComputedStyle(el, "::before").opacity));
  const title = page.getByText("Home", { exact: true }).first();
  await expect(toolbar).not.toHaveAttribute("data-scrolled");
  expect(await material()).toBe(0);
  await scrollTo(page, 40);
  await expect(toolbar).toHaveAttribute("data-scrolled");
  expect(await material()).toBe(1);
  // The large hero title is still visible at 40px: the compact title is not shown yet.
  const compact = page.locator("[data-visible]").filter({ hasText: /^Home$/ });
  await expect(compact).toHaveCount(0);
  await scrollTo(page, 700);
  await expect(compact).toHaveCount(1);
  await scrollTo(page, 0);
  await expect(toolbar).not.toHaveAttribute("data-scrolled");
  await expect(title).toBeAttached();
});

test("inspector springs in with a View Transition, resizes, remembers width, closes", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const w = window as unknown as { __vt: number };
    w.__vt = 0;
    const original = document.startViewTransition.bind(document);
    document.startViewTransition = ((cb: () => void) => {
      w.__vt += 1;
      return original(cb);
    }) as typeof document.startViewTransition;
  });
  await openSeeded(page, "/", "light");
  const inspector = page.locator('aside[aria-label="Shipment"]');
  await expect(page.locator("aside").nth(1)).toBeHidden();
  await page.getByRole("button", { name: /SYN-0041 Copper wire/ }).click();
  await expect(inspector).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __vt: number }).__vt)).toBe(1);
  // The entering panel animates with the spring keyframes (transform only).
  const names = await page.evaluate(() =>
    document.getAnimations().map((a) => (a as CSSAnimation).animationName),
  );
  expect(names).toContain("vt-inspector-in");
  await page.waitForTimeout(400);
  const before = (await inspector.boundingBox())?.width ?? 0;
  const handle = page.getByRole("separator", { name: "Resize inspector" });
  const box = await handle.boundingBox();
  if (!box) throw new Error("no handle");
  await page.mouse.move(box.x + box.width / 2, box.y + 200);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 - 80, box.y + 200, { steps: 6 });
  await page.mouse.up();
  const after = (await inspector.boundingBox())?.width ?? 0;
  expect(after).toBeGreaterThan(before + 60);
  const stored = await page.evaluate(() => localStorage.getItem("cargomind.inspector.width"));
  expect(Number(stored)).toBeCloseTo(after, -1);
  await page.reload();
  await page.getByRole("button", { name: /SYN-0041 Copper wire/ }).click();
  await page.waitForTimeout(400);
  expect((await inspector.boundingBox())?.width ?? 0).toBeCloseTo(after, -1);
  await page.getByRole("button", { name: "Close inspector" }).click();
  await expect(inspector).toBeHidden();
});

test("scroll reveals run once, move only transform/opacity, and cause no layout shift", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openSeeded(page, "/", "light");
  await startCls(page);
  const hidden = page.locator('[data-reveal="hidden"]');
  const initiallyHidden = await hidden.count();
  expect(initiallyHidden).toBeGreaterThan(0);
  const end = await scroller(page).evaluate((el) => el.scrollHeight);
  for (let y = 0; y <= end; y += 300) await scrollTo(page, y);
  await expect(hidden).toHaveCount(0);
  const shown = await page.locator('[data-reveal="shown"]').count();
  await scrollTo(page, 0);
  await scrollTo(page, end);
  // Once only: nothing returns to hidden when scrolling back.
  await expect(hidden).toHaveCount(0);
  expect(await page.locator('[data-reveal="shown"]').count()).toBe(shown);
  expect((await readCls(page)).cls).toBe(0);
});

test("reduced motion: reveals, inspector and route changes are instant", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const w = window as unknown as { __vt: number };
    w.__vt = 0;
    const original = document.startViewTransition.bind(document);
    document.startViewTransition = ((cb: () => void) => {
      w.__vt += 1;
      return original(cb);
    }) as typeof document.startViewTransition;
  });
  await openSeeded(page, "/", "light");
  await expect(page.locator("[data-reveal]")).toHaveCount(0);
  await page.getByRole("button", { name: /SYN-0041 Copper wire/ }).click();
  await expect(page.locator('aside[aria-label="Shipment"]')).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __vt: number }).__vt)).toBe(0);
  // Route change: any View Transition React starts has no animation under reduced motion.
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Review queue" })
    .click();
  await expect(page.getByRole("heading", { name: "Review queue", level: 1 })).toBeVisible();
  const running = await page.evaluate(
    () => document.getAnimations().filter((a) => a.playState === "running").length,
  );
  expect(running).toBe(0);
});

test("scrolling Home stays smooth (frame timing)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openSeeded(page, "/", "light");
  const deltas = await scroller(page).evaluate(async (el) => {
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
    return times.slice(1).map((t, i) => t - (times[i] ?? t));
  });
  const sorted = [...deltas].sort((a, b) => a - b);
  const median = sorted[Math.floor(sorted.length / 2)] ?? 0;
  const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? 0;
  test.info().annotations.push({
    type: "home-scroll-frame-ms",
    description: `median ${median.toFixed(1)}, p95 ${p95.toFixed(1)}`,
  });
  expect(median).toBeLessThan(20);
  expect(p95).toBeLessThan(34);
});

test("imagery: labelled synthetic product shot, real page thumbnails, logo", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openSeeded(page, "/", "light");
  await startCls(page); // buffered: includes shifts since load
  // Product shot: real components with the labelled synthetic example; inert illustration.
  const shot = page.locator("figure").first();
  await expect(shot.getByText("Synthetic example.")).toBeVisible();
  await expect(shot.locator("[inert]")).toHaveCount(1);
  // Real thumbnails rendered by the backend (320px wide PNGs), in fixed frames.
  const row = page.getByRole("button", { name: /SYN-0042 Ceramic tiles/ });
  // Thumbnails load lazily: bring the row near the viewport first (as a reader scrolling).
  await row.scrollIntoViewIfNeeded();
  const thumb = row.locator("img");
  await expect(thumb).toHaveAttribute("src", /\/api\/v1\/documents\/\w+\/pages\/1\/thumbnail$/);
  await expect
    .poll(() => thumb.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBe(320);
  const frame = await thumb.evaluate((img) => {
    const r = img.parentElement?.getBoundingClientRect();
    return r ? [r.width, r.height] : [0, 0];
  });
  expect(frame[0]).toBe(32);
  expect(Math.round(frame[1] ?? 0)).toBe(41);
  // Rows without documents keep the same frame with a neutral icon.
  await expect(
    page.getByRole("button", { name: /SYN-0041 Copper wire/ }).getByRole("img", {
      name: "No documents yet",
    }),
  ).toBeVisible();
  // Queue strip: both paused documents, with thumbnails.
  const waiting = page.getByRole("heading", { name: "Waiting in the queue" });
  await waiting.scrollIntoViewIfNeeded();
  await expect(page.getByText("Paused · Model not configured")).toHaveCount(2);
  // Logo mark in the sidebar; favicon is the same mark.
  await expect(
    page.getByRole("complementary", { name: "Sidebar" }).locator("svg").first(),
  ).toBeVisible();
  const icon = await page.evaluate(() =>
    document.querySelector('link[rel="icon"]')?.getAttribute("href"),
  );
  expect(icon).toBe("/favicon.svg");
  await scrollTo(page, 0);
  await page.waitForTimeout(800);
  expect((await readCls(page)).cls).toBe(0);
});
