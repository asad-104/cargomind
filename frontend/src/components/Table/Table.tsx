import { useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent, ReactNode } from "react";
import { Checkbox } from "../Checkbox/Checkbox";
import { Menu } from "../Menu/Menu";
import type { MenuItem } from "../Menu/Menu";
import { Skeleton } from "../Skeleton/Skeleton";
import { Tooltip } from "../Tooltip/Tooltip";
import styles from "./Table.module.css";

export type Column<T> = {
  key: string;
  header: string;
  /** The header is for screen readers only (e.g. a thumbnail column): never an empty th. */
  hiddenHeader?: boolean;
  /** Width as a token expression, e.g. "var(--space-20)"; omitted = share the rest. */
  width?: string;
  numeric?: boolean;
  truncate?: boolean;
  render: (row: T) => ReactNode;
  /** Text for the truncation tooltip. */
  text?: (row: T) => string;
};

type Props<T> = {
  label: string;
  columns: Column<T>[];
  rows: T[];
  rowId: (row: T) => string;
  selectable?: boolean;
  selected?: Set<string>;
  onSelectedChange?: (next: Set<string>) => void;
  onActivate?: (row: T) => void;
  /** Single click on the row (not on a control inside it) opens it, as in a list view. */
  onRowClick?: (row: T) => void;
  /** Space on a row when the table is not selectable (e.g. Quick Look). */
  onSpace?: (row: T) => void;
  /** The row shown in the inspector (macOS list selection); it is also the tab stop. */
  currentId?: string | null;
  /** A row received focus (arrow keys, click or Tab): selection follows focus. */
  onRowFocus?: (row: T) => void;
  /** Extra keys on a focused row (e.g. triage shortcuts); return true when handled. */
  onRowKey?: (event: KeyboardEvent<HTMLTableRowElement>, row: T) => boolean;
  rowMenu?: (row: T) => MenuItem[];
  dense?: boolean;
  loading?: boolean;
  skeletonRows?: number;
  empty?: ReactNode;
  error?: ReactNode;
  maxHeight?: string;
  footer?: ReactNode;
};

/**
 * Data table as a WAI-ARIA grid: one tab stop; ArrowUp/Down, Home/End move between rows;
 * Space toggles selection; Enter activates. Sticky header; dense mode; tabular numbers.
 */
