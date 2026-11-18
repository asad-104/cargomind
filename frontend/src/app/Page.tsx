import { ViewTransition } from "react";
import type { ReactNode } from "react";
import { useLargeTitle, usePageTitle } from "../components/AppShell/shellContext";
import styles from "./Page.module.css";

/**
 * A working screen (macOS app language): large title that collapses into the toolbar.
 * `transitionName` pairs the title with an element of the same name on the previous screen
 * (a shared-element View Transition, e.g. shipment row → shipment detail header).
 */
export function Page({
  title,
  children,
  actions,
  subtitle,
  transitionName,
}: {
  title: string;
  children: ReactNode;
  actions?: ReactNode;
  subtitle?: ReactNode;
  transitionName?: string;
}) {
  usePageTitle(title);
  const largeTitle = useLargeTitle();
  const heading = (
    <h1 ref={largeTitle} className={styles.title}>
      {title}
    </h1>
  );
  return (
    <div className={styles.page}>
      <div className={styles.head}>
        <div className={styles.headText}>
          {transitionName ? (
            <ViewTransition name={transitionName} share="shared-title">
              {heading}
            </ViewTransition>
          ) : (
            heading
          )}
          {subtitle ? <div className={styles.subtitle}>{subtitle}</div> : null}
        </div>
        {actions ? <div className={styles.actions}>{actions}</div> : null}
      </div>
      {children}
    </div>
  );
}
