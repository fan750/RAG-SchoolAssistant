<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { isRecord } from "./api/guards";
import { useStudentPrefs } from "./api/studentBoard";
import CommandPalette from "./components/CommandPalette.vue";
import type { HudSurfaceMode } from "./components/hud/HudNotchIsland.vue";
import QuickAskDrawer from "./components/QuickAskDrawer.vue";
import TongjiAuthModal from "./components/TongjiAuthModal.vue";
import MagpieIcon from "./components/ui/MagpieIcon.vue";

const HudNotchIsland = defineAsyncComponent(
  () => import("./components/hud/HudNotchIsland.vue"),
);
import { useAuthStore } from "./composables/useAuthStore";
import { useCommandPalette } from "./composables/useCommandPalette";
import {
  installDesktopBridge,
  isMacDesktop,
  commandShortcutLabel,
  sidebarShortcutLabel,
  normalizeHudSurfaceMode,
  postNativeHudMessage,
  useHudTheme,
} from "./composables/useHudTheme";
import {
  MAGPIE_SIDE_MAX,
  MAGPIE_SIDE_MIN,
  type SpringPlan,
  type SpringSample,
  moveTopNavThumb,
  planNavSpring,
  prefersReducedMotion,
  sampleNavSpringAt,
  useMagpieNav,
} from "./composables/useMagpieNav";

interface PrimaryNavItem {
  readonly to: string;
  readonly label: string;
  readonly group: string;
  readonly vtName: string;
  readonly icon: "workbench" | "portal" | "stats" | "settings";
}

const primaryNav: readonly PrimaryNavItem[] = [
  {
    to: "/workbench",
    label: "今日与课表",
    group: "学业",
    vtName: "nav-workbench",
    icon: "workbench",
  },
  {
    to: "/portal",
    label: "校园百宝箱",
    group: "校园",
    vtName: "nav-portal",
    icon: "portal",
  },
  {
    to: "/stats",
    label: "统计",
    group: "学业",
    vtName: "nav-stats",
    icon: "stats",
  },
  {
    to: "/settings",
    label: "设置",
    group: "系统",
    vtName: "nav-settings",
    icon: "settings",
  },
] as const;

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const hudTheme = useHudTheme();
const studentPrefs = useStudentPrefs();
const magpieNav = useMagpieNav();
const controller = new AbortController();

let teardownDesktop: (() => void) | null = null;
let teardownPaletteShortcut: (() => void) | null = null;
let teardownNavShortcut: (() => void) | null = null;
let navResizeObserver: ResizeObserver | null = null;

const sidebarElRef = ref<HTMLElement | null>(null);
const sidebarNavRef = ref<HTMLElement | null>(null);
const topbarNavRef = ref<HTMLElement | null>(null);
let highlightTarget: SpringSample | null = null;
let highlightSpring: {
  readonly plan: SpringPlan;
  readonly startedAt: number;
  readonly animation: Animation;
} | null = null;

const isChromelessHud = computed(() => route.meta["chromeless"] === true);
const isFullBleedHudRoute = computed(
  () => route.path === "/portal" || route.path === "/workbench" || route.path === "/chat" || route.path === "/stats",
);
const isSidebarMode = computed(() => magpieNav.isSidebarMode.value);

const activeNavItem = computed<PrimaryNavItem | null>(() => {
  const path = route.path;
  return (
    primaryNav.find((item) => path === item.to || path.startsWith(`${item.to}/`)) ??
    null
  );
});

const breadcrumbGroup = computed<string>(() => {
  if (route.path.startsWith("/organizer")) return "校园";
  if (route.path.startsWith("/admin")) return "系统";
  return activeNavItem.value?.group ?? "学业";
});
const breadcrumbTitle = computed<string>(() => {
  if (route.path === "/chat") return "问答与历史";
  if (route.path.startsWith("/organizer")) return "活动与讲座";
  if (route.path.startsWith("/admin")) return "知识库治理";
  return activeNavItem.value?.label ?? "今日与课表";
});

