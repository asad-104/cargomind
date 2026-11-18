import type { ReactNode } from "react";
import styles from "./Gallery.module.css";

export function Section({
  id,
  title,
  lede,
  children,
}: {
  id: string;
  title: string;
  lede: string;
  children: ReactNode;
}) {
  return (
    <section id={id} className={styles.section} aria-labelledby={`${id}-h`} data-section={id}>
      <div className={styles.sectionHead}>
        <h2 id={`${id}-h`} className={styles.h2}>
          {title}
        </h2>
        <p className={styles.lede}>{lede}</p>
      </div>
      {children}
    </section>
  );
}

export function Group({
  title,
  wide = false,
  children,
}: {
  title: string;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <div className={styles.group}>
      <h3 className={styles.h3}>{title}</h3>
      <div className={[styles.states, wide ? styles.wide : ""].filter(Boolean).join(" ")}>
        {children}
      </div>
    </div>
  );
}

export function State({ label, children }: { label: string; children?: ReactNode }) {
  return (
    <div className={styles.state}>
      <span className={styles.stateLabel}>{label}</span>
      {children ?? <span className={styles.na}>not applicable</span>}
    </div>
  );
}

export function DemoLabel({
  children = "Demo data — fake values for layout only",
}: {
  children?: ReactNode;
}) {
  return <span className={styles.demo}>{children}</span>;
}

export const galleryStyles = styles;
