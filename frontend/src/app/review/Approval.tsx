import { CheckCircle2, Lock } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { ApiError } from "../../api/client";
import { useApprovalState, useApproveShipment } from "../../api/queries";
import type { ApprovalItem, ApprovalState } from "../../api/types";
import { Button } from "../../components/Button/Button";
import { Dialog } from "../../components/Dialog/Dialog";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { dateTime, plural } from "../home/format";
import { setReviewer, useReviewer } from "../reviewer";
import { documentBadge, failureText, pauseExplanation } from "../shipments/labels";
import { BLOCKER_TEXT, exceptionBadge, headingFor, severityBadge } from "./labels";
import { RECORDED } from "../../recorded/mode";
import { ReadOnlyNote } from "../../recorded/ReadOnlyNote";
import styles from "./Review.module.css";

const SHOWN = 6;

/** "12 open exceptions · 2 conditions no longer present · 1 document not ready". */
export function blockerSummary(state: ApprovalState): string {
  return state.blockers
    .map((b) => {
      const n = b.items.length;
      if (b.code === "no_documents") return "no documents";
      if (b.code === "open_exceptions") return `${String(n)} open ${plural(n, "exception")}`;
      if (b.code === "source_changed") {
        return `${String(n)} ${plural(n, "condition")} no longer present`;
      }
      return `${String(n)} ${plural(n, "document")} not ready`;
    })
    .join(" · ");
}

/** The approval state in the shipment header, in plain words. */
export function ApprovalLine({ state }: { state: ApprovalState | undefined }) {
  if (!state) return <span className={styles.approvalLine}>Checking approval…</span>;
  if (state.approved && state.last_approval) {
    return (
      <span className={styles.approvalLine} data-testid="approval-line" tabIndex={-1}>
        Approved by {state.last_approval.reviewer} ·{" "}
        <time dateTime={state.last_approval.at}>{dateTime(state.last_approval.at)}</time>
      </span>
    );
  }
  if (state.approval_removed) {
    return (
      <span className={styles.approvalLine} data-tone="removed" data-testid="approval-line">
        Approval removed: {state.approval_removed.document_name ?? "a document"} was processed again
        · <time dateTime={state.approval_removed.at}>{dateTime(state.approval_removed.at)}</time>
      </span>
    );
  }
  return (
    <span className={styles.approvalLine} data-testid="approval-line">
      {state.ready ? "Not approved · ready to approve" : `Not approved · ${blockerSummary(state)}`}
    </span>
  );
}

function itemLabel(item: ApprovalItem): string {
  if (item.kind !== "exception" || !item.exception_kind) return item.label;
  return headingFor({
    kind: item.exception_kind,
    title: item.label,
    fields: item.fields ?? [],
    page: item.page ?? null,
    rule_id: item.rule_id ?? null,
  });
}

function itemLink(shipmentId: string, item: ApprovalItem): string {
  if (item.kind === "exception")
    return `/shipments/${shipmentId}?tab=exceptions&exception=${item.id}`;
  if (item.status === "failed") return `/shipments/${shipmentId}/documents/${item.id}`;
  return `/shipments/${shipmentId}?tab=documents`;
}

function Blockers({
  state,
  shipmentId,
  onGo,
}: {
  state: ApprovalState;
  shipmentId: string;
  onGo: (to: string) => void;
}) {
  return (
    <div className={styles.blockers}>
      {state.blockers.map((b) => {
        const text = BLOCKER_TEXT[b.code];
        return (
          <section key={b.code} className={styles.blocker} data-code={b.code}>
            <h3 className={styles.blockerTitle}>
              {text?.title ?? b.code}
              {b.items.length ? <span className={styles.count}>{b.items.length}</span> : null}
            </h3>
            <p className={styles.meta}>{text?.text}</p>
            {b.items.length ? (
              <ul className={styles.blockerItems}>
                {b.items.slice(0, SHOWN).map((item) => {
                  const badge =
                    item.kind === "exception"
                      ? severityBadge(item.severity ?? "")
                      : documentBadge(item.status);
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        className={styles.blockerItem}
                        onClick={() => {
                          onGo(itemLink(shipmentId, item));
                        }}
                      >
                        <StatusBadge status={badge.tone} label={badge.label} dot />
                        <span className={styles.blockerLabel}>{itemLabel(item)}</span>
                        <span className={styles.blockerMeta}>
                          {item.kind === "exception"
                            ? [item.documents?.join(", "), exceptionBadge(item.status).label]
                                .filter(Boolean)
                                .join(" · ")
                            : item.reason
                              ? failureText(item.reason)
                              : item.pause_reason
                                ? pauseExplanation(item.pause_reason).title
                                : ""}
                        </span>
                      </button>
                    </li>
                  );
                })}
                {b.items.length > SHOWN ? (
                  <li>
                    <button
                      type="button"
                      className={styles.blockerMore}
                      onClick={() => {
                        onGo(
                          b.code === "documents_not_ready"
                            ? `/shipments/${shipmentId}?tab=documents`
                            : `/shipments/${shipmentId}?tab=exceptions`,
                        );
                      }}
                    >
                      and {b.items.length - SHOWN} more in the{" "}
                      {b.code === "documents_not_ready" ? "Documents" : "Exceptions"} tab
                    </button>
                  </li>
                ) : null}
              </ul>
            ) : null}
          </section>
        );
      })}
      {state.api_code ? (
        <p className={styles.meta}>
          An approve request now would be refused: HTTP 409 · {state.api_code}.
        </p>
      ) : null}
    </div>
  );
}

