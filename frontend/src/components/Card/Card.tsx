import type { HTMLAttributes, ReactNode } from "react";
import styles from "./Card.module.css";

type Level = 1 | 2 | 3 | "outlined";

export function Surface({
  level = 1,
  className,
  ...rest
}: HTMLAttributes<HTMLDivElement> & { level?: Level }) {
  const levelClass = level === "outlined" ? styles.outlined : styles[`level${level}`];
  return (
    <div
      className={[styles.surface, levelClass, className ?? ""].filter(Boolean).join(" ")}
      {...rest}
    />
  );
}

type CardProps = HTMLAttributes<HTMLDivElement> & {
  title?: string;
  actions?: ReactNode;
  level?: Level;
};

export function Card({ title, actions, level = 2, children, className, ...rest }: CardProps) {
  return (
    <Surface
      level={level}
      className={[styles.card, className ?? ""].filter(Boolean).join(" ")}
      {...rest}
    >
      {title || actions ? (
        <div className={styles.header}>
          {title ? <h3 className={styles.title}>{title}</h3> : <span />}
          {actions}
        </div>
      ) : null}
      {children}
    </Surface>
  );
}

export const cardStyles = styles;
