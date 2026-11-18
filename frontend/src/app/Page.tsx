import type { ReactNode } from "react";
import { useLargeTitle, usePageTitle } from "../components/AppShell/shellContext";
import styles from "./Page.module.css";

/** A working screen (macOS app language): large title that collapses into the toolbar. */
export function Page({ title, children }: { title: string; children: ReactNode }) {
  usePageTitle(title);
  const largeTitle = useLargeTitle();
  return (
    <div className={styles.page}>
      <h1 ref={largeTitle} className={styles.title}>
        {title}
      </h1>
      {children}
    </div>
  );
}
