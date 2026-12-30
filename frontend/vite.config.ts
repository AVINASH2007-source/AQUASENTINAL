import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "API_PROXY_TARGET");
  const target = process.env.API_PROXY_TARGET || env.API_PROXY_TARGET || "http://127.0.0.1:8000";
  return {
    plugins: [react(), tailwindcss()],
    server: { strictPort: true, proxy: { "/api": { target, ws: true } } },
  };
});
