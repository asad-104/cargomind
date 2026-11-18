import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { trapTab } from "../../lib/focusTrap";
import { useModalBackdrop } from "../../motion/useModalBackdrop";
import { usePresence } from "../../motion/usePresence";
import { IconButton } from "../IconButton/IconButton";
import styles from "./QuickLook.module.css";

export type QuickLookPage = { src: string; label: string; aspect: number };

/**
 * Quick Look (macOS feel): a large page preview that springs in on the panel spring and
 * mirrors out. Space or Escape closes; the arrow keys move between pages. Focus moves in
 * on open and returns to the opener; Tab stays inside.
 */
export function QuickLook({
  open,
  onClose,
  title,
  pages,
  index,
  onIndex,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  pages: QuickLookPage[];
  index: number;
  onIndex: (next: number) => void;
}) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const { mounted, state } = usePresence(open, "duration-panel");
  useModalBackdrop(open);

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    panel.current?.focus();
    return () => {
      if (opener.current instanceof HTMLElement) opener.current.focus();
    };
  }, [open]);

  if (!mounted) return null;
  const page = pages[Math.min(index, pages.length - 1)];
  const move = (delta: number) => {
    const next = index + delta;
    if (next >= 0 && next < pages.length) onIndex(next);
  };
  return createPortal(
    <div
      className={styles.layer}
      data-state={state}
      onKeyDown={(e) => {
        if (e.key === "Escape" || (e.key === " " && e.target === panel.current)) {
          e.preventDefault();
          e.stopPropagation();
          onClose();
          return;
        }
        if (e.key === "ArrowRight" || e.key === "ArrowDown") {
          e.preventDefault();
          move(1);
          return;
        }
        if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
          e.preventDefault();
          move(-1);
          return;
        }
        if (panel.current) trapTab(e, panel.current);
      }}
    >
      <div className={styles.scrim} onClick={onClose} aria-hidden="true" />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        tabIndex={-1}
        className={styles.panel}
        data-testid="quick-look"
      >
        <div className={styles.bar}>
          <span id={`${id}-title`} className={styles.title}>
            {title}
            {pages.length > 1 ? (
              <span className={styles.count}>
                {" "}
                · Page {index + 1} of {pages.length}
              </span>
            ) : null}
          </span>
          {pages.length > 1 ? (
            <>
              <IconButton
                size="sm"
                label="Previous page"
                icon={<ChevronLeft />}
                disabled={index === 0}
                onClick={() => {
                  move(-1);
                }}
              />
              <IconButton
                size="sm"
                label="Next page"
                icon={<ChevronRight />}
                disabled={index >= pages.length - 1}
                onClick={() => {
                  move(1);
                }}
              />
            </>
          ) : null}
          <IconButton size="sm" label="Close Quick Look" icon={<X />} onClick={onClose} />
        </div>
        {page ? (
          <div className={styles.stage} style={{ ["--aspect" as string]: String(page.aspect) }}>
            <img key={page.src} className={styles.image} src={page.src} alt={page.label} />
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}
