import type { Page } from "@playwright/test";

export const SECTIONS = [
  "colors",
  "type",
  "space",
  "motion",
  "tuner",
  "buttons",
  "inputs",
  "status",
  "cards",
  "navigation",
  "table",
  "queue",
  "overlays",
  "feedback",
  "shell",
  "inspection",
] as const;

export async function openGallery(page: Page, theme: "light" | "dark"): Promise<void> {
  await page.addInitScript((t) => {
    window.localStorage.setItem("cargomind.theme", t);
  }, theme);
  await page.goto("/design");
  await page.waitForSelector("[data-section]");
  await page.evaluate(() => document.fonts.ready);
}

/** Sum of layout-shift scores not caused by recent input (the CLS definition). */
export async function startCls(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as { __cls: number; __shifts: number };
    w.__cls = 0;
    w.__shifts = 0;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as unknown as {
        value: number;
        hadRecentInput: boolean;
      }[]) {
        if (!entry.hadRecentInput) {
          w.__cls += entry.value;
          w.__shifts += 1;
        }
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
}

export async function readCls(page: Page): Promise<{ cls: number; shifts: number }> {
  return page.evaluate(() => {
    const w = window as unknown as { __cls: number; __shifts: number };
    return { cls: w.__cls, shifts: w.__shifts };
  });
}
