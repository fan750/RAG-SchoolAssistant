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

export interface HudActiveFollowUpSummary {
  readonly conversationId: string | null;
  readonly latestQuestion: string;
  readonly turnCount: number;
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
  Folder,
  Layers,
  Library,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ShieldCheck,
  Sparkles,
  Sun,
  Wallet,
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
    activeFollowUp?: HudActiveFollowUpSummary | null;
    treeCollapsed?: boolean;
    privacyMasked?: boolean;
    darkTheme?: boolean;
    floatingHudActive?: boolean;
  }>(),
  {
    activeFollowUp: null,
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
  { id: "all", label: "全部", tooltip: "全部会话与校务分类" },
  { id: "session", label: "会话", tooltip: "活跃会话与多轮追问" },
  { id: "jw", label: "教务", tooltip: "教务课表与 Canvas 截止" },
  { id: "life", label: "生活", tooltip: "选课口碑与校园生活速览" },
  { id: "notice", label: "公告", tooltip: "活动订阅与 BR-09 公告" },
] as const;

type TreeFilterId = (typeof FILTER_PILLS)[number]["id"];

const activeFilter = ref<TreeFilterId>("all");

const expandedFolders = ref<Readonly<Record<string, boolean>>>({
  session: true,
  jw: true,
  life: true,
  notice: true,
});

function toggleFolder(folderId: string): void {
  expandedFolders.value = {
    ...expandedFolders.value,
    [folderId]: !(expandedFolders.value[folderId] ?? true),
  };
}

function isFolderVisible(folderId: Exclude<TreeFilterId, "all">): boolean {
  return activeFilter.value === "all" || activeFilter.value === folderId;
}

const RING_RADIUS = 9.6;
const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

type VitalRingIconKind = "calendar" | "book" | "library" | "wallet" | "bus";

function resolveRingIcon(ringId: string): VitalRingIconKind {
  switch (ringId) {
    case "jw_schedule":
      return "calendar";
    case "canvas_homework":
      return "book";
    case "library_space":
      return "library";
    case "campus_card":
      return "wallet";
    case "shuttle_notices":
    default:
      return "bus";
  }
}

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

