import { createContext, useContext, useEffect, useLayoutEffect, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Pages talk to the persistent shell through this context: the toolbar title, the large
 * in-content title that collapses into it, and the inspector (content is portalled into the
 * shell's inspector slot, so the shell never re-renders page content).
 */
export type ShellApi = {
  setTitle: (title: string) => void;
  observeLargeTitle: (el: HTMLElement | null) => void;
  inspectorSlot: HTMLElement | null;
  setInspector: (state: InspectorRequest) => void;
  scroller: HTMLElement | null;
};

export type InspectorRequest = { open: boolean; title: string; onClose: (() => void) | null };

export const ShellContext = createContext<ShellApi | null>(null);

export function useShell(): ShellApi | null {
  return useContext(ShellContext);
}

/** Sets the toolbar title while the page is mounted. */
export function usePageTitle(title: string): void {
  const shell = useShell();
  const setTitle = shell?.setTitle;
  useLayoutEffect(() => {
    setTitle?.(title);
    document.title = title === "Home" ? "CargoMind" : `${title} · CargoMind`;
  }, [setTitle, title]);
}

/** Ref callback for the page's large title: when it scrolls under the toolbar, the toolbar
    shows the compact title. */
export function useLargeTitle(): (el: HTMLElement | null) => void {
  const shell = useShell();
  return shell?.observeLargeTitle ?? noop;
}
const noop = () => undefined;

/**
 * The right inspector. Hidden by default; it springs in when `open` becomes true (something
 * was selected) and out when it closes. While closing, the last content stays visible so
 * the exit animates the real panel, not an empty one.
 */
export function Inspector({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const shell = useShell();
  const [last, setLast] = useState<ReactNode>(children);
  if (open && children !== last) setLast(children);
  const setInspector = shell?.setInspector;
  useEffect(() => {
    setInspector?.({ open, title, onClose });
  }, [setInspector, open, title, onClose]);
  useEffect(
    () => () => {
      setInspector?.({ open: false, title: "", onClose: null });
    },
    [setInspector],
  );
  if (!shell?.inspectorSlot) return null;
  return createPortal(open ? children : last, shell.inspectorSlot);
}
