import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local development and preview proxy to the native API on the project's port plan (8245).
const target = process.env.P45_API_URL || "http://127.0.0.1:8245";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, target]),
    ),
  },
  preview: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, target]),
    ),
  },
});
