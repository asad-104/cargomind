import { FileText, PauseCircle } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { QuickLook } from "../../components/QuickLook/QuickLook";
import { pageSrc } from "../inspection/DocumentPane";
import { errorCode } from "../../api/client";
import { useShipmentDocuments, useShipmentQueue } from "../../api/queries";
import type { DocumentDetail, QueueDocument, ShipmentQueue } from "../../api/types";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { Thumbnail } from "../../components/Thumbnail/Thumbnail";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { dateTime, plural, relativeTime } from "../home/format";
import {
  docTypeLabel,
  documentBadge,
  failureText,
  pauseExplanation,
  untilText,
  waitText,
} from "./labels";
import styles from "./Shipments.module.css";
import { UploadZone } from "./UploadZone";

export type Row = { doc: DocumentDetail; queue: QueueDocument | undefined };

const ACTIVE = new Set(["uploaded", "queued", "processing", "paused"]);

/** What the API says about this document's place in the queue, in plain words. */
function Progress({ row, queue }: { row: Row; queue: ShipmentQueue | undefined }) {
  const q = row.queue;
  const status = q?.document_status ?? row.doc.status;
  if (status === "failed") {
    return (
      <span className={styles.secondary}>
        {failureText(row.doc.failure_reason ?? q?.error_code ?? null)}
      </span>
    );
  }
  if (status === "paused") {
    const why = pauseExplanation(q?.pause_reason ?? null);
    return (
      <Tooltip content={why.text}>
        <span className={styles.progress}>
          {why.title}
          {q?.resume_at ? (
            <>
              {" · resumes "}
              <time dateTime={q.resume_at} title={dateTime(q.resume_at)}>
                {untilText(q.resume_at)}
              </time>
            </>
          ) : (
            " · no resume time"
          )}
        </span>
      </Tooltip>
    );
  }
  if (status === "queued" || status === "processing" || status === "uploaded") {
    const place =
      status === "processing"
        ? "Processing now"
        : q?.position
          ? `Position ${String(q.position)} in queue`
          : "Waiting";
    const blocked = queue?.blocked_reason ? pauseExplanation(queue.blocked_reason).title : null;
    const wait =
      q?.estimated_wait_seconds != null ? `ready in ${waitText(q.estimated_wait_seconds)}` : null;
    return (
      <Tooltip
        content={
          blocked
            ? pauseExplanation(queue?.blocked_reason ?? null).text
            : wait
              ? `Estimate from the model's limits (${String(queue?.model.requests_per_minute ?? "?")} requests per minute): ${queue?.basis ?? ""}.`
              : "Waiting for the worker."
        }
      >
        <span className={styles.progress}>
          {place}
          {blocked ? ` · ${blocked}` : wait ? ` · ${wait}` : ""}
        </span>
      </Tooltip>
    );
  }
  return (
    <span className={styles.secondary}>
      {row.doc.classification_method === "model"
        ? "Classified by the model"
        : "Classified by rules"}
    </span>
  );
}

/** One always-present line summarising the queue from the API (so it never shifts). */
function QueueLine({ rows, queue }: { rows: Row[]; queue: ShipmentQueue | undefined }) {
  const status = (r: Row) => r.queue?.document_status ?? r.doc.status;
  const count = (k: string) => rows.filter((r) => status(r) === k).length;
  const waiting = count("queued") + count("uploaded");
  const processing = count("processing");
  const paused = rows.filter((r) => status(r) === "paused");
  const failed = count("failed");
  const reason = paused[0]?.queue?.pause_reason ?? (waiting ? queue?.blocked_reason : null) ?? null;
  const parts: string[] = [];
  if (processing) parts.push(`${String(processing)} processing`);
  if (waiting) parts.push(`${String(waiting)} waiting`);
  if (paused.length) parts.push(`${String(paused.length)} paused`);
  if (failed) parts.push(`${String(failed)} failed`);
  const text = !queue
    ? ""
    : rows.length === 0
      ? "No documents in this shipment yet."
      : parts.length === 0
        ? `All ${String(rows.length)} ${plural(rows.length, "document")} processed.`
        : `${parts.join(" · ")}.`;
  const why = reason ? pauseExplanation(reason) : null;
  return (
    <div
      className={styles.queueLine}
      data-tone={why ? "paused" : undefined}
      role="status"
      aria-live="polite"
      data-testid="queue-line"
    >
      {why ? (
        <span className={styles.noticeIcon} aria-hidden="true">
          <PauseCircle />
        </span>
      ) : null}
      <span>
        {text}
        {why ? (
          <>
            {" "}
            <strong>{why.title}.</strong> {why.text}
          </>
        ) : null}
      </span>
    </div>
  );
}

