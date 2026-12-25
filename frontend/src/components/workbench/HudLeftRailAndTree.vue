<script lang="ts">
import type { SceneCode } from "../../types/domain";

export const HUD_VITAL_LEVELS = ["ok", "warning", "critical", "idle"] as const;
export type HudVitalLevel = (typeof HUD_VITAL_LEVELS)[number];

export function isHudVitalLevel(value: string): value is HudVitalLevel {
  return HUD_VITAL_LEVELS.some((level) => level === value);
}

export const HUD_ALERT_KINDS = [
  "pending_change",
  "deadline",
  "auth_required",
  "shuttle",
  "event_update",
] as const;
export type HudAlertKind = (typeof HUD_ALERT_KINDS)[number];

export function isHudAlertKind(value: string): value is HudAlertKind {
  return HUD_ALERT_KINDS.some((kind) => kind === value);
}

export const HUD_ALERT_SEVERITIES = ["warning", "critical", "info", "ok"] as const;
export type HudAlertSeverity = (typeof HUD_ALERT_SEVERITIES)[number];

export function isHudAlertSeverity(value: string): value is HudAlertSeverity {
  return HUD_ALERT_SEVERITIES.some((severity) => severity === value);
}

export const HUD_PULSE_CATEGORIES = [
  "schedule",
  "homework",
  "notice",
  "life",
  "community",
] as const;
export type HudPulseCategory = (typeof HUD_PULSE_CATEGORIES)[number];

export function isHudPulseCategory(value: string): value is HudPulseCategory {
  return HUD_PULSE_CATEGORIES.some((cat) => cat === value);
}

export interface HudVitalRingItem {
  readonly id: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly level: HudVitalLevel;
  readonly percent: number | null;
  readonly figure: string;
  readonly detail: string;
  readonly subdetail: string;
  readonly officialUrl: string;
}

export interface HudActiveAlertItem {
  readonly id: string;
  readonly kind: HudAlertKind;
  readonly severity: HudAlertSeverity;
  readonly badge: string;
  readonly title: string;
  readonly summary: string;
  readonly commandPreview: string;
  readonly primaryActionLabel: string;
  readonly primaryActionRoute: string;
  readonly secondaryActionLabel: string;
  readonly officialUrl: string;
  readonly createdAt: string;
}

export interface HudRecentSessionItem {
  readonly conversationId: string;
  readonly title: string;
  readonly sceneFilter: SceneCode | null;
  readonly turnCount: number;
  readonly lastResultType: string | null;
  readonly updatedAt: string;
}

export interface HudPulseItem {
  readonly id: string;
  readonly category: HudPulseCategory;
  readonly title: string;
  readonly subtitle: string;
  readonly statusBadge: string;
  readonly level: HudVitalLevel;
  readonly askPrompt: string;
  readonly officialUrl: string;
}

export interface HudSnapshotUser {
  readonly userId: string;
  readonly displayName: string;
  readonly roles: readonly string[];
}

export interface HudSnapshotTongjiIam {
  readonly cliInstalled: boolean;
  readonly sites: {
    readonly jw: string;
    readonly canvas: string;
    readonly space: string;
    readonly card: string;
  };
  readonly checkedAt: string;
  readonly statusLabel: string;
}

export interface HudSnapshotSemesterWeek {
  readonly semester: string;
  readonly week: number | null;
  readonly label: string;
  readonly date: string;
}

export interface HudSnapshotPayload {
  readonly generatedAt: string;
  readonly hostLabel: string;
  readonly appAuthenticated: boolean;
  readonly user: HudSnapshotUser | null;
  readonly tongjiIam: HudSnapshotTongjiIam;
  readonly semesterWeek: HudSnapshotSemesterWeek;
  readonly vitalRings: readonly HudVitalRingItem[];
  readonly activeAlerts: readonly HudActiveAlertItem[];
  readonly recentSessions: readonly HudRecentSessionItem[];
  readonly pulseItems: readonly HudPulseItem[];
}

