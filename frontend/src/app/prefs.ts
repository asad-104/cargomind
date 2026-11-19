/**
 * Display preferences kept in this browser (Settings): table density and a reduced-motion
 * override. Applied as attributes on <html> before first paint (main.tsx), so they work
 * through CSS (tokens.css, Table.module.css) with no re-render.
 *
 * - density "compact" (default; Mail/Finder density) or "comfortable" (taller table rows).
 * - motion "system" (follow the OS setting) or "reduced" (always reduced, as if the OS asked).
 */
import { useSyncExternalStore } from "react";

export type Density = "compact" | "comfortable";
export type MotionPref = "system" | "reduced";

const DENSITY_KEY = "cargomind.density";
const MOTION_KEY = "cargomind.motion";
const listeners = new Set<() => void>();

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Storage unavailable: the preference applies for this session only.
  }
}

export const readDensity = (): Density =>
  read(DENSITY_KEY) === "comfortable" ? "comfortable" : "compact";
export const readMotion = (): MotionPref => (read(MOTION_KEY) === "reduced" ? "reduced" : "system");

export function applyPrefs(): void {
  const root = document.documentElement;
  if (readDensity() === "comfortable") root.dataset.density = "comfortable";
  else delete root.dataset.density;
  if (readMotion() === "reduced") root.dataset.motion = "reduced";
  else delete root.dataset.motion;
}

function notify(): void {
  applyPrefs();
  for (const l of listeners) l();
}

export function setDensity(next: Density): void {
  write(DENSITY_KEY, next === "comfortable" ? next : null);
  notify();
}

export function setMotion(next: MotionPref): void {
  write(MOTION_KEY, next === "reduced" ? next : null);
  notify();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

export const useDensity = (): Density =>
  useSyncExternalStore(subscribe, readDensity, () => "compact");
export const useMotionPref = (): MotionPref =>
  useSyncExternalStore(subscribe, readMotion, () => "system");
