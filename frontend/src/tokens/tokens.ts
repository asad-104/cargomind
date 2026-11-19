/**
 * Typed mirror of tokens.css (the single source of truth). Only names live here; values stay
 * in CSS. tokens.test.ts checks that this list and the CSS custom properties are identical.
 */

export const COLOR_TOKENS = [
  "n-100",
  "n-80",
  "n-56",
  "n-40",
  "n-20",
  "n-15",
  "n-10",
  "n-4",
  "n-inverse",
  "bg-1",
  "bg-2",
  "bg-3",
  "surface-1",
  "surface-2",
  "surface-3",
  "primary",
  "primary-hover",
  "on-primary",
  "brand",
  "brand-ink",
  "accent",
  "accent-hover",
  "on-accent",
  "accent-ink",
  "accent-soft",
  "focus-glow",
  "surface-overlay",
  "material",
  "material-strong",
  "content",
  "sidebar",
  "sidebar-selection",
  "lavender",
  "lavender-ink",
  "sky",
  "sky-ink",
  "mint",
  "mint-ink",
  "amber",
  "amber-ink",
  "rose",
  "rose-ink",
  "text-1",
  "text-2",
  "text-disabled",
  "border-1",
  "border-control",
  "focus",
  "scrim",
  "hover",
  "pressed",
] as const;

export const STATUSES = [
  "extracted",
  "validated",
  "review",
  "mismatch",
  "resolved",
  "confirmed",
  "failed",
  "paused",
] as const;

export const STATUS_TOKENS = STATUSES.flatMap((s) => [`status-${s}`, `status-${s}-ink`] as const);

export const TEXT_SIZES = [11, 12, 13, 14, 16, 18, 24, 32, 48, 64] as const;
export const TYPE_TOKENS = [
  "font-sans",
  "font-mono",
  ...TEXT_SIZES.map((n) => `text-${n}` as const),
  ...TEXT_SIZES.map((n) => `leading-${n}` as const),
  "weight-regular",
  "weight-semibold",
  "tracking-snug",
  "tracking-tight",
  "tracking-display",
] as const;

export const SPACE_STEPS = [0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20] as const;
export const SPACE_TOKENS = SPACE_STEPS.map((n) => `space-${n}` as const);

export const SIZE_TOKENS = [
  "size-icon-sm",
  "size-icon",
  "size-control-sm",
  "size-control",
  "size-control-lg",
  "size-row-dense",
  "size-row",
  "size-sidebar",
  "size-sidebar-collapsed",
  "size-panel",
  "size-dialog",
  "size-drawer",
  "size-palette",
  "size-content-max",
  "size-card-min",
  "size-frame",
  "hairline-top",
  "hairline-bottom",
  "hairline-left",
  "hairline-right",
  "size-toolbar",
  "size-sidebar-row",
  "size-inspector",
  "size-inspector-min",
  "size-inspector-max",
  "size-home",
  "size-hero-text",
  "size-meter",
  "paper",
  "paper-ink",
  "size-thumb-sm",
  "size-thumb-md",
  "size-thumb-xs",
  "size-col-status",
  "size-col-docs",
  "size-col-count",
  "size-col-severity",
  "size-col-age",
  "size-settings",
  "size-count-digits",
  "size-col-time",
  "size-col-pages",
  "size-search",
  "size-drop",
  "size-table-offset",
  "hairline",
  "line-1",
  "line-2",
  "focus-offset",
  "focus-halo",
  "material-filter",
  "icon-stroke",
  "icon-stroke-strong",
] as const;

export const RADIUS_TOKENS = [
  "radius-xs",
  "radius-sm",
  "radius-md",
  "radius-lg",
  "radius-xl",
  "radius-2xl",
  "radius-tile",
  "radius-pill",
] as const;

export const SHADOW_TOKENS = ["shadow-1", "shadow-2", "shadow-3"] as const;

export const MOTION_TOKENS = [
  "duration-instant",
  "duration-fast",
  "duration-base",
  "duration-panel",
  "duration-emphasized",
  "duration-route",
  "stagger-step",
  "duration-spin",
  "duration-pulse",
  "ease-standard",
  "ease-spring",
  "ease-spring-soft",
  "ease-spring-bounce",
  "press-scale",
  "modal-scale",
] as const;

export const LAYER_TOKENS = ["z-sticky", "z-overlay", "z-toast", "z-tooltip"] as const;

export const ALL_TOKENS: readonly string[] = [
  ...COLOR_TOKENS,
  ...STATUS_TOKENS,
  ...TYPE_TOKENS,
  ...SPACE_TOKENS,
  ...SIZE_TOKENS,
  ...RADIUS_TOKENS,
  ...SHADOW_TOKENS,
  ...MOTION_TOKENS,
  ...LAYER_TOKENS,
];

export type Status = (typeof STATUSES)[number];
export type ColorToken = (typeof COLOR_TOKENS)[number];

/** `var(--name)` for a known token. */
export function cssVar(name: string): string {
  return `var(--${name})`;
}
