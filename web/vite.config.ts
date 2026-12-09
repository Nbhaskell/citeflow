/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The web UI runs on 127.0.0.1:5177 and talks to the API on 127.0.0.1:8400 through a proxy,
// so the browser sees one origin and the API needs no CORS settings.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5177,
    strictPort: true,
    // The object form keeps the browser's Host header (a plain string target rewrites it), so
    // the API's Origin check sees the same host as the Origin header.
    proxy: { "/api": { target: "http://127.0.0.1:8400", changeOrigin: false } },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/setupTests.ts"],
  },
});
