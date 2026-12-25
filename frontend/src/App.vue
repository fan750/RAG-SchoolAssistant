<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  BarChart3,
  CalendarDays,
  Compass,
  Layers,
  MessageSquare,
  Moon,
  Search,
  Settings,
  Sun,
} from "lucide-vue-next";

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

const previewSnapshot = ref<HudSnapshotData>(createFallbackHudSnapshot());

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
const isWorkbenchRoute = computed(() => route.path === "/workbench");
const isFullBleedHudRoute = computed(
  () => route.path === "/workbench" || route.path === "/stats",
);
const isSidebarMode = computed(() => magpieNav.isSidebarMode.value);

const activeNavItem = computed<PrimaryNavItem | null>(() => {
  const path = route.path;
  return (
    primaryNav.find((item) => path === item.to || path.startsWith(`${item.to}/`)) ??
    primaryNav[0] ??
    null
  );
});

const breadcrumbGroup = computed<string>(() => activeNavItem.value?.group ?? "学业");
const breadcrumbTitle = computed<string>(() => {
  if (route.path.startsWith("/organizer")) return "活动与讲座";
  if (route.path.startsWith("/admin")) return "知识库治理";
  return activeNavItem.value?.label ?? "今日与课表";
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
  () => [hudTheme.floatingHudVisible.value, auth.authVersion.value] as const,
  ([visible]) => {
    if (visible) {
      void refreshPreviewSnapshot();
    }
  },
  { immediate: true },
);

watch(
  () => route.path,
  async () => {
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
      'magpie-shell relative flex bg-[var(--hud-bg)] text-[var(--hud-ink)] transition-colors duration-200',
      isWorkbenchRoute ? 'h-screen overflow-hidden' : 'min-h-screen',
      magpieNav.isDraggingSidebar.value ? 'select-none cursor-col-resize' : '',
    ]"
  >
    <!-- MAGPIE LEFT SIDEBAR (when navLayout === 'side') -->
    <aside
      v-if="isSidebarMode"
      ref="sidebarElRef"
      data-testid="magpie-sidebar"
      data-vt-name="side"
      class="fixed inset-y-0 left-0 z-30 flex flex-col border-r border-[var(--hud-hairline)] bg-[var(--hud-sidebar)] select-none"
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
          <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">
            <rect
              x="2.5"
              y="3.5"
              width="4"
              height="9"
              rx="1"
              fill="currentColor"
              class="transition-opacity duration-200"
              :style="{ opacity: isSidebarMode ? '0.36' : '0' }"
            />
            <g fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round">
              <rect x="1.75" y="2.75" width="12.5" height="10.5" rx="2.25" />
              <path d="M6.75 2.75v10.5" />
            </g>
          </svg>
        </button>

        <RouterLink
          to="/workbench"
          data-vt-name="brand"
          data-no-drag
          style="-webkit-app-region: no-drag"
          class="inline-flex min-w-0 items-center gap-1.5 rounded-[6px] px-1 py-0.5 text-[13px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
        >
          <span
            class="flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-[5px] bg-[var(--hud-blue)] text-white"
            aria-hidden="true"
          >
            <Compass class="h-3 w-3" />
          </span>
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
          <!-- Spring-Gliding Active Highlight Shape (yetone/magpie .nav-top-hl) -->
          <i
            ref="sidebarHlRef"
            data-testid="magpie-side-hl"
            aria-hidden="true"
            :hidden="!sideHlVisible"
            class="magpie-side-hl pointer-events-none absolute inset-x-0 top-0 z-0 h-[30px] rounded-[7px]"
          />

          <template v-for="(item, idx) in primaryNav" :key="item.to">
            <span
              v-if="shouldShowGroupHeading(idx)"
              :class="[
                'block px-2 pb-1 text-[10.5px] font-medium tracking-[0.04em] text-[var(--hud-muted)] select-none',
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
                'magpie-side-row relative z-10 flex h-[30px] w-full items-center gap-[9px] rounded-[7px] px-2 text-[13px] transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
                isNavItemActive(item.to)
                  ? 'font-medium text-[var(--hud-ink)]'
                  : 'text-[var(--hud-ink-2)] hover:text-[var(--hud-ink)]',
              ]"
              @pointerdown="handleNavPointerDown"
            >
              <span
                data-nav-icon
                :class="[
                  'inline-flex h-[15px] w-[15px] shrink-0 items-center justify-center transition-colors duration-150',
                  isNavItemActive(item.to) ? 'text-[var(--hud-ink)]' : 'text-[var(--hud-dim)]',
                ]"
                aria-hidden="true"
              >
                <CalendarDays v-if="item.icon === 'workbench'" class="h-[15px] w-[15px]" />
                <MessageSquare v-else-if="item.icon === 'chat'" class="h-[15px] w-[15px]" />
                <Compass v-else-if="item.icon === 'portal'" class="h-[15px] w-[15px]" />
                <BarChart3 v-else-if="item.icon === 'stats'" class="h-[15px] w-[15px]" />
                <Settings v-else class="h-[15px] w-[15px]" />
              </span>
              <span data-nav-label class="min-w-0 truncate">{{ item.label }}</span>
            </RouterLink>
          </template>
        </nav>
      </div>

      <!-- Sidebar Foot: Quiet Live Tongji Status Row (modeled on magpie .side-gw) -->
      <div class="shrink-0 border-t border-[var(--hud-hairline)] px-2.5 py-2">
        <button
          type="button"
          data-testid="sidebar-tongji-status"
          data-nav-torch-row
          class="flex h-[28px] w-full items-center gap-2 rounded-[7px] px-2 text-left text-[11.5px] text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-pill)] hover:text-[var(--hud-ink)] cursor-pointer"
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
          <span data-nav-label class="min-w-0 flex-1 truncate hud-tabular">
            {{ auth.semesterWeekPill.value }}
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
        class="sticky top-0 z-40 h-[44px] shrink-0 border-b border-[var(--hud-hairline)] bg-[var(--hud-bg)]/92 backdrop-blur-md select-none"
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
                <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">
                  <rect
                    x="2.5"
                    y="3.5"
                    width="4"
                    height="9"
                    rx="1"
                    fill="currentColor"
                    class="transition-opacity duration-200"
                    :style="{ opacity: isSidebarMode ? '0.36' : '0' }"
                  />
                  <g fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round">
                    <rect x="1.75" y="2.75" width="12.5" height="10.5" rx="2.25" />
                    <path d="M6.75 2.75v10.5" />
                  </g>
                </svg>
              </button>

              <RouterLink
                to="/workbench"
                data-vt-name="brand"
                data-no-drag
                style="-webkit-app-region: no-drag"
                class="inline-flex shrink-0 items-center gap-1.5 rounded-[6px] px-1 py-0.5 text-[12.5px] font-semibold tracking-tight text-[var(--hud-ink)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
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

          <!-- CENTER (Topbar Mode only): Quiet Magpie Segmented Strip with Gliding Thumb -->
          <nav
            v-if="!isSidebarMode"
            ref="topbarNavRef"
            aria-label="主导航"
            data-testid="magpie-topbar-nav"
            data-no-drag
            class="magpie-seg relative inline-flex h-[28px] items-center p-[2px]"
            style="-webkit-app-region: no-drag"
          >
            <span
              data-testid="magpie-top-thumb"
              aria-hidden="true"
              class="magpie-seg-thumb pointer-events-none absolute top-[2px] bottom-[2px] left-0 z-0 rounded-[6px]"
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
                'relative z-10 inline-flex h-[24px] items-center rounded-[6px] px-3 text-[12.5px] whitespace-nowrap transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
                isNavItemActive(item.to)
                  ? 'font-medium text-[var(--hud-ink)]'
                  : 'text-[var(--hud-ctl-fg)] hover:text-[var(--hud-ink)]',
              ]"
            >
              {{ item.label }}
            </RouterLink>
          </nav>

          <!-- RIGHT: Quiet 26px Magpie Toolbar Actions + Tongji IAM Capsule -->
          <div
            data-vt-name="actions"
            class="flex shrink-0 items-center justify-end gap-1"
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
                'inline-flex h-[26px] items-center gap-1 rounded-[7px] px-2 text-[11.5px] font-medium transition-all duration-150 active:scale-[0.97] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
                hudTheme.floatingHudVisible.value
                  ? 'bg-[var(--hud-ok-tint)] text-[var(--hud-ok)] shadow-[inset_0_0_0_1px_var(--hud-ok-ring)]'
                  : 'text-[var(--hud-dim)] hover:bg-[var(--hud-pill)] hover:text-[var(--hud-ink)]',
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
              class="inline-flex h-[26px] items-center gap-1 rounded-[7px] bg-[var(--hud-pill)] px-2 text-[11px] font-medium text-[var(--hud-dim)] shadow-[inset_0_0_0_0.5px_var(--hud-border)] transition-all duration-150 hover:bg-[var(--hud-pill-hover)] hover:text-[var(--hud-ink)] active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)] cursor-pointer"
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
              class="inline-flex h-[26px] w-[26px] items-center justify-center rounded-[7px] text-[var(--hud-dim)] transition-all duration-150 hover:bg-[var(--hud-pill)] hover:text-[var(--hud-ink)] active:scale-[0.96] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]"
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
                'inline-flex h-[26px] items-center gap-1.5 rounded-[7px] px-2 text-[11.5px] font-medium transition-all duration-150 active:scale-[0.97] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
                auth.isAuthenticated.value
                  ? 'bg-[var(--hud-ok-tint)] text-[var(--hud-ok)] shadow-[inset_0_0_0_1px_var(--hud-ok-ring)]'
                  : 'bg-[var(--hud-pill)] text-[var(--hud-ink)] shadow-[inset_0_0_0_0.5px_var(--hud-border)] hover:bg-[var(--hud-pill-hover)]',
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

      <!-- Unified Quiet Content Surface -->
      <main
        v-if="isFullBleedHudRoute"
        data-vt-name="page"
        :class="[
          'magpie-view-enter flex-1 min-h-0 flex flex-col',
          isWorkbenchRoute ? 'overflow-hidden' : '',
        ]"
      >
        <RouterView />
      </main>
      <main
        v-else
        data-vt-name="page"
        class="magpie-view-enter flex-1 w-full bg-[var(--hud-bg)] text-[var(--hud-ink)]"
      >
        <div class="mx-auto w-full max-w-[1160px] px-5 py-5">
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
