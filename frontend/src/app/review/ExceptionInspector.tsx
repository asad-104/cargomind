import { Undo2 } from "lucide-react";
import { useEffect, useId, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ApiError } from "../../api/client";
import { useExceptionDetail, useReviewException } from "../../api/queries";
import type { ExceptionDetail, ExceptionRow, ExceptionStatus } from "../../api/types";
import { Button } from "../../components/Button/Button";
import { Kbd } from "../../components/Kbd/Kbd";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import { dateTime } from "../home/format";
import { setReviewer, useReviewer } from "../reviewer";
import { EvidenceCard, InspectLink, PairView } from "./Evidence";
import {
  EXC_STATUS,
  LIFECYCLE_ERRORS,
  SOURCE_CHANGED_TEXT,
  exceptionBadge,
  headingFor,
  kindLabel,
  severityBadge,
} from "./labels";
import { RECORDED } from "../../recorded/mode";
import { ReadOnlyNote } from "../../recorded/ReadOnlyNote";
import { focusWhenVisible } from "../../lib/focus";
import styles from "./Review.module.css";

export type TriageAction = "start" | "resolve" | "dismiss" | "reopen";
/** The open lifecycle form (resolve, dismiss, reopen), held by the list so R and D work. */
export type TriageForm = { action: TriageAction; id: string } | null;

const TARGET: Record<TriageAction, ExceptionStatus> = {
  start: "in_review",
  resolve: "resolved",
  dismiss: "dismissed",
  reopen: "open",
};

/** Which actions the lifecycle (AC-37) allows from a status. */
export function allowed(status: ExceptionStatus): TriageAction[] {
  if (status === "open") return ["start"];
  if (status === "in_review") return ["resolve", "dismiss", "reopen"];
  return ["reopen"];
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.section}>
      <h3 className={styles.sectionTitle}>{title}</h3>
      {children}
    </section>
  );
}

function Source({ detail }: { detail: ExceptionDetail }) {
  const src = detail.source;
  const names = Object.fromEntries(detail.documents.map((d) => [d.id, d.filename]));
  const sid = detail.shipment_id;
  if (!src) {
    return (
      <p className={styles.meta}>
        The stored result behind this exception no longer exists, for example because its document
        was reprocessed under a newer pipeline or deleted. The exception itself is kept until a
        person closes it.
      </p>
    );
  }
  if (src.kind === "reconciliation") {
    return (
      <PairView
        pair={{
          status: src.status ?? "",
          explanation: src.explanation ?? "",
          a: src.a ?? null,
          b: src.b ?? null,
          value_a: src.value_a ?? null,
          value_b: src.value_b ?? null,
          document_a_id: src.document_a_id ?? "",
          document_b_id: src.document_b_id ?? "",
        }}
        shipmentId={sid}
        names={names}
      />
    );
  }
  if (src.kind === "validation") {
    const passed = src.result === "passed";
    return (
      <div className={styles.stack}>
        <div className={styles.pairHead}>
          <StatusBadge
            status={passed ? "validated" : "mismatch"}
            label={passed ? "Rule passes now" : "Rule failed"}
            dot
          />
          <span className={styles.pairText}>
            {src.rule_id}: {src.rule_name}
          </span>
        </div>
        <p className={styles.meta}>{src.explanation}</p>
        {src.expected !== null || src.actual !== null ? (
          <dl className={styles.facts}>
            <dt>Expected</dt>
            <dd>{src.expected ?? "—"}</dd>
            <dt>Actual</dt>
            <dd>{src.actual ?? "—"}</dd>
          </dl>
        ) : null}
        <div className={styles.sides}>
          {(src.fields ?? []).map((f) => (
            <EvidenceCard key={f.field_id} ev={f} shipmentId={sid} />
          ))}
        </div>
      </div>
    );
  }
  if (src.kind === "proposal") {
    return (
      <div className={styles.sides}>
        <EvidenceCard ev={src.field} shipmentId={sid} />
        <div className={styles.side} data-tone="proposal">
          <span className={styles.sideDoc}>AI proposal (not applied)</span>
          <span className={styles.sideValue}>{src.proposal_value ?? "—"}</span>
          <span className={styles.sideMeta}>
            A later run read this value. The human-confirmed value is kept; AI never overwrites it.
          </span>
        </div>
      </div>
    );
  }
  return (
    <div className={styles.stack}>
      <p className={styles.meta}>
        Page {src.page ?? "?"} of {src.document_name} was not read, so its fields are missing rather
        than guessed. {src.explanation}
      </p>
      {src.document_id ? (
        <InspectLink
          shipmentId={sid}
          documentId={src.document_id}
          label="Open the document"
          name={`Open the document ${src.document_name ?? ""} in Inspection`.replace("  ", " ")}
        />
      ) : null}
    </div>
  );
}

