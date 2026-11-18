import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { Spinner } from "../Spinner/Spinner";
import styles from "./IconButton.module.css";

type Props = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label"> & {
  /** Required: every icon-only control has an accessible name. */
  label: string;
  icon: ReactNode;
  size?: "sm" | "md";
  loading?: boolean;
  ref?: Ref<HTMLButtonElement>;
};

export function IconButton({
  label,
  icon,
  size = "md",
  loading = false,
  className,
  type = "button",
  disabled,
  ...rest
}: Props) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={[styles.iconButton, size === "sm" ? styles.sm : "", className ?? ""]
        .filter(Boolean)
        .join(" ")}
      disabled={disabled === true || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? (
        <Spinner label={label} />
      ) : (
        <span aria-hidden="true" style={{ display: "contents" }}>
          {icon}
        </span>
      )}
    </button>
  );
}
