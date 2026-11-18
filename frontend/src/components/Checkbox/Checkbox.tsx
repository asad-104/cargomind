import { Check, Minus } from "lucide-react";
import { useEffect, useRef } from "react";
import type { InputHTMLAttributes } from "react";
import styles from "./Checkbox.module.css";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & {
  label?: string;
  /** Accessible name when no visible label is shown (e.g. table row selection). */
  ariaLabel?: string;
  indeterminate?: boolean;
  invalid?: boolean;
};

export function Checkbox({
  label,
  ariaLabel,
  indeterminate = false,
  invalid = false,
  disabled,
  className,
  ...rest
}: Props) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = indeterminate;
  }, [indeterminate]);
  return (
    <label
      className={[styles.root, disabled ? styles.disabled : "", className ?? ""]
        .filter(Boolean)
        .join(" ")}
    >
      <span className={styles.box}>
        <input
          ref={ref}
          type="checkbox"
          className={styles.input}
          disabled={disabled}
          aria-label={label ? undefined : ariaLabel}
          aria-invalid={invalid || undefined}
          {...rest}
        />
        <span className={styles.mark} aria-hidden="true">
          {indeterminate ? <Minus /> : <Check />}
        </span>
      </span>
      {label ? <span>{label}</span> : null}
    </label>
  );
}
