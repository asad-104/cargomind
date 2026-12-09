/** Display helpers for Home. Labels describe real API values; nothing is invented. */

export function humanize(code: string): string {
  const text = code.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const PAUSE_REASONS: Record<string, string> = {
  model_unconfigured: "Model not configured",
  model_unavailable: "Model unavailable (provider errors)",
  model_version_changed: "Model version changed",
  model_version_unverified: "Model version not verified",
  daily_quota_exhausted: "Daily model quota reached",
  budget_exhausted: "Monthly token budget reached",
  rate_limited: "Rate limited",
  database_busy: "Database busy",
  storage_full: "Disk full",
};
export const pauseReason = (code: string | null): string =>
  code ? (PAUSE_REASONS[code] ?? humanize(code)) : "No reason recorded";

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
];
const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** "Just now", "5 minutes ago", "yesterday". */
export function relativeTime(iso: string, now = Date.now()): string {
  const seconds = (new Date(iso).getTime() - now) / 1000;
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return rtf.format(Math.round(seconds / size), unit);
  }
  return "Just now";
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const plural = (n: number, one: string, many = `${one}s`): string => (n === 1 ? one : many);
