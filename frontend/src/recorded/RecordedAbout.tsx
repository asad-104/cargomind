import { recordedManifest } from "./source";
import styles from "./RecordedAbout.module.css";

const SPLIT: Record<string, string> = { dev: "development split", heldout: "held-out split" };

/**
 * Where the recorded demo's data comes from (AC-50), read from the export manifest: the
 * source runs, their bundles and documents, and the model versions the provider returned.
 */
export function RecordedAbout() {
  const m = recordedManifest();
  if (!m) return null;
  const versions = [
    ...new Set(
      m.sources.flatMap((s) =>
        s.bundles.flatMap((b) => b.documents.flatMap((d) => d.model_versions)),
      ),
    ),
  ].sort();
  return (
    <div className={styles.about}>
      <p>
        <strong>This is a read-only recorded demo.</strong> {m.note} Nothing here calls the
        CargoMind API or any model, and changes are disabled.
      </p>
      <dl className={styles.facts}>
        {m.sources.map((s) => (
          <div key={s.run_id} className={styles.fact}>
            <dt>Run {s.run_id}</dt>
            <dd>
              {SPLIT[s.split] ?? s.split} · {s.bundles.map((b) => b.bundle).join(", ")} · commit{" "}
              <code>{s.run_git_commit.slice(0, 7)}</code>
            </dd>
          </div>
        ))}
        <div className={styles.fact}>
          <dt>Model version returned</dt>
          <dd>{versions.join(", ") || "None recorded"}</dd>
        </div>
        <div className={styles.fact}>
          <dt>Snapshot</dt>
          {/* Changes when the export script changes: masked in screenshots. */}
          <dd data-volatile="">
            as of {m.as_of.slice(0, 10)}, by {m.generator} (
            <code>{m.generator_sha256.slice(0, 12)}</code>)
          </dd>
        </div>
      </dl>
      <p className={styles.secondary}>
        Every document is synthetic. The held-out bundles were shown only after the single held-out
        run was scored.
      </p>
    </div>
  );
}
