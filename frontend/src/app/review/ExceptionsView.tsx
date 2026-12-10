import { CircleSlash, Search, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { errorCode } from "../../api/client";
import { useExceptionDetail, useExceptionRows, useReviewException } from "../../api/queries";
import type { ExceptionRow, ExceptionStatus } from "../../api/types";
import { Inspector } from "../../components/AppShell/shellContext";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Select } from "../../components/Select/Select";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { dateTime, relativeTime } from "../home/format";
import { useReviewer } from "../reviewer";
import { ExceptionInspector, allowed } from "./ExceptionInspector";
import type { TriageForm } from "./ExceptionInspector";
import {
  LIFECYCLE_ERRORS,
  SEVERITY,
  SOURCE_CHANGED_TEXT,
  exceptionBadge,
  fieldsLabel,
  kindLabel,
  severityBadge,
} from "./labels";
import { READ_ONLY_REASON, RECORDED } from "../../recorded/mode";
import styles from "./Review.module.css";
import { useMirroredParam } from "./useMirroredParam";

const STATUS_FILTERS: { id: string; label: string; statuses: ExceptionStatus[] }[] = [
  { id: "active", label: "Active", statuses: ["open", "in_review"] },
  { id: "open", label: "Open", statuses: ["open"] },
  { id: "in_review", label: "In review", statuses: ["in_review"] },
  { id: "closed", label: "Closed", statuses: ["resolved", "dismissed"] },
  { id: "all", label: "All", statuses: [] },
];

function columns(global: boolean): Column<ExceptionRow>[] {
  return [
    {
      key: "severity",
      header: "Severity",
      width: "var(--size-col-severity)",
      render: (r) => {
        const b = severityBadge(r.severity);
        return <StatusBadge status={b.tone} label={b.label} dot />;
      },
    },
    ...(global
      ? [
          {
            key: "shipment",
            header: "Shipment",
            width: "var(--size-col-status)",
            truncate: true,
            text: (r: ExceptionRow) => r.shipment_name,
            render: (r: ExceptionRow) => r.shipment_name,
          },
        ]
      : []),
    {
      // Field and type in one column (Mail-like: the subject, then a quieter label).
      key: "exception",
      header: "Field · type",
      width: "var(--size-col-docs)",
      truncate: true,
      text: (r) => `${fieldsLabel(r)} · ${kindLabel(r)}`,
      render: (r) => (
        <>
          <span className={styles.strong}>{fieldsLabel(r)}</span>{" "}
          <span className={styles.secondary}>{kindLabel(r)}</span>
        </>
      ),
    },
    {
      key: "documents",
      header: "Documents",
      width: "var(--size-col-docs)",
      truncate: true,
      text: (r) => r.documents.map((d) => d.filename).join(", ") || "—",
      render: (r) => r.documents.map((d) => d.filename).join(", ") || "—",
    },
    {
      key: "status",
      header: "Status",
      width: "var(--size-col-status)",
      render: (r) => {
        const b = exceptionBadge(r.status);
        const changed = r.source_changed && (r.status === "open" || r.status === "in_review");
        return (
          <span className={styles.statusCell}>
            {/* A fixed slot before the badge: a status change (wider or narrower badge)
                never moves the icon, and badges line up whether or not it is shown. */}
            {changed ? (
              <Tooltip content={SOURCE_CHANGED_TEXT}>
                <span className={styles.changed} data-testid="source-changed">
                  <CircleSlash aria-hidden="true" />
                  <span className="visually-hidden">{SOURCE_CHANGED_TEXT}</span>
                </span>
              </Tooltip>
            ) : (
              <span className={styles.changed} aria-hidden="true" />
            )}
            <StatusBadge status={b.tone} label={b.label} dot />
          </span>
        );
      },
    },
    {
      key: "age",
      header: "Age",
      width: "var(--size-col-age)",
      render: (r) => (
        <time dateTime={r.created_at} title={dateTime(r.created_at)}>
          {relativeTime(r.created_at)}
        </time>
      ),
    },
  ];
}

