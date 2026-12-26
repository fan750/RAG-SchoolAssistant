<script lang="ts">
import { isRecord } from "../../api/guards";
import type {
  EdgeDockSide,
  NextClassState,
  StudentBoardData,
  StudentCanvasTodoItem,
  StudentCourseSlot,
  StudentClassBanner,
  TodoUrgency,
} from "../../api/studentBoard";
import {
  type HudAppearance,
  detectDesktopApp,
  isHudAppearance,
  postNativeHudMessage,
  resolveNativeHudPoster,
} from "../../composables/useHudTheme";

export type HudSurfaceMode = "notch" | "edge-left" | "edge-right";
export { isHudAppearance };

export const HOVER_CLOSE_GRACE_MS = 160;
export const STALE_BOARD_THRESHOLD_MS = 20_000;
export const STATE1_PILL_WIDTH = 40;
export const STATE1_PILL_HEIGHT = 196;
export const STATE1_VERTICAL_MAX_CHARS = 7;
export const STATE2_PANEL_WIDTH = 516;
export const STATE2_PANEL_HEIGHT = 372;

const NATIVE_COMPACT_WIDTH = 68;
const NATIVE_COMPACT_HEIGHT = 228;
const NATIVE_EXPANDED_WIDTH = 560;
const NATIVE_EXPANDED_HEIGHT = 448;

export function isHudSurfaceMode(value: unknown): value is HudSurfaceMode {
  return value === "notch" || value === "edge-left" || value === "edge-right";
}

export { detectDesktopApp as isNativeDesktopHost };

export function resolveEdgeDockSide(
  mode: HudSurfaceMode | EdgeDockSide | undefined,
  fallback: EdgeDockSide = "edge-right",
): EdgeDockSide {
  if (mode === "edge-left") {
    return "edge-left";
  }
  if (mode === "edge-right") {
    return "edge-right";
  }
  return fallback;
}

export function resolveClassStateDotColor(state: NextClassState): string {
  switch (state) {
    case "in_progress":
      return "#3ddc84";
    case "upcoming":
      return "#0a84ff";
    case "syncing":
    case "unavailable":
      return "#98989d";
    case "done_today":
      return "#82aaff";
    case "auth_required":
      return "#ffd23f";
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}

export function resolveState1SpinePercent(banner: StudentClassBanner): number {
  if (banner.state === "in_progress") {
    const clamped = Math.max(0, Math.min(100, Math.round(banner.progressPercent)));
    return Math.max(28, clamped);
  }
  return 55;
}

function isPending(item: StudentCanvasTodoItem): boolean {
  return !item.submitted && item.submissionKnown !== false;
}

function hasUrgentAssignment(board: StudentBoardData): boolean {
  return board.canvasTodos.overdueCount > 0 ||
    board.canvasTodos.items.some(item => isPending(item) && item.urgency === "critical");
}

export function resolveHudGlowStops(
  board: StudentBoardData,
  isStreaming: boolean,
): readonly string[] {
  const classStop = resolveClassStateDotColor(board.currentOrNextClass.state);
  const soon = board.canvasTodos.items.some(item => isPending(item) && item.urgency === "high");
  const canvasStop = hasUrgentAssignment(board) ? "#ff453a"
    : soon ? "#ffd23f" : board.canvasTodos.status === "ok" ? "#6cd8ac" : "#98989d";
  return isStreaming ? ["#82aaff", classStop, canvasStop] : [classStop, canvasStop];
}

export function extractStartTimeToken(timeRange: string): string {
  const trimmed = timeRange.trim();
  const match = /^(\d{1,2}:\d{2})/u.exec(trimmed);
  if (match !== null && match[1] !== undefined) {
    return match[1];
  }
  return trimmed;
}

const classLabels: Record<NextClassState, string> = {
  upcoming: "下节课",
  in_progress: "正在上课",
  done_today: "今日无排课",
  syncing: "课表同步中",
  unavailable: "课表暂不可用",
  auth_required: "同济统一认证",
};

export function formatState1VerticalCourse(banner: StudentClassBanner): string {
  if (banner.state !== "in_progress" && banner.state !== "upcoming") {
    return classLabels[banner.state];
  }
  const name = banner.courseName.replace(/(?:\s*[（(][^（）()]*[）)])+\s*$/u, "").replace(/\s+/gu, "");
  return Array.from(name || classLabels[banner.state]).slice(0, STATE1_VERTICAL_MAX_CHARS).join("");
}

export function formatState1MicroBadge(banner: StudentClassBanner): string {
  switch (banner.state) {
    case "in_progress":
      return banner.statusLabel.match(/剩\s*(\d+)\s*分钟/u)?.[1]?.concat("分") ?? "进行";
    case "upcoming":
      return extractStartTimeToken(banner.timeRange) || "待上";
    case "done_today":
      return "无课";
    case "auth_required":
      return "登录";
    case "syncing":
      return "稍候";
    case "unavailable":
      return "查看";
  }
}

const shanghaiClock = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

function deadlineTime(item: StudentCanvasTodoItem): string {
  if (item.dueLabel.includes("逾期")) return "逾期";
  const date = Date.parse(item.dueAt ?? "");
  return Number.isFinite(date) ? shanghaiClock.format(date) : "待交";
}

function compactCourseName(course: StudentCourseSlot, width: number): string {
  const short = course.shortName;
  if (short.length <= width) return short;
  // Retain the distinguishing term in related courses such as 计算机网络 and 计算机视觉.
  const name = course.courseName.replace(/^计算机(?=.{2})/u, "").replace(/(?:原理|概论|基础|导论)$/u, "") || short;
  if (name.length <= width) return name;
  return name.slice(0, width - 2) + name.slice(-2);
}

function parseNativeHoverExpanded(event: Event): boolean | null {
  if (!("detail" in event)) {
    return null;
  }
  const detail: unknown = event.detail;
  if (typeof detail === "boolean") {
    return detail;
  }
  if (isRecord(detail) && typeof detail["expanded"] === "boolean") {
    return detail["expanded"];
  }
  return null;
}

function formatWeekdayLabel(weekday: number): string {
  return `周${"一二三四五六日"[weekday - 1]}`;
}

function formatCardBalanceText(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0 || trimmed === "--") {
    return "--";
  }
  if (trimmed.startsWith("¥") || trimmed.startsWith("￥")) {
    return trimmed;
  }
  if (/^-?\d+(\.\d+)?$/u.test(trimmed)) {
    return `¥ ${trimmed}`;
  }
  return trimmed;
}

function formatDormReadout(electricityText: string, waterText: string): string {
  const rawElec = electricityText.trim();
  const rawWater = waterText.trim();
  const elecPart =
    rawElec.length === 0
      ? "电 --"
      : rawElec.startsWith("电")
        ? rawElec
        : `电 ${rawElec}`;
  const waterPart =
    rawWater.length === 0
      ? "水 --"
      : rawWater.startsWith("水")
        ? rawWater
        : `水 ${rawWater}`;
  return `${elecPart} · ${waterPart}`;
}

