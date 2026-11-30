/**
 * Recorded mode (spec AC-48 to AC-50, ADR 0042): a static, no-key demo build
 * (`make demo-build`). The data layer then reads exported snapshots of real recorded
 * evaluation outputs instead of the API, and every write is disabled. Set at build time
 * only (`vite build --mode recorded`), never at runtime.
 */
export const RECORDED: boolean = import.meta.env.VITE_RECORDED === "1";

/** Shown wherever a write action is disabled in the recorded demo. */
export const READ_ONLY_REASON =
  "Recorded demo: read-only. Changes need CargoMind running locally with the live API.";
