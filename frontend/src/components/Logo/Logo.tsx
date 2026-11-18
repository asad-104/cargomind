import styles from "./Logo.module.css";

/**
 * The CargoMind mark (original): a rounded app tile with three stacked cargo containers;
 * the middle one is shorter and followed by a tick: verified cargo data. Colours come from
 * tokens (accent tile, on-accent glyph), so it follows the theme. Geometry on a 24-unit grid.
 */
export function LogoMark({ label }: { label?: string }) {
  return (
    <svg
      className={styles.mark}
      viewBox="0 0 24 24"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <rect className={styles.tile} x="0" y="0" width="24" height="24" rx="6" />
      <g className={styles.glyph}>
        <rect x="5" y="5.5" width="14" height="3.5" rx="1" />
        <rect x="5" y="10.25" width="7" height="3.5" rx="1" />
        <rect x="5" y="15" width="14" height="3.5" rx="1" />
      </g>
      <path className={styles.tick} d="M13.6 12.1 l1.7 1.7 l3.3 -3.5" />
    </svg>
  );
}
