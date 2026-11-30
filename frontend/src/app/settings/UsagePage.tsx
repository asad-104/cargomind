import { BarChart3 } from "lucide-react";
import { Fragment } from "react";
import { errorCode } from "../../api/client";
import { useUsage } from "../../api/queries";
import type { ModelUsage, UsageSource } from "../../api/types";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { dateTime, humanize } from "../home/format";
import { Page } from "../Page";
import { RECORDED } from "../../recorded/mode";
import styles from "./Settings.module.css";

const ROLE_LABELS: Record<string, string> = {
  primary: "Primary",
  fallback: "Fallback",
  second_arm: "Evaluation second model",
  other: "Other",
};

const num = (n: number) => n.toLocaleString("en-GB");

/** A used-of-limit bar: the fill scales with transform only; the numbers are the content. */
function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const share = limit > 0 ? Math.min(used / limit, 1) : 0;
  return (
    <div className={styles.meterRow}>
      <div className={styles.meterText}>
        <span>{label}</span>
        <span className={styles.meterNumbers}>
          {num(used)} of {num(limit)}
        </span>
      </div>
      <div
        className={styles.meter}
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={used}
        aria-valuetext={`${num(used)} of ${num(limit)}`}
      >
        <span
          className={styles.meterFill}
          data-full={share >= 1 || undefined}
          style={{ transform: `scaleX(${String(share)})` }}
        />
      </div>
    </div>
  );
}

/** "12 app · 30 evaluation": the shared ledger's split of a count (ADR 0041). */
function bySource(counts: Partial<Record<UsageSource, number>> | undefined): string | null {
  if (!counts) return null;
  return `${num(counts.app ?? 0)} app · ${num(counts.evaluation ?? 0)} evaluation`;
}

function ModelCard({ m }: { m: ModelUsage }) {
  return (
    <section className={styles.group} aria-label={`${m.model} usage today`}>
      <div className={styles.cardHead}>
        <span className={styles.rowLabel}>{m.model}</span>
        <span className={styles.rowHint}>{ROLE_LABELS[m.role] ?? humanize(m.role)}</span>
      </div>
      <Meter label="Requests today" used={m.requests_today} limit={m.requests_per_day_limit} />
      <Meter
        label="Requests in the last minute"
        used={m.requests_last_minute}
        limit={m.requests_per_minute_limit}
      />
      <Meter
        label="Input tokens in the last minute"
        used={m.input_tokens_last_minute}
        limit={m.input_tokens_per_minute_limit}
      />
      <dl className={styles.facts}>
        {m.requests_today_by_source ? (
          <>
            <dt>Requests today by source</dt>
            <dd>{bySource(m.requests_today_by_source)}</dd>
          </>
        ) : null}
        <dt>Input tokens today</dt>
        <dd>{num(m.input_tokens_today)}</dd>
        <dt>Output tokens today</dt>
        <dd>{num(m.output_tokens_today)}</dd>
        <dt>Answers from the response cache</dt>
        <dd>{num(m.cache_hits_today)}</dd>
        <dt>Daily quota resets</dt>
        <dd>
          <time dateTime={m.resets_at}>{dateTime(m.resets_at)}</time>
        </dd>
      </dl>
    </section>
  );
}

/**
 * Model usage (AC-76): today's calls per model against the configured free-tier limits, and
 * this month's tokens against the monthly budget. Every number comes from the shared usage
 * ledger (ADR 0041), which the app and every evaluation run write, so the limits shown are
 * the ones both actually share; each total is split into app and evaluation.
 */
export function UsagePage() {
  return RECORDED ? <RecordedUsage /> : <LiveUsage />;
}

/** The recorded demo calls no model, so it has no usage of its own to show (AC-48). */
function RecordedUsage() {
  return (
    <Page title="Usage">
      <div className={styles.page}>
        <EmptyState
          icon={<BarChart3 />}
          title="No model is called in the recorded demo"
          text="Every value shown was recorded by an evaluation run. Settings lists the runs and the model version that produced them."
        />
      </div>
    </Page>
  );
}

function LiveUsage() {
  const usage = useUsage();
  const u = usage.data;
  return (
    <Page
      title="Usage"
      subtitle={
        <span className={styles.subtitle}>
          Calls made by this app and by evaluation runs, from one shared record
        </span>
      }
    >
      <div className={styles.page}>
        {usage.isError ? (
          <ErrorState
            title="Usage could not be loaded"
            text="The CargoMind API did not answer."
            code={errorCode(usage.error)}
            onRetry={() => {
              void usage.refetch();
            }}
            retrying={usage.isFetching}
          />
        ) : !u ? (
          <div className={styles.group}>
            <Skeleton shape="block" height="var(--size-col-docs)" label="Loading usage" />
          </div>
        ) : (
          <>
            <h2 className={styles.sectionTitle}>Today (Pacific time day)</h2>
            {u.models_today.length === 0 ? (
              <EmptyState
                icon={<BarChart3 />}
                title="No model configured"
                text="Usage appears here when a model is configured and this app calls it."
              />
            ) : (
              <div className={styles.cards}>
                {u.models_today.map((m) => (
                  <ModelCard key={m.model} m={m} />
                ))}
              </div>
            )}
            <h2 className={styles.sectionTitle}>This month</h2>
            <section className={styles.group} aria-label="This month">
              <Meter
                label="Tokens against the monthly budget"
                used={u.total_tokens}
                limit={u.monthly_token_budget}
              />
              <dl className={styles.facts}>
                <dt>Requests</dt>
                <dd>{num(u.requests)}</dd>
                <dt>Input tokens</dt>
                <dd>{num(u.input_tokens)}</dd>
                <dt>Output tokens</dt>
                <dd>{num(u.output_tokens)}</dd>
                <dt>Budget remaining</dt>
                <dd>{num(u.budget_remaining)} tokens</dd>
              </dl>
            </section>
            {u.by_source ? (
              <>
                <h2 className={styles.sectionTitle}>This month by source</h2>
                <section className={styles.group} aria-label="This month by source">
                  <dl className={styles.facts}>
                    {(["app", "evaluation"] as const).map((k) => {
                      const t = u.by_source?.[k];
                      return (
                        <Fragment key={k}>
                          <dt>{k === "app" ? "This app" : "Evaluation runs"}</dt>
                          <dd>
                            {num(t?.requests ?? 0)} requests · {num(t?.total_tokens ?? 0)} tokens
                          </dd>
                        </Fragment>
                      );
                    })}
                    {(u.evaluation_runs ?? []).map((r) => (
                      <Fragment key={r.run_id}>
                        <dt className={styles.indent}>Run {r.run_id}</dt>
                        <dd>
                          {num(r.requests)} requests · {num(r.input_tokens)} input tokens
                        </dd>
                      </Fragment>
                    ))}
                  </dl>
                </section>
              </>
            ) : null}
          </>
        )}
      </div>
    </Page>
  );
}
