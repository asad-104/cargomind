import { defineConfig, devices } from "@playwright/test";

// Node globals without @types/node (not a dependency): only the env lookup is needed.
declare const process: { env: Record<string, string | undefined> };

/**
 * Chromium only (Phase 5a approval). Tests run against the Vite dev server.
 *
 * Home and shell tests (tests/visual/home.spec.ts) also need the real backend. Playwright
 * starts one in a fresh temporary directory with its own SQLite database, so each run
 * starts from an empty database. It runs with no model API key at all (the variables are
 * removed and no .env is in that directory), so it can never call a model API: uploaded
 * documents pause with `model_unconfigured`. CI's motion job sets CARGOMIND_E2E_BACKEND=0
 * and runs the gallery-only checks.
 */
const E2E_API_PORT = "8799";
const withBackend = process.env.CARGOMIND_E2E_BACKEND !== "0";

const backend = {
  command: [
    "BACKEND=$(cd ../backend && pwd)",
    "D=$(mktemp -d -t cargomind-e2e)",
    'cd "$D"',
    [
      "exec env -u GEMINI_API_KEY -u MISTRAL_API_KEY",
      'DATABASE_URL="sqlite:///$D/e2e.db" DATA_DIR="$D/data"',
      `API_PORT=${E2E_API_PORT} LOG_LEVEL=WARNING PYTHONPATH="$BACKEND/src"`,
      'uv run --project "$BACKEND" --frozen sh -c',
      '"alembic -c $BACKEND/alembic.ini upgrade head && exec python -m cargomind"',
    ].join(" "),
  ].join(" && "),
  url: `http://127.0.0.1:${E2E_API_PORT}/api/v1/health`,
  reuseExistingServer: false,
  timeout: 120_000,
};

export default defineConfig({
  testDir: "./tests/visual",
  snapshotPathTemplate: "visual-baseline/{arg}{ext}",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.0002, animations: "disabled" } },
  use: { ...devices["Desktop Chrome"], baseURL: "http://127.0.0.1:5199" },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
  ...(withBackend ? {} : { testIgnore: ["**/home.spec.ts"] }),
  webServer: [
    {
      command: "npx vite --port 5199 --strictPort",
      url: "http://127.0.0.1:5199/design",
      reuseExistingServer: false,
      timeout: 60_000,
      env: { CARGOMIND_API_URL: `http://127.0.0.1:${E2E_API_PORT}` },
    },
    ...(withBackend ? [backend] : []),
  ],
});
