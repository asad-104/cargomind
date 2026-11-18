import { AlertTriangle, Check, CheckCheck, Eye, Pause, Sparkles, UserCheck, X } from "lucide-react";
import type { ReactNode } from "react";
import type { Status } from "../../tokens/tokens";
import styles from "./StatusBadge.module.css";

/** Status is always icon + text (never colour alone). */
export const STATUS_META: Record<Status, { label: string; icon: ReactNode }> = {
  extracted: { label: "Extracted", icon: <Sparkles /> },
  validated: { label: "Validated", icon: <Check /> },
  review: { label: "Needs review", icon: <Eye /> },
  mismatch: { label: "Mismatch", icon: <X /> },
  resolved: { label: "Resolved", icon: <CheckCheck /> },
  confirmed: { label: "Human-confirmed", icon: <UserCheck /> },
  failed: { label: "Failed", icon: <AlertTriangle /> },
  paused: { label: "Paused", icon: <Pause /> },
};

export function StatusBadge({
  status,
  label,
  dot = false,
}: {
  status: Status;
  label?: string;
  dot?: boolean;
}) {
  const meta = STATUS_META[status];
  return (
    <span className={`${styles.badge} ${styles[status]}`}>
      {dot ? (
        <span className={styles.dot} aria-hidden="true" />
      ) : (
        <span className={styles.icon} aria-hidden="true">
          {meta.icon}
        </span>
      )}
      {label ?? meta.label}
    </span>
  );
}
