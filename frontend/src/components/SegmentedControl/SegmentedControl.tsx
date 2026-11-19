import { useRef } from "react";
import type { CSSProperties, KeyboardEvent, ReactNode } from "react";
import styles from "./SegmentedControl.module.css";

export type Segment = {
  id: string;
  label: string;
  icon?: ReactNode;
  disabled?: boolean;
  /** A live count after the label, in a fixed-width slot (no resize when it changes);
      null reserves the slot while the count loads. */
  count?: number | null;
};

/**
 * macOS-style segmented control: a radiogroup of equal-width segments. The selected thumb
 * slides with `transform` (no measurement, no layout shift). Arrow keys and Home/End move the
 * selection; only the selected segment is in the Tab order.
 */
export function SegmentedControl({
  items,
  value,
  onChange,
  label,
  size = "md",
  disabled = false,
  demo,
}: {
  items: Segment[];
  value: string;
  onChange: (id: string) => void;
  label: string;
  size?: "sm" | "md";
  disabled?: boolean;
  /** Gallery only: show the hover state on the first unselected segment, or focus on the
      selected one. */
  demo?: "hover" | "focus";
}) {
  const ref = useRef<HTMLDivElement>(null);
  const index = Math.max(
    0,
    items.findIndex((s) => s.id === value),
  );
  const enabled = items.filter((s) => !s.disabled);
  const hoverId = items.find((s) => s.id !== value && !s.disabled)?.id;

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const i = enabled.findIndex((s) => s.id === value);
    const forward = event.key === "ArrowRight" || event.key === "ArrowDown";
    const back = event.key === "ArrowLeft" || event.key === "ArrowUp";
    const next = forward
      ? enabled[(i + 1) % enabled.length]
      : back
        ? enabled[(i - 1 + enabled.length) % enabled.length]
        : event.key === "Home"
          ? enabled[0]
          : event.key === "End"
            ? enabled[enabled.length - 1]
            : undefined;
    if (!next) return;
    event.preventDefault();
    onChange(next.id);
    ref.current?.querySelector<HTMLElement>(`[data-segment="${next.id}"]`)?.focus();
  };

  const vars = { "--count": items.length, "--index": index } as CSSProperties;
  return (
    <div
      ref={ref}
      role="radiogroup"
      aria-label={label}
      aria-disabled={disabled || undefined}
      className={[styles.root, size === "sm" ? styles.sm : ""].filter(Boolean).join(" ")}
      style={vars}
      onKeyDown={move}
    >
      <span className={styles.thumb} aria-hidden="true" />
      {items.map((s) => {
        const checked = s.id === value;
        return (
          <button
            key={s.id}
            type="button"
            role="radio"
            data-segment={s.id}
            data-demo={
              demo === "focus" && checked
                ? "focus"
                : demo === "hover" && s.id === hoverId
                  ? "hover"
                  : undefined
            }
            aria-checked={checked}
            tabIndex={checked ? 0 : -1}
            disabled={disabled || s.disabled}
            className={styles.segment}
            onClick={() => {
              onChange(s.id);
            }}
          >
            {s.icon}
            <span className={styles.label}>{s.label}</span>
            {s.count !== undefined ? <span className={styles.count}>{s.count}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
