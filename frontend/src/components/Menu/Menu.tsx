import { MoreHorizontal } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, MouseEvent as ReactMouseEvent, ReactNode } from "react";
import { usePresence } from "../../motion/usePresence";
import { Button } from "../Button/Button";
import { IconButton } from "../IconButton/IconButton";
import styles from "./Menu.module.css";

export type MenuItem = {
  label: string;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
};

/** Menu button: Enter/Space/ArrowDown opens, arrows move, Escape closes and returns focus. */
export function Menu({
  label,
  items,
  className,
  preview = false,
  text,
  icon,
  disabled = false,
}: {
  label: string;
  items: MenuItem[];
  className?: string;
  /** Gallery only: render the open menu in flow, second item highlighted, no focus capture. */
  preview?: boolean;
  /** A labelled (secondary) button instead of the "More" icon button, e.g. "Export". */
  text?: string;
  icon?: ReactNode;
  disabled?: boolean;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const { mounted, state } = usePresence(open, "duration-fast");
  const wrap = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open || preview) return;
    wrap.current?.querySelector<HTMLElement>('[role="menuitem"]:not(:disabled)')?.focus();
    const onDoc = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    return () => {
      document.removeEventListener("mousedown", onDoc);
    };
  }, [open, preview]);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const nodes = [
      ...(wrap.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? []),
    ];
    const i = nodes.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      button.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      nodes[(i + 1) % nodes.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      nodes[(i - 1 + nodes.length) % nodes.length]?.focus();
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <div
      ref={wrap}
      className={[styles.wrap, preview ? styles.previewWrap : "", className ?? ""]
        .filter(Boolean)
        .join(" ")}
      onKeyDown={onKey}
    >
      {text ? (
        <Button
          ref={button}
          variant="secondary"
          icon={icon}
          disabled={disabled}
          aria-haspopup="menu"
          aria-expanded={open || preview}
          aria-controls={open ? id : undefined}
          onClick={(e: ReactMouseEvent) => {
            e.stopPropagation();
            setOpen((o) => !o);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setOpen(true);
            }
          }}
        >
          {text}
        </Button>
      ) : (
        <IconButton
          ref={button}
          size="sm"
          label={label}
          icon={<MoreHorizontal />}
          disabled={disabled}
          aria-haspopup="menu"
          aria-expanded={open || preview}
          aria-controls={open ? id : undefined}
          onClick={(e) => {
            e.stopPropagation();
            setOpen((o) => !o);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setOpen(true);
            }
          }}
        />
      )}
      {mounted || preview ? (
        <div
          id={id}
          role="menu"
          aria-label={label}
          className={[styles.menu, preview ? styles.static : ""].filter(Boolean).join(" ")}
          data-state={preview ? "open" : state}
        >
          {items.map((item, index) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              tabIndex={-1}
              disabled={item.disabled}
              data-demo={preview && index === 1 ? "hover" : undefined}
              className={[styles.item, item.danger ? styles.danger : ""].filter(Boolean).join(" ")}
              onClick={(e) => {
                e.stopPropagation();
                setOpen(false);
                // The menu item is about to disappear: focus goes back to the menu button
                // (as on Escape), never to <body>.
                button.current?.focus();
                item.onSelect();
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
