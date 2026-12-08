import { FileText, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { errorCode } from "../../api/client";
import { useDocumentRows } from "../../api/queries";
import type { DocumentRow } from "../../api/types";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { QuickLook } from "../../components/QuickLook/QuickLook";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Select } from "../../components/Select/Select";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { TextField } from "../../components/TextField/TextField";
import { Thumbnail } from "../../components/Thumbnail/Thumbnail";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { dateTime, pauseReason, plural, relativeTime } from "../home/format";
import { pageSrc } from "../inspection/DocumentPane";
import { Page } from "../Page";
import { docTypeLabel, documentBadge } from "../shipments/labels";
import styles from "./Worklists.module.css";

const STATUS_FILTERS: { id: string; label: string; statuses: string[] }[] = [
  { id: "all", label: "All", statuses: [] },
  { id: "processed", label: "Processed", statuses: ["processed"] },
  { id: "active", label: "In progress", statuses: ["uploaded", "queued", "processing"] },
  { id: "paused", label: "Paused", statuses: ["paused"] },
  { id: "failed", label: "Failed", statuses: ["failed", "rejected"] },
];

function reviewText(r: DocumentRow): string {
  const parts = [];
  if (r.pages_failed)
    parts.push(`${String(r.pages_failed)} ${plural(r.pages_failed, "page")} not read`);
  if (r.fields_uncertain) parts.push(`${String(r.fields_uncertain)} uncertain`);
  return parts.join(" · ") || "—";
}

const COLUMNS: Column<DocumentRow>[] = [
  {
    key: "thumb",
    header: "Page preview",
    hiddenHeader: true,
    width: "var(--size-control-lg)",
    render: (r) => (
      <Thumbnail
        size="xs"
        documentId={r.page_count ? r.id : null}
        label={`First page of ${r.original_filename}`}
      />
    ),
  },
  {
    key: "name",
    header: "Document",
    truncate: true,
    text: (r) => r.original_filename,
    render: (r) => <span className={styles.strong}>{r.original_filename}</span>,
  },
  {
    key: "shipment",
    header: "Shipment",
    width: "var(--size-col-status)",
    truncate: true,
    text: (r) => r.shipment_name,
    render: (r) => r.shipment_name,
  },
  {
    key: "type",
    header: "Type",
    width: "var(--size-col-docs)",
    truncate: true,
    text: (r) => docTypeLabel(r.doc_type),
    render: (r) => docTypeLabel(r.doc_type),
  },
  {
    key: "status",
    header: "Status",
    width: "var(--size-col-status)",
    render: (r) => {
      const b = documentBadge(r.status);
      const why = r.status === "paused" ? pauseReason(r.pause_reason) : r.failure_reason;
      const badge = <StatusBadge status={b.tone} label={b.label} dot />;
      return why ? (
        <Tooltip content={why}>
          <span className={styles.statusWhy}>{badge}</span>
        </Tooltip>
      ) : (
        badge
      );
    },
  },
  {
    key: "pages",
    header: "Pages",
    width: "var(--size-col-pages)",
    numeric: true,
    render: (r) => (r.page_count === null ? "—" : String(r.page_count)),
  },
  {
    key: "review",
    header: "Needs review",
    width: "var(--size-col-docs)",
    truncate: true,
    text: reviewText,
    render: (r) => (
      <span className={r.pages_failed ? styles.failedText : undefined}>{reviewText(r)}</span>
    ),
  },
  {
    key: "uploaded",
    header: "Uploaded",
    width: "var(--size-col-age)",
    render: (r) => (
      <time dateTime={r.created_at} title={dateTime(r.created_at)}>
        {relativeTime(r.created_at)}
      </time>
    ),
  },
];

/**
 * Every document across shipments (sidebar → Documents): status, type, pages and what
 * needs review, filtered by status and type, with search. Enter or click opens Document
 * Inspection; Space opens Quick Look of the pages.
 */
