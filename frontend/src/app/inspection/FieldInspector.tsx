import { Check, Pencil } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { ApiError, errorCode } from "../../api/client";
import { useFieldHistory, useReviewField } from "../../api/queries";
import type {
  DocumentDetail,
  Field,
  FieldEvidence,
  ReconciliationResult,
  ValidationResult,
} from "../../api/types";
import { Button } from "../../components/Button/Button";
import { fieldDomId } from "./FieldsPane";
import { Select } from "../../components/Select/Select";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import { dateTime, humanize } from "../home/format";
import { setReviewer, useReviewer } from "../reviewer";
import {
  KIND_TAG,
  LOCATE_REASONS,
  MATCH_TYPES,
  fieldKind,
  fieldLabel,
  reconciliationBadge,
} from "./fieldModel";
import { RECORDED } from "../../recorded/mode";
import { ReadOnlyNote } from "../../recorded/ReadOnlyNote";
import { focusWhenVisible } from "../../lib/focus";
import styles from "./Inspection.module.css";

const SOURCES: Record<string, string> = {
  text_layer: "PDF text layer",
  ocr: "OCR (Tesseract)",
  unavailable: "No independent text",
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.inspSection}>
      <h3 className={styles.inspTitle}>{title}</h3>
      {children}
    </section>
  );
}

/** Structured correction input by field kind; returns the value string to send. */
function CorrectionInput({
  kind,
  initial,
  onValue,
  error,
}: {
  kind: string;
  initial: string;
  onValue: (v: string) => void;
  error: string | undefined;
}) {
  const parts = /^\s*([\d.,]+)\s*(\S*)\s*$/.exec(initial);
  const [number, setNumber] = useState(parts?.[1] ?? "");
  const [unit, setUnit] = useState(parts?.[2] || (kind === "weight" ? "kg" : ""));
  const errorProps = error ? { error } : {};
  if (kind === "weight" || kind === "quantity") {
    return (
      <div className={styles.correctRow}>
        <TextField
          label={kind === "weight" ? "Weight" : "Quantity"}
          inputMode="decimal"
          value={number}
          data-autofocus
          hint="Use a dot for decimals, e.g. 1250.5"
          onChange={(e) => {
            setNumber(e.target.value);
            onValue(`${e.target.value.trim()} ${unit}`.trim());
          }}
          {...errorProps}
        />
        {kind === "weight" ? (
          <Select
            label="Unit"
            value={unit}
            options={[
              { value: "kg", label: "kg" },
              { value: "lb", label: "lb" },
              { value: "t", label: "t" },
            ]}
            onChange={(e) => {
              setUnit(e.target.value);
              onValue(`${number.trim()} ${e.target.value}`.trim());
            }}
          />
        ) : (
          <TextField
            label="Unit (optional)"
            value={unit}
            onChange={(e) => {
              setUnit(e.target.value);
              onValue(`${number.trim()} ${e.target.value.trim()}`.trim());
            }}
          />
        )}
      </div>
    );
  }
  if (kind === "date") {
    return (
      <TextField
        label="Date (ISO)"
        type="date"
        defaultValue={/^\d{4}-\d{2}-\d{2}$/.test(initial) ? initial : ""}
        data-autofocus
        onChange={(e) => {
          onValue(e.target.value);
        }}
        {...errorProps}
      />
    );
  }
  const numeric = kind === "money" || kind === "count";
  return (
    <TextField
      label={kind === "currency" ? "Currency (ISO 4217)" : "Corrected value"}
      defaultValue={initial}
      inputMode={numeric ? "decimal" : undefined}
      maxLength={kind === "currency" ? 3 : 2000}
      data-autofocus
      {...(numeric ? { hint: "Use a dot for decimals, e.g. 1234.56" } : {})}
      onChange={(e) => {
        onValue(kind === "currency" ? e.target.value.toUpperCase() : e.target.value);
      }}
      {...errorProps}
    />
  );
}

