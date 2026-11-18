import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "../Button/Button";
import styles from "./ErrorState.module.css";

/** A real error with the API's code and a retry; never hides the failure. */
export function ErrorState({
  title,
  text,
  code,
  onRetry,
  retrying = false,
}: {
  title: string;
  text: string;
  code?: string | undefined;
  onRetry?: () => void;
  retrying?: boolean;
}) {
  return (
    <div className={styles.error} role="alert">
      <span className={styles.icon} aria-hidden="true">
        <AlertTriangle />
      </span>
      <h3 className={styles.title}>{title}</h3>
      <p className={styles.text}>{text}</p>
      {code ? <code className={styles.code}>{code}</code> : null}
      {onRetry ? (
        <Button variant="secondary" icon={<RotateCw />} onClick={onRetry} loading={retrying}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}