const compactSemesterWeekPill = computed<string>(() => {
  const raw = auth.semesterWeekPill.value.trim();
  const weekMatch = /第\s*(\d+)\s*(?:教学)?周/u.exec(raw);
  const yearMatch = /20(\d{2})\s*[-–]\s*20(\d{2})/u.exec(raw);
  const termMatch = /第\s*([一二12])\s*学期/u.exec(raw);
  if (weekMatch !== null && yearMatch !== null) {
    const term = termMatch !== null ? ` 第${termMatch[1]}学期` : "";
    return `${yearMatch[1]}-${yearMatch[2]}${term} · 第 ${weekMatch[1]} 周`;
  }
  return raw;
});

const previewEdgeDockClass = computed(() =>
  hudTheme.hudSurfaceMode.value === "edge-left"
    ? "left-0 top-[22%] justify-start"
    : "right-0 top-[22%] justify-end",
);

const sidebarToggleLabel = computed(() =>
  (isSidebarMode.value ? "收起边栏" : "展开边栏") + " (" + sidebarShortcutLabel + ")",
);

const themeToggleLabel = computed(() =>
  hudTheme.theme.value === "dark" ? "切换浅色外观" : "切换深色外观",
);
const accountLabel = computed(() => auth.isAuthenticated.value
  ? `管理同济账户 · ${auth.currentUser.value?.displayName || "已登录"}`
  : "登录同济");

const shellSidebarStyle = computed<Record<string, string>>(() => ({
  "--magpie-side-w": `${magpieNav.sidebarWidth.value}px`,
}));

function isNavItemActive(to: string): boolean {
  return route.path === to || route.path.startsWith(`${to}/`);
}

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

function handleSidebarEdgePointerDown(event: PointerEvent): void {
  magpieNav.beginSidebarResize(event, sidebarElRef.value);
}

function handleSidebarEdgeKeyDown(event: KeyboardEvent): void {
  if (!isSidebarMode.value) return;
  const step = event.shiftKey ? 28 : 8;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    magpieNav.setSidebarWidth(magpieNav.sidebarWidth.value - step);
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    magpieNav.setSidebarWidth(magpieNav.sidebarWidth.value + step);
  }
}

function stopHighlightSpring(): void {
  highlightSpring?.animation.cancel();
  highlightSpring = null;
}

function syncNavIndicators(animate: boolean, pressed?: EventTarget | null): void {
  const nav = isSidebarMode.value ? sidebarNavRef.value : topbarNavRef.value;
  const thumb = nav?.querySelector<HTMLElement>("[data-nav-highlight]");
  const item = pressed instanceof HTMLElement
    ? pressed
    : nav?.querySelector<HTMLElement>(`[data-vt-name="${activeNavItem.value?.vtName}"]`);
  if (!thumb || !item) return;
  if (!isSidebarMode.value) {
    moveTopNavThumb(thumb, item, animate);
    return;
  }

  const y = item.offsetTop;
  const h = item.offsetHeight;
  if (highlightTarget?.y === y && highlightTarget.h === h) return;
  const now = performance.now();
  const from = highlightSpring
    ? sampleNavSpringAt(highlightSpring.plan, highlightSpring.startedAt, now)
    : highlightTarget;
  stopHighlightSpring();
  highlightTarget = { y, h, vy: 0, vh: 0 };
  thumb.style.transform = `translateY(${y}px)`;
  if (!animate || !from || prefersReducedMotion() || typeof thumb.animate !== "function") return;

  const plan = planNavSpring(from, y, h);
  const animation = thumb.animate(plan.samples.map(s => ({ transform: `translateY(${s.y}px)` })), {
    duration: plan.durationMs, easing: "linear",
  });
  highlightSpring = { plan, startedAt: now, animation };
}