export function Table<T>(props: Props<T>) {
  const {
    label,
    columns,
    rows,
    rowId,
    selectable = false,
    selected = new Set<string>(),
    onSelectedChange,
    onActivate,
    onRowClick,
    onSpace,
    currentId,
    onRowFocus,
    onRowKey,
    rowMenu,
    dense = false,
    loading = false,
    skeletonRows = 5,
    empty,
    error,
    maxHeight,
    footer,
  } = props;
  const [focused, setActive] = useState(0);
  const currentIndex = currentId ? rows.findIndex((r) => rowId(r) === currentId) : -1;
  const active = currentIndex >= 0 ? currentIndex : Math.min(focused, Math.max(rows.length - 1, 0));
  const body = useRef<HTMLTableSectionElement>(null);
  const extra = (selectable ? 1 : 0) + (rowMenu ? 1 : 0);
  const span = columns.length + extra;

  const toggle = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    onSelectedChange?.(next);
  };
  const allIds = rows.map(rowId);
  const allSelected = allIds.length > 0 && allIds.every((id) => selected.has(id));
  const someSelected = !allSelected && allIds.some((id) => selected.has(id));

  const focusRow = (i: number) => {
    const clamped = Math.max(0, Math.min(rows.length - 1, i));
    setActive(clamped);
    body.current?.querySelectorAll<HTMLElement>("tr[data-row]")[clamped]?.focus();
  };

  const onKey = (e: KeyboardEvent<HTMLTableRowElement>, i: number, row: T) => {
    if (e.target !== e.currentTarget) return; // keys inside the row's controls
    if (!e.metaKey && !e.ctrlKey && !e.altKey && onRowKey?.(e, row)) {
      e.preventDefault();
      return;
    }
    const map: Record<string, () => void> = {
      ArrowDown: () => {
        focusRow(i + 1);
      },
      ArrowUp: () => {
        focusRow(i - 1);
      },
      Home: () => {
        focusRow(0);
      },
      End: () => {
        focusRow(rows.length - 1);
      },
      " ": () => {
        if (selectable) toggle(rowId(row));
        else onSpace?.(row);
      },
      Enter: () => {
        onActivate?.(row);
      },
    };
    const action = map[e.key];
    if (action) {
      e.preventDefault();
      action();
    }
  };

  const style = maxHeight ? ({ "--table-max-height": maxHeight } as CSSProperties) : undefined;
  let content: ReactNode;
  if (error) {
    content = (
      <tr>
        <td colSpan={span} className={styles.state}>
          {error}
        </td>
      </tr>
    );
  } else if (loading) {
    content = Array.from({ length: skeletonRows }, (_, r) => (
      <tr key={`s${String(r)}`} aria-hidden="true">
        {Array.from({ length: span }, (_, c) => (
          <td key={c} className={styles.td}>
            <Skeleton shape="text" width={c === 0 && selectable ? "var(--space-4)" : "70%"} />
          </td>
        ))}
      </tr>
    ));
  } else if (rows.length === 0) {
    content = (
      <tr>
        <td colSpan={span} className={styles.state}>
          {empty}
        </td>
      </tr>
    );
  } else {
    content = rows.map((row, i) => {
      const id = rowId(row);
      const isSelected = selected.has(id);
      return (
        <tr
          key={id}
          data-row
          role="row"
          aria-rowindex={i + 2}
          aria-selected={selectable ? isSelected : undefined}
          aria-current={currentId !== undefined && id === currentId ? true : undefined}
          tabIndex={i === active ? 0 : -1}
          className={[styles.row, onRowClick ? styles.clickable : ""].join(" ")}
          onClick={(e) => {
            const target = e.target as HTMLElement;
            if (target.closest("a, button, input, [role=checkbox], [role=menu]")) return;
            onRowClick?.(row);
          }}
          onFocus={(e) => {
            setActive(i);
            if (e.target === e.currentTarget && id !== currentId) onRowFocus?.(row);
          }}
          onKeyDown={(e) => {
            onKey(e, i, row);
          }}
          onDoubleClick={() => onActivate?.(row)}
        >
          {selectable ? (
            <td role="gridcell" className={`${styles.td} ${styles.select}`}>
              <Checkbox
                ariaLabel={`Select row ${String(i + 1)}`}
                checked={isSelected}
                tabIndex={-1}
                onChange={() => {
                  toggle(id);
                }}
              />
            </td>
          ) : null}
          {columns.map((c) => {
            const cell = c.render(row);
            return (
              <td
                key={c.key}
                role="gridcell"
                className={[styles.td, c.numeric ? styles.numeric : ""].join(" ")}
              >
                {c.truncate && c.text ? (
                  <Tooltip content={c.text(row)}>
                    <span className={styles.truncate}>{cell}</span>
                  </Tooltip>
                ) : (
                  cell
                )}
              </td>
            );
          })}
          {rowMenu ? (
            <td role="gridcell" className={`${styles.td} ${styles.menuCell}`}>
              <Menu
                label={`Actions for row ${String(i + 1)}`}
                items={rowMenu(row)}
                className={styles.menu ?? ""}
              />
            </td>
          ) : null}
        </tr>
      );
    });
  }

  return (
    <div className={[styles.wrap, dense ? styles.dense : ""].filter(Boolean).join(" ")}>
      <div className={styles.scroll} style={style}>
        <table
          className={styles.table}
          role="grid"
          aria-label={label}
          aria-multiselectable={selectable || undefined}
          aria-rowcount={rows.length + 1}
          aria-busy={loading || undefined}
        >
          <colgroup>
            {selectable ? <col className={styles.select} /> : null}
            {columns.map((c) => (
              <col key={c.key} style={c.width ? { width: c.width } : undefined} />
            ))}
            {rowMenu ? <col className={styles.menuCell} /> : null}
          </colgroup>
          <thead>
            <tr role="row" aria-rowindex={1}>
              {selectable ? (
                <th role="columnheader" className={styles.th}>
                  <Checkbox
                    ariaLabel="Select all rows"
                    checked={allSelected}
                    indeterminate={someSelected}
                    disabled={rows.length === 0 || loading}
                    onChange={() => onSelectedChange?.(allSelected ? new Set() : new Set(allIds))}
                  />
                </th>
              ) : null}
              {columns.map((c) => (
                <th
                  key={c.key}
                  role="columnheader"
                  scope="col"
                  className={[styles.th, c.numeric ? styles.right : ""].join(" ")}
                >
                  {c.hiddenHeader ? <span className="visually-hidden">{c.header}</span> : c.header}
                </th>
              ))}
              {rowMenu ? (
                <th role="columnheader" className={styles.th}>
                  <span className="visually-hidden">Actions</span>
                </th>
              ) : null}
            </tr>
          </thead>
          <tbody ref={body}>{content}</tbody>
        </table>
      </div>
      {footer}
    </div>
  );
}
