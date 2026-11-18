import { Package, Plus, Search } from "lucide-react";
import { useDeferredValue, useState, ViewTransition } from "react";
import { Link, useNavigate } from "react-router";
import { errorCode } from "../../api/client";
import { useShipmentSummaries } from "../../api/queries";
import type { ShipmentStatus, ShipmentSummary } from "../../api/types";
import { Button } from "../../components/Button/Button";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { TextField } from "../../components/TextField/TextField";
import { dateTime, plural, relativeTime } from "../home/format";
import { Page } from "../Page";
import { SHIPMENT_FILTERS, shipmentBadge } from "./labels";
import { ShipmentSheet } from "./ShipmentSheet";
import styles from "./Shipments.module.css";
import { SyntheticTag } from "./SyntheticTag";

export const titleTransition = (id: string) => `shipment-title-${id}`;

function documentsText(s: ShipmentSummary): string {
  const active = ["queued", "processing", "paused"]
    .map((k) => [k, s.documents_by_status[k] ?? 0] as const)
    .filter(([, n]) => n > 0)
    .map(([k, n]) => `${String(n)} ${k}`);
  return active.length ? active.join(", ") : "";
}

const columns: Column<ShipmentSummary>[] = [
  {
    key: "name",
    header: "Shipment",
    truncate: true,
    text: (s) => (s.reference ? `${s.name} · ${s.reference}` : s.name),
    render: (s) => (
      <span className={styles.nameCell}>
        <ViewTransition name={titleTransition(s.id)} share="shared-title">
          <Link to={`/shipments/${s.id}`} className={styles.nameLink} tabIndex={-1}>
            {s.name}
          </Link>
        </ViewTransition>
        {s.reference ? <span className={styles.secondary}>{s.reference}</span> : null}
        {s.synthetic_example ? <SyntheticTag /> : null}
      </span>
    ),
  },
  {
    key: "status",
    header: "Status",
    width: "var(--size-col-status)",
    render: (s) => {
      const b = shipmentBadge(s.status);
      return <StatusBadge status={b.tone} label={b.label} dot />;
    },
  },
  {
    key: "documents",
    header: "Documents",
    width: "var(--size-col-docs)",
    numeric: true,
    render: (s) => (
      <span className={styles.docCount}>
        {s.documents_total}
        {documentsText(s) ? <span className={styles.secondary}>({documentsText(s)})</span> : null}
      </span>
    ),
  },
  {
    key: "exceptions",
    header: "Open exceptions",
    width: "var(--size-col-count)",
    numeric: true,
    render: (s) =>
      s.exceptions_open ? (
        <span className={styles.exceptions}>{s.exceptions_open}</span>
      ) : (
        <span className={styles.secondary}>None</span>
      ),
  },
  {
    key: "activity",
    header: "Last activity",
    width: "var(--size-col-time)",
    render: (s) =>
      s.last_activity_at ? (
        <time dateTime={s.last_activity_at} title={dateTime(s.last_activity_at)}>
          {relativeTime(s.last_activity_at)}
        </time>
      ) : (
        <span className={styles.secondary}>—</span>
      ),
  },
];

export function ShipmentsList() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const deferred = useDeferredValue(query);
  // A new key on each open gives a fresh form; staying mounted lets the sheet animate out.
  const [sheet, setSheet] = useState({ key: 0, open: false });
  const status = filter === "all" ? undefined : (filter as ShipmentStatus);
  const list = useShipmentSummaries({ status, q: deferred });
  const items = list.data?.items ?? [];
  const filtered = Boolean(status ?? deferred.trim());

  const open = (s: ShipmentSummary) => {
    void navigate(`/shipments/${s.id}`);
  };
  const newButton = (
    <Button
      icon={<Plus />}
      onClick={() => {
        setSheet((s) => ({ key: s.key + 1, open: true }));
      }}
    >
      New shipment
    </Button>
  );

  return (
    <Page
      title="Shipments"
      actions={newButton}
      subtitle={
        list.data ? (
          <span>
            {list.data.total} {plural(list.data.total, "shipment")}
            {filtered ? " match" : ""}
          </span>
        ) : (
          <span aria-hidden="true" />
        )
      }
    >
      <div className={styles.filters}>
        <div className={styles.search}>
          <TextField
            label="Search shipments"
            hideLabel
            type="search"
            icon={<Search />}
            placeholder="Search by name or reference"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
            }}
          />
        </div>
        <SegmentedControl
          label="Filter by status"
          size="sm"
          value={filter}
          onChange={setFilter}
          items={SHIPMENT_FILTERS.map((f) => ({ id: f.id, label: f.label }))}
        />
      </div>
      <Table
        label="Shipments"
        dense
        columns={columns}
        rows={items}
        rowId={(s) => s.id}
        onActivate={open}
        onRowClick={open}
        loading={list.isPending}
        skeletonRows={6}
        maxHeight="calc(100vh - var(--size-table-offset))"
        error={
          list.isError ? (
            <ErrorState
              title="Shipments could not be loaded"
              text="The CargoMind API did not answer. Your data is unchanged."
              code={errorCode(list.error)}
              onRetry={() => {
                void list.refetch();
              }}
              retrying={list.isFetching}
            />
          ) : undefined
        }
        empty={
          filtered ? (
            <EmptyState
              icon={<Search />}
              title="No shipments match"
              text="Try another name or reference, or show all statuses."
              action={
                <Button
                  variant="secondary"
                  onClick={() => {
                    setQuery("");
                    setFilter("all");
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <EmptyState
              icon={<Package />}
              title="No shipments yet"
              text="A shipment groups the documents of one consignment. Create one, then upload its invoice, packing list and bill of lading."
              action={newButton}
            />
          )
        }
      />
      <ShipmentSheet
        key={sheet.key}
        open={sheet.open}
        onClose={() => {
          setSheet((s) => ({ ...s, open: false }));
        }}
        onCreated={(s) => {
          void navigate(`/shipments/${s.id}`);
        }}
      />
    </Page>
  );
}
