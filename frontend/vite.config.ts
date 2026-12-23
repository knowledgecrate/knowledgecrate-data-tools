import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

const SHARED = ["/node_modules/lucide-react/", "/src/components/ui/", "/src/components/Faq.tsx", "/src/components/ToolCard.tsx",
  "/src/lib/format.ts", "/src/lib/plans.ts", "/src/lib/cn.ts"];

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: {
    sourcemap: false, manifest: true, target: "es2022", chunkSizeWarningLimit: 600,
    // Icons and small shared parts go in one file: left alone, each becomes a file of a few
    // hundred bytes, and every extra file costs a round trip on a real connection.
    rollupOptions: { output: { manualChunks: (id: string) => (SHARED.some((s) => id.includes(s)) ? "shared" : undefined) } },
  },
  worker: { format: "es" },
  server: { proxy: { "/api": "http://localhost:8080" } },
  test: { environment: "jsdom" },
} as any);
