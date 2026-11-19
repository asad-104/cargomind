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
          const e = entry as unknown as {
            sources?: {
              node?: Node;
              previousRect: DOMRectReadOnly;
              currentRect: DOMRectReadOnly;
            }[];
          };
          const ww = window as unknown as { __sources?: string[] };
          ww.__sources = ww.__sources ?? [];
          for (const src of e.sources ?? []) {
            const el = src.node instanceof Element ? src.node : src.node?.parentElement;
            ww.__sources.push(
              `${el?.tagName ?? "?"}.${el?.className ?? ""} "${(el?.textContent ?? "").slice(0, 40)}" ${JSON.stringify(src.previousRect)} -> ${JSON.stringify(src.currentRect)}`,
            );
          }
        }
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
}

export async function readCls(
  page: Page,
): Promise<{ cls: number; shifts: number; sources: string[] }> {
  return page.evaluate(() => {
    const w = window as unknown as { __cls: number; __shifts: number; __sources?: string[] };
    return { cls: w.__cls, shifts: w.__shifts, sources: w.__sources ?? [] };
  });
}
