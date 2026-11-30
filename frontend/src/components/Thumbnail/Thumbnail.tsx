import { FileText } from "lucide-react";
import { useState } from "react";
import { apiUrl } from "../../api/client";
import styles from "./Thumbnail.module.css";

/**
 * A real page thumbnail from GET /documents/{id}/pages/{n}/thumbnail. The frame has a fixed
 * size and paper aspect ratio, so nothing shifts while the image loads (lazy, async decode);
 * it fades in on load. If the page cannot be rendered, a neutral document icon is shown.
 */
export function Thumbnail({
  documentId,
  page = 1,
  label,
  size = "sm",
  src,
}: {
  documentId: string | null;
  page?: number;
  label: string;
  size?: "xs" | "sm" | "md";
  /** Gallery only: show a local image instead of the API thumbnail. */
  src?: string;
}) {
  const [state, setState] = useState<"loading" | "loaded" | "failed">("loading");
  return (
    <span
      className={[styles.frame, size === "sm" ? "" : styles[size]].filter(Boolean).join(" ")}
      data-state={documentId ? state : "failed"}
    >
      {documentId && state !== "failed" ? (
        <img
          className={styles.image}
          src={src ?? apiUrl(`/documents/${documentId}/pages/${String(page)}/thumbnail`)}
          alt={label}
          loading="lazy"
          decoding="async"
          onLoad={() => {
            setState("loaded");
          }}
          onError={() => {
            setState("failed");
          }}
        />
      ) : (
        <FileText className={styles.fallback} aria-label={label} role="img" />
      )}
    </span>
  );
}
