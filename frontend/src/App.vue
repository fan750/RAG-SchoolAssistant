<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { fetchCampusOverview } from "./api/campus";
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
  normalizeHudSurfaceMode,
  postNativeHudMessage,
  useHudTheme,
} from "./composables/useHudTheme";
import {
  MAGPIE_SIDE_MAX,
  MAGPIE_SIDE_MIN,
  type SpringPlan,
  type SpringSample,
  attachSidebarTorch,
  planNavSpring,
  prefersReducedMotion,
  sampleNavSpringAt,
  useMagpieNav,
} from "./composables/useMagpieNav";

interface PrimaryNavItem {
  readonly to: string;
  readonly label: string;
  readonly group: string;
  readonly groupId: "study" | "campus" | "system";
  readonly vtName: string;
  readonly icon: "workbench" | "chat" | "portal" | "stats" | "settings";
}

const primaryNav: readonly PrimaryNavItem[] = [
  {
    to: "/workbench",
    label: "今日与课表",
    group: "学业",
    groupId: "study",
    vtName: "nav-workbench",
    icon: "workbench",
  },
  {
    to: "/chat",
    label: "AI 助手",
    group: "学业",
    groupId: "study",
    vtName: "nav-chat",
    icon: "chat",
  },
  {
    to: "/portal",
    label: "校园百宝箱",
    group: "校园",
    groupId: "campus",
    vtName: "nav-portal",
    icon: "portal",
  },
  {
    to: "/stats",
    label: "统计",
    group: "校园",
    groupId: "campus",
    vtName: "nav-stats",
    icon: "stats",
  },
  {
    to: "/settings",
    label: "设置",
    group: "系统",
    groupId: "system",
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

let teardownPaletteShortcut: (() => void) | null = null;
let teardownNavShortcut: (() => void) | null = null;
let teardownSidebarTorch: (() => void) | null = null;
let navResizeObserver: ResizeObserver | null = null;

const sidebarElRef = ref<HTMLElement | null>(null);
const sidebarNavRef = ref<HTMLElement | null>(null);
const sidebarHlRef = ref<HTMLElement | null>(null);
const topbarNavRef = ref<HTMLElement | null>(null);

// Gliding segmented thumb geometry in topbar mode
const topThumbLeft = ref<number>(0);
const topThumbWidth = ref<number>(0);
const topThumbVisible = ref<boolean>(false);
const topThumbReady = ref<boolean>(false);

// Spring-gliding highlight state in sidebar mode (yetone/magpie navglide.js physics)
const sideHlVisible = ref<boolean>(false);
let sideHlState: SpringSample = { y: 0, vy: 0, h: 30, vh: 0 };
let sideHlPlan: {
  readonly plan: SpringPlan;
  readonly startedAt: number;
  readonly animations: readonly Animation[];
} | null = null;
let sideHlHasPositioned = false;

const isChromelessHud = computed(() => route.meta["chromeless"] === true);
const isViewportLockedRoute = computed(
  () => route.path === "/workbench" || route.path === "/chat",
);
const isFullBleedHudRoute = computed(
  () => route.path === "/workbench" || route.path === "/chat" || route.path === "/stats",
);
const isSidebarMode = computed(() => magpieNav.isSidebarMode.value);

const ROUTE_ORDER: readonly string[] = [
  "/workbench",
  "/chat",
  "/portal",
  "/stats",
  "/settings",
  "/organizer",
  "/admin",
];
const routeTransitionName = ref<string>("hud-route-fade");

function resolveRouteRank(path: string): number {
  return ROUTE_ORDER.findIndex((prefix) => path === prefix || path.startsWith(`${prefix}/`));
}

const activeNavItem = computed<PrimaryNavItem | null>(() => {
  const path = route.path;
  return (
    primaryNav.find((item) => path === item.to || path.startsWith(`${item.to}/`)) ??
    primaryNav[0] ??
    null
  );
});

const breadcrumbGroup = computed<string>(() => {
  if (route.path.startsWith("/organizer")) return "校园";
  if (route.path.startsWith("/admin")) return "系统";
  return activeNavItem.value?.group ?? "学业";
});
const breadcrumbTitle = computed<string>(() => {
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
  isSidebarMode.value ? "收起边栏并切换顶栏导航 (⌃⌘S)" : "展开边栏导航 (⌃⌘S)",
);

const shellSidebarStyle = computed<Record<string, string>>(() => ({
  "--magpie-side-w": `${magpieNav.sidebarWidth.value}px`,
}));

function navIconColorClass(icon: PrimaryNavItem["icon"], active: boolean): string {
  if (!active) {
    switch (icon) {
      case "workbench":
        return "text-accent/75 group-hover:text-accent";
      case "chat":
        return "text-[var(--hud-purple-text)]/80 group-hover:text-[var(--hud-purple-text)]";
      case "portal":
        return "text-[var(--hud-teal-text)]/80 group-hover:text-[var(--hud-teal-text)]";
      case "stats":
        return "text-[var(--hud-amber-text)]/80 group-hover:text-[var(--hud-amber-text)]";
      case "settings":
        return "text-muted group-hover:text-foreground";
    }
  }
  switch (icon) {
    case "workbench":
      return "text-accent";
    case "chat":
      return "text-[var(--hud-purple-text)]";
    case "portal":
      return "text-[var(--hud-teal-text)]";
    case "stats":
      return "text-[var(--hud-amber-text)]";
    case "settings":
      return "text-foreground";
  }
}

function isNavItemActive(to: string): boolean {
  return route.path === to || route.path.startsWith(`${to}/`);
}

function shouldShowGroupHeading(index: number): boolean {
  const item = primaryNav[index];
  if (item === undefined) return false;
  if (index === 0) return true;
  const prev = primaryNav[index - 1];
  return prev === undefined || prev.groupId !== item.groupId;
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

function haltSidebarSpring(): void {
  if (sideHlPlan !== null) {
    for (const anim of sideHlPlan.animations) {
      try {
        anim.cancel();
      } catch {
        // Ignore already-finished animations cleanly.
      }
    }
    sideHlPlan = null;
  }
}

function positionSidebarHighlight(animate: boolean): void {
  const navEl = sidebarNavRef.value;
  const hlEl = sidebarHlRef.value;
  if (!isSidebarMode.value || navEl === null || hlEl === null) {
    haltSidebarSpring();
    sideHlVisible.value = false;
    return;
  }

  const activeEl = navEl.querySelector<HTMLElement>('a[data-nav-active="true"]');
  if (activeEl === null) {
    haltSidebarSpring();
    sideHlVisible.value = false;
    return;
  }

  const targetY = activeEl.offsetTop;
  const targetH = activeEl.offsetHeight || 30;
  sideHlVisible.value = true;

  const canAnimate =
    animate &&
    sideHlHasPositioned &&
    !prefersReducedMotion() &&
    typeof hlEl.animate === "function";

  if (!canAnimate) {
    haltSidebarSpring();
    sideHlState = { y: targetY, vy: 0, h: targetH, vh: 0 };
    hlEl.style.transform = `translateY(${targetY}px)`;
    hlEl.style.height = `${targetH}px`;
    sideHlHasPositioned = true;
    return;
  }

  const nowMs = performance.now();
  const currentSample =
    sideHlPlan !== null
      ? sampleNavSpringAt(sideHlPlan.plan, sideHlPlan.startedAt, nowMs)
      : sideHlState;

  haltSidebarSpring();
  const plan = planNavSpring(currentSample, targetY, targetH);
  sideHlState = { y: targetY, vy: 0, h: targetH, vh: 0 };
  hlEl.style.transform = `translateY(${targetY}px)`;
  hlEl.style.height = `${targetH}px`;

  const animations: Animation[] = [
    hlEl.animate(
      plan.samples.map((s) => ({ transform: `translateY(${s.y.toFixed(2)}px)` })),
      { duration: plan.durationMs, easing: "linear" },
    ),
  ];

  if (plan.samples.some((s) => Math.abs(s.h - targetH) > 0.25)) {
    animations.push(
      hlEl.animate(
        plan.samples.map((s) => ({ height: `${s.h.toFixed(2)}px` })),
        { duration: plan.durationMs, easing: "linear" },
      ),
    );
  }

  sideHlPlan = { plan, startedAt: nowMs, animations };
  sideHlHasPositioned = true;
}

function positionTopbarThumb(): void {
  const navEl = topbarNavRef.value;
  if (isSidebarMode.value || navEl === null) {
    topThumbVisible.value = false;
    return;
  }
  const activeEl = navEl.querySelector<HTMLElement>('a[data-nav-active="true"]');
  if (activeEl === null || activeEl.offsetWidth === 0) {
    topThumbVisible.value = false;
    return;
  }
  topThumbLeft.value = activeEl.offsetLeft;
  topThumbWidth.value = activeEl.offsetWidth;
  topThumbVisible.value = true;
  if (!topThumbReady.value) {
    requestAnimationFrame(() => {
      topThumbReady.value = true;
    });
  }
}

function syncNavIndicators(animate: boolean): void {
  if (isSidebarMode.value) {
    positionSidebarHighlight(animate);
  } else {
    positionTopbarThumb();
  }
}

function bindSidebarInteractions(): void {
  teardownSidebarTorch?.();
  teardownSidebarTorch = null;
  navResizeObserver?.disconnect();
  navResizeObserver = null;

  if (isSidebarMode.value && sidebarElRef.value !== null) {
    teardownSidebarTorch = attachSidebarTorch(sidebarElRef.value);
  }

  const observed = isSidebarMode.value ? sidebarNavRef.value : topbarNavRef.value;
  if (observed !== null && typeof ResizeObserver !== "undefined") {
    navResizeObserver = new ResizeObserver(() => {
      syncNavIndicators(false);
    });
    navResizeObserver.observe(observed);
  }
}

function handleNavPointerDown(event: PointerEvent): void {
  if (!isSidebarMode.value || event.button !== 0 || !(event.currentTarget instanceof HTMLElement)) {
    return;
  }
  const hlEl = sidebarHlRef.value;
  if (hlEl === null) return;
  const rowEl = event.currentTarget;
  if (rowEl.getAttribute("data-nav-active") === "true") return;
  // iOS/Magpie tactile feel: highlight begins gliding as the finger presses down.
  const targetY = rowEl.offsetTop;
  const targetH = rowEl.offsetHeight || 30;
  if (!prefersReducedMotion() && typeof hlEl.animate === "function" && sideHlHasPositioned) {
    const nowMs = performance.now();
    const currentSample =
      sideHlPlan !== null
        ? sampleNavSpringAt(sideHlPlan.plan, sideHlPlan.startedAt, nowMs)
        : sideHlState;
    haltSidebarSpring();
    const plan = planNavSpring(currentSample, targetY, targetH);
    sideHlState = { y: targetY, vy: 0, h: targetH, vh: 0 };
    hlEl.style.transform = `translateY(${targetY}px)`;
    hlEl.style.height = `${targetH}px`;
    const anim = hlEl.animate(
      plan.samples.map((s) => ({ transform: `translateY(${s.y.toFixed(2)}px)` })),
      { duration: plan.durationMs, easing: "linear" },
    );
    sideHlPlan = { plan, startedAt: nowMs, animations: [anim] };
  }
}

function handleNativeOpenAuth(): void {
  auth.openAuthModal();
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
  if (!postNativeHudMessage({ action: "toggleHud" })) {
    hudTheme.toggleFloatingHud();
  }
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

watch(
  () => route.path,
  async (nextPath, prevPath) => {
    const nextRank = resolveRouteRank(nextPath);
    const prevRank = typeof prevPath === "string" ? resolveRouteRank(prevPath) : -1;
    if (nextRank >= 0 && prevRank >= 0 && nextRank !== prevRank) {
      routeTransitionName.value = nextRank > prevRank ? "hud-route-fwd" : "hud-route-back";
    } else {
      routeTransitionName.value = "hud-route-fade";
    }
    await nextTick();
    syncNavIndicators(true);
  },
);

watch(isSidebarMode, async () => {
  sideHlHasPositioned = false;
  topThumbReady.value = false;
  await nextTick();
  bindSidebarInteractions();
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
  }

  await nextTick();
  bindSidebarInteractions();
  syncNavIndicators(false);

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
  haltSidebarSpring();
  teardownSidebarTorch?.();
  teardownSidebarTorch = null;
  navResizeObserver?.disconnect();
  navResizeObserver = null;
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
      isViewportLockedRoute ? 'h-screen overflow-hidden' : 'min-h-screen',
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
          'flex h-[44px] shrink-0 items-center gap-2 pr-3',
          hudTheme.isDesktopApp.value ? 'pl-[76px]' : 'pl-3',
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
          class="magpie-icon-btn inline-flex h-[26px] w-[26px] shrink-0 items-center justify-center rounded-[7px] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-pill)] hover:text-[var(--hud-ink)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
          @click="handleToggleNavLayout"
        >
          <MagpieIcon name="sidebar-toggle" :size="15" :filled="isSidebarMode" />
        </button>

        <RouterLink
          to="/workbench"
          data-vt-name="brand"
          data-no-drag
          style="-webkit-app-region: no-drag"
          class="inline-flex min-w-0 items-center rounded-[6px] px-1 py-0.5 text-[13px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
        >
          <span class="truncate">同济校园 HUD</span>
        </RouterLink>
      </div>

      <!-- Sidebar Scrollable Nav with Grouped Headings & SwiftUI Spring Highlight Pill -->
      <div class="hud-bare-scroll flex-1 min-h-0 overflow-y-auto px-2.5 pb-2.5 pt-1">
        <nav
          ref="sidebarNavRef"
          aria-label="主导航"
          data-no-drag
          class="relative flex flex-col gap-[1px]"
          style="-webkit-app-region: no-drag"
        >
          <!-- Spring-Gliding Active Highlight Shape (HeroUI surface pill) -->
          <i
            ref="sidebarHlRef"
            data-testid="magpie-side-hl"
            aria-hidden="true"
            :hidden="!sideHlVisible"
            class="magpie-side-hl pointer-events-none absolute inset-x-0 top-0 z-0 h-[32px] rounded-xl"
          />

          <template v-for="(item, idx) in primaryNav" :key="item.to">
            <span
              v-if="shouldShowGroupHeading(idx)"
              :class="[
                'block px-2.5 pb-1 text-[10.5px] font-medium tracking-[0.04em] text-muted select-none',
                idx === 0 ? 'pt-1' : 'pt-3.5',
              ]"
            >
              {{ item.group }}
            </span>

            <RouterLink
              :to="item.to"
              :data-vt-name="item.vtName"
              :data-nav-active="isNavItemActive(item.to) ? 'true' : 'false'"
              data-nav-torch-row
              :class="[
                'magpie-side-row group relative z-10 flex h-[32px] w-full items-center gap-[9px] rounded-xl px-2.5 text-[13px] transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                isNavItemActive(item.to)
                  ? 'font-medium text-foreground'
                  : 'text-[var(--hud-ink-2)] hover:text-foreground',
              ]"
              @pointerdown="handleNavPointerDown"
            >
              <span
                data-nav-icon
                :class="[
                  'inline-flex h-[16px] w-[16px] shrink-0 items-center justify-center transition-colors duration-150',
                  navIconColorClass(item.icon, isNavItemActive(item.to)),
                ]"
                aria-hidden="true"
              >
                <MagpieIcon v-if="item.icon === 'workbench'" name="grid" :size="15" />
                <MagpieIcon v-else-if="item.icon === 'chat'" name="sessions" :size="16" />
                <MagpieIcon v-else-if="item.icon === 'portal'" name="library" :size="16" />
                <MagpieIcon v-else-if="item.icon === 'stats'" name="usage" :size="16" />
                <MagpieIcon v-else name="settings" :size="15" />
              </span>
              <span data-nav-label class="min-w-0 truncate">{{ item.label }}</span>
            </RouterLink>
          </template>
        </nav>
      </div>

      <!-- Sidebar Foot: Quiet Live Tongji Status Row (modeled on magpie .side-gw) -->
      <div class="shrink-0 px-2.5 py-2">
        <button
          type="button"
          data-testid="sidebar-tongji-status"
          data-nav-torch-row
          class="flex h-[30px] w-full items-center gap-2 rounded-[8px] bg-[var(--hud-card)] px-2.5 text-left text-[11.5px] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] cursor-pointer"
          @click="auth.openAuthModal()"
        >
          <span
            :class="[
              'h-[7px] w-[7px] shrink-0 rounded-full',
              auth.isAuthenticated.value
                ? 'bg-[var(--hud-ok)] shadow-[0_0_0_3px_var(--hud-ok-tint)]'
                : 'bg-[var(--hud-blue)] shadow-[0_0_0_3px_var(--hud-blue-tint)]',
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
        tabindex="-1"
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
      <!-- Unified 44px macOS Native Draggable Window Titlebar -->
      <header
        data-window-drag
        class="sticky top-0 z-40 h-[44px] shrink-0 bg-[var(--hud-bg)]/94 backdrop-blur-md select-none"
        style="-webkit-app-region: drag"
        @mousedown="handleTitlebarMouseDown"
        @dblclick="handleTitlebarDoubleClick"
      >
        <div
          :class="[
            'flex h-full w-full items-center justify-between gap-2 pr-3',
            isSidebarMode
              ? 'pl-4'
              : hudTheme.isDesktopApp.value
                ? 'pl-[76px]'
                : 'pl-3',
          ]"
        >
          <!-- LEFT: Breadcrumb (Sidebar Mode) OR Toggle + Brand + Teaching Week (Topbar Mode) -->
          <div class="flex min-w-0 items-center gap-2">
            <template v-if="isSidebarMode">
              <div
                data-testid="magpie-breadcrumb"
                class="flex min-w-0 items-baseline gap-1.5 text-[13px] whitespace-nowrap overflow-hidden"
              >
                <span class="text-[var(--hud-dim)]">{{ breadcrumbGroup }}</span>
                <span class="text-[var(--hud-muted)]" aria-hidden="true">/</span>
                <b class="truncate font-semibold text-[var(--hud-ink)]">{{ breadcrumbTitle }}</b>
              </div>
            </template>

            <template v-else>
              <button
                type="button"
                data-testid="toggle-nav-layout"
                data-vt-name="side-toggle"
                data-no-drag
                :aria-label="sidebarToggleLabel"
                :title="sidebarToggleLabel"
                :aria-pressed="isSidebarMode"
                style="-webkit-app-region: no-drag"
                class="magpie-icon-btn inline-flex h-[26px] w-[26px] shrink-0 items-center justify-center rounded-[7px] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-pill)] hover:text-[var(--hud-ink)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
                @click="handleToggleNavLayout"
              >
                <MagpieIcon name="sidebar-toggle" :size="15" :filled="isSidebarMode" />
              </button>

              <RouterLink
                to="/workbench"
                data-vt-name="brand"
                data-no-drag
                style="-webkit-app-region: no-drag"
                class="inline-flex shrink-0 items-center rounded-[6px] px-1 py-0.5 text-[12.5px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
              >
                <span>同济校园 HUD</span>
              </RouterLink>

              <span
                class="hidden xl:inline-flex min-w-0 items-center gap-1.5 truncate text-[11px] font-medium text-[var(--hud-dim)] hud-tabular"
                :title="auth.semesterWeekPill.value"
              >
                <span
                  class="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--hud-ok)]"
                  aria-hidden="true"
                />
                <span class="truncate">{{ auth.semesterWeekPill.value }}</span>
              </span>
            </template>
          </div>

          <!-- CENTER (Topbar Mode only): HeroUI Pill Segmented Strip with Gliding Thumb -->
          <nav
            v-if="!isSidebarMode"
            ref="topbarNavRef"
            aria-label="主导航"
            data-testid="magpie-topbar-nav"
            data-no-drag
            class="magpie-seg relative inline-flex h-[32px] items-center rounded-full bg-fill p-[3px]"
            style="-webkit-app-region: no-drag"
          >
            <span
              data-testid="magpie-top-thumb"
              aria-hidden="true"
              class="magpie-seg-thumb pointer-events-none absolute top-[3px] bottom-[3px] left-0 z-0 rounded-full"
              :class="topThumbReady ? 'magpie-seg-thumb-animated' : ''"
              :style="{
                opacity: topThumbVisible ? '1' : '0',
                width: `${topThumbWidth}px`,
                transform: `translateX(${topThumbLeft}px)`,
              }"
            />
            <RouterLink
              v-for="item in primaryNav"
              :key="item.to"
              :to="item.to"
              :data-vt-name="item.vtName"
              :data-nav-active="isNavItemActive(item.to) ? 'true' : 'false'"
              :class="[
                'relative z-10 inline-flex h-[26px] items-center rounded-full px-3.5 text-[12.5px] whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                isNavItemActive(item.to)
                  ? 'font-medium text-segment-foreground'
                  : 'text-muted hover:text-foreground',
              ]"
            >
              {{ item.label }}
            </RouterLink>
          </nav>

          <!-- RIGHT: HeroUI Native Pill Toolbar Actions + Tongji IAM Capsule -->
          <div
            data-vt-name="actions"
            class="flex shrink-0 items-center justify-end gap-1.5"
            style="-webkit-app-region: no-drag"
          >
            <button
              type="button"
              data-testid="toggle-floating-hud"
              :aria-pressed="hudTheme.floatingHudVisible.value"
              aria-label="切换边栏浮窗"
              title="边栏浮窗"
              style="-webkit-app-region: no-drag"
              :class="[
                'button button--sm !h-7 !rounded-full !px-2.5 !text-[11.5px] gap-1.5',
                hudTheme.floatingHudVisible.value
                  ? 'bg-success-soft text-success-soft-foreground hover:bg-success-soft-hover'
                  : 'button--tertiary text-muted hover:text-foreground',
              ]"
              @click="handleToggleFloatingHud()"
            >
              <MagpieIcon name="pin" :size="13" />
              <span class="hidden xl:inline">边栏浮窗</span>
            </button>

            <button
              type="button"
              data-testid="open-command-palette"
              aria-label="打开全局校园搜索与快捷提问面板"
              title="全局速查与提问 (⌘K)"
              style="-webkit-app-region: no-drag"
              class="button button--tertiary button--sm !h-7 !rounded-full !px-2.5 !text-[11px] gap-1.5 text-muted hover:text-foreground"
              @click="palette.openPalette()"
            >
              <MagpieIcon name="search" :size="13" />
              <kbd class="font-mono text-[10px]">⌘K</kbd>
            </button>

            <button
              type="button"
              data-testid="toggle-hud-theme"
              :aria-label="hudTheme.theme.value === 'dark' ? '切换浅色外观' : '切换深色外观'"
              :title="hudTheme.theme.value === 'dark' ? '切换浅色外观' : '切换深色外观'"
              style="-webkit-app-region: no-drag"
              class="button button--tertiary button--sm !h-7 !rounded-full !px-2.5 !text-[11.5px] text-muted hover:text-foreground"
              @click="hudTheme.toggleTheme()"
            >
              <span>{{ hudTheme.theme.value === "dark" ? "浅色" : "深色" }}</span>
            </button>

            <button
              type="button"
              data-testid="open-tongji-auth"
              style="-webkit-app-region: no-drag"
              :class="[
                'button button--sm !h-7 !rounded-full !px-3 !text-[11.5px] gap-1.5',
                auth.isAuthenticated.value
                  ? 'bg-success-soft text-success-soft-foreground hover:bg-success-soft-hover'
                  : 'button--tertiary text-foreground',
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
            :mode="hudTheme.hudSurfaceMode.value"
            :theme="hudTheme.theme.value"
            @open-route="handlePreviewOpenRoute"
            @open-auth="auth.openAuthModal()"
            @open-quick-ask="handlePreviewQuickAsk"
            @change-mode="handlePreviewModeChange"
          />
        </div>
      </div>

      <!-- Unified Quiet Content Surface with Directional Route Continuity -->
      <main
        v-if="isFullBleedHudRoute"
        data-vt-name="page"
        :class="[
          'flex-1 min-h-0 flex flex-col',
          isViewportLockedRoute ? 'overflow-hidden' : '',
        ]"
      >
        <RouterView v-slot="{ Component, route: currentRoute }">
          <Transition :name="routeTransitionName" mode="out-in">
            <component :is="Component" :key="currentRoute.path" />
          </Transition>
        </RouterView>
      </main>
      <main
        v-else
        data-vt-name="page"
        class="flex-1 w-full bg-[var(--hud-bg)] text-[var(--hud-ink)]"
      >
        <div class="mx-auto w-full max-w-[1160px] px-5 py-5">
          <RouterView v-slot="{ Component, route: currentRoute }">
            <Transition :name="routeTransitionName" mode="out-in">
              <component :is="Component" :key="currentRoute.path" />
            </Transition>
          </RouterView>
        </div>
      </main>
    </div>

    <TongjiAuthModal />
    <CommandPalette />
    <QuickAskDrawer />
  </div>
</template>

<style scoped>
.magpie-side-hl {
  background-color: var(--hud-card);
  box-shadow: var(--hud-seg-active-shadow);
  will-change: transform, height;
}

.magpie-side-row:active:not([data-nav-active="true"]) {
  background-color: color-mix(in srgb, var(--hud-ink) 8%, transparent);
}

.magpie-seg-thumb {
  background-color: var(--hud-seg-active);
  box-shadow: var(--hud-seg-active-shadow);
  will-change: transform, width;
}

.magpie-seg-thumb-animated {
  transition:
    transform 240ms cubic-bezier(0.23, 1, 0.32, 1),
    width 240ms cubic-bezier(0.23, 1, 0.32, 1),
    opacity 140ms ease;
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

@media (prefers-reduced-motion: reduce) {
  .magpie-seg-thumb-animated {
    transition: none;
  }
}
</style>
