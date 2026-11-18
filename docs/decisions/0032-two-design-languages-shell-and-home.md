# ADR 0032 — Two design languages; macOS shell proportions; Home on the real API

**Status:** Accepted (2026-11-18)

## Context
A review of the Phase 5a build found that the app read as a generic web template:
- a framed container;
- a breadcrumb toolbar with filled icon buttons;
- a placeholder home that redirected to an unfinished screen;
- developer wording in the product UI.

Phase 5a.2 brings the shell to macOS app proportions and adds a real Home page before Phase 5b, without changing the pipeline, adapters, prompts, schemas, normalization, migrations or `eval/`.

## Decision
1. **Two design languages.**
   - **Home** uses the apple.com language: large type, generous space, a bento grid and scroll reveals.
   - **Working screens** use the macOS app language: dense and calm, 13px chrome, a translucent sidebar.

   CLAUDE.md records both with their numbers. apple.com may be studied for principles only. Nothing is copied, and no reference screenshots are kept in the repository.
2. **The shell is a persistent layout route.**
   - `AppShell` renders once, and pages render inside its scroll area. That lets the sidebar's selection pill glide between items with a CSS spring transition: one element moved by `transform`, so a new navigation mid-glide retargets from where it is.
   - Pages talk to the shell through a small context: the toolbar title, the large title that collapses into it, and an `<Inspector>` whose content is portalled into the shell, so the shell never re-renders page content.
3. **Proportions are tokens.**
   - 11 and 13 join the type scale. New size tokens cover the 52px toolbar, the 28px sidebar row and the inspector widths (20rem by default, 17.5–32.5rem resizable).
   - The sidebar has its own translucent tint (`--sidebar`) over the window background. The content surface is `--content`.
   - The contrast test can now measure a translucent background over the layer actually behind it: the sidebar over `--bg-1`, not white.
4. **Motion.**
   - **Route changes.** React's `<ViewTransition>` gives the content the `route` class: it crossfades and settles 8px upward on the spring. The window root does not crossfade, so the sidebar stays live. The shell parts carry `view-transition-name`s only during shell transitions (sidebar toggle, inspector), signalled by `data-vt="shell"` on `<html>`. Only the theme switch crossfades the whole window.
   - **Inspector.** It opens and closes through a View Transition: the content column resizes smoothly, and the panel springs in from the right edge and mirrors out. A second toggle mid-way skips the running transition and starts from the current state.
   - **Toolbar.** Its material and hairline fade in once the content has scrolled under it. The compact title appears when an `IntersectionObserver` reports the large title under the toolbar.
   - **Scroll reveals** use `IntersectionObserver` and run once only. CSS scroll-driven animations were considered and rejected, because they replay in reverse when scrolling back, which breaks "once only". Content visible on load, reduced motion and browsers without the observer show content at once.
   - **Reduced motion** makes all of these instant.
5. **Hairlines.** Chromium snaps sub-pixel border widths up to 1 CSS pixel, so a `0.5px` border draws two device pixels on a 2× screen. This was measured in the screenshots. Separators therefore use inset-shadow tokens (`--hairline-top/bottom/left/right`), which render exactly one device pixel at 2× and 1px at 1×. Outlines on controls and cards stay as borders: they must stay clearly visible (3:1), and Safari draws them at 0.5px anyway.
6. **Home uses only real data**, through two new read-only endpoints (spec AC-86 and AC-87) and the existing ones:
   - `GET /audit` lists audit events across all shipments, newest first, in the same shape as the per-shipment audit listing.
   - `GET /overview` returns counts computed by queries, checked in tests against the per-resource endpoints.
   - "Fields needing review" is the `uncertain` value kind.

   The pipeline section shows job counts from `/queue` and `/jobs`. It does not attribute jobs to pipeline steps, because the API does not record which step a job is in. Skeletons hold the final layout, and content below the hero renders only once the overview is known, so loading causes no layout shift. The empty database gets an onboarding section, and an unreachable API gets an error state with the real error code.
7. **Unfinished routes** show a neutral empty state ("Not available in this version") with a way back to Home. They contain no phase or developer wording.

## Consequences
- **Each Playwright run starts a scratch backend** on an empty temporary database, with the model API key variables removed and no `.env`. It can never call a model API, and uploaded documents pause with `model_unconfigured`, which is a real state.
- **CI's motion job** sets `CARGOMIND_E2E_BACKEND=0` and runs only the checks that need no backend.
- **Gallery screenshots stay deterministic.** Home screenshots mask relative times and IDs.
