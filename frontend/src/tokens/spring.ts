/**
 * Spring curves for the motion tokens (CLAUDE.md "Motion spec"; ADR 0037).
 *
 * Each spring is a damped harmonic oscillator released from rest, sampled over the
 * transition's duration and written as a CSS `linear()` easing:
 * - `damping` is the damping ratio ζ (1 = critically damped, no overshoot; < 1 settles
 *   with a small overshoot);
 * - `response` is ωT, the natural frequency times the duration. Higher means a faster
 *   initial response; the curve is then settled well before the end.
 *
 * tokens.css holds the generated curves; tokens.test.ts checks that they equal
 * `springCurve(SPRINGS[name])`, so these parameters are the documented source.
 */

export type Spring = { damping: number; response: number };

export const SPRINGS = {
  /** Data, lists, counts, press feedback: critically damped (never overshoots). */
  "ease-spring": { damping: 1, response: 10 },
  /** Panels, sheets, the selection pill, tab and segment indicators, routes: ~1% overshoot. */
  "ease-spring-soft": { damping: 0.82, response: 9 },
  /** Drawers, toasts and the toggle knob only: gentle bounce, ~4.6% overshoot. */
  "ease-spring-bounce": { damping: 0.7, response: 10 },
} as const satisfies Record<string, Spring>;

export type SpringName = keyof typeof SPRINGS;

/** Durations (ms) the tuner can change; the rest of the scale stays fixed. */
export const DURATIONS = {
  "duration-fast": 120,
  "duration-base": 200,
  "duration-panel": 280,
  "duration-route": 280,
} as const;
export type DurationName = keyof typeof DURATIONS;

export const SAMPLES = 41;

/** Position (0 → 1) at normalized time t in [0, 1]. */
export function springValue({ damping, response }: Spring, t: number): number {
  const w = response;
  if (damping >= 1) return 1 - (1 + w * t) * Math.exp(-w * t);
  const wd = w * Math.sqrt(1 - damping * damping);
  const decay = Math.exp(-damping * w * t);
  return 1 - decay * (Math.cos(wd * t) + ((damping * w) / wd) * Math.sin(wd * t));
}

export function springPoints(spring: Spring, samples = SAMPLES): number[] {
  return Array.from({ length: samples }, (_, i) => {
    if (i === 0) return 0;
    if (i === samples - 1) return 1;
    return Math.round(springValue(spring, i / (samples - 1)) * 10_000) / 10_000;
  });
}

export function springCurve(spring: Spring, samples = SAMPLES): string {
  return `linear(${springPoints(spring, samples).join(", ")})`;
}

/** Peak overshoot as a fraction (0 for ζ ≥ 1). */
export function overshoot({ damping }: Spring): number {
  if (damping >= 1) return 0;
  return Math.exp((-Math.PI * damping) / Math.sqrt(1 - damping * damping));
}

/** Normalized time at which the curve stays within 1% of the target. */
export function settleTime(spring: Spring): number {
  let last = 0;
  for (let i = 0; i <= 400; i++) {
    const t = i / 400;
    if (Math.abs(1 - springValue(spring, t)) > 0.01) last = t;
  }
  return last;
}

export const ms = (n: number): string => `${String(Math.round(n))}ms`;

export type MotionValues = {
  springs: Record<SpringName, Spring>;
  durations: Record<DurationName, number>;
};

export const DEFAULT_MOTION: MotionValues = {
  springs: { ...SPRINGS },
  durations: { ...DURATIONS },
};

function declarations(v: MotionValues, indent: string): string[] {
  return [
    ...Object.entries(v.durations).map(([k, n]) => `${indent}--${k}: ${ms(n)};`),
    ...Object.entries(v.springs).map(([k, s]) => `${indent}--${k}: ${springCurve(s)};`),
  ];
}

/**
 * Override stylesheet for the dev-only Motion tuner. Scoped so reduced motion (OS setting
 * or the gallery toggle) still wins: the overrides apply only when motion is allowed.
 */
export function tunerCss(v: MotionValues): string {
  return [
    "@media (prefers-reduced-motion: no-preference) {",
    '  :root:not([data-motion="reduced"]) {',
    ...declarations(v, "    "),
    "  }",
    "}",
  ].join("\n");
}

/** "Copy as tokens": the values as tokens.css declarations, with their parameters. */
export function tokensText(v: MotionValues): string {
  const params = Object.entries(v.springs).map(
    ([k, s]) =>
      `/* --${k}: damping ${s.damping.toFixed(2)}, response ${s.response.toFixed(1)} ` +
      `(overshoot ${(overshoot(s) * 100).toFixed(1)}%) */`,
  );
  return [...params, ...declarations(v, "")].join("\n");
}
