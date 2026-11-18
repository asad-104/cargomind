/**
 * The reviewer name, stored per browser (single-user app, no authentication: the name is
 * recorded in the audit trail but not verified; a documented limitation). Review actions
 * require it; it is set in the shipment sheet.
 */
import { useSyncExternalStore } from "react";

const KEY = "cargomind.reviewer";
const listeners = new Set<() => void>();

function read(): string {
  try {
    return window.localStorage.getItem(KEY) ?? "";
  } catch {
    return "";
  }
}

export function setReviewer(name: string): void {
  try {
    const trimmed = name.trim();
    if (trimmed) window.localStorage.setItem(KEY, trimmed);
    else window.localStorage.removeItem(KEY);
  } catch {
    // Storage unavailable: the name is not remembered.
  }
  for (const l of listeners) l();
}

export function useReviewer(): string {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    read,
    () => "",
  );
}
