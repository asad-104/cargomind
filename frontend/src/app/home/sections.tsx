import {
  ArrowRight,
  BadgeCheck,
  ChevronRight,
  CircleCheck,
  FileX,
  FlaskConical,
  ListOrdered,
  Pause,
  Play,
  RotateCw,
  Trash2,
  ClipboardCheck,
  Download,
  FileSearch,
  FileText,
  GitCompareArrows,
  Gauge,
  ListChecks,
  ScanText,
  ShieldCheck,
  Sparkles,
  Tags,
  TriangleAlert,
  Upload,
  UserCheck,
  Wand2,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import type {
  AuditEvent,
  Health,
  Job,
  Overview,
  Queue,
  Shipment,
  ShipmentDocument,
  Usage,
} from "../../api/types";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { Thumbnail } from "../../components/Thumbnail/Thumbnail";
import { KIND_TAG } from "../inspection/fieldModel";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import type { Status } from "../../tokens/tokens";
import { Count } from "../../motion/Count";
import { Reveal } from "../../motion/Reveal";
import { humanize, pauseReason, plural, relativeTime } from "./format";
import example from "./example/dev-02-doc3-p1.json";
import { RECORDED } from "../../recorded/mode";
import styles from "./Home.module.css";

const EXAMPLE_FIELD = example.fields.find((f) => f.path === "gross_weight");

/* ---------------------------------------------------------------- status line */

const MODEL_STATUS: Record<string, { tone: "ok" | "warn" | "off"; text: string }> = {
  verified: { tone: "ok", text: "verified" },
  changed: { tone: "warn", text: "version changed" },
  unverified: { tone: "warn", text: "version not verified" },
  disabled: { tone: "off", text: "disabled" },
};

/** Live line under the hero: model status from /health, today's usage from /usage. */
export function StatusLine({
  health,
  usage,
  error,
}: {
  health: Health | undefined;
  usage: Usage | undefined;
  error: boolean;
}) {
  if (RECORDED) {
    // The demo has no API or model; its health snapshot would describe the export machine.
    return (
      <p className={styles.status} role="status">
        <span className={styles.dot} data-tone="off" aria-hidden="true" />
        Recorded demo — real recorded outputs on synthetic documents; no model is called
      </p>
    );
  }
  if (error) {
    return (
      <p className={styles.status} role="status">
        <span className={styles.dot} data-tone="error" aria-hidden="true" />
        The CargoMind API is not reachable
      </p>
    );
  }
  if (!health) {
    return (
      <p className={styles.status}>
        <Skeleton
          width="calc(var(--size-hero-text) / 2)"
          height="var(--leading-13)"
          shape="text"
          label="Loading status"
        />
      </p>
    );
  }
  const primary = health.models.items.find((m) => m.role === "primary");
  const today = usage?.models_today.find((m) => m.role === "primary");
  if (!health.models.checked || !primary) {
    return (
      <p className={styles.status} role="status">
        <span className={styles.dot} data-tone="off" aria-hidden="true" />
        No model configured — documents wait in the queue until an API key is set
      </p>
    );
  }
  const meta = MODEL_STATUS[primary.status] ?? { tone: "warn" as const, text: primary.status };
  return (
    <p className={styles.status} role="status">
      <span className={styles.dot} data-tone={meta.tone} aria-hidden="true" />
      <span>
        {primary.model} {meta.text}
      </span>
      {today ? (
        <>
          <span className={styles.sep} aria-hidden="true">
            ·
          </span>
          <span className="num">
            {today.requests_today.toLocaleString("en-US")} of{" "}
            {today.requests_per_day_limit.toLocaleString("en-US")} requests today
          </span>
        </>
      ) : null}
      <span className={styles.sep} aria-hidden="true">
        ·
      </span>
      <span>Worker {health.worker.state}</span>
    </p>
  );
}

/* ---------------------------------------------------------------- bento */

function Tile({
  span,
  icon,
  title,
  children,
  to,
  onClick,
  cta,
}: {
  span: "wide" | "narrow" | "full";
  icon: ReactNode;
  title: string;
  children: ReactNode;
  to?: string;
  onClick?: () => void;
  cta: string;
}) {
  const body = (
    <>
      <span className={styles.tileHead}>
        <span className={styles.tileIcon} aria-hidden="true">
          {icon}
        </span>
        {title}
      </span>
      <span className={styles.tileBody}>{children}</span>
      <span className={styles.tileCta}>
        {cta}
        <ChevronRight aria-hidden="true" />
      </span>
    </>
  );
  const className = styles.tile;
  return (
    <div className={styles[span]}>
      {to ? (
        <Link to={to} className={className}>
          {body}
        </Link>
      ) : (
        <button type="button" className={className} onClick={onClick}>
          {body}
        </button>
      )}
    </div>
  );
}

function Big({ value, caption }: { value: number | undefined; caption: string }) {
  return (
    <>
      <span className={styles.big}>
        {value === undefined ? (
          <Skeleton width="var(--space-16)" height="var(--leading-48)" />
        ) : (
          <Count value={value} />
        )}
      </span>
      <span className={styles.caption}>{caption}</span>
    </>
  );
}

const SEVERITIES = ["critical", "high", "medium", "low"] as const;
const REC_STATUSES = [
  ["mismatch", "Mismatch"],
  ["missing_value", "Missing value"],
  ["needs_review", "Needs review"],
  ["not_comparable", "Not comparable"],
  ["match", "Match"],
] as const;

/** Mini table: label · count rows with hairlines (live counts). */
function MiniTable({
  rows,
  label,
}: {
  rows: { key: string; label: string; value: number | undefined; dot?: string }[];
  label: string;
}) {
  return (
    <span className={styles.miniTable} role="table" aria-label={label}>
      {rows.map((r) => (
        <span key={r.key} className={styles.miniRow} role="row">
          <span className={styles.miniLabel} role="cell">
            {r.dot ? (
              <span className={styles.dot} data-severity={r.dot} aria-hidden="true" />
            ) : null}
            {r.label}
          </span>
          <span className={styles.miniValue} role="cell">
            {r.value === undefined ? "–" : <Count value={r.value} />}
          </span>
        </span>
      ))}
    </span>
  );
}

/** Mini pipeline: the queue right now, as a chain of live counts. */
function MiniPipeline({ queue }: { queue: Queue | undefined }) {
  const steps = [
    ["queued", "Queued"],
    ["running", "Processing"],
    ["paused", "Paused"],
    ["succeeded", "Processed"],
  ] as const;
  return (
    <span className={styles.miniPipeline} aria-label="Processing now">
      {steps.map(([key, label], i) => (
        <span key={key} className={styles.miniStep}>
          <span className={styles.dot} data-job={key} aria-hidden="true" />
          <span className={styles.miniStepLabel}>{label}</span>
          <span className={styles.miniValue}>
            {queue ? <Count value={queue.counts[key] ?? 0} /> : "–"}
          </span>
          {i < steps.length - 1 ? (
            <ChevronRight className={styles.miniArrow} aria-hidden="true" />
          ) : null}
        </span>
      ))}
    </span>
  );
}

/** Mini evidence highlight from the labelled synthetic example (static, real data). */
function MiniEvidence() {
  const f = EXAMPLE_FIELD;
  if (!f) return null;
  const at = f.excerpt.indexOf(f.value);
  return (
    <span className={styles.miniEvidence}>
      <span className={styles.miniExcerpt}>
        {at < 0 ? (
          f.excerpt
        ) : (
          <>
            {f.excerpt.slice(0, at)}
            <mark className={styles.miniMark}>{f.value}</mark>
            {f.excerpt.slice(at + f.value.length)}
          </>
        )}
      </span>
      <span className={styles.miniMeta}>
        <ValueKindTag kind={KIND_TAG[f.value_kind as keyof typeof KIND_TAG]} />
        <span className={styles.synthetic}>Synthetic example</span>
      </span>
    </span>
  );
}

export function Bento({
  overview,
  usage,
  queue,
  audit,
  documents,
  onNewShipment,
}: {
  overview: Overview | undefined;
  usage: Usage | undefined;
  queue: Queue | undefined;
  audit: { total: number; items: AuditEvent[] } | undefined;
  documents: ShipmentDocument[];
  onNewShipment: () => void;
}) {
  return (
    <Reveal as="section" className={styles.bento}>
      <h2 className="visually-hidden">Workspace</h2>
      <Tile
        span="wide"
        icon={<Upload />}
        title="Upload documents"
        cta="New shipment"
        onClick={onNewShipment}
      >
        <span className={styles.tileLead}>
          Invoices, packing lists and bills of lading, as PDF, PNG or JPEG.
        </span>
        <span className={styles.uploadRow}>
          <span>
            <Big
              value={overview?.documents.total}
              caption={`${plural(overview?.documents.total ?? 0, "document")} uploaded`}
            />
          </span>
          <span className={styles.thumbs} aria-label="Latest documents">
            {documents.slice(0, 4).map((d) => (
              <span key={d.id} className={styles.thumbItem}>
                <Thumbnail
                  documentId={d.id}
                  size="md"
                  label={`First page of ${d.original_filename}`}
                />
                <span className={styles.thumbCaption}>{humanize(d.status)}</span>
              </span>
            ))}
          </span>
        </span>
        <MiniPipeline queue={queue} />
      </Tile>
      <Tile
        span="narrow"
        icon={<ClipboardCheck />}
        title="Review queue"
        cta="Open review queue"
        to="/review"
      >
        <Big
          value={overview?.fields_needing_review}
          caption={`${plural(overview?.fields_needing_review ?? 0, "field")} need review`}
        />
        <MiniEvidence />
      </Tile>
      <Tile
        span="narrow"
        icon={<TriangleAlert />}
        title="Exceptions"
        cta="Open exceptions"
        to="/exceptions"
      >
        <Big value={overview?.exceptions_open.total} caption="open or in review" />
        <MiniTable
          label="Open exceptions by severity"
          rows={SEVERITIES.map((s) => ({
            key: s,
            label: humanize(s),
            value: overview?.exceptions_open.by_severity[s],
            dot: s,
          }))}
        />
      </Tile>
      <Tile
        span="narrow"
        icon={<GitCompareArrows />}
        title="Reconciliation"
        cta="Open shipments"
        to="/shipments"
      >
        <Big
          value={overview?.reconciliation.total}
          caption={`cross-document ${plural(overview?.reconciliation.total ?? 0, "check")}`}
        />
        <MiniTable
          label="Reconciliation results by status"
          rows={REC_STATUSES.map(([k, label]) => ({
            key: k,
            label,
            value: overview?.reconciliation.by_status[k],
          }))}
        />
      </Tile>
      <Tile
        span="narrow"
        icon={<Download />}
        title="Audit and export"
        cta="Open shipments"
        to="/shipments"
      >
        <Big value={audit?.total} caption="events in the audit trail" />
        <span className={styles.miniList} aria-label="Latest audit events">
          {(audit?.items ?? []).slice(0, 3).map((e) => (
            <span key={e.id} className={styles.miniListRow}>
              <span className={styles.eventIcon} aria-hidden="true">
                {EVENT_ICONS[e.event_type] ?? <FileSearch />}
              </span>
              <span className={styles.miniListText}>{humanize(e.event_type)}</span>
              <time className={styles.miniTime} dateTime={e.created_at}>
                {relativeTime(e.created_at)}
              </time>
            </span>
          ))}
        </span>
        <span className={styles.tileNote}>Export any shipment as JSON or CSV.</span>
      </Tile>
      <Tile span="full" icon={<Gauge />} title="Model usage today" cta="Open usage" to="/usage">
        <UsageMeters usage={usage} />
      </Tile>
    </Reveal>
  );
}

function UsageMeters({ usage }: { usage: Usage | undefined }) {
  if (!usage) {
    return (
      <span className={styles.meters}>
        <Skeleton height="var(--space-10)" />
      </span>
    );
  }
  if (usage.models_today.length === 0) {
    return (
      <span className={styles.tileLead}>
        No model is configured, so no requests have been made today.
      </span>
    );
  }
  return (
    <span className={styles.meters}>
      {usage.models_today.map((m) => {
        const share = m.requests_per_day_limit
          ? Math.min(1, m.requests_today / m.requests_per_day_limit)
          : 0;
        return (
          <span key={`${m.role}-${m.model}`} className={styles.meter}>
            <span className={styles.meterHead}>
              <span className={styles.meterName}>{m.model}</span>
              <span className={styles.meterRole}>{humanize(m.role)}</span>
              <span className={styles.meterValue}>
                <Count value={m.requests_today} /> of{" "}
                {m.requests_per_day_limit.toLocaleString("en-US")} requests
              </span>
            </span>
            <span className={styles.track} aria-hidden="true">
              <span className={styles.fill} style={{ transform: `scaleX(${String(share)})` }} />
            </span>
            <span className={styles.meterNote}>
              <span className="num">{m.input_tokens_today.toLocaleString("en-US")}</span> input
              tokens · <span className="num">{m.cache_hits_today.toLocaleString("en-US")}</span>{" "}
              cache hits
            </span>
          </span>
        );
      })}
    </span>
  );
}

/* ---------------------------------------------------------------- pipeline */

const STEPS: { label: string; icon: ReactNode }[] = [
  { label: "Upload", icon: <Upload /> },
  { label: "Extract text", icon: <ScanText /> },
  { label: "Classify", icon: <Tags /> },
  { label: "AI extraction", icon: <Sparkles /> },
  { label: "Normalize", icon: <Wand2 /> },
  { label: "Validate", icon: <ListChecks /> },
  { label: "Reconcile", icon: <GitCompareArrows /> },
  { label: "Review", icon: <UserCheck /> },
  { label: "Export", icon: <Download /> },
];

export function Pipeline({
  queue,
  failed,
  waiting,
  error,
}: {
  queue: Queue | undefined;
  failed: Job[] | undefined;
  /** Documents waiting (paused or queued), with their state, for the thumbnail strip. */
  waiting: { document: ShipmentDocument; state: string }[];
  error: boolean;
}) {
  const counts = queue?.counts;
  const reasons = new Map<string, number>();
  for (const p of queue?.paused ?? []) {
    const label = pauseReason(p.pause_reason);
    reasons.set(label, (reasons.get(label) ?? 0) + 1);
  }
  const stats: { key: string; label: string; value: number | undefined; note?: string }[] = [
    { key: "queued", label: "Queued", value: counts?.queued },
    { key: "running", label: "Processing", value: counts?.running },
    {
      key: "paused",
      label: "Paused",
      value: counts?.paused,
      note: [...reasons].map(([r, n]) => (n > 1 ? `${r} (${String(n)})` : r)).join(", "),
    },
    {
      key: "failed",
      label: "Failed",
      value: counts?.failed,
      note: [...new Set((failed ?? []).map((j) => j.error_code).filter(Boolean))]
        .map((c) => humanize(c ?? ""))
        .join(", "),
    },
  ];
  return (
    <Reveal as="section" className={styles.section}>
      <div className={styles.sectionHead}>
        <h2 className={styles.h2}>From document to verified data.</h2>
        <p className={styles.lede}>
          Every document takes the same path. AI does the reading; code does the checking; a person
          has the last word.
        </p>
      </div>
      <ol className={styles.steps}>
        {STEPS.map((s, i) => (
          <li
            key={s.label}
            className={styles.step}
            data-ai={s.label === "AI extraction" || undefined}
          >
            <span className={styles.stepIcon} aria-hidden="true">
              {s.icon}
            </span>
            <span className={styles.stepLabel}>{s.label}</span>
            {i < STEPS.length - 1 ? (
              <ArrowRight className={styles.stepArrow} aria-hidden="true" />
            ) : null}
          </li>
        ))}
      </ol>
      {error ? (
        <p className={styles.inlineError} role="alert">
          Live job counts are unavailable: the queue could not be read.
        </p>
      ) : (
        <dl className={styles.jobs} aria-label="Processing jobs now">
          {stats.map((s) => (
            <div key={s.key} className={styles.job}>
              <dt className={styles.jobLabel}>
                <span className={styles.dot} data-job={s.key} aria-hidden="true" />
                {s.label}
              </dt>
              <dd className={styles.jobValue}>
                {s.value === undefined ? (
                  <Skeleton width="var(--space-8)" height="var(--leading-32)" />
                ) : (
                  <Count value={s.value} />
                )}
              </dd>
              <dd className={styles.jobNote}>{s.note || " "}</dd>
            </div>
          ))}
        </dl>
      )}
      {waiting.length > 0 ? (
        <div className={styles.waiting}>
          <h3 className={styles.waitingTitle}>Waiting in the queue</h3>
          <ul className={styles.waitingList}>
            {waiting.map(({ document: d, state }) => (
              <li key={d.id} className={styles.waitingItem}>
                <Thumbnail
                  documentId={d.id}
                  size="md"
                  label={`First page of ${d.original_filename}`}
                />
                <span className={styles.waitingName}>{d.original_filename}</span>
                <span className={styles.waitingState}>{state}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Reveal>
  );
}

/* ---------------------------------------------------------------- recent */

const SHIPMENT_STATUS: Record<string, { status: Status; label: string }> = {
  open: { status: "paused", label: "Open" },
  processing: { status: "extracted", label: "Processing" },
  needs_review: { status: "review", label: "Needs review" },
  approved: { status: "confirmed", label: "Approved" },
};

export function shipmentBadge(status: string) {
  const meta = SHIPMENT_STATUS[status] ?? { status: "paused" as const, label: humanize(status) };
  return <StatusBadge status={meta.status} label={meta.label} />;
}

function SkeletonRows({ n }: { n: number }) {
  return (
    <>
      {Array.from({ length: n }, (_, i) => (
        <li key={i} className={styles.row} aria-hidden="true">
          <Skeleton width="60%" height="var(--leading-13)" />
        </li>
      ))}
    </>
  );
}

export function RecentShipments({
  shipments,
  firstDocument,
  selected,
  onSelect,
}: {
  shipments: Shipment[] | undefined;
  firstDocument: (shipmentId: string) => ShipmentDocument | null;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <div className={styles.list}>
      <h2 className={styles.listTitle}>Recent shipments</h2>
      <ul className={styles.rows}>
        {shipments === undefined ? (
          <SkeletonRows n={5} />
        ) : (
          shipments.map((s) => (
            <li key={s.id}>
              <button
                type="button"
                className={styles.row}
                aria-pressed={selected === s.id}
                onClick={() => {
                  onSelect(s.id);
                }}
              >
                <Thumbnail
                  documentId={firstDocument(s.id)?.id ?? null}
                  label={
                    firstDocument(s.id)
                      ? `First page of ${firstDocument(s.id)?.original_filename ?? ""}`
                      : "No documents yet"
                  }
                />
                <span className={styles.rowMain}>
                  <span className={styles.rowTitle} title={s.name}>
                    {s.name}
                  </span>
                  <span className={styles.rowMeta}>{s.reference ?? "No reference"}</span>
                </span>
                {shipmentBadge(s.status)}
                <time className={styles.rowTime} dateTime={s.created_at}>
                  {relativeTime(s.created_at)}
                </time>
              </button>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}

/** Icons for the audit event types the backend writes; other types get a neutral icon. */
const EVENT_ICONS: Record<string, ReactNode> = {
  shipment_created: <FileText />,
  shipment_updated: <FileText />,
  shipment_deleted: <Trash2 />,
  shipment_approved: <BadgeCheck />,
  shipment_approval_invalidated: <TriangleAlert />,
  upload_accepted: <Upload />,
  upload_duplicate: <Upload />,
  upload_rejected: <FileX />,
  document_classified: <Tags />,
  document_finalized: <CircleCheck />,
  document_failed: <FileX />,
  document_deleted: <Trash2 />,
  document_reprocess_requested: <RotateCw />,
  job_enqueued: <ListOrdered />,
  job_claimed: <Play />,
  job_resumed: <Play />,
  job_paused: <Pause />,
  job_succeeded: <CircleCheck />,
  job_failed: <TriangleAlert />,
  job_cancelled: <Pause />,
  field_reviewed: <UserCheck />,
  exception_created: <TriangleAlert />,
  exception_status_changed: <TriangleAlert />,
};

export function RecentActivity({
  events,
  selected,
  onSelect,
}: {
  events: AuditEvent[] | undefined;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <div className={styles.list}>
      <h2 className={styles.listTitle}>Recent activity</h2>
      <ul className={styles.rows}>
        {events === undefined ? (
          <SkeletonRows n={5} />
        ) : events.length === 0 ? (
          <li className={styles.rowEmpty}>No activity yet.</li>
        ) : (
          events.map((e) => (
            <li key={e.id}>
              <button
                type="button"
                className={styles.row}
                aria-pressed={selected === e.id}
                onClick={() => {
                  onSelect(e.id);
                }}
              >
                <span className={styles.eventIcon} aria-hidden="true">
                  {EVENT_ICONS[e.event_type] ?? <FileSearch />}
                </span>
                <span className={styles.rowMain}>
                  <span className={styles.rowTitle}>{humanize(e.event_type)}</span>
                  <span className={styles.rowMeta}>{e.actor}</span>
                </span>
                <time className={styles.rowTime} dateTime={e.created_at}>
                  {relativeTime(e.created_at)}
                </time>
              </button>
            </li>
          ))
        )}
      </ul>
    </div>
  );
}

/* ---------------------------------------------------------------- how it works */

const PRINCIPLES: { icon: ReactNode; title: string; text: string }[] = [
  {
    icon: <FileSearch />,
    title: "Evidence for every value.",
    text: "Each extracted value cites its page and a source excerpt, checked against that page's text. If the excerpt cannot be found, the value is marked uncertain.",
  },
  {
    icon: <ShieldCheck />,
    title: "Rules in code, not in the model.",
    text: "Arithmetic, formats and container check digits are validated by deterministic rules with stated tolerances. The model never decides whether a value is valid.",
  },
  {
    icon: <GitCompareArrows />,
    title: "Documents checked against each other.",
    text: "Weights, package counts, containers, references and parties are reconciled across a shipment's documents. A conflict becomes an exception; neither value is silently picked.",
  },
  {
    icon: <UserCheck />,
    title: "People have the last word.",
    text: "Reviewers confirm or correct values and resolve exceptions. AI never overwrites a human-confirmed value, and every action is written to the audit trail.",
  },
  {
    icon: <FlaskConical />,
    title: "Synthetic documents only.",
    text: "CargoMind is developed and evaluated on generated, synthetic shipment documents. Uploaded documents are read by the Google Gemini API free tier, which may use inputs to improve Google's products — upload only synthetic or public documents.",
  },
];

export function HowItWorks() {
  return (
    <section className={styles.section} aria-labelledby="how-h">
      <Reveal className={styles.sectionHead}>
        <h2 id="how-h" className={styles.h2}>
          How CargoMind works.
        </h2>
      </Reveal>
      <div className={styles.principles}>
        {PRINCIPLES.map((p) => (
          <Reveal key={p.title} className={styles.principle}>
            <span className={styles.principleIcon} aria-hidden="true">
              {p.icon}
            </span>
            <h3 className={styles.principleTitle}>{p.title}</h3>
            <p className={styles.principleText}>{p.text}</p>
          </Reveal>
        ))}
      </div>
    </section>
  );
}

/* ---------------------------------------------------------------- onboarding (empty DB) */

const FIRST_STEPS: { title: string; text: string }[] = [
  { title: "Create a shipment", text: "Name it after the consignment. It groups its documents." },
  {
    title: "Upload its documents",
    text: "PDF, PNG or JPEG: invoices, packing lists, bills of lading.",
  },
  {
    title: "CargoMind reads and checks",
    text: "AI extracts each value with its evidence; code validates and reconciles.",
  },
  {
    title: "Review and export",
    text: "Confirm values, resolve exceptions, then export JSON or CSV.",
  },
];

export function Onboarding({ onNewShipment }: { onNewShipment: () => void }) {
  return (
    <section className={styles.onboarding} aria-labelledby="start-h">
      <div className={styles.sectionHead}>
        <h2 id="start-h" className={styles.h2}>
          Start with your first shipment.
        </h2>
        <p className={styles.lede}>
          There is nothing here yet. This is what happens once you add a shipment.
        </p>
      </div>
      <ol className={styles.firstSteps}>
        {FIRST_STEPS.map((s, i) => (
          <li key={s.title} className={styles.firstStep}>
            <span className={styles.firstIndex} aria-hidden="true">
              {i + 1}
            </span>
            <span className={styles.firstTitle}>{s.title}</span>
            <span className={styles.firstText}>{s.text}</span>
            {i === 0 ? (
              <button type="button" className={styles.link} onClick={onNewShipment}>
                New shipment <ChevronRight aria-hidden="true" />
              </button>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
