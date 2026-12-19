import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: { sourcemap: false, manifest: true, target: "es2022", chunkSizeWarningLimit: 600 },
  worker: { format: "es" },
  server: { proxy: { "/api": "http://localhost:8080" } },
  test: { environment: "jsdom" },
} as any);
