import { flushSync } from "react-dom";

/** True when the OS asks for reduced motion or the app forces it (gallery toggle). */
export function prefersReducedMotion(): boolean {
  if (typeof document !== "undefined" && document.documentElement.dataset.motion === "reduced") {
    return true;
  }
  return typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false;
}

/**
 * Run a DOM-changing update inside a View Transition when supported and motion is allowed;
 * otherwise run it directly (graceful fallback).
 */
let running: ViewTransition | null = null;

export function withViewTransition(update: () => void, options: { kind?: string } = {}): void {
  if (!("startViewTransition" in document) || prefersReducedMotion()) {
    update();
    return;
  }
  // A new transition finishes the running one first, so a quick second click retargets
  // from the end state instead of throwing.
  running?.skipTransition();
  const root = document.documentElement;
  if (options.kind) root.dataset.vt = options.kind;
  const transition = document.startViewTransition(() => {
    flushSync(update);
  });
  running = transition;
  // An aborted transition (e.g. snapshot failure) must not surface as an unhandled
  // rejection; the DOM update itself still happens.
  transition.ready.catch(() => undefined);
  transition.finished
    .catch(() => undefined)
    .finally(() => {
      if (running === transition) running = null;
      if (options.kind && root.dataset.vt === options.kind) delete root.dataset.vt;
    });
}

/** Read a duration token (ms) from the live CSS, so timers follow tokens and reduced motion. */
export function durationMs(token: string): number {
  if (typeof getComputedStyle !== "function") return 0;
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--${token}`).trim();
  const n = Number.parseFloat(value);
  if (Number.isNaN(n)) return 0;
  return value.endsWith("ms") ? n : n * 1000;
}
