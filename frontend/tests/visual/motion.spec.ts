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
  // Shell: hide and show the sidebar; theme switch.
  const shell = page.locator("#shell");
  await shell.scrollIntoViewIfNeeded();
  await shell.getByRole("button", { name: "Hide sidebar" }).click();
  await page.waitForTimeout(400);
  await shell.getByRole("button", { name: "Show sidebar" }).click();
  await page.waitForTimeout(400);
  await page.getByRole("switch", { name: "Dark theme" }).click();
  await page.waitForTimeout(400);
  // Any shift here would be one without recent input (CLS); input-driven layout is excluded.
  const { cls } = await readCls(page);
  expect(cls).toBe(0);
});

// AC-57: computed styles under prefers-reduced-motion.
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
  await shell.getByRole("button", { name: "Hide sidebar" }).click();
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
  // Reverse on the first frame where the drawer is visibly between closed and open: a
  // state, not a time. A fixed 140 ms wait flaked: the spring reaches the open position in
  // about 200 ms in Chromium (so a delayed read found it settled at 1014 px), and WebKit's
  // first frame after the click can arrive 240 ms later (so it had not moved yet).
  const viewportWidth = page.viewportSize()?.width ?? 1440;
  const { midway, samples } = await page.evaluate(async (width) => {
    const closedX = width + 8;
    const openX = width - 26 * 16 - 8;
    const frame = () => new Promise<number>((resolve) => requestAnimationFrame(resolve));
    const button = [...document.querySelectorAll("button")].find(
      (b) => b.textContent === "Open drawer",
    );
    button?.click();
    const opened = performance.now();
    let mid: { x: number; t: number; elapsed: number } | null = null;
    let el: Element | null = null;
    while (mid === null && performance.now() - opened < 3000) {
      await frame();
      el = document.querySelector('[role="dialog"][aria-modal="true"]');
      const x = el?.getBoundingClientRect().left ?? closedX;
      // 12 px short of open: WebKit's first frame can arrive late, with most of the travel done.
      if (x < closedX - 40 && x > openX + 12)
        mid = { x, t: performance.now(), elapsed: performance.now() - opened };
    }
    if (mid === null || el === null) return { midway: null, samples: [] };
    const dialog = el;
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    const out: { x: number; t: number }[] = [];
    const mounted = () => dialog.isConnected; // the exit ends by unmounting the dialog
    for (let i = 0; i < 8; i++) {
      await frame();
      if (!mounted()) break;
      out.push({ x: dialog.getBoundingClientRect().left, t: performance.now() });
    }
    return { midway: mid, samples: out };
  }, viewportWidth);
  if (midway === null) throw new Error("the drawer never passed mid-way (snapped open?)");
  const viewport = viewportWidth;
  test.info().annotations.push({
    type: "drawer-reverse",
    description: `midway at ${midway.elapsed.toFixed(0)} ms, x ${midway.x.toFixed(1)}`,
  });
  // Mid-way, not yet at the fully open position (viewport − 26rem − 8px).
  expect(midway.x).toBeGreaterThan(viewport - 26 * 16 - 8 + 10);
  expect(samples.length).toBeGreaterThan(2);
  // No jump: never faster than the transition can move. The 416 px drawer averages about
  // 1 px/ms; its curve peaks at a few times that, and positions update once per frame, so
  // a reading just after a frame boundary has measured up to 4.4 px/ms. A snap moves the
  // ~250 px still on screen within one frame: about 15 px/ms.
  const first = samples[0] ?? midway;
  const speed = Math.abs(first.x - midway.x) / Math.max(first.t - midway.t, 1);
  expect(speed).toBeLessThan(8);
  // Moving back out: monotonic, never back towards open.
  for (let i = 1; i < samples.length; i++)
    expect(samples[i]?.x ?? 0).toBeGreaterThanOrEqual((samples[i - 1]?.x ?? 0) - 1);
  expect(samples.at(-1)?.x ?? 0).toBeGreaterThan(midway.x);
});

/** The browser's own frame interval on an idle page (ms). Headless Chromium paints at 60 Hz
 * (16.7 ms); headless WebKit at 30 Hz (33 ms) even on an empty page. Frame timing is judged
 * against this, so a 30 Hz test browser is not mistaken for dropped frames. */
async function idleFrameMs(page: import("@playwright/test").Page): Promise<number> {
  return page.evaluate(
    () =>
      new Promise<number>((resolve) => {
        const t: number[] = [];
        const tick = (n: number) => {
          t.push(n);
          if (t.length < 40) requestAnimationFrame(tick);
          else {
            const d = t
              .slice(1)
              .map((v, i) => v - (t[i] ?? v))
              .sort((a, b) => a - b);
            resolve(d[Math.floor(d.length / 2)] ?? 16.7);
          }
        };
        requestAnimationFrame(tick);
      }),
  );
}

test("frame pacing during a drawer transition (informational)", async ({ page }) => {
  await openGallery(page, "light");
  const idle = await idleFrameMs(page);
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
    description: `median ${String(sorted[Math.floor(sorted.length / 2)])}, max ${String(sorted.at(-1))}, idle ${idle.toFixed(1)}`,
  });
  // No slower than the browser's idle frame (60 Hz: < 20 ms; 30 Hz WebKit: < 40 ms).
  expect(sorted[Math.floor(sorted.length / 2)]).toBeLessThan(idle * 1.2);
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

