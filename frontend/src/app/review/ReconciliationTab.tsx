import { GitCompareArrows } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { errorCode } from "../../api/client";
import { useReconciliationMatrix } from "../../api/queries";
import type { MatrixCell, MatrixDocument, MatrixRow } from "../../api/types";
import { Inspector } from "../../components/AppShell/shellContext";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { plural } from "../home/format";
import { PairView, displayNormalized } from "./Evidence";
import { REC_STATUS, canonicalLabel, recBadge } from "./labels";
import styles from "./Review.module.css";
import { useMirroredParam } from "./useMirroredParam";

const KIND_WORDS: Record<string, string> = {
  ai_extracted: "AI-extracted",
  validated: "Validated",
  uncertain: "Uncertain",
  human_confirmed: "Human-confirmed",
};

function cellTip(doc: MatrixDocument, cell: MatrixCell | undefined): string {
  if (!cell) return `${doc.filename}: not compared on this document.`;
  if (cell.state === "missing") return `${doc.filename}: ${cell.reason ?? "not stated"}.`;
  if (cell.state === "not_comparable")
    return `${doc.filename}: ${cell.reason ?? "not comparable"}.`;
  const ev = cell.evidence;
  if (!ev) return doc.filename;
  const parts = [
    `${doc.filename} · page ${String(ev.page)}`,
    KIND_WORDS[ev.value_kind] ?? ev.value_kind,
    ev.excerpt_verified ? "excerpt verified" : "excerpt not verified",
  ];
  if (ev.raw_value !== null && ev.raw_value !== (ev.normalized_value ?? ev.value)) {
    parts.push(`as written: ${ev.raw_value}`);
  }
  return parts.join(" · ");
}

function Cell({ doc, cell }: { doc: MatrixDocument; cell: MatrixCell | undefined }) {
  let text: string;
  let tone: string | undefined;
  if (!cell) {
    text = "—";
    tone = "absent";
  } else if (cell.state === "missing") {
    text = "Not stated";
    tone = "missing";
  } else if (cell.state === "not_comparable") {
    const page = /page (\d+)/.exec(cell.reason ?? "")?.[1];
    text = page ? `Not read · p. ${page}` : "Not read";
    tone = "failed";
  } else {
    const ev = cell.evidence;
    text =
      ev?.human_value ??
      (ev ? displayNormalized(ev.field_path, ev.normalized_value) : null) ??
      ev?.value ??
      "—";
    tone = ev?.value_kind;
  }
  return (
    <Tooltip content={cellTip(doc, cell)}>
      <span className={styles.cell} data-tone={tone}>
        {text}
      </span>
    </Tooltip>
  );
}

function RowInspector({
  row,
  documents,
  shipmentId,
}: {
  row: MatrixRow;
  documents: MatrixDocument[];
  shipmentId: string;
}) {
  const names = Object.fromEntries(documents.map((d) => [d.id, d.filename]));
  // Within a status (the API lists the worst first), pairs read in filename order, not in
  // the order of their internal document IDs.
  const pairName = (p: MatrixRow["pairs"][number]) =>
    [names[p.document_a_id] ?? "", names[p.document_b_id] ?? ""].sort().join(" ");
  const ordered = row.pairs
    .map((p, i) => ({ p, i }))
    .sort((x, y) =>
      x.p.status === y.p.status ? pairName(x.p).localeCompare(pairName(y.p)) : x.i - y.i,
    )
    .map(({ p }) => p);
  const problems = ordered.filter((p) => p.status !== "match");
  const matches = ordered.filter((p) => p.status === "match");
  const badge = recBadge(row.status);
  const summary = Object.entries(row.counts)
    .filter(([, n]) => n > 0)
    .map(([s, n]) => `${String(n)} ${(REC_STATUS[s]?.label ?? s).toLowerCase()}`)
    .join(" · ");
  return (
    <div className={styles.inspector}>
      <div className={styles.inspHead}>
        <span className={styles.inspValue}>{canonicalLabel(row.canonical_field)}</span>
        <StatusBadge status={badge.tone} label={badge.label} dot />
        <span className={styles.meta}>
          {summary} across {row.pairs.length} {plural(row.pairs.length, "comparison")}. Values are
          compared after normalization; the worst comparison sets the row status.
        </span>
      </div>
      {problems.length ? (
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>Needs attention</h3>
          {problems.map((p) => (
            <PairView key={p.result_id} pair={p} shipmentId={shipmentId} names={names} />
          ))}
        </section>
      ) : null}
      {matches.length ? (
        <section className={styles.section}>
          <h3 className={styles.sectionTitle}>
            {problems.length ? "Matching comparisons" : "All comparisons match"}
          </h3>
          {matches.map((p) => (
            <PairView key={p.result_id} pair={p} shipmentId={shipmentId} names={names} />
          ))}
        </section>
      ) : null}
    </div>
  );
}

