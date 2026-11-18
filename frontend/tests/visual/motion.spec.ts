import { expect, test } from "@playwright/test";
import { openGallery, readCls, startCls } from "./helpers";

test.use({ viewport: { width: 1440, height: 900 } });

test("no layout shift on load (gallery and app shell)", async ({ page }) => {
  await openGallery(page, "light");
  await startCls(page);
  await page.waitForTimeout(500);
  expect((await readCls(page)).cls).toBe(0);
  await page.goto("/shipments");
  await page.waitForSelector("main");
  await startCls(page);
  await page.waitForTimeout(500);
  expect((await readCls(page)).cls).toBe(0);
});

test("no layout shift during transitions and state changes", async ({ page }) => {
  await openGallery(page, "light");
  await startCls(page);
  // Overlays: dialog, drawer, toast, command palette (open and close).
  await page.getByRole("button", { name: "Open dialog" }).click();
  await page.waitForTimeout(450);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Open drawer" }).click();
  await page.waitForTimeout(500);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Show toast" }).click();
  await page.waitForTimeout(500);
  await page.getByRole("button", { name: "Open command palette" }).click();
  await page.waitForTimeout(300);
  await page.keyboard.press("Escape");
  // Shell: collapse sidebar and evidence panel; theme switch.
  const shell = page.locator("#shell");
  await shell.scrollIntoViewIfNeeded();
  await shell.getByRole("button", { name: "Collapse sidebar" }).click();
  await page.waitForTimeout(400);
  await shell.getByRole("button", { name: "Hide evidence panel" }).click();
  await page.waitForTimeout(400);
  await page.getByRole("switch", { name: "Dark theme" }).click();
  await page.waitForTimeout(400);
  // Any shift here would be one without recent input (CLS); input-driven layout is excluded.
  const { cls } = await readCls(page);
  expect(cls).toBe(0);
});

test("reduced motion: durations are zero and View Transitions are skipped", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(() => {
    const w = window as unknown as { __vt: number };
    w.__vt = 0;
    const original = document.startViewTransition.bind(document);
    document.startViewTransition = ((cb: () => void) => {
      w.__vt += 1;
      return original(cb);
    }) as typeof document.startViewTransition;
  });
  await openGallery(page, "light");
  const durations = await page.evaluate(() =>
    ["fast", "base", "panel", "emphasized"].map((d) =>
      getComputedStyle(document.documentElement).getPropertyValue(`--duration-${d}`).trim(),
    ),
  );
  expect(durations).toEqual(["0ms", "0ms", "0ms", "0ms"]);
  await page.getByRole("switch", { name: "Dark theme" }).click();
  const shell = page.locator("#shell");
  await shell.scrollIntoViewIfNeeded();
  await shell.getByRole("button", { name: "Collapse sidebar" }).click();
  expect(await page.evaluate(() => (window as unknown as { __vt: number }).__vt)).toBe(0);
  await page.getByRole("button", { name: "Open drawer" }).click();
  const transition = await page
    .locator('[role="dialog"][aria-modal="true"]')
    .evaluate((el) => getComputedStyle(el).transitionDuration);
  expect(transition.split(",").every((d) => Number.parseFloat(d) === 0)).toBe(true);
});

test("with motion allowed, theme and collapse use View Transitions", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { __vt: number };
    w.__vt = 0;
    const original = document.startViewTransition.bind(document);
    document.startViewTransition = ((cb: () => void) => {
      w.__vt += 1;
      return original(cb);
    }) as typeof document.startViewTransition;
  });
  await openGallery(page, "light");
  await page.getByRole("switch", { name: "Dark theme" }).click();
  await page.waitForTimeout(400);
  expect(await page.evaluate(() => (window as unknown as { __vt: number }).__vt)).toBeGreaterThan(
    0,
  );
});

test("drawer transition reverses mid-way without jumping", async ({ page }) => {
  await openGallery(page, "light");
  await page.getByRole("button", { name: "Open drawer" }).click();
  const drawer = page.locator('[role="dialog"][aria-modal="true"]');
  await page.waitForTimeout(140); // mid-way through the 400ms entrance
  const left = () => drawer.evaluate((el) => el.getBoundingClientRect().left);
  const midway = await left();
  await page.keyboard.press("Escape"); // reverse mid-way
  const samples: number[] = [];
  for (let i = 0; i < 6; i++) {
    samples.push(await left());
    await page.waitForTimeout(30);
  }
  const viewport = page.viewportSize()?.width ?? 1440;
  // Not snapped to the fully open position, and moving back out (monotonic, no jump).
  expect(midway).toBeGreaterThan(viewport - 26 * 16 - 8 + 10);
  expect(Math.abs((samples[0] ?? 0) - midway)).toBeLessThan(80);
  for (let i = 1; i < samples.length; i++)
    expect(samples[i] ?? 0).toBeGreaterThanOrEqual((samples[i - 1] ?? 0) - 1);
});

test("frame pacing during a drawer transition (informational)", async ({ page }) => {
  await openGallery(page, "light");
  const deltas = await page.evaluate(async () => {
    const times: number[] = [];
    const button = [...document.querySelectorAll("button")].find(
      (b) => b.textContent === "Open drawer",
    );
    button?.click();
    await new Promise<void>((resolve) => {
      const tick = (t: number) => {
        times.push(t);
        if (times.length < 30) requestAnimationFrame(tick);
        else resolve();
      };
      requestAnimationFrame(tick);
    });
    return times.slice(1).map((t, i) => t - (times[i] ?? t));
  });
  const sorted = [...deltas].sort((a, b) => a - b);
  test.info().annotations.push({
    type: "frame-ms",
    description: `median ${String(sorted[Math.floor(sorted.length / 2)])}, max ${String(sorted.at(-1))}`,
  });
  expect(sorted[Math.floor(sorted.length / 2)]).toBeLessThan(20);
});
