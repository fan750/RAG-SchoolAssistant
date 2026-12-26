<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";

import "../style.css";

import {
  type EdgeDockSide,
  type StudentDormBalance,
  fetchDormLocations,
  fetchStudentBoard,
  useStudentPrefs,
} from "../api/studentBoard";
import {
  type GlowEffect,
  type GlowStyle,
} from "../components/hud/glow/glow-motion";
import HBadge, { type BadgeColor } from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import { useAuthStore } from "../composables/useAuthStore";
import {
  type HudTheme,
  postNativeHudMessage,
  useHudTheme,
} from "../composables/useHudTheme";
import { vSlidingPill } from "../composables/useSlidingIndicator";
import { ROLE_LABELS } from "../types/domain";

const auth = useAuthStore();
const hudTheme = useHudTheme();
const studentPrefs = useStudentPrefs();

const controller = new AbortController();

// Section 1 feedback
const authNotice = ref<string | null>(null);

// Section 2 dorm binding & live balance state
const dormCampus = ref<string>(studentPrefs.prefs.value.dormCampus);
const dormBuilding = ref<string>(studentPrefs.prefs.value.dormBuilding);
const dormFloor = ref<string>(studentPrefs.prefs.value.dormFloor);
const dormRoom = ref<string>(studentPrefs.prefs.value.dormRoom);

const availableCampuses = ref<readonly string[]>([]);
const availableBuildings = ref<readonly string[]>([]);
const availableFloors = ref<readonly string[]>([]);
const availableRooms = ref<readonly string[]>([]);
const dormLocationsNotice = ref<string | null>(null);
const loadingDormLevel = ref<"campus" | "building" | "floor" | "room" | null>(null);
const manualDormInput = ref(false);

function mergeSelectedOption(list: readonly string[], current: string): readonly string[] {
  const trimmed = current.trim();
  if (trimmed.length === 0 || list.includes(trimmed)) {
    return list;
  }
  return [trimmed, ...list];
}

const campusOptions = computed<readonly string[]>(() =>
  mergeSelectedOption(availableCampuses.value, dormCampus.value),
);
const buildingOptions = computed<readonly string[]>(() =>
  mergeSelectedOption(availableBuildings.value, dormBuilding.value),
);
const floorOptions = computed<readonly string[]>(() =>
  mergeSelectedOption(availableFloors.value, dormFloor.value),
);
const roomOptions = computed<readonly string[]>(() =>
  mergeSelectedOption(availableRooms.value, dormRoom.value),
);

const queryingDorm = ref(false);
const dormBalance = ref<StudentDormBalance | null>(null);
const dormQueryMessage = ref<string | null>(null);
const dormQueryError = ref<string | null>(null);

const hasBoundDorm = computed<boolean>(
  () =>
    studentPrefs.prefs.value.dormCampus.length > 0 ||
    studentPrefs.prefs.value.dormBuilding.length > 0 ||
    studentPrefs.prefs.value.dormFloor.length > 0 ||
    studentPrefs.prefs.value.dormRoom.length > 0,
);

const activeEdgeSide = computed<EdgeDockSide>(() => studentPrefs.prefs.value.edgeSide);
const activeGlowEnabled = computed<boolean>(() => studentPrefs.prefs.value.glowEnabled);
const activeGlowStyle = computed<GlowStyle>(() => studentPrefs.prefs.value.glowStyle);
const activeGlowEffect = computed<GlowEffect>(() => studentPrefs.prefs.value.glowEffect);

const GLOW_STYLE_OPTIONS: readonly { readonly value: GlowStyle; readonly label: string }[] = [
  { value: "blur", label: "柔和光晕" },
  { value: "dots", label: "点阵" },
  { value: "blocks", label: "方块" },
  { value: "braille", label: "盲文" },
  { value: "ascii", label: "ASCII" },
  { value: "binary", label: "二进制" },
];

const GLOW_EFFECT_OPTIONS: readonly { readonly value: GlowEffect; readonly label: string }[] = [
  { value: "breathe", label: "呼吸" },
  { value: "flow", label: "流光" },
  { value: "scan", label: "扫描" },
  { value: "ripple", label: "涟漪" },
  { value: "shimmer", label: "微光" },
  { value: "boot", label: "脉冲" },
];

const isInteractiveLoginActive = computed<boolean>(
  () =>
    auth.loginPhase.value === "launching_browser" ||
    auth.loginPhase.value === "waiting_user_login",
);

const isStage1Complete = computed<boolean>(
  () => auth.loginPhase.value === "waiting_user_login",
);

const hasBuiltInCliEngine = computed<boolean>(
  () => auth.cliBundled.value || auth.cliInstalled.value,
);

watch(
  () => auth.loginPhase.value,
  (phase) => {
    if (phase === "authenticated") {
      authNotice.value = "同济统一身份认证已连接并完成同步。";
    } else if (phase === "idle" || phase === "cancelled" || phase === "failed") {
      authNotice.value = null;
    }
  },
);

interface ServiceRowItem {
  readonly key: "jw" | "canvas" | "card" | "space";
  readonly label: string;
  readonly state: string;
}

