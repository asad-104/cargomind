import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import type { Evidence, MatrixPair } from "../../api/types";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import { KIND_TAG, MATCH_TYPES, fieldKind } from "../inspection/fieldModel";
import { recBadge } from "./labels";
import styles from "./Review.module.css";

/** Normalized weights are kilograms (pipeline normalization); say so when showing them. */
export function displayNormalized(fieldPath: string, value: string | null): string | null {
  if (value === null) return null;
  return fieldKind(fieldPath) === "weight" ? `${value} kg` : value;
}

export const inspectionHref = (shipmentId: string, documentId: string, fieldId?: string | null) =>
  `/shipments/${shipmentId}/documents/${documentId}${fieldId ? `?field=${fieldId}` : ""}`;

/** "Open in Inspection": lands on the document with the field selected and highlighted. */
export function InspectLink({
  shipmentId,
  documentId,
  fieldId,
  label = "Inspect",
  name = "Inspect in Inspection",
}: {
  shipmentId: string;
  documentId: string;
  fieldId?: string | null;
  label?: string;
  /** Accessible name; it starts with the visible label (WCAG 2.5.3 label in name). */
  name?: string;
}) {
  return (
    <Link
      className={styles.inspectLink}
      to={inspectionHref(shipmentId, documentId, fieldId)}
      aria-label={name}
      title={name}
    >
      {label}
      <ArrowUpRight aria-hidden="true" />
    </Link>
  );
}

function verification(ev: Evidence): string {
  if (!ev.source_excerpt) return "No excerpt was given for this value.";
  if (ev.excerpt_verified) {
    return MATCH_TYPES[ev.excerpt_match_type ?? ""] ?? "Excerpt found on the cited page.";
  }
  return `Excerpt not found on page ${String(ev.page)}, so the value is uncertain.`;
}

/** One side of a comparison: the stored value, where it was read, and how it was checked. */
export function EvidenceCard({
  ev,
  shipmentId,
  fallback,
  documentName,
}: {
  ev: Evidence | null | undefined;
  shipmentId: string;
  /** Shown when there is no stored field on this side (e.g. "Not stated", a failed page). */
  fallback?: string;
  documentName?: string;
}) {
  if (!ev) {
    return (
      <div className={styles.side}>
        <span className={styles.sideDoc}>{documentName ?? "Document"}</span>
        <span className={styles.sideMissing}>{fallback ?? "No value on this document"}</span>
      </div>
    );
  }
  // The value as written (or the person's), with the normalized form the checks used.
  const shown = ev.human_value ?? ev.raw_value;
  const normalized = displayNormalized(ev.field_path, ev.normalized_value);
  return (
    <div className={styles.side}>
      <span className={styles.sideDoc} title={ev.document_name}>
        {ev.document_name} · page {ev.page}
      </span>
      <span className={styles.sideValue}>{shown ?? "Not stated"}</span>
      {shown !== null ? <ValueKindTag kind={KIND_TAG[ev.value_kind]} compact /> : null}
      {normalized !== null && normalized !== shown ? (
        <span className={styles.sideMeta}>Normalized: {normalized}</span>
      ) : null}
      {ev.human_value !== null ? (
        <span className={styles.sideMeta}>AI read: {ev.raw_value ?? "nothing"}</span>
      ) : null}
      {ev.normalized_value === null && ev.raw_value !== null && ev.human_value === null ? (
        <span className={styles.sideMeta}>
          Not normalized{ev.uncertain_reason ? `: ${ev.uncertain_reason}` : ""}
        </span>
      ) : null}
      {ev.source_excerpt ? <pre className={styles.excerpt}>{ev.source_excerpt}</pre> : null}
      <span className={styles.sideMeta}>{verification(ev)}</span>
      <InspectLink
        shipmentId={shipmentId}
        documentId={ev.document_id}
        fieldId={ev.field_id}
        name={`Inspect ${ev.document_name}`}
      />
    </div>
  );
}

/** Both sides of one stored comparison, side by side, with its status and explanation. */
export function PairView({
  pair,
  shipmentId,
  names,
}: {
  pair: Pick<MatrixPair, "status" | "explanation" | "a" | "b" | "value_a" | "value_b"> & {
    document_a_id: string;
    document_b_id: string;
  };
  shipmentId: string;
  names: Record<string, string>;
}) {
  const badge = recBadge(pair.status);
  // Sides in filename order, as the matrix columns are (stored pairs are ordered by
  // internal ID, which says nothing to a reader).
  const sides = [
    { ev: pair.a, id: pair.document_a_id, value: pair.value_a },
    { ev: pair.b, id: pair.document_b_id, value: pair.value_b },
  ].sort((x, y) => (names[x.id] ?? "").localeCompare(names[y.id] ?? ""));
  return (
    <div className={styles.pair}>
      <div className={styles.pairHead}>
        <StatusBadge status={badge.tone} label={badge.label} dot />
        <span className={styles.pairText}>{pair.explanation}</span>
      </div>
      <div className={styles.sides}>
        {sides.map((side) => (
          <EvidenceCard
            key={side.id}
            ev={side.ev}
            shipmentId={shipmentId}
            documentName={names[side.id] ?? "Document"}
            fallback={side.value ?? sideFallback(pair.status)}
          />
        ))}
      </div>
    </div>
  );
}

const sideFallback = (status: string) =>
  status === "not_comparable" ? "Not read (see above)" : "Not stated on this document";