/**
 * Exceptions for one shipment (its tab) or all of them (the Exceptions page): a dense list
 * with severity and status filters (and search when global), the selected exception in the
 * inspector, and keyboard triage: ↑ ↓ move, Enter opens, S starts review, R resolves,
 * D dismisses. Every change is one user action through the existing endpoint.
 */
export function ExceptionsView({ shipmentId }: { shipmentId?: string }) {
  const global = shipmentId === undefined;
  const toast = useToast();
  const reviewer = useReviewer();
  const [statusFilter, setStatusFilter] = useState("active");
  const [severity, setSeverity] = useState("");
  const [q, setQ] = useState("");
  const statuses = STATUS_FILTERS.find((f) => f.id === statusFilter)?.statuses ?? [];
  const rows = useExceptionRows({ shipmentId, status: statuses, severity, q });
  const [selected, setSelected] = useMirroredParam("exception");
  const [open, setOpen] = useState(selected !== null);
  const [form, setForm] = useState<TriageForm>(null);
  const start = useReviewException();
  const items = useMemo(() => rows.data?.items ?? [], [rows.data]);
  const listed = items.find((r) => r.id === selected) ?? null;
  // A linked exception outside the current filter (e.g. a closed one under "Active") is
  // still shown in the inspector, from its own detail.
  const linked = useExceptionDetail(listed || !selected ? null : selected);
  const current = listed ?? linked.data ?? null;
  const lastIndex = useRef(0);
  const acted = useRef(false);
  const wrap = useRef<HTMLDivElement>(null);

  // When an action here moves the selected exception out of the filtered list (e.g. it was
  // resolved under "Active"), select the one that took its place, as Mail does after
  // archiving.
  useEffect(() => {
    if (!rows.data || rows.isPlaceholderData) return;
    const at = items.findIndex((r) => r.id === selected);
    if (at >= 0) {
      lastIndex.current = at;
      return;
    }
    if (selected === null || !acted.current) return;
    acted.current = false;
    const next = items[Math.min(lastIndex.current, items.length - 1)];
    setSelected(next ? next.id : null);
    if (next) return;
    setOpen(false);
    // The last row in view was closed, so there is no row to keep focus on. Rather than letting
    // focus fall to <body>, put it on the selected status filter, where the user can choose
    // Closed or All next. Only when focus was in the list or lost, as in focusRow.
    requestAnimationFrame(() => {
      const at = document.activeElement;
      if (at && at !== document.body && !wrap.current?.contains(at)) return;
      wrap.current?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]')?.focus();
    });
  }, [items, rows.data, rows.isPlaceholderData, selected, setSelected]);

  const focusRow = () => {
    acted.current = true;
    requestAnimationFrame(() => {
      // Only when focus is still in the list (or was lost): if the user has already moved on,
      // e.g. pressed R and is typing the note, this must not pull focus back to the row.
      const at = document.activeElement;
      if (at && at !== document.body && !wrap.current?.contains(at)) return;
      wrap.current?.querySelector<HTMLElement>('tr[data-row][tabindex="0"]')?.focus();
    });
  };

  const onRowKey = (e: KeyboardEvent<HTMLTableRowElement>, r: ExceptionRow): boolean => {
    const key = e.key.toLowerCase();
    if (key !== "s" && key !== "r" && key !== "d") return false;
    setSelected(r.id);
    setOpen(true);
    if (key === "s") {
      if (r.status !== "open") {
        toast.show({
          tone: "info",
          title: "Already started",
          text: `This exception is ${exceptionBadge(r.status).label.toLowerCase()}.`,
        });
        return true;
      }
      if (RECORDED) {
        toast.show({ tone: "info", title: "Read-only", text: READ_ONLY_REASON });
        return true;
      }
      if (!reviewer) {
        toast.show({
          tone: "info",
          title: "Enter your name to review",
          text: "It is recorded with every action and kept in this browser.",
        });
        return true;
      }
      start.mutate(
        { id: r.id, shipmentId: r.shipment_id, body: { reviewer, status: "in_review" } },
        {
          onSuccess: () => {
            toast.show({ tone: "success", title: "Exception in review", text: r.title });
          },
          onError: (error) => {
            toast.show({
              tone: "error",
              title: "Not saved",
              text: LIFECYCLE_ERRORS[(error as { code?: string }).code ?? ""] ?? error.message,
            });
          },
        },
      );
      return true;
    }
    const action = key === "r" ? "resolve" : "dismiss";
    if (allowed(r.status).includes(action)) setForm({ action, id: r.id });
    else {
      toast.show({
        tone: "info",
        title: r.status === "open" ? "Start review first" : "Already closed",
        text:
          r.status === "open"
            ? "Press S to move it to In review; then resolve or dismiss it."
            : "Reopen it from the inspector (a note is required) to change it again.",
      });
    }
    return true;
  };

  const counts = rows.data?.counts;
  const scopeEmpty = counts && Object.values(counts.status).every((n) => n === 0);
  const empty = scopeEmpty ? (
    <EmptyState
      icon={<TriangleAlert />}
      title="No exceptions"
      text={
        global
          ? "No shipment has exceptions. They appear here when validation or reconciliation finds a problem."
          : "Nothing needs attention for this shipment: validation and reconciliation raised no exceptions."
      }
    />
  ) : (
    <EmptyState
      icon={<TriangleAlert />}
      title="None match these filters"
      text={
        statusFilter === "active"
          ? "Every exception here is resolved or dismissed. Choose Closed or All to see them."
          : "Try another status, severity or search."
      }
    />
  );

  return (
    <div className={styles.tab} ref={wrap}>
      <div className={styles.toolbar}>
        <SegmentedControl
          label="Status"
          value={statusFilter}
          onChange={setStatusFilter}
          items={STATUS_FILTERS.map((f) => ({
            id: f.id,
            label: f.label,
            count: counts
              ? (f.statuses.length ? f.statuses : (Object.keys(counts.status) as ExceptionStatus[]))
                  .map((st) => counts.status[st])
                  .reduce((a, b) => a + b, 0)
              : null,
          }))}
        />
        <div className={styles.severity}>
          <Select
            label="Severity"
            hideLabel
            value={severity}
            onChange={(e) => {
              setSeverity(e.target.value);
            }}
            options={[
              { value: "", label: "All severities" },
              ...Object.entries(SEVERITY).map(([id, b]) => ({
                value: id,
                label: `${b.label}${counts ? ` (${String(counts.severity[id] ?? 0)})` : ""}`,
              })),
            ]}
          />
        </div>
        {global ? (
          <div className={styles.search}>
            <TextField
              label="Search exceptions"
              hideLabel
              placeholder="Search field, rule, document or shipment"
              icon={<Search />}
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
              }}
            />
          </div>
        ) : null}
      </div>
      <Table
        label={global ? "Exceptions in all shipments" : "Exceptions in this shipment"}
        columns={columns(global)}
        rows={items}
        rowId={(r) => r.id}
        dense
        loading={rows.isPending}
        skeletonRows={8}
        currentId={selected}
        onRowFocus={(r) => {
          setSelected(r.id);
        }}
        onRowClick={(r) => {
          setSelected(r.id);
          setOpen(true);
        }}
        onActivate={(r) => {
          setSelected(r.id);
          setOpen(true);
        }}
        onRowKey={onRowKey}
        error={
          rows.isError ? (
            <ErrorState
              title="Exceptions could not be loaded"
              text="The CargoMind API did not answer. Your data is unchanged."
              code={errorCode(rows.error)}
              onRetry={() => {
                void rows.refetch();
              }}
              retrying={rows.isFetching}
            />
          ) : undefined
        }
        empty={empty}
      />
      <Inspector
        open={open && current !== null}
        title="Exception"
        onClose={() => {
          setOpen(false);
        }}
      >
        {current ? (
          <ExceptionInspector
            key={current.id}
            row={current}
            mode={form?.id === current.id ? form.action : null}
            onMode={(action) => {
              setForm(action ? { action, id: current.id } : null);
            }}
            onDone={focusRow}
            showShipment={global}
          />
        ) : null}
      </Inspector>
    </div>
  );
}
