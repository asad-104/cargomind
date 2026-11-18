import styles from "./Shipments.module.css";

/** Marks data copied from a recorded dev-pass run by the seed script (AC-89). */
export function SyntheticTag() {
  return (
    <span className={styles.synthetic} title="Real recorded results for a synthetic dev bundle">
      Synthetic example
    </span>
  );
}
