<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  BarChart3,
  CalendarDays,
  Compass,
  Layers,
  Moon,
  Search,
  ShieldCheck,
  Sparkles,
  Sun,
  UserCheck,
} from "lucide-vue-next";

import { fetchCampusOverview } from "./api/campus";
import { isRecord } from "./api/guards";
import CommandPalette from "./components/CommandPalette.vue";
import HudNotchIsland, {
  type HudSnapshotData,
  type HudSurfaceMode,
  createFallbackHudSnapshot,
  parseHudSnapshot,
} from "./components/hud/HudNotchIsland.vue";
import QuickAskDrawer from "./components/QuickAskDrawer.vue";
import TongjiAuthModal from "./components/TongjiAuthModal.vue";
import { useAuthStore } from "./composables/useAuthStore";
import { useCommandPalette } from "./composables/useCommandPalette";
import { useHudTheme } from "./composables/useHudTheme";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const hudTheme = useHudTheme();
const controller = new AbortController();

let teardownPaletteShortcut: (() => void) | null = null;
const previewSnapshot = ref<HudSnapshotData>(createFallbackHudSnapshot());

const primaryNav = [
  { to: "/workbench", label: "工作台" },
  { to: "/stats", label: "校园统计" },
  { to: "/portal", label: "驾驶舱" },
  { to: "/chat", label: "AI 助手" },
  { to: "/organizer", label: "活动" },
  { to: "/admin", label: "治理" },
] as const;

const isChromelessHud = computed(() => route.meta["chromeless"] === true);
const isWorkbenchRoute = computed(() => route.path === "/workbench");
const isFullBleedHudRoute = computed(
  () => route.path === "/workbench" || route.path === "/stats",
);
const isClassicLightRoute = computed(
  () =>
    route.path === "/portal" ||
    route.path === "/chat" ||
    route.path === "/organizer" ||
    route.path === "/admin",
);

async function refreshPreviewSnapshot(): Promise<void> {
  try {
    const res = await fetch("/api/v1/hud/snapshot", {
      credentials: "include",
      signal: controller.signal,
    });
    if (!res.ok) return;
    const raw: unknown = await res.json();
    const parsed = parseHudSnapshot(raw);
    if (parsed.ok) {
      previewSnapshot.value = parsed.value;
    }
  } catch {
    // Keep fallback preview snapshot cleanly when offline or aborted.
  }
}

function handleNativeOpenAuth(): void {
  auth.openAuthModal();
}

function handleNativeOpenQuickAsk(event: Event): void {
  if ("detail" in event && isRecord(event.detail)) {
    const q = event.detail["question"];
    const ctx = event.detail["contextLabel"];
    palette.openQuickAsk(
      typeof q === "string" ? q : "",
      typeof ctx === "string" ? ctx : "来自桌面 HUD 浮窗",
    );
    return;
  }
  palette.openQuickAsk("", "来自桌面 HUD 浮窗");
}

function handlePreviewOpenRoute(path: string): void {
  hudTheme.setFloatingHudVisible(false);
  void router.push(path);
}

function handlePreviewQuickAsk(question: string, contextLabel: string): void {
  hudTheme.setFloatingHudVisible(false);
  palette.openQuickAsk(question, contextLabel);
}

function handlePreviewModeChange(nextMode: HudSurfaceMode): void {
  hudTheme.setHudSurfaceMode(nextMode);
}

function handleToggleFloatingHud(): void {
  hudTheme.toggleFloatingHud();
}

watch(
  () => [hudTheme.floatingHudVisible.value, auth.authVersion.value] as const,
  ([visible]) => {
    if (visible) {
      void refreshPreviewSnapshot();
    }
  },
  { immediate: true },
);