const connectedServices = computed<readonly ServiceRowItem[]>(() => {
  const sites = auth.authStatus.value?.sites;
  return [
    { key: "jw", label: "1系统", state: sites?.jw ?? "unknown" },
    { key: "canvas", label: "Canvas", state: sites?.canvas ?? "unknown" },
    { key: "card", label: "一卡通", state: sites?.card ?? "unknown" },
    { key: "space", label: "图书馆", state: sites?.space ?? "unknown" },
  ];
});

interface MoreLinkItem {
  readonly to: string;
  readonly title: string;
  readonly subtitle: string;
  readonly icon: "portal" | "stats" | "organizer" | "admin";
}

const moreLinks: readonly MoreLinkItem[] = [
  {
    to: "/portal",
    title: "校园百宝箱",
    subtitle: "",
    icon: "portal",
  },
  {
    to: "/stats",
    title: "统计",
    subtitle: "",
    icon: "stats",
  },
  {
    to: "/organizer",
    title: "活动与讲座",
    subtitle: "",
    icon: "organizer",
  },
  {
    to: "/admin",
    title: "知识库与评测治理",
    subtitle: "",
    icon: "admin",
  },
];

function badgeColorForSiteState(state: string): BadgeColor {
  if (state === "authenticated" || state === "ok") return "success";
  if (state === "login_required" || state === "not_logged_in" || state === "expired") {
    return "warning";
  }
  if (state === "unavailable" || state === "error") return "danger";
  return "default";
}

const hasCoreSiteAuthenticated = computed<boolean>(() => {
  const sites = auth.authStatus.value?.sites;
  return (
    auth.isAuthenticated.value ||
    sites?.jw === "authenticated" ||
    sites?.canvas === "authenticated"
  );
});

function labelForSiteState(state: string, key?: "jw" | "canvas" | "card" | "space"): string {
  switch (state) {
    case "authenticated":
    case "ok":
      return "已连接";
    case "login_required":
    case "not_logged_in":
      return "未登录";
    case "expired":
      return "已过期";
    case "unavailable":
      return "不可用";
    default:
      return key === "space" && hasCoreSiteAuthenticated.value ? "按需连接" : "待检测";
  }
}

async function handleOneClickAuth(): Promise<void> {
  authNotice.value = null;
  await auth.startInteractiveSignIn("all");
}

async function handleCancelOneClickAuth(): Promise<void> {
  authNotice.value = null;
  await auth.cancelInteractiveSignIn();
}

async function handleResyncAuth(): Promise<void> {
  authNotice.value = "正在重新同步各校园站点连接态...";
  const ok = await auth.refreshStatus(true);
  authNotice.value = ok ? "已完成最新状态探测。" : null;
}

async function handleSignOut(): Promise<void> {
  authNotice.value = null;
  await auth.signOut();
  authNotice.value = "已退出当前应用会话。";
}

let dormLoadSeq = 0;

async function loadDormLocations(
  campus?: string,
  building?: string,
  floor?: string,
): Promise<boolean> {
  const trimmedCampus = campus?.trim() || undefined;
  const trimmedBuilding = building?.trim() || undefined;
  const trimmedFloor = floor?.trim() || undefined;
  const level: "campus" | "building" | "floor" | "room" =
    trimmedCampus !== undefined && trimmedBuilding !== undefined && trimmedFloor !== undefined
      ? "room"
      : trimmedCampus !== undefined && trimmedBuilding !== undefined
        ? "floor"
        : trimmedCampus !== undefined
          ? "building"
          : "campus";

  const seq = ++dormLoadSeq;
  loadingDormLevel.value = level;
  try {
    const params: {
      readonly campus?: string;
      readonly building?: string;
      readonly floor?: string;
    } =
      trimmedCampus !== undefined && trimmedBuilding !== undefined && trimmedFloor !== undefined
        ? { campus: trimmedCampus, building: trimmedBuilding, floor: trimmedFloor }
        : trimmedCampus !== undefined && trimmedBuilding !== undefined
          ? { campus: trimmedCampus, building: trimmedBuilding }
          : trimmedCampus !== undefined
            ? { campus: trimmedCampus }
            : {};
    const res = await fetchDormLocations(params, { signal: controller.signal });
    if (!res.ok || seq !== dormLoadSeq) {
      return false;
    }
    if (level === "campus" && res.value.campuses.length > 0) {
      availableCampuses.value = res.value.campuses;
    } else if (availableCampuses.value.length === 0 && res.value.campuses.length > 0) {
      availableCampuses.value = res.value.campuses;
    }
    if (level === "building") {
      availableBuildings.value = res.value.buildings;
    } else if (level === "floor") {
      availableFloors.value = res.value.floors;
    } else if (level === "room") {
      availableRooms.value = res.value.rooms;
    }
    dormLocationsNotice.value = res.value.notice;
    return res.value.status === "ok";
  } finally {
    if (seq === dormLoadSeq) {
      loadingDormLevel.value = null;
    }
  }
}

async function hydrateDormDropdowns(): Promise<void> {
  const campusOk = await loadDormLocations();
  if (!campusOk) {
    return;
  }
  const c = dormCampus.value.trim();
  const b = dormBuilding.value.trim();
  const f = dormFloor.value.trim();
  if (c.length > 0) {
    const buildingOk = await loadDormLocations(c);
    if (buildingOk && b.length > 0) {
      const floorOk = await loadDormLocations(c, b);
      if (floorOk && f.length > 0) {
        await loadDormLocations(c, b, f);
      }
    }
  }
}