export function DocumentsPage() {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("all");
  const [docType, setDocType] = useState("");
  const [q, setQ] = useState("");
  const [look, setLook] = useState<{ row: DocumentRow; index: number } | null>(null);
  const statuses = STATUS_FILTERS.find((f) => f.id === statusFilter)?.statuses ?? [];
  const rows = useDocumentRows({ status: statuses, docType, q });
  const items = useMemo(() => rows.data?.items ?? [], [rows.data]);
  const counts = rows.data?.by_status;
  const types = rows.data?.by_type ?? {};
  const total = counts ? Object.values(counts).reduce((a, b) => a + b, 0) : undefined;
  const scopeEmpty = total === 0 && !q.trim();

  return (
    <Page
      title="Documents"
      subtitle={
        <span className={styles.subtitle}>
          {total === undefined
            ? " "
            : `${String(total)} ${plural(total, "document")} across all shipments`}
        </span>
      }
    >
      <div className={styles.tab}>
        <div className={styles.toolbar}>
          <SegmentedControl
            label="Status"
            value={statusFilter}
            onChange={setStatusFilter}
            items={STATUS_FILTERS.map((f) => ({
              id: f.id,
              label: f.label,
              count: counts
                ? (f.statuses.length ? f.statuses : Object.keys(counts))
                    .map((st) => counts[st] ?? 0)
                    .reduce((a, b) => a + b, 0)
                : null,
            }))}
          />
          <div className={styles.filter}>
            <Select
              label="Document type"
              hideLabel
              value={docType}
              onChange={(e) => {
                setDocType(e.target.value);
              }}
              options={[
                { value: "", label: "All types" },
                ...Object.entries(types).map(([t, n]) => ({
                  value: t,
                  label: `${t === "unclassified" ? "Not classified" : docTypeLabel(t)} (${String(n)})`,
                })),
              ]}
            />
          </div>
          <div className={styles.search}>
            <TextField
              label="Search documents"
              hideLabel
              placeholder="Search file or shipment name"
              icon={<Search />}
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
              }}
            />
          </div>
        </div>
        <Table
          label="Documents in all shipments"
          columns={COLUMNS}
          rows={items}
          rowId={(r) => r.id}
          dense
          loading={rows.isPending}
          skeletonRows={8}
          onActivate={(r) => {
            void navigate(`/shipments/${r.shipment_id}/documents/${r.id}`);
          }}
          onRowClick={(r) => {
            void navigate(`/shipments/${r.shipment_id}/documents/${r.id}`);
          }}
          onSpace={(r) => {
            if (r.page_count) setLook({ row: r, index: 0 });
          }}
          error={
            rows.isError ? (
              <ErrorState
                title="Documents could not be loaded"
                text="The CargoMind API did not answer. Uploaded files are safe."
                code={errorCode(rows.error)}
                onRetry={() => {
                  void rows.refetch();
                }}
                retrying={rows.isFetching}
              />
            ) : undefined
          }
          empty={
            <EmptyState
              icon={<FileText />}
              title={scopeEmpty ? "No documents yet" : "None match these filters"}
              text={
                scopeEmpty
                  ? "Documents appear here when you upload them to a shipment."
                  : "Try another status, type or search."
              }
            />
          }
        />
      </div>
      <QuickLook
        open={look !== null}
        onClose={() => {
          setLook(null);
        }}
        title={look?.row.original_filename ?? ""}
        pages={Array.from({ length: look?.row.page_count ?? 0 }, (_, i) => ({
          src: pageSrc(look?.row.id ?? "", i + 1, 1200),
          label: `Page ${String(i + 1)} of ${look?.row.original_filename ?? ""}`,
          aspect: 816 / 1056,
        }))}
        index={look?.index ?? 0}
        onIndex={(index) => {
          setLook((l) => (l ? { ...l, index } : l));
        }}
      />
    </Page>
  );
}
