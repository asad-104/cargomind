import { expect, test } from "@playwright/test";
import { openGallery, SECTIONS } from "./helpers";

const VIEWPORTS = [
  { width: 1440, height: 900 },
  { width: 1280, height: 800 },
] as const;

for (const vp of VIEWPORTS) {
  for (const theme of ["light", "dark"] as const) {
    test.describe(`${theme} ${String(vp.width)}x${String(vp.height)}`, () => {
      test.use({ viewport: vp });
      for (const id of SECTIONS) {
        test(`section ${id}`, async ({ page }) => {
          await openGallery(page, theme);
          const section = page.locator(`#${id}`);
          await section.scrollIntoViewIfNeeded();
          await expect(section).toHaveScreenshot(`${theme}-${String(vp.width)}-${id}.png`);
        });
      }
    });
  }
}

test.describe("reduced motion", () => {
  test.use({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  for (const id of ["motion", "overlays"] as const) {
    test(`section ${id}`, async ({ page }) => {
      await openGallery(page, "light");
      const section = page.locator(`#${id}`);
      await section.scrollIntoViewIfNeeded();
      await expect(section).toHaveScreenshot(`reduced-1440-${id}.png`);
    });
  }
});