const urgencyColor: Record<TodoUrgency, string> = {
  critical: "text-danger-soft-foreground",
  high: "text-[var(--hud-amber-text)]",
  medium: "text-[var(--hud-blue-text)]",
  low: "text-muted",
};
</script>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

import {
  type YourtjHotItem,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { hudMiniCourseToneClass, workbenchCourseToneClass } from "../../composables/useCoursePalette";
import HudGlowLayer, {
  AGENT_HUD_ALERT_ACCENTS,
  AGENT_HUD_GLOW_DEFAULTS,
  type GlowAlertSpan,
  type GlowEffect,
  type GlowStyle,
} from "./HudGlowLayer.vue";

const DEFAULT_MINI_TIMETABLE_SECTIONS = 11;

const props = withDefaults(
  defineProps<{
    readonly studentBoard?: StudentBoardData | undefined;
    readonly mode?: HudSurfaceMode | undefined;
    readonly theme?: HudAppearance | undefined;
    readonly initialExpanded?: boolean | undefined;
    readonly delegateNativeBridge?: boolean | undefined;
  }>(),
  {
    studentBoard: undefined,
    mode: undefined,
    theme: "dark",
    initialExpanded: false,
    delegateNativeBridge: false,
  },
);

const emit = defineEmits<{
  "open-route": [path: string];
  "open-auth": [];
  "open-quick-ask": [question: string, contextLabel: string];
  "open-external": [url: string];
  "resize-native": [width: number, height: number, mode: HudSurfaceMode];
  "hover-change": [expanded: boolean];
  "start-drag": [];
  "drag-move": [clientY: number, deltaY: number];
  "change-mode": [mode: HudSurfaceMode];
  "keyboard-focus": [enabled: boolean];
}>();

const studentPrefs = useStudentPrefs();
const authStore = useAuthStore();

const internalBoard = ref<StudentBoardData>(createFallbackStudentBoard());
const internalBoardLoaded = ref<boolean>(false);
let lastInternalBoardFetchAt = 0;

const isPointerInside = ref<boolean>(false);
const isHovered = ref<boolean>(false);
const isManualPinned = ref<boolean>(props.initialExpanded === true);
const keyboardFocusActive = ref<boolean>(false);
const isHoveringDragGrip = ref<boolean>(false);
const glowPulseKey = ref<number>(props.initialExpanded === true ? 1 : 0);

const hoveredCourse = ref<StudentCourseSlot | null>(null);

const browserDragOffsetY = ref<number>(0);
const isBrowserDragging = ref<boolean>(false);
let didMoveDuringDrag = false;
let removeBrowserDragListeners: (() => void) | null = null;
let lastEmittedHoverExpanded: boolean = props.initialExpanded === true;

let hoverCloseTimer: ReturnType<typeof setTimeout> | null = null;
let boardFetchController: AbortController | null = null;

const edgeSide = computed<EdgeDockSide>(() =>
  resolveEdgeDockSide(props.mode, studentPrefs.prefs.value.edgeSide),
);

const resolvedTheme = computed<HudAppearance>(() => props.theme ?? "dark");

const board = computed<StudentBoardData>(
  () => props.studentBoard ?? internalBoard.value,
);

const isBoardAuthenticated = computed<boolean>(
  () =>
    board.value.authState.authenticated ||
    board.value.authState.tongjiConnected ||
    authStore.isAuthenticated.value,
);

const isExpanded = computed<boolean>(
  () => isHovered.value || isManualPinned.value,
);

const classBanner = computed<StudentClassBanner>(() => board.value.currentOrNextClass);

const signedOut = computed(() =>
  !isBoardAuthenticated.value && !board.value.isDemoData && classBanner.value.state === "auth_required",
);

const canvasItems = computed(() => {
  const items = board.value.canvasTodos.items;
  const pending = items.filter(isPending);
  const unknown = items.filter(item => !item.submitted && item.submissionKnown === false);
  return [...pending, ...unknown];
});

const urgentAssignment = computed(() => {
  if (classBanner.value.state !== "done_today") return;
  const urgent = canvasItems.value.filter(item => isPending(item) && item.urgency === "critical");
  return urgent.find(item => !item.dueLabel.includes("逾期")) ?? urgent[0];
});

const statusDotHex = computed(() => urgentAssignment.value
  ? "#ff6961" : resolveClassStateDotColor(classBanner.value.state));

const isStatusPulsing = computed<boolean>(
  () => classBanner.value.state === "in_progress",
);

const glowEnabled = computed<boolean>(() => studentPrefs.prefs.value.glowEnabled);
const glowStyle = computed<GlowStyle>(() => studentPrefs.prefs.value.glowStyle);
const glowEffect = computed<GlowEffect>(() => studentPrefs.prefs.value.glowEffect);

const glowStops = computed<readonly string[]>(() =>
  resolveHudGlowStops(board.value, false),
);

const hasOverdueCanvasAlert = computed(() => hasUrgentAssignment(board.value));

const glowAlertColor = computed<string>(() =>
  hasOverdueCanvasAlert.value
    ? AGENT_HUD_ALERT_ACCENTS.warning
    : AGENT_HUD_ALERT_ACCENTS.calm,
);

const glowAlertSpan = computed<GlowAlertSpan | null>(() => {
  const count = Math.max(1, glowStops.value.length);
  if (hasOverdueCanvasAlert.value && count >= 2) {
    return { from: (count - 1) / count, to: 1, feather: 0.15 / count };
  }
  return null;
});

const dockedShoulderStyles = computed<readonly Record<string, string>[]>(() => {
  const flare = AGENT_HUD_GLOW_DEFAULTS.dockedFlare;
  const fill = "var(--surface)";
  if (edgeSide.value === "edge-left") {
    return [
      {
        position: "absolute",
        width: `${flare}px`,
        height: `${flare}px`,
        top: `${-flare}px`,
        left: "0px",
        pointerEvents: "none",
        background: `radial-gradient(circle at 100% 0%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
      },
      {
        position: "absolute",
        width: `${flare}px`,
        height: `${flare}px`,
        bottom: `${-flare}px`,
        left: "0px",
        pointerEvents: "none",
        background: `radial-gradient(circle at 100% 100%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
      },
    ];
  }
  return [
    {
      position: "absolute",
      width: `${flare}px`,
      height: `${flare}px`,
      top: `${-flare}px`,
      right: "0px",
      pointerEvents: "none",
      background: `radial-gradient(circle at 0% 0%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
    },
    {
      position: "absolute",
      width: `${flare}px`,
      height: `${flare}px`,
      bottom: `${-flare}px`,
      right: "0px",
      pointerEvents: "none",
      background: `radial-gradient(circle at 0% 100%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
    },
  ];
});

const isStripGlowActive = computed(() => isStatusPulsing.value || hasOverdueCanvasAlert.value);

const state1VerticalCourseText = computed(() => {
  const task = urgentAssignment.value;
  if (!task) return formatState1VerticalCourse(classBanner.value);
  const course = task.courseName.split(/\s+\d{5,}/u)[0] ?? task.courseName;
  return `${course.slice(0, 5)}作业`;
});

const state1MicroBadgeText = computed(() => urgentAssignment.value
  ? deadlineTime(urgentAssignment.value) : formatState1MicroBadge(classBanner.value));

const classHeading = computed(() => {
  const c = classBanner.value;
  if (urgentAssignment.value) return urgentAssignment.value.title;
  return c.state === "in_progress" || c.state === "upcoming" ? c.courseName : classLabels[c.state];
});

const classDetail = computed(() => {
  const task = urgentAssignment.value;
  if (task) return [task.courseName, task.dueLabel.replace(deadlineTime(task), "").trim()].filter(Boolean).join(" · ");
  const c = classBanner.value;
  if (c.state === "done_today") return c.timeRange;
  if (c.state !== "in_progress" && c.state !== "upcoming") return "";
  return [c.room, c.campus, c.sectionLabel].filter(Boolean).join(" · ");
});

const bannerClock = computed(() => {
  if (urgentAssignment.value) return deadlineTime(urgentAssignment.value);
  const c = classBanner.value;
  return c.state === "upcoming" || c.state === "in_progress" ? extractStartTimeToken(c.timeRange) : "";
});

const bannerLabel = computed(() => {
  const task = urgentAssignment.value;
  if (task) return task.dueLabel.includes("逾期") ? "待交" : "截止";
  return classLabels[classBanner.value.state];
});

const bannerDescription = computed(() =>
  [bannerClock.value, classHeading.value, classDetail.value].filter(Boolean).join(" · "),
);

function openBanner(): void {
  const task = urgentAssignment.value;
  if (task) return handleCanvasItemClick(task);
  if (classBanner.value.state === "auth_required") return handleOpenAuth();
  const slots = board.value.weekTimetable.courses;
  const selected = slots.find(c => c.isCurrent) ?? slots.find(c => c.isNext);
  handleOpenRoute(selected ? `/workbench?course=${encodeURIComponent(selected.id)}` : "/workbench");
}

const state1SpineStyle = computed<Record<string, string>>(() => {
  const heightPct = resolveState1SpinePercent(classBanner.value);
  return {
    height: `${heightPct}%`,
    backgroundColor: statusDotHex.value,
    boxShadow: `0 0 10px ${statusDotHex.value}`,
  };
});

const state1StatusDotStyle = computed<Record<string, string>>(() => ({
  backgroundColor: statusDotHex.value,
  boxShadow: `0 0 0 2.5px ${statusDotHex.value}2e, 0 0 8px ${statusDotHex.value}99`,
}));

const state1VerticalTextStyle: Readonly<Record<string, string>> = {
  writingMode: "vertical-rl",
  textOrientation: "upright",
  letterSpacing: "0.08em",
};

const state2ModuleEntranceClass = computed<string>(() =>
  isExpanded.value
    ? "hud-inner-visible"
    : edgeSide.value === "edge-left"
      ? "hud-inner-hidden-left"
      : "hud-inner-hidden-right",
);

const state2WeekHeader = computed<string>(() => {
  const weekNum = board.value.weekTimetable.weekNumber;
  const weekday = formatWeekdayLabel(board.value.weekTimetable.todayWeekday);
  return `第 ${weekNum} 周 · ${weekday}`;
});

const timetableColumns = computed(() =>
  `16px repeat(${visibleWeekdays.value.length}, minmax(0, 1fr))`,
);

const hasWeekendCourses = computed<boolean>(() =>
  board.value.weekTimetable.courses.some((course) => course.weekday >= 6),
);

const visibleWeekdays = computed<readonly number[]>(() =>
  hasWeekendCourses.value ? [1, 2, 3, 4, 5, 6, 7] : [1, 2, 3, 4, 5],
);

const timetableHeaderDetail = computed<string>(() => {
  const hovered = hoveredCourse.value;
  if (hovered === null) {
    return state2WeekHeader.value;
  }
  const secLabel =
    hovered.startSection === hovered.endSection
      ? `第${hovered.startSection}节`
      : `${hovered.startSection}-${hovered.endSection}节`;
  const room = hovered.room.trim();
  return room.length > 0
    ? `${hovered.courseName} · ${secLabel} · ${room}`
    : `${hovered.courseName} · ${secLabel}`;
});

const cappedYourtjHot = computed(() => board.value.yourtjHot.items.slice(0, 3));

const cappedCanvasTodos = computed(() =>
  canvasItems.value.slice(0, cappedYourtjHot.value.length ? 3 : 5),
);

const canvasStatus = computed(() => {
  const todos = board.value.canvasTodos;
  const source = board.value.sources?.canvas;
  if (todos.status === "login_required") return "待登录";
  if (todos.status === "syncing" || source?.refreshing) return "同步中";
  if (todos.status === "unavailable" || source?.status === "unavailable") return "暂不可用";
  if (todos.status === "partial") return "部分同步";
  if (todos.status !== "ok") return "待同步";
  if (todos.totalPending > 0) return `${todos.totalPending} 项`;
  if (canvasItems.value.length) return "提交待核实";
  return todos.overdueKnown === false ? "近期无待交作业，逾期待核实" : "";
});

const formattedCardBalance = computed<string>(() =>
  formatCardBalanceText(board.value.cardBalance.balanceText),
);

const isDormUnconfigured = computed<boolean>(
  () => board.value.dormBalance.status === "unconfigured",
);

const formattedDormBalance = computed<string>(() =>
  formatDormReadout(
    board.value.dormBalance.electricityText,
    board.value.dormBalance.waterText,
  ),
);

const rootTransformStyle = computed<Record<string, string>>(() => {
  if (browserDragOffsetY.value === 0) {
    return {};
  }
  return {
    transform: `translate3d(0, ${browserDragOffsetY.value}px, 0)`,
  };
});

interface PlacedMiniCourse {
  readonly course: StudentCourseSlot;
  readonly title: string;
  readonly columnIndex: number;
  readonly startRow: number;
  readonly endRowExclusive: number;
  readonly sectionSpanLabel: string;
}

const miniTimetableTotalSections = computed<number>(() => {
  const maxEnd = board.value.weekTimetable.courses.reduce(
    (acc, slot) => Math.max(acc, slot.endSection),
    DEFAULT_MINI_TIMETABLE_SECTIONS,
  );
  return Math.min(12, Math.max(DEFAULT_MINI_TIMETABLE_SECTIONS, maxEnd));
});

const miniTimetableSectionNumbers = computed<readonly number[]>(() =>
  Array.from({ length: miniTimetableTotalSections.value }, (_, idx) => idx + 1),
);

const placedMiniCourses = computed<readonly PlacedMiniCourse[]>(() => {
  const weekdays = visibleWeekdays.value;
  const maxSec = miniTimetableTotalSections.value;
  const placed: PlacedMiniCourse[] = [];
  for (const slot of board.value.weekTimetable.courses) {
    const colIdx = weekdays.indexOf(slot.weekday);
    if (colIdx < 0) {
      continue;
    }
    const startSec = Math.max(1, Math.min(maxSec, Math.round(slot.startSection)));
    const endSec = Math.max(startSec, Math.min(maxSec, Math.round(slot.endSection)));
    placed.push({
      course: slot,
      title: compactCourseName(slot, (hasWeekendCourses.value ? 2 : 4) * (endSec > startSec ? 2 : 1)),
      columnIndex: colIdx + 2,
      startRow: startSec,
      endRowExclusive: endSec + 1,
      sectionSpanLabel: startSec === endSec ? `${startSec}` : `${startSec}-${endSec}`,
    });
  }
  return placed;
});

function resolveCourseCellClasses(slot: StudentCourseSlot): string {
  if (slot.isCurrent) {
    return "bg-success-soft text-success-soft-foreground font-semibold";
  }
  if (slot.isNext) {
    return "bg-accent-soft text-accent-soft-foreground font-semibold";
  }
  return resolvedTheme.value === "dark" ? hudMiniCourseToneClass(slot.courseName) : workbenchCourseToneClass(slot.courseName);
}

function triggerGlowPulse(): void {
  glowPulseKey.value += 1;
}

function emitHoverChangeIfNeeded(expanded: boolean): void {
  if (lastEmittedHoverExpanded === expanded) {
    return;
  }
  lastEmittedHoverExpanded = expanded;
  emit("hover-change", expanded);
}

function clearHoverCloseTimer(): void {
  if (hoverCloseTimer !== null) {
    clearTimeout(hoverCloseTimer);
    hoverCloseTimer = null;
  }
}

function scheduleHoverClose(): void {
  if (detectDesktopApp()) {
    return;
  }
  clearHoverCloseTimer();
  hoverCloseTimer = setTimeout(() => {
    hoverCloseTimer = null;
    if (!isPointerInside.value) {
      isHovered.value = false;
      isManualPinned.value = false;
      hoveredCourse.value = null;
    }
  }, HOVER_CLOSE_GRACE_MS);
}

function handlePillMouseEnter(): void {
  isPointerInside.value = true;
  clearHoverCloseTimer();
  if (detectDesktopApp() || isBrowserDragging.value || isHoveringDragGrip.value) {
    return;
  }
  refreshInternalBoardIfStale();
  const wasExpanded = isExpanded.value;
  isHovered.value = true;
  if (!wasExpanded) {
    triggerGlowPulse();
  }
}

function handleGripMouseEnter(): void {
  clearHoverCloseTimer();
  isPointerInside.value = true;
  isHoveringDragGrip.value = true;
}

function handleGripMouseLeave(): void {
  isHoveringDragGrip.value = false;
}

function handlePanelMouseEnter(): void {
  isPointerInside.value = true;
  clearHoverCloseTimer();
  if (detectDesktopApp()) {
    return;
  }
  isHovered.value = true;
}

function handleSurfaceMouseLeave(): void {
  isPointerInside.value = false;
  isHoveringDragGrip.value = false;
  if (detectDesktopApp()) {
    return;
  }
  scheduleHoverClose();
}

function handlePillClick(): void {
  if (didMoveDuringDrag) {
    didMoveDuringDrag = false;
    return;
  }
  openBanner();
}

function collapseImmediately(forceEmitHoverFalse: boolean): void {
  clearHoverCloseTimer();
  isPointerInside.value = false;
  isHoveringDragGrip.value = false;
  isManualPinned.value = false;
  isHovered.value = false;
  hoveredCourse.value = null;
  keyboardFocusActive.value = false;
  emit("keyboard-focus", false);
  if (forceEmitHoverFalse) {
    lastEmittedHoverExpanded = false;
    emit("hover-change", false);
  }
}

function handleNativeHoverEvent(event: Event): void {
  const nextExpanded = parseNativeHoverExpanded(event);
  if (nextExpanded === null) {
    return;
  }
  if (nextExpanded) {
    clearHoverCloseTimer();
    isPointerInside.value = true;
    isHovered.value = true;
    triggerGlowPulse();
    refreshInternalBoardIfStale();
    return;
  }
  collapseImmediately(false);
}

function teardownBrowserDrag(): void {
  if (removeBrowserDragListeners !== null) {
    removeBrowserDragListeners();
    removeBrowserDragListeners = null;
  }
  isBrowserDragging.value = false;
}

function handlePillMouseDown(event: MouseEvent): void {
  if (event.button !== 0) {
    return;
  }
  didMoveDuringDrag = false;
  emit("start-drag");

  const handledByNative = props.delegateNativeBridge
    ? resolveNativeHudPoster() !== null
    : postNativeHudMessage({ action: "startOverlayDrag" });
  if (handledByNative || detectDesktopApp()) return;

  teardownBrowserDrag();
  const originClientY = event.clientY;
  const startOffsetY = browserDragOffsetY.value;

  const onMouseMove = (moveEvent: MouseEvent): void => {
    const deltaY = moveEvent.clientY - originClientY;
    if (!didMoveDuringDrag && Math.abs(deltaY) < 3) {
      return;
    }
    didMoveDuringDrag = true;
    isBrowserDragging.value = true;
    clearHoverCloseTimer();
    const maxOffset =
      typeof window !== "undefined" && window.innerHeight > 120
        ? Math.round(window.innerHeight * 0.42)
        : 320;
    const clampedOffset = Math.max(
      -maxOffset,
      Math.min(maxOffset, Math.round(startOffsetY + deltaY)),
    );
    browserDragOffsetY.value = clampedOffset;
    emit("drag-move", moveEvent.clientY, deltaY);
  };

  const onMouseUp = (): void => {
    teardownBrowserDrag();
  };

  window.addEventListener("mousemove", onMouseMove);
  window.addEventListener("mouseup", onMouseUp);
  removeBrowserDragListeners = () => {
    window.removeEventListener("mousemove", onMouseMove);
    window.removeEventListener("mouseup", onMouseUp);
  };
}

function setNativeKeyboardFocus(enabled: boolean): void {
  if (keyboardFocusActive.value === enabled) {
    return;
  }
  keyboardFocusActive.value = enabled;
  emit("keyboard-focus", enabled);
}

function handleEscapeCollapse(): void {
  collapseImmediately(false);
}

function handleOpenRoute(path: string): void {
  if (detectDesktopApp()) {
    collapseImmediately(true);
  } else {
    setNativeKeyboardFocus(false);
  }
  emit("open-route", path);
}

function handleOpenAuth(): void {
  if (detectDesktopApp()) {
    collapseImmediately(true);
  } else {
    setNativeKeyboardFocus(false);
  }
  emit("open-auth");
}

function handleOpenExternal(url: string): void {
  const trimmed = url.trim();
  if (trimmed.startsWith("https://") || trimmed.startsWith("http://")) {
    emit("open-external", trimmed);
  }
}

function handleCanvasItemClick(item: StudentCanvasTodoItem): void {
  handleOpenRoute(`/workbench?assignment=${encodeURIComponent(item.id)}`);
}

function handleYourtjItemClick(item: YourtjHotItem): void {
  if (item.url.startsWith("https://") || item.url.startsWith("http://")) {
    handleOpenExternal(item.url);
    return;
  }
  handleOpenRoute("/workbench");
}

async function loadInternalStudentBoard(): Promise<void> {
  if (props.studentBoard !== undefined) {
    return;
  }
  if (boardFetchController !== null) {
    boardFetchController.abort();
  }
  const controller = new AbortController();
  boardFetchController = controller;
  lastInternalBoardFetchAt = Date.now();

  const p = studentPrefs.prefs.value;
  const result = await fetchStudentBoard(
    {
      demo: p.demoMode,
      dormCampus: p.dormCampus,
      dormBuilding: p.dormBuilding,
      dormFloor: p.dormFloor,
      dormRoom: p.dormRoom,
    },
    { signal: controller.signal },
  );
  if (!controller.signal.aborted && result.ok) {
    internalBoard.value = result.value;
    internalBoardLoaded.value = true;
    lastInternalBoardFetchAt = Date.now();
    if (!result.value.isDemoData) {
      authStore.syncSitesFromBoard(
        result.value.authState.sites,
        result.value.authState.authenticated,
      );
    }
  }
}

function refreshInternalBoardIfStale(): void {
  if (props.studentBoard !== undefined) {
    return;
  }
  if (
    !internalBoardLoaded.value ||
    Date.now() - lastInternalBoardFetchAt >= STALE_BOARD_THRESHOLD_MS
  ) {
    void loadInternalStudentBoard();
  }
}

function handleAuthSucceededEvent(): void {
  if (props.studentBoard === undefined) {
    void loadInternalStudentBoard();
  }
}

watch(
  isExpanded,
  (expanded, previousExpanded) => {
    const width = expanded ? NATIVE_EXPANDED_WIDTH : NATIVE_COMPACT_WIDTH;
    const height = expanded ? NATIVE_EXPANDED_HEIGHT : NATIVE_COMPACT_HEIGHT;
    emit("resize-native", width, height, edgeSide.value);

    if (previousExpanded !== undefined && expanded !== previousExpanded) {
      emitHoverChangeIfNeeded(expanded);
      if (!expanded) {
        setNativeKeyboardFocus(false);
      }
    }
  },
  { immediate: true },
);

watch(
  [
    () => props.studentBoard === undefined,
    () => studentPrefs.prefs.value.demoMode,
    () => studentPrefs.prefs.value.dormCampus,
    () => studentPrefs.prefs.value.dormBuilding,
    () => studentPrefs.prefs.value.dormFloor,
    () => studentPrefs.prefs.value.dormRoom,
    () => authStore.authVersion.value,
  ],
  ([needsSelfFetch]) => {
    if (needsSelfFetch) {
      void loadInternalStudentBoard();
    }
  },
);

onMounted(() => {
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:native-hover", handleNativeHoverEvent);
    window.addEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  if (props.studentBoard === undefined) {
    void loadInternalStudentBoard();
  }
});

onUnmounted(() => {
  clearHoverCloseTimer();
  teardownBrowserDrag();
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:native-hover", handleNativeHoverEvent);
    window.removeEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  if (boardFetchController !== null) {
    boardFetchController.abort();
    boardFetchController = null;
  }
});
</script>

<template>
  <div
    data-testid="hud-edge-root"
    :data-theme="resolvedTheme"
    :class="resolvedTheme"
    :data-hud-theme="resolvedTheme"
    :data-edge-side="edgeSide"
    :data-expanded="isExpanded ? 'true' : 'false'"
    :data-class-state="classBanner.state"
    :style="rootTransformStyle"
    class="hud-edge-root text-foreground relative h-[448px] w-[560px] shrink-0 overflow-visible select-none pointer-events-none"
    @mouseleave="handleSurfaceMouseLeave"
    @keydown.escape="handleEscapeCollapse"
  >
    <!-- One grip stays put across both surfaces. Its bounds match the native hover exclusion. -->
    <span
      data-testid="hud-state1-drag-grip"
      aria-hidden="true"
      title="拖动浮窗"
      class="pointer-events-auto absolute top-[128px] z-20 grid h-6 w-10 cursor-grab grid-cols-3 place-content-center gap-[3px] text-muted transition-colors hover:text-foreground active:cursor-grabbing"
      :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'"
      style="grid-template-columns: repeat(3, 2.5px)"
      @mouseenter="handleGripMouseEnter"
      @mouseleave="handleGripMouseLeave"
      @mousedown.prevent="handlePillMouseDown"
    >
      <span v-for="dot in 6" :key="dot" class="size-[2.5px] rounded-full bg-current" />
    </span>
    <div
      data-testid="hud-state1-shell"
      :data-visible="!isExpanded ? 'true' : 'false'"
      :aria-hidden="isExpanded ? 'true' : 'false'"
      class="hud-state1-shell absolute top-1/2 flex shrink-0 items-center overflow-visible"
      :class="[
        edgeSide === 'edge-left'
          ? 'left-0 justify-start hud-origin-left hud-state1-edge-left'
          : 'right-0 justify-end hud-origin-right hud-state1-edge-right',
        !isExpanded ? 'hud-state1-visible' : 'hud-state1-hidden',
      ]"
    >
      <HudGlowLayer
        v-if="glowEnabled"
        :edge-side="edgeSide"
        variant="strip"
        :width="STATE1_PILL_WIDTH"
        :height="STATE1_PILL_HEIGHT"
        :radius="16"
        :flare="AGENT_HUD_GLOW_DEFAULTS.dockedFlare"
        :attached="true"
        :glow-style="glowStyle"
        :glow-effect="glowEffect"
        :stops="glowStops"
        :active="isStripGlowActive"
        :paused="isExpanded"
        :pulse-key="glowPulseKey"
        :alert-color="glowAlertColor"
        :alert-warning="hasOverdueCanvasAlert"
        :alert-span="glowAlertSpan"
      />

      <!-- AgentHUD DOCKED_FLARE (8px) concave screen-edge contact shoulders -->
      <span
        v-for="(shoulderStyle, shoulderIdx) in dockedShoulderStyles"
        :key="`shoulder-${shoulderIdx}`"
        data-testid="hud-state1-shoulder"
        aria-hidden="true"
        class="z-10"
        :style="shoulderStyle"
      />

      <div
        data-testid="hud-state1-pill"
        role="button"
        :tabindex="isExpanded ? -1 : 0"
        :aria-label="bannerDescription"
        class="hud-state1-pill hud-obsidian-strip relative z-10 w-[40px] h-[196px] shrink-0 overflow-hidden shadow-[0_10px_28px_rgba(0,0,0,0.48)] flex flex-col items-center justify-between pt-7 pb-3 px-0.5 cursor-pointer hover:brightness-110 active:scale-[0.985] transition-[filter,transform] duration-150"
        :class="
          edgeSide === 'edge-left'
            ? 'rounded-r-[16px] hud-origin-left'
            : 'rounded-l-[16px] hud-origin-right'
        "
        @mouseenter="handlePillMouseEnter"
        @mousedown="handlePillMouseDown"
        @click="handlePillClick"
        @keydown.enter.prevent="handlePillClick"
        @keydown.space.prevent="handlePillClick"
      >
        <!-- Luminous Screen-Edge Energy Spine (2.5px flush docked accent bar) -->
        <span
          data-testid="hud-state1-energy-spine"
          aria-hidden="true"
          class="pointer-events-none absolute inset-y-0 my-auto w-[2.5px] rounded-full transition-[height,background-color] duration-300"
          :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'"
          :style="state1SpineStyle"
        />

        <div class="flex shrink-0 items-center">
          <span
            data-testid="hud-state1-status-dot"
            :data-state="classBanner.state"
            aria-hidden="true"
            class="h-[8px] w-[8px] shrink-0 rounded-full"
            :class="isStatusPulsing ? 'hud-status-dot-pulse' : ''"
            :style="state1StatusDotStyle"
          />
        </div>

        <div
          data-testid="hud-state1-course-name"
          class="hud-vertical-upright text-[13px] font-semibold text-foreground leading-none flex-1 flex items-center justify-center overflow-hidden py-1"
          :style="state1VerticalTextStyle"
        >
          {{ state1VerticalCourseText }}
        </div>

        <span
          data-testid="hud-state1-course-detail"
          class="hud-tabular shrink-0 whitespace-nowrap text-[10.5px] font-semibold leading-none tracking-tight"
          :class="urgentAssignment ? 'text-danger-soft-foreground' : 'text-foreground'"
        >
          {{ state1MicroBadgeText }}
        </span>
      </div>
    </div>

    <div
      data-testid="hud-state2-shell"
      :data-visible="isExpanded ? 'true' : 'false'"
      :aria-hidden="!isExpanded ? 'true' : 'false'"
      class="hud-state2-shell absolute top-1/2 flex shrink-0 items-center overflow-visible"
      :class="[
        edgeSide === 'edge-left'
          ? 'left-0 justify-start hud-origin-left hud-shell-edge-left'
          : 'right-0 justify-end hud-origin-right hud-shell-edge-right',
        isExpanded ? 'hud-state2-visible' : 'hud-state2-hidden',
      ]"
    >
      <HudGlowLayer
        v-if="glowEnabled"
        :edge-side="edgeSide"
        variant="panel"
        :width="STATE2_PANEL_WIDTH"
        :height="STATE2_PANEL_HEIGHT"
        :radius="16"
        :flare="0"
        :attached="true"
        :glow-style="glowStyle"
        :glow-effect="glowEffect"
        :stops="glowStops"
        :active="isStripGlowActive"
        :paused="!isExpanded"
        :pulse-key="glowPulseKey"
        :alert-color="glowAlertColor"
        :alert-warning="hasOverdueCanvasAlert"
        :alert-span="glowAlertSpan"
      />

      <section
        data-testid="hud-state2-panel"
        :data-visible="isExpanded ? 'true' : 'false'"
        aria-label="同济边栏悬浮速览面板"
        class="hud-state2-panel hud-obsidian-panel relative z-10 h-[372px] w-[516px] shrink-0 overflow-hidden"
        :class="edgeSide === 'edge-left'
          ? 'rounded-r-[16px] hud-origin-left pl-10'
          : 'rounded-l-[16px] hud-origin-right pr-10'"
        @mouseenter="handlePanelMouseEnter"
        @mouseleave="handleSurfaceMouseLeave"
      >
        <div
          class="absolute inset-y-0 flex w-10 flex-col items-center gap-1 bg-surface pt-2"
          :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'"
        >
          <button
            type="button"
            data-testid="hud-state2-expand-btn"
            class="hud-tool"
            aria-label="打开工作台"
            title="打开工作台"
            @click="handleOpenRoute('/workbench')"
          >
            <MagpieIcon name="open" :size="15" />
          </button>
          <button
            type="button"
            data-testid="hud-state2-settings-btn"
            class="hud-tool"
            aria-label="打开设置"
            title="设置"
            @click="handleOpenRoute('/settings')"
          >
            <MagpieIcon name="settings" :size="15" />
          </button>
        </div>

        <div class="grid h-full grid-rows-[50px_1fr_36px] gap-2 px-3 py-2">
          <header
            data-testid="hud-state2-topbar"
            class="hud-stagger-0 flex items-center gap-2"
            :class="state2ModuleEntranceClass"
          >
            <button
              v-if="!signedOut"
              type="button"
              data-testid="hud-state2-class-pill"
              class="magpie-panel-row flex min-w-0 flex-1 cursor-pointer items-center gap-3 px-1.5 py-1 text-left"
              :aria-label="bannerDescription"
              @click="openBanner"
            >
              <span v-if="bannerClock" class="flex shrink-0 flex-col text-center">
                <span class="hud-tabular text-[17px] font-semibold leading-tight" :style="{ color: statusDotHex }">
                  {{ bannerClock }}
                </span>
                <span class="text-[10px] text-muted">{{ bannerLabel }}</span>
              </span>
              <span class="min-w-0">
                <span class="block truncate text-[15px] font-semibold leading-5">{{ classHeading }}</span>
                <span v-if="classDetail" class="block truncate text-[12px] font-medium leading-[18px] text-[var(--hud-ink-2)]">
                  {{ classDetail }}
                </span>
              </span>
            </button>
            <span v-else data-testid="hud-state2-class-pill" class="flex-1 pl-1 text-[15px] font-semibold">课表与 Canvas 作业</span>
            <span v-if="board.isDemoData" data-testid="hud-state2-demo-pill" class="text-[10px] text-muted">演示</span>
            <button
              v-if="signedOut"
              type="button"
              data-testid="hud-state2-auth-btn"
              class="cursor-pointer rounded-lg bg-accent-soft px-3 py-1.5 text-xs font-medium text-accent-soft-foreground"
              @click="handleOpenAuth"
            >
              同济认证
            </button>
          </header>

          <div
            data-testid="hud-state2-bento-grid"
            class="grid min-h-0 gap-3"
            :class="signedOut ? 'grid-cols-1' : 'grid-cols-[236px_minmax(0,1fr)]'"
          >
            <div
              v-if="!signedOut"
              data-testid="hud-module-timetable"
              class="hud-stagger-1 relative flex min-h-0 flex-col overflow-hidden"
              :class="state2ModuleEntranceClass"
            >
              <div class="flex h-6 shrink-0 items-center justify-between gap-2 px-1">
                <span v-if="!hoveredCourse" class="text-[12px] font-semibold">周课表</span>
                <span
                  data-testid="hud-timetable-hover-detail"
                  class="hud-tabular min-w-0 truncate text-[11px]"
                  :class="hoveredCourse ? 'text-foreground' : 'text-muted'"
                >
                  <span v-if="!hoveredCourse" data-testid="hud-state2-week-label">{{ state2WeekHeader }}</span>
                  <template v-else>{{ timetableHeaderDetail }}</template>
                </span>
              </div>
              <div
                class="grid h-5 shrink-0 items-center gap-x-[3px] text-center text-[10px] text-muted"
                :style="{ gridTemplateColumns: timetableColumns }"
              >
                <span aria-hidden="true" />
                <span
                  v-for="wd in visibleWeekdays"
                  :key="wd"
                  :data-today="wd === board.weekTimetable.todayWeekday"
                  :class="{ 'font-semibold text-accent-soft-foreground': wd === board.weekTimetable.todayWeekday }"
                >
                  {{ hasWeekendCourses ? formatWeekdayLabel(wd).slice(1) : formatWeekdayLabel(wd) }}
                </span>
              </div>
              <div
                data-testid="hud-timetable-section-grid"
                class="grid min-h-0 flex-1 gap-x-[3px] gap-y-[1px] overflow-hidden"
                :style="{
                  gridTemplateColumns: timetableColumns,
                  gridTemplateRows: `repeat(${miniTimetableTotalSections}, minmax(0, 1fr))`,
                }"
              >
                <div
                  v-for="(wd, wdIdx) in visibleWeekdays"
                  :key="`mini-col-${wd}`"
                  aria-hidden="true"
                  class="min-h-0 min-w-0 rounded-md"
                  :class="wd === board.weekTimetable.todayWeekday ? 'bg-accent/8' : 'bg-foreground/4'"
                  :style="{ gridColumn: wdIdx + 2, gridRow: `1 / span ${miniTimetableTotalSections}` }"
                />
                <span
                  v-for="sec in miniTimetableSectionNumbers"
                  :key="sec"
                  class="hud-tabular flex items-center justify-center text-[9px] leading-none text-muted"
                  :style="{ gridColumn: 1, gridRow: sec }"
                >
                  {{ sec }}
                </span>
                <button
                  v-for="item in placedMiniCourses"
                  :key="item.course.id"
                  type="button"
                  data-testid="hud-timetable-course-cell"
                  :data-course-id="item.course.id"
                  :data-start-section="item.startRow"
                  :data-end-section="item.endRowExclusive - 1"
                  :data-course-current="item.course.isCurrent"
                  :data-course-next="item.course.isNext"
                  :aria-label="[item.course.courseName, item.course.timeRange, item.course.room].filter(Boolean).join(' · ')"
                  class="relative z-10 flex min-h-0 min-w-0 cursor-pointer flex-col items-center justify-center overflow-hidden rounded-md text-center font-medium transition-colors"
                  :class="resolveCourseCellClasses(item.course)"
                  :style="{ gridColumn: item.columnIndex, gridRow: `${item.startRow} / ${item.endRowExclusive}` }"
                  @mouseenter="hoveredCourse = item.course"
                  @mouseleave="hoveredCourse = null"
                  @focus="hoveredCourse = item.course"
                  @blur="hoveredCourse = null"
                  @click="handleOpenRoute(`/workbench?course=${encodeURIComponent(item.course.id)}`)"
                >
                  <span class="max-w-full break-all text-[10px] leading-3">
                    {{ item.title }}
                  </span>
                  <span
                    v-if="item.endRowExclusive - item.startRow >= 3"
                    class="hud-tabular mt-0.5 whitespace-nowrap text-[9px] leading-none opacity-80"
                  >
                    {{ item.sectionSpanLabel }}{{ hasWeekendCourses ? "" : "节" }}
                  </span>
                </button>
              </div>
              <div
                v-if="!placedMiniCourses.length"
                class="absolute inset-x-0 bottom-0 top-6 flex items-center justify-center rounded-lg bg-surface text-[12px] text-muted"
              >
                <button
                  v-if="classBanner.state === 'auth_required'"
                  type="button"
                  data-testid="hud-timetable-auth-cta"
                  class="cursor-pointer text-accent-soft-foreground"
                  @click="handleOpenAuth"
                >登录查看课表</button>
                <span v-else>{{ classBanner.state === "done_today" ? "本周无课" : classLabels[classBanner.state] }}</span>
              </div>
            </div>

            <div
              class="hud-stagger-2 flex min-h-0 flex-col gap-2 overflow-hidden"
              :class="state2ModuleEntranceClass"
            >
              <div v-if="!signedOut" data-testid="hud-module-canvas" class="min-h-0 flex-1 overflow-hidden">
                <button
                  type="button"
                  class="magpie-panel-row flex h-6 w-full cursor-pointer items-center justify-between px-1"
                  @click="board.canvasTodos.status === 'login_required' ? handleOpenAuth() : handleOpenRoute('/workbench?canvas=pending')"
                >
                  <span class="text-[12px] font-semibold">Canvas 作业</span>
                  <span
                    v-if="canvasStatus && cappedCanvasTodos.length"
                    data-testid="hud-canvas-pending-pill"
                    class="hud-tabular text-[11px] text-muted"
                  >{{ canvasStatus }}</span>
                </button>
                <template v-if="cappedCanvasTodos.length">
                  <button
                    v-for="todo in cappedCanvasTodos"
                    :key="todo.id"
                    type="button"
                    data-testid="hud-canvas-todo-row"
                    class="magpie-panel-row flex h-[40px] w-full cursor-pointer flex-col justify-center overflow-hidden px-1 text-left"
                    :title="todo.title"
                    @click="handleCanvasItemClick(todo)"
                  >
                    <span class="block w-full truncate text-[12px] font-medium leading-[17px]">{{ todo.title }}</span>
                    <span class="flex w-full items-center justify-between gap-2 text-[10.5px] leading-4 text-muted">
                      <span class="min-w-0 truncate">{{ todo.courseName }}</span>
                      <span
                        class="hud-tabular shrink-0 font-medium"
                        :class="todo.submissionKnown === false ? 'text-muted' : urgencyColor[todo.urgency]"
                      >{{ todo.submissionKnown === false ? "提交待核实" : todo.dueLabel }}</span>
                    </span>
                  </button>
                </template>
                <div v-else class="flex h-20 items-center justify-center text-[11.5px] text-muted">
                  <button
                    v-if="board.canvasTodos.status === 'login_required'"
                    type="button"
                    data-testid="hud-canvas-auth-cta"
                    class="cursor-pointer text-accent-soft-foreground"
                    @click="handleOpenAuth"
                  >登录同步 Canvas 作业</button>
                  <span v-else>{{ canvasStatus || "近期无待交作业" }}</span>
                </div>
              </div>

              <div data-testid="hud-module-yourtj" class="shrink-0 overflow-hidden">
                <button
                  type="button"
                  data-testid="hud-yourtj-domain-link"
                  class="magpie-panel-row flex h-6 w-full cursor-pointer items-center justify-between px-1 text-[12px] font-semibold"
                  @click="handleOpenExternal(board.yourtjHot.officialUrl)"
                >
                  YourTJ 热门
                  <MagpieIcon name="open" :size="11" class="text-muted" />
                </button>
                <button
                  v-for="post in cappedYourtjHot"
                  :key="post.id"
                  type="button"
                  data-testid="hud-yourtj-hot-row"
                  class="magpie-panel-row flex w-full cursor-pointer items-center justify-between gap-2 px-1 text-left"
                  :class="signedOut ? 'h-11 text-[13px]' : 'h-[25px] text-[11.5px]'"
                  :title="post.title"
                  @click="handleYourtjItemClick(post)"
                >
                  <span class="min-w-0 truncate">{{ post.title }}</span>
                  <span class="hud-tabular shrink-0 text-[10px] text-muted">{{ post.replyCount }}评</span>
                </button>
              </div>
            </div>
          </div>

          <footer
            v-if="!signedOut"
            class="hud-stagger-3 flex min-w-0 items-center justify-between gap-3 rounded-lg bg-surface px-3 text-[11px] text-muted"
            :class="state2ModuleEntranceClass"
          >
            <div data-testid="hud-module-card" class="flex shrink-0 items-center gap-2 overflow-hidden">
              一卡通
              <span data-testid="hud-card-balance-value" class="hud-tabular text-[12px] font-semibold text-foreground">
                {{ formattedCardBalance }}
              </span>
            </div>
            <div data-testid="hud-module-dorm" class="flex min-w-0 items-center gap-2 overflow-hidden">
              <span class="shrink-0">宿舍水电</span>
              <button
                v-if="isDormUnconfigured"
                type="button"
                data-testid="hud-dorm-bind-btn"
                class="cursor-pointer text-accent-soft-foreground"
                @click="handleOpenRoute('/settings')"
              >绑定寝室</button>
              <span
                v-else
                data-testid="hud-dorm-balance-value"
                class="hud-tabular truncate text-[12px] font-medium text-foreground"
              >{{ formattedDormBalance }}</span>
            </div>
          </footer>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.hud-edge-root {
  --hud-border: transparent;
  --hud-border-strong: transparent;
}

