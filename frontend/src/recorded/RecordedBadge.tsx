import { Link } from "react-router";
import styles from "./RecordedBadge.module.css";

/**
 * The visible label of the recorded demo (AC-49), in the toolbar of every screen. It links
 * to Settings, which says where the recorded data comes from (runs, model versions).
 */
export function RecordedBadge() {
  return (
    <Link
      to="/settings#recorded-demo"
      className={styles.badge}
      title="Recorded demo: real recorded outputs on synthetic documents, read-only. No model is called."
      data-recorded-label=""
    >
      <span className={styles.dot} aria-hidden="true" />
      Recorded demo
    </Link>
  );
}
