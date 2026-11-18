import { useId, useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import styles from "./Tabs.module.css";

export type TabItem = {
  id: string;
  label: string;
  count?: number;
  disabled?: boolean;
  content: ReactNode;
};

/** WAI-ARIA tabs: arrow keys, Home/End; automatic activation; gliding underline. */
export function Tabs({
  items,
  value,
  onChange,
  label,
}: {
  items: TabItem[];
  value: string;
  onChange: (id: string) => void;
  label: string;
}) {
  const base = useId();
  const listRef = useRef<HTMLDivElement>(null);
  const [indicator, setIndicator] = useState({ x: 0, w: 0 });

  useLayoutEffect(() => {
    const el = listRef.current?.querySelector<HTMLElement>(`[data-tab="${value}"]`);
    if (el) setIndicator({ x: el.offsetLeft, w: el.offsetWidth });
  }, [value, items]);

  const enabled = items.filter((t) => !t.disabled);
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const i = enabled.findIndex((t) => t.id === value);
    const next =
      event.key === "ArrowRight"
        ? enabled[(i + 1) % enabled.length]
        : event.key === "ArrowLeft"
          ? enabled[(i - 1 + enabled.length) % enabled.length]
          : event.key === "Home"
            ? enabled[0]
            : event.key === "End"
              ? enabled[enabled.length - 1]
              : undefined;
    if (!next) return;
    event.preventDefault();
    onChange(next.id);
    listRef.current?.querySelector<HTMLElement>(`[data-tab="${next.id}"]`)?.focus();
  };

  const active = items.find((t) => t.id === value);
  return (
    <div className={styles.tabs}>
      <div ref={listRef} role="tablist" aria-label={label} className={styles.list} onKeyDown={move}>
        {items.map((t) => (
          <button
            key={t.id}
            id={`${base}-tab-${t.id}`}
            data-tab={t.id}
            role="tab"
            type="button"
            aria-selected={t.id === value}
            aria-controls={`${base}-panel-${t.id}`}
            tabIndex={t.id === value ? 0 : -1}
            disabled={t.disabled}
            className={styles.tab}
            onClick={() => {
              onChange(t.id);
            }}
          >
            {t.label}
            {t.count !== undefined ? <span className={styles.count}>{t.count}</span> : null}
          </button>
        ))}
        <span
          className={styles.indicator}
          aria-hidden="true"
          style={{
            transform: `translateX(${String(indicator.x)}px) scaleX(${String(indicator.w)})`,
          }}
        />
      </div>
      {active ? (
        <div
          id={`${base}-panel-${active.id}`}
          role="tabpanel"
          aria-labelledby={`${base}-tab-${active.id}`}
          tabIndex={0}
          className={styles.panel}
        >
          {active.content}
        </div>
      ) : null}
    </div>
  );
}
