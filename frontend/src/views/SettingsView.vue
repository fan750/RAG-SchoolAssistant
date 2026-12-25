<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  BarChart3,
  BookOpen,
  CalendarDays,
  CheckCircle2,
  ChevronRight,
  Circle,
  Droplets,
  KeyRound,
  Loader2,
  LogOut,
  Moon,
  PanelLeft,
  PanelRight,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Sun,
  Terminal,
  Trash2,
  X,
  Zap,
} from "lucide-vue-next";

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
import { useAuthStore } from "../composables/useAuthStore";
import {
  type HudTheme,
  postNativeHudMessage,
  useHudTheme,
} from "../composables/useHudTheme";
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
const dormLocationsNotice = ref<string | null>(null);
const loadingLocations = ref(false);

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
    title: "校园百宝箱：图书馆、班车、教室",
    subtitle: "实时馆藏、校车时刻表、空教室与校园生活服务",
    icon: "portal",
  },
  {
    to: "/stats",
    title: "学业与使用统计",
    subtitle: "学期教学周热力图、活跃分布与检索评测指标",
    icon: "stats",
  },
  {
    to: "/organizer",
    title: "活动与讲座",
    subtitle: "发布与管理校内学术讲座、竞赛及社团活动",
    icon: "organizer",
  },
  {
    to: "/admin",
    title: "知识库与评测治理",
    subtitle: "校内公告审核、索引更新与 RAG 质量巡检",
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

function labelForSiteState(state: string): string {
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
      return "待检测";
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

async function loadDormLocations(campus?: string, building?: string): Promise<void> {
  loadingLocations.value = true;
  try {
    const trimmedCampus = campus?.trim() || undefined;
    const trimmedBuilding = building?.trim() || undefined;
    const params: { readonly campus?: string; readonly building?: string } =
      trimmedCampus !== undefined && trimmedBuilding !== undefined
        ? { campus: trimmedCampus, building: trimmedBuilding }
        : trimmedCampus !== undefined
          ? { campus: trimmedCampus }
          : {};
    const res = await fetchDormLocations(params, { signal: controller.signal });
    if (!res.ok) {
      return;
    }
    if (res.value.campuses.length > 0) {
      availableCampuses.value = res.value.campuses;
    }
    if (trimmedCampus !== undefined) {
      availableBuildings.value = res.value.buildings;
    }
    if (trimmedCampus !== undefined && trimmedBuilding !== undefined) {
      availableFloors.value = res.value.floors;
    }
    dormLocationsNotice.value = res.value.notice;
  } finally {
    loadingLocations.value = false;
  }
}

function handleSelectCampus(campus: string): void {
  const changed = dormCampus.value.trim() !== campus;
  dormCampus.value = campus;
  if (changed) {
    dormBuilding.value = "";
    dormFloor.value = "";
    availableBuildings.value = [];
    availableFloors.value = [];
  }
  void loadDormLocations(campus);
}

function handleSelectBuilding(building: string): void {
  const changed = dormBuilding.value.trim() !== building;
  dormBuilding.value = building;
  if (changed) {
    dormFloor.value = "";
    availableFloors.value = [];
  }
  void loadDormLocations(dormCampus.value, building);
}

function handleSelectFloor(floor: string): void {
  dormFloor.value = floor;
}

function handleCampusBlur(): void {
  if (dormCampus.value.trim().length > 0) {
    void loadDormLocations(dormCampus.value);
  }
}

function handleBuildingBlur(): void {
  if (dormCampus.value.trim().length > 0 && dormBuilding.value.trim().length > 0) {
    void loadDormLocations(dormCampus.value, dormBuilding.value);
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
  await loadDormLocations(dormCampus.value || undefined, dormBuilding.value || undefined);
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
    <!-- Header -->
    <div class="space-y-1">
      <h1 class="text-[20px] font-semibold tracking-tight text-[var(--hud-ink)]">设置</h1>
      <p class="text-[12.5px] text-[var(--hud-dim)]">
        管理同济统一身份认证、宿舍水电房间绑定、边栏悬浮小组件停靠与演示模式。
      </p>
    </div>

    <!-- Section 1: 同济统一身份认证 -->
    <section aria-labelledby="settings-auth-heading" class="space-y-2">
      <h2
        id="settings-auth-heading"
        class="px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        同济统一身份认证
      </h2>

      <div class="hud-settings-card">
        <div class="hud-settings-row flex-wrap">
          <div class="flex items-center gap-3 min-w-0">
            <div
              :class="[
                'flex h-9 w-9 shrink-0 items-center justify-center rounded-[9px]',
                auth.isAuthenticated.value
                  ? 'bg-[var(--hud-ok-tint)] text-[var(--hud-ok)]'
                  : 'bg-[var(--hud-blue-tint)] text-[var(--hud-blue)]',
              ]"
            >
              <CheckCircle2 v-if="auth.isAuthenticated.value" class="h-4.5 w-4.5" />
              <ShieldCheck v-else class="h-4.5 w-4.5" />
            </div>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="text-[13.5px] font-semibold text-[var(--hud-ink)]">
                  {{
                    auth.currentUser.value
                      ? auth.currentUser.value.displayName
                      : "未登录同济统一身份认证"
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
              <p class="mt-0.5 text-[11.5px] text-[var(--hud-dim)]">
                登录官方 iam.tongji.edu.cn 一次即可自动同步课表、Canvas 待办、一卡通与图书馆。
              </p>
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
              <KeyRound class="h-3.5 w-3.5" />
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
              <RefreshCw class="h-3.5 w-3.5" />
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
              <LogOut class="h-3.5 w-3.5" />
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
            class="hud-glow-card-upcoming rounded-[10px] border border-[#0a84ff]/38 bg-[#0a84ff]/[0.07] p-3 space-y-2.5"
          >
            <div class="flex items-center justify-between gap-2.5">
              <div class="flex min-w-0 items-center gap-2">
                <Loader2 class="h-3.5 w-3.5 shrink-0 animate-spin text-[#0a84ff]" aria-hidden="true" />
                <p class="truncate text-[12px] font-medium text-[var(--hud-ink)]">
                  {{ auth.loginProgressMessage.value || "正在等待官方统一身份认证完成..." }}
                </p>
              </div>

              <button
                type="button"
                data-testid="tongji-login-cancel-btn"
                class="shrink-0 whitespace-nowrap inline-flex items-center gap-1 rounded-[6px] border border-[var(--hud-border-strong)] bg-[var(--hud-card)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--hud-ink)] transition-colors hover:bg-[var(--hud-card-hover)] cursor-pointer"
                @click="handleCancelOneClickAuth"
              >
                <X class="h-3 w-3" aria-hidden="true" />
                <span>取消等待</span>
              </button>
            </div>

            <ol class="space-y-1.5 text-[12px]">
              <li
                data-testid="tongji-login-stage-1"
                :data-stage-state="isStage1Complete ? 'done' : 'active'"
                class="flex items-center gap-2"
              >
                <CheckCircle2
                  v-if="isStage1Complete"
                  class="h-3.5 w-3.5 shrink-0 text-[#3ddc84]"
                  aria-hidden="true"
                />
                <span
                  v-else
                  class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
                  aria-hidden="true"
                >
                  <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-[#0a84ff]/45" />
                  <span class="relative h-2 w-2 rounded-full bg-[#0a84ff]" />
                </span>
                <span
                  :class="
                    isStage1Complete
                      ? 'font-medium text-[#3ddc84]'
                      : 'font-medium text-[var(--hud-ink)]'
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
                  <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-[#0a84ff]/45" />
                  <span class="relative h-2 w-2 rounded-full bg-[#0a84ff]" />
                </span>
                <Circle
                  v-else
                  class="h-3.5 w-3.5 shrink-0 text-[var(--hud-muted)]"
                  aria-hidden="true"
                />
                <span
                  :class="
                    isStage1Complete
                      ? 'font-semibold text-[var(--hud-ink)]'
                      : 'text-[var(--hud-dim)]'
                  "
                >
                  在弹出的 iam.tongji.edu.cn 窗口登录一次
                </span>
              </li>

              <li
                data-testid="tongji-login-stage-3"
                data-stage-state="pending"
                class="flex items-center gap-2 text-[var(--hud-dim)]"
              >
                <Circle class="h-3.5 w-3.5 shrink-0 text-[var(--hud-muted)]" aria-hidden="true" />
                <span>自动同步课表、Canvas 与一卡通</span>
              </li>
            </ol>
          </div>
        </div>

        <div class="hud-settings-row flex-wrap">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-[12.5px] text-[var(--hud-dim)]">已接入校内服务</span>
            <span
              v-if="hasBuiltInCliEngine"
              data-testid="settings-cli-builtin-badge"
              class="inline-flex items-center gap-1.5 rounded-full border border-[#3ddc84]/30 bg-[#3ddc84]/12 px-2.5 py-0.5 text-[11px] font-medium text-[#3ddc84]"
            >
              <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-[#3ddc84]" aria-hidden="true" />
              <span>内置 tongji-cli 引擎 · 开箱即用</span>
            </span>
            <span
              v-else
              data-testid="settings-cli-builtin-badge"
              class="inline-flex items-center gap-1.5 rounded-full border border-[var(--hud-border)] bg-[var(--hud-card-subtle)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--hud-dim)]"
            >
              <Terminal class="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>离线演示引擎就绪</span>
            </span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <div
              v-for="svc in connectedServices"
              :key="svc.key"
              :data-testid="`settings-service-${svc.key}`"
              class="inline-flex items-center gap-1.5 rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-card-subtle)] px-2.5 py-1 text-[12px]"
            >
              <span class="font-medium text-[var(--hud-ink)]">{{ svc.label }}</span>
              <HBadge :color="badgeColorForSiteState(svc.state)" size="sm" dot>
                {{ labelForSiteState(svc.state) }}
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
          class="text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
        >
          宿舍水电房间绑定
        </h2>
        <span v-if="loadingLocations" class="text-[11px] text-[var(--hud-muted)]">
          正在加载同济宿舍目录...
        </span>
      </div>

      <div class="hud-settings-card">
        <form class="p-4 space-y-3.5" @submit.prevent="handleSaveAndQueryDorm">
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div class="space-y-1">
              <label for="dorm-campus" class="block text-[11.5px] font-medium text-[var(--hud-dim)]">
                校区
              </label>
              <input
                id="dorm-campus"
                v-model="dormCampus"
                data-testid="dorm-campus-input"
                type="text"
                list="dorm-campuses-list"
                maxlength="48"
                placeholder="例如：嘉定校区"
                class="w-full rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
                @blur="handleCampusBlur"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
              <datalist id="dorm-campuses-list">
                <option v-for="item in availableCampuses" :key="item" :value="item" />
              </datalist>
            </div>

            <div class="space-y-1">
              <label
                for="dorm-building"
                class="block text-[11.5px] font-medium text-[var(--hud-dim)]"
              >
                楼栋
              </label>
              <input
                id="dorm-building"
                v-model="dormBuilding"
                data-testid="dorm-building-input"
                type="text"
                list="dorm-buildings-list"
                maxlength="48"
                placeholder="例如：友园8号楼"
                class="w-full rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
                @blur="handleBuildingBlur"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
              <datalist id="dorm-buildings-list">
                <option v-for="item in availableBuildings" :key="item" :value="item" />
              </datalist>
            </div>

            <div class="space-y-1">
              <label for="dorm-floor" class="block text-[11.5px] font-medium text-[var(--hud-dim)]">
                楼层
              </label>
              <input
                id="dorm-floor"
                v-model="dormFloor"
                data-testid="dorm-floor-input"
                type="text"
                list="dorm-floors-list"
                maxlength="48"
                placeholder="例如：4层"
                class="w-full rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
              <datalist id="dorm-floors-list">
                <option v-for="item in availableFloors" :key="item" :value="item" />
              </datalist>
            </div>

            <div class="space-y-1">
              <label for="dorm-room" class="block text-[11.5px] font-medium text-[var(--hud-dim)]">
                房号
              </label>
              <input
                id="dorm-room"
                v-model="dormRoom"
                data-testid="dorm-room-input"
                type="text"
                maxlength="48"
                placeholder="例如：422"
                class="w-full rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 py-1.5 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
                @keydown.enter.prevent="handleSaveAndQueryDorm"
              />
            </div>
          </div>

          <!-- Quick Campus / Building / Floor Pickers -->
          <div
            v-if="availableCampuses.length > 0"
            class="flex flex-wrap items-center gap-1.5"
          >
            <span class="text-[11px] text-[var(--hud-muted)]">快捷选校区：</span>
            <button
              v-for="campus in availableCampuses"
              :key="campus"
              type="button"
              :data-testid="`dorm-campus-chip-${campus}`"
              :class="[
                'rounded-[6px] border px-2 py-0.5 text-[11.5px] transition-colors cursor-pointer',
                dormCampus.trim() === campus
                  ? 'border-[var(--hud-blue-ring)] bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)]'
                  : 'border-[var(--hud-border)] bg-[var(--hud-card-subtle)] text-[var(--hud-dim)] hover:text-[var(--hud-ink)]',
              ]"
              @click="handleSelectCampus(campus)"
            >
              {{ campus }}
            </button>
          </div>

          <div
            v-if="availableBuildings.length > 0"
            class="flex flex-wrap items-center gap-1.5"
          >
            <span class="text-[11px] text-[var(--hud-muted)]">可选楼栋：</span>
            <button
              v-for="building in availableBuildings.slice(0, 12)"
              :key="building"
              type="button"
              :class="[
                'rounded-[6px] border px-2 py-0.5 text-[11.5px] transition-colors cursor-pointer',
                dormBuilding.trim() === building
                  ? 'border-[var(--hud-blue-ring)] bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)]'
                  : 'border-[var(--hud-border)] bg-[var(--hud-card-subtle)] text-[var(--hud-dim)] hover:text-[var(--hud-ink)]',
              ]"
              @click="handleSelectBuilding(building)"
            >
              {{ building }}
            </button>
          </div>

          <div
            v-if="availableFloors.length > 0"
            class="flex flex-wrap items-center gap-1.5"
          >
            <span class="text-[11px] text-[var(--hud-muted)]">可选楼层：</span>
            <button
              v-for="floor in availableFloors.slice(0, 12)"
              :key="floor"
              type="button"
              :class="[
                'rounded-[6px] border px-2 py-0.5 text-[11.5px] transition-colors cursor-pointer',
                dormFloor.trim() === floor
                  ? 'border-[var(--hud-blue-ring)] bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)]'
                  : 'border-[var(--hud-border)] bg-[var(--hud-card-subtle)] text-[var(--hud-dim)] hover:text-[var(--hud-ink)]',
              ]"
              @click="handleSelectFloor(floor)"
            >
              {{ floor }}
            </button>
          </div>

          <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
            <p class="text-[11.5px] text-[var(--hud-muted)]">
              {{ dormLocationsNotice ?? "房间号仅保存在本机浏览器配置，用于实时查询寝室余电与余水。" }}
            </p>
            <div class="flex items-center gap-2">
              <HButton
                v-if="hasBoundDorm"
                data-testid="clear-dorm-binding-btn"
                variant="ghost"
                color="default"
                size="sm"
                @click="handleClearDormBinding"
              >
                <Trash2 class="h-3.5 w-3.5" />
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
                <Zap class="h-3.5 w-3.5" />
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
                class="inline-flex items-center gap-1.5 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-1.5"
              >
                <Zap class="h-3.5 w-3.5 text-[var(--hud-warn)]" aria-hidden="true" />
                <span class="text-[11.5px] text-[var(--hud-dim)]">剩余电量</span>
                <span
                  data-testid="dorm-electricity-value"
                  class="text-[13px] font-semibold text-[var(--hud-ink)]"
                >
                  {{ dormBalance.electricityText }}
                </span>
              </div>
              <div
                class="inline-flex items-center gap-1.5 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-1.5"
              >
                <Droplets class="h-3.5 w-3.5 text-[var(--hud-blue)]" aria-hidden="true" />
                <span class="text-[11.5px] text-[var(--hud-dim)]">剩余水量</span>
                <span
                  data-testid="dorm-water-value"
                  class="text-[13px] font-semibold text-[var(--hud-ink)]"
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
        class="px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        边栏悬浮小组件与外观
      </h2>

      <div class="hud-settings-card">
        <!-- Row 1: Toggle floating edge widget -->
        <div class="hud-settings-row">
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">边栏悬浮小组件</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              切换桌面原生边栏悬浮窗，或在浏览器中开启边栏悬浮预览。
            </p>
          </div>
          <HButton
            data-testid="settings-toggle-hud"
            variant="bordered"
            :color="hudTheme.floatingHudVisible.value ? 'success' : 'default'"
            size="sm"
            @click="handleToggleFloatingWidget"
          >
            {{ hudTheme.floatingHudVisible.value ? "隐藏悬浮预览" : "显示 / 切换边栏浮窗" }}
          </HButton>
        </div>

        <!-- Row 2: Dock Side Segmented Control (edge-right | edge-left only) -->
        <div class="hud-settings-row flex-wrap">
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">停靠屏幕边缘</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              边栏悬浮窗可贴靠屏幕右侧或左侧，支持上下拖动停靠位置。
            </p>
          </div>

          <div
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
              <PanelRight class="h-3.5 w-3.5" aria-hidden="true" />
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
              <PanelLeft class="h-3.5 w-3.5" aria-hidden="true" />
              <span>屏幕左侧</span>
            </button>
          </div>
        </div>

        <!-- Row 3: Appearance Segmented Toggle -->
        <div class="hud-settings-row flex-wrap">
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">外观主题</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              在深色与浅色界面之间切换，立即同步全部工作台视图。
            </p>
          </div>

          <div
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
              <Moon class="h-3.5 w-3.5" aria-hidden="true" />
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
              <Sun class="h-3.5 w-3.5" aria-hidden="true" />
              <span>浅色</span>
            </button>
          </div>
        </div>

        <!-- Row 4: AgentHUD Rim Glow Switch, Style & Effect -->
        <div class="hud-settings-row flex-wrap">
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">边缘环境光效</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              按 AgentHUD 源码算法向外渲染贴边 SDF 光晕，支持 6 种样式与 6 种动效。
            </p>
          </div>
          <HButton
            data-testid="settings-toggle-glow"
            variant="bordered"
            :color="activeGlowEnabled ? 'success' : 'default'"
            size="sm"
            @click="handleToggleGlowEnabled"
          >
            {{ activeGlowEnabled ? "已开启光效" : "已隐藏光效" }}
          </HButton>
        </div>

        <div v-if="activeGlowEnabled" class="hud-settings-row flex-wrap">
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">光效样式</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              默认使用柔和光晕，也可切换点阵、方块、盲文、ASCII 或二进制光场。
            </p>
          </div>
          <div role="radiogroup" aria-label="光效样式" class="hud-seg-track flex-wrap">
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
          <div class="space-y-0.5">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">光效动效</p>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              默认呼吸动效由原生 Core Animation 零帧耗驱动，其余动效支持 WebGPU 着色器渲染。
            </p>
          </div>
          <div role="radiogroup" aria-label="光效动效" class="hud-seg-track flex-wrap">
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
          <div class="space-y-0.5">
            <div class="flex items-center gap-1.5">
              <Sparkles class="h-3.5 w-3.5 text-[var(--hud-blue-text)]" aria-hidden="true" />
              <p class="text-[13px] font-medium text-[var(--hud-ink)]">演示数据预览开关</p>
            </div>
            <p class="text-[11.5px] text-[var(--hud-dim)]">
              未登录真实同济账号时，在看板与边栏浮窗中展示模拟课表、Canvas 待办、一卡通与宿舍水电卡片。
            </p>
          </div>

          <button
            type="button"
            role="switch"
            data-testid="demo-mode-switch"
            aria-label="演示数据预览开关"
            :aria-checked="studentPrefs.prefs.value.demoMode"
            :class="[
              'relative inline-flex h-[22px] w-[38px] shrink-0 items-center rounded-full border transition-colors duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]',
              studentPrefs.prefs.value.demoMode
                ? 'border-[var(--hud-blue)] bg-[var(--hud-blue)]'
                : 'border-[var(--hud-border-strong)] bg-[var(--hud-seg-bg)]',
            ]"
            @click="handleToggleDemoMode"
          >
            <span
              :class="[
                'inline-block h-[16px] w-[16px] rounded-full bg-white shadow-xs transition-transform duration-150',
                studentPrefs.prefs.value.demoMode ? 'translate-x-[18px]' : 'translate-x-[2px]',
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
        class="px-1 text-[11.5px] font-semibold tracking-wide text-[var(--hud-dim)]"
      >
        更多功能与知识治理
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
              class="flex h-7 w-7 shrink-0 items-center justify-center rounded-[7px] bg-[var(--hud-card-hover)] text-[var(--hud-blue-text)]"
              aria-hidden="true"
            >
              <BookOpen v-if="item.icon === 'portal'" class="h-3.5 w-3.5" />
              <BarChart3 v-else-if="item.icon === 'stats'" class="h-3.5 w-3.5" />
              <CalendarDays v-else-if="item.icon === 'organizer'" class="h-3.5 w-3.5" />
              <ShieldCheck v-else class="h-3.5 w-3.5" />
            </span>
            <div class="min-w-0">
              <p class="text-[13px] font-medium text-[var(--hud-ink)] truncate">
                {{ item.title }}
              </p>
              <p class="text-[11.5px] text-[var(--hud-dim)] truncate">
                {{ item.subtitle }}
              </p>
            </div>
          </div>
          <ChevronRight class="h-4 w-4 shrink-0 text-[var(--hud-muted)]" aria-hidden="true" />
        </RouterLink>
      </div>
    </section>
  </div>
</template>