export type WorkbenchDomainPanel = "assistant" | "timetable" | "courses" | "life" | "events";

export type WorkbenchSelection =
  | {
      readonly kind: "domain";
      readonly panel: WorkbenchDomainPanel;
      readonly title: string;
      readonly subtitle: string;
    }
  | {
      readonly kind: "session";
      readonly conversationId: string;
      readonly title: string;
    }
  | {
      readonly kind: "prompt";
      readonly prompt: string;
      readonly contextLabel: string;
    };
</script>

<script setup lang="ts">
import { computed, ref } from "vue";
import {
  Bell,
  BookOpen,
  Bus,
  Calendar,
  ChevronDown,
  ChevronRight,
  Clock,
  Eye,
  EyeOff,
  GraduationCap,
  Layers,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ShieldCheck,
  Sparkles,
  Sun,
} from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    vitalRings: readonly HudVitalRingItem[];
    recentSessions: readonly HudRecentSessionItem[];
    pulseItems: readonly HudPulseItem[];
    pendingAlertCount: number;
    hostLabel: string;
    semesterLabel: string;
    authenticated: boolean;
    activeSelectionKey: string;
    treeCollapsed?: boolean;
    privacyMasked?: boolean;
    darkTheme?: boolean;
    floatingHudActive?: boolean;
  }>(),
  {
    treeCollapsed: false,
    privacyMasked: false,
    darkTheme: true,
    floatingHudActive: false,
  },
);

const emit = defineEmits<{
  "select-item": [selection: WorkbenchSelection];
  "new-session": [];
  "toggle-privacy": [];
  "toggle-theme": [];
  "toggle-floating-hud": [];
  "toggle-tree": [];
  "open-auth": [];
}>();

const FILTER_PILLS = [
  { id: "all", label: "全部" },
  { id: "jw", label: "教务" },
  { id: "homework", label: "作业" },
  { id: "notice", label: "公告" },
  { id: "life", label: "生活" },
  { id: "session", label: "会话" },
] as const;

type TreeFilterId = (typeof FILTER_PILLS)[number]["id"];

const activeFilter = ref<TreeFilterId>("all");

const expandedFolders = ref<Readonly<Record<string, boolean>>>({
  jw: true,
  homework: true,
  notice: true,
  life: true,
  session: true,
});

function toggleFolder(folderId: string): void {
  expandedFolders.value = {
    ...expandedFolders.value,
    [folderId]: !(expandedFolders.value[folderId] ?? true),
  };
}

function isFolderVisible(folderId: TreeFilterId): boolean {
  return activeFilter.value === "all" || activeFilter.value === folderId;
}

const RING_RADIUS = 13;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

