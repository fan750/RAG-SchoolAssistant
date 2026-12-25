/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/lucide-vue-next")) {
            return "vendor-icons";
          }
          if (id.includes("node_modules/vue") || id.includes("node_modules/@vue")) {
            return "vendor-vue";
          }
          if (
            id.includes("/src/components/stats/") ||
            id.includes("/src/views/HudStatsView.vue") ||
            id.includes("/src/components/hud/") ||
            id.includes("/src/views/HudOverlayView.vue")
          ) {
            return "hud-surfaces";
          }
          if (
            id.includes("/src/components/cockpit/") ||
            id.includes("/src/components/admin/") ||
            id.includes("/src/components/events/")
          ) {
            return "campus-panels";
          }
          return undefined;
        },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api/v1": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "happy-dom",
    include: ["tests/**/*.spec.ts"],
  },
});
