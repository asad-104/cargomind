import { Link } from "react-router";
import { Tooltip } from "../Tooltip/Tooltip";
import styles from "./Breadcrumb.module.css";

export type Crumb = { label: string; to?: string };

export function Breadcrumb({ items }: { items: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className={styles.list}>
        {items.map((item, i) => {
          const last = i === items.length - 1;
          return (
            <li key={`${item.label}-${i}`} className={styles.item}>
              {last ? (
                <Tooltip content={item.label}>
                  <span className={styles.current} aria-current="page">
                    {item.label}
                  </span>
                </Tooltip>
              ) : !item.to ? (
                <span className={styles.current}>{item.label}</span>
              ) : (
                <Tooltip content={item.label}>
                  <Link className={styles.link} to={item.to}>
                    {item.label}
                  </Link>
                </Tooltip>
              )}
              {last ? null : (
                <span className={styles.sep} aria-hidden="true">
                  /
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
