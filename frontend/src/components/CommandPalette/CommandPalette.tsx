import { Search } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router";
import { trapTab } from "../../lib/focusTrap";
import { useModalBackdrop } from "../../motion/useModalBackdrop";
import { usePresence } from "../../motion/usePresence";
import { Kbd } from "../Kbd/Kbd";
import styles from "./CommandPalette.module.css";

export type Target = { label: string; to: string; group: string; icon: ReactNode; keys?: string[] };

type Props = {
  targets: Target[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  preview?: boolean;
  initialQuery?: string;
};

/** ⌘K / Ctrl+K: navigation targets only (Phase 5a). Combobox + listbox semantics. */
export function CommandPalette({
  targets,
  open,
  onOpenChange,
  preview = false,
  initialQuery = "",
}: Props) {
  const id = useId();
  const navigate = useNavigate();
  const [query, setQuery] = useState(initialQuery);
  const [active, setActive] = useState(0);
  const panel = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const { mounted, state } = usePresence(open || preview, "duration-base");
  useModalBackdrop(open && !preview);
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    // Fresh search each time the palette opens (adjusted during render, not in an effect).
    setWasOpen(open);
    if (open) {
      setQuery("");
      setActive(0);
    }
  }

  useEffect(() => {
    if (preview) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
    };
  }, [open, onOpenChange, preview]);

  useEffect(() => {
    if (open && !preview) {
      const opener = document.activeElement;
      input.current?.focus();
      return () => {
        if (opener instanceof HTMLElement) opener.focus();
      };
    }
    return undefined;
  }, [open, preview]);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q
      ? targets.filter(
          (t) => t.label.toLowerCase().includes(q) || t.group.toLowerCase().includes(q),
        )
      : targets;
  }, [query, targets]);

  if (!mounted) return null;
  const go = (t: Target | undefined) => {
    if (!t) return;
    onOpenChange(false);
    void navigate(t.to);
  };
  const groups = [...new Set(results.map((r) => r.group))];
  const node = (
    <div
      className={[styles.layer, preview ? styles.preview : ""].filter(Boolean).join(" ")}
      data-state={preview ? "open" : state}
    >
      {preview ? null : (
        <div
          className={styles.scrim}
          aria-hidden="true"
          onClick={() => {
            onOpenChange(false);
          }}
        />
      )}
      <div
        ref={panel}
        role="dialog"
        aria-modal={preview ? undefined : true}
        aria-label="Command palette"
        className={styles.panel}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            onOpenChange(false);
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(results.length - 1, a + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === "Enter") {
            e.preventDefault();
            go(results[active]);
          } else if (panel.current) {
            trapTab(e, panel.current);
          }
        }}
      >
        <div className={styles.search}>
          <Search aria-hidden="true" />
          <input
            ref={input}
            className={styles.input}
            role="combobox"
            aria-expanded="true"
            aria-controls={`${id}-list`}
            aria-activedescendant={results[active] ? `${id}-opt-${String(active)}` : undefined}
            aria-label="Go to"
            placeholder="Go to…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
          />
          <Kbd keys={["Esc"]} />
        </div>
        {results.length === 0 ? (
          <p className={styles.empty}>No matching page</p>
        ) : (
          <ul id={`${id}-list`} role="listbox" aria-label="Pages" className={styles.list}>
            {groups.map((g) => (
              <li key={g} role="presentation">
                <div className={styles.group} aria-hidden="true">
                  {g}
                </div>
                <ul
                  role="group"
                  aria-label={g}
                  style={{ margin: 0, padding: 0, listStyle: "none" }}
                >
                  {results.map((t, i) =>
                    t.group === g ? (
                      <li
                        key={t.to}
                        id={`${id}-opt-${String(i)}`}
                        role="option"
                        aria-selected={i === active}
                        className={styles.option}
                        onMouseMove={() => {
                          setActive(i);
                        }}
                        onClick={() => {
                          go(t);
                        }}
                      >
                        <span aria-hidden="true" style={{ display: "contents" }}>
                          {t.icon}
                        </span>
                        <span className={styles.optionLabel}>{t.label}</span>
                        {t.keys ? <Kbd keys={t.keys} /> : null}
                      </li>
                    ) : null,
                  )}
                </ul>
              </li>
            ))}
          </ul>
        )}
        <div className={styles.foot}>
          <span>
            <Kbd keys={["↑", "↓"]} /> to move
          </span>
          <span>
            <Kbd keys={["↵"]} /> to open
          </span>
        </div>
      </div>
    </div>
  );
  return preview ? node : createPortal(node, document.body);
}
