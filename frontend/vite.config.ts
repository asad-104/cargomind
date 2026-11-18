/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Node globals without @types/node (not a dependency): only the env lookup is needed.
declare const process: { env: Record<string, string | undefined> };

/** Dev and Playwright proxy `/api` to the backend, so the app uses one origin. */
const API_TARGET = process.env.CARGOMIND_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: API_TARGET, changeOrigin: false } },
  },
  css: { modules: { localsConvention: "camelCaseOnly" } },
  build: { sourcemap: false },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}", "scripts/**/*.test.ts"],
    // Process tokens.css for real so `?raw` imports return the file in tests too.
    css: { include: [/tokens\.css/], modules: { classNameStrategy: "non-scoped" } },
  },
});
