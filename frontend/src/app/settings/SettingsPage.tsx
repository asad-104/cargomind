import { useState } from "react";
import type { ReactNode } from "react";
import { errorCode } from "../../api/client";
import { useHealth } from "../../api/queries";
import type { HealthModel } from "../../api/types";
import { Button } from "../../components/Button/Button";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { SegmentedControl } from "../../components/SegmentedControl/SegmentedControl";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { StatusBadge } from "../../components/StatusBadge/StatusBadge";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import type { Status } from "../../tokens/tokens";
import { useTheme } from "../../theme/theme";
import type { ThemeMode } from "../../theme/theme";
import { humanize, pauseReason } from "../home/format";
import { Page } from "../Page";
import { setDensity, setMotion, useDensity, useMotionPref } from "../prefs";
import type { Density, MotionPref } from "../prefs";
import { setReviewer, useReviewer } from "../reviewer";
import { RECORDED } from "../../recorded/mode";
import { RecordedAbout } from "../../recorded/RecordedAbout";
import styles from "./Settings.module.css";

const MODEL_STATUS: Record<HealthModel["status"], { tone: Status; label: string; text: string }> = {
  verified: {
    tone: "validated",
    label: "Verified",
    text: "Its listed version matches the one verified live.",
  },
  changed: {
    tone: "paused",
    label: "Version changed",
    text: "Google lists a different version. Jobs that need it pause until a person verifies it.",
  },
  unverified: {
    tone: "review",
    label: "Not verified",
    text: "No verified version is configured, so it is not used.",
  },
  disabled: {
    tone: "paused",
    label: "Disabled",
    text: "Not configured for this app.",
  },
};

const ROLE_LABELS: Record<string, string> = {
  primary: "Primary model",
  fallback: "Fallback model",
  second_arm: "Evaluation second model",
};

function Section({ title, id, children }: { title: string; id?: string; children: ReactNode }) {
  return (
    <section className={styles.section} aria-label={title} id={id}>
      <h2 className={styles.sectionTitle}>{title}</h2>
      <div className={styles.group}>{children}</div>
    </section>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className={styles.row}>
      <div className={styles.rowText}>
        <span className={styles.rowLabel}>{label}</span>
        {hint ? <span className={styles.rowHint}>{hint}</span> : null}
      </div>
      <div className={styles.rowControl}>{children}</div>
    </div>
  );
}

function ReviewerRow() {
  const reviewer = useReviewer();
  const toast = useToast();
  const [draft, setDraft] = useState(reviewer);
  const changed = draft.trim() !== reviewer;
  const save = () => {
    setReviewer(draft);
    toast.show({
      tone: "success",
      title: draft.trim() ? "Reviewer name saved" : "Reviewer name removed",
      text: draft.trim()
        ? `Review actions in this browser are recorded as ${draft.trim()}.`
        : "Review actions ask for a name until one is set.",
    });
  };
  return (
    <form
      className={styles.reviewerForm}
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <TextField
        label="Reviewer name"
        hideLabel
        placeholder="Your name"
        maxLength={100}
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
        }}
      />
      <Button type="submit" variant="secondary" disabled={!changed}>
        Save
      </Button>
    </form>
  );
}

