import { ArrowUpRight, History } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorCode } from "../../api/client";
import { useActivity } from "../../api/queries";
import type { ActivityEvent } from "../../api/types";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Select } from "../../components/Select/Select";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Table } from "../../components/Table/Table";
import type { Column } from "../../components/Table/Table";
import { dateTime, relativeTime } from "../home/format";
import { EVENT_BADGES, eventLabel, eventLink, eventSummary } from "./labels";
import styles from "./Worklists.module.css";

function columns(global: boolean): Column<ActivityEvent>[] {
  return [
    {
      key: "time",
      header: "Time",
      width: "var(--size-col-time)",
      render: (e) => (
        <time dateTime={e.created_at} title={dateTime(e.created_at)}>
          {relativeTime(e.created_at)}
        </time>
      ),
    },
    {
      key: "event",
      header: "Event",
      truncate: true,
      text: (e) => [eventLabel(e.event_type), eventSummary(e)].filter(Boolean).join(" · "),
      render: (e) => {
        const badge = EVENT_BADGES[e.event_type];
        const summary = eventSummary(e);
        return (
          <span className={styles.eventCell}>
            {badge ? <StatusBadge status={badge.tone} label={badge.label} dot /> : null}
            <span className={styles.strong}>{eventLabel(e.event_type)}</span>
            {summary ? <span className={styles.secondary}>{summary}</span> : null}
          </span>
        );
      },
    },
    {
      key: "actor",
      header: "Actor",
      width: "var(--size-col-status)",
      truncate: true,
      text: (e) => e.actor,
      render: (e) => e.actor,
    },
    ...(global
      ? [
          {
            key: "shipment",
            header: "Shipment",
            width: "var(--size-col-status)",
            truncate: true,
            text: (e: ActivityEvent) => e.shipment_name ?? "—",
            render: (e: ActivityEvent) => e.shipment_name ?? "—",
          },
        ]
      : []),
    {
      key: "document",
      header: "Document",
      width: "var(--size-col-docs)",
      truncate: true,
      text: (e) => e.document_name ?? "—",
      render: (e) => e.document_name ?? "—",
    },
    {
      key: "open",
      header: "Open",
      width: "var(--size-col-severity)",
      render: (e) => {
        const link = eventLink(e);
        return link ? (
          <Link
            className={styles.openLink}
            to={link.to}
            tabIndex={-1}
            aria-label={`Open ${link.label.toLowerCase()}: ${eventLabel(e.event_type)}`}
          >
            {link.label}
            <ArrowUpRight aria-hidden="true" />
          </Link>
        ) : (
          <span className={styles.secondary}>—</span>
        );
      },
    },
  ];
}

/**
 * The audit trail as a timeline: one shipment (its Audit tab) or every shipment (the
 * Activity page). Filters by event type and actor; counts come from the API before the
 * filters. Rows carry identifiers and metadata only, never document content. Enter opens
 * the event's field, exception, document or shipment.
 */
export function ActivityView({ shipmentId }: { shipmentId?: string }) {
  const global = shipmentId === undefined;
  const navigate = useNavigate();
  const [eventType, setEventType] = useState("");
  const [actor, setActor] = useState("");
  const activity = useActivity({ shipmentId, eventType, actor });
  const items = useMemo(() => activity.data?.items ?? [], [activity.data]);
  const types = activity.data?.event_types ?? {};
  const actors = activity.data?.actors ?? {};
  const scopeEmpty = activity.data !== undefined && Object.keys(types).length === 0;

  return (
    <div className={styles.tab}>
      <div className={styles.toolbar}>
        <div className={styles.filter}>
          <Select
            label="Event type"
            hideLabel
            value={eventType}
            onChange={(e) => {
              setEventType(e.target.value);
            }}
            options={[
              { value: "", label: "All events" },
              ...Object.entries(types)
                .sort((a, b) => eventLabel(a[0]).localeCompare(eventLabel(b[0])))
                .map(([t, n]) => ({ value: t, label: `${eventLabel(t)} (${String(n)})` })),
            ]}
          />
        </div>
        <div className={styles.filter}>
          <Select
            label="Actor"
            hideLabel
            value={actor}
            onChange={(e) => {
              setActor(e.target.value);
            }}
            options={[
              { value: "", label: "Everyone" },
              ...Object.entries(actors).map(([a, n]) => ({
                value: a,
                label: `${a} (${String(n)})`,
              })),
            ]}
          />
        </div>
        <span className={styles.toolbarNote}>
          {activity.data
            ? `${String(activity.data.total)} ${activity.data.total === 1 ? "event" : "events"}, newest first`
            : " "}
        </span>
      </div>
      <Table
        label={global ? "Activity in all shipments" : "Audit trail for this shipment"}
        columns={columns(global)}
        rows={items}
        rowId={(e) => e.id}
        dense
        loading={activity.isPending}
        skeletonRows={10}
        onActivate={(e) => {
          const link = eventLink(e);
          if (link) void navigate(link.to);
        }}
        error={
          activity.isError ? (
            <ErrorState
              title="Activity could not be loaded"
              text="The CargoMind API did not answer. The audit trail is unchanged."
              code={errorCode(activity.error)}
              onRetry={() => {
                void activity.refetch();
              }}
              retrying={activity.isFetching}
            />
          ) : undefined
        }
        empty={
          <EmptyState
            icon={<History />}
            title={scopeEmpty ? "No activity yet" : "No events match these filters"}
            text={
              scopeEmpty
                ? "Uploads, processing steps and review actions are recorded here as they happen."
                : "Choose another event type or actor."
            }
          />
        }
      />
    </div>
  );
}
