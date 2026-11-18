/**
 * Dev-only Motion tuner state. Overrides are injected as one stylesheet scoped so that
 * reduced motion always wins (spring.ts `tunerCss`), and remembered per browser so the
 * tuned feel can be tried on the real screens. Never part of production builds: only the
 * gallery and a DEV-guarded dynamic import in main.tsx load this module.
 */
import { DEFAULT_MOTION, tunerCss } from "../tokens/spring";
import type { MotionValues } from "../tokens/spring";

const KEY = "cargomind.motion-tuner";
const STYLE_ID = "cargomind-motion-tuner";

export function loadMotion(): MotionValues | null {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (!raw) return null;
    const v = JSON.parse(raw) as Partial<MotionValues>;
    return {
      springs: { ...DEFAULT_MOTION.springs, ...v.springs },
      durations: { ...DEFAULT_MOTION.durations, ...v.durations },
    };
  } catch {
    return null;
  }
}

export function applyMotion(v: MotionValues | null): void {
  const existing = document.getElementById(STYLE_ID);
  if (v === null) {
    existing?.remove();
    return;
  }
  const style = existing ?? document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = tunerCss(v);
  if (!existing) document.head.append(style);
}

export function saveMotion(v: MotionValues | null): void {
  try {
    if (v === null) window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, JSON.stringify(v));
  } catch {
    // Storage unavailable: the overrides still apply for this page view.
  }
  applyMotion(v);
}

export function applyStoredMotion(): void {
  applyMotion(loadMotion());
}
