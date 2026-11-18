/**
 * Parse tokens.css (the single source of truth) and compute WCAG contrast from it.
 * Used by the contrast tests, the token-mirror test and the /design gallery.
 */

export type Theme = "light" | "dark";
export type Rgba = { r: number; g: number; b: number; a: number };

const BLOCK = /([^{}]+)\{([^{}]*)\}/g;
const DECL = /(--[\w-]+)\s*:\s*([^;]+);/g;

function blocks(css: string): { selector: string; body: string }[] {
  const out: { selector: string; body: string }[] = [];
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, "");
  // Ignore @media blocks (reduced motion only overrides durations).
  const top = clean.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  for (const m of top.matchAll(BLOCK)) {
    out.push({ selector: (m[1] ?? "").trim(), body: m[2] ?? "" });
  }
  return out;
}

function decls(body: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of body.matchAll(DECL)) {
    if (m[1] && m[2]) out[m[1]] = m[2].replace(/\s+/g, " ").trim();
  }
  return out;
}

/** Raw declarations per theme: shared :root block merged with the theme block. */
export function themeVars(css: string, theme: Theme): Record<string, string> {
  let shared: Record<string, string> = {};
  let themed: Record<string, string> = {};
  for (const { selector, body } of blocks(css)) {
    const sels = selector.split(",").map((s) => s.trim());
    if (sels.includes(`:root[data-theme="${theme}"]`)) themed = { ...themed, ...decls(body) };
    else if (sels.length === 1 && sels[0] === ":root") shared = { ...shared, ...decls(body) };
  }
  return { ...shared, ...themed };
}

/** Resolve var(--x) references recursively within one theme. */
export function resolve(vars: Record<string, string>, name: string, depth = 0): string {
  const value = vars[name];
  if (value === undefined) throw new Error(`unknown token ${name}`);
  if (depth > 10) throw new Error(`cycle at ${name}`);
  return value.replace(/var\((--[\w-]+)\)/g, (_, ref: string) => resolve(vars, ref, depth + 1));
}

const NAMED: Record<string, Rgba> = {
  transparent: { r: 0, g: 0, b: 0, a: 0 },
  black: { r: 0, g: 0, b: 0, a: 1 },
  white: { r: 255, g: 255, b: 255, a: 1 },
};

/** color-mix(in srgb, A p%, B): premultiplied-alpha interpolation as in CSS Color 5. */
function mix(value: string): Rgba | null {
  const m = /^color-mix\(in srgb,\s*(.+?)\s+([\d.]+)%,\s*(.+)\)$/.exec(value);
  if (!m?.[1] || !m[2] || !m[3]) return null;
  const a = parseColor(m[1]);
  const b = parseColor(m[3]);
  const p = Number(m[2]) / 100;
  const alpha = a.a * p + b.a * (1 - p);
  if (alpha === 0) return { r: 0, g: 0, b: 0, a: 0 };
  const ch = (x: number, y: number) => (x * a.a * p + y * b.a * (1 - p)) / alpha;
  return { r: ch(a.r, b.r), g: ch(a.g, b.g), b: ch(a.b, b.b), a: alpha };
}

export function parseColor(value: string): Rgba {
  const v = value.trim();
  const named = NAMED[v];
  if (named) return named;
  if (v.startsWith("color-mix(")) {
    const mixed = mix(v);
    if (mixed) return mixed;
  }
  const hex = /^#([0-9a-f]{6})$/i.exec(v);
  if (hex?.[1]) {
    const n = parseInt(hex[1], 16);
    return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255, a: 1 };
  }
  const rgb = /^rgb\(\s*(\d+)\s+(\d+)\s+(\d+)\s*(?:\/\s*([\d.]+))?\s*\)$/.exec(v);
  if (rgb) {
    return {
      r: Number(rgb[1]),
      g: Number(rgb[2]),
      b: Number(rgb[3]),
      a: rgb[4] === undefined ? 1 : Number(rgb[4]),
    };
  }
  throw new Error(`not a colour: ${value}`);
}

/** Composite a (possibly translucent) colour over an opaque background. */
export function over(fg: Rgba, bg: Rgba): Rgba {
  const a = fg.a;
  return {
    r: fg.r * a + bg.r * (1 - a),
    g: fg.g * a + bg.g * (1 - a),
    b: fg.b * a + bg.b * (1 - a),
    a: 1,
  };
}

function channel(c: number): number {
  const s = c / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

export function luminance(c: Rgba): number {
  return 0.2126 * channel(c.r) + 0.7152 * channel(c.g) + 0.0722 * channel(c.b);
}

export function contrast(a: Rgba, b: Rgba): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** Contrast of token `fg` drawn on token `bg` (bg itself composited over bg-2 if translucent). */
/** `base` is what shows through a translucent background (the sidebar sits on `--bg-1`). */
export function tokenContrast(
  css: string,
  theme: Theme,
  fg: string,
  bg: string,
  baseToken = "--bg-2",
): number {
  const vars = themeVars(css, theme);
  // The base may itself be translucent (selection on the sidebar): it sits on the window
  // background, `--bg-1`, the bottom layer of every view.
  const base = over(parseColor(resolve(vars, baseToken)), parseColor(resolve(vars, "--bg-1")));
  const background = over(parseColor(resolve(vars, bg)), base);
  return contrast(over(parseColor(resolve(vars, fg)), background), background);
}