// AC-57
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
  const idle = await idleFrameMs(page);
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
    description: `median ${median.toFixed(1)}, p95 ${p95.toFixed(1)}, max ${String(sorted.at(-1))}, idle ${idle.toFixed(1)}`,
  });
  // Relative to the idle frame: at 60 Hz the same limits as before (20 ms, 34 ms).
  expect(median).toBeLessThan(idle * 1.2);
  expect(p95).toBeLessThan(idle * 2.05);
});

// ---------------------------------------------------------------- app shell (no API needed)

const pillY = (page: import("@playwright/test").Page) =>
  page.evaluate(() => {
    const pill = document.querySelector<HTMLElement>('nav[aria-label="Main"] > span');
    return pill ? new DOMMatrix(getComputedStyle(pill).transform).f : Number.NaN;
  });

async function samplePill(page: import("@playwright/test").Page, frames: number) {
  return page.evaluate(async (n) => {
    const pill = document.querySelector<HTMLElement>('nav[aria-label="Main"] > span');
    const ys: number[] = [];
    await new Promise<void>((resolve) => {
      const tick = () => {
        if (pill) ys.push(new DOMMatrix(getComputedStyle(pill).transform).f);
        if (ys.length < n) requestAnimationFrame(tick);
        else resolve();
      };
      requestAnimationFrame(tick);
    });
    return ys;
  }, frames);
}

test("sidebar selection pill glides between items and retargets mid-glide", async ({ page }) => {
  await page.goto("/shipments");
  await expect(page.getByRole("heading", { name: "Shipments", level: 1 })).toBeVisible();
  await page.waitForTimeout(400);
  const nav = page.getByRole("navigation", { name: "Main" });
  const start = await pillY(page);
  await nav.getByRole("link", { name: "Review queue" }).click();
  const glide = await samplePill(page, 8);
  const end = await nav
    .getByRole("link", { name: "Review queue" })
    .evaluate((el) => (el as HTMLElement).offsetTop);
  // Intermediate positions: it moves, it does not jump.
  expect(glide.some((y) => y > start + 2 && y < end - 2)).toBe(true);
  // Retarget mid-glide: click Documents while moving; the path stays continuous.
  await nav.getByRole("link", { name: "Shipments" }).click();
  await page.waitForTimeout(60);
  await nav.getByRole("link", { name: "Documents" }).click();
  const path = await samplePill(page, 24);
  for (let i = 1; i < path.length; i++) {
    expect(Math.abs((path[i] ?? 0) - (path[i - 1] ?? 0))).toBeLessThan(40);
  }
  await page.waitForTimeout(400);
  const target = await nav
    .getByRole("link", { name: "Documents" })
    .evaluate((el) => (el as HTMLElement).offsetTop);
  expect(await pillY(page)).toBeCloseTo(target, 0);
});

test("route change: content crossfades and settles upward in a View Transition", async ({
  page,
}) => {
  await page.goto("/shipments");
  await expect(page.getByRole("heading", { name: "Shipments", level: 1 })).toBeVisible();
  await page.evaluate(() => {
    const w = window as unknown as { __names: string[] };
    w.__names = [];
    const record = () => {
      for (const a of document.getAnimations()) {
        const name = (a as Partial<CSSAnimation>).animationName;
        if (name) w.__names.push(name);
      }
      requestAnimationFrame(record);
    };
    requestAnimationFrame(record);
  });
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Usage" }).click();
  await expect(page.getByRole("heading", { name: "Usage", level: 1 })).toBeVisible();
  await page.waitForTimeout(400);
  const names = await page.evaluate(() => (window as unknown as { __names: string[] }).__names);
  expect(names).toContain("vt-route-in");
  expect(names).toContain("vt-fade-out");
  // The sidebar is not snapshotted into a crossfade: the window root does not animate.
  expect(names.filter((n) => n.startsWith("-ua-view-transition-fade"))).toHaveLength(0);
});

test("app shell: no layout shift on load or navigation", async ({ page }) => {
  await page.goto("/settings");
  await startCls(page);
  await page.waitForTimeout(300);
  await page
    .getByRole("navigation", { name: "Main" })
    .getByRole("link", { name: "Documents" })
    .click();
  await page.waitForTimeout(500);
  expect((await readCls(page)).cls).toBe(0);
});

test("separators are true hairlines: 0.5px at 2x, 1px at 1x", async ({ browser }) => {
  for (const [scale, expected] of [
    [2, "-0.5px"],
    [1, "-1px"],
  ] as const) {
    const context = await browser.newContext({
      deviceScaleFactor: scale,
      viewport: { width: 1440, height: 900 },
    });
    const page = await context.newPage();
    await page.goto("/settings");
    const shadow = await page
      .getByRole("complementary", { name: "Sidebar" })
      .evaluate((el) => getComputedStyle(el).boxShadow);
    expect(shadow).toContain(`${expected} 0px 0px 0px inset`);
    await context.close();
  }
});