function observeNavSize(): void {
  navResizeObserver?.disconnect();
  navResizeObserver = null;

  const observed = isSidebarMode.value ? sidebarNavRef.value : topbarNavRef.value;
  if (observed !== null && typeof ResizeObserver !== "undefined") {
    navResizeObserver = new ResizeObserver(() => {
      syncNavIndicators(false);
    });
    navResizeObserver.observe(observed);
  }
}

function handleNativeOpenAuth(): void {
  auth.loginOrManage();
}

function handleNativeAuthSucceeded(): void {
  void auth.refreshStatus(false);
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
  hudTheme.toggleFloatingHud();
}

function handleToggleNavLayout(): void {
  magpieNav.toggleNavLayout(true);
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

watch(() => route.path, () => syncNavIndicators(true));

watch(isSidebarMode, async () => {
  stopHighlightSpring();
  highlightTarget = null;
  await nextTick();
  observeNavSize();
  syncNavIndicators(false);
});

onMounted(async () => {
  teardownPaletteShortcut = palette.installGlobalShortcut();
  teardownNavShortcut = magpieNav.installGlobalShortcut();
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:open-auth", handleNativeOpenAuth);
    window.addEventListener("tongji-hud:auth-succeeded", handleNativeAuthSucceeded);
    window.addEventListener("tongji-hud:open-quick-ask", handleNativeOpenQuickAsk);
    window.addEventListener("tongji-hud:mode-change", handleNativeModeChange);
    teardownDesktop = installDesktopBridge(router);
  }

  await nextTick();
  observeNavSize();
  syncNavIndicators(false);

  await auth.refreshStatus(false, controller.signal, isChromelessHud.value ? false : undefined);
});

onUnmounted(() => {
  stopHighlightSpring();
  navResizeObserver?.disconnect();
  navResizeObserver = null;
  teardownDesktop?.();
  teardownPaletteShortcut?.();
  teardownPaletteShortcut = null;
  teardownNavShortcut?.();
  teardownNavShortcut = null;
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:open-auth", handleNativeOpenAuth);
    window.removeEventListener("tongji-hud:auth-succeeded", handleNativeAuthSucceeded);
    window.removeEventListener("tongji-hud:open-quick-ask", handleNativeOpenQuickAsk);
    window.removeEventListener("tongji-hud:mode-change", handleNativeModeChange);
  }
  controller.abort();
});
</script>

