import { ChevronRight, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { errorCode } from "../../api/client";
import {
  useDocuments,
  useFailedJobs,
  useHealth,
  useQueuedJobs,
  useShipmentDetails,
  useOverview,
  useQueue,
  useRecentAudit,
  useRecentShipments,
  useShipment,
  useUsage,
} from "../../api/queries";
import type { AuditEvent, ShipmentDocument } from "../../api/types";
import { Inspector, useLargeTitle, usePageTitle } from "../../components/AppShell/shellContext";
import { Button } from "../../components/Button/Button";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { dateTime, humanize, pauseReason } from "./format";
import styles from "./Home.module.css";
import { ProductShot } from "./ProductShot";
import { ShipmentSheet } from "../shipments/ShipmentSheet";
import { useSheetState } from "../shipments/useSheetState";
import {
  Bento,
  HowItWorks,
  Onboarding,
  Pipeline,
  RecentActivity,
  RecentShipments,
  shipmentBadge,
  StatusLine,
} from "./sections";

type Selection = { kind: "shipment"; id: string } | { kind: "event"; event: AuditEvent } | null;

/**
 * Home: the apple.com language inside the app — large confident type, generous space, a
 * bento grid of real entry points, and scroll-revealed sections. Every number comes from
 * the API; while loading, skeletons hold the final layout.
 */
export function Home() {
  usePageTitle("Home");
  const largeTitle = useLargeTitle();
  const sheet = useSheetState();
  const navigate = useNavigate();
  const [selection, setSelection] = useState<Selection>(null);

  const health = useHealth();
  const usage = useUsage();
  const overview = useOverview();
  const queue = useQueue();
  const failed = useFailedJobs();
  const shipments = useRecentShipments(5);
  const audit = useRecentAudit(8);
  const queued = useQueuedJobs();

  // Real thumbnails: documents of the recent shipments, and documents waiting in the queue.
  const details = useShipmentDetails((shipments.data ?? []).map((s) => s.id));
  const docsByShipment = new Map<string, ShipmentDocument[]>();
  for (const q of details) {
    if (q.data) docsByShipment.set(q.data.id, q.data.documents ?? []);
  }
  const latestDocuments = [...docsByShipment.values()]
    .flat()
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  const waitingJobs = [
    ...(queue.data?.paused ?? []).map((p) => ({
      id: p.document_id,
      state: `Paused · ${pauseReason(p.pause_reason)}`,
    })),
    ...(queued.data ?? []).map((j) => ({ id: j.document_id, state: "Queued" })),
  ].slice(0, 6);
  const waitingDocs = useDocuments(waitingJobs.map((w) => w.id));
  const waiting = waitingJobs.flatMap((w, i) => {
    const document = waitingDocs[i]?.data;
    return document ? [{ document, state: w.state }] : [];
  });

  const apiDown = health.isError && overview.isError;
  const empty = overview.data?.shipments.total === 0;
  const newShipment = sheet.show;

  return (
    <div className={styles.home}>
      <section className={styles.hero} aria-labelledby="home-title">
        <p className={styles.eyebrow}>Shipment document intelligence</p>
        <h1 id="home-title" ref={largeTitle} className={styles.headline}>
          Every shipment value, backed by evidence.
        </h1>
        <p className={styles.subhead}>
          CargoMind reads your shipment documents, checks every value, and shows exactly where it
          came from.
        </p>
        <div className={styles.actions}>
          <Button size="lg" icon={<Plus />} onClick={newShipment}>
            New shipment
          </Button>
          <Link to="/review" className={styles.link}>
            Review queue <ChevronRight aria-hidden="true" />
          </Link>
        </div>
        <StatusLine health={health.data} usage={usage.data} error={health.isError} />
        <div className={styles.shot}>
          <ProductShot />
        </div>
      </section>

      {overview.isError ? (
        <section className={styles.errorSection}>
          <ErrorState
            title={
              apiDown ? "CargoMind could not reach its API" : "Workspace counts could not be loaded"
            }
            text={
              apiDown
                ? "Check that the CargoMind server is running. Nothing was changed."
                : "The overview request failed. Nothing was changed."
            }
            code={errorCode(overview.error)}
            onRetry={() => {
              void overview.refetch();
              void health.refetch();
            }}
            retrying={overview.isFetching}
          />
        </section>
      ) : empty ? (
        <Onboarding onNewShipment={newShipment} />
      ) : (
        <>
          <Bento
            overview={overview.data}
            usage={usage.data}
            queue={queue.data}
            audit={audit.data}
            documents={latestDocuments}
            onNewShipment={newShipment}
          />
          <section className={styles.recent} aria-label="Recent">
            <RecentShipments
              shipments={shipments.data}
              firstDocument={(id) => docsByShipment.get(id)?.[0] ?? null}
              selected={selection?.kind === "shipment" ? selection.id : null}
              onSelect={(id) => {
                setSelection({ kind: "shipment", id });
              }}
            />
            <RecentActivity
              events={audit.data?.items}
              selected={selection?.kind === "event" ? selection.event.id : null}
              onSelect={(id) => {
                const event = audit.data?.items.find((e) => e.id === id);
                if (event) setSelection({ kind: "event", event });
              }}
            />
          </section>
        </>
      )}

      {/* Below the first screen, content renders once the overview is known, so the
          skeleton → onboarding/bento swap never moves anything already on screen. */}
      {overview.data ? (
        <>
          <Pipeline
            queue={queue.data}
            failed={failed.data}
            waiting={waiting}
            error={queue.isError}
          />
          <HowItWorks />
        </>
      ) : overview.isError ? (
        <HowItWorks />
      ) : null}

      <ShipmentSheet
        key={sheet.key}
        open={sheet.open}
        onClose={sheet.hide}
        onCreated={(created) => {
          void navigate(`/shipments/${created.id}`);
        }}
      />
      <Inspector
        open={selection !== null}
        title={selection?.kind === "event" ? "Activity" : "Shipment"}
        onClose={() => {
          setSelection(null);
        }}
      >
        {selection?.kind === "shipment" ? (
          <ShipmentDetails id={selection.id} />
        ) : selection?.kind === "event" ? (
          <EventDetails event={selection.event} />
        ) : null}
      </Inspector>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className={styles.kv}>
      <dt className={styles.k}>{label}</dt>
      <dd className={styles.v}>{children}</dd>
    </div>
  );
}

function ShipmentDetails({ id }: { id: string }) {
  const { data, isError, error, refetch, isFetching } = useShipment(id);
  if (isError) {
    return (
      <ErrorState
        title="Shipment could not be loaded"
        text="Nothing was changed."
        code={errorCode(error)}
        onRetry={() => {
          void refetch();
        }}
        retrying={isFetching}
      />
    );
  }
  if (!data) {
    return (
      <div className={styles.details} aria-busy="true">
        <Skeleton height="var(--leading-24)" width="70%" />
        <Skeleton height="var(--space-20)" />
      </div>
    );
  }
  const documents = data.documents ?? [];
  return (
    <div className={styles.details}>
      <h3 className={styles.detailsTitle}>{data.name}</h3>
      <dl className={styles.kvs}>
        <Row label="Status">{shipmentBadge(data.status)}</Row>
        <Row label="Reference">{data.reference ?? "None"}</Row>
        <Row label="Created">
          <time dateTime={data.created_at}>{dateTime(data.created_at)}</time>
        </Row>
        <Row label="Shipment ID">
          <span className={styles.mono} data-id="">
            {data.id}
          </span>
        </Row>
      </dl>
      <h4 className={styles.detailsSub}>
        Documents <span className="num">{documents.length}</span>
      </h4>
      {documents.length === 0 ? (
        <p className={styles.muted}>No documents uploaded yet.</p>
      ) : (
        <ul className={styles.docs}>
          {documents.map((d) => (
            <li key={d.id} className={styles.doc}>
              <span className={styles.docName}>{d.original_filename}</span>
              <span className={styles.muted}>
                {humanize(d.status)}
                {d.doc_type ? ` · ${humanize(d.doc_type)}` : ""}
                {d.page_count ? ` · ${String(d.page_count)} p.` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function EventDetails({ event }: { event: AuditEvent }) {
  const details = Object.entries(event.details);
  return (
    <div className={styles.details}>
      <h3 className={styles.detailsTitle}>{humanize(event.event_type)}</h3>
      <dl className={styles.kvs}>
        <Row label="Actor">{event.actor}</Row>
        <Row label="When">
          <time dateTime={event.created_at}>{dateTime(event.created_at)}</time>
        </Row>
        {event.shipment_id ? (
          <Row label="Shipment ID">
            <span className={styles.mono} data-id="">
              {event.shipment_id}
            </span>
          </Row>
        ) : null}
        {event.document_id ? (
          <Row label="Document ID">
            <span className={styles.mono} data-id="">
              {event.document_id}
            </span>
          </Row>
        ) : null}
        {details.map(([k, v]) => (
          <Row key={k} label={humanize(k)}>
            <span className={styles.mono} data-id="">
              {typeof v === "string" ? v : JSON.stringify(v)}
            </span>
          </Row>
        ))}
      </dl>
      <p className={styles.muted}>
        Audit events hold identifiers and metadata only, never document text.
      </p>
    </div>
  );
}
