import styles from "./Shipments.module.css";

/** Marks data copied from a recorded evaluation run by the seed or recorded-demo export
 * script (AC-89): real recorded outputs on a synthetic bundle. */
export function SyntheticTag() {
  return (
    <span
      className={styles.synthetic}
      title="Real recorded results for a synthetic evaluation bundle"
    >
      Synthetic example
    </span>
  );
}

/** Marks the seed script's failure fixture: one page was failed by a fake model's unusable
 * output (the other values are recorded dev-pass results). Never real model behaviour. */
export function SimulatedFailureTag() {
  return (
    <span
      className={styles.synthetic}
      title="A seed-script fixture: one page was failed on purpose by a fake model's unusable output"
    >
      Simulated failure (fixture)
    </span>
  );
}
