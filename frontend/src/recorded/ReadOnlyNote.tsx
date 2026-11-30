import { Lock } from "lucide-react";
import { READ_ONLY_REASON } from "./mode";
import styles from "./ReadOnlyNote.module.css";

/** The one-line explanation next to a write action disabled in the recorded demo (AC-49). */
export function ReadOnlyNote() {
  return (
    <p className={styles.note} data-read-only-note="">
      <Lock aria-hidden="true" />
      {READ_ONLY_REASON}
    </p>
  );
}
