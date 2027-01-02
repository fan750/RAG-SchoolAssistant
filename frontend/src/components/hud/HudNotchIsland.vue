<script lang="ts">
import { isRecord } from "../../api/guards";
import type {
  EdgeDockSide,
  NextClassState,
  StudentBoardData,
  StudentCanvasTodoItem,
  StudentCourseSlot,
  StudentClassBanner,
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

function isPending(item: StudentCanvasTodoItem): boolean {
  return !item.submitted && item.submissionKnown !== false;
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
  return banner.courseName || classLabels[banner.state];
}

export function formatState1MicroBadge(banner: StudentClassBanner): string {
  switch (banner.state) {
    case "in_progress": {
      const remaining = banner.statusLabel.match(/剩\s*(\d+)\s*分钟/u)?.[1];
      return remaining ? remaining + "分" : extractStartTimeToken(banner.timeRange) || "进行";
    }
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

</script>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import ContextInsight from "../ContextInsight.vue";
import ScheduleInbox from "../workbench/ScheduleInbox.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

import {
  type YourtjHotItem,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import HudGlowLayer, {
  AGENT_HUD_ALERT_ACCENTS,
  AGENT_HUD_GLOW_DEFAULTS,
  type GlowEffect,
  type GlowStyle,
} from "./HudGlowLayer.vue";
import { TONGJI_SECTIONS } from "../../utils/timetable";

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

type DropDraft =
  | { kind: "choose"; files: File[] }
  | { kind: "canvas" | "receipt"; files: File[]; chosen: StudentCanvasTodoItem }
  | { kind: "schedule"; source: File | string; now: Date };

const draft = ref<DropDraft>();
watch([authStore.authVersion, () => board.value.authState.authenticated, () => studentPrefs.prefs.value.demoMode], () => {
  draft.value = undefined;
});
const draggingOver = ref(false);
const inbox = ref<InstanceType<typeof ScheduleInbox>>();

function matchKey(text: string): string {
  return text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
}

const rankedAssignments = computed(() => {
  if (draft.value?.kind !== "choose") return [];
  const names = draft.value.files.map(file => matchKey(file.name.replace(/\.[^.]+$/u, "")));
  function score(item: StudentCanvasTodoItem): number {
    const course = item.courseName.split(/\s+\d{5,}/u)[0] ?? item.courseName;
    return [course, item.title].map(matchKey).filter(key => key && names.some(name => name.includes(key))).length;
  }
  return [...canvasItems.value].sort((a, b) => score(b) - score(a));
});

function handleDragEnter(): void {
  clearHoverCloseTimer();
  isHovered.value = true;
  draggingOver.value = !draft.value;
}

function handleDragLeave(event: DragEvent): void {
  if (event.currentTarget instanceof Node && event.relatedTarget instanceof Node
    && event.currentTarget.contains(event.relatedTarget)) return;
  draggingOver.value = false;
  handleSurfaceMouseLeave();
}

async function handleDrop(event: DragEvent): Promise<void> {
  draggingOver.value = false;
  const data = event.dataTransfer;
  if (!data) return;
  const files = Array.from(data.files);
  const source = files[0] ?? data.getData("text/plain");
  if (!source) return;
  clearHoverCloseTimer();
  isHovered.value = true;
  if (draft.value && draft.value.kind !== "schedule") {
    if (draft.value.kind === "choose") draft.value.files.push(...files);
    return;
  }
  if (typeof source === "string" || (files.length === 1 && (source.type.startsWith("image/") || source.type === "text/plain"))) {
    draft.value = { kind: "schedule", source, now: new Date() };
    await nextTick();
    inbox.value?.acceptDrop(source);
  } else {
    draft.value = { kind: "choose", files };
  }
}

function closeInsight(): void {
  draft.value = draft.value?.kind === "canvas" ? { kind: "choose", files: draft.value.files } : undefined;
}

function handleSubmitted(): void {
  if (draft.value?.kind === "canvas") draft.value.kind = "receipt";
  if (props.studentBoard) {
    window.dispatchEvent(new CustomEvent("tongji-hud:refresh", { detail: { source: "canvas" } }));
  } else {
    void loadInternalStudentBoard("canvas");
  }
}

const urgentAssignment = computed(() => {
  if (classBanner.value.state !== "done_today") return;
  const urgent = canvasItems.value.filter(item => isPending(item) && item.urgency === "critical");
  return urgent.find(item => !item.dueLabel.includes("逾期")) ?? urgent[0];
});

const stripIcon = computed(() => {
  if (urgentAssignment.value) return "doc";
  switch (classBanner.value.state) {
    case "auth_required": return "lock";
    case "done_today": return "check";
    case "syncing": return "spin";
    case "unavailable": return "warn";
    default: return "clock";
  }
});

const glowEnabled = computed<boolean>(() => studentPrefs.prefs.value.glowEnabled);
const glowStyle = computed<GlowStyle>(() => studentPrefs.prefs.value.glowStyle);
const glowEffect = computed<GlowEffect>(() => studentPrefs.prefs.value.glowEffect);

// Agent HUD's alert palette, one tone for the item on the edge.
const lightAccents = { turn: "#2f62d0", warning: "#a8521c", calm: "#0f7b57" };
const tone = computed(() => {
  if (urgentAssignment.value) return "warning";
  if (classBanner.value.state === "in_progress") return "calm";
  if (classBanner.value.state === "upcoming") return "turn";
  return null;
});
const edgeAccent = computed(() => {
  const palette = resolvedTheme.value === "light" ? lightAccents : AGENT_HUD_ALERT_ACCENTS;
  return tone.value ? palette[tone.value] : AGENT_HUD_GLOW_DEFAULTS.idleGrey;
});
const rimColors = computed(() => [edgeAccent.value]);
// Keep both soft rims in phase when the panel reverses mid-transition.
const breathes = computed(() => glowStyle.value === "blur" && glowEffect.value === "breathe");
const rimStrength = computed(() => tone.value ? (resolvedTheme.value === "light" ? .28 : .4) : .17);
const activeGlow = computed(() => tone.value === "calm" || tone.value === "warning");

const state1VerticalCourseText = computed(() => {
  const task = urgentAssignment.value;
  if (!task) return formatState1VerticalCourse(classBanner.value);
  const course = task.courseName.split(/\s+\d{5,}/u)[0] ?? task.courseName;
  return `${course}作业`;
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
  if (task) {
    if (task.dueLabel.includes("逾期")) return task.courseName;
    return [task.courseName, task.dueLabel.replace(deadlineTime(task), "").trim()].filter(Boolean).join(" · ");
  }
  const c = classBanner.value;
  if (c.state === "done_today") return c.timeRange;
  if (c.state !== "in_progress" && c.state !== "upcoming") return "";
  const end = c.state === "in_progress" ? c.timeRange.match(/(\d{1,2}:\d{2})$/u)?.[1] : null;
  return [c.room, c.campus, c.sectionLabel, end && `${end} 下课`].filter(Boolean).join(" · ");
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

const featuredCourse = computed(() => {
  const slots = board.value.weekTimetable.courses;
  return slots.find(c => c.isCurrent) ?? slots.find(c => c.isNext);
});

function openBanner(): void {
  const task = urgentAssignment.value;
  if (task) return handleCanvasItemClick(task);
  if (classBanner.value.state === "auth_required") return handleOpenAuth();
  const selected = featuredCourse.value;
  handleOpenRoute(selected ? `/workbench?course=${encodeURIComponent(selected.id)}` : "/workbench");
}

const state2WeekHeader = computed<string>(() => {
  const weekNum = board.value.weekTimetable.weekNumber;
  const weekday = formatWeekdayLabel(board.value.weekTimetable.todayWeekday);
  return weekNum === null ? weekday : `第 ${weekNum} 周 · ${weekday}`;
});

function courseDetail(course: StudentCourseSlot): string {
  const sections = course.startSection === course.endSection
    ? `第${course.startSection}节`
    : `${course.startSection}-${course.endSection}节`;
  return [course.courseName, sections, course.room.trim()].filter(Boolean).join(" · ");
}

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

function assignmentDue(item: StudentCanvasTodoItem): string {
  if (item.submissionKnown === false) return "提交待核实";
  if (!item.dueAt || item.dueLabel.includes(":") || item.dueLabel.includes("逾期")) {
    return item.dueLabel;
  }
  return item.dueLabel + " " + deadlineTime(item);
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
  if (detectDesktopApp() || draft.value) {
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
  isHovered.value = true;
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
  draggingOver.value = false;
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

async function loadInternalStudentBoard(refresh?: "canvas"): Promise<void> {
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
      ...(refresh ? { refresh } : {}),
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
  draft.value = undefined;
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
    }
  },
  { immediate: true },
);

watch(
  () => isExpanded.value && !!draft.value && draft.value.kind !== "receipt",
  setNativeKeyboardFocus,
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
    :style="[rootTransformStyle, { '--edge-accent': edgeAccent }]"
    :data-tone="tone"
    class="hud-edge-root text-foreground relative h-[448px] w-[560px] shrink-0 overflow-visible select-none pointer-events-none"
    @dragenter.prevent="handleDragEnter"
    @dragover.prevent
    @dragleave="handleDragLeave"
    @drop.prevent="handleDrop"
    @mouseleave="handleSurfaceMouseLeave"
    @keydown.escape="handleEscapeCollapse"
  >
    <!-- One grip stays put across both surfaces. Its bounds match the native hover exclusion. -->
    <span
      data-testid="hud-state1-drag-grip"
      aria-hidden="true"
      title="拖动浮窗"
      class="hud-grip pointer-events-auto absolute top-[128px] z-20 grid h-6 w-10 cursor-grab place-items-center active:cursor-grabbing"
      :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'"
      @mouseenter="handleGripMouseEnter"
      @mouseleave="handleGripMouseLeave"
      @mousedown.prevent="handlePillMouseDown"
    >
      <span class="grip-mark" />
    </span>
    <!-- The folded rim stays behind the moving panel, including during a reversal. -->
    <div v-if="glowEnabled" class="absolute top-1/2 h-[196px] w-10 -translate-y-1/2"
      :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'">
      <HudGlowLayer
        :edge-side="edgeSide"
        variant="strip"
        :width="STATE1_PILL_WIDTH"
        :height="STATE1_PILL_HEIGHT"
        :radius="16"
        :flare="0"
        :attached="true"
        :glow-style="glowStyle"
        :glow-effect="glowEffect"
        :stops="rimColors"
        :brightness="rimStrength"
        :amplitude=".18"
        :range="11"
        :blur="7"
        :pitch="7"
        :active="activeGlow"
        :paused="!breathes && isExpanded"
        :pulse-key="0"
        :flash="false"
      />
    </div>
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
      <div
        data-testid="hud-state1-pill"
        role="button"
        :tabindex="isExpanded ? -1 : 0"
        :aria-label="bannerDescription"
        class="hud-state1-pill relative z-10 w-[40px] h-[196px] shrink-0 overflow-hidden cursor-pointer"
        :class="edgeSide === 'edge-left' ? 'rounded-r-[16px]' : 'rounded-l-[16px]'"
        :title="bannerDescription"
        @mouseenter="handlePillMouseEnter"
        @mousedown="handlePillMouseDown"
        @click="handlePillClick"
        @keydown.enter.prevent="handlePillClick"
        @keydown.space.prevent="handlePillClick"
      >
        <span class="strip-symbol" aria-hidden="true" :data-state="classBanner.state" data-testid="hud-state1-symbol">
          <svg v-if="classBanner.state === 'in_progress'" class="clock-ring" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
            <circle cx="12" cy="12" r="10.5" opacity=".16" />
            <circle
              data-testid="hud-class-progress"
              cx="12" cy="12" r="10.5"
              pathLength="100"
              :stroke-dasharray="classBanner.progressPercent + ' 100'"
              transform="rotate(-90 12 12)"
            />
          </svg>
          <MagpieIcon :name="stripIcon" :size="14" :class="{ 'animate-spin':classBanner.state === 'syncing' }" />
        </span>
        <span class="strip-title" data-testid="hud-state1-course-name">
          {{ state1VerticalCourseText }}
        </span>
        <span data-testid="hud-state1-course-detail" class="strip-time hud-tabular">
          {{ state1MicroBadgeText }}
        </span>
      </div>
    </div>

    <div
      data-testid="hud-state2-shell"
      :data-visible="isExpanded ? 'true' : 'false'"
      :aria-hidden="!isExpanded ? 'true' : 'false'"
      :inert="!isExpanded"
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
        :stops="rimColors"
        :brightness="rimStrength * .7"
        :amplitude=".18"
        :range="10"
        :blur="6"
        :pitch="7"
        :active="activeGlow"
        :paused="!breathes && !isExpanded"
        :pulse-key="0"
        :flash="false"
      />

      <section
        data-testid="hud-state2-panel"
        :data-visible="isExpanded ? 'true' : 'false'"
        aria-label="同济边栏悬浮速览面板"
        class="hud-state2-panel relative z-10 h-[372px] w-[516px] shrink-0 overflow-hidden"
        :class="edgeSide === 'edge-left'
          ? 'rounded-r-[16px] hud-origin-left'
          : 'rounded-l-[16px] hud-origin-right'"
        @mouseenter="handlePanelMouseEnter"
      >
        <div v-if="draggingOver" class="drop-hint grid h-full place-items-center text-sm">
          松开以选择作业或识别日程
        </div>
        <div v-else-if="draft" class="drop-panel h-full overflow-y-auto p-3 select-text">
          <template v-if="draft.kind === 'schedule'">
            <button v-if="typeof draft.source !== 'string'" type="button" data-testid="hud-attach-file"
              class="mb-2 cursor-pointer text-xs text-muted hover:text-foreground"
              @click="draft = { kind: 'choose', files: [draft.source] }">用作作业附件</button>
            <ScheduleInbox ref="inbox" :board="board" :now="draft.now" embedded
              @source="draft.source = $event" @close="draft = undefined" />
          </template>
          <ContextInsight v-else-if="draft.kind !== 'choose'" :todo="draft.chosen" :initial-files="draft.files"
            expanded :allow-delivery="!board.isDemoData" @close="closeInsight" @submitted="handleSubmitted" />
          <template v-else>
            <header class="mb-2 flex items-center justify-between">
              <strong class="text-sm">选择 Canvas 作业</strong>
              <button type="button" aria-label="取消选择作业" class="cursor-pointer p-1" @click="draft = undefined">
                <MagpieIcon name="close" :size="15" />
              </button>
            </header>
            <ul class="mb-3 flex flex-wrap gap-1 text-xs">
              <li v-for="(file, index) in draft.files" :key="index"
                class="truncate rounded-md bg-[var(--hud-pill)] px-2 py-1" :title="file.name">{{ file.name }}</li>
            </ul>
            <button v-for="todo in rankedAssignments" :key="todo.id" type="button"
              data-testid="hud-drop-assignment" class="drop-row" @click="draft = { kind: 'canvas', files: draft.files, chosen: todo }">
              <span class="min-w-0">
                <span class="block truncate text-[13px] font-medium">{{ todo.title }}</span>
                <span class="block truncate text-muted">{{ todo.courseName }}</span>
              </span>
              <span class="shrink-0 text-muted">{{ assignmentDue(todo) }}</span>
            </button>
            <div v-if="!rankedAssignments.length" class="py-8 text-center text-xs text-muted">
              <button v-if="board.canvasTodos.status === 'login_required'" type="button" @click="handleOpenAuth">登录同步 Canvas 作业</button>
              <span v-else>{{ canvasStatus || "近期无待交作业" }}</span>
            </div>
          </template>
        </div>
        <div v-else class="peek-content hud-tabular" :class="{ 'guest-view': signedOut }">
          <header data-testid="hud-state2-topbar" class="peek-lead">
            <button
              v-if="!signedOut"
              type="button"
              data-testid="hud-state2-class-pill"
              class="lead-button"
              :data-overdue="urgentAssignment?.dueLabel.includes('逾期')"
              :aria-label="bannerDescription"
              :title="bannerDescription"
              @click="openBanner"
            >
              <span class="lead-line">
                <span class="status-dot" />
                <strong class="truncate">{{ classHeading }}</strong>
                <template v-if="classBanner.state === 'in_progress'">
                  <span
                    role="progressbar"
                    aria-label="课程进度"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-valuenow="classBanner.progressPercent"
                    class="class-meter"
                  >
                    <span :style="{ width: classBanner.progressPercent + '%' }" />
                  </span>
                  <span class="lead-value">{{ classBanner.progressPercent }}%</span>
                </template>
                <span v-if="bannerClock" class="lead-time">{{ bannerClock }}</span>
              </span>
              <span v-if="classDetail || bannerClock" class="lead-detail">
                <span class="truncate">{{ classDetail }}</span>
                <span v-if="bannerClock">{{ bannerLabel }}</span>
              </span>
            </button>
            <template v-else>
              <span data-testid="hud-state2-class-pill" class="guest-heading">
                <MagpieIcon name="lock" :size="14" />
                课表与 Canvas 作业
              </span>
              <button type="button" data-testid="hud-state2-auth-btn" class="auth-button" @click="handleOpenAuth">同济认证</button>
            </template>
            <span v-if="board.isDemoData" data-testid="hud-state2-demo-pill" class="demo-label">演示</span>
            <div class="peek-tools">
              <button type="button" data-testid="hud-state2-settings-btn" aria-label="打开设置" title="设置" @click="handleOpenRoute('/settings')">
                <MagpieIcon name="settings" :size="14" />
              </button>
              <button type="button" data-testid="hud-state2-expand-btn" aria-label="打开工作台" title="打开工作台" @click="handleOpenRoute('/workbench')">
                <MagpieIcon name="open" :size="14" />
              </button>
            </div>
          </header>

          <div data-testid="hud-state2-bento-grid" class="peek-sections">
            <div v-if="!signedOut" data-testid="hud-module-timetable" class="peek-schedule min-h-0">
              <div class="section-heading">
                <MagpieIcon name="grid" :size="13" />
                <strong>周课表</strong>
                <span data-testid="hud-timetable-hover-detail">
                  <span v-if="!hoveredCourse" data-testid="hud-state2-week-label">{{ state2WeekHeader }}</span>
                  <span v-else class="schedule-detail">{{ courseDetail(hoveredCourse) }}</span>
                </span>
              </div>
              <div data-testid="hud-timetable-section-grid" class="week-grid">
                <span
                  v-for="day in 7"
                  :key="day"
                  class="day-name"
                  :data-today="day === board.weekTimetable.todayWeekday"
                  :style="{ gridColumn: day + 1, gridRow: 1 }"
                >{{ formatWeekdayLabel(day) }}</span>
                <template v-for="slot in TONGJI_SECTIONS" :key="slot.section">
                  <span class="section-number" :style="{ gridColumn: 1, gridRow: slot.section + 1 }">
                    {{ slot.section }}
                  </span>
                  <span
                    v-for="day in 7"
                    :key="day"
                    aria-hidden="true"
                    class="empty-slot"
                    :style="{ gridColumn: day + 1, gridRow: slot.section + 1 }"
                  />
                </template>
                <button
                  v-for="course in board.weekTimetable.courses"
                  :key="course.id"
                  type="button"
                  data-testid="hud-timetable-course-cell"
                  :data-course-id="course.id"
                  :data-start-section="course.startSection"
                  :data-end-section="course.endSection"
                  :data-course-current="course.isCurrent"
                  :data-course-next="course.isNext"
                  :data-band="course.startSection <= 4 ? 'morning' : course.startSection <= 8 ? 'afternoon' : 'evening'"
                  :aria-label="[courseDetail(course), course.timeRange].filter(Boolean).join(' · ')"
                  :aria-current="course === featuredCourse ? 'true' : undefined"
                  class="mini-slot"
                  :style="{
                    gridColumn: course.weekday + 1,
                    gridRow: (course.startSection + 1) + ' / ' + (course.endSection + 2),
                    '--lines': course.endSection - course.startSection + 1,
                  }"
                  @mouseenter="hoveredCourse = course"
                  @mouseleave="hoveredCourse = null"
                  @focus="hoveredCourse = course"
                  @blur="hoveredCourse = null"
                  @click="handleOpenRoute('/workbench?course=' + encodeURIComponent(course.id))"
                >
                  <span>{{ course.courseName }}</span>
                </button>
              </div>
              <div v-if="!board.weekTimetable.courses.length" class="peek-empty">
                <button v-if="classBanner.state === 'auth_required'" type="button" data-testid="hud-timetable-auth-cta" @click="handleOpenAuth">登录查看课表</button>
                <span v-else>{{ classBanner.state === "done_today" ? "本周无课" : classLabels[classBanner.state] }}</span>
              </div>
            </div>

            <div v-if="!signedOut" data-testid="hud-module-canvas" class="task-list overflow-hidden">
              <button
                type="button"
                class="section-heading"
                @click="board.canvasTodos.status === 'login_required' ? handleOpenAuth() : handleOpenRoute('/workbench?canvas=pending')"
              >
                <MagpieIcon name="doc" :size="14" />
                <strong>Canvas 作业</strong>
                <span v-if="canvasStatus && cappedCanvasTodos.length" data-testid="hud-canvas-pending-pill">{{ canvasStatus }}</span>
              </button>
              <template v-if="cappedCanvasTodos.length">
                <button
                  v-for="todo in cappedCanvasTodos"
                  :key="todo.id"
                  type="button"
                  data-testid="hud-canvas-todo-row"
                  class="list-row peek-task"
                  :data-urgency="isPending(todo) ? todo.urgency : undefined"
                  :data-overdue="isPending(todo) && todo.dueLabel.includes('逾期')"
                  :title="[todo.title, todo.courseName, assignmentDue(todo)].join(' · ')"
                  @click="handleCanvasItemClick(todo)"
                >
                  <span class="row-dot" />
                  <span class="truncate">{{ todo.title }}</span>
                  <span class="row-info truncate">{{ todo.courseName }}</span>
                  <span class="row-number">{{ assignmentDue(todo) }}</span>
                </button>
              </template>
              <div v-else class="peek-empty">
                <button v-if="board.canvasTodos.status === 'login_required'" type="button" data-testid="hud-canvas-auth-cta" @click="handleOpenAuth">登录同步 Canvas 作业</button>
                <span v-else>{{ canvasStatus || "近期无待交作业" }}</span>
              </div>
            </div>

            <div data-testid="hud-module-yourtj" class="post-list overflow-hidden" :class="{ 'no-posts': !cappedYourtjHot.length }">
              <button type="button" data-testid="hud-yourtj-domain-link" class="section-heading" @click="handleOpenExternal(board.yourtjHot.officialUrl)">
                <MagpieIcon name="sessions" :size="14" />
                <strong>YourTJ 热门</strong>
                <span v-if="!signedOut && !cappedYourtjHot.length">{{ board.yourtjHot.status === "syncing" ? "同步中" : "暂无热帖" }}</span>
                <MagpieIcon name="open" :size="11" />
              </button>
              <div v-if="signedOut && !cappedYourtjHot.length" class="peek-empty">
                <span>{{ board.yourtjHot.status === "syncing" ? "正在加载热帖" : "热帖暂不可用" }}</span>
                <button type="button" @click="handleOpenRoute('/portal')">查看校内讲座与公告</button>
              </div>
              <button
                v-for="(post, rank) in cappedYourtjHot"
                :key="post.id"
                type="button"
                data-testid="hud-yourtj-hot-row"
                class="list-row peek-post"
                :title="post.title"
                @click="handleYourtjItemClick(post)"
              >
                <span class="row-rank">{{ rank + 1 }}</span>
                <span class="truncate">
                  {{ post.title }}
                  <span v-if="signedOut" class="post-byline">{{ [post.category, post.author].filter(Boolean).join(" · ") }}</span>
                </span>
                <span v-if="!signedOut" class="row-info truncate">{{ post.category }}</span>
                <span class="row-number">{{ post.replyCount }}评</span>
              </button>
            </div>
          </div>

          <footer v-if="signedOut" class="guest-links peek-foot">
            <button type="button" @click="handleOpenRoute('/portal')">校内公告</button>
            <button type="button" @click="handleOpenRoute('/portal?tab=courses')">查评课</button>
            <button type="button" @click="handleOpenRoute('/portal?tab=guides')">办事指南</button>
          </footer>
          <footer v-else class="peek-foot">
            <div data-testid="hud-module-card" class="balance overflow-hidden">
              <MagpieIcon name="gauge" :size="14" />
              一卡通
              <span data-testid="hud-card-balance-value" class="hud-tabular font-semibold">{{ formattedCardBalance }}</span>
            </div>
            <div data-testid="hud-module-dorm" class="balance overflow-hidden">
              <MagpieIcon name="bolt" :size="14" />
              宿舍水电
              <button v-if="isDormUnconfigured" type="button" data-testid="hud-dorm-bind-btn" @click="handleOpenRoute('/settings')">绑定寝室</button>
              <span v-else data-testid="hud-dorm-balance-value" class="hud-tabular truncate">{{ formattedDormBalance }}</span>
            </div>
          </footer>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.hud-edge-root {
  --lip: 16px 0 0 16px;
  --closed: inset(88px 0 88px 476px round var(--lip));
  --enter: 5px;
  --strip-inset: inset(0 45px 0 0);
  --content-fade: opacity 130ms ease-out 45ms;
  isolation: isolate;
  color: var(--hud-ink);
}

.hud-edge-root[data-expanded="true"] {
  --content-fade: opacity 150ms ease-in-out 35ms;
}

.hud-edge-root[data-edge-side="edge-left"] {
  --lip: 0 16px 16px 0;
  --closed: inset(88px 476px 88px 0 round var(--lip));
  --enter: -5px;
  --strip-inset: inset(0 0 0 45px);
}

.hud-state1-shell,
.hud-state2-shell {
  transform: translateY(-50%);
}

/* Keep the same opaque surface throughout a reversal. Only its outline changes. */
.hud-state2-panel {
  --peek-base: #000;
  background-color: var(--peek-base);
  clip-path: var(--closed);
  transition: clip-path 400ms var(--hud-ease-island);
}

.light .hud-state2-panel { --peek-base: #fff; }

.hud-state2-visible .hud-state2-panel {
  pointer-events: auto;
  clip-path: inset(0 0 0 0 round var(--lip));
}

.hud-state1-shell {
  z-index: 1;
  pointer-events: auto;
  transition: var(--content-fade);
}

.hud-state1-hidden {
  pointer-events: none;
  opacity: 0;
}

.peek-content {
  opacity: 0;
  transform: translateX(var(--enter));
  /* Clear the 40px strip plus the 5px slide before restoring the vertical text. */
  clip-path: var(--strip-inset);
  transition: var(--content-fade), transform 120ms var(--hud-ease-island), clip-path 45ms ease-out;
}

.hud-state2-visible .peek-content {
  opacity: 1;
  transform: none;
  clip-path: inset(0);
  transition: var(--content-fade), transform 220ms cubic-bezier(.25,.46,.45,.94) 35ms,
    clip-path 90ms ease-out 185ms;
}

.hud-state2-shell :deep(.hud-dock-glow) {
  opacity: 0;
  transition: opacity 55ms ease-out;
}

.hud-state2-visible :deep(.hud-dock-glow) {
  opacity: 1;
  transition: opacity 135ms ease-out 265ms;
}

.drop-hint {
  outline: 1px dashed var(--hud-dim);
  outline-offset: -12px;
  border-radius: 22px;
  pointer-events: none;
}
[data-edge-side="edge-right"] .drop-panel { padding-right: 42px; }
[data-edge-side="edge-left"] .drop-panel { padding-left: 42px; }
.drop-row {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px;
  border-radius: 8px;
  text-align: left;
  font-size: 12px;
  cursor: pointer;
}
.drop-row:is(:hover, :focus-visible) { background: var(--hud-pill-hover); }

.grip-mark {
  width: 13px;
  height: 2.5px;
  border-radius: 3px;
  background: var(--hud-dim);
  opacity: .65;
  transition: width 160ms var(--hud-ease-island), opacity 130ms;
}

.hud-grip:is(:hover, :active) .grip-mark {
  width: 18px;
  opacity: 1;
}

.hud-state1-pill {
  display: flex;
  align-items: center;
  justify-content: center;
}

.strip-symbol {
  position: absolute;
  top: 24px;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  color: var(--hud-ink-2);
}

.hud-edge-root[data-tone] .strip-symbol {
  color: color-mix(in srgb, var(--edge-accent) 76%, var(--hud-ink));
}
.hud-edge-root[data-tone] .strip-time {
  color: color-mix(in srgb, var(--edge-accent) 62%, var(--hud-ink));
}

.clock-ring {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.strip-title {
  position: absolute;
  top: 53px;
  bottom: 34px;
  display: block;
  writing-mode: vertical-rl;
  text-orientation: upright;
  text-align: center;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 560;
  line-height: 1.25;
  letter-spacing: .08em;
}

.strip-time {
  position: absolute;
  bottom: 12px;
  line-height: 14px;
  font-weight: 600;
  font-size: 11px;
  letter-spacing: -.035em;
  color: var(--hud-ink-2);
}

.hud-tabular { font-variant-numeric: tabular-nums; }

/* Agent HUD tokens.ts uses separate level fills and text shades on light surfaces. */
.peek-content {
  --peek-ink: #f5f5f7;
  --peek-sub: #98989d;
  --peek-line: #ffffff1a;
  --peek-track: #ffffff1f;
  --peek-over: #ffffff1f;
  --peek-card: #ffffff0d;
  --morning: #2dd4bf;
  --afternoon: #60a5fa;
  --evening: #c084fc;
  --ok-fill: #3ddc84;
  --ok-ink: var(--ok-fill);
  --warning-fill: #ffd23f;
  --warning-ink: var(--warning-fill);
  --critical-fill: #ff453a;
  --critical-ink: var(--critical-fill);
  display: grid;
  grid-template-rows: 45px 1fr 27px;
  height: 100%;
  padding-inline: 10px;
  background: var(--peek-base);
  color: var(--peek-ink);
  font-size: 12px;
  line-height: 16px;
}

.light .peek-content {
  --peek-ink: #1c1c1e;
  --peek-sub: #6e6e73;
  --peek-line: #00000014;
  --peek-track: #0000001a;
  --peek-over: #0000001f;
  --peek-card: #0000000a;
  --morning: #0d9488;
  --afternoon: #2563eb;
  --evening: #9333ea;
  --ok-fill: #1f9d4c;
  --ok-ink: #1e7e34;
  --warning-fill: #c08000;
  --warning-ink: #946300;
  --critical-fill: #ff3b30;
  --critical-ink: #d70015;
}

.peek-content button {
  border-radius: 5px;
  cursor: pointer;
  transition: background-color 120ms, color 120ms;
}

.peek-content button:is(:hover, :focus-visible) { background-color: var(--peek-over); }
.peek-content .list-row, .peek-content .lead-button { transition: background-color 160ms ease; }
.peek-content :is(.list-row, .lead-button):active { background-color: var(--peek-card); }
.demo-label { color: var(--peek-sub); font-size: 11px; }
.peek-content strong { font-size: 13px; font-weight: 600; }
.peek-lead, .peek-tools, .lead-line, .lead-detail, .section-heading, .balance, .guest-heading {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}

.peek-lead { position: relative; gap: 8px; }
.peek-tools { gap: 1px; }
.peek-lead:has(.lead-time) .peek-tools { align-self: flex-end; }
.peek-lead:has(.lead-time) .peek-tools button { height: 23px; }
.peek-tools button {
  display: grid;
  place-items: center;
  width: 25px;
  height: 26px;
  color: var(--peek-sub);
  transition: background-color 160ms var(--hud-ease-island), color 160ms var(--hud-ease-island),
    transform 160ms var(--hud-ease-island);
}
.peek-tools button:is(:hover, :focus-visible) { color: var(--peek-ink); }
.peek-tools button:active { transform: scale(.9); }
.lead-button {
  --level-fill: var(--edge-accent);
  --level-ink: var(--edge-accent);
  min-width: 0;
  flex: 1;
  padding: 4px;
  text-align: left;
}
.lead-line, .lead-detail { gap: 10px; }
.lead-line strong { flex: 1; }
[data-tone="calm"] .lead-button { --level-fill: var(--ok-fill); --level-ink: var(--ok-ink); }
[data-tone="warning"] .lead-button,
.peek-task[data-urgency="critical"] { --level-fill: var(--warning-fill); --level-ink: var(--warning-ink); }
.peek-content [data-overdue="true"] { --level-fill: var(--critical-fill); --level-ink: var(--critical-ink); }
.status-dot, .row-dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--level-fill, var(--peek-sub)); }
.status-dot { margin-left: 3px; }
.class-meter { width: 105px; height: 4px; border-radius: 2px; background: var(--peek-track); overflow: hidden; }
.class-meter span { display: block; height: 100%; background: var(--level-fill); border-radius: inherit; }
.lead-time, .lead-value { color: var(--level-ink); font-size: 13px; font-weight: 620; }
.lead-time { position: absolute; top: 6px; right: 4px; min-width: 48px; text-align: right; }
.lead-detail { justify-content: space-between; margin: 3px 0 0 21px; color: var(--peek-sub); font-size: 11px; white-space: nowrap; }
.peek-sections { display: flex; flex-direction: column; min-height: 0; }
.peek-sections > div, .peek-foot { border-top: 1px solid var(--peek-line); }
.section-heading { height: 22px; width: 100%; padding: 0 4px; color: var(--peek-sub); font-size: 11px; }
.section-heading strong { flex: none; color: var(--peek-ink); margin-right: auto; }
.section-heading > svg:first-child { flex: none; width: 14px; }
.peek-schedule .section-heading > svg { color: var(--morning); }
.task-list .section-heading > svg { color: var(--afternoon); }
.post-list .section-heading > svg:first-child { color: var(--evening); }
.peek-schedule { flex: 0 0 177px; position: relative; }
.peek-schedule .section-heading { height: 18px; position: relative; }
.schedule-detail {
  position: absolute;
  right: 4px;
  bottom: 1px;
  left: 74px;
  z-index: 2;
  pointer-events: none;
  background: var(--peek-base);
  color: var(--peek-ink);
  overflow-wrap: anywhere;
  text-align: right;
}
.schedule-detail::before {
  content: "";
  position: absolute;
  z-index: -1;
  right: -4px;
  bottom: 16px;
  left: -74px;
  height: max(0px, calc((100% - 16px) * 1.5));
  background: var(--peek-base);
}
.peek-schedule .peek-empty {
  position: absolute;
  inset: 33px 0 0;
  background: var(--peek-base);
}
.week-grid {
  display: grid;
  grid-template-columns: 16px repeat(7, minmax(0, 1fr));
  grid-template-rows: 13px repeat(12, 12px);
  column-gap: 3px;
  margin-inline: 4px 33px;
  color: var(--peek-sub);
  font-size: 11px;
  line-height: 12px;
  text-align: center;
}
[data-edge-side="edge-left"] .week-grid { margin-inline: 33px 4px; }
.day-name { letter-spacing: .08em; line-height: 13px; }
.section-number { font-size: 10px; }
.day-name[data-today="true"] { color: var(--peek-ink); font-weight: 640; }
.empty-slot { align-self: center; height: 5px; border-radius: 2px; background: var(--peek-line); }
.mini-slot {
  --course: var(--morning);
  z-index: 1;
  min-width: 0;
  color: var(--course);
  background: color-mix(in srgb, var(--course) 19%, var(--peek-base));
  min-height: 0;
  font-size: 11px;
  line-height: 12px;
  font-weight: 550;
}
.mini-slot > span {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: var(--lines);
  text-wrap: balance;
  overflow-wrap: anywhere;
  overflow: hidden;
}
.peek-content .mini-slot { border-radius: 3px; outline: 0; }
.mini-slot[data-band="afternoon"] { --course: var(--afternoon); }
.mini-slot[data-band="evening"] { --course: var(--evening); }
.mini-slot[aria-current] {
  color: var(--peek-base);
  background-color: var(--course);
  font-weight: 650;
}
.light .mini-slot:not([aria-current]) { color: var(--peek-ink); }
.peek-content .mini-slot:is(:hover, :focus-visible) {
  background-color: color-mix(in srgb, var(--course) 35%, var(--peek-base));
  color: var(--peek-ink);
}
.task-list, .post-list, .peek-schedule { display: flex; flex-direction: column; }
.task-list, .post-list { flex: 1; }
.task-list .section-heading, .post-list .section-heading { height: 17px; }
.post-list.no-posts { flex: 0 0 27px; }
.list-row {
  display: grid;
  grid-template-columns: 14px minmax(0, 1fr) 76px 76px;
  gap: 7px;
  align-items: center;
  padding: 0 4px;
  text-align: left;
  width: 100%;
  height: 14px;
  line-height: 14px;
  flex-shrink: 0;
}
.row-dot { width: 6px; height: 6px; margin: auto; }
.row-info, .row-number, .row-rank { font-size: 11px; color: var(--peek-sub); }
.row-number { text-align: right; white-space: nowrap; }
.row-rank { text-align: center; }
.peek-task[data-urgency="critical"] .row-number { color: var(--level-ink); font-weight: 600; }
.peek-task[data-urgency="high"] { --level-fill: var(--afternoon); }
.peek-foot { display: grid; grid-template-columns: 1fr 1.4fr; align-items: center; gap: 32px; padding: 0 4px; }
.balance { font-size: 11px; color: var(--peek-sub); white-space: nowrap; }
.balance > span, .balance > button { margin-left: auto; color: var(--peek-ink); font-size: 12px; font-weight: 600; }
.peek-empty { display: flex; align-items: center; gap: 12px; justify-content: center; flex: 1; color: var(--peek-sub); }
.peek-empty button { color: var(--peek-ink); padding: 4px 6px; }
.guest-heading { font-weight: 600; flex: 1; font-size: 13px; }
.auth-button { padding: 5px 10px; background: var(--peek-card); }
.guest-links { grid-template-columns: repeat(3, 1fr); justify-content: space-between; }
.guest-links button { padding: 4px; }
.guest-view .post-list { flex: 1; padding-block: 17px; }
/* The native drag target occupies y=90–114 on either edge. */
.guest-view .post-list .section-heading { height: 26px; margin-bottom: 26px; }
.guest-view .peek-post {
  grid-template-columns: 14px minmax(0, 1fr) auto;
  flex: 1;
  font-size: 13px;
  line-height: 16px;
}
.post-byline { display: block; margin-top: 5px; color: var(--peek-sub); font-size: 11px; }
@media (prefers-reduced-motion: reduce) {
  .hud-edge-root * { transition: none !important; animation: none !important; }
}
</style>
