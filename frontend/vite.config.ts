import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND_PROXY = {
  "/api": "http://127.0.0.1:8000",
  "/buildings": "http://127.0.0.1:8000",
  "/forecast": "http://127.0.0.1:8000",
  "/recommendations": "http://127.0.0.1:8000",
  "/metrics": "http://127.0.0.1:8000",
  "/readings": "http://127.0.0.1:8000",
  "/summary": "http://127.0.0.1:8000",
  "/status": "http://127.0.0.1:8000",
  "/replay": "http://127.0.0.1:8000",
  "/docs": "http://127.0.0.1:8000",
  "/openapi.json": "http://127.0.0.1:8000",
};

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: BACKEND_PROXY,
  },
  preview: {
    host: "127.0.0.1",
    port: 4173,
    proxy: BACKEND_PROXY,
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/recharts") || id.includes("node_modules/d3-")) {
            return "vendor-charts";
          }
          if (id.includes("node_modules/lucide-react")) {
            return "vendor-icons";
          }
          if (id.includes("node_modules/@tanstack/")) {
            return "vendor-query";
          }
          if (id.includes("node_modules/react")) {
            return "vendor-react";
          }
          return undefined;
        },
      },
    },
  },
});