function ModelStatus() {
  const health = useHealth();
  if (health.isPending) {
    return (
      <>
        <div className={styles.row}>
          <Skeleton shape="text" width="var(--size-search)" label="Loading model status" />
        </div>
        <div className={styles.row}>
          <Skeleton shape="text" width="var(--size-col-docs)" />
        </div>
      </>
    );
  }
  if (health.isError) {
    return (
      <ErrorState
        title="Model status could not be loaded"
        text="The CargoMind API did not answer."
        code={errorCode(health.error)}
        onRetry={() => {
          void health.refetch();
        }}
        retrying={health.isFetching}
      />
    );
  }
  const h = health.data;
  const paused = Object.entries(h.worker.pause_reasons);
  return (
    <>
      {h.models.items.length === 0 ? (
        <Row label="No model configured" hint="Uploads are stored and wait for a model.">
          <StatusBadge status="paused" label="Not configured" dot />
        </Row>
      ) : (
        h.models.items.map((m) => {
          const meta = MODEL_STATUS[m.status];
          return (
            <Row
              key={`${m.role}-${m.model}`}
              label={`${ROLE_LABELS[m.role] ?? humanize(m.role)} · ${m.model}`}
              hint={h.models.checked ? meta.text : "The startup models.list check did not run."}
            >
              <StatusBadge status={meta.tone} label={meta.label} dot />
            </Row>
          );
        })
      )}
      <Row
        label="Processing worker"
        hint={
          paused.length
            ? `${String(h.worker.paused_jobs)} paused: ${paused
                .map(([r, n]) => `${pauseReason(r)} (${String(n)})`)
                .join(", ")}`
            : "One document at a time, in upload order."
        }
      >
        <StatusBadge
          status={h.worker.state === "running" ? "validated" : "paused"}
          label={humanize(h.worker.state)}
          dot
        />
      </Row>
    </>
  );
}

/**
 * Settings (macOS Settings layout): reviewer name, appearance, read-only model status from
 * /health, and the data note. Preferences are kept in this browser only.
 */
export function SettingsPage() {
  const { mode, setMode } = useTheme();
  const density = useDensity();
  const motion = useMotionPref();
  return (
    <Page title="Settings">
      <div className={styles.page}>
        {RECORDED ? (
          <Section title="Recorded demo" id="recorded-demo">
            <RecordedAbout />
          </Section>
        ) : null}
        <Section title="Reviewer">
          <Row
            label="Name recorded with review actions"
            hint="Single-user app: the name is recorded in the audit trail but not verified."
          >
            <ReviewerRow />
          </Row>
        </Section>
        <Section title="Appearance">
          <Row label="Theme">
            <SegmentedControl
              label="Theme"
              size="sm"
              value={mode}
              onChange={(v) => {
                setMode(v as ThemeMode);
              }}
              items={[
                { id: "system", label: "System" },
                { id: "light", label: "Light" },
                { id: "dark", label: "Dark" },
              ]}
            />
          </Row>
          <Row label="Table density" hint="Compact rows match Finder and Mail lists.">
            <SegmentedControl
              label="Table density"
              size="sm"
              value={density}
              onChange={(v) => {
                setDensity(v as Density);
              }}
              items={[
                { id: "compact", label: "Compact" },
                { id: "comfortable", label: "Comfortable" },
              ]}
            />
          </Row>
          <Row
            label="Reduce motion"
            hint="System follows your computer's setting; On always replaces movement with fades."
          >
            <SegmentedControl
              label="Reduce motion"
              size="sm"
              value={motion}
              onChange={(v) => {
                setMotion(v as MotionPref);
              }}
              items={[
                { id: "system", label: "System" },
                { id: "reduced", label: "On" },
              ]}
            />
          </Row>
        </Section>
        {RECORDED ? null : (
          <Section title="Your data">
            <div className={styles.note}>
              <p>
                <strong>Upload synthetic or public documents only.</strong> Documents are read by
                the Google Gemini API free tier, which may use inputs to improve Google&rsquo;s
                products, and human reviewers may read them.
              </p>
              <p>
                Uploaded files and the database stay on this computer. Nothing is sent anywhere
                else.
              </p>
              <p>
                To delete a shipment and its files, run the command in the runbook (Delete a
                shipment) with the shipment&rsquo;s ID, which is the last part of its address:
              </p>
              <code className={styles.command}>
                curl -X DELETE http://127.0.0.1:8000/api/v1/shipments/&lt;shipment-id&gt;
              </code>
              <p>
                The audit trail keeps a record of what happened until the whole database is reset
                (make reset-db CONFIRM=yes).
              </p>
            </div>
          </Section>
        )}
        {/* Last on the page: its rows arrive from /health, so nothing below can move. The
            recorded demo has no model: its section above names the recorded versions. */}
        {RECORDED ? null : (
          <Section title="Model status">
            <ModelStatus />
          </Section>
        )}
      </div>
    </Page>
  );
}
