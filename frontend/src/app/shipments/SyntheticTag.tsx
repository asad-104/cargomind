import styles from "./Shipments.module.css";

/** Marks data copied from a recorded dev-pass run by the seed script (AC-89). */
export function SyntheticTag() {
  return (
    <span className={styles.synthetic} title="Real recorded results for a synthetic dev bundle">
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