<template>
  <!-- Standalone transparent overlay surface for macOS TongjiOverlayPanel / Tauri HUD window -->
  <RouterView v-if="isChromelessHud" />

  <!-- Unified Magpie + Agent-HUD macOS Desktop & Browser Shell -->
  <div
    v-else
    :data-theme="hudTheme.theme.value"
    :data-nav-layout="magpieNav.navLayout.value"
    :style="shellSidebarStyle"
    :class="[
      'magpie-shell relative flex bg-background text-foreground transition-colors duration-200',
      isFullBleedHudRoute ? 'h-screen overflow-hidden' : 'min-h-screen',
      magpieNav.isDraggingSidebar.value ? 'select-none cursor-col-resize' : '',
    ]"
  >
    <!-- MAGPIE LEFT SIDEBAR (when navLayout === 'side') -->
    <aside
      v-if="isSidebarMode"
      ref="sidebarElRef"
      data-testid="magpie-sidebar"
      data-vt-name="side"
      class="fixed inset-y-0 left-0 z-30 flex flex-col bg-[var(--hud-sidebar)] select-none"
      :style="{ width: `${magpieNav.sidebarWidth.value}px` }"
    >
      <!-- Sidebar Top Row: macOS Traffic-Light Safe Brand + Sidebar Toggle -->
      <div
        data-window-drag-side
        :class="[
          'flex h-[44px] shrink-0 items-center gap-1 pr-2',
          isMacDesktop() ? 'pl-[76px]' : 'pl-3',
        ]"
        style="-webkit-app-region: drag"
        @mousedown="handleTitlebarMouseDown"
        @dblclick="handleTitlebarDoubleClick"
      >
        <button
          type="button"
          data-testid="toggle-nav-layout"
          data-vt-name="side-toggle"
          data-no-drag
          :aria-label="sidebarToggleLabel"
          :title="sidebarToggleLabel"
          :aria-pressed="isSidebarMode"
          style="-webkit-app-region: no-drag"
          class="magpie-icon-btn"
          @click="handleToggleNavLayout"
        >
          <MagpieIcon name="sidebar-toggle" :size="15" :filled="isSidebarMode" />
        </button>

        <RouterLink
          to="/workbench"
          data-vt-name="brand"
          data-no-drag
          aria-label="同济校园 HUD"
          style="-webkit-app-region: no-drag"
          class="whitespace-nowrap rounded-md px-0.5 py-0.5 text-[12.5px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
        >
          <img src="./assets/tongji-hud.png" alt="" width="20" height="20" draggable="false" />
          <span class="brand-name">同济校园<span class="brand-suffix"> HUD</span></span>
        </RouterLink>
      </div>

      <!-- Sidebar navigation -->
      <div class="hud-bare-scroll flex-1 min-h-0 overflow-y-auto px-2.5 pb-2.5 pt-1">
        <nav
          ref="sidebarNavRef"
          aria-label="主导航"
          data-no-drag
          class="relative flex flex-col gap-[2px]"
          style="-webkit-app-region: no-drag"
        >
          <!-- Spring-Gliding Active Highlight Shape (HeroUI surface pill) -->
          <i
            data-nav-highlight
            data-testid="magpie-side-hl"
            aria-hidden="true"
            :hidden="!activeNavItem"
            class="magpie-side-hl pointer-events-none absolute inset-x-0 top-0 z-0 h-[30px] rounded-[7px]"
          />

          <RouterLink
            v-for="item in primaryNav"
            :key="item.to"
            :to="item.to"
            :data-vt-name="item.vtName"
            :data-nav-active="isNavItemActive(item.to)"
            @pointerdown.left.exact="syncNavIndicators(true, $event.currentTarget)"
            @pointercancel="syncNavIndicators(true)"
            @pointerleave="($event.buttons & 1) && syncNavIndicators(true)"
            :class="[
              'magpie-side-row group relative z-10 flex h-[30px] w-full items-center gap-[9px] rounded-[7px] px-2 text-[13px] transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
              isNavItemActive(item.to)
                ? 'font-medium text-foreground'
                : 'text-[var(--hud-ink-2)] hover:text-foreground',
            ]"
          >
            <span
              data-nav-icon
              :class="[
                'inline-flex h-[16px] w-[16px] shrink-0 items-center justify-center transition-colors duration-150',
                isNavItemActive(item.to) ? 'text-foreground' : 'text-muted group-hover:text-foreground',
              ]"
              aria-hidden="true"
            >
              <MagpieIcon v-if="item.icon === 'workbench'" name="grid" :size="15" />
              <MagpieIcon v-else-if="item.icon === 'portal'" name="library" :size="16" />
              <MagpieIcon v-else-if="item.icon === 'stats'" name="usage" :size="16" />
              <MagpieIcon v-else name="settings" :size="15" />
            </span>
            <span data-nav-label class="min-w-0 truncate">{{ item.label }}</span>
          </RouterLink>
        </nav>
      </div>

      <!-- Sidebar Foot: Quiet Live Tongji Status Row (modeled on magpie .side-gw) -->
      <div class="shrink-0 px-2.5 py-2">
        <button
          type="button"
          data-testid="sidebar-tongji-status"
          class="flex h-[30px] w-full items-center gap-2 rounded-[8px] bg-[var(--hud-card)] px-2.5 text-left text-[11.5px] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] cursor-pointer"
          @click="auth.loginOrManage()"
        >
          <span
            :class="[
              'h-1.5 w-1.5 shrink-0 rounded-full',
              auth.isAuthenticated.value
                ? 'bg-[var(--hud-ok)]'
                : 'bg-muted',
            ]"
            aria-hidden="true"
          />
          <span
            data-nav-label
            class="min-w-0 flex-1 truncate hud-tabular"
            :title="auth.semesterWeekPill.value"
          >
            {{ compactSemesterWeekPill }}
          </span>
        </button>
      </div>

      <!-- Resizable Sidebar Drag Edge (modeled on magpie .side-edge) -->
      <div
        data-testid="magpie-side-edge"
        role="separator"
        aria-orientation="vertical"
        aria-label="调整侧边栏宽度"
        :aria-valuenow="magpieNav.sidebarWidth.value"
        :aria-valuemin="MAGPIE_SIDE_MIN"
        :aria-valuemax="MAGPIE_SIDE_MAX"
        tabindex="0"
        class="magpie-side-edge absolute inset-y-0 -right-[4px] z-20 w-[8px] cursor-col-resize touch-none"
        @pointerdown="handleSidebarEdgePointerDown"
        @keydown="handleSidebarEdgeKeyDown"
      />
    </aside>

    <!-- RIGHT WORKSPACE COLUMN (shifted cleanly by sidebar width in sidebar mode) -->
    <div
      class="flex min-w-0 flex-1 flex-col"
      :style="isSidebarMode ? { paddingLeft: `${magpieNav.sidebarWidth.value}px` } : undefined"
    >
      <header
        data-window-drag
        class="window-bar sticky top-0 z-40 shrink-0 bg-[var(--hud-bg)] select-none"
        :class="{ 'top-nav': !isSidebarMode }"
        @mousedown="handleTitlebarMouseDown"
        @dblclick="handleTitlebarDoubleClick"
      >
        <div v-if="isSidebarMode" data-testid="magpie-breadcrumb" class="flex min-w-0 items-baseline gap-1.5 text-[13px]">
          <span class="text-muted">{{ breadcrumbGroup }}</span>
          <span class="text-muted" aria-hidden="true">/</span>
          <b class="truncate font-semibold">{{ breadcrumbTitle }}</b>
        </div>
        <template v-else>
          <div class="window-brand" :class="{ 'mac-traffic-lights': isMacDesktop() }">
            <button
              type="button"
              data-testid="toggle-nav-layout"
              data-vt-name="side-toggle"
              data-no-drag
              :aria-label="sidebarToggleLabel"
              :title="sidebarToggleLabel"
              :aria-pressed="isSidebarMode"
              class="magpie-icon-btn"
              @click="handleToggleNavLayout"
            >
              <MagpieIcon name="sidebar-toggle" :size="16" />
            </button>
            <RouterLink
              to="/workbench"
              data-vt-name="brand"
              data-no-drag
              class="truncate rounded-md px-1 py-0.5 text-[12.5px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-80"
            >
              <img src="./assets/tongji-hud.png" alt="" width="20" height="20" draggable="false" />
              <span class="truncate">同济校园 HUD</span>
            </RouterLink>
            <span class="hidden xl:inline-block truncate text-[11px] text-muted hud-tabular" :title="auth.semesterWeekPill.value">
              {{ compactSemesterWeekPill }}
            </span>
          </div>
          <nav
            ref="topbarNavRef"
            aria-label="主导航"
            data-testid="magpie-topbar-nav"
            data-no-drag
            class="magpie-seg"
          >
            <span
              data-nav-highlight
              data-testid="magpie-top-thumb"
              class="magpie-seg-thumb"
              aria-hidden="true"
              :hidden="!activeNavItem"
            />
            <RouterLink
              v-for="item in primaryNav"
              :key="item.to"
              :to="item.to"
              :data-vt-name="item.vtName"
              :data-nav-active="isNavItemActive(item.to)"
            >{{ item.label }}</RouterLink>
          </nav>
        </template>

        <div data-vt-name="actions" class="window-actions" data-no-drag>
          <button
            type="button"
            data-testid="toggle-floating-hud"
            class="magpie-icon-btn"
            :aria-pressed="hudTheme.floatingHudVisible.value"
            aria-label="切换边栏浮窗"
            :title="hudTheme.floatingHudVisible.value ? '隐藏边栏浮窗' : '显示边栏浮窗'"
            @click="handleToggleFloatingHud()"
          >
            <MagpieIcon name="pin" :size="15" />
            <span class="sr-only">边栏浮窗</span>
          </button>
          <button
            type="button"
            data-testid="open-command-palette"
            class="magpie-icon-btn"
            aria-label="搜索校园功能"
            :title="'搜索校园功能 (' + commandShortcutLabel + ')'"
            @click="palette.openPalette()"
          >
            <MagpieIcon name="search" :size="16" />
          </button>
          <button
            type="button"
            data-testid="toggle-hud-theme"
            class="magpie-icon-btn"
            :aria-label="themeToggleLabel"
            :title="themeToggleLabel"
            @click="hudTheme.toggleTheme()"
          >
            <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6"
              stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <template v-if="hudTheme.theme.value === 'dark'">
                <circle cx="10" cy="10" r="3.45" />
                <path d="M10 1.8v1.7M10 16.5v1.7M1.8 10h1.7M16.5 10h1.7M4.2 4.2l1.2 1.2M14.6 14.6l1.2 1.2M4.2 15.8l1.2-1.2M14.6 5.4l1.2-1.2" />
              </template>
              <path v-else d="M17.2 12.1A7.45 7.45 0 0 1 7.9 2.8a7.45 7.45 0 1 0 9.3 9.3Z" />
            </svg>
          </button>
          <button
            type="button"
            data-testid="open-tongji-auth"
            :class="auth.isAuthenticated.value ? 'magpie-icon-btn' : 'window-login'"
            :aria-label="accountLabel"
            :title="accountLabel"
            @click="auth.loginOrManage()"
          >
            <svg v-if="auth.isAuthenticated.value" width="17" height="17" viewBox="0 0 20 20" fill="none"
              stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
              <circle cx="10" cy="10" r="8" />
              <circle cx="10" cy="8" r="2.65" />
              <path d="M4.55 15.7a6.25 6.25 0 0 1 10.9 0" />
            </svg>
            <template v-else>登录同济</template>
          </button>
        </div>
      </header>

      <!-- In-browser Floating Screen-Edge HUD Preview Layer -->
      <div
        v-if="hudTheme.floatingHudVisible.value && !hudTheme.isDesktopApp.value"
        data-testid="floating-hud-preview-layer"
        :data-edge-side="hudTheme.hudSurfaceMode.value"
        :class="['pointer-events-none fixed z-50 flex', previewEdgeDockClass]"
      >
        <div class="pointer-events-auto">
          <HudNotchIsland
            :mode="hudTheme.hudSurfaceMode.value"
            :theme="hudTheme.theme.value"
            @open-route="handlePreviewOpenRoute"
            @open-auth="auth.loginOrManage()"
            @open-quick-ask="handlePreviewQuickAsk"
            @change-mode="handlePreviewModeChange"
          />
        </div>
      </div>

      <main
        :key="route.path"
        data-vt-name="page"
        class="magpie-page flex-1"
        :class="isFullBleedHudRoute
          ? 'flex min-h-0 flex-col overflow-hidden'
          : 'w-full bg-[var(--hud-bg)] text-[var(--hud-ink)]'"
      >
        <RouterView v-if="isFullBleedHudRoute" />
        <div v-else class="mx-auto w-full max-w-[1160px] px-5 py-5">
          <RouterView />
        </div>
      </main>
    </div>

    <TongjiAuthModal />
    <CommandPalette />
    <QuickAskDrawer />
  </div>
