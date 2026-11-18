import styles from "./Kbd.module.css";

const NAMES: Record<string, string> = {
  "⌘": "Command",
  "⇧": "Shift",
  "⌥": "Option",
  "↵": "Enter",
  Esc: "Escape",
};

/** Keyboard shortcut keys, e.g. <Kbd keys={["⌘", "K"]} />. */
export function Kbd({ keys }: { keys: string[] }) {
  return (
    <span className={styles.group} aria-label={keys.map((k) => NAMES[k] ?? k).join(" ")}>
      {keys.map((k) => (
        <kbd key={k} className={styles.kbd} aria-hidden="true">
          {k}
        </kbd>
      ))}
    </span>
  );
}
