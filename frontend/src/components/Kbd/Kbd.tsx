import styles from "./Kbd.module.css";

const NAMES: Record<string, string> = {
  "⌘": "Command",
  "⇧": "Shift",
  "⌥": "Option",
  "↵": "Enter",
  Esc: "Escape",
};

/**
 * Keyboard shortcut keys, e.g. <Kbd keys={["⌘", "K"]} />. Screen readers hear the spelled
 * names ("Command K") from visually hidden text; the glyphs are hidden from them. An
 * `aria-label` on a plain span is not allowed (axe aria-prohibited-attr). `decorative`: the
 * shortcut is announced another way (e.g. `aria-keyshortcuts` on the control).
 */
export function Kbd({ keys, decorative = false }: { keys: string[]; decorative?: boolean }) {
  return (
    <span className={styles.group} aria-hidden={decorative || undefined}>
      {decorative ? null : (
        <span className="visually-hidden">{keys.map((k) => NAMES[k] ?? k).join(" ")}</span>
      )}
      {keys.map((k) => (
        <kbd key={k} className={styles.kbd} aria-hidden="true">
          {k}
        </kbd>
      ))}
    </span>
  );
}
