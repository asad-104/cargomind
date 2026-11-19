import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { Spinner } from "../Spinner/Spinner";
import styles from "./Button.module.css";

export type ButtonVariant = "primary" | "contrast" | "secondary" | "ghost" | "danger";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  /** lg: hero and page-level calls to action (44px pill, 16px label). */
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
  /** For menus and dialogs that return focus to the button. */
  ref?: Ref<HTMLButtonElement>;
};

/** Loading keeps the button's width (label hidden, not removed): no layout shift. */
export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  icon,
  children,
  className,
  disabled,
  type = "button",
  ...rest
}: Props) {
  const classes = [
    styles.button,
    styles[variant],
    size === "sm" ? styles.sm : size === "lg" ? styles.lg : "",
    loading ? styles.loading : "",
    className ?? "",
  ];
  return (
    <button
      type={type}
      className={classes.filter(Boolean).join(" ")}
      disabled={disabled === true || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      <span className={styles.label}>
        {icon ? (
          <span className={styles.icon} aria-hidden="true">
            {icon}
          </span>
        ) : null}
        {children}
      </span>
      {loading ? (
        <span className={styles.spinner}>
          <Spinner />
        </span>
      ) : null}
    </button>
  );
}
