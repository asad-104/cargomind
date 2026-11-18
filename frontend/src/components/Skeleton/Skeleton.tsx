import styles from "./Skeleton.module.css";

type Props = {
  width?: string;
  height?: string;
  shape?: "block" | "text" | "circle";
  label?: string;
};

/** Width/height take token expressions, e.g. width="var(--size-panel)". */
export function Skeleton({ width = "100%", height, shape = "block", label }: Props) {
  return (
    <span
      className={[
        styles.skeleton,
        shape === "text" ? styles.text : "",
        shape === "circle" ? styles.circle : "",
      ]
        .filter(Boolean)
        .join(" ")}
      style={{ width, height }}
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
