import { defineConfig, devices } from "@playwright/test";

// Chromium only (Phase 5a approval). The /design gallery is dev-only, so the visual tests
// run against the Vite dev server.
export default defineConfig({
  testDir: "./tests/visual",
  snapshotPathTemplate: "visual-baseline/{arg}{ext}",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.0002, animations: "disabled" } },
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:5199" },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
  webServer: {
    command: "npx vite --port 5199 --strictPort",
    url: "http://127.0.0.1:5199/design",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
