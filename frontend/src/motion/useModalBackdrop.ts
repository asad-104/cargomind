import { useEffect } from "react";

let openCount = 0;

function sync(): void {
  if (openCount > 0) document.documentElement.dataset.modal = "open";
  else delete document.documentElement.dataset.modal;
}

/**
 * While a modal surface is open, mark the document so the app content behind it scales to
 * `--modal-scale` and dims (global.css). Counted, so nested or stacked modals restore only
 * when the last one closes. The CSS is a transition, so closing mid-way reverses smoothly;
 * reduced motion sets the scale to 1.
 */
export function useModalBackdrop(active: boolean): void {
  useEffect(() => {
    if (!active) return;
    openCount += 1;
    sync();
    return () => {
      openCount -= 1;
      sync();
    };
  }, [active]);
}
