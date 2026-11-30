import { FileText } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ApiError, errorCode } from "../../api/client";
import {
  useDocument,
  useDocumentFields,
  useDocumentPages,
  useFieldEvidence,
  useReviewField,
  useShipmentDocuments,
  useShipmentReconciliation,
  useShipmentSummary,
  useShipmentValidations,
} from "../../api/queries";
import type { Field } from "../../api/types";
import { Inspector, usePageTitle } from "../../components/AppShell/shellContext";
import { Button } from "../../components/Button/Button";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { QuickLook } from "../../components/QuickLook/QuickLook";
import { Splitter } from "../../components/Splitter/Splitter";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { useToast } from "../../components/Toast/Toast";
import { useReviewer } from "../reviewer";
import { docTypeLabel, documentBadge, failureText } from "../shipments/labels";
import { SimulatedFailureTag, SyntheticTag } from "../shipments/SyntheticTag";
import { DocumentPane, pageSrc } from "./DocumentPane";
import type { Highlight, TextFocus } from "./DocumentPane";
import { FieldInspector } from "./FieldInspector";
import { FieldsPane, fieldDomId } from "./FieldsPane";
import { fieldLabel, groupFields } from "./fieldModel";
import { LOCATE_REASONS } from "./fieldModel";
import { READ_ONLY_REASON, RECORDED } from "../../recorded/mode";
import styles from "./Inspection.module.css";

const WIDTH_KEY = "cargomind.inspection.docWidth";
const MIN_DOC = 320;
const MIN_FIELDS = 360;

function storedWidth(): number {
  try {
    const n = Number(window.localStorage.getItem(WIDTH_KEY));
    return Number.isFinite(n) && n >= MIN_DOC ? n : 440;
  } catch {
    return 440;
  }
}

/**
 * Document Inspection (spec AC-91 to AC-93; ADR 0038): the page (left), its extracted fields
 * (middle) and the evidence, provenance, checks and review for the selected field (the
 * shell's inspector, right). Everything shown comes from the API; boxes are drawn only where
 * the API located the verified excerpt.
 */