export function FieldInspector({
  field,
  evidence,
  evidenceLoading,
  validations,
  reconciliation,
  documents,
  shipmentId,
  editing,
  onEditing,
}: {
  field: Field;
  evidence: FieldEvidence | undefined;
  evidenceLoading: boolean;
  validations: ValidationResult[];
  reconciliation: ReconciliationResult[];
  documents: DocumentDetail[];
  shipmentId: string;
  editing: boolean;
  onEditing: (on: boolean) => void;
}) {
  const toast = useToast();
  const reviewer = useReviewer();
  const [who, setWho] = useState(reviewer);
  const [note, setNote] = useState("");
  const [value, setValue] = useState(field.value ?? "");
  // E (or the Correct button) opens the editor with focus in its value input, so a keyboard
  // user types straight away instead of tabbing across from the field list.
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!editing) return;
    return focusWhenVisible(
      () => root.current?.querySelector<HTMLElement>("[data-autofocus]") ?? null,
    );
  }, [editing]);
  const history = useFieldHistory(field.id);
  const review = useReviewField(field.document_id, shipmentId);
  const kind = fieldKind(field.field_path);
  const docName = (id: string) =>
    documents.find((d) => d.id === id)?.original_filename ?? "another document";

  const rules = validations.filter((v) => v.field_ids.includes(field.id));
  const recs = field.reconciliation
    .map((r) => reconciliation.find((x) => x.id === r.result_id))
    .filter((r): r is ReconciliationResult => !!r);

  const ambiguous =
    review.error instanceof ApiError && review.error.status === 422
      ? `This value can't be read without guessing. ${review.error.message}`
      : undefined;

  // The editor's buttons disappear when it closes: focus goes back to the field's row in the
  // list, never to <body> (keyboard users keep their place).
  const returnFocus = () => {
    if (root.current?.contains(document.activeElement)) {
      document.getElementById(fieldDomId(field.id))?.focus();
    }
  };

  const submit = (action: "confirm" | "correct") => {
    const name = (who || reviewer).trim();
    if (!name || RECORDED) return; // the recorded demo never sends a write
    if (name !== reviewer) setReviewer(name);
    review.mutate(
      {
        fieldId: field.id,
        body: {
          reviewer: name,
          action,
          ...(action === "correct" ? { value: value.trim() } : {}),
          ...(note.trim() ? { note: note.trim() } : {}),
        },
      },
      {
        onSuccess: () => {
          returnFocus();
          toast.show({
            tone: "success",
            title: action === "confirm" ? "Value confirmed" : "Correction saved",
            text: fieldLabel(field.field_path),
          });
          setNote("");
          onEditing(false);
        },
        onError: (error) => {
          if (error instanceof ApiError && error.status === 422) return; // shown inline
          toast.show({
            tone: "error",
            title: "Review not saved",
            text: errorCode(error) ?? "Unknown error",
          });
        },
      },
    );
  };

  const needsName = !(who || reviewer).trim();
  const human = field.value_kind === "human_confirmed";
  const located = evidence?.occurrences.length ?? 0;

  return (
    <div ref={root} className={styles.inspector} data-testid="field-inspector">
      <header className={styles.inspHead}>
        <span className={styles.inspLabel}>{fieldLabel(field.field_path)}</span>
        <span className={styles.inspValue}>{field.value ?? "Not stated"}</span>
        {field.value !== null ? <ValueKindTag kind={KIND_TAG[field.value_kind]} /> : null}
        {field.review_status === "corrected" ? (
          <p className={styles.muted}>
            Corrected by {field.reviewed_by}. The AI read “{field.raw_value ?? "—"}”.
          </p>
        ) : human ? (
          <p className={styles.muted}>Confirmed by {field.reviewed_by}.</p>
        ) : null}
        {field.proposal_value !== null ? (
          <div className={styles.proposal} role="note">
            <strong>AI proposal (not applied)</strong>
            <span>{field.proposal_value}</span>
            <span className={styles.muted}>
              A later run read a different value. The human-confirmed value is kept; AI never
              overwrites it.
            </span>
          </div>
        ) : null}
      </header>

      <Section title="Evidence">
        {field.source_excerpt ? (
          <blockquote className={styles.excerpt}>{field.source_excerpt}</blockquote>
        ) : (
          <p className={styles.muted}>No excerpt was given for this value.</p>
        )}
        <p className={styles.meta}>
          Page {field.page_number}
          {evidence?.page_source
            ? ` · ${SOURCES[evidence.page_source] ?? evidence.page_source}`
            : ""}
        </p>
        <div className={styles.verify}>
          {field.excerpt_verified ? (
            <StatusBadge status="validated" label="Excerpt verified" dot />
          ) : field.source_excerpt ? (
            <StatusBadge status="review" label="Not verified" dot />
          ) : null}
          <span className={styles.muted}>
            {field.excerpt_verified
              ? (MATCH_TYPES[field.excerpt_match_type ?? ""] ?? "Found on the page.")
              : (field.uncertain_reason ?? field.null_reason ?? "")}
            {field.value_in_excerpt === false ? " The value is not contained in its excerpt." : ""}
          </span>
        </div>
        {evidenceLoading ? (
          <Skeleton shape="text" width="70%" label="Locating the excerpt" />
        ) : evidence ? (
          <p className={styles.meta} data-testid="locate-status">
            {located === 1
              ? `Highlighted on page ${String(evidence.page)} (${evidence.method === "ocr_words" ? "OCR word boxes" : "text-layer positions"}).`
              : located > 1
                ? `Appears ${String(located)} times on page ${String(evidence.page)}; all are highlighted.`
                : (LOCATE_REASONS[evidence.reason ?? ""] ?? "Not highlighted.")}
          </p>
        ) : null}
      </Section>

      <Section title="Provenance">
        <dl className={styles.facts}>
          <dt>Provider</dt>
          <dd>{field.provider}</dd>
          <dt>Model</dt>
          <dd>{field.model}</dd>
          <dt>Model version</dt>
          <dd>{field.model_version}</dd>
          <dt>Prompt</dt>
          <dd>{field.prompt_version}</dd>
          <dt>Pipeline</dt>
          <dd>{field.pipeline_version}</dd>
          <dt>Schema</dt>
          <dd>
            {field.schema_attempt === 1
              ? "Valid on the first attempt"
              : field.schema_attempt
                ? `Valid on attempt ${String(field.schema_attempt)}`
                : "—"}
          </dd>
        </dl>
      </Section>

      <Section title="Validation">
        {rules.length ? (
          <ul className={styles.results}>
            {rules.map((r) => (
              <li key={r.id}>
                <span className={styles.resultHead}>
                  <StatusBadge
                    status={
                      r.result === "pass"
                        ? "validated"
                        : r.result === "fail"
                          ? "mismatch"
                          : "paused"
                    }
                    label={
                      r.result === "pass"
                        ? "Passed"
                        : r.result === "fail"
                          ? "Failed"
                          : "Not applicable"
                    }
                    dot
                  />
                  <strong>{r.rule_id}</strong> {r.rule_name}
                </span>
                <span className={styles.muted}>{r.explanation}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className={styles.muted}>No deterministic rule reads this field.</p>
        )}
      </Section>

      <Section title="Across documents">
        {recs.length ? (
          <ul className={styles.results}>
            {recs.map((r) => {
              const b = reconciliationBadge(r.status);
              const other =
                r.document_a_id === field.document_id ? r.document_b_id : r.document_a_id;
              const theirs = r.document_a_id === field.document_id ? r.value_b : r.value_a;
              return (
                <li key={r.id}>
                  <span className={styles.resultHead}>
                    <StatusBadge status={b.tone} label={b.label} dot />
                    <span>
                      {docName(other)}: <strong>{theirs ?? "—"}</strong>
                    </span>
                  </span>
                  <span className={styles.muted}>{r.explanation}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className={styles.muted}>This field is not compared with other documents.</p>
        )}
      </Section>

      <Section title="Review history">
        {history.isPending ? (
          <Skeleton shape="text" width="60%" label="Loading review history" />
        ) : history.data?.length ? (
          <ol className={styles.results}>
            {history.data.map((h) => (
              <li key={h.id}>
                <span className={styles.resultHead}>
                  <strong>{h.reviewer}</strong> {humanize(h.action.replace("_field", ""))}
                  <time dateTime={h.created_at} className={styles.muted}>
                    {dateTime(h.created_at)}
                  </time>
                </span>
                <span className={styles.muted}>
                  {h.before_value ?? "—"} → {h.after_value ?? "—"}
                  {h.note ? ` · “${h.note}”` : ""}
                </span>
              </li>
            ))}
          </ol>
        ) : (
          <p className={styles.muted}>Not reviewed yet.</p>
        )}
      </Section>

      <Section title="Review">
        {needsName ? (
          <TextField
            label="Your name (reviewer)"
            value={who}
            hint="Required for review actions. Kept in this browser; not verified."
            onChange={(e) => {
              setWho(e.target.value);
            }}
          />
        ) : (
          <p className={styles.meta}>Reviewing as {(who || reviewer).trim()}</p>
        )}
        {editing ? (
          <>
            <CorrectionInput
              kind={kind}
              initial={field.value ?? ""}
              onValue={setValue}
              error={ambiguous ? "Not saved: see below." : undefined}
            />
            {ambiguous ? (
              <p className={styles.correctError} role="alert">
                {ambiguous}
              </p>
            ) : null}
          </>
        ) : null}
        <label className={styles.noteField}>
          <span className={styles.notesLabel}>Note (optional)</span>
          <textarea
            className={styles.textarea}
            rows={2}
            value={note}
            maxLength={5000}
            onChange={(e) => {
              setNote(e.target.value);
            }}
          />
        </label>
        {RECORDED ? <ReadOnlyNote /> : null}
        <div className={styles.actions}>
          {editing ? (
            <>
              <Button
                variant="secondary"
                onClick={() => {
                  returnFocus();
                  onEditing(false);
                  review.reset();
                }}
              >
                Cancel
              </Button>
              <Button
                icon={<Check />}
                disabled={needsName || !value.trim() || RECORDED}
                loading={review.isPending}
                onClick={() => {
                  submit("correct");
                }}
              >
                Save correction
              </Button>
            </>
          ) : (
            <>
              <Button
                variant="secondary"
                icon={<Pencil />}
                disabled={RECORDED}
                onClick={() => {
                  onEditing(true);
                }}
              >
                Correct (E)
              </Button>
              <Button
                icon={<Check />}
                disabled={needsName || field.value === null || RECORDED}
                loading={review.isPending}
                onClick={() => {
                  submit("confirm");
                }}
              >
                Confirm (C)
              </Button>
            </>
          )}
        </div>
      </Section>
    </div>
  );
}
