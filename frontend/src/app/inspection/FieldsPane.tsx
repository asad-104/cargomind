import { ChevronRight, FileWarning } from "lucide-react";
import { useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import type { Field, PageInfo } from "../../api/types";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import { KIND_TAG, fieldLabel, validationBadge, worstReconciliation } from "./fieldModel";
import type { Grouped } from "./fieldModel";
import styles from "./Inspection.module.css";

export const fieldDomId = (id: string) => `field-${id}`;

function display(f: Field): string | null {
  return f.value;
}

function rawVsNormalized(f: Field): string {
  const parts = [`Raw: ${f.raw_value ?? "—"}`, `Normalized: ${f.normalized_value ?? "—"}`];
  if (f.human_value !== null) parts.push(`Human value: ${f.human_value}`);
  return parts.join(" · ");
}

function FieldButton({
  field,
  selected,
  tabStop,
  onSelect,
  children,
  className,
}: {
  field: Field;
  selected: boolean;
  /** The pane's single tab stop: the selected field, or the first one. */
  tabStop: boolean;
  onSelect: (f: Field) => void;
  children: ReactNode;
  className: string;
}) {
  return (
    <button
      type="button"
      id={fieldDomId(field.id)}
      data-field={field.id}
      tabIndex={tabStop ? 0 : -1}
      aria-current={selected || undefined}
      className={className}
      onClick={() => {
        onSelect(field);
      }}
      onFocus={() => {
        if (!selected) onSelect(field);
      }}
    >
      {children}
    </button>
  );
}

function FieldRow({
  field,
  selected,
  tabStop,
  onSelect,
}: {
  field: Field;
  selected: boolean;
  tabStop: boolean;
  onSelect: (f: Field) => void;
}) {
  const [open, setOpen] = useState(false);
  const value = display(field);
  const validation = validationBadge(field.validation_status);
  const rec = worstReconciliation(field);
  return (
    <div className={styles.fieldItem} data-open={open || undefined}>
      <FieldButton
        field={field}
        selected={selected}
        tabStop={tabStop}
        onSelect={onSelect}
        className={styles.fieldRow ?? ""}
      >
        <span className={styles.fieldLabel}>{fieldLabel(field.field_path)}</span>
        <span className={styles.fieldKind}>
          {value !== null ? <ValueKindTag kind={KIND_TAG[field.value_kind]} /> : null}
        </span>
        <Tooltip content={value === null ? "Not stated on this page" : rawVsNormalized(field)}>
          <span
            className={value === null ? `${styles.fieldValue} ${styles.muted}` : styles.fieldValue}
          >
            {value ?? "Not stated"}
          </span>
        </Tooltip>
        <span className={styles.fieldBadges}>
          {validation ? (
            <StatusBadge status={validation.tone} label={validation.label} dot />
          ) : null}
          {rec ? <StatusBadge status={rec.tone} label={rec.label} dot /> : null}
        </span>
      </FieldButton>
      {value !== null ? (
        <button
          type="button"
          tabIndex={-1}
          className={styles.expand}
          aria-label={`${open ? "Hide" : "Show"} raw and normalized values: ${fieldLabel(field.field_path)}`}
          aria-expanded={open}
          onClick={() => {
            setOpen((o) => !o);
          }}
        >
          <ChevronRight />
        </button>
      ) : null}
      {open ? (
        <dl className={styles.rawNorm}>
          <dt>Raw</dt>
          <dd>{field.raw_value ?? "—"}</dd>
          <dt>Normalized</dt>
          <dd>{field.normalized_value ?? "—"}</dd>
          {field.human_value !== null ? (
            <>
              <dt>Human value</dt>
              <dd>{field.human_value}</dd>
            </>
          ) : null}
        </dl>
      ) : null}
    </div>
  );
}

/** "unit_price" → "Unit price": sentence case like every other header. */
const humanizeColumn = (c: string) => {
  const words = c.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};
const COLUMN_LABELS: Record<string, string> = {
  description: "Description",
  quantity: "Quantity",
  unit_price: "Unit price",
  line_total: "Line total",
  gross_weight: "Gross weight",
  net_weight: "Net weight",
  package_count: "Packages",
};

/**
 * The middle pane: fields grouped like the document, line items as a dense table. One tab
 * stop; arrows or j/k move, Enter opens the evidence, C confirms, E edits (handled by the
 * screen through `onKey`).
 */
export function FieldsPane({
  grouped,
  pages,
  selectedId,
  loading,
  empty,
  header,
  meta,
  onSelect,
  onKey,
}: {
  grouped: Grouped | null;
  pages: PageInfo[] | undefined;
  selectedId: string | null;
  loading: boolean;
  empty: ReactNode;
  header: ReactNode;
  meta: ReactNode;
  onSelect: (f: Field) => void;
  onKey: (e: KeyboardEvent<HTMLDivElement>) => void;
}) {
  const failed = (pages ?? []).filter((p) => p.failure);
  const firstId = grouped?.order[0]?.id ?? null;
  const tabTarget = selectedId ?? firstId;
  return (
    <section className={styles.fieldsPane} aria-label="Extracted fields">
      <div className={styles.paneBar}>{header}</div>
      <div className={styles.fieldsScroll} onKeyDown={onKey} data-testid="fields">
        {meta}
        {failed.map((p) => (
          <div key={p.page} className={styles.failedNotice} role="note">
            <span className={styles.noticeIcon} aria-hidden="true">
              <FileWarning />
            </span>
            <span>
              <strong>Not read — extraction failed on page {p.page}.</strong>{" "}
              <span className={styles.muted}>
                Its fields are owned by the page-failure exception ({p.failure?.status}).{" "}
                {p.failure?.explanation}
              </span>
            </span>
          </div>
        ))}
        {loading ? (
          <div className={styles.group}>
            {Array.from({ length: 9 }, (_, i) => (
              <div key={i} className={styles.skeletonRow} aria-hidden="true">
                <Skeleton shape="text" width="35%" />
                <Skeleton shape="text" width="40%" />
              </div>
            ))}
          </div>
        ) : !grouped || grouped.order.length === 0 ? (
          empty
        ) : (
          <>
            {grouped.groups.map((g) => (
              <div key={g.id} className={styles.group} role="group" aria-label={g.title}>
                <h2 className={styles.groupTitle}>{g.title}</h2>
                {g.fields.map((f) => (
                  <FieldRow
                    key={f.id}
                    field={f}
                    selected={f.id === selectedId}
                    tabStop={f.id === tabTarget}
                    onSelect={onSelect}
                  />
                ))}
              </div>
            ))}
            {grouped.lines.rows.length ? (
              <div className={styles.group} role="group" aria-label="Line items">
                <h2 className={styles.groupTitle}>Line items</h2>
                <table className={styles.lines}>
                  <thead>
                    <tr>
                      <th className={styles.lineNo}>#</th>
                      {grouped.lines.columns.map((c) => (
                        <th
                          key={c}
                          className={c === "description" ? undefined : styles.numericHead}
                        >
                          {COLUMN_LABELS[c] ?? humanizeColumn(c)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {grouped.lines.rows.map((row) => (
                      <tr key={row.index}>
                        <td className={styles.lineNo}>{row.index + 1}</td>
                        {grouped.lines.columns.map((c) => {
                          const f = row.cells[c];
                          return (
                            <td
                              key={c}
                              className={c === "description" ? undefined : styles.numeric}
                            >
                              {f ? (
                                <FieldButton
                                  field={f}
                                  selected={f.id === selectedId}
                                  tabStop={f.id === tabTarget}
                                  onSelect={onSelect}
                                  className={`${styles.cell} ${styles[`kind_${f.value_kind}`] ?? ""}`}
                                >
                                  <Tooltip
                                    content={f.value === null ? "Not stated" : rawVsNormalized(f)}
                                  >
                                    <span className={styles.cellValue}>{f.value ?? "—"}</span>
                                  </Tooltip>
                                </FieldButton>
                              ) : (
                                <span className={styles.muted}>—</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className={styles.legend}>
                  Cell outlines show the value kind: dashed AI-extracted, solid validated, dotted
                  uncertain, filled human-confirmed. Select a cell for its evidence.
                </p>
              </div>
            ) : null}
          </>
        )}
      </div>
    </section>
  );
}
