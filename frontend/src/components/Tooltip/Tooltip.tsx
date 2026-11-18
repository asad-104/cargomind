import { useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { usePresence } from "../../motion/usePresence";
import styles from "./Tooltip.module.css";

/** Shown on hover and keyboard focus; text is also the accessible description. */
export function Tooltip({
  content,
  children,
  staticOpen = false,
}: {
  content: string;
  children: ReactNode;
  staticOpen?: boolean;
}) {
  const id = useId();
  const anchor = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState({ top: 0, left: 0 });
  const { mounted, state } = usePresence(open, "duration-fast");
  const show = () => {
    const r = anchor.current?.getBoundingClientRect();
    if (r) setPos({ top: r.bottom, left: r.left });
    setOpen(true);
  };
  const hide = () => {
    setOpen(false);
  };
  if (staticOpen) {
    return (
      <span
        className={styles.anchor}
        style={{ flexDirection: "column", alignItems: "flex-start", gap: "var(--space-2)" }}
      >
        {children}
        <span role="tooltip" className={`${styles.tip} ${styles.static}`} data-state="open">
          {content}
        </span>
      </span>
    );
  }
  return (
    <span
      ref={anchor}
      className={styles.anchor}
      aria-describedby={open ? id : undefined}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
    >
      {children}
      {mounted
        ? createPortal(
            <span
              id={id}
              role="tooltip"
              className={styles.tip}
              data-state={state}
              style={{ top: pos.top, left: pos.left }}
            >
              {content}
            </span>,
            document.body,
          )
        : null}
    </span>
  );
}
