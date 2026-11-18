import type { ReactNode } from "react";
import { Link } from "react-router";
import styles from "./EmptyState.module.css";

export type Need = { icon: ReactNode; label: string; text: string; to: string };

export function EmptyState({
  icon,
  title,
  text,
  action,
  needs,
}: {
  icon: ReactNode;
  title: string;
  text: string;
  action?: ReactNode;
  needs?: Need[];
}) {
  return (
    <div className={styles.empty}>
      <span className={styles.icon} aria-hidden="true">
        {icon}
      </span>
      <h3 className={styles.title}>{title}</h3>
      <p className={styles.text}>{text}</p>
      {action}
      {needs && needs.length > 0 ? (
        <div className={styles.needs}>
          <span className={styles.needsTitle}>You may need</span>
          <div className={styles.grid}>
            {needs.map((n) => (
              <Link key={n.label} to={n.to} className={styles.needCard}>
                <span className={styles.needIcon} aria-hidden="true">
                  {n.icon}
                </span>
                <span className={styles.needLabel}>{n.label}</span>
                <span className={styles.needText}>{n.text}</span>
              </Link>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