function ringValueColor(level: HudVitalLevel): string {
  switch (level) {
    case "ok":
      return "var(--hud-ok, #3ddc84)";
    case "warning":
      return "var(--hud-warn, #ffd23f)";
    case "critical":
      return "var(--hud-crit, #ff453a)";
    case "idle":
      return "var(--hud-dim, #98989d)";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}

function ringDashOffset(percent: number | null, level: HudVitalLevel): number {
  if (percent === null) {
    return level === "idle" ? RING_CIRCUMFERENCE * 0.8 : RING_CIRCUMFERENCE * 0.28;
  }
  const clamped = Math.max(0, Math.min(100, percent));
  return RING_CIRCUMFERENCE * (1 - clamped / 100);
}

function isRingMasked(ring: HudVitalRingItem): boolean {
  return props.privacyMasked && (ring.id === "campus_card" || ring.id === "jw_schedule");
}

function formatCompactRingValue(ring: HudVitalRingItem): string {
  if (isRingMasked(ring)) {
    return "•••";
  }
  const raw = ring.figure.trim();
  if (raw.length === 0) {
    return ring.percent !== null ? `${Math.round(ring.percent)}%` : "--";
  }

  // 1. Teaching week: "第15周" / "15周" -> "15w"
  const weekMatch = /^第?\s*(\d+)\s*周$/u.exec(raw);
  if (weekMatch !== null && weekMatch[1] !== undefined) {
    return `${weekMatch[1]}w`;
  }

  // 2. Currency balance: "¥42" / "¥42.5" -> "¥42"
  const currencyMatch = /^[¥￥]\s*(\d+(?:\.\d+)?)/u.exec(raw);
  if (currencyMatch !== null && currencyMatch[1] !== undefined) {
    const amount = `¥${currencyMatch[1]}`;
    return amount.length <= 4 ? amount : `¥${Math.round(Number(currencyMatch[1]))}`;
  }

  // 3. Percentage: "83%" / "72.5%" -> "83%"
  const pctMatch = /^(\d+(?:\.\d+)?)\s*%$/u.exec(raw);
  if (pctMatch !== null && pctMatch[1] !== undefined) {
    return `${Math.round(Number(pctMatch[1]))}%`;
  }

  // 4. Count + Chinese unit: "35 篇" -> "35", "3 会话" -> "3", "5 待核实" / "1待核" -> "5" / "1"
  const countUnitMatch = /^(\d+)\s*(?:篇|会话|待核实?|订阅|活动|项|条|节|场|个)/u.exec(raw);
  if (countUnitMatch !== null && countUnitMatch[1] !== undefined) {
    return countUnitMatch[1];
  }

  // 5. Already compact ASCII/numeric value (e.g. "15w", "35", "--", "OK")
  if (/^[0-9A-Za-z.%¥+-]{1,4}$/u.test(raw)) {
    return raw;
  }

  // 6. Idle or unauthenticated Chinese status ("待登录", "未认证", "按需查", "待连") -> "--"
  if (ring.level === "idle" || ring.percent === null) {
    return "--";
  }

  // 7. Active status ("开放", "已就绪", "班车正常", "08:00") -> crisp numeric percentage
  return `${Math.round(ring.percent)}%`;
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

const draftFollowUpQuestion = computed<string | null>(() => {
  const follow = props.activeFollowUp ?? null;
  if (follow === null || follow.turnCount <= 1) return null;
  const text = follow.latestQuestion.trim();
  if (text.length === 0) return null;
  if (follow.conversationId === null) return text;
  const listedInSessions = props.recentSessions.some(
    (s) => s.conversationId === follow.conversationId,
  );
  return listedInSessions ? null : text;
});

function hasSessionSubthread(session: HudRecentSessionItem): boolean {
  const follow = props.activeFollowUp ?? null;
  if (
    follow !== null &&
    follow.conversationId === session.conversationId &&
    follow.turnCount > 1
  ) {
    return true;
  }
  return session.turnCount > 1;
}

function formatSessionOutcomeHint(lastResultType: string | null): string {
  switch (lastResultType) {
    case "partial_pending_change":
    case "pending_only":
      return "BR-09 待核实";
    case "refused":
      return "零依据保护";
    case "partial_missing":
      return "部分核实";
    default:
      return "已核实追问";
  }
}

function resolveSessionSubthreadText(session: HudRecentSessionItem): string {
  const follow = props.activeFollowUp ?? null;
  if (
    follow !== null &&
    follow.conversationId === session.conversationId &&
    follow.latestQuestion.trim().length > 0
  ) {
    return follow.latestQuestion.trim();
  }
  return `第 ${session.turnCount} 轮 · ${formatSessionOutcomeHint(session.lastResultType)}`;
}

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

function rowClasses(isActive: boolean): string {
  return isActive
    ? "hud-tree-row-active text-[var(--hud-ink,#f5f5f7)] font-medium"
    : "text-[var(--hud-dim,#98989d)] hover:bg-white/[0.05] hover:text-[var(--hud-ink,#f5f5f7)]";
}
</script>

<template>
  <aside
    class="flex h-full shrink-0 select-none border-r border-[var(--hud-border,rgba(255,255,255,0.11))]"
    aria-label="同济校园 HUD 侧栏导航"
  >
    <!-- Far-Left 46px Vital Ring Rail (workbench.zh-CN.png bottom-anchored 24px arcs) -->
    <div
      data-testid="hud-left-rail"
      class="flex w-[46px] shrink-0 flex-col items-center justify-between border-r border-[var(--hud-hairline,var(--hud-border))] bg-[var(--hud-rail,#1b1b1b)] py-2.5"
    >
      <!-- Top Rail Unboxed Controls -->
      <div class="flex flex-col items-center gap-1">
        <button
          type="button"
          data-testid="rail-new-session-btn"
          aria-label="新建 AI 助手会话"
          title="新建 AI 助手会话"
          class="flex h-7 w-7 items-center justify-center rounded-[6px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.07] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
          @click="emit('new-session')"
        >
          <Plus class="h-4 w-4 stroke-[1.9]" />
        </button>

        <button
          type="button"
          data-testid="rail-toggle-tree-btn"
          :aria-label="treeCollapsed ? '展开校园导航树' : '折叠校园导航树'"
          :title="treeCollapsed ? '展开导航树' : '折叠导航树'"
          class="flex h-7 w-7 items-center justify-center rounded-[6px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.07] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
          @click="emit('toggle-tree')"
        >
          <PanelLeftOpen v-if="treeCollapsed" class="h-3.5 w-3.5" />
          <PanelLeftClose v-else class="h-3.5 w-3.5" />
        </button>
      </div>

      <!-- Bottom-Anchored 5 Compact 24px Vital Rings + Utility Controls -->
      <div class="mt-auto flex flex-col items-center gap-2.5">
        <div class="flex flex-col items-center gap-2.5" aria-label="同济五维实时状态环">
          <button
            v-for="ring in vitalRings"
            :key="ring.id"
            type="button"
            data-testid="rail-vital-ring"
            :aria-label="`${ring.label}：${isRingMasked(ring) ? '已遮罩' : ring.figure}`"
            :title="`${ring.label} · ${isRingMasked(ring) ? '已遮罩' : ring.figure} · ${ring.detail}`"
            class="group relative flex flex-col items-center gap-[3px] rounded-[6px] px-1 py-0.5 transition-colors hover:bg-white/[0.07] cursor-pointer"
            @click="handleRingClick(ring)"
          >
            <div class="relative flex h-[24px] w-[24px] items-center justify-center">
              <svg class="h-[24px] w-[24px] -rotate-90" viewBox="0 0 24 24" aria-hidden="true">
                <circle
                  cx="12"
                  cy="12"
                  :r="RING_RADIUS"
                  fill="none"
                  stroke="var(--hud-ring-track, rgba(255,255,255,0.16))"
                  stroke-width="2.1"
                />
                <circle
                  cx="12"
                  cy="12"
                  :r="RING_RADIUS"
                  fill="none"
                  :stroke="ringStrokeColor(ring.level)"
                  stroke-width="2.1"
                  stroke-linecap="round"
                  :stroke-dasharray="RING_CIRCUMFERENCE"
                  :stroke-dashoffset="ringDashOffset(ring.percent, ring.level)"
                />
              </svg>

              <span
                data-testid="rail-vital-ring-icon"
                class="pointer-events-none absolute inset-0 flex items-center justify-center"
                :style="{ color: ringStrokeColor(ring.level) }"
                aria-hidden="true"
              >
                <Calendar
                  v-if="resolveRingIcon(ring.id) === 'calendar'"
                  class="h-[11px] w-[11px]"
                />
                <BookOpen
                  v-else-if="resolveRingIcon(ring.id) === 'book'"
                  class="h-[11px] w-[11px]"
                />
                <Library
                  v-else-if="resolveRingIcon(ring.id) === 'library'"
                  class="h-[11px] w-[11px]"
                />
                <Wallet
                  v-else-if="resolveRingIcon(ring.id) === 'wallet'"
                  class="h-[11px] w-[11px]"
                />
                <Bus v-else class="h-[11px] w-[11px]" />
              </span>
            </div>

            <span
              data-testid="rail-vital-ring-value"
              class="hud-tabular max-w-[38px] truncate text-[9.5px] font-medium leading-none tracking-tight"
              :style="{ color: ringValueColor(ring.level) }"
            >
              {{ formatCompactRingValue(ring) }}
            </span>

            <span data-testid="rail-vital-ring-sr" class="sr-only">
              {{ ring.label }}：{{ isRingMasked(ring) ? "已遮罩" : ring.figure }}
            </span>

            <!-- Rich Hover Tooltip with full Chinese label + figure + detail -->
            <span
              data-testid="rail-vital-ring-tooltip"
              aria-hidden="true"
              class="pointer-events-none absolute left-[44px] top-1/2 z-50 hidden -translate-y-1/2 whitespace-nowrap rounded-[8px] border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-panel,#1f1f1f)] px-2.5 py-1.5 text-left shadow-lg group-hover:block"
            >
              <span class="block text-[11.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
                {{ ring.label }} · {{ isRingMasked(ring) ? "已遮罩" : ring.figure }}
              </span>
              <span v-if="ring.detail" class="mt-0.5 block text-[10.5px] text-[var(--hud-dim,#98989d)]">
                {{ ring.detail }}
              </span>
              <span
                v-if="ring.subdetail"
                class="mt-0.5 block text-[10px] text-[var(--hud-muted,#6e6e73)]"
              >
                {{ ring.subdetail }}
              </span>
            </span>
          </button>
        </div>

        <div class="h-px w-4 bg-[var(--hud-hairline,var(--hud-border))]" />

        <!-- Bottom Utility Icon Trio -->
        <div class="flex flex-col items-center gap-0.5">
          <button
            type="button"
            data-testid="rail-privacy-toggle"
            :aria-label="privacyMasked ? '取消隐私遮罩' : '开启隐私遮罩'"
            :title="privacyMasked ? '隐私遮罩已开启' : '开启成绩与余额遮罩'"
            :class="[
              'flex h-6 w-6 items-center justify-center rounded-[6px] transition-colors cursor-pointer',
              privacyMasked
                ? 'bg-[var(--hud-warn,#ffd23f)]/18 text-[var(--hud-warn,#ffd23f)]'
                : 'text-[var(--hud-dim,#98989d)] hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)]',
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
            class="flex h-6 w-6 items-center justify-center rounded-[6px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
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
              'flex h-6 w-6 items-center justify-center rounded-[6px] transition-colors cursor-pointer',
              floatingHudActive
                ? 'bg-[var(--hud-blue,#0a84ff)]/22 text-[var(--hud-blue,#0a84ff)]'
                : 'text-[var(--hud-dim,#98989d)] hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)]',
            ]"
            @click="emit('toggle-floating-hud')"
          >
            <Layers class="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>

    <!-- 236px Collapsible Session & Campus Service Tree -->
    <div
      v-if="!treeCollapsed"
      data-testid="hud-domain-tree"
      class="flex w-[236px] shrink-0 flex-col bg-[var(--hud-sidebar,#1f1f1f)] text-[var(--hud-ink,#f5f5f7)]"
    >
      <!-- Top Circular/Pill 26px Filter Bar (workbench.zh-CN.png parity) -->
      <div class="border-b border-[var(--hud-hairline,var(--hud-border))] px-2.5 pt-2.5 pb-2">
        <div class="flex items-center justify-between gap-1.5">
          <!-- Sleek 26px Circular/Pill Filter Bar -->
          <div class="flex items-center gap-1.5" role="tablist" aria-label="导航树分类筛选">
            <button
              v-for="pill in FILTER_PILLS"
              :key="pill.id"
              type="button"
              role="tab"
              :aria-selected="activeFilter === pill.id"
              :aria-label="pill.label"
              :title="pill.tooltip"
              data-testid="tree-filter-pill"
              :data-filter-id="pill.id"
              :class="[
                'group relative inline-flex h-[26px] shrink-0 items-center justify-center rounded-full text-[11.5px] font-medium transition-all cursor-pointer',
                pill.id === 'all' ? 'px-2.5' : 'w-[26px]',
                activeFilter === pill.id
                  ? 'hud-filter-pill-active text-[var(--hud-ink,#f5f5f7)]'
                  : 'hud-filter-pill-idle text-[var(--hud-dim,#98989d)] hover:text-[var(--hud-ink,#f5f5f7)]',
              ]"
              @click="activeFilter = pill.id"
            >
              <span v-if="pill.id === 'all'">{{ pill.label }}</span>
              <template v-else>
                <Sparkles
                  v-if="pill.id === 'session'"
                  class="h-3.5 w-3.5 text-[var(--hud-peach,#e9a16d)]"
                  aria-hidden="true"
                />
                <Calendar
                  v-else-if="pill.id === 'jw'"
                  class="h-3.5 w-3.5 text-[var(--hud-turn,#82aaff)]"
                  aria-hidden="true"
                />
                <Bus
                  v-else-if="pill.id === 'life'"
                  class="h-3.5 w-3.5 text-[var(--hud-ok,#3ddc84)]"
                  aria-hidden="true"
                />
                <Bell
                  v-else
                  class="h-3.5 w-3.5 text-[var(--hud-warn,#ffd23f)]"
                  aria-hidden="true"
                />
                <span class="sr-only">{{ pill.label }}</span>
                <span
                  aria-hidden="true"
                  class="pointer-events-none absolute top-[30px] left-1/2 z-40 hidden -translate-x-1/2 whitespace-nowrap rounded-[6px] border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-panel,#1f1f1f)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--hud-ink,#f5f5f7)] shadow-md group-hover:block"
                >
                  {{ pill.label }}
                </span>
              </template>
            </button>
          </div>
        </div>

        <div class="mt-2 flex items-center justify-between gap-1.5">
          <button
            type="button"
            data-testid="tree-new-session-btn"
            class="hud-new-qa-btn inline-flex h-[24px] items-center gap-1 rounded-[6px] px-2 text-[11.5px] font-medium text-[var(--hud-ink,#f5f5f7)] transition-colors cursor-pointer"
            @click="emit('new-session')"
          >
            <Plus class="h-3 w-3 text-[var(--hud-dim,#98989d)]" />
            <span>新问答</span>
          </button>

          <button
            type="button"
            data-testid="tree-auth-pill"
            :class="[
              'inline-flex h-[22px] shrink-0 items-center gap-1 rounded-full px-2 text-[10.5px] font-medium transition-colors cursor-pointer',
              authenticated
                ? 'bg-[var(--hud-ok,#3ddc84)]/14 text-[var(--hud-ok,#3ddc84)]'
                : 'bg-[var(--hud-warn,#ffd23f)]/14 text-[var(--hud-warn,#ffd23f)]',
            ]"
            @click="emit('open-auth')"
          >
            <ShieldCheck class="h-3 w-3" />
            <span>{{ authenticated ? "已认证" : "去认证" }}</span>
          </button>
        </div>

        <p class="mt-1.5 truncate px-0.5 text-[10.5px] text-[var(--hud-muted,#6e6e73)]">
          {{ semesterLabel || hostLabel }}
        </p>
      </div>

      <!-- Collapsible Sections (28px Compact Rows + ↳ Sub-thread Connectors) -->
      <div class="hud-bare-scroll flex-1 space-y-2.5 overflow-y-auto px-2 py-2.5">
        <!-- Section 1: 活跃会话 -->
        <div v-if="isFolderVisible('session')" class="space-y-0.5">
          <button
            type="button"
            class="flex h-[24px] w-full items-center justify-between rounded-[5px] px-1.5 text-[11px] font-medium text-[var(--hud-muted,#6e6e73)] transition-colors hover:text-[var(--hud-dim,#98989d)] cursor-pointer"
            @click="toggleFolder('session')"
          >
            <span class="inline-flex items-center gap-1">
              <ChevronDown v-if="expandedFolders['session']" class="h-3 w-3" />
              <ChevronRight v-else class="h-3 w-3" />
              <Folder class="h-3 w-3 opacity-80" />
              <span>活跃会话</span>
            </span>
            <span class="hud-tabular text-[11px] text-[var(--hud-muted,#6e6e73)]">
              {{ recentSessions.length }}
            </span>
          </button>

          <div v-if="expandedFolders['session']" class="space-y-0.5">
            <button
              type="button"
              data-testid="tree-item-assistant"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(activeSelectionKey === 'domain:assistant'),
              ]"
              @click="emit('new-session')"
            >
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <Sparkles class="h-3.5 w-3.5 shrink-0 text-[var(--hud-peach,#e9a16d)]" />
                <span class="truncate">当前问答流</span>
              </span>
              <span class="shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">实时</span>
            </button>

            <!-- Live Draft/Active Multi-Turn ↳ Sub-thread Row -->
            <button
              v-if="draftFollowUpQuestion !== null"
              type="button"
              data-testid="tree-subthread-row"
              class="flex h-[25px] w-full items-center gap-1.5 rounded-[6px] pl-5 pr-2 text-left text-[11.5px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.05] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="emit('new-session')"
            >
              <span
                data-testid="tree-subthread-connector"
                class="shrink-0 font-mono text-[11px] text-[var(--hud-muted,#6e6e73)]"
                aria-hidden="true"
              >
                ↳
              </span>
              <Sparkles
                class="h-3 w-3 shrink-0 text-[var(--hud-peach,#e9a16d)]/85"
                aria-hidden="true"
              />
              <span class="truncate">{{ draftFollowUpQuestion }}</span>
            </button>

            <div v-for="session in recentSessions" :key="session.conversationId" class="space-y-0.5">
              <button
                type="button"
                data-testid="tree-session-row"
                :class="[
                  'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                  rowClasses(activeSelectionKey === `session:${session.conversationId}`),
                ]"
                @click="
                  emit('select-item', {
                    kind: 'session',
                    conversationId: session.conversationId,
                    title: session.title,
                  })
                "
              >
                <span class="inline-flex min-w-0 items-center gap-1.5">
                  <MessageSquare class="h-3.5 w-3.5 shrink-0 text-[var(--hud-turn,#82aaff)]" />
                  <span class="truncate">{{ session.title }}</span>
                </span>
                <span class="hud-tabular shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">
                  {{ session.turnCount }}轮
                </span>
              </button>

              <!-- Multi-Turn Follow-up ↳ Sub-thread Connector (workbench.zh-CN.png parity) -->
              <button
                v-if="hasSessionSubthread(session)"
                type="button"
                data-testid="tree-subthread-row"
                class="flex h-[25px] w-full items-center gap-1.5 rounded-[6px] pl-5 pr-2 text-left text-[11.5px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.05] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                @click="
                  emit('select-item', {
                    kind: 'session',
                    conversationId: session.conversationId,
                    title: session.title,
                  })
                "
              >
                <span
                  data-testid="tree-subthread-connector"
                  class="shrink-0 font-mono text-[11px] text-[var(--hud-muted,#6e6e73)]"
                  aria-hidden="true"
                >
                  ↳
                </span>
                <Sparkles
                  class="h-3 w-3 shrink-0 text-[var(--hud-peach,#e9a16d)]/85"
                  aria-hidden="true"
                />
                <span class="truncate">{{ resolveSessionSubthreadText(session) }}</span>
              </button>
            </div>

            <p
              v-if="recentSessions.length === 0"
              class="px-2 py-1 text-[11px] text-[var(--hud-muted,#6e6e73)]"
            >
              {{ authenticated ? "直接提问即创建新会话" : "认证后同步多轮历史会话" }}
            </p>
          </div>
        </div>

        <!-- Section 2: 教务与课表 -->
        <div v-if="isFolderVisible('jw')" class="space-y-0.5">
          <button
            type="button"
            class="flex h-[24px] w-full items-center justify-between rounded-[5px] px-1.5 text-[11px] font-medium text-[var(--hud-muted,#6e6e73)] transition-colors hover:text-[var(--hud-dim,#98989d)] cursor-pointer"
            @click="toggleFolder('jw')"
          >
            <span class="inline-flex items-center gap-1">
              <ChevronDown v-if="expandedFolders['jw']" class="h-3 w-3" />
              <ChevronRight v-else class="h-3 w-3" />
              <Folder class="h-3 w-3 opacity-80" />
              <span>教务与课表</span>
            </span>
            <span class="text-[11px] text-[var(--hud-muted,#6e6e73)]">
              {{ authenticated ? "已同步" : "只读" }}
            </span>
          </button>

          <div v-if="expandedFolders['jw']" class="space-y-0.5">
            <button
              type="button"
              data-testid="tree-item-timetable"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(activeSelectionKey === 'domain:timetable'),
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
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <Calendar class="h-3.5 w-3.5 shrink-0 text-[var(--hud-turn,#82aaff)]" />
                <span class="truncate">课表矩阵</span>
              </span>
              <span class="hud-tabular shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">
                {{ authenticated ? "12节" : "需认证" }}
              </span>
            </button>

            <button
              type="button"
              :class="[
                'flex h-[26px] w-full items-center justify-between gap-2 rounded-[6px] pl-4 pr-2 text-left text-[12px] transition-colors cursor-pointer',
                rowClasses(false),
              ]"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: '帮我查这周是第几教学周、今天有哪些课程，以及四平与嘉定图书馆开放时间？',
                  contextLabel: '今日教务速览',
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <span class="font-mono text-[11px] text-[var(--hud-muted,#6e6e73)]" aria-hidden="true">
                  ↳
                </span>
                <Sparkles class="h-3 w-3 shrink-0 text-[var(--hud-blue,#0a84ff)]" />
                <span class="truncate">问助手今日排课</span>
              </span>
              <span class="shrink-0 text-[10.5px] text-[var(--hud-muted,#6e6e73)]">速查</span>
            </button>

            <button
              type="button"
              :class="[
                'flex h-[26px] w-full items-center justify-between gap-2 rounded-[6px] pl-4 pr-2 text-left text-[12px] transition-colors cursor-pointer',
                rowClasses(false),
              ]"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: '帮我列出未来 7 天即将截止的 Canvas 作业，并按紧急度排序给出完成建议。',
                  contextLabel: 'Canvas 7日截止',
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <span class="font-mono text-[11px] text-[var(--hud-muted,#6e6e73)]" aria-hidden="true">
                  ↳
                </span>
                <Clock class="h-3 w-3 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
                <span class="truncate">Canvas 7日截止</span>
              </span>
              <span class="hud-tabular shrink-0 text-[10.5px] text-[var(--hud-muted,#6e6e73)]">
                7天
              </span>
            </button>
          </div>
        </div>

        <!-- Section 3: 校园生活 -->
        <div v-if="isFolderVisible('life')" class="space-y-0.5">
          <button
            type="button"
            class="flex h-[24px] w-full items-center justify-between rounded-[5px] px-1.5 text-[11px] font-medium text-[var(--hud-muted,#6e6e73)] transition-colors hover:text-[var(--hud-dim,#98989d)] cursor-pointer"
            @click="toggleFolder('life')"
          >
            <span class="inline-flex items-center gap-1">
              <ChevronDown v-if="expandedFolders['life']" class="h-3 w-3" />
              <ChevronRight v-else class="h-3 w-3" />
              <Folder class="h-3 w-3 opacity-80" />
              <span>校园生活</span>
            </span>
          </button>

          <div v-if="expandedFolders['life']" class="space-y-0.5">
            <button
              type="button"
              data-testid="tree-item-courses"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(activeSelectionKey === 'domain:courses'),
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
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <BookOpen class="h-3.5 w-3.5 shrink-0 text-[var(--hud-peach,#e9a16d)]" />
                <span class="truncate">选课探索 (YourTJ)</span>
              </span>
              <span class="shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">口碑</span>
            </button>

            <button
              type="button"
              data-testid="tree-item-life"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(activeSelectionKey === 'domain:life'),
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
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <Bus class="h-3.5 w-3.5 shrink-0 text-[var(--hud-ok,#3ddc84)]" />
                <span class="truncate">校园生活速览</span>
              </span>
              <span class="shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">公开</span>
            </button>

            <button
              v-for="pulse in lifePulses"
              :key="pulse.id"
              type="button"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(false),
              ]"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: pulse.askPrompt,
                  contextLabel: pulse.title,
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-2">
                <span :class="['h-1.5 w-1.5 shrink-0 rounded-full', pulseDotClass(pulse.level)]" />
                <span class="truncate">{{ pulse.title }}</span>
              </span>
            </button>
          </div>
        </div>

        <!-- Section 4: 活动与公告 -->
        <div v-if="isFolderVisible('notice')" class="space-y-0.5">
          <button
            type="button"
            class="flex h-[24px] w-full items-center justify-between rounded-[5px] px-1.5 text-[11px] font-medium text-[var(--hud-muted,#6e6e73)] transition-colors hover:text-[var(--hud-dim,#98989d)] cursor-pointer"
            @click="toggleFolder('notice')"
          >
            <span class="inline-flex items-center gap-1">
              <ChevronDown v-if="expandedFolders['notice']" class="h-3 w-3" />
              <ChevronRight v-else class="h-3 w-3" />
              <Folder class="h-3 w-3 opacity-80" />
              <span>活动与公告</span>
            </span>
            <span
              v-if="pendingAlertCount > 0"
              data-testid="tree-pending-badge"
              class="hud-tabular rounded-[4px] bg-[var(--hud-peach,#e9a16d)]/18 px-1.5 py-[1px] text-[10px] font-medium text-[var(--hud-peach,#e9a16d)]"
            >
              {{ pendingAlertCount }} 个请求
            </span>
          </button>

          <div v-if="expandedFolders['notice']" class="space-y-0.5">
            <button
              type="button"
              data-testid="tree-item-events"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(activeSelectionKey === 'domain:events'),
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
              <span class="inline-flex min-w-0 items-center gap-1.5">
                <Bell class="h-3.5 w-3.5 shrink-0 text-[var(--hud-peach,#e9a16d)]" />
                <span class="truncate">活动订阅与场馆路线</span>
              </span>
              <span class="hud-tabular shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]">
                D-3
              </span>
            </button>

            <button
              v-for="pulse in noticePulses"
              :key="pulse.id"
              type="button"
              :class="[
                'flex h-[28px] w-full items-center justify-between gap-2 rounded-[6px] px-2 text-left text-[12.5px] transition-colors cursor-pointer',
                rowClasses(false),
              ]"
              @click="
                emit('select-item', {
                  kind: 'prompt',
                  prompt: pulse.askPrompt,
                  contextLabel: pulse.title,
                })
              "
            >
              <span class="inline-flex min-w-0 items-center gap-2">
                <span :class="['h-1.5 w-1.5 shrink-0 rounded-full', pulseDotClass(pulse.level)]" />
                <span class="truncate">{{ pulse.title }}</span>
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.hud-tree-row-active {
  background-color: rgba(255, 255, 255, 0.09);
}

