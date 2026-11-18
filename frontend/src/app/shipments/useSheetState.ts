import { useCallback, useState } from "react";
import { durationMs } from "../../motion/motion";

/**
 * Open/close state for a form sheet. The same instance stays mounted through open and
 * close, so the enter and exit transitions play (and reverse mid-way). After the exit has
 * finished, the key changes, so the next open starts with a fresh form.
 */
export function useSheetState() {
  const [state, setState] = useState({ key: 0, open: false });
  const show = useCallback(() => {
    setState((s) => ({ ...s, open: true }));
  }, []);
  const hide = useCallback(() => {
    setState((s) => ({ ...s, open: false }));
    window.setTimeout(
      () => {
        setState((s) => (s.open ? s : { key: s.key + 1, open: false }));
      },
      durationMs("duration-panel") + 50,
    );
  }, []);
  return { key: state.key, open: state.open, show, hide };
}
