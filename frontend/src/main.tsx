import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { loadFonts } from "./fonts";
import { RECORDED } from "./recorded/mode";
import { loadRecorded } from "./recorded/source";
import "./styles/global.css";
import { applyPrefs } from "./app/prefs";
import { applyTheme, readStoredMode } from "./theme/theme";

applyTheme(readStoredMode()); // before first paint: no theme flash
applyPrefs(); // density and reduced-motion override (Settings)

// Dev only: motion values tuned on /design apply to the whole app in this browser.
if (import.meta.env.DEV) {
  void import("./design/tunerStore").then((m) => {
    m.applyStoredMotion();
  });
}

const root = document.getElementById("root");
if (!root) throw new Error("missing #root");

// Recorded demo (ADR 0042): the snapshot index loads before the first render, so every
// read and image URL resolves synchronously against it.
const ready = RECORDED ? Promise.all([loadFonts(), loadRecorded()]) : loadFonts();

void ready.then(() => {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
