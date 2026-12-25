import { createMemoryHistory, createRouter, createWebHistory, type Router } from "vue-router";

import AdminView from "../views/AdminView.vue";
import ChatView from "../views/ChatView.vue";
import OrganizerView from "../views/OrganizerView.vue";
import PortalView from "../views/PortalView.vue";

export const routes = [
  { path: "/", redirect: "/portal" },
  { path: "/portal", name: "portal", component: PortalView },
  { path: "/chat", name: "chat", component: ChatView },
  { path: "/organizer", name: "organizer", component: OrganizerView },
  { path: "/admin", name: "admin", component: AdminView },
];

export function buildRouter(useMemoryHistory = false): Router {
  return createRouter({
    history: useMemoryHistory ? createMemoryHistory() : createWebHistory(),
    routes,
  });
}
