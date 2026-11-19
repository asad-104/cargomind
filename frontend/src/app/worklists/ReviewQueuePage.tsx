import { ArrowUpRight, ClipboardCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorCode } from "../../api/client";
import { useReviewQueue } from "../../api/queries";
import type { QueueItem, QueueKind } from "../../api/types";
import { Inspector } from "../../components/AppShell/shellContext";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Kbd } from "../../components/Kbd/Kbd";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { dateTime, plural, relativeTime } from "../home/format";
import { Page } from "../Page";
import { severityBadge } from "../review/labels";
import { useMirroredParam } from "../review/useMirroredParam";
import { QUEUE_KINDS, queueHref, queueKind, queueSubject } from "./labels";
import styles from "./Worklists.module.css";

const COLUMNS: Column<QueueItem>[] = [
  {
    key: "kind",
    header: "Needs",
    width: "var(--size-col-docs)",
    render: (i) => {
      const k = queueKind(i.kind);
      return <StatusBadge status={k.tone} label={k.label} dot />;
    },
  },
  {
    key: "subject",
    header: "Field or page",
    truncate: true,
    text: (i) => `${queueSubject(i)}${i.reason ? ` · ${i.reason}` : ""}`,
    render: (i) => (
      <>
        <span className={styles.strong}>{queueSubject(i)}</span>{" "}
        {i.reason ? <span className={styles.secondary}>{i.reason}</span> : null}
      </>
    ),
  },
  {
    key: "document",
    header: "Document",
    width: "var(--size-col-docs)",
    truncate: true,
    text: (i) => `${i.document_name ?? "—"}${i.page ? ` · p. ${String(i.page)}` : ""}`,
    render: (i) => `${i.document_name ?? "—"}${i.page ? ` · p. ${String(i.page)}` : ""}`,
  },
  {
    key: "shipment",
    header: "Shipment",
    width: "var(--size-col-status)",
    truncate: true,
    text: (i) => i.shipment_name ?? "—",
    render: (i) => i.shipment_name ?? "—",
  },
  {
    key: "severity",
    header: "Severity",
    width: "var(--size-col-severity)",
    render: (i) => {
      if (!i.severity) return <span className={styles.secondary}>—</span>;
      const b = severityBadge(i.severity);
      return <StatusBadge status={b.tone} label={b.label} dot />;
    },
  },
  {
    key: "age",
    header: "Age",
    width: "var(--size-col-age)",
    render: (i) => (
      <time dateTime={i.created_at} title={dateTime(i.created_at)}>
        {relativeTime(i.created_at)}
      </time>
    ),
  },
];

function QueueInspector({ item }: { item: QueueItem }) {
  const k = queueKind(item.kind);
  const href = queueHref(item);
  return (
    <div className={styles.inspector}>
      <StatusBadge status={k.tone} label={k.label} dot />
      <h2 className={styles.inspectorTitle}>{queueSubject(item)}</h2>
      <p className={styles.secondary}>{k.hint}</p>
      <dl className={styles.facts}>
        <dt>Shipment</dt>
        <dd>{item.shipment_name ?? "—"}</dd>
        <dt>Document</dt>
        <dd>{item.document_name ?? "—"}</dd>
        <dt>Page</dt>
        <dd>{item.page ?? "—"}</dd>
        {item.reason ? (
          <>
            <dt>Why</dt>
            <dd>{item.reason}</dd>
          </>
        ) : null}
      </dl>
      {href ? (
        <Link className={styles.primaryLink} to={href}>
          Open in Inspection
          <ArrowUpRight aria-hidden="true" />
        </Link>
      ) : null}
      <p className={styles.keyHelp}>
        <Kbd keys={["↵"]} /> opens it; <Kbd keys={["↑"]} /> <Kbd keys={["↓"]} /> move through the
        queue.
      </p>
    </div>
  );
}

/**
 * Everything that needs a person, across shipments, most urgent first (AC-99): pages not
 * read, AI proposals next to human-confirmed values, comparisons that need review and
 * uncertain values. ↑ ↓ move, Enter opens Inspection at that field (or page). Nothing is
 * resolved from here; the work happens in Inspection with its evidence.
 */
export function ReviewQueuePage() {
  const navigate = useNavigate();
  const [kind, setKind] = useState<QueueKind | "">("");
  const queue = useReviewQueue({ kind });
  const items = useMemo(() => queue.data?.items ?? [], [queue.data]);
  const counts = queue.data?.counts;
  const total = queue.data?.counts_total;
  const [selected, setSelected] = useMirroredParam("item");
  const current = items.find((i) => i.id === selected) ?? null;

  const open = (item: QueueItem) => {
    const href = queueHref(item);
    if (href) void navigate(href);
  };

  return (
    <Page
      title="Review queue"
      subtitle={
        <span className={styles.subtitle}>
          {total === undefined
            ? " "
            : total === 0
              ? "Nothing needs a person right now"
              : `${String(total)} ${plural(total, "item")} need a person, most urgent first`}
        </span>
      }
    >
      <div className={styles.tab}>
        <div className={styles.toolbar}>
          <SegmentedControl
            label="Show"
            value={kind || "all"}
            onChange={(v) => {
              setKind(v === "all" ? "" : (v as QueueKind));
            }}
            items={[
              { id: "all", label: "All", count: total ?? null },
              ...QUEUE_KINDS.map((k) => ({
                id: k.id,
                label: k.label,
                count: counts ? counts[k.id] : null,
              })),
            ]}
          />
        </div>
        <Table
          label="Review queue"
          columns={COLUMNS}
          rows={items}
          rowId={(i) => i.id}
          dense
          loading={queue.isPending}
          skeletonRows={8}
          currentId={current ? current.id : null}
          onRowFocus={(i) => {
            setSelected(i.id);
          }}
          onRowClick={(i) => {
            setSelected(i.id);
          }}
          onActivate={open}
          error={
            queue.isError ? (
              <ErrorState
                title="The review queue could not be loaded"
                text="The CargoMind API did not answer. Your data is unchanged."
                code={errorCode(queue.error)}
                onRetry={() => {
                  void queue.refetch();
                }}
                retrying={queue.isFetching}
              />
            ) : undefined
          }
          empty={
            <EmptyState
              icon={<ClipboardCheck />}
              title={total === 0 ? "Nothing to review" : "Nothing of this kind"}
              text={
                total === 0
                  ? "Uncertain values, AI proposals, comparisons that need review and pages that were not read appear here."
                  : "Choose All to see everything that needs a person."
              }
            />
          }
        />
      </div>
      <Inspector
        open={current !== null}
        title="Review item"
        onClose={() => {
          setSelected(null);
        }}
      >
        {current ? <QueueInspector key={current.id} item={current} /> : null}
      </Inspector>
    </Page>
  );
}
