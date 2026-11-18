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

const rootScale = (page: import("@playwright/test").Page) =>
  page.evaluate(() => {
    const t = getComputedStyle(document.getElementById("root") as HTMLElement).transform;
    return t === "none" ? 1 : new DOMMatrix(t).a;
  });

test("app content recedes behind an open modal and restores on close", async ({ page }) => {
  await openGallery(page, "light");
  expect(await rootScale(page)).toBe(1);
  await page.getByRole("button", { name: "Open drawer" }).click();
  await page.waitForTimeout(450);
  expect(await rootScale(page)).toBeCloseTo(0.98, 3);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(450);
  expect(await rootScale(page)).toBe(1);
  await page.getByRole("button", { name: "Open command palette" }).click();
  await page.waitForTimeout(400);
  expect(await rootScale(page)).toBeCloseTo(0.98, 3);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(400);
  expect(await rootScale(page)).toBe(1);
});

test("reduced motion: no background scale behind a modal", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openGallery(page, "light");
  await page.getByRole("button", { name: "Open dialog" }).click();
  await page.waitForTimeout(100);
  expect(await page.evaluate(() => document.documentElement.dataset.modal)).toBe("open");
  expect(await rootScale(page)).toBe(1);
});

test("materials: backdrop filter active; reduced-transparency fallback rule present", async ({
  page,
}) => {
  await openGallery(page, "light");
  const read = () =>
    page.evaluate(() => {
      const s = getComputedStyle(document.documentElement);
      return { filter: s.getPropertyValue("--material-filter").trim() };
    });
  const normal = await read();
  expect(normal.filter).not.toBe("none");
  // Chromium has no emulation for prefers-reduced-transparency; check the rule is present.
  const hasRule = await page.evaluate(() =>
    [...document.styleSheets].some((sheet) => {
      try {
        return [...sheet.cssRules].some(
          (r) =>
            r instanceof CSSMediaRule && r.conditionText.includes("prefers-reduced-transparency"),
        );
      } catch {
        return false;
      }
    }),
  );
  expect(hasRule).toBe(true);
});

test("scrolling the gallery stays smooth (frame timing)", async ({ page }) => {
  await openGallery(page, "light");
  const deltas = await page.evaluate(async () => {
    const times: number[] = [];
    const max = document.documentElement.scrollHeight - window.innerHeight;
    await new Promise<void>((resolve) => {
      const tick = (t: number) => {
        times.push(t);
        window.scrollTo(0, Math.min(max, times.length * 40));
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
    type: "scroll-frame-ms",
    description: `median ${median.toFixed(1)}, p95 ${p95.toFixed(1)}, max ${String(sorted.at(-1))}`,
  });
  expect(median).toBeLessThan(20);
  expect(p95).toBeLessThan(34);
});