export function Inspection() {
  const { sid = "", did = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const reviewer = useReviewer();
  const [params] = useSearchParams();
  // Selection is React state (immediate, never raced by router navigations); the URL
  // mirrors it with replaceState so a link opens the same field.
  const [selectedId, setSelectedId] = useState<string | null>(() => params.get("field"));
  useEffect(() => {
    const next = new URL(window.location.href);
    if (selectedId) next.searchParams.set("field", selectedId);
    else next.searchParams.delete("field");
    if (next.href !== window.location.href) {
      window.history.replaceState(window.history.state, "", next);
    }
  }, [selectedId]);
  const [inspectorOpen, setInspectorOpen] = useState(selectedId !== null);
  const [editing, setEditing] = useState(false);
  const [look, setLook] = useState<{ open: boolean; index: number }>({ open: false, index: 0 });
  const [docWidth, setDocWidth] = useState(storedWidth);
  // The fields pane keeps at least MIN_FIELDS: the document pane is clamped to the screen.
  const [screenWidth, setScreenWidth] = useState(0);
  const screenRef = useCallback((el: HTMLDivElement | null) => {
    if (!el) return;
    const ro = new ResizeObserver(() => {
      setScreenWidth(el.clientWidth);
    });
    ro.observe(el);
    setScreenWidth(el.clientWidth);
    return () => {
      ro.disconnect();
    };
  }, []);
  const maxDoc = Math.max(MIN_DOC, screenWidth - MIN_FIELDS);
  const effectiveDoc = screenWidth ? Math.min(docWidth, maxDoc) : docWidth;

  const doc = useDocument(did);
  const pages = useDocumentPages(did);
  const fields = useDocumentFields(did);
  const summary = useShipmentSummary(sid);
  const shipment = useShipmentDocuments(sid, false);
  const validations = useShipmentValidations(sid);
  const reconciliation = useShipmentReconciliation(sid);
  const review = useReviewField(did, sid);

  const grouped = useMemo(() => (fields.data ? groupFields(fields.data) : null), [fields.data]);
  // A link to a field (?field=…) lands with that row in view, once, when the rows render
  // (the pane shows its skeleton until the document, pages and fields have loaded).
  const linkedField = useRef(params.get("field"));
  const rowsShown = Boolean(fields.data && doc.data && pages.data);
  useEffect(() => {
    const id = linkedField.current;
    if (!id || !rowsShown) return;
    linkedField.current = null;
    document.getElementById(fieldDomId(id))?.scrollIntoView({ block: "center" });
  }, [rowsShown]);
  const selected = fields.data?.find((f) => f.id === selectedId) ?? null;
  const evidence = useFieldEvidence(selected?.id ?? null);
  const title = doc.data?.original_filename ?? "Document";
  usePageTitle(title);

  const select = useCallback((f: Field) => {
    setEditing(false);
    setSelectedId(f.id);
  }, []);

  const highlight: Highlight =
    selected && evidence.data?.occurrences.length
      ? { page: evidence.data.page, occurrences: evidence.data.occurrences, key: selected.id }
      : null;
  const textFocus: TextFocus =
    selected?.source_excerpt && evidence.data && !evidence.data.occurrences.length
      ? {
          page: evidence.data.page,
          excerpt: selected.source_excerpt,
          mark: evidence.data.excerpt_verified === true,
          reason: `${fieldLabel(selected.field_path)}: ${LOCATE_REASONS[evidence.data.reason ?? ""] ?? "Not highlighted."} Showing the page text instead.`,
        }
      : null;

  const confirm = (f: Field) => {
    if (RECORDED) {
      toast.show({ tone: "info", title: "Read-only", text: READ_ONLY_REASON });
      return;
    }
    if (!reviewer) {
      setInspectorOpen(true);
      toast.show({
        tone: "info",
        title: "Enter your name to review",
        text: "It is kept in this browser.",
      });
      return;
    }
    if (f.value === null) return;
    review.mutate(
      { fieldId: f.id, body: { reviewer, action: "confirm" } },
      {
        onSuccess: () => {
          toast.show({ tone: "success", title: "Value confirmed", text: fieldLabel(f.field_path) });
        },
        onError: (error) => {
          toast.show({ tone: "error", title: "Review not saved", text: errorCode(error) ?? "" });
        },
      },
    );
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    if (target.closest("input, textarea, select")) return;
    const order = grouped?.order ?? [];
    if (!order.length) return;
    const at = Math.max(
      order.findIndex((f) => f.id === selectedId),
      0,
    );
    const go = (i: number) => {
      const f = order[Math.max(0, Math.min(order.length - 1, i))];
      if (!f) return;
      select(f);
      document.getElementById(fieldDomId(f.id))?.focus();
    };
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const current = order[at];
    if (key === "ArrowDown" || key === "j") go(at + 1);
    else if (key === "ArrowUp" || key === "k") go(at - 1);
    else if (key === "Home") go(0);
    else if (key === "End") go(order.length - 1);
    else if (key === "Enter" && current) {
      select(current);
      setInspectorOpen(true);
    } else if (key === "c" && current) confirm(current);
    else if (key === "e" && current) {
      select(current);
      setInspectorOpen(true);
      setEditing(true);
    } else return;
    e.preventDefault();
  };

  const pageList = pages.data?.pages;
  const lookPages = (pageList ?? []).map((p) => ({
    src: pageSrc(did, p.page, 1200),
    label: `Page ${String(p.page)} of ${title}`,
    aspect: p.width && p.height ? p.width / p.height : 816 / 1056,
  }));

  if (doc.isError) {
    const missing = doc.error instanceof ApiError && doc.error.status === 404;
    return (
      <div className={styles.state}>
        {missing ? (
          <EmptyState
            icon={<FileText />}
            title="This document does not exist"
            text="It may have been deleted. The shipment's Documents tab lists what is there."
            action={
              <Button
                variant="secondary"
                onClick={() => {
                  void navigate(`/shipments/${sid}`);
                }}
              >
                Go to the shipment
              </Button>
            }
          />
        ) : (
          <ErrorState
            title="The document could not be loaded"
            text="The CargoMind API did not answer. Your data is unchanged."
            code={errorCode(doc.error)}
            onRetry={() => {
              void doc.refetch();
            }}
            retrying={doc.isFetching}
          />
        )}
      </div>
    );
  }

  const status = doc.data?.status;
  const badge = status ? documentBadge(status) : null;
  const empty =
    status && status !== "processed" ? (
      status === "failed" ? (
        <EmptyState
          icon={<FileText />}
          title="This document could not be read"
          text={failureText(doc.data?.failure_reason ?? null)}
        />
      ) : (
        <EmptyState
          icon={<FileText />}
          title="Not processed yet"
          text="Fields appear here once the document has been processed. The shipment's Documents tab shows its place in the queue and any pause reason."
        />
      )
    ) : (
      <EmptyState
        icon={<FileText />}
        title="No fields were extracted"
        text="The document was processed, but no fields were read from its pages."
      />
    );

  // Rendered all at once when the shipment's name has loaded, on the pane bar's fixed-height
  // line: a placeholder name of another width would push the document title sideways.
  const header = (
    <div className={styles.fieldsHead}>
      {summary.data ? (
        <>
          <Link to={`/shipments/${sid}`} className={styles.crumb}>
            {summary.data.name}
          </Link>
          <span className={styles.crumbSep} aria-hidden="true">
            ›
          </span>
          <span className={styles.docTitle} title={title}>
            {title}
          </span>
        </>
      ) : null}
    </div>
  );
  // Rendered all at once (when the document has loaded) on a reserved line: no shift.
  const meta = (
    <div className={styles.docMeta}>
      {doc.data && summary.data ? (
        <>
          <span>{docTypeLabel(doc.data.doc_type)}</span>
          {badge ? <StatusBadge status={badge.tone} label={badge.label} dot /> : null}
          {summary.data.synthetic_example ? <SyntheticTag /> : null}
          {summary.data.simulated_failure_fixture ? <SimulatedFailureTag /> : null}
        </>
      ) : null}
    </div>
  );

  return (
    <div
      className={styles.screen}
      ref={screenRef}
      style={{ ["--doc-width" as string]: `${String(effectiveDoc)}px` }}
      data-testid="inspection"
    >
      <DocumentPane
        documentId={did}
        title={title}
        pages={pageList}
        loading={pages.isPending}
        highlight={highlight}
        textFocus={textFocus}
        initialPage={Number(params.get("page")) || null}
        onQuickLook={(page) => {
          setLook({ open: true, index: page - 1 });
        }}
      />
      <Splitter
        label="Resize the document pane"
        value={effectiveDoc}
        min={MIN_DOC}
        max={maxDoc}
        onChange={(w) => {
          setDocWidth(w);
          try {
            window.localStorage.setItem(WIDTH_KEY, String(w));
          } catch {
            // not remembered
          }
        }}
      />
      <FieldsPane
        grouped={grouped}
        pages={pageList}
        selectedId={selectedId}
        loading={fields.isPending || doc.isPending || pages.isPending}
        empty={
          fields.isError ? (
            <ErrorState
              title="Fields could not be loaded"
              text="The CargoMind API did not answer."
              code={errorCode(fields.error)}
              onRetry={() => {
                void fields.refetch();
              }}
              retrying={fields.isFetching}
            />
          ) : (
            empty
          )
        }
        header={header}
        meta={meta}
        onSelect={(f) => {
          select(f);
          setInspectorOpen(true);
        }}
        onKey={onKey}
      />
      <Inspector
        open={inspectorOpen && selected !== null}
        title="Field"
        onClose={() => {
          setInspectorOpen(false);
          setEditing(false);
        }}
      >
        {selected ? (
          <FieldInspector
            key={selected.id}
            field={selected}
            evidence={evidence.data}
            evidenceLoading={evidence.isPending}
            validations={validations.data ?? []}
            reconciliation={reconciliation.data ?? []}
            documents={shipment.data?.documents ?? []}
            shipmentId={sid}
            editing={editing}
            onEditing={setEditing}
          />
        ) : null}
      </Inspector>
      <QuickLook
        open={look.open}
        onClose={() => {
          setLook((l) => ({ ...l, open: false }));
        }}
        title={title}
        pages={lookPages}
        index={look.index}
        onIndex={(index) => {
          setLook((l) => ({ ...l, index }));
        }}
      />
    </div>
  );
}
