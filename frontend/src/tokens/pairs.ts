/** Every foreground/background pair the UI uses, with its WCAG minimum. */

export type Pair = { fg: string; bg: string; min: 4.5 | 3; use: string; base?: string };

const levels = ["--bg-1", "--bg-2", "--bg-3", "--surface-1", "--surface-2", "--surface-3"];
const pastels = ["lavender", "sky", "mint", "amber", "rose"];

export const PAIRS: Pair[] = [
  ...levels.flatMap((bg) => [
    { fg: "--text-1", bg, min: 4.5 as const, use: "primary text" },
    { fg: "--text-2", bg, min: 4.5 as const, use: "secondary text" },
    { fg: "--focus", bg, min: 3 as const, use: "focus ring" },
  ]),
  ...["--bg-1", "--bg-2", "--surface-1", "--surface-2"].flatMap((bg) => [
    { fg: "--brand-ink", bg, min: 4.5 as const, use: "brand text and icons" },
    { fg: "--border-control", bg, min: 3 as const, use: "control border" },
  ]),
  { fg: "--on-primary", bg: "--primary", min: 4.5, use: "contrast button label" },
  { fg: "--on-accent", bg: "--accent", min: 4.5, use: "primary (accent) button label" },
  { fg: "--accent", bg: "--bg-2", min: 3, use: "accent button boundary" },
  ...["--bg-1", "--bg-2", "--surface-1", "--surface-2", "--surface-3"].map((bg) => ({
    fg: "--accent-ink",
    bg,
    min: 4.5 as const,
    use: "accent text (links, active labels)",
  })),
  { fg: "--text-1", bg: "--accent-soft", min: 4.5, use: "text on selection highlight" },
  { fg: "--accent-ink", bg: "--accent-soft", min: 4.5, use: "active label on selection" },
  // Shell: the translucent sidebar is measured over the window background behind it.
  ...(["--text-1", "--text-2", "--accent-ink"] as const).map((fg) => ({
    fg,
    bg: "--sidebar",
    base: "--bg-1",
    min: 4.5 as const,
    use: fg === "--accent-ink" ? "sidebar icons (accent)" : "sidebar text",
  })),
  {
    fg: "--text-1",
    bg: "--sidebar-selection",
    base: "--sidebar",
    min: 4.5,
    use: "selected sidebar row",
  },
  { fg: "--paper-ink", bg: "--paper", min: 4.5, use: "text on document paper" },
  { fg: "--text-1", bg: "--content", min: 4.5, use: "content text" },
  { fg: "--text-2", bg: "--content", min: 4.5, use: "secondary content text" },
  { fg: "--accent-ink", bg: "--content", min: 4.5, use: "links on content" },
  { fg: "--text-1", bg: "--surface-overlay", min: 4.5, use: "text on popovers" },
  { fg: "--text-2", bg: "--surface-overlay", min: 4.5, use: "secondary text on popovers" },
  { fg: "--primary", bg: "--bg-2", min: 3, use: "contrast button boundary" },
  ...pastels.map((p) => ({
    fg: `--${p}-ink`,
    bg: `--${p}`,
    min: 4.5 as const,
    use: `${p} badge text`,
  })),
  { fg: "--status-paused-ink", bg: "--status-paused", min: 4.5, use: "paused badge text" },
];
