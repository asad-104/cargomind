import { describe, expect, it } from "vitest";
import { findViolations } from "./check";
import { parseColor, themeVars } from "./parse";
import css from "./tokens.css?raw";
import { SPRINGS, springCurve } from "./spring";
import { ALL_TOKENS } from "./tokens";

describe("tokens.ts mirrors tokens.css", () => {
  it("has exactly the custom properties defined in tokens.css", () => {
    const names = new Set([
      ...Object.keys(themeVars(css, "light")),
      ...Object.keys(themeVars(css, "dark")),
    ]);
    expect([...names].map((n) => n.slice(2)).sort()).toEqual([...ALL_TOKENS].sort());
  });

  it("defines every colour role in both themes", () => {
    const light = themeVars(css, "light");
    const dark = themeVars(css, "dark");
    for (const name of ALL_TOKENS) {
      if (name === "n-15") continue; // dark-only step
      expect(light, name).toHaveProperty(`--${name}`);
    }
    expect(dark).toHaveProperty("--n-15");
  });

  it("stays under ~32 colours per theme", () => {
    for (const theme of ["light", "dark"] as const) {
      const vars = themeVars(css, theme);
      const literals = new Set(
        Object.values(vars).filter((v) => /^(#|rgb\()/.test(v) && !v.includes(",")),
      );
      expect(literals.size).toBeLessThanOrEqual(32);
    }
  });
});

describe("raw-value checker", () => {
  it.each([
    [".a { color: #fff; }", "hex colour"],
    [".a { color: rgb(0 0 0); }", "colour function"],
    [".a { font-size: 14px; }", "px length"],
    [".a { padding: 1.5rem; }", "rem/em length"],
    [".a { transition: opacity 200ms; }", "duration"],
    ["<div style={{ width: 300 }} />", "numeric inline style"],
  ])("flags %s", (src, rule) => {
    const file = src.startsWith("<") ? "x.tsx" : "x.css";
    expect(findViolations(src, file).map((v) => v.rule)).toContain(rule);
  });

  it.each([
    ['const a = "12px";', "px length"],
    ['el.style.transition = "opacity 200ms";', "duration"],
    ['const c = "#0a0a0a";', "hex colour"],
  ])("flags CSS-like values in TS: %s", (src, rule) => {
    expect(findViolations(src, "x.tsx").map((v) => v.rule)).toContain(rule);
  });

  it("ignores prose and zero in TS", () => {
    expect(
      findViolations('<p lede="A 4px grid; 30ms stagger" style={{ margin: 0 }} />', "x.tsx"),
    ).toEqual([]);
  });

  it("allows breakpoint literals only in @media/@container conditions", () => {
    expect(findViolations("@container topbar (width < 34rem) {", "x.css")).toEqual([]);
    expect(findViolations(".a { width: 34rem; }", "x.css").map((v) => v.rule)).toContain(
      "rem/em length",
    );
  });

  it("accepts token references", () => {
    const ok =
      ".a { padding: var(--space-2); transition: opacity var(--duration-fast) var(--ease-standard); }";
    expect(findViolations(ok, "x.css")).toEqual([]);
  });
});

describe("colour parser", () => {
  it("mixes colours in sRGB with premultiplied alpha", () => {
    const half = parseColor("color-mix(in srgb, #0071e3 50%, white)");
    expect(half.r).toBeCloseTo(127.5, 6);
    expect(half.g).toBeCloseTo(184, 6);
    expect(half.b).toBeCloseTo(241, 6);
    expect(half.a).toBeCloseTo(1, 6);
    const soft = parseColor("color-mix(in srgb, #0071e3 12%, transparent)");
    expect(soft.a).toBeCloseTo(0.12, 6);
    // Premultiplied: mixing with transparent keeps the hue, only alpha drops
    expect(soft.r).toBeCloseTo(0, 6);
    expect(soft.g).toBeCloseTo(113, 6);
    expect(soft.b).toBeCloseTo(227, 6);
  });
});

describe("spring tokens", () => {
  it.each(Object.keys(SPRINGS) as (keyof typeof SPRINGS)[])(
    "--%s equals the curve generated from its documented parameters",
    (name) => {
      const value = themeVars(css, "light")[`--${name}`] ?? "";
      expect(value.replace(/\s+/g, "")).toBe(springCurve(SPRINGS[name]).replace(/\s+/g, ""));
    },
  );

  it("records the values picked with the Motion tuner (ADR 0037, Accepted)", () => {
    expect(SPRINGS).toEqual({
      "ease-spring": { damping: 1, response: 10 },
      "ease-spring-soft": { damping: 0.82, response: 9 },
      "ease-spring-bounce": { damping: 0.7, response: 10 },
    });
    const light = themeVars(css, "light");
    expect([
      light["--duration-fast"],
      light["--duration-base"],
      light["--duration-panel"],
      light["--duration-route"],
    ]).toEqual(["120ms", "200ms", "280ms", "280ms"]);
  });

  it("never overshoots on the data spring and stays gentle elsewhere", async () => {
    const { overshoot } = await import("./spring");
    expect(overshoot(SPRINGS["ease-spring"])).toBe(0);
    expect(overshoot(SPRINGS["ease-spring-soft"])).toBeLessThan(0.02);
    expect(overshoot(SPRINGS["ease-spring-bounce"])).toBeLessThan(0.05);
  });
});
