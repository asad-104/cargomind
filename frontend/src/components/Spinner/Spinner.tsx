import styles from "./Spinner.module.css";

/** Shown only while real work is in progress. Static under reduced motion. */
export function Spinner({ label = "Loading" }: { label?: string }) {
  return <span className={styles.spinner} role="status" aria-label={label} />;
}
