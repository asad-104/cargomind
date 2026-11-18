import { ChevronDown } from "lucide-react";
import { useId } from "react";
import type { SelectHTMLAttributes } from "react";
import fieldStyles from "../TextField/TextField.module.css";
import styles from "./Select.module.css";

type Props = SelectHTMLAttributes<HTMLSelectElement> & {
  label: string;
  options: { value: string; label: string }[];
  hint?: string;
  error?: string;
  hideLabel?: boolean;
};

/** Native select: full keyboard and screen-reader support, styled to the tokens. */
export function Select({ label, options, hint, error, hideLabel = false, id, ...rest }: Props) {
  const auto = useId();
  const selectId = id ?? auto;
  return (
    <div className={fieldStyles.field}>
      <label htmlFor={selectId} className={hideLabel ? "visually-hidden" : fieldStyles.label}>
        {label}
      </label>
      <div className={styles.control}>
        <select
          id={selectId}
          className={styles.select}
          aria-invalid={error ? true : undefined}
          aria-describedby={`${selectId}-hint`}
          {...rest}
        >
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <span className={styles.chevron} aria-hidden="true">
          <ChevronDown />
        </span>
      </div>
      <span id={`${selectId}-hint`} className={fieldStyles.hint}>
        {error ? <span className={fieldStyles.error}>{error}</span> : hint}
      </span>
    </div>
  );
}
