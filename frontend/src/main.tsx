import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { loadFonts } from "./fonts";
import "./styles/global.css";
import { applyTheme, readStoredMode } from "./theme/theme";

applyTheme(readStoredMode()); // before first paint: no theme flash

const root = document.getElementById("root");
if (!root) throw new Error("missing #root");

void loadFonts().then(() => {
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
