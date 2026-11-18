import { useState } from "react";
import styles from "./Count.module.css";

/**
 * A number that animates only when the real value changes (never on first render, so it
 * never counts up on load): the new value settles in from below.
 */
export function Count({ value, format }: { value: number; format?: (n: number) => string }) {
  const [shown, setShown] = useState(value);
  const [changed, setChanged] = useState(false);
  if (value !== shown) {
    setShown(value);
    setChanged(true);
  }
  const text = format ? format(value) : value.toLocaleString("en-US");
  return (
    <span className={styles.count}>
      <span key={value} className={changed ? styles.tick : undefined}>
        {text}
      </span>
    </span>
  );
}
