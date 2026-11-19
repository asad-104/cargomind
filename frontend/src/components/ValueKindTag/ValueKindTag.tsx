import { CircleHelp, ShieldCheck, Sparkles, UserCheck } from "lucide-react";
import type { ReactNode } from "react";
import styles from "./ValueKindTag.module.css";

export type ValueKind = "ai" | "validated" | "uncertain" | "human";

export const VALUE_KIND_META: Record<
  ValueKind,
  { label: string; short: string; icon: ReactNode; shape: string }
> = {
  ai: { label: "AI-extracted", short: "AI", icon: <Sparkles />, shape: "dashed outline" },
  validated: {
    label: "Validated",
    short: "Validated",
    icon: <ShieldCheck />,
    shape: "solid outline",
  },
  uncertain: {
    label: "Uncertain",
    short: "Uncertain",
    icon: <CircleHelp />,
    shape: "dotted outline",
  },
  human: { label: "Human-confirmed", short: "Human", icon: <UserCheck />, shape: "filled" },
};

/** `compact` shows a short label for narrow places (side-by-side cards); the shape and
    icon still tell the kinds apart, and the full name stays the accessible name. */
export function ValueKindTag({ kind, compact = false }: { kind: ValueKind; compact?: boolean }) {
  const meta = VALUE_KIND_META[kind];
  return (
    <span className={`${styles.tag} ${styles[kind]}`} {...(compact ? { title: meta.label } : {})}>
      <span className={styles.icon} aria-hidden="true">
        {meta.icon}
      </span>
      {compact ? (
        <>
          <span aria-hidden="true">{meta.short}</span>
          <span className="visually-hidden">{meta.label}</span>
        </>
      ) : (
        meta.label
      )}
    </span>
  );
}
