// PAPER TRADING ONLY. Not financial advice.
// Trading involves risk of loss.
//
// frontend/vite.config.js
// --------------------------
// Dev-server proxy forwards /api and /ws to the real API Gateway
// endpoints so the frontend can use relative paths in development
// without hardcoding an endpoint or hitting CORS. In production builds
// there is no dev server - config.js's API_ENDPOINT/WS_ENDPOINT (read
// from import.meta.env) are used directly instead.

import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.VITE_API_ENDPOINT || "http://localhost:3000";
  const wsTarget = env.VITE_WS_ENDPOINT || "ws://localhost:3001";

  return {
    base: "/aws-stock-agent-v2/", plugins: [react()],
    server: {
      proxy: {
        "/api": {
          target: apiTarget,
          changeOrigin: true,
          secure: true,
          rewrite: (path) => path.replace(/^\/api/, ""),
        },
        "/ws": {
          target: wsTarget,
          ws: true,
          changeOrigin: true,
        },
      },
    },
    build: {
      sourcemap: true,
    },
  };
});

