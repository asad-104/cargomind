import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import styles from "./KpiCard.module.css";

type Props = {
  label: string;
  value: number | null;
  format?: (n: number) => string;
  delta?: number;
  hint?: string;
  tint?: "sky" | "lavender" | "none";
  loading?: boolean;
  error?: string;
};

/** No gradients; the value animates only when real data changes (never on first render). */
export function KpiCard({
  label,
  value,
  format = (n) => n.toLocaleString("en-US"),
  delta,
  hint,
  tint = "none",
  loading = false,
  error,
}: Props) {
  const previous = useRef(value);
  const [changed, setChanged] = useState(0);
  useEffect(() => {
    if (previous.current !== null && value !== null && previous.current !== value) {
      setChanged((c) => c + 1);
    }
    previous.current = value;
  }, [value]);
  const deltaIcon =
    delta === undefined ? null : delta > 0 ? (
      <ArrowUpRight />
    ) : delta < 0 ? (
      <ArrowDownRight />
    ) : (
      <Minus />
    );
  return (
    <div
      className={[styles.kpi, tint === "none" ? "" : styles[tint]].filter(Boolean).join(" ")}
      aria-busy={loading || undefined}
    >
      <span className={styles.label}>{label}</span>
      <div className={styles.row}>
        {loading ? (
          <span className={styles.skeleton} aria-label="Loading" />
        ) : error ? (
          <span className={styles.errorText}>{error}</span>
        ) : (
          <span key={changed} className={`${styles.value} ${changed ? styles.changed : ""}`}>
            {value === null ? "—" : format(value)}
          </span>
        )}
        {delta !== undefined && !loading && !error ? (
          <span className={styles.delta}>
            {delta > 0 ? "+" : ""}
            {delta.toFixed(1)}%<span aria-hidden="true">{deltaIcon}</span>
          </span>
        ) : null}
      </div>
      {hint ? <span className={styles.hint}>{hint}</span> : null}
    </div>
  );
}