.hud-new-qa-btn {
  background-color: rgba(255, 255, 255, 0.06);
}

.hud-new-qa-btn:hover {
  background-color: rgba(255, 255, 255, 0.1);
}

.hud-filter-pill-idle {
  background-color: rgba(255, 255, 255, 0.045);
}

.hud-filter-pill-idle:hover {
  background-color: rgba(255, 255, 255, 0.09);
}

.hud-filter-pill-active {
  background-color: rgba(10, 132, 255, 0.15);
  box-shadow: inset 0 0 0 1.25px rgba(10, 132, 255, 0.72);
}

:global([data-theme="light"]) .hud-tree-row-active {
  background-color: rgba(0, 0, 0, 0.07);
}

:global([data-theme="light"]) .hud-new-qa-btn {
  background-color: rgba(0, 0, 0, 0.055);
}

:global([data-theme="light"]) .hud-new-qa-btn:hover {
  background-color: rgba(0, 0, 0, 0.09);
}

:global([data-theme="light"]) .hud-filter-pill-idle {
  background-color: rgba(0, 0, 0, 0.045);
}

:global([data-theme="light"]) .hud-filter-pill-idle:hover {
  background-color: rgba(0, 0, 0, 0.08);
}

:global([data-theme="light"]) .hud-filter-pill-active {
  background-color: rgba(0, 122, 255, 0.12);
  box-shadow: inset 0 0 0 1.25px rgba(0, 122, 255, 0.65);
}
</style>
