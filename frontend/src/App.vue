<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { CalendarDays, Compass, Search, ShieldCheck, Sparkles, UserCheck } from "lucide-vue-next";

import { fetchCampusOverview } from "./api/campus";
import CommandPalette from "./components/CommandPalette.vue";
import QuickAskDrawer from "./components/QuickAskDrawer.vue";
import TongjiAuthModal from "./components/TongjiAuthModal.vue";
import HBadge from "./components/ui/HBadge.vue";
import HButton from "./components/ui/HButton.vue";
import { useAuthStore } from "./composables/useAuthStore";
import { useCommandPalette } from "./composables/useCommandPalette";

const auth = useAuthStore();
const palette = useCommandPalette();
const controller = new AbortController();
let teardownPaletteShortcut: (() => void) | null = null;

const navLinks = [
  { to: "/portal", label: "校园工作台" },
  { to: "/chat", label: "AI 助手" },
  { to: "/admin", label: "知识治理" },
  { to: "/organizer", label: "活动发布" },
] as const;

onMounted(async () => {
  teardownPaletteShortcut = palette.installGlobalShortcut();
  await Promise.allSettled([
    auth.refreshStatus(false, controller.signal),
    (async () => {
      try {
        const res = await fetchCampusOverview({ signal: controller.signal });
        if (res.ok && res.value.data !== null) {
          auth.setSemesterWeekPill(res.value.data.calendarWeek.label);
        }
      } catch {
        // Fallback label stays visible when offline.
      }
    })(),
  ]);
});

onUnmounted(() => {
  teardownPaletteShortcut?.();
  teardownPaletteShortcut = null;
  controller.abort();
});
</script>

<template>
  <div class="min-h-screen flex flex-col">
    <header
      class="sticky top-0 z-40 border-b border-zinc-200/75 bg-white/85 backdrop-blur-md"
    >
      <div
        class="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6"
      >
        <!-- Brand + live semester week pill -->
        <div class="flex items-center gap-3 min-w-0">
          <RouterLink
            to="/portal"
            class="flex items-center gap-2.5 group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40 rounded-xl"
          >
            <div
              class="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#006FEE] to-indigo-600 text-white shadow-sm shadow-blue-500/25 transition-transform group-hover:scale-105"
            >
              <Compass class="h-5 w-5" />
            </div>
            <div class="leading-tight">
              <p class="text-sm font-semibold tracking-tight text-zinc-900">
                同济校园工作台
              </p>
              <p class="text-[11px] text-zinc-500">
                Tongji Cockpit &amp; Citation RAG
              </p>
            </div>
          </RouterLink>

          <HBadge color="primary" size="sm" class="hidden md:inline-flex">
            <CalendarDays class="h-3 w-3" />
            <span>{{ auth.semesterWeekPill.value }}</span>
          </HBadge>
        </div>

        <!-- Navigation links -->
        <nav aria-label="主导航" class="flex items-center gap-1 rounded-2xl bg-zinc-100/80 p-1">
          <RouterLink
            v-for="item in navLinks"
            :key="item.to"
            :to="item.to"
            class="rounded-xl px-3 py-1.5 text-xs sm:text-sm font-medium text-zinc-600 transition-all hover:text-zinc-900"
            active-class="bg-white text-zinc-900 shadow-xs ring-1 ring-zinc-200/70"
          >
            {{ item.label }}
          </RouterLink>
        </nav>

        <!-- Right actions -->
        <div class="flex items-center gap-2">
          <button
            type="button"
            data-testid="open-command-palette"
            aria-label="打开全局校园搜索与快捷提问面板"
            class="inline-flex items-center gap-2 rounded-xl border border-zinc-200/90 bg-zinc-50/90 px-2.5 py-1.5 text-xs font-medium text-zinc-600 transition-colors hover:border-[#006FEE]/40 hover:bg-white hover:text-zinc-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40 cursor-pointer"
            @click="palette.openPalette()"
          >
            <Search class="h-3.5 w-3.5 text-zinc-400" />
            <span class="hidden lg:inline">校园速查</span>
            <kbd
              class="rounded-md border border-zinc-200 bg-white px-1.5 py-0.5 text-[10px] font-semibold text-zinc-500"
            >
              ⌘K
            </kbd>
          </button>

          <RouterLink to="/chat" class="hidden sm:inline-flex">
            <HButton variant="solid" color="primary" size="sm">
              <Sparkles class="h-3.5 w-3.5" />
              问问助手
            </HButton>
          </RouterLink>

          <HButton
            :variant="auth.isAuthenticated.value ? 'flat' : 'bordered'"
            :color="auth.isAuthenticated.value ? 'success' : 'default'"
            size="sm"
            @click="auth.openAuthModal()"
          >
            <UserCheck v-if="auth.isAuthenticated.value" class="h-3.5 w-3.5" />
            <ShieldCheck v-else class="h-3.5 w-3.5 text-[#006FEE]" />
            <span class="max-w-28 truncate">
              {{
                auth.currentUser.value
                  ? auth.currentUser.value.displayName
                  : "同济统一认证"
              }}
            </span>
          </HButton>
        </div>
      </div>
    </header>

    <main class="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:py-8">
      <RouterView />
    </main>

    <TongjiAuthModal />
    <CommandPalette />
    <QuickAskDrawer />
  </div>
</template>
