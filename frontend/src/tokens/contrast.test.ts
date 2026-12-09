/** Contrast computed from the token file in both themes (AC-54). */
import { describe, expect, it } from "vitest";
import { PAIRS } from "./pairs";
import { contrast, parseColor, tokenContrast } from "./parse";
import css from "./tokens.css?raw";

describe("contrast from tokens (WCAG 2.1 AA)", () => {
  for (const theme of ["light", "dark"] as const) {
    for (const p of PAIRS) {
      it(`${theme}: ${p.fg} on ${p.bg} ≥ ${p.min} (${p.use})`, () => {
        expect(tokenContrast(css, theme, p.fg, p.bg, p.base)).toBeGreaterThanOrEqual(p.min);
      });
    }
  }

  it("computes known reference values", () => {
    expect(contrast(parseColor("#000000"), parseColor("#ffffff"))).toBeCloseTo(21, 5);
    expect(contrast(parseColor("#777777"), parseColor("#ffffff"))).toBeCloseTo(4.48, 2);
  });
});
