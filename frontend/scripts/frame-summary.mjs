// Frame-timing summary from one Playwright run (docs/performance.md, `make perf-frames`).
//
// Reads the run's results.json and keeps the frame-timing annotations that the motion checks
// record (tests/visual/motion.spec.ts): measured values only, nothing computed beyond parsing.
// Usage: node scripts/frame-summary.mjs <results.json> <out.json>
import { readFileSync, writeFileSync } from "node:fs";
import { execSync } from "node:child_process";
import os from "node:os";

const [input, output] = process.argv.slice(2);
if (!input || !output) {
  console.error("usage: node scripts/frame-summary.mjs <results.json> <out.json>");
  process.exit(2);
}
const results = JSON.parse(readFileSync(input, "utf8"));
const TYPES = new Set(["frame-ms", "scroll-frame-ms", "drawer-reverse"]);
const rows = new Map();
const walk = (suite) => {
  for (const child of suite.suites ?? []) walk(child);
  for (const spec of suite.specs ?? []) {
    for (const test of spec.tests) {
      for (const result of test.results) {
        for (const a of [...(test.annotations ?? []), ...(result.annotations ?? [])]) {
          if (!TYPES.has(a.type)) continue;
          const key = `${test.projectName}|${spec.title}|${a.type}`;
          const numbers = Object.fromEntries(
            [...a.description.matchAll(/(median|p95|max|idle|midway at|x) ([\d.]+)/g)].map(
              ([, k, v]) => [k.replace(" ", "_"), Math.round(Number(v) * 10) / 10],
            ),
          );
          rows.set(key, {
            browser: test.projectName,
            test: spec.title,
            measure: a.type,
            status: result.status,
            ...numbers,
          });
        }
      }
    }
  }
};
for (const suite of results.suites) walk(suite);
const version = execSync("npx playwright --version", { encoding: "utf8" }).trim();
const summary = {
  source: "Playwright motion checks (frontend/tests/visual/motion.spec.ts), headless",
  run_started: results.stats.startTime,
  playwright: version,
  machine: `${os.type()} ${os.release()} ${os.arch()}, ${Math.round(os.totalmem() / 2 ** 30)} GB`,
  units:
    "frame-ms, scroll-frame-ms: milliseconds between animation frames (median, p95, max); " +
    "idle: the browser's own frame interval on an idle page. drawer-reverse: midway_at is " +
    "ms from the click to the reversal frame, x the drawer's left edge in px.",
  tests_passed: results.stats.expected,
  tests_failed: results.stats.unexpected,
  measurements: [...rows.values()],
};
writeFileSync(output, `${JSON.stringify(summary, null, 2)}\n`);
console.log(`wrote ${output} (${summary.measurements.length} measurements)`);
