/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Node globals without @types/node (not a dependency): only the env lookup is needed.
declare const process: { env: Record<string, string | undefined> };

/** Dev and Playwright proxy `/api` to the backend, so the app uses one origin. */
const API_TARGET = process.env.CARGOMIND_API_URL ?? "http://127.0.0.1:8000";

/**
 * Recorded demo build (`vite build --mode recorded`, `make demo-build`; ADR 0042): the
 * no-key static demo for GitHub Pages. It reads the exported snapshots in
 * recorded/public/recorded instead of the API, is served under DEMO_BASE (the repository's
 * Pages path), and is written to dist-recorded/.
 */
const RECORDED_BASE = process.env.DEMO_BASE ?? "/cargomind/";

export default defineConfig(({ mode }) => ({
  ...(mode === "recorded"
    ? {
        base: RECORDED_BASE,
        publicDir: "recorded/public",
        define: { "import.meta.env.VITE_RECORDED": JSON.stringify("1") },
      }
    : {}),
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: API_TARGET, changeOrigin: false } },
  },
  css: { modules: { localsConvention: "camelCaseOnly" } },
  build: { sourcemap: false, ...(mode === "recorded" ? { outDir: "dist-recorded" } : {}) },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
    // Process tokens.css for real so `?raw` imports return the file in tests too.
    css: { include: [/tokens\.css/], modules: { classNameStrategy: "non-scoped" } },
  },
}));