const ACTION_LABEL: Record<TriageAction, string> = {
  start: "Start review",
  resolve: "Resolve",
  dismiss: "Dismiss",
  reopen: "Reopen",
};
const ACTION_KEY: Partial<Record<TriageAction, string>> = {
  start: "S",
  resolve: "R",
  dismiss: "D",
};

/** Lifecycle actions through the existing write endpoint, one user action each. */
function Actions({
  row,
  mode,
  onMode,
  onDone,
}: {
  row: ExceptionRow;
  mode: TriageAction | null;
  onMode: (action: TriageAction | null) => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const reviewer = useReviewer();
  const [who, setWho] = useState(reviewer);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const review = useReviewException();
  const inputId = useId();
  const actions = allowed(row.status);

  const send = (action: TriageAction, value: string) => {
    if (RECORDED) return; // the recorded demo never sends a write
    const name = (who || reviewer).trim();
    if (!name) {
      setError(LIFECYCLE_ERRORS.reviewer_required ?? "");
      return;
    }
    if (name !== reviewer) setReviewer(name);
    const body = {
      reviewer: name,
      status: TARGET[action],
      ...(action === "dismiss" ? { reason: value } : value.trim() ? { note: value } : {}),
    };
    review.mutate(
      { id: row.id, shipmentId: row.shipment_id, body },
      {
        onSuccess: (next) => {
          onMode(null);
          setText("");
          setError(null);
          toast.show({
            tone: "success",
            title: `Exception ${EXC_STATUS[next.status]?.label.toLowerCase() ?? next.status}`,
            text: row.title,
          });
          onDone();
        },
        onError: (e) => {
          const code = e instanceof ApiError ? e.code : "";
          const message = LIFECYCLE_ERRORS[code] ?? (e instanceof Error ? e.message : "");
          if (e instanceof ApiError && e.status === 422) setError(message);
          else {
            onMode(null);
            toast.show({ tone: "error", title: "Not saved", text: message });
          }
        },
      },
    );
  };

  const begin = (action: TriageAction) => {
    setError(null);
    if (action === "start") send("start", "");
    else {
      onMode(action);
      setText("");
    }
  };

  // The note takes focus when the action opens (also when the panel is still appearing).
  useEffect(() => {
    if (!mode) return;
    return focusWhenVisible(() => document.getElementById(inputId));
  }, [mode, inputId]);

  const needsName = !(who || reviewer).trim();
  const required = mode === "dismiss" || (mode === "reopen" && row.status !== "in_review");

  return (
    <Section title="Review">
      {needsName || who !== reviewer ? (
        <TextField
          label="Your name (reviewer)"
          value={who}
          onChange={(e) => {
            setWho(e.target.value);
          }}
          hint="Recorded with every action. Kept in this browser."
        />
      ) : (
        <p className={styles.meta}>Reviewing as {reviewer}</p>
      )}
      {mode ? (
        <form
          className={styles.form}
          onSubmit={(e) => {
            e.preventDefault();
            send(mode, text);
          }}
        >
          <TextField
            id={inputId}
            label={
              mode === "dismiss"
                ? "Reason for dismissing (required)"
                : required
                  ? "Note: why reopen (required)"
                  : "Note (optional)"
            }
            value={text}
            maxLength={5000}
            onChange={(e) => {
              setText(e.target.value);
            }}
            {...(error ? { error } : {})}
          />
          <div className={styles.actions}>
            <Button
              variant="secondary"
              type="button"
              onClick={() => {
                onMode(null);
                setError(null);
              }}
            >
              Cancel
            </Button>
            <Button type="submit" loading={review.isPending} disabled={needsName || RECORDED}>
              {ACTION_LABEL[mode]}
            </Button>
          </div>
        </form>
      ) : (
        <>
          <div className={styles.actionsStart}>
            {actions.map((a) => (
              <Button
                key={a}
                variant={a === "reopen" ? "secondary" : "primary"}
                {...(a === "reopen" ? { icon: <Undo2 /> } : {})}
                loading={review.isPending && a === "start"}
                disabled={needsName || RECORDED}
                onClick={() => {
                  begin(a);
                }}
              >
                {a === "reopen" && row.status === "in_review" ? "Back to open" : ACTION_LABEL[a]}
              </Button>
            ))}
          </div>
          {error ? <p className={styles.error}>{error}</p> : null}
          {RECORDED ? <ReadOnlyNote /> : null}
          <p className={styles.meta}>
            An open exception is started (In review) before it is resolved or dismissed. Nothing is
            resolved automatically.
          </p>
          <p className={styles.shortcutHints}>
            {Object.entries(ACTION_KEY).map(([a, k]) => (
              <span key={a} className={styles.shortcutHint}>
                <Kbd keys={[k]} /> {ACTION_LABEL[a as TriageAction]}
              </span>
            ))}
          </p>
        </>
      )}
    </Section>
  );
}

const EVENT_TEXT: Record<string, string> = {
  created: "Created by the pipeline",
  source_changed: "Condition no longer present (a later run)",
  source_restored: "Condition present again (a later run)",
};

/** The selected exception: what it says, the stored result behind it, actions, history. */
export function ExceptionInspector({
  row,
  mode,
  onMode,
  onDone,
  showShipment,
}: {
  row: ExceptionRow;
  mode: TriageAction | null;
  onMode: (action: TriageAction | null) => void;
  onDone: () => void;
  showShipment: boolean;
}) {
  const detail = useExceptionDetail(row.id);
  const sev = severityBadge(row.severity);
  const st = exceptionBadge(row.status);
  const open = row.status === "open" || row.status === "in_review";
  return (
    <div className={styles.inspector}>
      <div className={styles.inspHead}>
        <span className={styles.inspValue}>{headingFor(row)}</span>
        <span className={styles.badges}>
          <StatusBadge status={sev.tone} label={sev.label} dot />
          <StatusBadge status={st.tone} label={st.label} dot />
          <span className={styles.meta}>{kindLabel(row)}</span>
        </span>
        {showShipment ? (
          <Link className={styles.inspectLink} to={`/shipments/${row.shipment_id}?tab=exceptions`}>
            {row.shipment_name}
          </Link>
        ) : null}
      </div>
      {row.source_changed && open ? (
        <div className={styles.notice} role="note">
          <strong>{SOURCE_CHANGED_TEXT}.</strong> A later run no longer shows this problem. It stays{" "}
          {st.label.toLowerCase()} until a person closes it.
        </div>
      ) : null}
      <Section title="Description">
        <p className={styles.body}>{row.explanation}</p>
        {row.dismiss_reason ? (
          <p className={styles.meta}>Dismissed because: {row.dismiss_reason}</p>
        ) : null}
        {row.resolution_note ? <p className={styles.meta}>Note: {row.resolution_note}</p> : null}
      </Section>
      <Section title="Evidence">
        {detail.isPending ? (
          <Skeleton shape="block" height="var(--size-drop)" label="Loading evidence" />
        ) : detail.data ? (
          <Source detail={detail.data} />
        ) : (
          <p className={styles.meta}>The evidence could not be loaded.</p>
        )}
      </Section>
      <Actions
        key={`${row.id}:${row.status}`}
        row={row}
        mode={mode}
        onMode={onMode}
        onDone={onDone}
      />
      <Section title="History">
        {detail.data ? (
          <ol className={styles.history}>
            {detail.data.history.map((h, i) => (
              <li key={`${h.at}-${String(i)}`}>
                <span>
                  {h.event === "status_changed" ? (
                    <>
                      <strong>{h.actor}</strong>:{" "}
                      {EXC_STATUS[h.from_status ?? ""]?.label ?? h.from_status} →{" "}
                      {EXC_STATUS[h.to_status ?? ""]?.label ?? h.to_status}
                    </>
                  ) : (
                    (EVENT_TEXT[h.event] ?? h.event)
                  )}
                </span>
                <time className={styles.meta} dateTime={h.at}>
                  {dateTime(h.at)}
                </time>
                {h.note ? <span className={styles.meta}>“{h.note}”</span> : null}
              </li>
            ))}
          </ol>
        ) : (
          <Skeleton shape="text" width="60%" label="Loading history" />
        )}
      </Section>
    </div>
  );
}
