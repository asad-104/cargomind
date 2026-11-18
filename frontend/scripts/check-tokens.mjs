// Fails on raw colours, px/rem lengths and durations outside src/tokens/tokens.css.
// Usage: node scripts/check-tokens.mjs
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { findViolations } from "../src/tokens/check.ts";

const root = join(import.meta.dirname, "..", "src");
const skip = new Set(["tokens"]); // the token source, its typed mirror and its tooling
const files = [];
(function walk(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (!skip.has(name)) walk(path);
    } else if (/\.(css|tsx?)$/.test(name) && !/\.test\.tsx?$/.test(name)) {
      files.push(path);
    }
  }
})(root);

let count = 0;
for (const file of files) {
  for (const v of findViolations(readFileSync(file, "utf8"), file)) {
    count += 1;
    console.error(`${relative(process.cwd(), file)}:${v.line} ${v.rule}: ${v.text}`);
  }
}
if (count) {
  console.error(`check-tokens: ${count} raw value(s) outside tokens.css`);
  process.exit(1);
}
console.log(`check-tokens: ${files.length} files clean`);