</template>

<style scoped>
[data-window-drag-side] { container-type: inline-size; }
[data-vt-name="brand"] { display: inline-flex; align-items: center; gap: 5px; min-width: 0; }
[data-vt-name="brand"] img { flex: none; }
@container (width < 112px) {
  .brand-name { display: none; }
}
@container (width < 143px) {
  .brand-suffix { display: none; }
}

.magpie-side-hl {
  background-color: var(--hud-card);
  box-shadow: var(--hud-seg-active-shadow);
  will-change: transform;
}

.magpie-side-row, .magpie-side-row [data-nav-icon] {
  transition: color 220ms var(--hud-ease-island);
}

.magpie-page { animation: page-enter 240ms var(--hud-ease-island); }
/* The previous page has already unmounted when the first frame is painted. */
@keyframes page-enter {
  from { opacity: .6; transform: var(--page-lift, none); }
}
@media (prefers-reduced-motion: no-preference) {
  .magpie-shell[data-nav-layout=top] .magpie-page { --page-lift: translateY(5px); }
}

.window-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 44px;
  padding: 2px 14px 0;
  -webkit-app-region: drag;
}

.window-bar.top-nav {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
}

.window-brand, .window-actions, .magpie-seg {
  display: flex;
  align-items: center;
}

.window-brand { gap: 5px; min-width: 0; }
.window-brand.mac-traffic-lights { padding-left: 64px; }
.window-actions { gap: 2px; justify-self: end; }
.window-bar [data-no-drag] { -webkit-app-region: no-drag; }
.window-bar :is(a, button):focus-visible, .magpie-icon-btn:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.magpie-icon-btn, .window-login {
  display: inline-flex;
  flex: none;
  justify-content: center;
  align-items: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  color: var(--hud-ink-2);
  cursor: pointer;
  transition: color 150ms ease, background-color 150ms ease, transform 130ms var(--hud-ease-island);
}
.magpie-icon-btn:hover, .window-actions .magpie-icon-btn[aria-pressed=true] {
  color: var(--hud-ink);
  background: color-mix(in srgb, var(--hud-ink) 8%, transparent);
}
.magpie-icon-btn:active {
  background: color-mix(in srgb, var(--hud-ink) 14%, transparent);
  transform: scale(.9);
}
.window-login {
  width: auto;
  padding: 0 11px;
  margin-left: 4px;
  background: var(--accent);
  color: var(--accent-foreground);
  font-size: 12px;
  font-weight: 550;
  white-space: nowrap;
}
.window-login:hover { background: var(--accent-hover); }
.window-login:active { transform: scale(.96); }

