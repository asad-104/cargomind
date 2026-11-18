import { AlertCircle } from "lucide-react";
import { useId } from "react";
import type { InputHTMLAttributes, ReactNode } from "react";
import { Spinner } from "../Spinner/Spinner";
import styles from "./TextField.module.css";

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: string;
  error?: string;
  icon?: ReactNode;
  loading?: boolean;
  hideLabel?: boolean;
};

/** Hint/error line is always reserved, so validation never shifts the layout. */
export function TextField({
  label,
  hint,
  error,
  icon,
  loading = false,
  hideLabel = false,
  id,
  className,
  ...rest
}: Props) {
  const auto = useId();
  const inputId = id ?? auto;
  const describedBy = `${inputId}-hint`;
  return (
    <div
      className={[styles.field, icon ? styles.withIcon : "", className ?? ""]
        .filter(Boolean)
        .join(" ")}
    >
      <label htmlFor={inputId} className={hideLabel ? "visually-hidden" : styles.label}>
        {label}
      </label>
      <div className={styles.control}>
        {icon ? (
          <span className={styles.icon} aria-hidden="true">
            {icon}
          </span>
        ) : null}
        <input
          id={inputId}
          className={styles.input}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy}
          aria-busy={loading || undefined}
          {...rest}
        />
        {loading ? (
          <span className={styles.spinner}>
            <Spinner />
          </span>
        ) : null}
      </div>
      <span id={describedBy} className={styles.hint}>
        {error ? (
          <span className={styles.error}>
            <AlertCircle aria-hidden="true" />
            {error}
          </span>
        ) : (
          hint
        )}
      </span>
    </div>
  );
}
