# ADR 0019 — Design tokens, theming and contrast verification

**Status:** Accepted

## Context
One source-of-truth token file with light and dark values; measured contrast; self-hosted Inter; Lucide icons.

## Decision
- `tokens.css` defines:
  - colour roles: three background levels, three surface levels, text primary/secondary/disabled, border, focus, primary action (black/white by theme), brand light blue (fills only), brand-ink (text-safe), a small pastel set and status roles
  - neutrals as black/white at fixed opacity steps
  - type scale in rem for 12/14/16/18/24/32/48/64 px, weights 400 and 600
  - spacing, radii (large for surfaces), elevation, and motion (durations 120/160/200/300 ms, one standard and one emphasised easing)
- **Themes** are `:root[data-theme="light"|"dark"]`, defaulting to `prefers-color-scheme`.
- **Contrast:** a test parses `tokens.css`, composites opacity-based colours over their declared backgrounds, and asserts ≥ 4.5:1 for text pairs and ≥ 3:1 for large text, borders and focus rings, in both themes. Brand light blue is excluded from text roles by design.
- **Fonts:** Inter woff2 files (OFL) are vendored and self-hosted, with no CDN.
- **Icons:** Lucide (ISC).
- **Motion:** CSS transitions on `transform` and `opacity` only, disabled under `prefers-reduced-motion`.
- The dev-only `/design` route renders every component in every state in both themes.

## Alternatives considered
- **Tokens in TS generating CSS:** a build step for no gain at this size.
- **Design tool as the source of truth:** CLAUDE.md requires design in code.

## Consequences
- Contrast results are computed and can be reported. No contrast claims are made before the test exists and passes.