.magpie-seg {
  position: relative;
  isolation: isolate;
  border-radius: 7px;
  padding: 2px;
  background: var(--hud-seg-bg);
}
.magpie-seg a {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 26px;
  min-width: 54px;
  padding: 0 13px;
  border-radius: 5px;
  color: var(--hud-control);
  font-size: 12.5px;
  white-space: nowrap;
  transition: color 180ms var(--hud-ease-island), transform 140ms var(--hud-ease-island);
}
.magpie-seg a:hover, .magpie-seg a[data-nav-active=true] { color: var(--hud-ink); }
.magpie-seg a:active { transform: scale(.96); }
.magpie-seg-thumb {
  position: absolute;
  left: 0;
  inset-block: 2px;
  border-radius: 5px;
  background: var(--hud-seg-active);
  box-shadow: var(--hud-seg-active-shadow);
  pointer-events: none;
}

.magpie-side-edge:hover::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 3px;
  width: 2px;
  background-color: var(--hud-blue);
  opacity: 0.45;
  border-radius: 1px;
}

@media (max-width: 680px) {
  .window-bar.top-nav { height: 72px; grid-template-columns: 1fr auto; }
  .magpie-seg { grid-row: 2; grid-column: 1 / -1; justify-self: center; }
}

@media (prefers-reduced-motion: reduce) {
  .magpie-icon-btn, .window-login, .magpie-seg a { transition: none; }
  .magpie-icon-btn:active, .window-login:active, .magpie-seg a:active { transform: none; }
}
</style>
