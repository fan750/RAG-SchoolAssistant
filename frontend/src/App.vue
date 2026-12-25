<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Compass, Layers, Moon, Search, Sun } from "lucide-vue-next";

import { fetchCampusOverview } from "./api/campus";
import { isRecord } from "./api/guards";
import { useStudentPrefs } from "./api/studentBoard";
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
import {
  normalizeHudSurfaceMode,
  postNativeHudMessage,
  useHudTheme,
} from "./composables/useHudTheme";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const hudTheme = useHudTheme();
const studentPrefs = useStudentPrefs();
const controller = new AbortController();

let teardownPaletteShortcut: (() => void) | null = null;
const previewSnapshot = ref<HudSnapshotData>(createFallbackHudSnapshot());

const primaryNav = [
  { to: "/workbench", label: "今日与课表" },
  { to: "/chat", label: "AI 助手" },
  { to: "/portal", label: "校园百宝箱" },
  { to: "/stats", label: "统计" },
  { to: "/settings", label: "设置" },
] as const;

const isChromelessHud = computed(() => route.meta["chromeless"] === true);
const isWorkbenchRoute = computed(() => route.path === "/workbench");
const isFullBleedHudRoute = computed(
  () => route.path === "/workbench" || route.path === "/stats",
);

const previewEdgeDockClass = computed(() =>
  hudTheme.hudSurfaceMode.value === "edge-left"
    ? "left-0 top-[22%] justify-start"
    : "right-0 top-[22%] justify-end",
);

function isInteractiveTitlebarTarget(target: EventTarget | null): boolean {
  return (
    target instanceof Element &&
    target.closest("button, a, input, select, textarea, [data-no-drag]") !== null
  );
}

function handleTitlebarMouseDown(event: MouseEvent): void {
  if (event.button !== 0) {
    return;
  }
  if (isInteractiveTitlebarTarget(event.target)) {
    return;
  }
  postNativeHudMessage({ action: "startWindowDrag" });
}

function handleTitlebarDoubleClick(event: MouseEvent): void {
  if (isInteractiveTitlebarTarget(event.target)) {
    return;
  }
  postNativeHudMessage({ action: "toggleWindowZoom" });
}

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

function handleNativeModeChange(event: Event): void {
  if ("detail" in event && isRecord(event.detail)) {
    const normalized = normalizeHudSurfaceMode(event.detail["mode"]);
    hudTheme.setHudSurfaceMode(normalized);
    studentPrefs.setEdgeSide(normalized);
  }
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
  const normalized = normalizeHudSurfaceMode(nextMode);
  hudTheme.setHudSurfaceMode(normalized);
  studentPrefs.setEdgeSide(normalized);
}

function handleToggleFloatingHud(): void {
  if (!postNativeHudMessage({ action: "toggleHud" })) {
    hudTheme.toggleFloatingHud();
  }
}

watch(
  () => studentPrefs.prefs.value.edgeSide,
  (nextSide) => {
    if (hudTheme.hudSurfaceMode.value !== nextSide) {
      hudTheme.setHudSurfaceMode(nextSide);
    }
  },
  { immediate: true },
);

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
    window.addEventListener("tongji-hud:mode-change", handleNativeModeChange);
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
    window.removeEventListener("tongji-hud:mode-change", handleNativeModeChange);
  }
  controller.abort();
});
</script>

