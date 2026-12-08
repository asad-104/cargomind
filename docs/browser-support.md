# Browser support

CargoMind is tested in two engines:
- **Chromium:** all suites.
- **WebKit** (Safari's engine, Playwright build 27.2 / v2388): the motion checks and the key screens.

Firefox is not tested.

## What runs in WebKit (`webkit` project in `frontend/playwright.config.ts`)

| Check | Spec | Result |
|---|---|---|
| Features the design uses directly: `backdrop-filter`, `linear()` easing, View Transitions, container queries, `color-mix()`, `clip-path: inset()` | `webkit.spec.ts` | All supported, no fallback needed |
| Materials: the sidebar and the toolbar (once content scrolls under it) render with `blur(20px) saturate(1.8)` | `webkit.spec.ts` | Pass |
| Key screens (Home, Shipments, a shipment, Inspection, Exceptions, Review queue) in light and dark at 1440 px: zero layout shift, screenshots | `webkit.spec.ts` | Pass. WebKit baselines are in `frontend/visual-baseline/webkit/`, separate from Chromium's because font rasterisation differs |
| Quick Look: springs in, moves between pages, closes and returns focus | `webkit.spec.ts` | Pass |
| Reduced motion: Quick Look is full size in its first visible frame (no scale-in); animations at most a short fade | `webkit.spec.ts` | Pass |
| All of `motion.spec.ts` | `motion.spec.ts` | Pass. Covers: no layout shift; reduced motion (zero durations, View Transitions skipped); theme and collapse View Transitions; the drawer reversing mid-way; the modal backdrop scale; the sidebar pill gliding and retargeting; the route crossfade; hairlines; frame pacing |

WebKit runs after the Chromium project, and the keyboard flow runs after both, so every WebKit screenshot sees the same seeded data.

## Safari-specific findings (fixed or accounted for)

1. **Default View Transition fade on a hidden snapshot.**
   - **What happened:** the window's old snapshot is hidden (`::view-transition-old(root) { display: none }`) so that the sidebar does not crossfade on route changes. WebKit still started its default `-ua-view-transition-fade-out` on it, which Chromium does not.
   - **Fix:** `animation: none` was added to that rule in `src/styles/global.css`. Route changes now run only our own crossfade in both engines.
2. **Headless WebKit paints at 30 Hz.**
   - **What happened:** an empty page measures 33 ms per frame in headless WebKit, against 16.7 ms in Chromium. The frame-pacing and scroll-smoothness checks had fixed limits (20 ms median), so WebKit failed them without dropping a frame.
   - **Fix:** they now measure the browser's own idle frame interval first and allow 1.2 × it (median) and 2.05 × (95th percentile). At 60 Hz those are the same limits as before.
3. **Lazy images below the fold.**
   - **What happened:** WebKit reports a `loading="lazy"` image that has not been scrolled to as not complete. Chromium reports it as complete.
   - **Fix:** the screenshot helpers wait only for images in view.
4. **Toolbar material on `::before`.** The toolbar draws its material on a pseudo-element, with both `backdrop-filter` and `-webkit-backdrop-filter`. WebKit reports the value on both properties.

## Not verified

- **Safari itself.** Playwright's WebKit is close to Safari but not identical: font smoothing, the system font, the compositor and GPU effects differ. A manual pass in Safari on macOS is still needed for the materials and the spring curves.
- **`prefers-reduced-transparency`.** Playwright cannot emulate it in either engine. The fallback rule's presence is checked, but its rendering is not.
- **iOS Safari and touch.** Not tested; the app is designed for desktop.
- **Firefox.** Not tested.