/**
 * Approve (spec AC-41, AC-96). When approval is blocked, the button opens the reasons, each
 * linking to where it is fixed; when it is ready, it asks for the reviewer and approves.
 * The API decides; a refusal shows its own message.
 */
export function ApproveButton({ shipmentId }: { shipmentId: string }) {
  const approval = useApprovalState(shipmentId);
  const approve = useApproveShipment(shipmentId);
  const navigate = useNavigate();
  const toast = useToast();
  const reviewer = useReviewer();
  const [open, setOpen] = useState(false);
  const [who, setWho] = useState(reviewer);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const formId = useId();
  const state = approval.data;
  // Approving removes this button (the header then says who approved): focus moves to that
  // line instead of falling to <body>, so a keyboard user keeps their place.
  const justApproved = useRef(false);
  useEffect(() => {
    if (state?.approved && justApproved.current) {
      justApproved.current = false;
      document.querySelector<HTMLElement>('[data-testid="approval-line"]')?.focus();
    }
  }, [state?.approved]);
  if (!state || state.approved) return null;
  const blocked = !state.ready;
  const name = (who || reviewer).trim();

  const close = () => {
    setOpen(false);
    setError(null);
  };
  const submit = () => {
    if (!name || RECORDED) return; // the recorded demo never sends a write
    if (name !== reviewer) setReviewer(name);
    approve.mutate(note.trim() ? { reviewer: name, note: note.trim() } : { reviewer: name }, {
      onSuccess: () => {
        justApproved.current = true;
        close();
        toast.show({ tone: "success", title: "Shipment approved", text: `Recorded for ${name}.` });
      },
      onError: (err) => {
        setError(
          err instanceof ApiError
            ? `${err.message} (HTTP ${String(err.status)} · ${err.code}). The reasons below are refreshed.`
            : "The approval was not saved.",
        );
        void approval.refetch();
      },
    });
  };

  const button = (
    <Button
      variant={blocked ? "secondary" : "primary"}
      icon={blocked ? <Lock /> : <CheckCircle2 />}
      onClick={() => {
        setWho(reviewer);
        setOpen(true);
      }}
      data-testid="approve-button"
    >
      Approve
    </Button>
  );
  return (
    <>
      {blocked ? <Tooltip content={`Not yet: ${blockerSummary(state)}`}>{button}</Tooltip> : button}
      <Dialog
        open={open}
        onClose={close}
        title={blocked ? "This shipment can't be approved yet" : "Approve this shipment?"}
        description={
          blocked
            ? "Approval needs every document processed and every exception resolved or dismissed by a person."
            : "Every document is processed and no exception is open or in review. Approval is recorded in the audit trail with your name."
        }
        footer={
          blocked ? (
            <Button variant="secondary" onClick={close} data-autofocus>
              Close
            </Button>
          ) : (
            <>
              <Button variant="secondary" onClick={close}>
                Cancel
              </Button>
              <Button
                type="submit"
                form={formId}
                loading={approve.isPending}
                disabled={!name || RECORDED}
              >
                Approve shipment
              </Button>
            </>
          )
        }
      >
        {RECORDED && !blocked ? <ReadOnlyNote /> : null}
        <div className={styles.dialogBody}>
          {state.approval_removed ? (
            <p className={styles.notice} role="note">
              Approved earlier by {state.last_approval?.reviewer ?? "a reviewer"}. The approval was
              removed on{" "}
              <time dateTime={state.approval_removed.at}>
                {dateTime(state.approval_removed.at)}
              </time>{" "}
              because {state.approval_removed.document_name ?? "a document"} was processed again.
            </p>
          ) : null}
          {blocked ? (
            <Blockers
              state={state}
              shipmentId={shipmentId}
              onGo={(to) => {
                close();
                void navigate(to);
              }}
            />
          ) : (
            <form
              id={formId}
              className={styles.form}
              onSubmit={(e) => {
                e.preventDefault();
                submit();
              }}
            >
              <TextField
                label="Your name (reviewer)"
                value={who}
                data-autofocus
                onChange={(e) => {
                  setWho(e.target.value);
                }}
                hint="Recorded with the approval. Kept in this browser."
              />
              <TextField
                label="Note (optional)"
                value={note}
                maxLength={5000}
                onChange={(e) => {
                  setNote(e.target.value);
                }}
              />
              {error ? <p className={styles.error}>{error}</p> : null}
            </form>
          )}
        </div>
      </Dialog>
    </>
  );
}