/**
 * Reconciliation (spec AC-94): compared fields against the shipment's documents. Each row
 * shows the stored values per document and the worst comparison status; selecting a row
 * shows both sides of every comparison with their evidence.
 */
export function ReconciliationTab({ shipmentId }: { shipmentId: string }) {
  const matrix = useReconciliationMatrix(shipmentId);
  const [filter, setFilter] = useState<"all" | "problems">("all");
  const [selected, setSelected] = useMirroredParam("field");
  const [open, setOpen] = useState(selected !== null);
  const data = matrix.data;
  const rows = useMemo(
    () => (data?.rows ?? []).filter((r) => filter === "all" || r.status !== "match"),
    [data, filter],
  );
  const problemCount = (data?.rows ?? []).filter((r) => r.status !== "match").length;
  const current = data?.rows.find((r) => r.canonical_field === selected) ?? null;
  useEffect(() => {
    if (data && selected && !current) setSelected(null);
  }, [data, selected, current, setSelected]);

  const documents = data?.documents ?? [];
  const columns: Column<MatrixRow>[] = [
    {
      key: "field",
      header: "Field",
      width: "var(--size-col-docs)",
      truncate: true,
      text: (r) => canonicalLabel(r.canonical_field),
      render: (r) => <span className={styles.strong}>{canonicalLabel(r.canonical_field)}</span>,
    },
    {
      key: "status",
      header: "Status",
      width: "var(--size-col-docs)",
      render: (r) => {
        const b = recBadge(r.status);
        return <StatusBadge status={b.tone} label={b.label} dot />;
      },
    },
    ...documents.map((d): Column<MatrixRow> => ({
      key: d.id,
      header: d.filename,
      width: "var(--size-col-status)",
      render: (r) => <Cell doc={d} cell={r.cells[d.id]} />,
    })),
  ];
  const processed = documents.filter((d) => d.status === "processed").length;
  const empty =
    documents.length === 0 ? (
      <EmptyState
        icon={<GitCompareArrows />}
        title="No documents yet"
        text="Reconciliation compares fields across a shipment's documents. Upload them in the Documents tab."
      />
    ) : (data?.rows.length ?? 0) === 0 ? (
      <EmptyState
        icon={<GitCompareArrows />}
        title="Nothing compared yet"
        text={
          processed < 2
            ? `Reconciliation needs at least two processed documents; ${String(processed)} ${plural(processed, "is", "are")} processed so far.`
            : "The processed documents share no compared fields."
        }
      />
    ) : (
      <EmptyState
        icon={<GitCompareArrows />}
        title="Every compared field matches"
        text="No mismatches, missing values or comparisons needing review. Switch to All to see them."
      />
    );

  return (
    <div className={styles.tab}>
      <div className={styles.toolbar}>
        <SegmentedControl
          label="Show"
          value={filter}
          onChange={(v) => {
            setFilter(v === "problems" ? "problems" : "all");
          }}
          items={[
            { id: "all", label: "All", count: data ? data.rows.length : null },
            { id: "problems", label: "Problems", count: data ? problemCount : null },
          ]}
        />
        <span className={styles.toolbarNote}>
          Cells show normalized values, the form the comparison uses. Hover a cell for where it was
          read; select a row for both sides of each comparison.
        </span>
      </div>
      <Table
        label="Reconciliation: compared fields by document"
        columns={columns}
        rows={rows}
        rowId={(r) => r.canonical_field}
        dense
        loading={matrix.isPending}
        skeletonRows={8}
        currentId={selected}
        onRowFocus={(r) => {
          setSelected(r.canonical_field);
        }}
        onRowClick={(r) => {
          setSelected(r.canonical_field);
          setOpen(true);
        }}
        onActivate={(r) => {
          setSelected(r.canonical_field);
          setOpen(true);
        }}
        error={
          matrix.isError ? (
            <ErrorState
              title="Reconciliation could not be loaded"
              text="The CargoMind API did not answer. Your data is unchanged."
              code={errorCode(matrix.error)}
              onRetry={() => {
                void matrix.refetch();
              }}
              retrying={matrix.isFetching}
            />
          ) : undefined
        }
        empty={empty}
      />
      <Inspector
        open={open && current !== null}
        title="Comparison"
        onClose={() => {
          setOpen(false);
        }}
      >
        {current ? (
          <RowInspector
            key={current.canonical_field}
            row={current}
            documents={documents}
            shipmentId={shipmentId}
          />
        ) : null}
      </Inspector>
    </div>
  );
}
