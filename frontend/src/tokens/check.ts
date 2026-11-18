/**
 * Raw-value checker: outside tokens.css, no colour literals, px or rem lengths, or durations.
 * Everything must come from a token (var(--…)). Pure function so it can be unit-tested; the
 * CLI is scripts/check-tokens.mjs.
 */

export type Violation = { line: number; rule: string; text: string };

const CSS_RULES: { rule: string; re: RegExp }[] = [
  { rule: "hex colour", re: /#[0-9a-fA-F]{3,8}\b/ },
  { rule: "colour function", re: /\b(?:rgba?|hsla?|oklch|oklab|lab|lch|color)\(/ },
  { rule: "px length", re: /(?<![\w-])\d*\.?\d+px\b/ },
  { rule: "rem/em length", re: /(?<![\w-])\d*\.?\d+r?em\b/ },
  { rule: "duration", re: /(?<![\w-])\d*\.?\d+m?s\b/ },
  { rule: "named colour", re: /:\s*(?:white|black|red|blue|green|gray|grey)\s*[;!]/ },
];

// In TS/TSX only CSS-like values are judged: a string literal that *is* a length, duration
// or colour, and numeric values in inline style objects (React turns numbers into px).
// Prose such as "a 4px grid" in a caption is not a style value.
const TS_RULES: { rule: string; re: RegExp }[] = [
  { rule: "hex colour", re: /["'`]\s*#[0-9a-fA-F]{3,8}\b/ },
  { rule: "colour function", re: /["'`]\s*(?:rgba?|hsla?|oklch|oklab|lab|lch|color)\(/ },
  { rule: "px length", re: /["'`]\s*-?\d*\.?\d+px\b/ },
  { rule: "rem/em length", re: /["'`]\s*-?\d*\.?\d+r?em\b/ },
  { rule: "duration", re: /["'`]\s*\d*\.?\d+m?s\b/ },
  { rule: "numeric inline style", re: /style=\{\{[^}]*:\s*-?(?:[1-9]|0\.\d)/ },
];

export function findViolations(source: string, file: string): Violation[] {
  const out: Violation[] = [];
  const isCss = file.endsWith(".css");
  source.split("\n").forEach((raw, i) => {
    const line = isCss ? raw.replace(/\/\*.*?\*\//g, "") : raw.replace(/\/\/.*$/, "");
    // @media / @container conditions cannot use var(), so breakpoint literals are allowed there.
    if (isCss && /^\s*@(media|container)\b/.test(line)) return;
    const found = new Set<string>();
    for (const { rule, re } of isCss ? CSS_RULES : TS_RULES) {
      if (re.test(line)) found.add(rule);
    }
    // Style segments in TS (style={{…}}, el.style.x = "…") are judged like CSS.
    if (!isCss) {
      const segments = [
        ...[...line.matchAll(/style=\{\{(.*?)\}\}/g)].map((m) => m[1] ?? ""),
        ...[...line.matchAll(/\.style\.\w+\s*=\s*(["'`].*?["'`])/g)].map((m) => m[1] ?? ""),
      ];
      for (const seg of segments) {
        for (const { rule, re } of CSS_RULES) {
          if (re.test(seg)) found.add(rule);
        }
      }
    }
    for (const rule of found) out.push({ line: i + 1, rule, text: raw.trim() });
  });
  return out;
}
