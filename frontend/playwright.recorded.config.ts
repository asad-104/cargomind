import { defineConfig, devices } from "@playwright/test";

/**
 * The recorded no-key demo (AC-48 to AC-50, ADR 0042), tested as built: `make demo-test`
 * builds frontend/dist-recorded and serves it with `vite preview` under the GitHub Pages
 * base path. No backend runs, and the tests fail on any request to /api or another host.
 */
const RUN_STAMP = new Date().toISOString().replace(/[:.]/g, "-");

export default defineConfig({
  testDir: "./tests/recorded",
  snapshotPathTemplate: "visual-baseline/recorded/{arg}{ext}",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["json", { outputFile: `playwright-results/recorded-${RUN_STAMP}.json` }]],
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.0002, animations: "disabled" } },
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:4173/cargomind/" },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
  webServer: {
    command: "npx vite preview --mode recorded",
    url: "http://127.0.0.1:4173/cargomind/",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
