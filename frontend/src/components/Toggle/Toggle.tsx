import { useId } from "react";
import styles from "./Toggle.module.css";

type Props = {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
  hideLabel?: boolean;
  "data-demo"?: string;
};

export function Toggle({
  checked,
  onChange,
  label,
  disabled = false,
  hideLabel = false,
  ...rest
}: Props) {
  const id = useId();
  return (
    <span className={[styles.root, disabled ? styles.disabled : ""].filter(Boolean).join(" ")}>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={hideLabel ? label : undefined}
        aria-labelledby={hideLabel ? undefined : `${id}-label`}
        disabled={disabled}
        className={styles.track}
        onClick={() => {
          onChange(!checked);
        }}
        {...rest}
      >
        <span className={styles.thumb} />
      </button>
      {hideLabel ? null : (
        <span
          id={`${id}-label`}
          onClick={() => {
            if (!disabled) onChange(!checked);
          }}
        >
          {label}
        </span>
      )}
    </span>
  );
}
