import { createMemoryHistory, createRouter, createWebHistory, type Router } from "vue-router";

import AdminView from "../views/AdminView.vue";
import ChatView from "../views/ChatView.vue";
import HudOverlayView from "../views/HudOverlayView.vue";
import HudStatsView from "../views/HudStatsView.vue";
import HudWorkbenchView from "../views/HudWorkbenchView.vue";
import OrganizerView from "../views/OrganizerView.vue";
import PortalView from "../views/PortalView.vue";
import SettingsView from "../views/SettingsView.vue";

export const routes = [
  { path: "/", redirect: "/workbench" },
  { path: "/workbench", name: "workbench", component: HudWorkbenchView },
  { path: "/stats", name: "stats", component: HudStatsView },
  { path: "/hud", name: "hud", component: HudOverlayView, meta: { chromeless: true } },
  { path: "/hud-overlay", redirect: "/hud" },
  { path: "/portal", name: "portal", component: PortalView },
  { path: "/chat", name: "chat", component: ChatView },
  { path: "/organizer", name: "organizer", component: OrganizerView },
  { path: "/admin", name: "admin", component: AdminView },
  { path: "/settings", name: "settings", component: SettingsView },
];

export function buildRouter(useMemoryHistory = false): Router {
  return createRouter({
    history: useMemoryHistory ? createMemoryHistory() : createWebHistory(),
    routes,
  });
}
