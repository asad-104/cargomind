# ADR 0037 — Motion retune: soft spring for panels, faster response, dev-only Motion tuner

**Status:** Proposed (2026-11-18). The defaults below are in tokens.css. The final values will be picked with the Motion tuner and recorded here, which moves the ADR to Accepted.

## Context
The motion felt slightly stiff. Two causes:
- **Shared spring.** One critically damped spring (ωT = 7, 21 samples) drove data and panels alike, so panels had no settle.
- **Coarse curves.** The coarse `linear()` sampling made the ends of the curves read as straight segments.

The motion spec asks for a feel that is springy, interruptible and continuous, but restrained: no bounce on data.

## Decision
1. **Springs from parameters.**
   - **Model.** Every spring token is a damped oscillator released from rest, defined by a damping ratio ζ and a response ωT.
   - **Sampling.** Each is sampled at 41 points into `linear()` (`src/tokens/spring.ts`).
   - **Test.** A test checks that tokens.css equals the generated curves, so the parameters are the documented source.
2. **Three springs:**

   | Token | Use | ζ | ωT | Overshoot |
   |---|---|---|---|---|
   | `--ease-spring` | data, lists, counts, press | 1.00 | 8 (was 7) | 0 |
   | `--ease-spring-soft` (new) | panels, sheets, dialog, inspector, sidebar selection pill, tab and segment indicators, route change, shared elements, the modal backdrop scale | 0.82 | 9 | ~1.1% |
   | `--ease-spring-bounce` | drawer, toasts, toggle knob only | 0.70 | 10 | ~4.6% (unchanged) |

   - **Faster start.** A higher ωT gives a faster initial response at the same duration. For example, at 5% of the duration the data spring has covered 6.2% of the distance, against 4.9% before.
   - **Softer settle.** ζ < 1 settles softly on panels, while data stays critically damped.
3. **Durations.** The spec scale is unchanged (fast 120, base 200, panel 280, emphasized 400 ms). `--duration-route` (280 ms, new) times the route change separately. Reduced motion sets it to 0.
4. **Sheet.** A new `sheet` overlay kind (macOS sheet) drops from under the toolbar on the soft spring and mirrors out on the standard curve. Like the others, it animates transform and opacity only.
5. **Motion tuner (`/design`, development builds only).**
   - **Controls.** Live sliders for each spring's damping and response, and for the fast, base, panel and route durations.
   - **Previews.** They are applied to real components: the app-shell sidebar pill, tabs, segmented control, toggle, sheet, dialog, drawer, toast, route change and list entrance.
   - **Readouts and output.** It shows overshoot and settle readouts, a reduced-motion preview and "Copy as tokens".
   - **Mechanism.** Values are injected as one stylesheet scoped to `prefers-reduced-motion: no-preference` and `:root:not([data-motion="reduced"])`, so reduced motion always wins. They are remembered in this browser, so the tuned feel can be tried on the real screens.
   - **Production.** It is never in production builds: the gallery and a DEV-guarded dynamic import are the only entry points.

## Consequences
- **Mechanics unchanged.** No motion library, and still CSS transitions (interruptible) with transform and opacity only.
- **Final values.** Copying the tuner output into tokens.css also needs the parameters in `SPRINGS` updated, which the test enforces.
