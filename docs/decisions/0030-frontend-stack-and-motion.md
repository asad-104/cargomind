# ADR 0030 — Frontend stack, design tokens and motion without a motion library

**Status:** Accepted (2026-11-18)

## Context
Phase 5a builds CargoMind's design system: tokens, components, motion and a dev-only `/design` gallery. CLAUDE.md requires:
- one token file as the single source of truth;
- CSS Modules;
- self-hosted Inter and Lucide icons;
- a motion spec that is springy, interruptible, continuous and restrained;
- a motion library only with an ADR showing that CSS cannot do the job.

## Decision
1. **Stack.** React 19.3, TypeScript (strict, with `exactOptionalPropertyTypes` and `noUncheckedIndexedAccess`), Vite 8, react-router 8 (data router), TanStack Query (used from Phase 5b), lucide-react and `@fontsource/inter`.
   - **Versions are pinned exactly**, and the lockfile is committed.
   - **TypeScript is pinned to 6.0.3, not 7.0.** typescript-eslint 8.73 requires TypeScript below 6.1.
   - **`@types/react` and `@types/react-dom` were added with explicit approval.** React ships no types.
2. **Tokens.** `frontend/src/tokens/tokens.css` is the only place that defines colour, type, spacing, sizes, radii, elevation, motion and layers.
   - `tokens.ts` mirrors the token names, and a test checks it against the CSS.
   - `scripts/check-tokens.mjs` fails on any raw colour, px or rem length, or duration elsewhere. In TS, it checks only CSS-like values and style objects.
   - WCAG contrast is computed from the tokens in a test, for both themes.
   - **Neutral steps:** black or white at 100/80/40/20/10/4, plus 15% in dark, plus one 56% step. 40% fails 4.5:1 for text and 3:1 for control borders, so it is used only for disabled content.
3. **Fonts.** Inter regular and semibold (Latin subset) are bundled by Vite and loaded with the FontFace API before the first render. There is no external request and no font-swap reflow.
4. **Motion without a library.** Every requirement in the motion spec is met with platform features:
   - **Durations and easing:** tokens for durations and `cubic-bezier(0.2, 0, 0, 1)`.
   - **Springs:** CSS `linear()` curves sampled from real spring equations — a critically damped spring, x(t) = 1 − (1 + 7t)e^(−7t), and a damping-0.7 spring with about 4.6% overshoot for drawers and toasts only.
   - **Interruptibility:** CSS transitions, not keyframes, for state changes. `usePresence` keeps elements mounted during exit, and reopening reverses the running transition. A Playwright test measures the drawer reversing mid-way.
   - **Continuity:** React's `<ViewTransition>` around routed content (react-router 8 deprecates its own `viewTransition` prop in favour of it), and `document.startViewTransition` for theme switches and shell collapse. Names are unique per instance, aborted transitions are handled, and the feature is detected before use.
   - **Reduced motion:** the OS setting or the gallery toggle zeroes every duration token, and View Transitions are skipped.

   **The conditional `motion` package was not needed and is not installed.** No animation in the spec required it.
5. **Testing.**
   - **Unit and component tests:** Vitest with jsdom and Testing Library.
   - **Playwright, Chromium only:**
     - section screenshots in both themes at 1440×900 and 1280×800, plus reduced motion;
     - CLS on load and across state changes;
     - reduced motion;
     - View Transition use;
     - drawer reversibility;
     - frame pacing.
   - **Baselines are rendered on macOS** (`frontend/visual-baseline/`) and compared by `make test-all`. CI runs the platform-independent motion checks, because Linux font rasterisation differs, and Docker is never run locally to produce Linux baselines.
6. **The gallery is dev-only.** `import.meta.env.DEV` gates the `/design` route, so production builds contain neither the gallery nor its demo data (verified by searching the built bundle).

## Consequences
- No animation dependency.
- Spring curves are fixed samples rather than physics at runtime. That is enough for UI transitions; velocity hand-off between gestures is not supported (there are no gestures in scope).
- Visual regressions in CI are not caught by pixels; they are caught locally by `make test-all` before commits.
