import { useCallback, useState } from "react";
import { useLocation } from "react-router";

const readParam = (search: string, name: string) => new URLSearchParams(search).get(name);

/** Writes the current URL with `name` set (or removed), without a router navigation. */
export function mirrorParam(name: string, value: string | null): void {
  const next = new URL(window.location.href);
  if (value) next.searchParams.set(name, value);
  else next.searchParams.delete(name);
  if (next.href !== window.location.href) {
    window.history.replaceState(window.history.state, "", next);
  }
}

/**
 * A selection held in React state (immediate; never raced by router navigations during fast
 * keyboard use) and mirrored into the URL with replaceState, so a link opens the same
 * selection. A real navigation (a link to `?name=…`) is adopted.
 */
export function useMirroredParam(name: string): [string | null, (v: string | null) => void] {
  const location = useLocation();
  const [value, setValue] = useState<string | null>(() => readParam(window.location.search, name));
  // Adopt a real navigation (new location key) while rendering, not in an effect.
  const [seenKey, setSeenKey] = useState(location.key);
  if (seenKey !== location.key) {
    setSeenKey(location.key);
    setValue(readParam(location.search, name));
  }
  const set = useCallback(
    (v: string | null) => {
      setValue(v);
      mirrorParam(name, v);
    },
    [name],
  );
  return [value, set];
}