function handleCampusChange(): void {
  dormBuilding.value = "";
  dormFloor.value = "";
  dormRoom.value = "";
  availableBuildings.value = [];
  availableFloors.value = [];
  availableRooms.value = [];
  if (dormCampus.value.trim().length > 0) {
    void loadDormLocations(dormCampus.value);
  }
}

function handleBuildingChange(): void {
  dormFloor.value = "";
  dormRoom.value = "";
  availableFloors.value = [];
  availableRooms.value = [];
  if (dormCampus.value.trim().length > 0 && dormBuilding.value.trim().length > 0) {
    void loadDormLocations(dormCampus.value, dormBuilding.value);
  }
}

function handleFloorChange(): void {
  dormRoom.value = "";
  availableRooms.value = [];
  if (
    dormCampus.value.trim().length > 0 &&
    dormBuilding.value.trim().length > 0 &&
    dormFloor.value.trim().length > 0
  ) {
    void loadDormLocations(dormCampus.value, dormBuilding.value, dormFloor.value);
  }
}

function waitAbortableMs(ms: number, signal: AbortSignal): Promise<boolean> {
  if (signal.aborted) {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve(true);
    }, ms);
    const onAbort = (): void => {
      clearTimeout(timer);
      resolve(false);
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

async function handleSaveAndQueryDorm(): Promise<void> {
  const campus = dormCampus.value.trim();
  const building = dormBuilding.value.trim();
  const floor = dormFloor.value.trim();
  const room = dormRoom.value.trim();

  studentPrefs.setDormBinding(campus, building, floor, room);
  queryingDorm.value = true;
  dormQueryError.value = null;
  dormQueryMessage.value = null;

  try {
    const queryParams = {
      dormCampus: campus,
      dormBuilding: building,
      dormFloor: floor,
      dormRoom: room,
      demo: studentPrefs.prefs.value.demoMode,
    } as const;

    let res = await fetchStudentBoard(queryParams, { signal: controller.signal });
    if (!res.ok) {
      dormQueryError.value = res.reason;
      return;
    }
    dormBalance.value = res.value.dormBalance;

    // Non-blocking SWR backend returns status="syncing" while querying HQC in background.
    for (
      let attempt = 0;
      attempt < 10 && dormBalance.value?.status === "syncing" && !controller.signal.aborted;
      attempt += 1
    ) {
      dormQueryMessage.value = "正在后台查询校内宿舍水电余额（需同济校园网或校内 VPN）...";
      const keepGoing = await waitAbortableMs(1500, controller.signal);
      if (!keepGoing) {
        return;
      }
      res = await fetchStudentBoard(queryParams, { signal: controller.signal });
      if (!res.ok) {
        break;
      }
      dormBalance.value = res.value.dormBalance;
    }

    if (dormBalance.value?.status === "ok" || dormBalance.value?.status === "partial") {
      dormQueryMessage.value = "寝室房间绑定已保存，并已刷新最新水电余额。";
    } else if (dormBalance.value?.status === "syncing") {
      dormQueryMessage.value = "寝室房间绑定已保存，水电查询仍在后台同步中。";
    } else {
      dormQueryMessage.value = "寝室房间绑定已保存。";
    }
  } finally {
    queryingDorm.value = false;
  }
}

function handleClearDormBinding(): void {
  dormCampus.value = "";
  dormBuilding.value = "";
  dormFloor.value = "";
  dormRoom.value = "";
  availableBuildings.value = [];
  availableFloors.value = [];
  availableRooms.value = [];
  dormBalance.value = null;
  dormQueryMessage.value = "已清除寝室绑定信息。";
  dormQueryError.value = null;
  studentPrefs.clearDormBinding();
}

function handleToggleFloatingWidget(): void {
  if (!postNativeHudMessage({ action: "toggleHud" })) {
    hudTheme.toggleFloatingHud();
  }
}

function handleSelectEdgeSide(side: EdgeDockSide): void {
  studentPrefs.setEdgeSide(side);
  hudTheme.setHudSurfaceMode(side);
  postNativeHudMessage({ action: "setMode", mode: side });
}

function handleSelectTheme(next: HudTheme): void {
  hudTheme.setTheme(next);
}

function handleToggleDemoMode(): void {
  studentPrefs.setDemoMode(!studentPrefs.prefs.value.demoMode);
}

function handleToggleGlowEnabled(): void {
  studentPrefs.setGlowEnabled(!studentPrefs.prefs.value.glowEnabled);
}

function handleSelectGlowStyle(style: GlowStyle): void {
  studentPrefs.setGlowStyle(style);
}

function handleSelectGlowEffect(effect: GlowEffect): void {
  studentPrefs.setGlowEffect(effect);
}

onMounted(async () => {
  hudTheme.setHudSurfaceMode(studentPrefs.prefs.value.edgeSide);
  await hydrateDormDropdowns();
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <div
    data-testid="settings-view"
    class="mx-auto w-full max-w-[820px] space-y-6 pb-8 text-[var(--hud-ink)]"
  >
    <h1 class="text-[20px] font-semibold tracking-tight text-[var(--hud-ink)]">设置</h1>

    <!-- Section 1: 同济统一身份认证 -->
    <section aria-labelledby="settings-auth-heading" class="space-y-2">
      <h2
        id="settings-auth-heading"
        class="flex items-center gap-1.5 px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        <MagpieIcon name="shield-check" :size="13" class="text-accent" />
        <span>同济统一身份认证</span>
      </h2>

      <div class="hud-settings-card">
        <div class="hud-settings-row flex-wrap">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-[13.5px] font-semibold text-foreground">
                {{
                  auth.currentUser.value
                    ? auth.currentUser.value.displayName
                    : "未登录"
                }}
              </span>
              <HBadge
                :color="auth.isAuthenticated.value ? 'success' : 'warning'"
                size="sm"
                dot
              >
                {{ auth.isAuthenticated.value ? "已认证" : "待认证" }}
              </HBadge>
              <template v-if="auth.currentUser.value">
                <HBadge
                  v-for="role in auth.currentUser.value.roles"
                  :key="role"
                  color="primary"
                  size="sm"
                >
                  {{ ROLE_LABELS[role] }}
                </HBadge>
              </template>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <HButton
              data-testid="settings-oneclick-login-btn"
              class="shrink-0 whitespace-nowrap"
              variant="solid"
              color="primary"
              size="sm"
              :loading="isInteractiveLoginActive || auth.actionLoading.value"
              @click="handleOneClickAuth"
            >
              一键统一身份认证
            </HButton>
            <HButton
              data-testid="settings-probe-btn"
              class="shrink-0 whitespace-nowrap"
              variant="bordered"
              color="default"
              size="sm"
              :loading="auth.loadingStatus.value"
              @click="handleResyncAuth"
            >
              <MagpieIcon name="sync" :size="12" />
              重新同步
            </HButton>
            <HButton
              v-if="auth.isAuthenticated.value"
              data-testid="settings-logout-btn"
              class="shrink-0 whitespace-nowrap"
              variant="flat"
              color="danger"
              size="sm"
              :loading="auth.actionLoading.value"
              @click="handleSignOut"
            >
              退出登录
            </HButton>
          </div>
        </div>

        <div
          v-if="isInteractiveLoginActive && !auth.authModalOpen.value"
          class="px-3.5 py-3"
        >
          <div
            data-testid="tongji-login-progress-card"
            :data-login-phase="auth.loginPhase.value"
            class="hud-glow-card-upcoming rounded-2xl bg-accent-soft p-3.5 space-y-2.5"
          >
            <div class="flex items-center justify-between gap-2.5">
              <div class="flex min-w-0 items-center gap-2">
                <MagpieIcon name="spin" :size="13" class="animate-spin text-accent" />
                <p class="truncate text-[12px] font-medium text-foreground">
                  {{ auth.loginProgressMessage.value || "正在等待官方统一身份认证完成..." }}
                </p>
              </div>

              <button
                type="button"
                data-testid="tongji-login-cancel-btn"
                class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] shrink-0 whitespace-nowrap cursor-pointer"
                @click="handleCancelOneClickAuth"
              >
                <span>取消等待</span>
              </button>
            </div>

            <ol class="space-y-1.5 text-[12px]">
              <li
                data-testid="tongji-login-stage-1"
                :data-stage-state="isStage1Complete ? 'done' : 'active'"
                class="flex items-center gap-2"
              >
                <MagpieIcon
                  v-if="isStage1Complete"
                  name="check"
                  :size="13"
                  class="text-success"
                />
                <span
                  v-else
                  class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                  aria-hidden="true"
                >
                  <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-accent/45" />
                  <span class="relative h-2 w-2 rounded-full bg-accent" />
                </span>
                <span
                  :class="
                    isStage1Complete
                      ? 'font-medium text-success-soft-foreground'
                      : 'font-medium text-foreground'
                  "
                >
                  内置引擎唤起官方认证窗口
                </span>
              </li>

              <li
                data-testid="tongji-login-stage-2"
                :data-stage-state="isStage1Complete ? 'active' : 'pending'"
                class="flex items-center gap-2"
              >
                <span
                  v-if="isStage1Complete"
                  class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                  aria-hidden="true"
                >
                  <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-accent/45" />
                  <span class="relative h-2 w-2 rounded-full bg-accent" />
                </span>
                <span
                  v-else
                  class="flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                  aria-hidden="true"
                >
                  <span class="h-1.5 w-1.5 rounded-full bg-muted/60" />
                </span>
                <span
                  :class="
                    isStage1Complete
                      ? 'font-semibold text-foreground'
                      : 'text-muted'
                  "
                >
                  在弹出的 iam.tongji.edu.cn 窗口登录一次
                </span>
              </li>

              <li
                data-testid="tongji-login-stage-3"
                data-stage-state="pending"
                class="flex items-center gap-2 text-muted"
              >
                <span
                  class="flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                  aria-hidden="true"
                >
                  <span class="h-1.5 w-1.5 rounded-full bg-muted/60" />
                </span>
                <span>自动同步课表、Canvas 与一卡通</span>
              </li>
            </ol>
          </div>
        </div>

        <div class="hud-settings-row flex-wrap">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-[12.5px] text-muted">已接入校内服务</span>
            <span
              v-if="hasBuiltInCliEngine"
              data-testid="settings-cli-builtin-badge"
              class="chip chip--success chip--soft chip--sm !px-2.5 !py-0.5 gap-1.5"
            >
              <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-success" aria-hidden="true" />
              <span>内置 tongji-cli 引擎 · 开箱即用</span>
            </span>
            <span
              v-else
              data-testid="settings-cli-builtin-badge"
              class="chip chip--default chip--soft chip--sm !px-2.5 !py-0.5 gap-1.5"
            >
              <MagpieIcon name="cmd" :size="11" />
              <span>离线演示引擎就绪</span>
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <div
              v-for="svc in connectedServices"
              :key="svc.key"
              :data-testid="`settings-service-${svc.key}`"
              class="inline-flex items-center gap-1.5 rounded-full bg-surface-secondary px-3 py-1 text-[12px]"
            >
              <span class="font-medium text-foreground">{{ svc.label }}</span>
              <HBadge :color="badgeColorForSiteState(svc.state)" size="sm" dot>
                {{ labelForSiteState(svc.state, svc.key) }}
              </HBadge>
            </div>
          </div>
        </div>

        <div
          v-if="auth.authError.value || (authNotice && !isInteractiveLoginActive)"
          class="hud-settings-row"
        >
          <p
            v-if="auth.authError.value"
            role="alert"
            class="text-[12px] text-[var(--hud-crit-text)]"
          >
            {{ auth.authError.value }}
          </p>
          <p v-else class="text-[12px] text-[var(--hud-blue-text)]">
            {{ authNotice }}
          </p>
        </div>
      </div>
    </section>

    <!-- Section 2: 宿舍水电房间绑定 -->
    <section aria-labelledby="settings-dorm-heading" class="space-y-2">
      <div class="flex items-center justify-between px-1">
        <h2
          id="settings-dorm-heading"
          class="flex items-center gap-1.5 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
        >
          <MagpieIcon name="bolt" :size="13" class="text-[var(--hud-cyan-text)]" />
          <span>宿舍水电</span>
        </h2>

        <div class="flex items-center gap-2">
          <button
            type="button"
            data-testid="dorm-manual-toggle-btn"
            class="text-[11px] font-medium text-muted hover:text-foreground transition-colors cursor-pointer"
            @click="manualDormInput = !manualDormInput"
          >
            {{ manualDormInput ? "切换下拉选择" : "手动输入" }}
          </button>

          <button
            type="button"
            data-testid="dorm-reload-locations-btn"
            aria-label="刷新宿舍目录"
            title="刷新宿舍目录"
            :disabled="loadingDormLevel !== null"
            class="inline-flex h-6 w-6 items-center justify-center rounded-full text-muted hover:bg-default hover:text-foreground disabled:opacity-50 cursor-pointer"
            @click="hydrateDormDropdowns()"
          >
            <MagpieIcon name="sync" :size="12" :class="loadingDormLevel !== null ? 'animate-spin' : ''" />
          </button>
        </div>
      </div>

      <div class="hud-settings-card">
        <form class="p-4 space-y-3.5" @submit.prevent="handleSaveAndQueryDorm">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <!-- 校区 -->
            <div class="space-y-1">
              <label for="dorm-campus" class="block text-[11.5px] font-medium text-muted">
                校区
              </label>
              <div v-if="!manualDormInput" class="relative">
                <select
                  id="dorm-campus"
                  v-model="dormCampus"
                  data-testid="dorm-campus-select"
                  class="w-full appearance-none rounded-xl bg-surface-secondary pl-3 pr-8 py-2 text-[13px] text-foreground disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/45 cursor-pointer"
                  :disabled="loadingDormLevel === 'campus' && campusOptions.length === 0"
                  @change="handleCampusChange"
                >
                  <option value="">
                    {{ loadingDormLevel === "campus" ? "加载校区..." : "选择校区" }}
                  </option>
                  <option v-for="item in campusOptions" :key="item" :value="item">
                    {{ item }}
                  </option>
                </select>
                <MagpieIcon
                  :name="loadingDormLevel === 'campus' ? 'spin' : 'chev-down'"
                  :size="13"
                  :class="[
                    'pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-muted',
                    loadingDormLevel === 'campus' ? 'animate-spin' : '',
                  ]"
                />
              </div>
              <input
                v-else
                id="dorm-campus"
                v-model="dormCampus"
                data-testid="dorm-campus-input"
                type="text"
                maxlength="48"
                placeholder="例如：嘉定校区"
                class="w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
            </div>

            <!-- 楼栋 -->
            <div class="space-y-1">
              <label for="dorm-building" class="block text-[11.5px] font-medium text-muted">
                楼栋
              </label>
              <div v-if="!manualDormInput" class="relative">
                <select
                  id="dorm-building"
                  v-model="dormBuilding"
                  data-testid="dorm-building-select"
                  class="w-full appearance-none rounded-xl bg-surface-secondary pl-3 pr-8 py-2 text-[13px] text-foreground disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/45 cursor-pointer"
                  :disabled="
                    dormCampus.trim().length === 0 ||
                    (loadingDormLevel !== 'building' && buildingOptions.length === 0)
                  "
                  @change="handleBuildingChange"
                >
                  <option value="">
                    {{
                      dormCampus.trim().length === 0
                        ? "请先选校区"
                        : loadingDormLevel === "building"
                          ? "加载楼栋..."
                          : buildingOptions.length === 0
                            ? "暂无楼栋目录"
                            : "选择楼栋"
                    }}
                  </option>
                  <option v-for="item in buildingOptions" :key="item" :value="item">
                    {{ item }}
                  </option>
                </select>
                <MagpieIcon
                  :name="loadingDormLevel === 'building' ? 'spin' : 'chev-down'"
                  :size="13"
                  :class="[
                    'pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-muted',
                    loadingDormLevel === 'building' ? 'animate-spin' : '',
                  ]"
                />
              </div>
              <input
                v-else
                id="dorm-building"
                v-model="dormBuilding"
                data-testid="dorm-building-input"
                type="text"
                maxlength="48"
                placeholder="例如：友园8号楼"
                class="w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
            </div>

            <!-- 楼层 -->
            <div class="space-y-1">
              <label for="dorm-floor" class="block text-[11.5px] font-medium text-muted">
                楼层
              </label>
              <div v-if="!manualDormInput" class="relative">
                <select
                  id="dorm-floor"
                  v-model="dormFloor"
                  data-testid="dorm-floor-select"
                  class="w-full appearance-none rounded-xl bg-surface-secondary pl-3 pr-8 py-2 text-[13px] text-foreground disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/45 cursor-pointer"
                  :disabled="
                    dormBuilding.trim().length === 0 ||
                    (loadingDormLevel !== 'floor' && floorOptions.length === 0)
                  "
                  @change="handleFloorChange"
                >
                  <option value="">
                    {{
                      dormBuilding.trim().length === 0
                        ? "请先选楼栋"
                        : loadingDormLevel === "floor"
                          ? "加载楼层..."
                          : floorOptions.length === 0
                            ? "暂无楼层目录"
                            : "选择楼层"
                    }}
                  </option>
                  <option v-for="item in floorOptions" :key="item" :value="item">
                    {{ item }}
                  </option>
                </select>
                <MagpieIcon
                  :name="loadingDormLevel === 'floor' ? 'spin' : 'chev-down'"
                  :size="13"
                  :class="[
                    'pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-muted',
                    loadingDormLevel === 'floor' ? 'animate-spin' : '',
                  ]"
                />
              </div>
              <input
                v-else
                id="dorm-floor"
                v-model="dormFloor"
                data-testid="dorm-floor-input"
                type="text"
                maxlength="48"
                placeholder="例如：4层"
                class="w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
            </div>

            <!-- 房号 -->
            <div class="space-y-1">
              <label for="dorm-room" class="block text-[11.5px] font-medium text-muted">
                房号
              </label>
              <div v-if="!manualDormInput" class="relative">
                <select
                  id="dorm-room"
                  v-model="dormRoom"
                  data-testid="dorm-room-select"
                  class="w-full appearance-none rounded-xl bg-surface-secondary pl-3 pr-8 py-2 text-[13px] text-foreground disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:ring-2 focus:ring-accent/45 cursor-pointer"
                  :disabled="
                    dormFloor.trim().length === 0 ||
                    (loadingDormLevel !== 'room' && roomOptions.length === 0)
                  "
                >
                  <option value="">
                    {{
                      dormFloor.trim().length === 0
                        ? "请先选楼层"
                        : loadingDormLevel === "room"
                          ? "加载房号..."
                          : roomOptions.length === 0
                            ? "暂无房号目录"
                            : "选择房号"
                    }}
                  </option>
                  <option v-for="item in roomOptions" :key="item" :value="item">
                    {{ item }}
                  </option>
                </select>
                <MagpieIcon
                  :name="loadingDormLevel === 'room' ? 'spin' : 'chev-down'"
                  :size="13"
                  :class="[
                    'pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-muted',
                    loadingDormLevel === 'room' ? 'animate-spin' : '',
                  ]"
                />
              </div>
              <input
                v-else
                id="dorm-room"
                v-model="dormRoom"
                data-testid="dorm-room-input"
                type="text"
                maxlength="48"
                placeholder="例如：422"
                class="w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
            </div>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div v-if="dormLocationsNotice" class="flex flex-wrap items-center gap-2 text-[11.5px] text-muted">
              <span>{{ dormLocationsNotice }}</span>
              <button
                v-if="!manualDormInput && availableBuildings.length === 0"
                type="button"
                class="font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                @click="manualDormInput = true"
              >
                改用手动输入
              </button>
            </div>
            <span v-else />
            <div class="ml-auto flex items-center gap-2">
              <HButton
                v-if="hasBoundDorm"
                data-testid="clear-dorm-binding-btn"
                variant="ghost"
                color="default"
                size="sm"
                @click="handleClearDormBinding"
              >
                <MagpieIcon name="trash" :size="12" />
                清除绑定
              </HButton>
              <HButton
                data-testid="save-and-query-dorm-btn"
                type="button"
                variant="solid"
                color="primary"
                size="sm"
                :loading="queryingDorm"
                @click="handleSaveAndQueryDorm"
              >
                保存并查询水电
              </HButton>
            </div>
          </div>
        </form>

        <!-- Live Electricity & Water Result Row -->
        <div
          v-if="dormBalance || dormQueryError || dormQueryMessage"
          data-testid="dorm-balance-result"
          class="hud-settings-row flex-wrap bg-[var(--hud-card-subtle)]"
        >
          <div v-if="dormQueryError" role="alert" class="text-[12px] text-[var(--hud-crit-text)]">
            {{ dormQueryError }}
          </div>
          <template v-else-if="dormBalance">
            <div class="space-y-0.5">
              <p class="text-[12.5px] font-medium text-[var(--hud-ink)]">
                {{ dormBalance.roomLabel }}
              </p>
              <p class="text-[11.5px] text-[var(--hud-dim)]">
                {{ dormBalance.notice ?? dormQueryMessage ?? "水电实时查询完成" }}
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-3 hud-tabular">
              <div
                class="inline-flex items-center gap-1.5 rounded-full bg-surface-secondary px-3.5 py-1.5"
              >
                <span class="text-[11.5px] text-muted">剩余电量</span>
                <span
                  data-testid="dorm-electricity-value"
                  class="text-[13px] font-semibold text-foreground"
                >
                  {{ dormBalance.electricityText }}
                </span>
              </div>
              <div
                class="inline-flex items-center gap-1.5 rounded-full bg-surface-secondary px-3.5 py-1.5"
              >
                <span class="text-[11.5px] text-muted">剩余水量</span>
                <span
                  data-testid="dorm-water-value"
                  class="text-[13px] font-semibold text-foreground"
                >
                  {{ dormBalance.waterText }}
                </span>
              </div>
            </div>
          </template>
          <p v-else-if="dormQueryMessage" class="text-[12px] text-[var(--hud-dim)]">
            {{ dormQueryMessage }}
          </p>
        </div>
      </div>
    </section>

    <!-- Section 3: 边栏悬浮小组件与外观 -->
    <section aria-labelledby="settings-edge-heading" class="space-y-2">
      <h2
        id="settings-edge-heading"
        class="flex items-center gap-1.5 px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        <MagpieIcon name="sliders" :size="13" class="text-[var(--hud-purple-text)]" />
        <span>悬浮小组件与外观</span>
      </h2>

      <div class="hud-settings-card">
        <!-- Row 1: Toggle floating edge widget -->
        <div class="hud-settings-row">
          <div class="flex items-center gap-2.5 text-[13px] font-medium text-[var(--hud-ink)]">
            <MagpieIcon name="pin" :size="14" class="text-muted" />
            <span>边栏悬浮小组件</span>
          </div>
          <HButton
            data-testid="settings-toggle-hud"
            variant="bordered"
            :color="hudTheme.floatingHudVisible.value ? 'success' : 'default'"
            size="sm"
            @click="handleToggleFloatingWidget"
          >
            {{ hudTheme.floatingHudVisible.value ? "隐藏浮窗" : "显示浮窗" }}
          </HButton>
        </div>

        <!-- Row 2: Dock Side Segmented Control -->
        <div class="hud-settings-row flex-wrap">
          <div class="flex items-center gap-2.5 text-[13px] font-medium text-[var(--hud-ink)]">
            <MagpieIcon name="sidebar-toggle" :size="14" class="text-muted" />
            <span>停靠边缘</span>
          </div>

          <div
            v-sliding-pill="activeEdgeSide"
            role="radiogroup"
            aria-label="边栏停靠方向"
            class="hud-seg-track"
          >
            <button
              type="button"
              role="radio"
              data-testid="edge-side-right"
              :aria-checked="activeEdgeSide === 'edge-right'"
              :class="[
                'hud-seg-pill',
                activeEdgeSide === 'edge-right' ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectEdgeSide('edge-right')"
            >
              <span>屏幕右侧</span>
            </button>
            <button
              type="button"
              role="radio"
              data-testid="edge-side-left"
              :aria-checked="activeEdgeSide === 'edge-left'"
              :class="[
                'hud-seg-pill',
                activeEdgeSide === 'edge-left' ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectEdgeSide('edge-left')"
            >
              <span>屏幕左侧</span>
            </button>
          </div>
        </div>

        <!-- Row 3: Appearance Segmented Toggle -->
        <div class="hud-settings-row flex-wrap">
          <div class="flex items-center gap-2.5 text-[13px] font-medium text-[var(--hud-ink)]">
            <MagpieIcon name="eye" :size="14" class="text-muted" />
            <span>外观主题</span>
          </div>

          <div
            v-sliding-pill="hudTheme.theme.value"
            role="radiogroup"
            aria-label="外观主题"
            class="hud-seg-track"
          >
            <button
              type="button"
              role="radio"
              data-testid="theme-dark-btn"
              :aria-checked="hudTheme.theme.value === 'dark'"
              :class="[
                'hud-seg-pill',
                hudTheme.theme.value === 'dark' ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectTheme('dark')"
            >
              <span>深色</span>
            </button>
            <button
              type="button"
              role="radio"
              data-testid="theme-light-btn"
              :aria-checked="hudTheme.theme.value === 'light'"
              :class="[
                'hud-seg-pill',
                hudTheme.theme.value === 'light' ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectTheme('light')"
            >
              <span>浅色</span>
            </button>
          </div>
        </div>

        <!-- Row 4: Rim Glow Switch, Style & Effect -->
        <div class="hud-settings-row flex-wrap">
          <div class="flex items-center gap-2.5 text-[13px] font-medium text-[var(--hud-ink)]">
            <MagpieIcon name="pulse" :size="14" class="text-muted" />
            <span>边缘光效</span>
          </div>
          <HButton
            data-testid="settings-toggle-glow"
            variant="bordered"
            :color="activeGlowEnabled ? 'success' : 'default'"
            size="sm"
            @click="handleToggleGlowEnabled"
          >
            {{ activeGlowEnabled ? "已开启" : "已关闭" }}
          </HButton>
        </div>

        <div v-if="activeGlowEnabled" class="hud-settings-row flex-wrap">
          <span class="pl-6 text-[13px] font-medium text-[var(--hud-ink)]">光效样式</span>
          <div
            v-sliding-pill="activeGlowStyle"
            role="radiogroup"
            aria-label="光效样式"
            class="hud-seg-track max-w-full overflow-x-auto hud-bare-scroll"
          >
            <button
              v-for="opt in GLOW_STYLE_OPTIONS"
              :key="opt.value"
              type="button"
              role="radio"
              :data-testid="`glow-style-${opt.value}`"
              :aria-checked="activeGlowStyle === opt.value"
              :class="[
                'hud-seg-pill',
                activeGlowStyle === opt.value ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectGlowStyle(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <div v-if="activeGlowEnabled" class="hud-settings-row flex-wrap">
          <span class="pl-6 text-[13px] font-medium text-[var(--hud-ink)]">光效动效</span>
          <div
            v-sliding-pill="activeGlowEffect"
            role="radiogroup"
            aria-label="光效动效"
            class="hud-seg-track max-w-full overflow-x-auto hud-bare-scroll"
          >
            <button
              v-for="opt in GLOW_EFFECT_OPTIONS"
              :key="opt.value"
              type="button"
              role="radio"
              :data-testid="`glow-effect-${opt.value}`"
              :aria-checked="activeGlowEffect === opt.value"
              :class="[
                'hud-seg-pill',
                activeGlowEffect === opt.value ? 'hud-seg-pill-active' : '',
              ]"
              @click="handleSelectGlowEffect(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
        </div>

        <!-- Row 5: Demo Data Preview Switch -->
        <div class="hud-settings-row">
          <div class="flex items-center gap-2.5 text-[13px] font-medium text-[var(--hud-ink)]">
            <MagpieIcon name="play" :size="14" class="text-muted" />
            <span>演示数据预览</span>
          </div>

          <button
            type="button"
            role="switch"
            data-testid="demo-mode-switch"
            aria-label="演示数据预览开关"
            :aria-checked="studentPrefs.prefs.value.demoMode"
            :class="[
              'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
              studentPrefs.prefs.value.demoMode
                ? 'bg-accent'
                : 'bg-default',
            ]"
            @click="handleToggleDemoMode"
          >
            <span
              :class="[
                'inline-block h-[18px] w-[18px] rounded-full bg-white transition-transform duration-150',
                studentPrefs.prefs.value.demoMode ? 'translate-x-[22px]' : 'translate-x-[3px]',
              ]"
            />
          </button>
        </div>
      </div>
    </section>

    <!-- Section 4: 更多功能与知识治理 -->
    <section aria-labelledby="settings-more-heading" class="space-y-2">
      <h2
        id="settings-more-heading"
        class="flex items-center gap-1.5 px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        <MagpieIcon name="cube" :size="13" />
        <span>更多</span>
      </h2>

      <div class="hud-settings-card">
        <RouterLink
          v-for="item in moreLinks"
          :key="item.to"
          :to="item.to"
          :data-testid="`settings-link-${item.icon}`"
          class="hud-settings-row hover:bg-[var(--hud-card-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--hud-blue)]"
        >
          <div class="flex items-center gap-3 min-w-0">
            <span
              :class="[
                'inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg',
                item.icon === 'portal'
                  ? 'bg-[var(--hud-teal-tint)] text-[var(--hud-teal-text)]'
                  : item.icon === 'stats'
                    ? 'bg-[var(--hud-amber-tint)] text-[var(--hud-amber-text)]'
                    : item.icon === 'organizer'
                      ? 'bg-[var(--hud-rose-tint)] text-[var(--hud-rose-text)]'
                      : 'bg-accent-soft text-accent',
              ]"
              aria-hidden="true"
            >
              <MagpieIcon v-if="item.icon === 'portal'" name="library" :size="13" />
              <MagpieIcon v-else-if="item.icon === 'stats'" name="usage" :size="13" />
              <MagpieIcon v-else-if="item.icon === 'organizer'" name="doc" :size="13" />
              <MagpieIcon v-else name="shield" :size="13" />
            </span>
            <p class="text-[13px] font-medium text-[var(--hud-ink)] truncate">
              {{ item.title }}
            </p>
          </div>
          <MagpieIcon name="chev-right" :size="13" class="text-muted" />
        </RouterLink>
      </div>
    </section>
  </div>
</template>