onMounted(async () => {
  teardownPaletteShortcut = palette.installGlobalShortcut();
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:open-auth", handleNativeOpenAuth);
    window.addEventListener("tongji-hud:open-quick-ask", handleNativeOpenQuickAsk);
  }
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
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:open-auth", handleNativeOpenAuth);
    window.removeEventListener("tongji-hud:open-quick-ask", handleNativeOpenQuickAsk);
  }
  controller.abort();
});
</script>

<template>
  <!-- Standalone transparent overlay surface for macOS TongjiOverlayPanel / Tauri HUD window -->
  <RouterView v-if="isChromelessHud" />

  <!-- Unified Agent-HUD Desktop & Browser Shell -->
  <div
    v-else
    :data-theme="hudTheme.theme.value"
    :class="[
      'flex flex-col bg-[var(--hud-bg)] text-[var(--hud-ink)] transition-colors duration-200',
      isWorkbenchRoute ? 'h-screen overflow-hidden' : 'min-h-screen',
    ]"
  >
    <header
      class="sticky top-0 z-40 border-b border-[var(--hud-border)] bg-[var(--hud-sidebar)]/95 backdrop-blur-md"
    >
      <div
        :class="[
          'mx-auto flex w-full flex-wrap items-center justify-between gap-2.5 px-4 py-2',
          hudTheme.isDesktopApp.value ? 'pl-20' : '',
        ]"
      >
        <!-- Brand + Teaching Week -->
        <div class="flex items-center gap-2.5 min-w-0">
          <RouterLink
            to="/workbench"
            class="flex items-center gap-2 rounded-lg px-1 py-0.5 transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
          >
            <span
              class="flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--hud-blue)] text-white shadow-xs"
              aria-hidden="true"
            >
              <Compass class="h-4 w-4" />
            </span>
            <span class="flex flex-col leading-tight">
              <span class="text-[13px] font-semibold tracking-tight text-[var(--hud-ink)]">
                同济校园 HUD
              </span>
              <span class="text-[10px] text-[var(--hud-dim)]">
                Tongji Desktop &amp; Citation RAG
              </span>
            </span>
          </RouterLink>

          <span
            class="hidden md:inline-flex items-center gap-1 rounded-full border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--hud-dim)] hud-tabular"
          >
            <CalendarDays class="h-3 w-3 text-[var(--hud-ok)]" aria-hidden="true" />
            <span>{{ auth.semesterWeekPill.value }}</span>
          </span>
        </div>

        <!-- Center Segmented Mode Switcher -->
        <nav
          aria-label="主导航"
          class="flex items-center gap-0.5 rounded-xl border border-[var(--hud-border)] bg-black/15 p-0.5"
        >
          <RouterLink
            v-for="item in primaryNav"
            :key="item.to"
            :to="item.to"
            class="rounded-lg px-2.5 py-1 text-xs font-medium text-[var(--hud-dim)] transition-colors hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
            active-class="bg-[var(--hud-card-hover)] text-[var(--hud-ink)] shadow-2xs ring-1 ring-[var(--hud-border)]"
          >
            {{ item.label }}
          </RouterLink>
        </nav>

        <!-- Right Desktop Controls -->
        <div class="flex items-center gap-1.5">
          <button
            type="button"
            data-testid="open-command-palette"
            aria-label="打开全局校园搜索与快捷提问面板"
            class="inline-flex items-center gap-1.5 rounded-lg border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-1 text-xs font-medium text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)] cursor-pointer"
            @click="palette.openPalette()"
          >
            <Search class="h-3.5 w-3.5" aria-hidden="true" />
            <span class="hidden xl:inline">速查</span>
            <kbd
              class="rounded border border-[var(--hud-border)] px-1 py-0.2 text-[10px] font-mono text-[var(--hud-dim)]"
            >
              ⌘K
            </kbd>
          </button>

          <button
            type="button"
            data-testid="toggle-floating-hud"
            :aria-pressed="hudTheme.floatingHudVisible.value"
            aria-label="切换顶部刘海悬浮 HUD 预览"
            :class="[
              'inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
              hudTheme.floatingHudVisible.value
                ? 'border-[var(--hud-ok)]/50 bg-[var(--hud-ok)]/15 text-[var(--hud-ok)]'
                : 'border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-dim)] hover:text-[var(--hud-ink)]',
            ]"
            @click="handleToggleFloatingHud()"
          >
            <Layers class="h-3.5 w-3.5" aria-hidden="true" />
            <span class="hidden lg:inline">刘海 HUD</span>
          </button>

          <button
            type="button"
            data-testid="toggle-hud-theme"
            :aria-label="hudTheme.theme.value === 'dark' ? '切换浅色外观' : '切换深色外观'"
            class="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
            @click="hudTheme.toggleTheme()"
          >
            <Sun v-if="hudTheme.theme.value === 'dark'" class="h-3.5 w-3.5" aria-hidden="true" />
            <Moon v-else class="h-3.5 w-3.5" aria-hidden="true" />
          </button>

          <RouterLink
            to="/stats"
            aria-label="打开校园统计与热力图"
            class="hidden sm:inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
          >
            <BarChart3 class="h-3.5 w-3.5" aria-hidden="true" />
          </RouterLink>

          <RouterLink
            to="/chat"
            class="hidden md:inline-flex items-center gap-1 rounded-lg bg-[var(--hud-blue)] px-2.5 py-1 text-xs font-medium text-white transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
          >
            <Sparkles class="h-3.5 w-3.5" aria-hidden="true" />
            <span>问助手</span>
          </RouterLink>

          <button
            type="button"
            data-testid="open-tongji-auth"
            :class="[
              'inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
              auth.isAuthenticated.value
                ? 'border-[var(--hud-ok)]/40 bg-[var(--hud-ok)]/15 text-[var(--hud-ok)]'
                : 'border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-ink)] hover:bg-[var(--hud-card-hover)]',
            ]"
            @click="auth.openAuthModal()"
          >
            <UserCheck v-if="auth.isAuthenticated.value" class="h-3.5 w-3.5" aria-hidden="true" />
            <ShieldCheck v-else class="h-3.5 w-3.5 text-[var(--hud-blue)]" aria-hidden="true" />
            <span class="max-w-28 truncate">
              {{
                auth.currentUser.value
                  ? auth.currentUser.value.displayName
                  : "同济统一认证"
              }}
            </span>
          </button>
        </div>
      </div>
    </header>

    <!-- In-browser Floating Notch / Edge HUD Preview Layer -->
    <div
      v-if="hudTheme.floatingHudVisible.value"
      data-testid="floating-hud-preview-layer"
      class="pointer-events-none fixed inset-x-0 top-12 z-50 flex justify-center"
    >
      <div class="pointer-events-auto">
        <HudNotchIsland
          :snapshot="previewSnapshot"
          :mode="hudTheme.hudSurfaceMode.value"
          :theme="hudTheme.theme.value"
          @open-route="handlePreviewOpenRoute"
          @open-auth="auth.openAuthModal()"
          @open-quick-ask="handlePreviewQuickAsk"
          @change-mode="handlePreviewModeChange"
        />
      </div>
    </div>

    <!-- Full-bleed Workbench / Stats canvas vs Classic HeroUI Light Sheet -->
    <main
      v-if="isFullBleedHudRoute"
      :class="[
        'flex-1 min-h-0 flex flex-col',
        isWorkbenchRoute ? 'overflow-hidden' : '',
      ]"
    >
      <RouterView />
    </main>
    <main
      v-else
      :class="[
        'flex-1 w-full',
        isClassicLightRoute ? 'bg-[#f8f9fb] text-zinc-900' : '',
      ]"
    >
      <div class="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:py-8">
        <RouterView />
      </div>
    </main>

    <TongjiAuthModal />
    <CommandPalette />
    <QuickAskDrawer />
  </div>
</template>