const columnsFor = (queue: ShipmentQueue | undefined, thumbnails: boolean): Column<Row>[] => [
  {
    key: "thumb",
    header: "Page preview",
    hiddenHeader: true,
    width: "var(--size-control-lg)",
    render: (r) => (
      <Thumbnail
        size="xs"
        documentId={thumbnails ? r.doc.id : null}
        label={`Page 1 of ${r.doc.original_filename}`}
      />
    ),
  },
  {
    key: "name",
    header: "Document",
    truncate: true,
    text: (r) => r.doc.original_filename,
    render: (r) => (
      <span className={styles.docName}>
        <span className={styles.docFile}>{r.doc.original_filename}</span>
        <span className={styles.secondary}>{docTypeLabel(r.doc.doc_type)}</span>
      </span>
    ),
  },
  {
    key: "pages",
    header: "Pages",
    width: "var(--size-col-pages)",
    numeric: true,
    render: (r) => r.doc.page_count ?? "—",
  },
  {
    key: "status",
    header: "Status",
    width: "var(--size-col-status)",
    render: (r) => {
      const status = r.queue?.document_status ?? r.doc.status;
      const b = documentBadge(status);
      return (
        <span key={status} className={styles.statusSwap} data-testid="doc-status">
          <StatusBadge status={b.tone} label={b.label} dot />
        </span>
      );
    },
  },
  {
    key: "progress",
    header: "Progress",
    truncate: false,
    render: (r) => <Progress row={r} queue={queue} />,
  },
  {
    key: "added",
    header: "Added",
    width: "var(--size-col-time)",
    render: (r) => (
      <time dateTime={r.doc.created_at} title={dateTime(r.doc.created_at)}>
        {relativeTime(r.doc.created_at)}
      </time>
    ),
  },
];

/** The documents table with live status (also shown in the /design gallery with demo rows). */
export function DocumentsTable({
  rows,
  queue,
  thumbnails = true,
  table,
  onOpen,
  onQuickLook,
}: {
  rows: Row[];
  queue: ShipmentQueue | undefined;
  thumbnails?: boolean;
  table?: { loading?: boolean; error?: ReactNode; empty?: ReactNode };
  onOpen?: (row: Row) => void;
  onQuickLook?: (row: Row) => void;
}) {
  return (
    <>
      <QueueLine rows={rows} queue={queue} />
      <Table
        label="Documents"
        columns={columnsFor(queue, thumbnails)}
        rows={rows}
        rowId={(r) => r.doc.id}
        loading={table?.loading ?? false}
        skeletonRows={3}
        error={table?.error}
        empty={table?.empty}
        {...(onOpen ? { onActivate: onOpen, onRowClick: onOpen } : {})}
        {...(onQuickLook ? { onSpace: onQuickLook } : {})}
      />
    </>
  );
}

export function DocumentsTab({ shipmentId }: { shipmentId: string }) {
  const navigate = useNavigate();
  const [look, setLook] = useState<{ row: Row; index: number } | null>(null);
  const queue = useShipmentQueue(shipmentId);
  const active = queue.data?.documents.some((d) => ACTIVE.has(d.document_status)) ?? false;
  const shipment = useShipmentDocuments(shipmentId, active);
  const byId = new Map(queue.data?.documents.map((d) => [d.document_id, d]));
  const rows: Row[] = (shipment.data?.documents ?? []).map((doc) => ({
    doc,
    queue: byId.get(doc.id),
  }));

  const failed = shipment.isError || queue.isError;
  return (
    <div className={styles.tab}>
      <UploadZone shipmentId={shipmentId} />
      <DocumentsTable
        rows={rows}
        queue={queue.data}
        onOpen={(r) => {
          void navigate(`/shipments/${shipmentId}/documents/${r.doc.id}`);
        }}
        onQuickLook={(r) => {
          setLook({ row: r, index: 0 });
        }}
        table={{
          loading: shipment.isPending,
          error: failed ? (
            <ErrorState
              title="Documents could not be loaded"
              text="The CargoMind API did not answer. Uploaded files are safe."
              code={errorCode(shipment.error ?? queue.error)}
              onRetry={() => {
                void shipment.refetch();
                void queue.refetch();
              }}
              retrying={shipment.isFetching}
            />
          ) : undefined,
          empty: (
            <EmptyState
              icon={<FileText />}
              title="No documents yet"
              text="Drop the shipment's invoice, packing list, bill of lading and other papers above. Each one is checked, stored and queued for processing."
            />
          ),
        }}
      />
      <QuickLook
        open={look !== null}
        onClose={() => {
          setLook(null);
        }}
        title={look?.row.doc.original_filename ?? ""}
        pages={Array.from({ length: look?.row.doc.page_count ?? 0 }, (_, i) => ({
          src: pageSrc(look?.row.doc.id ?? "", i + 1, 1200),
          label: `Page ${String(i + 1)} of ${look?.row.doc.original_filename ?? ""}`,
          aspect: 816 / 1056,
        }))}
        index={look?.index ?? 0}
        onIndex={(index) => {
          setLook((l) => (l ? { ...l, index } : l));
        }}
      />
    </div>
  );
}
