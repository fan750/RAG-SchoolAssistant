import { createMemoryHistory, createRouter, createWebHistory, type Router } from "vue-router";

export const routes = [
  { path: "/", redirect: "/workbench" },
  { path: "/workbench", name: "workbench", component: () => import("../views/HudWorkbenchView.vue") },
  { path: "/stats", name: "stats", component: () => import("../views/HudStatsView.vue") },
  {
    path: "/hud",
    name: "hud",
    component: () => import("../views/HudOverlayView.vue"),
    meta: { chromeless: true },
  },
  { path: "/hud-overlay", redirect: "/hud" },
  { path: "/portal", name: "portal", component: () => import("../views/PortalView.vue") },
  { path: "/chat", name: "chat", component: () => import("../views/ChatView.vue") },
  { path: "/organizer", name: "organizer", component: () => import("../views/OrganizerView.vue") },
  { path: "/admin", name: "admin", component: () => import("../views/AdminView.vue") },
  { path: "/settings", name: "settings", component: () => import("../views/SettingsView.vue") },
];

export function buildRouter(useMemoryHistory = false): Router {
  return createRouter({
    history: useMemoryHistory ? createMemoryHistory() : createWebHistory(),
    routes,
  });
}