<template>
  <!-- Standalone transparent overlay surface for macOS TongjiOverlayPanel / Tauri HUD window -->
  <RouterView v-if="isChromelessHud" />

  <!-- Unified Agent-HUD macOS Desktop & Browser Shell -->
  <div
    v-else
    :data-theme="hudTheme.theme.value"
    :class="[
      'flex flex-col bg-[var(--hud-bg)] text-[var(--hud-ink)] transition-colors duration-200',
      isWorkbenchRoute ? 'h-screen overflow-hidden' : 'min-h-screen',
    ]"
  >
    <!-- Single 38px macOS Native Draggable Window Titlebar -->
    <header
      data-window-drag
      class="sticky top-0 z-40 h-[38px] shrink-0 border-b border-[var(--hud-border)] bg-[var(--hud-sidebar)]/95 backdrop-blur-md select-none"
      style="-webkit-app-region: drag"
      @mousedown="handleTitlebarMouseDown"
      @dblclick="handleTitlebarDoubleClick"
    >
      <div
        :class="[
          'grid h-full w-full grid-cols-[1fr_auto_1fr] items-center gap-2 pr-3',
          hudTheme.isDesktopApp.value ? 'pl-[76px]' : 'pl-3.5',
        ]"
      >
        <!-- Left: Compact Brand + Teaching Week Dot -->
        <div class="flex min-w-0 items-center gap-2">
          <RouterLink
            to="/workbench"
            style="-webkit-app-region: no-drag"
            class="inline-flex shrink-0 items-center gap-1.5 rounded-[6px] px-1 py-0.5 text-[12px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
          >
            <span
              class="flex h-[18px] w-[18px] items-center justify-center rounded-[5px] bg-[var(--hud-blue)] text-white"
              aria-hidden="true"
            >
              <Compass class="h-3 w-3" />
            </span>
            <span>同济校园 HUD</span>
          </RouterLink>

          <span
            class="hidden lg:inline-flex min-w-0 items-center gap-1.5 truncate text-[11px] font-medium text-[var(--hud-dim)] hud-tabular"
            :title="auth.semesterWeekPill.value"
          >
            <span
              class="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--hud-ok)]"
              aria-hidden="true"
            />
            <span class="truncate">{{ auth.semesterWeekPill.value }}</span>
          </span>
        </div>

        <!-- Center: Authentic 26px macOS Student-First Segmented Navigation -->
        <nav
          aria-label="主导航"
          data-no-drag
          class="hud-seg-track flex h-[26px] items-center gap-0.5 p-[2px]"
          style="-webkit-app-region: no-drag"
        >
          <RouterLink
            v-for="item in primaryNav"
            :key="item.to"
            :to="item.to"
            class="hud-seg-pill inline-flex h-[22px] items-center rounded-[5px] px-2.5 text-[11.5px] font-medium text-[var(--hud-dim)] transition-colors hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
            active-class="hud-seg-pill-active text-[var(--hud-ink)]"
          >
            {{ item.label }}
          </RouterLink>
        </nav>

        <!-- Right: Minimal 26px Controls + Tongji IAM Capsule -->
        <div class="flex items-center justify-end gap-1.5">
          <button
            type="button"
            data-testid="toggle-floating-hud"
            :aria-pressed="hudTheme.floatingHudVisible.value"
            aria-label="切换边栏浮窗"
            title="边栏浮窗"
            style="-webkit-app-region: no-drag"
            :class="[
              'inline-flex h-[26px] items-center gap-1 rounded-[6px] border px-2 text-[11.5px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
              hudTheme.floatingHudVisible.value
                ? 'border-[var(--hud-ok)]/45 bg-[var(--hud-ok)]/15 text-[var(--hud-ok)]'
                : 'border-transparent text-[var(--hud-dim)] hover:border-[var(--hud-border)] hover:bg-[var(--hud-card)] hover:text-[var(--hud-ink)]',
            ]"
            @click="handleToggleFloatingHud()"
          >
            <Layers class="h-3.5 w-3.5" aria-hidden="true" />
            <span class="hidden xl:inline">边栏浮窗</span>
          </button>

          <button
            type="button"
            data-testid="open-command-palette"
            aria-label="打开全局校园搜索与快捷提问面板"
            title="全局速查与提问 (⌘K)"
            style="-webkit-app-region: no-drag"
            class="inline-flex h-[26px] items-center gap-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2 text-[11px] font-medium text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)] cursor-pointer"
            @click="palette.openPalette()"
          >
            <Search class="h-3 w-3" aria-hidden="true" />
            <kbd class="font-mono text-[10px] text-[var(--hud-dim)]">⌘K</kbd>
          </button>

          <button
            type="button"
            data-testid="toggle-hud-theme"
            :aria-label="hudTheme.theme.value === 'dark' ? '切换浅色外观' : '切换深色外观'"
            :title="hudTheme.theme.value === 'dark' ? '切换浅色外观' : '切换深色外观'"
            style="-webkit-app-region: no-drag"
            class="inline-flex h-[26px] w-[26px] items-center justify-center rounded-[6px] border border-transparent text-[var(--hud-dim)] transition-colors hover:border-[var(--hud-border)] hover:bg-[var(--hud-card)] hover:text-[var(--hud-ink)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
            @click="hudTheme.toggleTheme()"
          >
            <Sun v-if="hudTheme.theme.value === 'dark'" class="h-3.5 w-3.5" aria-hidden="true" />
            <Moon v-else class="h-3.5 w-3.5" aria-hidden="true" />
          </button>

          <button
            type="button"
            data-testid="open-tongji-auth"
            style="-webkit-app-region: no-drag"
            :class="[
              'inline-flex h-[26px] items-center gap-1.5 rounded-[6px] border px-2 text-[11.5px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
              auth.isAuthenticated.value
                ? 'border-[var(--hud-ok)]/35 bg-[var(--hud-ok)]/12 text-[var(--hud-ok)]'
                : 'border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-ink)] hover:bg-[var(--hud-card-hover)]',
            ]"
            @click="auth.openAuthModal()"
          >
            <span
              :class="[
                'h-1.5 w-1.5 shrink-0 rounded-full',
                auth.isAuthenticated.value ? 'bg-[var(--hud-ok)]' : 'bg-[var(--hud-blue)]',
              ]"
              aria-hidden="true"
            />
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

    <!-- In-browser Floating Screen-Edge HUD Preview Layer -->
    <div
      v-if="hudTheme.floatingHudVisible.value"
      data-testid="floating-hud-preview-layer"
      :data-edge-side="hudTheme.hudSurfaceMode.value"
      :class="['pointer-events-none fixed z-50 flex', previewEdgeDockClass]"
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

    <!-- Unified Dark/Light Surface Across Full-Bleed HUD & Secondary Views -->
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
      class="flex-1 w-full bg-[var(--hud-bg)] text-[var(--hud-ink)]"
    >
      <div class="mx-auto w-full max-w-[1220px] px-5 py-5">
        <RouterView />
      </div>
    </main>

    <TongjiAuthModal />
    <CommandPalette />
    <QuickAskDrawer />
  </div>
</template>
