import { CircleHelp, ShieldCheck, Sparkles, UserCheck } from "lucide-react";
import type { ReactNode } from "react";
import styles from "./ValueKindTag.module.css";

export type ValueKind = "ai" | "validated" | "uncertain" | "human";

export const VALUE_KIND_META: Record<ValueKind, { label: string; icon: ReactNode; shape: string }> =
  {
    ai: { label: "AI-extracted", icon: <Sparkles />, shape: "dashed outline" },
    validated: { label: "Validated", icon: <ShieldCheck />, shape: "solid outline" },
    uncertain: { label: "Uncertain", icon: <CircleHelp />, shape: "dotted outline" },
    human: { label: "Human-confirmed", icon: <UserCheck />, shape: "filled" },
  };

export function ValueKindTag({ kind }: { kind: ValueKind }) {
  const meta = VALUE_KIND_META[kind];
  return (
    <span className={`${styles.tag} ${styles[kind]}`}>
      <span className={styles.icon} aria-hidden="true">
        {meta.icon}
      </span>
      {meta.label}
    </span>
  );
}