.hud-tool {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  color: var(--hud-dim);
  border-radius: 8px;
  cursor: pointer;
}
.hud-tool:hover {
  color: var(--hud-ink);
  background: var(--hud-pill);
}

.hud-obsidian-strip {
  background-color: var(--surface, #191a20);
}

.hud-obsidian-panel {
  background-color: var(--background, #16171d);
}

.hud-tabular {
  font-variant-numeric: tabular-nums;
  font-feature-settings: "tnum" 1;
}

.hud-vertical-upright {
  writing-mode: vertical-rl;
  text-orientation: upright;
  letter-spacing: 0.08em;
}

.hud-origin-right {
  transform-origin: right center;
}

.hud-origin-left {
  transform-origin: left center;
}

/* Keep both surfaces mounted so a reversal can start from the current frame. */
.hud-state1-shell {
  backface-visibility: hidden;
  will-change: transform, opacity;
}

.hud-state1-visible {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  transform: translate3d(0, -50%, 0) scale3d(1, 1, 1);
  transition:
    transform 220ms cubic-bezier(0.22, 1, 0.36, 1) 60ms,
    opacity 150ms ease-out 60ms,
    visibility 0ms linear 50ms;
}

.hud-state1-hidden {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translate3d(0, -50%, 0) scale3d(0.94, 0.94, 1);
  transition:
    transform 140ms cubic-bezier(0.22, 1, 0.36, 1),
    opacity 100ms ease-out,
    visibility 0ms linear 105ms;
}

.hud-state2-shell {
  backface-visibility: hidden;
  will-change: transform, opacity;
}

.hud-state2-visible {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  transform: translate3d(0, -50%, 0) scale3d(1, 1, 1);
  transition:
    transform 260ms cubic-bezier(0.32, 0.72, 0, 1),
    opacity 170ms cubic-bezier(0.32, 0.72, 0, 1),
    visibility 0ms linear 0ms;
}

.hud-state2-hidden {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transition:
    transform 180ms cubic-bezier(0.32, 0.72, 0, 1),
    opacity 140ms ease-out,
    visibility 0ms linear 180ms;
}

.hud-shell-edge-right.hud-state2-hidden {
  transform: translate3d(18px, -50%, 0) scale3d(0.88, 0.88, 1);
}

.hud-shell-edge-left.hud-state2-hidden {
  transform: translate3d(-18px, -50%, 0) scale3d(0.88, 0.88, 1);
}

/* Crisp subtle content glide synced with uniform 0.88 -> 1.0 AgentHUD bloom */
.hud-inner-visible {
  opacity: 1;
  transform: translate3d(0, 0, 0);
  transition:
    opacity 190ms cubic-bezier(0.22, 1, 0.36, 1) 45ms,
    transform 240ms cubic-bezier(0.22, 1, 0.36, 1) 35ms;
}

.hud-inner-hidden-right {
  opacity: 0;
  transform: translate3d(6px, 0, 0);
  transition:
    opacity 95ms ease-out,
    transform 120ms ease-out;
}

.hud-inner-hidden-left {
  opacity: 0;
  transform: translate3d(-6px, 0, 0);
  transition:
    opacity 95ms ease-out,
    transform 120ms ease-out;
}

.hud-stagger-0 {
  transition-delay: 25ms;
}

.hud-stagger-1 {
  transition-delay: 42ms;
}

.hud-stagger-2 {
  transition-delay: 56ms;
}

.hud-stagger-3 {
  transition-delay: 70ms;
}

.hud-inner-hidden-right.hud-stagger-0,
.hud-inner-hidden-right.hud-stagger-1,
.hud-inner-hidden-right.hud-stagger-2,
.hud-inner-hidden-right.hud-stagger-3,
.hud-inner-hidden-left.hud-stagger-0,
.hud-inner-hidden-left.hud-stagger-1,
.hud-inner-hidden-left.hud-stagger-2,
.hud-inner-hidden-left.hud-stagger-3 {
  transition-delay: 0ms;
}

@keyframes hudStatusPulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.76;
  }
}

.hud-status-dot-pulse {
  animation: hudStatusPulse 2s ease-in-out infinite;
}

@media (prefers-reduced-motion: reduce) {
  .hud-state1-pill,
  .hud-state1-shell,
  .hud-state2-panel,
  .hud-state2-shell,
  .hud-inner-visible,
  .hud-inner-hidden-right,
  .hud-inner-hidden-left {
    transition-duration: 0.01ms;
    transition-delay: 0ms;
  }

  .hud-status-dot-pulse {
    animation: none;
  }
}
</style>
