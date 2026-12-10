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
/** Second backend for the Shipments screens: a scratch database seeded by
 * backend/scripts/seed_synthetic_examples.py from real recorded dev-run results (DEV bundles
 * only, labelled "Synthetic example"). If the recorded run is not on this machine, it starts
 * empty and the populated tests skip with that reason. No model key either. */
const SEEDED_API_PORT = "8798";
const SEEDED_WEB_PORT = "5198";
const withBackend = process.env.CARGOMIND_E2E_BACKEND !== "0";
/** Test-only reset helper (backend/scripts/e2e_reset_server.py), loopback only. */
const RESET_PORT = "8797";

/**
 * Self-contained tests. Both backends live in fixed folders of this run
 * ($TMPDIR/cargomind-pw-<run>/empty and /seeded). Right after each is migrated or seeded, and
 * before it serves anything, the folder is copied to `<folder>.pristine`. Every test that uses
 * a backend first asks the reset helper to restore both from those copies (tests/visual/
 * reset.ts), so no test depends on another test's writes or on the order tests run in.
 */
const BASE = '"${TMPDIR:-/tmp}/cargomind-pw-$CARGOMIND_PW_RUN"';

const backend = {
  command: [
    "BACKEND=$(cd ../backend && pwd)",
    `D=${BASE}/empty`,
    'mkdir -p "$D/data"',
    'cd "$D"',
    [
      "exec env -u GEMINI_API_KEY -u MISTRAL_API_KEY",
      'DATABASE_URL="sqlite:///$D/e2e.db" DATA_DIR="$D/data"',
      // As for the seeded backend: one automated client loads pages far faster than a person,
      // and the API's per-client limit (AC-66, default 300/min) would refuse page thumbnails
      // (images are not retried on 429). Raised for this test backend only.
      `API_PORT=${E2E_API_PORT} API_RATE_LIMIT_PER_MIN=100000 LOG_LEVEL=WARNING PYTHONPATH="$BACKEND/src"`,
      'uv run --project "$BACKEND" --frozen sh -c',
      '"alembic -c $BACKEND/alembic.ini upgrade head && cp -R $D $D.pristine && exec python -m cargomind"',
    ].join(" "),
  ].join(" && "),
  url: `http://127.0.0.1:${E2E_API_PORT}/api/v1/health`,
  reuseExistingServer: false,
  timeout: 120_000,
};

const seeded = {
  command: [
    "BACKEND=$(cd ../backend && pwd)",
    "REPO=$(cd .. && pwd)",
    `D=${BASE}`,
    'mkdir -p "$D"',
    'cd "$D"',
    [
      "exec env -u GEMINI_API_KEY -u MISTRAL_API_KEY",
      'DATABASE_URL="sqlite:///$D/s/cargomind.db" DATA_DIR="$D/s/data"',
      // One automated client does minutes of clicking in seconds: the API's own per-client
      // limit (AC-66, default 300/min) is raised for this test backend only.
      `API_PORT=${SEEDED_API_PORT} API_RATE_LIMIT_PER_MIN=100000 LOG_LEVEL=WARNING PYTHONPATH="$BACKEND/src"`,
      'uv run --project "$BACKEND" --frozen sh -c',
      '"(python $REPO/backend/scripts/seed_synthetic_examples.py --review-fixtures --out $D/s',
      "|| (mkdir -p $D/s/data && alembic -c $BACKEND/alembic.ini upgrade head))",
      '&& cp -R $D/s $D/s.pristine && exec python -m cargomind"',
    ].join(" "),
  ].join(" && "),
  url: `http://127.0.0.1:${SEEDED_API_PORT}/api/v1/health`,
  reuseExistingServer: false,
  timeout: 180_000,
};

/** Specs that need a backend; CI's motion job (CARGOMIND_E2E_BACKEND=0) skips them. */
const BACKEND_SPECS = [
  "**/a11y.spec.ts",
  "**/home.spec.ts",
  "**/shipments.spec.ts",
  "**/triage.spec.ts",
  "**/worklists.spec.ts",
];

/**
 * Every run keeps its own folder (gitignored playwright-results/run-<UTC stamp>/): the JSON
 * results, and for each failed test its trace, screenshot and screenshot diffs. Nothing from
 * an earlier run is overwritten. Workers load this file again, so the stamp is fixed once in
 * the main process and passed to them through the environment.
 */
process.env.CARGOMIND_PW_RUN ??= new Date().toISOString().replace(/[:.]/g, "-");
const RUN_DIR = `playwright-results/run-${process.env.CARGOMIND_PW_RUN}`;

export default defineConfig({
  testDir: "./tests/visual",
  snapshotPathTemplate: "visual-baseline/{arg}{ext}",
  fullyParallel: false,
  workers: 1,
  outputDir: `${RUN_DIR}/artifacts`,
  reporter: [["list"], ["json", { outputFile: `${RUN_DIR}/results.json` }]],
  expect: {
    toHaveScreenshot: {
      maxDiffPixelRatio: 0.0002,
      animations: "disabled",
      stylePath: "./tests/visual/screenshot.css",
    },
  },
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:5199",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    // The keyboard flow is its own project only so it can be run alone; like every backend
    // test it starts from the reset state (tests/visual/reset.ts).
    {
      name: "chromium",
      use: { browserName: "chromium" },
      testIgnore: [
        "**/keyboard-flow.spec.ts",
        "**/webkit.spec.ts",
        ...(withBackend ? [] : BACKEND_SPECS),
      ],
    },
    // Safari's engine (Phase 5c-2): the motion checks and the key screens. Its screenshots
    // are separate baselines (font rendering and materials differ from Chromium's).
    {
      name: "webkit",
      use: { ...devices["Desktop Safari"], baseURL: "http://127.0.0.1:5199" },
      testMatch: ["**/motion.spec.ts", ...(withBackend ? ["**/webkit.spec.ts"] : [])],
      snapshotPathTemplate: "visual-baseline/webkit/{arg}{ext}",
    },
    ...(withBackend
      ? [
          {
            name: "keyboard-flow",
            use: { browserName: "chromium" as const },
            testMatch: "**/keyboard-flow.spec.ts",
          },
        ]
      : []),
  ],
  webServer: [
    {
      command: "npx vite --port 5199 --strictPort",
      url: "http://127.0.0.1:5199/design",
      reuseExistingServer: false,
      timeout: 60_000,
      env: { CARGOMIND_API_URL: `http://127.0.0.1:${E2E_API_PORT}` },
    },
    ...(withBackend
      ? [
          backend,
          seeded,
          {
            command: [
              "BACKEND=$(cd ../backend && pwd)",
              [
                'uv run --project "$BACKEND" --frozen python',
                `"$BACKEND/scripts/e2e_reset_server.py" --port ${RESET_PORT}`,
                `--target ${BASE}/s --target ${BASE}/empty`,
              ].join(" "),
            ].join(" && "),
            url: `http://127.0.0.1:${RESET_PORT}/health`,
            reuseExistingServer: false,
            timeout: 60_000,
          },
          {
            command: `npx vite --port ${SEEDED_WEB_PORT} --strictPort`,
            url: `http://127.0.0.1:${SEEDED_WEB_PORT}/shipments`,
            reuseExistingServer: false,
            timeout: 60_000,
            env: { CARGOMIND_API_URL: `http://127.0.0.1:${SEEDED_API_PORT}` },
          },
        ]
      : []),
  ],
});
