import { Inbox } from "lucide-react";
import { useState } from "react";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { Pagination } from "../../components/Pagination/Pagination";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { Toggle } from "../../components/Toggle/Toggle";
import { useToast } from "../../components/Toast/Toast";
import { DEMO_SHIPMENTS } from "../demo";
import type { DemoShipment } from "../demo";
import { DemoLabel, Group, Section, State } from "../parts";

const columns: Column<DemoShipment>[] = [
  {
    key: "id",
    header: "Shipment",
    width: "calc(var(--space-20) + var(--space-6))",
    render: (r) => <span className="num">{r.id}</span>,
  },
  { key: "name", header: "Name", truncate: true, text: (r) => r.name, render: (r) => r.name },
  {
    key: "status",
    header: "Status",
    width: "calc(var(--size-card-min) + var(--space-8))",
    render: (r) => <StatusBadge status={r.status} />,
  },
  { key: "docs", header: "Docs", width: "var(--space-16)", numeric: true, render: (r) => r.docs },
  {
    key: "exceptions",
    header: "Exceptions",
    width: "calc(var(--space-20) + var(--space-4))",
    numeric: true,
    render: (r) => r.exceptions,
  },
  {
    key: "gross",
    header: "Gross weight (kg)",
    width: "var(--size-card-min)",
    numeric: true,
    render: (r) =>
      r.gross.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }),
  },
  {
    key: "updated",
    header: "Updated",
    width: "calc(var(--space-20) + var(--space-6))",
    render: (r) => <time className="num">{r.updated}</time>,
  },
];

export function TableSection() {
  const [dense, setDense] = useState(true);
  const [selected, setSelected] = useState(new Set<string>(["DEMO-1042"]));
  const [page, setPage] = useState(1);
  const { show } = useToast();
  return (
    <Section
      id="table"
      title="Table"
      lede="Borderless rows, small grey headers, sticky header, dense mode, checkbox selection, a row actions menu on hover or focus, truncation with tooltips and tabular numbers. One tab stop: ↑ ↓ Home End move, Space selects, Enter opens."
    >
      <div style={{ display: "flex", gap: "var(--space-6)", alignItems: "center" }}>
        <DemoLabel />
        <Toggle label="Dense rows" checked={dense} onChange={setDense} />
      </div>
      <Table
        label="Demo shipments"
        columns={columns}
        rows={DEMO_SHIPMENTS}
        rowId={(r) => r.id}
        selectable
        selected={selected}
        onSelectedChange={setSelected}
        dense={dense}
        maxHeight="var(--size-dialog)"
        onActivate={(r) => {
          show({
            title: `Open ${r.id}`,
            text: "Demo: navigation arrives in Phase 5b",
            tone: "info",
          });
        }}
        rowMenu={(r) => [
          {
            label: "Open",
            onSelect: () => {
              show({ title: `Open ${r.id}`, tone: "info" });
            },
          },
          {
            label: "Reprocess",
            onSelect: () => {
              show({ title: `Reprocess ${r.id} (demo)`, tone: "info" });
            },
          },
          {
            label: "Delete",
            danger: true,
            onSelect: () => {
              show({ title: `Delete ${r.id} (demo)`, tone: "error" });
            },
          },
        ]}
        footer={
          <Pagination page={page} pages={3} total={DEMO_SHIPMENTS.length} onChange={setPage} />
        }
      />
      <Group title="Table states" wide>
        <State label="loading (skeleton rows, same height)">
          <div style={{ width: "100%" }}>
            <Table
              label="Loading"
              columns={columns.slice(0, 3)}
              rows={[]}
              rowId={(r) => r.id}
              loading
              skeletonRows={3}
              dense
            />
          </div>
        </State>
        <State label="empty">
          <div style={{ width: "100%" }}>
            <Table
              label="Empty"
              columns={columns.slice(0, 3)}
              rows={[]}
              rowId={(r) => r.id}
              empty={
                <EmptyState
                  icon={<Inbox />}
                  title="No shipments yet"
                  text="Create a shipment and upload its documents."
                />
              }
            />
          </div>
        </State>
        <State label="error">
          <div style={{ width: "100%" }}>
            <Table
              label="Error"
              columns={columns.slice(0, 3)}
              rows={[]}
              rowId={(r) => r.id}
              error={
                <ErrorState
                  title="Shipments could not be loaded"
                  text="The API returned an error."
                  code="HTTP 503 · service_unavailable"
                  onRetry={() => undefined}
                />
              }
            />
          </div>
        </State>
      </Group>
    </Section>
  );
}
