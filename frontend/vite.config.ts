/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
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
