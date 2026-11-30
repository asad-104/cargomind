import { CheckCircle2, Clock, FileUp, TriangleAlert } from "lucide-react";
import { useRef, useState } from "react";
import type { DragEvent } from "react";
import { useUploadDocument } from "../../api/queries";
import { Button } from "../../components/Button/Button";
import { Spinner } from "../../components/Spinner/Spinner";
import { useToast } from "../../components/Toast/Toast";
import { failureText, uploadErrorText } from "./labels";
import { RECORDED } from "../../recorded/mode";
import { ReadOnlyNote } from "../../recorded/ReadOnlyNote";
import styles from "./Shipments.module.css";

type Item = {
  id: number;
  name: string;
  state: "waiting" | "uploading" | "added" | "rejected";
  title?: string;
  text?: string;
};

/**
 * Drag-and-drop or choose files. Each file is sent to the real upload endpoint, one at a
 * time; its line shows what the API answered (added, or why not, in plain words). The type
 * is checked by the API from the file's content, so nothing is filtered here first.
 */
export function UploadZone({ shipmentId }: { shipmentId: string }) {
  const upload = useUploadDocument(shipmentId);
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [items, setItems] = useState<Item[]>([]);
  const next = useRef(1);
  const busy = useRef(Promise.resolve());

  const patch = (id: number, change: Partial<Item>) => {
    setItems((all) => all.map((i) => (i.id === id ? { ...i, ...change } : i)));
  };

  const send = (files: File[]) => {
    if (RECORDED) return; // read-only demo: nothing is uploaded
    const queued = files.map((f) => ({ file: f, id: next.current++ }));
    setItems((all) => [
      ...queued.map(({ file, id }) => ({ id, name: file.name, state: "waiting" as const })),
      ...all,
    ]);
    for (const { file, id } of queued) {
      busy.current = busy.current.then(async () => {
        patch(id, { state: "uploading" });
        try {
          const doc = await upload.mutateAsync(file);
          if (doc.status === "failed") {
            const text = failureText(doc.failure_reason);
            patch(id, {
              state: "rejected",
              title: `${file.name} was stored but cannot be read`,
              text,
            });
            toast.show({ tone: "error", title: "Document cannot be read", text: file.name });
          } else {
            patch(id, {
              state: "added",
              title: `${file.name} added`,
              text: "Queued for processing.",
            });
            toast.show({ tone: "success", title: "Document uploaded", text: file.name });
          }
        } catch (error) {
          const message = uploadErrorText(file.name, error);
          patch(id, { state: "rejected", ...message });
          toast.show({ tone: "error", title: message.title });
        }
      });
    }
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setOver(false);
    if (RECORDED) return;
    const files = Array.from(e.dataTransfer.files);
    if (files.length) send(files);
  };

  return (
    <div className={styles.upload}>
      <div
        className={styles.drop}
        data-over={over || undefined}
        data-testid="drop-zone"
        data-disabled={RECORDED || undefined}
        onDragEnter={(e) => {
          e.preventDefault();
          if (!RECORDED) setOver(true);
        }}
        onDragOver={(e) => {
          e.preventDefault();
          e.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
        }}
        onDrop={onDrop}
      >
        <span className={styles.dropIcon} aria-hidden="true">
          <FileUp />
        </span>
        <div className={styles.dropText}>
          <strong>{over ? "Drop to upload" : "Drop documents here"}</strong>
          {RECORDED ? (
            <ReadOnlyNote />
          ) : (
            <span className={styles.secondary}>
              PDF, PNG or JPEG · checked from the file content
            </span>
          )}
        </div>
        <Button
          size="sm"
          variant="secondary"
          disabled={RECORDED}
          onClick={() => {
            input.current?.click();
          }}
        >
          Choose files…
        </Button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          aria-label="Choose documents to upload"
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = "";
            if (files.length) send(files);
          }}
        />
      </div>
      {items.length ? (
        <ul className={styles.uploads} aria-label="Uploads" aria-live="polite">
          {items.slice(0, 8).map((item) => (
            <li key={item.id} className={styles.uploadItem} data-state={item.state}>
              <span className={styles.uploadIcon} aria-hidden="true">
                {item.state === "added" ? (
                  <CheckCircle2 />
                ) : item.state === "rejected" ? (
                  <TriangleAlert />
                ) : item.state === "uploading" ? (
                  <Spinner label="Uploading" />
                ) : (
                  <Clock />
                )}
              </span>
              <span className={styles.uploadText}>
                <span className={styles.uploadTitle}>
                  {item.title ??
                    (item.state === "uploading"
                      ? `Uploading ${item.name}`
                      : `Waiting: ${item.name}`)}
                </span>
                {/* Both lines exist from the start, so the API's answer never shifts the list. */}
                <span className={styles.secondary}>
                  {item.text ??
                    (item.state === "uploading"
                      ? "Checking the file…"
                      : "Waiting for the previous upload.")}
                </span>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
