# ADR 0018 — Styling: CSS Modules with CSS variables

**Status:** Accepted

## Context
Design is done in code with one token file. Two options were considered in Phase 0.

## Decision
- Styling uses CSS Modules (supported natively by Vite), with all values referencing CSS variables from `frontend/src/tokens/tokens.css`.
- A script test fails the build if a `.module.css` file contains raw colours (hex, `rgb()`, `hsl()`, named colours) or raw sizes outside an allowlist (`0`, `100%`, `1px` hairlines).
- No CSS-in-JS runtime.

## Alternatives considered
- **Tailwind v4 with `@theme` mapping the same variables:** strong scale enforcement, but adds a toolchain and moves styling into long class strings.
- **CSS-in-JS (styled-components, Emotion):** runtime cost and an extra dependency.
- **Global CSS only:** naming collisions.

## Consequences
- No extra styling dependency.
- Token discipline depends on the script test, which must exist before the first component.
