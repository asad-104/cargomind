import { useState } from "react";
import { AppShell } from "../../components/AppShell/AppShell";
import { Button } from "../../components/Button/Button";
import { FieldCard } from "../../components/FieldCard/FieldCard";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { ValueKindTag } from "../../components/ValueKindTag/ValueKindTag";
import { DEMO_FIELDS, DEMO_PAGE_LINES } from "../demo";
import { DemoLabel, Section } from "../parts";
import styles from "./shell.module.css";

export function ShellSection() {
  return (
    <Section
      id="shell"
      title="App shell"
      lede="Rounded container on a soft background; collapsible sidebar with sections and an active pill; top bar with breadcrumb, search pill (⌘K), theme toggle and evidence-panel toggle; quiet footer. Collapsing uses a View Transition (snapshots move with transform), with an instant fallback."
    >
      <AppShell
        framed
        crumbs={[{ label: "Shipments", to: "/design" }, { label: "Overview" }]}
        panel={<p style={{ color: "var(--text-2)" }}>Select a field to see its evidence.</p>}
      >
        <DemoLabel>Shell preview — no data</DemoLabel>
      </AppShell>
    </Section>
  );
}

export function InspectionSection() {
  const [selected, setSelected] = useState(2);
  const field = DEMO_FIELDS[selected];
  const panel = field ? (
    <div className={styles.evidence}>
      <div className={styles.kv}>
        <span className={styles.k}>Field</span>
        <strong>{field.label}</strong>
      </div>
      <div className={styles.kv}>
        <span className={styles.k}>Value</span>
        <span className="num">{field.value ?? "Not on this page"}</span>
        <ValueKindTag kind={field.kind} />
      </div>
      <div className={styles.kv}>
        <span className={styles.k}>Source excerpt · page {field.page}</span>
        <span className={styles.excerpt}>
          {field.value ? `… ${field.label}: ${field.value} …` : "No excerpt"}
        </span>
      </div>
      <div className={styles.kv}>
        <span className={styles.k}>Validation</span>
        <span>
          {field.kind === "uncertain" ? (
            <StatusBadge status="review" />
          ) : (
            <StatusBadge status="validated" />
          )}
        </span>
      </div>
      <Button variant="secondary" size="sm">
        Confirm value
      </Button>
    </div>
  ) : null;
  return (
    <Section
      id="inspection"
      title="Document inspection (three panes)"
      lede="Source preview, extracted fields, and evidence with validation in the right panel. Selecting a field updates the evidence panel."
    >
      <DemoLabel />
      <AppShell
        framed
        initialCollapsed
        crumbs={[
          { label: "Shipments", to: "/design" },
          { label: "DEMO-1043" },
          { label: "Commercial invoice" },
        ]}
        panelTitle="Evidence and validation"
        panel={panel}
      >
        <div className={styles.panes}>
          <div className={styles.pane}>
            <div className={styles.paneTitle}>
              Source · page 2 of 2 <DemoLabel>Demo document</DemoLabel>
            </div>
            <div className={styles.paper}>
              <div className={styles.sheet} aria-label="Demo document page">
                {DEMO_PAGE_LINES.map((line, i) => (
                  <span key={i}>
                    {field?.value && line.includes(field.value) ? (
                      <span className={styles.mark}>{line}</span>
                    ) : (
                      line || " "
                    )}
                  </span>
                ))}
              </div>
            </div>
          </div>
          <div className={styles.pane}>
            <div className={styles.paneTitle}>
              Extracted fields <StatusBadge status="review" label="1 needs review" />
            </div>
            <div className={styles.fields}>
              {DEMO_FIELDS.map((f, i) => (
                <FieldCard
                  key={f.label}
                  label={f.label}
                  value={f.value}
                  kind={f.kind}
                  page={f.page}
                  selected={i === selected}
                  onClick={() => {
                    setSelected(i);
                  }}
                  dense
                />
              ))}
            </div>
          </div>
        </div>
      </AppShell>
    </Section>
  );
}
