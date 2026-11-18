import { CircleCheck, FlaskConical } from "lucide-react";
import type { CSSProperties } from "react";
import { FieldCard } from "../../components/FieldCard/FieldCard";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import type { ValueKind } from "../../components/ValueKindTag/ValueKindTag";
import example from "./example/dev-02-doc3-p1.json";
import pageImage from "./example/dev-02-doc3-p1.png";
import { humanize } from "./format";
import styles from "./ProductShot.module.css";

/** API value kinds → the tag's kinds. */
const KIND: Record<string, ValueKind> = {
  ai_extracted: "ai",
  validated: "validated",
  uncertain: "uncertain",
  human_confirmed: "human",
};

const SHOWN = [
  "invoice_number",
  "invoice_date",
  "currency",
  "gross_weight",
  "net_weight",
  "invoice_total",
];
const SELECTED = "gross_weight";
/** Show the top part of the page; the selected excerpt must fall inside it. */
const CROP = 0.66;

type Field = (typeof example.fields)[number];
const byPath = new Map<string, Field>(example.fields.map((f) => [f.path, f]));
const fields = SHOWN.map((p) => byPath.get(p)).filter((f): f is Field => f !== undefined);
const selected = byPath.get(SELECTED);

const LABELS: Record<string, string> = {
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
  gross_weight: "Gross weight",
  net_weight: "Net weight",
  invoice_total: "Invoice total",
};
const label = (path: string) => LABELS[path] ?? humanize(path);

/** The excerpt with the extracted value marked where it occurs. */
function Excerpt({ text, value }: { text: string; value: string }) {
  const at = text.indexOf(value);
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <mark className={styles.mark}>{value}</mark>
      {text.slice(at + value.length)}
    </>
  );
}

/**
 * Home hero product shot: Document Inspection, built from the real components, showing one
 * DEV synthetic page and the values the model actually extracted from it (a static export
 * made by backend/scripts/export_home_example.py). Labelled "Synthetic example". It is an
 * illustration, so it is inert: nothing inside is focusable or clickable.
 */
export function ProductShot() {
  const doc = example.source;
  const prov = example.provenance;
  return (
    <figure className={styles.figure}>
      <div className={styles.window} inert aria-hidden="true">
        <div className={styles.titlebar}>
          <span className={styles.title}>
            {humanize(doc.doc_type)} · page {doc.page}
          </span>
          <span className={styles.badge}>
            <FlaskConical aria-hidden="true" />
            {example.label}
          </span>
        </div>
        <div className={styles.panes}>
          <div className={styles.source}>
            <div
              className={styles.paper}
              style={
                {
                  "--page-aspect": String(doc.page_aspect),
                  "--crop": String(CROP),
                } as CSSProperties
              }
            >
              <img className={styles.page} src={pageImage} alt="" decoding="async" />
              {selected?.boxes.map((b, i) => (
                <span
                  key={i}
                  className={styles.box}
                  style={{
                    left: `${String(b.x * 100)}%`,
                    top: `${String((b.y / CROP) * 100)}%`,
                    width: `${String(b.w * 100)}%`,
                    height: `${String((b.h / CROP) * 100)}%`,
                  }}
                />
              ))}
            </div>
          </div>
          <div className={styles.fields}>
            <span className={styles.paneTitle}>Extracted fields</span>
            {fields.map((f) => (
              <FieldCard
                key={f.path}
                label={label(f.path)}
                value={f.value}
                kind={KIND[f.value_kind] ?? "ai"}
                selected={f.path === SELECTED}
                dense
                tabIndex={-1}
              />
            ))}
          </div>
          {selected ? (
            <div className={styles.evidence}>
              <span className={styles.paneTitle}>Evidence</span>
              <span className={styles.k}>Field</span>
              <strong className={styles.v}>{label(selected.path)}</strong>
              <span className={styles.k}>Value</span>
              <span className={styles.value}>{selected.value}</span>
              <ValueKindTag kind={KIND[selected.value_kind] ?? "ai"} />
              <span className={styles.k}>Source excerpt · page {doc.page}</span>
              <span className={styles.excerpt}>
                <Excerpt text={selected.excerpt} value={selected.value} />
              </span>
              {selected.excerpt_verified ? (
                <span className={styles.verified}>
                  <CircleCheck aria-hidden="true" />
                  Excerpt found on the cited page
                </span>
              ) : null}
              <span className={styles.prov}>
                {prov.model} · {prov.prompt_version}
              </span>
            </div>
          ) : null}
        </div>
      </div>
      <figcaption className={styles.caption}>
        <strong>{example.label}.</strong> A synthetic commercial invoice from the development set (
        {doc.bundle}) and the values <span className={styles.nowrap}>{prov.model}</span> extracted
        from it during development. The highlight is where the cited excerpt is on the page. Not
        customer data.
      </figcaption>
    </figure>
  );
}
