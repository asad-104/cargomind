import { X } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { trapTab } from "../../lib/focusTrap";
import { useModalBackdrop } from "../../motion/useModalBackdrop";
import { usePresence } from "../../motion/usePresence";
import { IconButton } from "../IconButton/IconButton";
import styles from "./Overlay.module.css";

type Props = {
  kind: "dialog" | "drawer";
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  /** Gallery only: render open, in place, without portal or focus capture. */
  preview?: boolean;
};

/**
 * Modal surface: focus moves in on open, Tab is trapped, Escape and the scrim close it, and
 * focus returns to the opener. Enter/exit are CSS transitions, so reopening mid-exit reverses.
 */
export function Overlay({
  kind,
  open,
  onClose,
  title,
  description,
  children,
  footer,
  preview = false,
}: Props) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const { mounted, state } = usePresence(
    open || preview,
    kind === "drawer" ? "duration-emphasized" : "duration-panel",
  );

  useModalBackdrop(open && !preview);

  useEffect(() => {
    if (!open || preview) return;
    opener.current = document.activeElement;
    const first = panel.current?.querySelector<HTMLElement>("[data-autofocus]") ?? panel.current;
    first?.focus();
    return () => {
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, [open, preview]);

  if (!mounted) return null;
  const node = (
    <div
      className={[styles.layer, preview ? styles.preview : ""].filter(Boolean).join(" ")}
      data-state={preview ? "open" : state}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
          return;
        }
        if (panel.current) trapTab(e, panel.current);
      }}
    >
      <div className={styles.scrim} onClick={onClose} aria-hidden="true" />
      <div
        ref={panel}
        role="dialog"
        aria-modal={preview ? undefined : true}
        aria-labelledby={`${id}-title`}
        aria-describedby={description ? `${id}-desc` : undefined}
        tabIndex={-1}
        className={kind === "dialog" ? styles.dialog : styles.drawer}
      >
        <div className={styles.header}>
          <div>
            <h2 id={`${id}-title`} className={styles.title}>
              {title}
            </h2>
            {description ? (
              <p id={`${id}-desc`} className={styles.description}>
                {description}
              </p>
            ) : null}
          </div>
          <IconButton size="sm" label="Close" icon={<X />} onClick={onClose} />
        </div>
        {children ? <div className={styles.body}>{children}</div> : null}
        {footer ? <div className={styles.footer}>{footer}</div> : null}
      </div>
    </div>
  );
  return preview ? node : createPortal(node, document.body);
}
