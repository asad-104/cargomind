import { CheckCircle2, Info, TriangleAlert, X } from "lucide-react";
import { createPortal } from "react-dom";
import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { durationMs } from "../../motion/motion";
import { usePresence } from "../../motion/usePresence";
import { IconButton } from "../IconButton/IconButton";
import styles from "./Toast.module.css";

export type ToastTone = "info" | "success" | "error";
export type ToastData = { id: number; title: string; text?: string; tone: ToastTone };
type Ctx = { show: (t: Omit<ToastData, "id">) => void; dismiss: (id: number) => void };

const ToastContext = createContext<Ctx | null>(null);
const ICONS: Record<ToastTone, ReactNode> = {
  info: <Info />,
  success: <CheckCircle2 />,
  error: <TriangleAlert />,
};
/** Reading time before auto-dismiss (not a motion duration). */
const AUTO_DISMISS_MS = 5000;

export function ToastItem({
  toast,
  onDismiss,
  open = true,
}: {
  toast: ToastData;
  onDismiss: () => void;
  open?: boolean;
}) {
  const { mounted, state } = usePresence(open, "duration-emphasized");
  if (!mounted) return null;
  return (
    <div
      className={styles.toast}
      data-state={state}
      role={toast.tone === "error" ? "alert" : "status"}
    >
      <span className={styles.icon} data-tone={toast.tone} aria-hidden="true">
        {ICONS[toast.tone]}
      </span>
      <div>
        <div className={styles.title}>{toast.title}</div>
        {toast.text ? <div className={styles.text}>{toast.text}</div> : null}
      </div>
      <IconButton
        size="sm"
        label="Dismiss notification"
        icon={<X />}
        className={styles.close}
        onClick={onDismiss}
      />
    </div>
  );
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<(ToastData & { open: boolean })[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => {
    setToasts((all) => all.map((t) => (t.id === id ? { ...t, open: false } : t)));
    window.setTimeout(() => {
      setToasts((all) => all.filter((t) => t.id !== id));
    }, durationMs("duration-emphasized"));
  }, []);
  const show = useCallback(
    (t: Omit<ToastData, "id">) => {
      const id = next.current++;
      setToasts((all) => [...all.slice(-2), { ...t, id, open: true }]);
      window.setTimeout(() => {
        dismiss(id);
      }, AUTO_DISMISS_MS);
    },
    [dismiss],
  );
  const value = useMemo(() => ({ show, dismiss }), [show, dismiss]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      {createPortal(
        <div className={styles.region} aria-live="polite">
          {toasts.map((t) => (
            <ToastItem
              key={t.id}
              toast={t}
              open={t.open}
              onDismiss={() => {
                dismiss(t.id);
              }}
            />
          ))}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  );
}

export function useToast(): Ctx {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast outside ToastProvider");
  return ctx;
}

export const toastStyles = styles;
