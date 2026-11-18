import type { ButtonHTMLAttributes } from "react";
import { Tooltip } from "../Tooltip/Tooltip";
import { ValueKindTag } from "../ValueKindTag/ValueKindTag";
import type { ValueKind } from "../ValueKindTag/ValueKindTag";
import styles from "./FieldCard.module.css";

type Props = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "value"> & {
  label: string;
  value: string | null;
  kind: ValueKind;
  page?: number;
  selected?: boolean;
  dense?: boolean;
  loading?: boolean;
  error?: string;
};

/** Value truncates with a tooltip; never overflows. */
export function FieldCard({
  label,
  value,
  kind,
  page,
  selected = false,
  dense = false,
  loading = false,
  error,
  className,
  ...rest
}: Props) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-busy={loading || undefined}
      className={[
        styles.card,
        dense ? styles.dense : "",
        error ? styles.error : "",
        className ?? "",
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    >
      <span className={styles.head}>
        <span className={styles.label}>
          {label}
          {page !== undefined ? <span className={styles.page}> · p. {page}</span> : null}
        </span>
        <span className={styles.tag}>
          <ValueKindTag kind={kind} />
        </span>
      </span>
      {loading ? (
        <span className={`${styles.valueRow} ${styles.skeleton}`} aria-label="Loading value" />
      ) : error ? (
        <span className={`${styles.valueRow} ${styles.value} ${styles.errorText}`}>{error}</span>
      ) : value === null ? (
        <span className={`${styles.valueRow} ${styles.value} ${styles.empty}`}>
          Not on this page
        </span>
      ) : (
        <span className={styles.valueRow}>
          <Tooltip content={value}>
            <span className={styles.value}>{value}</span>
          </Tooltip>
        </span>
      )}
    </button>
  );
}
