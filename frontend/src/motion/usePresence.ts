import { useEffect, useState } from "react";
import { durationMs } from "./motion";

export type PresenceState = "open" | "closed";

/**
 * Mount/unmount with interruptible CSS transitions.
 * - Open: the element mounts at once (derived from `open`) in the "closed" state and becomes
 *   "open" two frames later, so the enter transition plays.
 * - Close: the state is "closed" at once; the element stays mounted (latched) until the
 *   transition duration has passed, then unmounts.
 * - Reopen mid-exit: "entered" is still true, so the state flips straight back to "open" and
 *   the CSS transition reverses from wherever it is.
 * State changes happen only in frame/timer callbacks, never during render or in effect bodies.
 */
export function usePresence(open: boolean, token = "duration-panel") {
  const [latched, setLatched] = useState(open);
  const [entered, setEntered] = useState(open);

  useEffect(() => {
    if (open) {
      let inner = 0;
      const outer = window.requestAnimationFrame(() => {
        inner = window.requestAnimationFrame(() => {
          setLatched(true);
          setEntered(true);
        });
      });
      return () => {
        window.cancelAnimationFrame(outer);
        window.cancelAnimationFrame(inner);
      };
    }
    const timer = window.setTimeout(() => {
      setLatched(false);
      setEntered(false);
    }, durationMs(token));
    return () => {
      window.clearTimeout(timer);
    };
  }, [open, token]);

  const state: PresenceState = open && entered ? "open" : "closed";
  return { mounted: open || latched, state };
}