function ringStrokeColor(level: HudVitalLevel): string {
  switch (level) {
    case "ok":
      return "var(--hud-ok, #3ddc84)";
    case "warning":
      return "var(--hud-warn, #ffd23f)";
    case "critical":
      return "var(--hud-crit, #ff453a)";
    case "idle":
      return "var(--hud-idle, #9a9aa0)";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}

function ringDashOffset(percent: number | null, level: HudVitalLevel): number {
  if (percent === null) {
    return level === "idle" ? RING_CIRCUMFERENCE * 0.82 : RING_CIRCUMFERENCE * 0.25;
  }
  const clamped = Math.max(0, Math.min(100, percent));
  return RING_CIRCUMFERENCE * (1 - clamped / 100);
}

function formatRingFigure(ring: HudVitalRingItem): string {
  if (props.privacyMasked && (ring.id === "campus_card" || ring.id === "jw_schedule")) {
    return "•••";
  }
  return ring.figure;
}

function handleRingClick(ring: HudVitalRingItem): void {
  switch (ring.id) {
    case "jw_schedule":
      emit("select-item", {
        kind: "domain",
        panel: "timetable",
        title: "本周课表矩阵",
        subtitle: "周一至周日 1–12 节可视化排课与跨校区冲突监测",
      });
      return;
    case "canvas_homework":
      emit("select-item", {
        kind: "domain",
        panel: "timetable",
        title: "Canvas 7日截止倒计时",
        subtitle: "按紧急度排序的 7 日 Canvas 作业清单",
      });
      return;
    case "library_space":
    case "shuttle_notices":
      emit("select-item", {
        kind: "domain",
        panel: "life",
        title: "班车 · 空教室 · 体育场馆",
        subtitle: "免登录实时校园生活速览",
      });
      return;
    case "campus_card":
      emit("select-item", {
        kind: "prompt",
        prompt: "帮我查询一卡通余额以及四平、嘉定食堂和图书馆开放时间。",
        contextLabel: "一卡通与校园速查",
      });
      return;
    default:
      emit("select-item", {
        kind: "prompt",
        prompt: `帮我查看${ring.label}的最新实时状态。`,
        contextLabel: ring.label,
      });
  }
}

const noticePulses = computed(() =>
  props.pulseItems.filter((item) => item.category === "notice").slice(0, 3),
);

const lifePulses = computed(() =>
  props.pulseItems
    .filter((item) => item.category === "life" || item.category === "community")
    .slice(0, 3),
);

function pulseDotClass(level: HudVitalLevel): string {
  switch (level) {
    case "ok":
      return "bg-[var(--hud-ok,#3ddc84)]";
    case "warning":
      return "bg-[var(--hud-warn,#ffd23f)]";
    case "critical":
      return "bg-[var(--hud-crit,#ff453a)]";
    case "idle":
      return "bg-[var(--hud-idle,#9a9aa0)]";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}
</script>

<template>
  <aside
    class="flex h-full shrink-0 select-none border-r border-[var(--hud-border,rgba(255,255,255,0.12))]"
    aria-label="同济校园 HUD 侧栏导航"
  >
    <!-- Far-Left 52px Icon & Vital Ring Rail -->
    <div
      data-testid="hud-left-rail"
      class="flex w-[52px] shrink-0 flex-col items-center justify-between border-r border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-rail,#191919)] py-3"
    >
      <!-- Top Rail Controls -->
      <div class="flex flex-col items-center gap-2">
        <button
          type="button"
          data-testid="rail-new-session-btn"
          aria-label="新建 AI 助手会话"
          title="新建 AI 助手会话"
          class="flex h-8 w-8 items-center justify-center rounded-xl bg-[var(--hud-blue,#0a84ff)] text-white shadow-sm transition-transform hover:brightness-110 active:scale-95 cursor-pointer"
          @click="emit('new-session')"
        >
          <Plus class="h-4 w-4" />
        </button>

        <button
          type="button"
          data-testid="rail-toggle-tree-btn"
          :aria-label="treeCollapsed ? '展开校园导航树' : '折叠校园导航树'"
          :title="treeCollapsed ? '展开导航树' : '折叠导航树'"
          class="flex h-8 w-8 items-center justify-center rounded-xl text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
          @click="emit('toggle-tree')"
        >
          <PanelLeftOpen v-if="treeCollapsed" class="h-4 w-4" />
          <PanelLeftClose v-else class="h-4 w-4" />
        </button>
      </div>

      <!-- Bottom Stack: 5 Live Circular SVG Vital Rings + Quick Toggles -->
      <div class="flex flex-col items-center gap-2.5">
        <div class="flex flex-col items-center gap-2" aria-label="同济五维实时状态环">
          <button
            v-for="ring in vitalRings"
            :key="ring.id"
            type="button"
            data-testid="rail-vital-ring"
            :aria-label="`${ring.label}：${ring.figure}`"
            :title="`${ring.label} · ${ring.figure} · ${ring.detail}`"
            class="group flex flex-col items-center gap-0.5 rounded-xl px-1 py-0.5 transition-colors hover:bg-white/8 cursor-pointer"
            @click="handleRingClick(ring)"
          >
            <div class="relative flex h-9 w-9 items-center justify-center">
              <svg class="h-9 w-9 -rotate-90" viewBox="0 0 34 34" aria-hidden="true">
                <circle
                  cx="17"
                  cy="17"
                  :r="RING_RADIUS"
                  fill="none"
                  stroke="rgba(255,255,255,0.14)"
                  stroke-width="2.75"
                />
                <circle
                  cx="17"
                  cy="17"
                  :r="RING_RADIUS"
                  fill="none"
                  :stroke="ringStrokeColor(ring.level)"
                  stroke-width="2.75"
                  stroke-linecap="round"
                  :stroke-dasharray="RING_CIRCUMFERENCE"
                  :stroke-dashoffset="ringDashOffset(ring.percent, ring.level)"
                />
              </svg>
              <span
                class="absolute inset-0 flex items-center justify-center text-[8px] font-semibold tracking-tight text-[var(--hud-ink,#f5f5f7)] tabular-nums"
              >
                {{ formatRingFigure(ring).slice(0, 4) }}
              </span>
            </div>
            <span class="max-w-[44px] truncate text-[9px] font-medium text-[var(--hud-dim,#98989d)] group-hover:text-[var(--hud-ink,#f5f5f7)]">
              {{ ring.shortLabel }}
            </span>
          </button>
        </div>

        <div class="h-px w-6 bg-[var(--hud-border,rgba(255,255,255,0.12))]" />

        <!-- Utility Icon Trio -->
        <div class="flex flex-col items-center gap-1.5">
          <button
            type="button"
            data-testid="rail-privacy-toggle"
            :aria-label="privacyMasked ? '取消隐私遮罩' : '开启隐私遮罩'"
            :title="privacyMasked ? '隐私遮罩已开启' : '开启成绩与余额遮罩'"
            :class="[
              'flex h-7 w-7 items-center justify-center rounded-lg transition-colors cursor-pointer',
              privacyMasked
                ? 'bg-[var(--hud-warn,#ffd23f)]/20 text-[var(--hud-warn,#ffd23f)]'
                : 'text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)]',
            ]"
            @click="emit('toggle-privacy')"
          >
            <EyeOff v-if="privacyMasked" class="h-3.5 w-3.5" />
            <Eye v-else class="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            data-testid="rail-theme-toggle"
            :aria-label="darkTheme ? '切换为浅色外观' : '切换为深色外观'"
            :title="darkTheme ? '切换浅色模式' : '切换深色模式'"
            class="flex h-7 w-7 items-center justify-center rounded-lg text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
            @click="emit('toggle-theme')"
          >
            <Sun v-if="darkTheme" class="h-3.5 w-3.5" />
            <Moon v-else class="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            data-testid="rail-floating-hud-toggle"
            aria-label="切换悬浮刘海 HUD 面板"
            title="切换顶部刘海 / 侧边环悬浮 HUD"
            :class="[
              'flex h-7 w-7 items-center justify-center rounded-lg transition-colors cursor-pointer',
              floatingHudActive
                ? 'bg-[var(--hud-blue,#0a84ff)]/25 text-[var(--hud-blue,#0a84ff)]'
                : 'text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)]',
            ]"
            @click="emit('toggle-floating-hud')"
          >
            <Layers class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>

    <!-- 256px Collapsible Campus Domain Tree -->
    <div
      v-if="!treeCollapsed"
      data-testid="hud-domain-tree"
      class="flex w-[256px] shrink-0 flex-col bg-[var(--hud-sidebar,#1f1f1f)] text-[var(--hud-ink,#f5f5f7)]"
    >
      <!-- Sidebar Header -->
      <div class="border-b border-[var(--hud-border,rgba(255,255,255,0.12))] px-3.5 py-3">
        <div class="flex items-center justify-between gap-2">
          <div class="min-w-0">
            <p class="truncate text-xs font-semibold tracking-tight text-[var(--hud-ink,#f5f5f7)]">
              同济校园 HUD · 本机工作台
            </p>
            <p class="mt-0.5 truncate text-[11px] text-[var(--hud-dim,#98989d)]">
              {{ semesterLabel || hostLabel }}
            </p>
          </div>
          <button
            type="button"
            data-testid="tree-auth-pill"
            :class="[
              'inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium transition-colors cursor-pointer',
              authenticated
                ? 'border-[var(--hud-ok,#3ddc84)]/40 bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]'
                : 'border-[var(--hud-warn,#ffd23f)]/40 bg-[var(--hud-warn,#ffd23f)]/15 text-[var(--hud-warn,#ffd23f)]',
            ]"
            @click="emit('open-auth')"
          >
            <ShieldCheck class="h-3 w-3" />
            <span>{{ authenticated ? "已认证" : "去认证" }}</span>
          </button>
        </div>

        <!-- Filter Pill Strip -->
        <div class="mt-2.5 flex flex-wrap gap-1" role="tablist" aria-label="导航树分类筛选">
          <button
            v-for="pill in FILTER_PILLS"
            :key="pill.id"
            type="button"
            role="tab"
            :aria-selected="activeFilter === pill.id"
            data-testid="tree-filter-pill"
            :class="[
              'rounded-lg px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer',
              activeFilter === pill.id
                ? 'bg-[var(--hud-blue,#0a84ff)] text-white'
                : 'bg-white/5 text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)]',
            ]"
            @click="activeFilter = pill.id"
          >
            {{ pill.label }}
          </button>
        </div>
      </div>

      <!-- Expandable Domain Folders -->
      <div class="flex-1 space-y-2.5 overflow-y-auto px-2.5 py-3">
        <!-- Folder 1: 今日与本周教务 -->
        <div v-if="isFolderVisible('jw')" class="space-y-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11px] font-semibold text-[var(--hud-dim,#98989d)] hover:bg-white/5 cursor-pointer"
            @click="toggleFolder('jw')"
          >
            <span class="inline-flex items-center gap-1.5">
              <ChevronDown v-if="expandedFolders['jw']" class="h-3.5 w-3.5" />
              <ChevronRight v-else class="h-3.5 w-3.5" />
              <GraduationCap class="h-3.5 w-3.5 text-[var(--hud-blue,#0a84ff)]" />
              今日与本周教务
            </span>
            <span class="rounded-md bg-[var(--hud-ok,#3ddc84)]/15 px-1.5 py-0.5 text-[10px] text-[var(--hud-ok,#3ddc84)]">
              实时
            </span>
          </button>

          <div v-if="expandedFolders['jw']" class="space-y-0.5 pl-3">
            <button
              type="button"
              data-testid="tree-item-timetable"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === 'domain:timetable'
                  ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="
                emit('select-item', {
                  kind: 'domain',
                  panel: 'timetable',
                  title: '本周课表矩阵',
                  subtitle: '周一至周日 1–12 节可视化排课与跨校区换乘冲突监测',
                })
              "
            >
              <span class="inline-flex items-center gap-1.5 truncate">
                <Calendar class="h-3.5 w-3.5 shrink-0 text-[var(--hud-turn,#82aaff)]" />
                课表矩阵
              </span>
              <span class="text-[10px] text-[var(--hud-muted,#6e6e73)]">
                {{ authenticated ? "12节" : "需认证" }}
              </span>
            </button>

            <button
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: '帮我查这周是第几教学周、今天有哪些课程，以及四平与嘉定图书馆开放时间？',
                  contextLabel: '今日教务速览',
                })
              "
            >
              <span class="inline-flex items-center gap-1.5 truncate">
                <Sparkles class="h-3.5 w-3.5 shrink-0 text-[var(--hud-blue,#0a84ff)]" />
                问助手今日排课
              </span>
            </button>
          </div>
        </div>

        <!-- Folder 2: Canvas 课程与作业 -->
        <div v-if="isFolderVisible('homework')" class="space-y-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11px] font-semibold text-[var(--hud-dim,#98989d)] hover:bg-white/5 cursor-pointer"
            @click="toggleFolder('homework')"
          >
            <span class="inline-flex items-center gap-1.5">
              <ChevronDown v-if="expandedFolders['homework']" class="h-3.5 w-3.5" />
              <ChevronRight v-else class="h-3.5 w-3.5" />
              <Clock class="h-3.5 w-3.5 text-[var(--hud-warn,#ffd23f)]" />
              Canvas 课程与作业
            </span>
            <span class="rounded-md bg-[var(--hud-warn,#ffd23f)]/15 px-1.5 py-0.5 text-[10px] text-[var(--hud-warn,#ffd23f)]">
              即将截止
            </span>
          </button>

          <div v-if="expandedFolders['homework']" class="space-y-0.5 pl-3">
            <button
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: '帮我列出未来 7 天即将截止的 Canvas 作业，并按紧急度排序给出完成建议。',
                  contextLabel: 'Canvas 7日截止',
                })
              "
            >
              <span class="truncate">7日截止紧急任务拆解</span>
              <span class="text-[10px] text-[var(--hud-peach,#e9a16d)]">AI</span>
            </button>
          </div>
        </div>

        <!-- Folder 3: 校内公告与讲座 (RAG) -->
        <div v-if="isFolderVisible('notice')" class="space-y-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11px] font-semibold text-[var(--hud-dim,#98989d)] hover:bg-white/5 cursor-pointer"
            @click="toggleFolder('notice')"
          >
            <span class="inline-flex items-center gap-1.5">
              <ChevronDown v-if="expandedFolders['notice']" class="h-3.5 w-3.5" />
              <ChevronRight v-else class="h-3.5 w-3.5" />
              <Bell class="h-3.5 w-3.5 text-[var(--hud-peach,#e9a16d)]" />
              校内公告与讲座 (RAG)
            </span>
            <span
              v-if="pendingAlertCount > 0"
              data-testid="tree-pending-badge"
              class="rounded-md bg-[var(--hud-warn,#ffd23f)]/20 px-1.5 py-0.5 text-[10px] font-medium text-[var(--hud-warn,#ffd23f)] tabular-nums"
            >
              {{ pendingAlertCount }} 个待核实
            </span>
          </button>

          <div v-if="expandedFolders['notice']" class="space-y-0.5 pl-3">
            <button
              type="button"
              data-testid="tree-item-events"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === 'domain:events'
                  ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="
                emit('select-item', {
                  kind: 'domain',
                  panel: 'events',
                  title: '活动与订阅',
                  subtitle: '讲座活动订阅变更提醒与 D-3 场馆降级导航',
                })
              "
            >
              <span class="truncate">活动订阅与场馆路线</span>
              <span class="text-[10px] text-[var(--hud-muted,#6e6e73)]">D-3</span>
            </button>

            <button
              v-for="pulse in noticePulses"
              :key="pulse.id"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-left text-xs text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: pulse.askPrompt,
                  contextLabel: pulse.title,
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <span :class="['h-1.5 w-1.5 shrink-0 rounded-full', pulseDotClass(pulse.level)]" />
                <span class="truncate">{{ pulse.title }}</span>
              </span>
            </button>
          </div>
        </div>

        <!-- Folder 4: 班车·教室·体育·YourTJ -->
        <div v-if="isFolderVisible('life')" class="space-y-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11px] font-semibold text-[var(--hud-dim,#98989d)] hover:bg-white/5 cursor-pointer"
            @click="toggleFolder('life')"
          >
            <span class="inline-flex items-center gap-1.5">
              <ChevronDown v-if="expandedFolders['life']" class="h-3.5 w-3.5" />
              <ChevronRight v-else class="h-3.5 w-3.5" />
              <Bus class="h-3.5 w-3.5 text-[var(--hud-ok,#3ddc84)]" />
              班车·教室·体育·YourTJ
            </span>
          </button>

          <div v-if="expandedFolders['life']" class="space-y-0.5 pl-3">
            <button
              type="button"
              data-testid="tree-item-courses"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === 'domain:courses'
                  ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="
                emit('select-item', {
                  kind: 'domain',
                  panel: 'courses',
                  title: '选课探索',
                  subtitle: 'YourTJ 学生社区课程口碑与 PK 排课班次速览',
                })
              "
            >
              <span class="inline-flex items-center gap-1.5 truncate">
                <BookOpen class="h-3.5 w-3.5 shrink-0 text-[var(--hud-peach,#e9a16d)]" />
                选课探索 (YourTJ)
              </span>
            </button>

            <button
              type="button"
              data-testid="tree-item-life"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === 'domain:life'
                  ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="
                emit('select-item', {
                  kind: 'domain',
                  panel: 'life',
                  title: '校园生活',
                  subtitle: '四平 ↔ 嘉定校车、教学楼空教室与体育场馆开放时段',
                })
              "
            >
              <span class="inline-flex items-center gap-1.5 truncate">
                <Bus class="h-3.5 w-3.5 shrink-0 text-[var(--hud-ok,#3ddc84)]" />
                校园生活速览
              </span>
              <span class="text-[10px] text-[var(--hud-ok,#3ddc84)]">公开</span>
            </button>

            <button
              v-for="pulse in lifePulses"
              :key="pulse.id"
              type="button"
              class="flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-left text-xs text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: pulse.askPrompt,
                  contextLabel: pulse.title,
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <span :class="['h-1.5 w-1.5 shrink-0 rounded-full', pulseDotClass(pulse.level)]" />
                <span class="truncate">{{ pulse.title }}</span>
              </span>
            </button>
          </div>
        </div>

        <!-- Folder 5: AI 助手会话 -->
        <div v-if="isFolderVisible('session')" class="space-y-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-lg px-2 py-1 text-[11px] font-semibold text-[var(--hud-dim,#98989d)] hover:bg-white/5 cursor-pointer"
            @click="toggleFolder('session')"
          >
            <span class="inline-flex items-center gap-1.5">
              <ChevronDown v-if="expandedFolders['session']" class="h-3.5 w-3.5" />
              <ChevronRight v-else class="h-3.5 w-3.5" />
              <MessageSquare class="h-3.5 w-3.5 text-[var(--hud-turn,#82aaff)]" />
              AI 助手会话
            </span>
            <span class="text-[10px] text-[var(--hud-muted,#6e6e73)] tabular-nums">
              {{ recentSessions.length }}
            </span>
          </button>

          <div v-if="expandedFolders['session']" class="space-y-0.5 pl-3">
            <button
              type="button"
              data-testid="tree-item-assistant"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === 'domain:assistant'
                  ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="emit('new-session')"
            >
              <span class="inline-flex items-center gap-1.5 truncate">
                <Sparkles class="h-3.5 w-3.5 shrink-0 text-[var(--hud-blue,#0a84ff)]" />
                主对话流
              </span>
              <span class="text-[10px] text-[var(--hud-turn,#82aaff)]">SSE</span>
            </button>

            <button
              v-for="session in recentSessions"
              :key="session.conversationId"
              type="button"
              data-testid="tree-session-row"
              :class="[
                'flex w-full items-center justify-between gap-2 rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors cursor-pointer',
                activeSelectionKey === `session:${session.conversationId}`
                  ? 'bg-[var(--hud-blue,#0a84ff)]/20 text-[var(--hud-ink,#f5f5f7)] font-medium'
                  : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="
                emit('select-item', {
                  kind: 'session',
                  conversationId: session.conversationId,
                  title: session.title,
                })
              "
            >
              <span class="truncate">{{ session.title }}</span>
              <span class="shrink-0 text-[10px] text-[var(--hud-muted,#6e6e73)] tabular-nums">
                {{ session.turnCount }}轮
              </span>
            </button>

            <p
              v-if="recentSessions.length === 0"
              class="px-2.5 py-1.5 text-[11px] text-[var(--hud-muted,#6e6e73)]"
            >
              {{ authenticated ? "暂无历史会话，直接提问即创建" : "统一认证后自动同步本人多轮会话" }}
            </p>
          </div>
        </div>
      </div>
    </div>
  </aside>
</template>
