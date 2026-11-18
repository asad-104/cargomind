# ADR 0031 — macOS direction: accent, contrast button, materials, hairlines, font stack, modal depth

**Status:** Accepted (2026-11-18)

## Context
During Phase 5a the visual direction was refined: the target feel is Apple's own macOS apps (Mail, Finder, Notes, Settings), and SnowUI stays a structural reference only (layout, palette roles, cards, tables). CLAUDE.md's "Apple-quality standards" list what this means. Several of those standards change decisions in the first design-system pass (ADR 0030), so they are recorded here. ADR 0030 stays accepted: this ADR does not change the stack, the token mechanism or the decision to use no motion library.

## Decision
1. **Accent and primary.** One calm system-blue-style accent (`--accent`) is used for primary buttons, selection (table rows, list and menu highlights, the current page in the sidebar and pagination), the Tabs indicator, checked checkboxes and toggles, and the focus ring.
   - **Primary buttons use the accent** (macOS default-button behaviour).
   - **A black/white `contrast` button variant stays** for neutral high-emphasis actions where blue would read as "the default action" or compete with status colour (for example, Approve next to a mismatch). The old black primary becomes this variant, not a second primary.
   - **Text and icons on light surfaces use `--accent-ink`**, a darker blue, so they meet 4.5:1. Fills use `--accent`; soft selection uses `--accent-soft`, a tint of the accent.
   - **In dark mode** the accent fill is a slightly deeper blue, so white text on it keeps 4.5:1. `--accent-ink` is a lighter blue, and the focus ring uses it.
   - **Every pair is in `frontend/src/tokens/pairs.ts`** and computed in `contrast.test.ts` for both themes. The pairs are white on the accent, the accent ink on every background and surface level and on the soft tint, the accent as a UI border (3:1), and text on the overlay surface. The parser handles `color-mix(in srgb, …)` with premultiplied alpha, so tints are measured as rendered over their surface.
2. **Focus ring.** A 2px outline plus a soft glow (`--focus-halo`, a 28–32% tint of the focus colour). It animates in with the control's transition.
3. **Materials.** Translucent "vibrancy" surfaces are used for the top bar, sidebar, command palette, menus, tooltips and toasts. Each is `--material` or `--material-strong`: a semi-transparent surface colour, with `backdrop-filter: blur(20px) saturate(180%)`.
   - **Opaque fallbacks:** under `@supports not (backdrop-filter …)` and `prefers-reduced-transparency: reduce`, both materials become the opaque `--surface-overlay`, and the filter becomes `none`.
   - **Never behind large scrolling tables.** Table and inspection panes stay opaque, because blurring a scrolling region is the costly case on the 8 GB development Mac. A Playwright frame-timing check covers scrolling the gallery.
   - **Tooltips and toasts are no longer black.** They become `--material-strong` with primary text. A black tooltip over a light material read as a different visual language.
4. **Hairlines and shadows.** Separators and control borders use `--hairline`: 1px, or 0.5px at 2dppx and above. Elevation levels are 2–3 faint layered shadows: a 0.5px contact shadow plus soft blurs. In dark mode surfaces lighten as they rise (`--surface-overlay` is the lightest), and shadows carry a faint top highlight.
5. **Font stack.** `-apple-system, BlinkMacSystemFont, "Inter", system-ui, sans-serif`. Apple devices render the system font. Other platforms get the self-hosted Inter (OFL) already in the bundle. SF Pro and SF Symbols are never bundled, because they are not licensed for web use.
   - **Tracking:** −0.01em at 24–32px, −0.02em at 48px and above.
   - **Lucide strokes:** 1.5 by default (`--icon-stroke`), 2 for small check and indeterminate marks.
6. **Modal depth.** While a dialog, drawer or the command palette is open, `useModalBackdrop` sets `data-modal="open"` on `<html>`, and `#root` transitions to `scale(var(--modal-scale))` (0.98). The overlay's scrim provides the dim.
   - **It is a counted flag,** so stacked modals restore only when the last one closes.
   - **It is a transition,** so closing mid-way reverses.
   - **It is disabled under reduced motion,** where `--modal-scale` is 1.
   - **Overlays are portalled outside `#root`,** so they are not scaled. Toasts are now portalled too.
7. **Controls.** The new `SegmentedControl` is a radiogroup with one Tab stop. Arrow keys and Home/End skip disabled segments. The thumb slides by `transform` with no measurement. Toggle knobs use the gentle-bounce spring. Popovers and menus scale from their anchor (`transform-origin` at the trigger, scale 0.94 → 1).

## Consequences
- **The palette grows by six roles** (accent, accent-hover, on-accent, accent-ink, accent-soft, focus-glow) **plus three materials** (surface-overlay, material, material-strong). It stays within the colour budget checked in `tokens.test.ts`.
- **The system font cannot be screenshot-verified on non-Apple runners.** The committed visual baselines are taken on the development Mac, where `-apple-system` resolves to the system font. CI runs only the motion checks, not pixel comparisons.
- **`backdrop-filter` cost depends on the browser and GPU.** Opaque fallbacks keep the layout identical when it is unavailable.
