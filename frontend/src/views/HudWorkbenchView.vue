<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  BookOpen,
  Calendar,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock,
  Compass,
  Copy,
  CreditCard,
  Droplets,
  ExternalLink,
  Eye,
  Flag,
  Flame,
  Loader2,
  Maximize2,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  Square,
  Star,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  X,
  Zap,
} from "lucide-vue-next";

import "../style.css";
import {
  type CourseExploreData,
  type CourseExploreItem,
  exploreCampusCourses,
} from "../api/campus_deep";
import {
  createConversation,
  streamConversationTurn,
  submitAnswerCorrection,
  submitAnswerFeedback,
  submitConsultationTicket,
} from "../api/chat";
import { isRecord } from "../api/guards";
import {
  type StudentBoardData,
  type StudentCanvasTodoItem,
  type StudentCourseSlot,
  type StudentPrefsState,
  type TimetableWeekMode,
  type TodoUrgency,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../api/studentBoard";
import type { AssistantMessageState } from "../components/AssistantMessageCard.vue";
import AssistantProse from "../components/AssistantProse.vue";
import HButton from "../components/ui/HButton.vue";
import HModal from "../components/ui/HModal.vue";
import { useAuthStore } from "../composables/useAuthStore";
import {
  type AnswerId,
  CORRECTION_REPORT_LABELS,
  CORRECTION_REPORT_TYPES,
  type ConfirmedFact,
  type ConversationId,
  type CorrectionReportType,
  type ToolTraceItem,
  type TurnId,
} from "../types/domain";

type WorkspaceViewMode = "overview" | "timetable" | "canvas" | "yourtj";
type CanvasFilterMode = "all" | "upcoming" | "overdue";

interface WorkbenchTurnState extends AssistantMessageState {
  readonly timestampHm: string;
}

interface WeekdayColumn {
  readonly weekday: number;
  readonly label: string;
  readonly shortLabel: string;
}

const VIEW_MODE_PILLS: readonly { readonly id: WorkspaceViewMode; readonly label: string }[] = [
  { id: "overview", label: "总览看板" },
  { id: "timetable", label: "周课表详情" },
  { id: "canvas", label: "Canvas 待办" },
  { id: "yourtj", label: "YourTJ 热门与查课" },
] as const;

const CANVAS_FILTER_PILLS: readonly { readonly id: CanvasFilterMode; readonly label: string }[] = [
  { id: "all", label: "全部" },
  { id: "upcoming", label: "即将截止" },
  { id: "overdue", label: "已逾期" },
] as const;

const WEEKDAY_COLUMNS: readonly WeekdayColumn[] = [
  { weekday: 1, label: "周一", shortLabel: "一" },
  { weekday: 2, label: "周二", shortLabel: "二" },
  { weekday: 3, label: "周三", shortLabel: "三" },
  { weekday: 4, label: "周四", shortLabel: "四" },
  { weekday: 5, label: "周五", shortLabel: "五" },
  { weekday: 6, label: "周六", shortLabel: "六" },
  { weekday: 7, label: "周日", shortLabel: "日" },
] as const;

interface TimetableSectionSlot {
  readonly section: number;
  readonly startTime: string;
  readonly endTime: string;
  readonly partBreakAfter: boolean;
}

const TONGJI_SECTIONS: readonly TimetableSectionSlot[] = [
  { section: 1, startTime: "08:00", endTime: "08:45", partBreakAfter: false },
  { section: 2, startTime: "08:50", endTime: "09:35", partBreakAfter: false },
  { section: 3, startTime: "10:00", endTime: "10:45", partBreakAfter: false },
  { section: 4, startTime: "10:50", endTime: "11:35", partBreakAfter: true },
  { section: 5, startTime: "13:30", endTime: "14:15", partBreakAfter: false },
  { section: 6, startTime: "14:20", endTime: "15:05", partBreakAfter: false },
  { section: 7, startTime: "15:30", endTime: "16:15", partBreakAfter: false },
  { section: 8, startTime: "16:20", endTime: "17:05", partBreakAfter: true },
  { section: 9, startTime: "18:30", endTime: "19:15", partBreakAfter: false },
  { section: 10, startTime: "19:20", endTime: "20:05", partBreakAfter: false },
  { section: 11, startTime: "20:10", endTime: "20:55", partBreakAfter: false },
  { section: 12, startTime: "21:00", endTime: "21:45", partBreakAfter: false },
] as const;

const AI_STARTER_CHIPS = [
  "今天还有什么课和 DDL？",
  "帮我查《数据结构》选课评价",
  "图书馆几点开门？",
  "四平到嘉定班车时刻",
] as const;

const COURSE_QUICK_KEYWORDS = ["数据结构", "机器学习", "高等数学"] as const;

function buildClientDemoStudentBoard(
  week: TimetableWeekMode,
  prefs: StudentPrefsState,
): StudentBoardData {
  const customRoom =
    prefs.dormBuilding.length > 0 || prefs.dormRoom.length > 0
      ? [prefs.dormCampus, prefs.dormBuilding, prefs.dormRoom].filter((s) => s.length > 0).join(" ")
      : "嘉定 友园8号楼 422";

  const isThisWeek = week === "this";
  const weekNumber = isThisWeek ? 8 : 9;

  return {
    generatedAt: new Date().toISOString(),
    isDemoData: true,
    authState: {
      authenticated: false,
      tongjiConnected: false,
      userName: "同济演示同学",
      sites: { jw: "demo", canvas: "demo", card: "demo", space: "ok" },
    },
    currentOrNextClass: isThisWeek
      ? {
          state: "in_progress",
          courseName: "数据结构与算法",
          statusLabel: "正在上课",
          timeRange: "10:00 - 11:35",
          room: "济事楼 430",
          sectionLabel: "3-4节",
          campus: "嘉定",
          progressPercent: 62,
        }
      : {
          state: "upcoming",
          courseName: "操作系统原理",
          statusLabel: "下节 08:00",
          timeRange: "08:00 - 09:35",
          room: "博楼 B204",
          sectionLabel: "1-2节",
          campus: "嘉定",
          progressPercent: 0,
        },
    weekTimetable: {
      semesterLabel: "2025-2026学年第二学期",
      weekNumber,
      weekMode: week,
      todayWeekday: 3,
      courses: [
        {
          id: `demo-${week}-1`,
          courseName: "操作系统原理",
          shortName: "操作系统",
          teacher: "张伟",
          room: "博楼 B204",
          campus: "嘉定",
          weekday: 1,
          startSection: 1,
          endSection: 2,
          timeRange: "08:00 - 09:35",
          isCurrent: false,
          isNext: !isThisWeek,
        },
        {
          id: `demo-${week}-2`,
          courseName: "软件工程导论",
          shortName: "软件工程",
          teacher: "刘琴",
          room: "安楼 A305",
          campus: "嘉定",
          weekday: 2,
          startSection: 5,
          endSection: 6,
          timeRange: "13:30 - 15:05",
          isCurrent: false,
          isNext: false,
        },
        {
          id: `demo-${week}-3`,
          courseName: "数据结构与算法",
          shortName: "数据结构",
          teacher: "王磊",
          room: "济事楼 430",
          campus: "嘉定",
          weekday: 3,
          startSection: 3,
          endSection: 4,
          timeRange: "10:00 - 11:35",
          isCurrent: isThisWeek,
          isNext: false,
        },
        {
          id: `demo-${week}-4`,
          courseName: "计算机网络",
          shortName: "计算机网络",
          teacher: "陈明",
          room: "通达馆 103",
          campus: "嘉定",
          weekday: 3,
          startSection: 7,
          endSection: 8,
          timeRange: "15:25 - 17:00",
          isCurrent: false,
          isNext: isThisWeek,
        },
        {
          id: `demo-${week}-5`,
          courseName: "人工智能与大模型实践",
          shortName: "大模型实践",
          teacher: "周航",
          room: "南楼 211",
          campus: "四平",
          weekday: 4,
          startSection: 9,
          endSection: 11,
          timeRange: "18:30 - 21:05",
          isCurrent: false,
          isNext: false,
        },
        {
          id: `demo-${week}-6`,
          courseName: "概率论与数理统计",
          shortName: "概率统计",
          teacher: "林芳",
          room: "广楼 G108",
          campus: "嘉定",
          weekday: 5,
          startSection: 1,
          endSection: 2,
          timeRange: "08:00 - 09:35",
          isCurrent: false,
          isNext: false,
        },
      ],
    },
    canvasTodos: {
      status: "ok",
      totalPending: 4,
      overdueCount: 1,
      officialUrl: "https://canvas.tongji.edu.cn/",
      items: [
        {
          id: "demo-todo-1",
          title: "红黑树与跳表性能对比实验报告",
          courseName: "数据结构与算法",
          dueAt: null,
          dueLabel: "今天 23:59",
          urgency: "critical",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/101/assignments/1",
        },
        {
          id: "demo-todo-2",
          title: "进程调度与信号量同步 Lab 2",
          courseName: "操作系统原理",
          dueAt: null,
          dueLabel: "明天 20:00",
          urgency: "high",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/102/assignments/2",
        },
        {
          id: "demo-todo-3",
          title: "需求分析规约与顺序图小组互评",
          courseName: "软件工程导论",
          dueAt: null,
          dueLabel: "3天后",
          urgency: "medium",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/103/assignments/3",
        },
        {
          id: "demo-todo-4",
          title: "贝叶斯估计在线测验 Quiz 3",
          courseName: "概率论与数理统计",
          dueAt: null,
          dueLabel: "已逾期 1 天",
          urgency: "critical",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/104/assignments/4",
        },
      ],
    },
    cardBalance: {
      status: "ok",
      balanceText: "¥ 86.50",
      subtitle: "校园一卡通 · 状态正常",
      officialUrl: "https://yikatong.tongji.edu.cn/",
    },
    dormBalance: {
      status: "ok",
      electricityText: "电 48.2 度",
      waterText: "水 9.4 吨",
      roomLabel: customRoom,
      notice: null,
    },
    yourtjHot: {
      status: "ok",
      officialUrl: "https://f.yourtj.de/?sort=hot",
      items: [
        {
          id: "demo-hot-1",
          title: "2026 春季学期跨校区选课与嘉定—四平班车避坑指南",
          category: "选课攻略",
          author: "jiading_walker",
          replyCount: 46,
          viewCount: 1820,
          likeCount: 93,
          url: "https://f.yourtj.de/d/1024",
        },
        {
          id: "demo-hot-2",
          title: "数据结构与算法期末复习重点与历年实验评分细则汇总",
          category: "学习交流",
          author: "cs_tongji",
          replyCount: 31,
          viewCount: 1340,
          likeCount: 78,
          url: "https://f.yourtj.de/d/1025",
        },
        {
          id: "demo-hot-3",
          title: "嘉定友园食堂夜宵窗口上新测评",
          category: "校园生活",
          author: "foodie_tj",
          replyCount: 19,
          viewCount: 860,
          likeCount: 41,
          url: "https://f.yourtj.de/d/1026",
        },
      ],
    },
  };
}

function formatClockHm(date: Date): string {
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function extractIsoHm(iso: string | null | undefined): string | null {
  if (typeof iso !== "string") return null;
  const match = /T(\d{2}:\d{2})/.exec(iso);
  return match?.[1] ?? null;
}

function postNativeDesktopMessage(message: Record<string, unknown>): boolean {
  if (typeof window === "undefined" || !isRecord(window)) {
    return false;
  }
  const webkit = window["webkit"];
  if (!isRecord(webkit)) return false;
  const handlers = webkit["messageHandlers"];
  if (!isRecord(handlers)) return false;
  const tongjiHud = handlers["tongjiHud"];
  if (!isRecord(tongjiHud)) return false;
  const postFn = tongjiHud["postMessage"];
  if (typeof postFn !== "function") return false;
  postFn.call(tongjiHud, message);
  return true;
}

function handleExternalLinkClick(event: MouseEvent, url: string): void {
  if (url.length === 0) return;
  if (postNativeDesktopMessage({ action: "openExternal", url })) {
    event.preventDefault();
  }
}

function formatCardBalanceText(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0 || trimmed === "--") return "--";
  if (/^[¥￥]/u.test(trimmed)) return trimmed;
  return `¥ ${trimmed}`;
}

function formatElectricityText(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0 || trimmed === "--") return "电 --";
  if (trimmed.startsWith("电")) return trimmed;
  return `电 ${trimmed}`;
}

function formatWaterText(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0 || trimmed === "--") return "水 --";
  if (trimmed.startsWith("水")) return trimmed;
  return `水 ${trimmed}`;
}

function isTodoItemOverdue(item: StudentCanvasTodoItem, referenceIso: string): boolean {
  if (item.submitted) return false;
  const label = item.dueLabel.trim();
  if (label.includes("逾期") || label.includes("过期") || label.includes("已截止")) {
    return true;
  }
  if (
    label.includes("今天") ||
    label.includes("明天") ||
    label.includes("后天") ||
    label.includes("天后") ||
    label.includes("小时") ||
    label.includes("本周") ||
    label.includes("下周")
  ) {
    return false;
  }
  if (item.dueAt !== null) {
    const dueMs = Date.parse(item.dueAt);
    const refMs = Date.parse(referenceIso);
    if (Number.isFinite(dueMs) && Number.isFinite(refMs)) {
      return dueMs < refMs;
    }
  }
  return false;
}

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const studentPrefs = useStudentPrefs();
const lifecycleController = new AbortController();

// Student Board state
const board = ref<StudentBoardData>(createFallbackStudentBoard());
const boardLoading = ref(false);
const boardError = ref<string | null>(null);
const boardLatencyMs = ref<number>(2);
const weekMode = ref<TimetableWeekMode>("this");
const viewMode = ref<WorkspaceViewMode>("overview");
const canvasFilter = ref<CanvasFilterMode>("all");
const selectedCourse = ref<StudentCourseSlot | null>(null);

// YourTJ Quick Course Search with < 1 ms SWR Cache
const courseSwrCache = new Map<string, CourseExploreData>();
const courseSearchQuery = ref("");
const courseSearchLoading = ref(false);
const courseSearchError = ref<string | null>(null);
const courseSearchResult = ref<CourseExploreData | null>(null);
const courseSearchLatencyLabel = ref<string | null>(null);
let courseSearchController: AbortController | null = null;

// Docked Right Multi-Turn AI Assistant state
const assistantCollapsed = ref(false);
const activeConversationId = ref<ConversationId | null>(null);
const useTongjiCli = ref(true);
const inputQuestion = ref("");
const messagesByConversation = ref<Record<string, WorkbenchTurnState[]>>({});
const expandedCitationsByTurn = ref<Readonly<Record<string, boolean>>>({});
const copiedTurnId = ref<string | null>(null);
const showJumpToLatest = ref(false);
const activeStreamController = shallowRef<AbortController | null>(null);
const streamScrollContainer = ref<HTMLElement | null>(null);
const composerInputRef = ref<HTMLTextAreaElement | null>(null);
const toastMessage = ref<string | null>(null);

// Correction modal state
const correctionModalOpen = ref(false);
const correctionTargetAnswerId = ref<AnswerId | null>(null);
const correctionReportType = ref<CorrectionReportType>("location_error");
const correctionDescription = ref("");
const correctionSubmitting = ref(false);
const correctionError = ref<string | null>(null);

const effectiveAuthenticated = computed<boolean>(
  () => auth.isAuthenticated.value || board.value.authState.authenticated,
);

const isDemoActive = computed<boolean>(
  () => studentPrefs.prefs.value.demoMode || board.value.isDemoData,
);

const showUnauthActionStrip = computed<boolean>(
  () => !effectiveAuthenticated.value && !isDemoActive.value,
);

const hasDormPrefsBound = computed<boolean>(() => {
  const p = studentPrefs.prefs.value;
  return p.dormBuilding.trim().length > 0 || p.dormRoom.trim().length > 0;
});

const isDormConfigured = computed<boolean>(
  () =>
    board.value.dormBalance.status !== "unconfigured" ||
    hasDormPrefsBound.value ||
    board.value.isDemoData,
);

const formattedCardBalance = computed<string>(() =>
  formatCardBalanceText(board.value.cardBalance.balanceText),
);

const formattedCardStatusLabel = computed<string>(() => {
  switch (board.value.cardBalance.status) {
    case "ok":
      return "已同步";
    case "low":
    case "warning":
      return "余额偏低";
    case "login_required":
      return "待登录";
    default:
      return isDemoActive.value ? "演示预览" : "待同步";
  }
});

const formattedElectricity = computed<string>(() =>
  formatElectricityText(board.value.dormBalance.electricityText),
);

const formattedWater = computed<string>(() =>
  formatWaterText(board.value.dormBalance.waterText),
);

const filteredCanvasTodos = computed<readonly StudentCanvasTodoItem[]>(() => {
  const all = board.value.canvasTodos.items;
  const refIso = board.value.generatedAt;
  switch (canvasFilter.value) {
    case "all":
      return all;
    case "upcoming":
      return all.filter((item) => !item.submitted && !isTodoItemOverdue(item, refIso));
    case "overdue":
      return all.filter((item) => isTodoItemOverdue(item, refIso));
    default: {
      const _exhaustive: never = canvasFilter.value;
      return _exhaustive;
    }
  }
});

interface PlacedWorkbenchCourse {
  readonly course: StudentCourseSlot;
  readonly weekdayColumn: number;
  readonly startRow: number;
  readonly endRowExclusive: number;
  readonly overlapIndex: number;
  readonly overlapCount: number;
}

const visibleTimetableSections = computed<readonly TimetableSectionSlot[]>(() => {
  const maxEnd = board.value.weekTimetable.courses.reduce(
    (acc, slot) => Math.max(acc, slot.endSection),
    11,
  );
  const count = Math.min(12, Math.max(11, maxEnd));
  return TONGJI_SECTIONS.slice(0, count);
});

const placedWorkbenchCourses = computed<readonly PlacedWorkbenchCourse[]>(() => {
  const maxSec = visibleTimetableSections.value.length;
  const byDay = new Map<number, StudentCourseSlot[]>();
  for (const slot of board.value.weekTimetable.courses) {
    const day = Math.max(1, Math.min(7, Math.round(slot.weekday)));
    const list = byDay.get(day);
    if (list !== undefined) {
      list.push(slot);
    } else {
      byDay.set(day, [slot]);
    }
  }

  const placed: PlacedWorkbenchCourse[] = [];
  for (const [day, dayCourses] of byDay.entries()) {
    const sorted = [...dayCourses].sort(
      (a, b) => a.startSection - b.startSection || b.endSection - a.endSection,
    );
    // Cluster overlapping courses on the same weekday so genuine conflicts sit side-by-side cleanly.
    let cluster: StudentCourseSlot[] = [];
    let clusterMaxEnd = 0;

    const flushCluster = (): void => {
      if (cluster.length === 0) return;
      const count = cluster.length;
      cluster.forEach((course, idx) => {
        const startSec = Math.max(1, Math.min(maxSec, Math.round(course.startSection)));
        const endSec = Math.max(startSec, Math.min(maxSec, Math.round(course.endSection)));
        placed.push({
          course,
          weekdayColumn: day + 1,
          startRow: startSec,
          endRowExclusive: endSec + 1,
          overlapIndex: idx,
          overlapCount: count,
        });
      });
      cluster = [];
      clusterMaxEnd = 0;
    };

    for (const course of sorted) {
      if (cluster.length > 0 && course.startSection > clusterMaxEnd) {
        flushCluster();
      }
      cluster.push(course);
      clusterMaxEnd = Math.max(clusterMaxEnd, course.endSection);
    }
    flushCluster();
  }
  return placed;
});

function formatWeekdayLabel(weekday: number): string {
  return WEEKDAY_COLUMNS.find((col) => col.weekday === weekday)?.label ?? `周${weekday}`;
}

function formatSectionRange(course: StudentCourseSlot): string {
  return course.startSection === course.endSection
    ? `第${course.startSection}节`
    : `${course.startSection}-${course.endSection}节`;
}

function campusPillClass(campus: string): string {
  if (campus.includes("嘉定")) {
    return "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]";
  }
  if (campus.includes("四平")) {
    return "bg-accent-soft text-accent-soft-foreground";
  }
  return "bg-default text-muted";
}

function todoUrgencyBadgeClass(item: StudentCanvasTodoItem): string {
  if (isTodoItemOverdue(item, board.value.generatedAt) || item.urgency === "critical") {
    return "bg-danger-soft text-danger-soft-foreground";
  }
  const urgency: TodoUrgency = item.urgency;
  switch (urgency) {
    case "high":
      return "bg-warning-soft text-warning-soft-foreground";
    case "medium":
      return "bg-accent-soft text-accent-soft-foreground";
    case "low":
      return "bg-default text-muted";
  }
}

function heroClassCardClasses(): string {
  switch (board.value.currentOrNextClass.state) {
    case "in_progress":
      return "hud-glow-card-active bg-success-soft hover:bg-success-soft-hover";
    case "upcoming":
      return "hud-glow-card-upcoming bg-accent-soft hover:bg-accent-soft-hover";
    case "done_today":
    case "auth_required":
      return "bg-surface hover:bg-surface-hover";
    default: {
      const _exhaustive: never = board.value.currentOrNextClass.state;
      return _exhaustive;
    }
  }
}

function heroClassPillClasses(): string {
  switch (board.value.currentOrNextClass.state) {
    case "in_progress":
      return "bg-success-soft-hover text-success-soft-foreground";
    case "upcoming":
      return "bg-accent-soft-hover text-accent-soft-foreground";
    case "done_today":
      return "bg-success-soft text-success-soft-foreground";
    case "auth_required":
      return "bg-default text-muted";
    default: {
      const _exhaustive: never = board.value.currentOrNextClass.state;
      return _exhaustive;
    }
  }
}

function showToast(text: string): void {
  toastMessage.value = text;
  if (typeof window !== "undefined") {
    window.setTimeout(() => {
      if (toastMessage.value === text) {
        toastMessage.value = null;
      }
    }, 3200);
  }
}

let activeBoardFetchId = 0;
let forceLiveInFlight = false;
let suppressDemoWatchOnce = false;

async function loadStudentBoard(options: { readonly forceLive?: boolean } = {}): Promise<void> {
  if (options.forceLive !== true && forceLiveInFlight) {
    return;
  }
  const fetchId = ++activeBoardFetchId;
  if (options.forceLive === true) {
    forceLiveInFlight = true;
  }
  boardLoading.value = true;
  boardError.value = null;
  const prefs = studentPrefs.prefs.value;
  const targetWeek = weekMode.value;
  const useDemo = options.forceLive === true ? false : prefs.demoMode;
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();

  try {
    const res = await fetchStudentBoard(
      {
        week: targetWeek,
        demo: useDemo,
        dormCampus: prefs.dormCampus,
        dormBuilding: prefs.dormBuilding,
        dormFloor: prefs.dormFloor,
        dormRoom: prefs.dormRoom,
      },
      { signal: lifecycleController.signal },
    );

    if (fetchId !== activeBoardFetchId) return;

    const elapsed = Math.max(
      1,
      Math.round((typeof performance !== "undefined" ? performance.now() : Date.now()) - startedAt),
    );
    boardLatencyMs.value = Math.min(elapsed, 99);

    if (res.ok) {
      board.value = res.value;
      selectedCourse.value = null;
      if (!res.value.isDemoData) {
        auth.syncSitesFromBoard(res.value.authState.sites, res.value.authState.authenticated);
      }
      if (
        options.forceLive === true &&
        !res.value.isDemoData &&
        res.value.authState.authenticated &&
        prefs.demoMode
      ) {
        suppressDemoWatchOnce = true;
        studentPrefs.setDemoMode(false);
      }
      if (res.value.weekTimetable.semesterLabel.length > 0) {
        auth.setSemesterWeekPill(
          `${res.value.weekTimetable.semesterLabel} · 第 ${res.value.weekTimetable.weekNumber} 教学周`,
        );
      }
    } else if (useDemo) {
      board.value = buildClientDemoStudentBoard(targetWeek, prefs);
      selectedCourse.value = null;
    } else if (!lifecycleController.signal.aborted) {
      boardError.value = res.reason;
    }
  } finally {
    if (options.forceLive === true && fetchId === activeBoardFetchId) {
      forceLiveInFlight = false;
    }
    if (fetchId === activeBoardFetchId) {
      boardLoading.value = false;
    }
  }
}

function switchWeekMode(next: TimetableWeekMode): void {
  if (weekMode.value === next) return;
  weekMode.value = next;
}

function toggleDemoMode(enabled: boolean): void {
  studentPrefs.setDemoMode(enabled);
}

function navigateToSettings(): void {
  void router.push("/settings");
}

function handleHeroClassClick(): void {
  if (board.value.currentOrNextClass.state === "auth_required" && !isDemoActive.value) {
    auth.openAuthModal();
    return;
  }
  viewMode.value = "timetable";
}

function selectCourseSlot(course: StudentCourseSlot): void {
  selectedCourse.value = selectedCourse.value?.id === course.id ? null : course;
}

function prefillAssistantPrompt(prompt: string): void {
  assistantCollapsed.value = false;
  inputQuestion.value = prompt;
  void nextTick(() => {
    composerInputRef.value?.focus();
  });
}

function handleCourseAskAi(course: StudentCourseSlot): void {
  const teacherPart = course.teacher.length > 0 ? `（${course.teacher}）` : "";
  prefillAssistantPrompt(
    `帮我查《${course.courseName}》${teacherPart}的选课评价与近期 Canvas 作业安排`,
  );
  selectedCourse.value = null;
}

function handleCourseSearchYourtj(course: StudentCourseSlot): void {
  selectedCourse.value = null;
  if (viewMode.value === "timetable") {
    viewMode.value = "overview";
  }
  void runYourtjCourseSearch(course.courseName);
}

function prefillFromCanvasTodo(todo: StudentCanvasTodoItem): void {
  prefillAssistantPrompt(
    `帮我梳理《${todo.courseName}》Canvas 作业「${todo.title}」（截止：${todo.dueLabel}）的完成要点`,
  );
}

async function runYourtjCourseSearch(presetKeyword?: string): Promise<void> {
  if (presetKeyword !== undefined) {
    courseSearchQuery.value = presetKeyword;
  }
  const keyword = courseSearchQuery.value.trim();
  if (keyword.length === 0) return;

  courseSearchError.value = null;
  const normalizedKey = keyword.toLowerCase();
  const cached = courseSwrCache.get(normalizedKey);
  if (cached !== undefined) {
    courseSearchResult.value = cached;
    courseSearchLatencyLabel.value = "< 1 ms · SWR";
  } else {
    courseSearchLoading.value = true;
  }

  courseSearchController?.abort();
  const controller = new AbortController();
  courseSearchController = controller;
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();

  try {
    const res = await exploreCampusCourses(keyword, { signal: controller.signal });
    if (courseSearchController !== controller) return;
    if (res.ok && res.value.data !== null) {
      courseSwrCache.set(normalizedKey, res.value.data);
      courseSearchResult.value = res.value.data;
      if (cached === undefined) {
        const ms = Math.max(
          1,
          Math.round(
            (typeof performance !== "undefined" ? performance.now() : Date.now()) - startedAt,
          ),
        );
        courseSearchLatencyLabel.value = `${ms} ms`;
      }
    } else if (cached === undefined) {
      courseSearchError.value = res.ok ? (res.value.notice ?? "暂未检索到相关课程评价") : res.reason;
    }
  } catch {
    if (!controller.signal.aborted && cached === undefined) {
      courseSearchError.value = "暂未连接课程口碑检索服务";
    }
  } finally {
    if (courseSearchController === controller) {
      courseSearchLoading.value = false;
    }
  }
}

function formatCourseRating(item: CourseExploreItem): string {
  if (item.ratingLabel !== null && item.ratingLabel.trim().length > 0) {
    const trimmed = item.ratingLabel.trim();
    return /^\d+(?:\.\d+)?$/u.test(trimmed) ? `${trimmed} 分` : trimmed;
  }
  if (item.rating !== null && Number.isFinite(item.rating)) {
    return `${item.rating.toFixed(1)} 分`;
  }
  return "社区评课";
}

// Docked Multi-Turn AI Assistant helpers
const currentMessages = computed<readonly WorkbenchTurnState[]>(() => {
  const key = activeConversationId.value ?? "draft";
  return messagesByConversation.value[key] ?? [];
});

const isStreaming = computed<boolean>(() => activeStreamController.value !== null);
const sending = isStreaming;

const latestEndToEndMs = computed<number>(() => {
  for (let i = currentMessages.value.length - 1; i >= 0; i -= 1) {
    const ms = currentMessages.value[i]?.answer?.timingMs?.endToEndMs;
    if (ms !== null && ms !== undefined) {
      return Math.max(1, Math.round(ms));
    }
  }
  return boardLatencyMs.value;
});

function turnTraces(msg: AssistantMessageState): readonly ToolTraceItem[] {
  if (msg.answer !== null && msg.answer.toolTraces.length > 0) {
    return msg.answer.toolTraces;
  }
  return msg.liveTraces;
}

function getConfirmedFacts(msg: AssistantMessageState): readonly ConfirmedFact[] {
  const outcome = msg.answer?.outcome;
  if (outcome === undefined) return [];
  if (
    outcome.resultType === "complete" ||
    outcome.resultType === "partial_missing" ||
    outcome.resultType === "partial_pending_change"
  ) {
    return outcome.confirmedFacts;
  }
  return [];
}

function displayProseText(msg: AssistantMessageState): string {
  if (msg.streamText.trim().length > 0) {
    return msg.streamText.trim();
  }
  const summary = (msg.answer?.summaryText ?? "").trim();
  if (summary.length > 0) {
    return summary;
  }
  const facts = getConfirmedFacts(msg);
  if (facts.length > 0) {
    return facts.map((fact) => fact.statement).join("\n");
  }
  return "";
}

function formatTurnLatency(msg: AssistantMessageState): string {
  const ms = msg.answer?.timingMs?.endToEndMs;
  if (ms === null || ms === undefined) {
    return `${boardLatencyMs.value} ms`;
  }
  return Number.isInteger(ms) ? `${ms} ms` : `${ms.toFixed(1)} ms`;
}

function toggleCitationDisclosure(localId: string): void {
  expandedCitationsByTurn.value = {
    ...expandedCitationsByTurn.value,
    [localId]: !(expandedCitationsByTurn.value[localId] ?? false),
  };
}

function isCitationExpanded(localId: string): boolean {
  return expandedCitationsByTurn.value[localId] === true;
}

function isStreamNearBottom(): boolean {
  const el = streamScrollContainer.value;
  if (el === null) return true;
  return el.scrollHeight - el.scrollTop - el.clientHeight < 96;
}

function handleStreamScroll(): void {
  showJumpToLatest.value = !isStreamNearBottom();
}

function scrollToLatestTurn(force = false): void {
  void nextTick(() => {
    const el = streamScrollContainer.value;
    if (el === null) return;
    if (force || !showJumpToLatest.value) {
      el.scrollTop = el.scrollHeight;
      showJumpToLatest.value = false;
    }
  });
}

function resizeComposerInput(): void {
  const el = composerInputRef.value;
  if (el === null) return;
  el.style.height = "auto";
  const nextHeight = Math.min(Math.max(el.scrollHeight, 24), 132);
  el.style.height = `${nextHeight}px`;
}

async function handleCopyTurnAnswer(msg: WorkbenchTurnState): Promise<void> {
  const text = displayProseText(msg).trim();
  if (text.length === 0) return;
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard !== undefined) {
      await navigator.clipboard.writeText(text);
      copiedTurnId.value = msg.localId;
      window.setTimeout(() => {
        if (copiedTurnId.value === msg.localId) {
          copiedTurnId.value = null;
        }
      }, 1500);
    }
  } catch {
    // Ignore restricted clipboard contexts.
  }
}

function openFullScreenAssistant(): void {
  void router.push("/chat");
}

watch(inputQuestion, () => {
  void nextTick(resizeComposerInput);
});

function updateMessage(
  bucketKey: string,
  localId: string,
  updater: (prev: WorkbenchTurnState) => WorkbenchTurnState,
): void {
  const existing = messagesByConversation.value[bucketKey] ?? [];
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [bucketKey]: existing.map((item) => (item.localId === localId ? updater(item) : item)),
  };
}

function stopStreaming(): void {
  if (activeStreamController.value !== null) {
    activeStreamController.value.abort();
    activeStreamController.value = null;
  }
}

function startNewConversation(): void {
  stopStreaming();
  activeConversationId.value = null;
  messagesByConversation.value = {
    ...messagesByConversation.value,
    draft: [],
  };
  inputQuestion.value = "";
}

async function sendQuestion(explicitQuestion?: string): Promise<void> {
  const text = (explicitQuestion ?? inputQuestion.value).trim();
  if (text.length === 0 || isStreaming.value) {
    return;
  }
  assistantCollapsed.value = false;

  if (!effectiveAuthenticated.value) {
    inputQuestion.value = text;
    auth.openAuthModal();
    return;
  }

  let convId = activeConversationId.value;
  if (convId === null) {
    const created = await createConversation(null);
    if (!created.ok) {
      showToast(created.reason);
      return;
    }
    convId = created.value.conversationId;
    activeConversationId.value = convId;
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: [],
    };
  }

  inputQuestion.value = "";
  const localId = `wb-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const initialMsg: WorkbenchTurnState = {
    localId,
    question: text,
    timestampHm: formatClockHm(new Date()),
    streaming: true,
    aborted: false,
    streamText: "",
    liveTraces: [],
    evidenceCount: null,
    errorMessage: null,
    answer: null,
    feedback: null,
    consultationSubmitted: false,
  };

  const prevList = messagesByConversation.value[convId] ?? [];
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [convId]: [...prevList, initialMsg],
  };
  scrollToLatestTurn(true);

  const streamController = new AbortController();
  activeStreamController.value = streamController;

  try {
    const result = await streamConversationTurn(
      {
        conversationId: convId,
        question: text,
        useTongjiCli: useTongjiCli.value,
        onEvent: (event) => {
          switch (event.type) {
            case "turn.started":
              break;
            case "tool.executed": {
              const toolHm = extractIsoHm(event.traces[0]?.fetchedAt);
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                timestampHm: toolHm ?? prev.timestampHm,
                liveTraces: [...prev.liveTraces, ...event.traces],
              }));
              break;
            }
            case "evidence.retrieved":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                evidenceCount: event.count,
              }));
              break;
            case "answer.delta":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                streamText: prev.streamText + event.delta,
              }));
              scrollToLatestTurn();
              break;
            case "turn.completed": {
              if (activeStreamController.value === streamController) {
                activeStreamController.value = null;
              }
              const completedToolHm = extractIsoHm(event.answer.toolTraces[0]?.fetchedAt);
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                timestampHm: completedToolHm ?? prev.timestampHm,
                streaming: false,
                answer: event.answer,
              }));
              scrollToLatestTurn();
              break;
            }
            case "turn.error":
              if (activeStreamController.value === streamController) {
                activeStreamController.value = null;
              }
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                streaming: false,
                errorMessage: `${event.message} (${event.code})`,
              }));
              break;
            default: {
              const _exhaustive: never = event;
              return _exhaustive;
            }
          }
        },
      },
      { signal: streamController.signal },
    );

    if (!result.ok) {
      updateMessage(convId, localId, (prev) => ({
        ...prev,
        streaming: false,
        errorMessage: result.reason,
      }));
    } else {
      updateMessage(convId, localId, (prev) => ({
        ...prev,
        streaming: false,
      }));
    }
  } catch {
    const wasAborted = streamController.signal.aborted;
    updateMessage(convId, localId, (prev) => ({
      ...prev,
      streaming: false,
      aborted: wasAborted,
      errorMessage: wasAborted ? null : "连接问答流失败，请确认本地后端服务已启动。",
    }));
  } finally {
    if (activeStreamController.value === streamController) {
      activeStreamController.value = null;
    }
  }
}

function handleComposerKeydown(event: KeyboardEvent): void {
  if (event.isComposing || event.keyCode === 229) {
    return;
  }
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void sendQuestion();
  }
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  const res = await submitAnswerFeedback(answerId, helpful);
  if (res.ok) {
    const list = messagesByConversation.value[convId] ?? [];
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: list.map((m) =>
        m.answer?.answerId === answerId ? { ...m, feedback: helpful } : m,
      ),
    };
    showToast(helpful ? "已记录有帮助反馈" : "已记录无帮助反馈");
  }
}

function openCorrectionModal(answerId: AnswerId): void {
  correctionTargetAnswerId.value = answerId;
  correctionReportType.value = "location_error";
  correctionDescription.value = "";
  correctionError.value = null;
  correctionModalOpen.value = true;
}

async function handleSubmitCorrection(): Promise<void> {
  if (correctionTargetAnswerId.value === null) return;
  const desc = correctionDescription.value.trim();
  if (desc.length === 0) {
    correctionError.value = "请填写具体纠错说明。";
    return;
  }
  correctionSubmitting.value = true;
  correctionError.value = null;
  try {
    const res = await submitAnswerCorrection(correctionTargetAnswerId.value, {
      reportType: correctionReportType.value,
      description: desc,
    });
    if (res.ok) {
      correctionModalOpen.value = false;
      showToast("纠错信息已提交审核");
    } else {
      correctionError.value = res.reason;
    }
  } catch {
    correctionError.value = "提交纠错失败，请检查网络连接。";
  } finally {
    correctionSubmitting.value = false;
  }
}

async function handleSubmitConsultation(turnId: TurnId, question: string): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  const res = await submitConsultationTicket(turnId, question);
  if (res.ok) {
    const list = messagesByConversation.value[convId] ?? [];
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: list.map((m) =>
        m.answer?.turnId === turnId ? { ...m, consultationSubmitted: true } : m,
      ),
    };
    showToast("人工咨询请求已提交");
  }
}

function handleDesktopOpenAuthEvent(): void {
  auth.openAuthModal();
}

function handleAuthSucceededEvent(): void {
  void loadStudentBoard({ forceLive: true });
}

watch(
  () =>
    [
      weekMode.value,
      studentPrefs.prefs.value.demoMode,
      studentPrefs.prefs.value.dormCampus,
      studentPrefs.prefs.value.dormBuilding,
      studentPrefs.prefs.value.dormFloor,
      studentPrefs.prefs.value.dormRoom,
      auth.authVersion.value,
    ] as const,
  () => {
    if (suppressDemoWatchOnce) {
      suppressDemoWatchOnce = false;
      return;
    }
    void loadStudentBoard();
  },
);

onMounted(async () => {
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:open-auth", handleDesktopOpenAuthEvent);
    window.addEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  await loadStudentBoard();

  const rawQ = route.query["q"];
  const qText = typeof rawQ === "string" ? rawQ.trim() : "";
  if (qText.length > 0) {
    assistantCollapsed.value = false;
    inputQuestion.value = qText;
    if (effectiveAuthenticated.value) {
      void sendQuestion(qText);
    }
  }
});

onUnmounted(() => {
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:open-auth", handleDesktopOpenAuthEvent);
    window.removeEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  courseSearchController?.abort();
  stopStreaming();
  lifecycleController.abort();
});
</script>

<template>
  <div
    data-testid="hud-workbench-shell"
    class="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-background text-foreground"
  >
    <!-- LEFT / CENTER: Student-First Workspace Dashboard -->
    <main
      data-testid="student-dashboard-pane"
      class="@container hud-bare-scroll flex-1 min-w-0 overflow-y-auto px-5 py-4 space-y-4"
    >
      <!-- Sleek Compact Unauthenticated CTA Strip (or Active Demo Preview Strip) -->
      <div
        v-if="showUnauthActionStrip"
        data-testid="unauth-action-strip"
        class="flex flex-wrap items-center justify-between gap-2.5 rounded-2xl bg-accent-soft px-4 py-2.5"
      >
        <div class="flex min-w-0 items-center gap-2 text-[12.5px]">
          <span class="h-2 w-2 shrink-0 rounded-full bg-accent" aria-hidden="true" />
          <span class="truncate text-foreground">
            一次统一认证即可自动同步 1系统课表、Canvas 待办与校园一卡通
          </span>
        </div>

        <div class="flex shrink-0 flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="demo-mode-toggle-btn"
            class="button button--tertiary button--sm !h-7 !px-3 !text-[11.5px] cursor-pointer"
            @click="toggleDemoMode(true)"
          >
            <Eye class="h-3 w-3" aria-hidden="true" />
            <span>开启演示数据预览</span>
          </button>

          <button
            type="button"
            data-testid="oneclick-login-btn"
            class="button button--primary button--sm !h-7 !px-3.5 !text-[12px] cursor-pointer"
            @click="auth.openAuthModal()"
          >
            <span>一键登录同济统一身份认证</span>
            <ArrowRight class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div
        v-else-if="isDemoActive"
        data-testid="demo-active-strip"
        class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-success-soft px-4 py-2 text-[12px]"
      >
        <div class="flex min-w-0 items-center gap-2">
          <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-success" aria-hidden="true" />
          <span class="truncate text-foreground">
            正在展示演示数据预览（课表、Canvas 待办、一卡通与宿舍水电样例）
          </span>
        </div>

        <div class="flex shrink-0 items-center gap-2">
          <button
            v-if="!effectiveAuthenticated"
            type="button"
            data-testid="oneclick-login-btn"
            class="button button--primary button--sm !h-[26px] !px-3 !text-[11.5px] cursor-pointer"
            @click="auth.openAuthModal()"
          >
            <span>一键登录同济统一身份认证</span>
          </button>

          <button
            type="button"
            data-testid="demo-mode-toggle-btn"
            class="button button--tertiary button--sm !h-[26px] !px-2.5 !text-[11px] cursor-pointer"
            @click="toggleDemoMode(false)"
          >
            关闭演示预览
          </button>
        </div>
      </div>

      <!-- Toast / Error Notice -->
      <div
        v-if="toastMessage !== null"
        role="status"
        class="rounded-2xl bg-success-soft px-3.5 py-2 text-[12px] text-success-soft-foreground"
      >
        {{ toastMessage }}
      </div>
      <div
        v-if="boardError !== null"
        role="alert"
        class="rounded-2xl bg-warning-soft px-3.5 py-2 text-[12px] text-warning-soft-foreground"
      >
        {{ boardError }}
      </div>

      <!-- 1. TOP HERO SUMMARY STRIP (4 Student-First Cards, HeroUI Native Surface) -->
      <section
        data-testid="hero-summary-strip"
        aria-label="今日学习生活核心概览"
        class="grid grid-cols-1 @[480px]:grid-cols-2 @[920px]:grid-cols-4 gap-3"
      >
        <!-- Card 1: Hero Current / Next Class -->
        <article
          data-testid="hero-card-class"
          :data-class-state="board.currentOrNextClass.state"
          :class="[
            'hud-spring-card relative flex min-w-0 flex-col justify-between rounded-[18px] p-4 cursor-pointer',
            heroClassCardClasses(),
          ]"
          @click="handleHeroClassClick"
        >
          <div class="space-y-1.5 min-w-0">
            <div class="flex items-center justify-between gap-1.5 min-w-0">
              <span
                data-testid="hero-class-status"
                :class="[
                  'inline-flex max-w-full items-center gap-1 truncate whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-semibold leading-none',
                  heroClassPillClasses(),
                ]"
              >
                <span
                  v-if="board.currentOrNextClass.state === 'in_progress'"
                  class="h-1.5 w-1.5 shrink-0 rounded-full bg-success"
                  aria-hidden="true"
                />
                <span
                  v-else-if="board.currentOrNextClass.state === 'upcoming'"
                  class="h-1.5 w-1.5 shrink-0 rounded-full bg-accent"
                  aria-hidden="true"
                />
                <span class="truncate">{{ board.currentOrNextClass.statusLabel }}</span>
              </span>

              <span
                v-if="board.currentOrNextClass.campus.length > 0"
                data-testid="hero-class-campus"
                :class="[
                  'shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[10.5px] font-medium leading-none',
                  campusPillClass(board.currentOrNextClass.campus),
                ]"
              >
                {{ board.currentOrNextClass.campus }}
              </span>
            </div>

            <h2
              data-testid="hero-class-name"
              class="truncate text-[16px] font-bold leading-snug tracking-tight text-foreground"
            >
              {{ board.currentOrNextClass.courseName }}
            </h2>
          </div>

          <div class="mt-2.5 space-y-1 min-w-0">
            <p
              v-if="board.currentOrNextClass.timeRange.length > 0"
              class="hud-tabular truncate text-[11.5px] leading-snug text-muted"
              :title="board.currentOrNextClass.timeRange"
            >
              {{ board.currentOrNextClass.timeRange }}
            </p>
            <div
              v-if="
                board.currentOrNextClass.room.length > 0 ||
                board.currentOrNextClass.sectionLabel.length > 0
              "
              class="hud-tabular flex items-center justify-between gap-2 text-[11.5px] leading-snug text-muted"
            >
              <span
                v-if="board.currentOrNextClass.room.length > 0"
                class="truncate font-medium text-foreground/90"
                :title="board.currentOrNextClass.room"
              >
                {{ board.currentOrNextClass.room }}
              </span>
              <span
                v-if="board.currentOrNextClass.sectionLabel.length > 0"
                class="shrink-0 whitespace-nowrap text-muted"
              >
                {{ board.currentOrNextClass.sectionLabel }}
              </span>
            </div>

            <div
              v-if="board.currentOrNextClass.state === 'in_progress'"
              class="h-[4px] w-full overflow-hidden rounded-full bg-fill"
            >
              <div
                data-testid="hero-class-progress"
                class="h-full rounded-full bg-success transition-all duration-300"
                :style="{ width: `${board.currentOrNextClass.progressPercent}%` }"
              />
            </div>
          </div>
        </article>

        <!-- Card 2: Canvas 待办 -->
        <article
          data-testid="hero-card-canvas"
          class="hud-spring-card flex min-w-0 flex-col justify-between rounded-[18px] bg-surface p-4 hover:bg-surface-hover"
        >
          <div class="space-y-1.5 min-w-0">
            <div class="flex items-center justify-between gap-1.5">
              <span class="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                <BookOpen class="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                <span>Canvas 待办</span>
              </span>

              <span
                v-if="board.canvasTodos.overdueCount > 0"
                data-testid="hero-canvas-overdue"
                class="hud-tabular shrink-0 whitespace-nowrap rounded-full bg-danger-soft px-2 py-0.5 text-[10.5px] font-semibold leading-none text-danger-soft-foreground"
              >
                {{ board.canvasTodos.overdueCount }} 项已逾期
              </span>
              <span
                v-else-if="board.canvasTodos.status !== 'login_required' || isDemoActive"
                data-testid="hero-canvas-overdue"
                class="shrink-0 whitespace-nowrap rounded-full bg-success-soft px-2 py-0.5 text-[10.5px] font-medium leading-none text-success-soft-foreground"
              >
                0 逾期
              </span>
            </div>

            <p
              data-testid="hero-canvas-count"
              class="hud-tabular truncate text-[18px] font-bold leading-snug tracking-tight text-foreground"
            >
              {{
                board.canvasTodos.status === "login_required" && !isDemoActive
                  ? "待登录同步"
                  : `${board.canvasTodos.totalPending} 项待办`
              }}
            </p>
          </div>

          <div class="mt-2.5 flex items-center justify-between gap-2 text-[11.5px]">
            <button
              type="button"
              class="truncate whitespace-nowrap text-muted transition-colors hover:text-foreground cursor-pointer"
              @click="viewMode = 'canvas'"
            >
              近 7 日截止清单
            </button>

            <a
              data-testid="hero-canvas-link"
              :href="board.canvasTodos.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap font-medium text-accent-soft-foreground hover:underline"
              @click="handleExternalLinkClick($event, board.canvasTodos.officialUrl)"
            >
              <span>打开 Canvas</span>
              <span aria-hidden="true">↗</span>
            </a>
          </div>
        </article>

        <!-- Card 3: 一卡通余额 -->
        <article
          data-testid="hero-card-balance"
          class="hud-spring-card flex min-w-0 flex-col justify-between rounded-[18px] bg-surface p-4 hover:bg-surface-hover"
        >
          <div class="space-y-1.5 min-w-0">
            <div class="flex items-center justify-between gap-1.5">
              <span class="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                <CreditCard class="h-3.5 w-3.5 shrink-0 text-success" aria-hidden="true" />
                <span>一卡通余额</span>
              </span>

              <div class="flex shrink-0 items-center gap-1">
                <span
                  data-testid="hero-card-status"
                  :class="[
                    'shrink-0 whitespace-nowrap rounded-full px-2 py-0.5 text-[10.5px] font-medium leading-none',
                    board.cardBalance.status === 'ok'
                      ? 'bg-success-soft text-success-soft-foreground'
                      : board.cardBalance.status === 'low' || board.cardBalance.status === 'warning'
                        ? 'bg-warning-soft text-warning-soft-foreground'
                        : 'bg-default text-muted',
                  ]"
                >
                  {{ formattedCardStatusLabel }}
                </span>

                <button
                  type="button"
                  data-testid="hero-card-sync-btn"
                  aria-label="同步一卡通余额"
                  title="立即同步"
                  :disabled="boardLoading"
                  class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground disabled:opacity-50 cursor-pointer"
                  @click="loadStudentBoard()"
                >
                  <RefreshCw :class="['h-3 w-3', boardLoading ? 'animate-spin' : '']" />
                </button>
              </div>
            </div>

            <p
              data-testid="hero-card-balance-value"
              class="hud-tabular truncate text-[18px] font-bold leading-snug tracking-tight text-foreground"
            >
              {{ formattedCardBalance }}
            </p>
          </div>

          <div class="mt-2.5 flex items-center justify-between gap-2 text-[11.5px] text-muted">
            <span class="truncate">{{ board.cardBalance.subtitle }}</span>
            <a
              :href="board.cardBalance.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="shrink-0 whitespace-nowrap text-muted transition-colors hover:text-foreground"
              @click="handleExternalLinkClick($event, board.cardBalance.officialUrl)"
            >
              充值 ↗
            </a>
          </div>
        </article>

        <!-- Card 4: 宿舍水电余额 -->
        <article
          data-testid="hero-card-dorm"
          class="hud-spring-card flex min-w-0 flex-col justify-between rounded-[18px] bg-surface p-4 hover:bg-surface-hover"
        >
          <div class="space-y-1.5 min-w-0">
            <div class="flex items-center justify-between gap-1.5">
              <span class="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                <Droplets class="h-3.5 w-3.5 shrink-0 text-accent-soft-foreground" aria-hidden="true" />
                <span>宿舍水电</span>
              </span>

              <button
                v-if="isDormConfigured"
                type="button"
                data-testid="hero-dorm-edit-btn"
                class="shrink-0 whitespace-nowrap rounded-full bg-default px-2 py-0.5 text-[10.5px] font-medium text-muted transition-colors hover:bg-default-hover hover:text-foreground cursor-pointer"
                @click="navigateToSettings()"
              >
                换绑
              </button>
            </div>

            <div
              v-if="isDormConfigured"
              data-testid="hero-dorm-balances"
              class="hud-tabular flex flex-nowrap items-baseline gap-x-2 overflow-hidden text-[15px] font-bold leading-snug text-foreground"
            >
              <span class="shrink-0 whitespace-nowrap">{{ formattedElectricity }}</span>
              <span class="shrink-0 text-muted" aria-hidden="true">·</span>
              <span class="truncate whitespace-nowrap">{{ formattedWater }}</span>
            </div>
            <p
              v-else
              class="text-[15px] font-semibold leading-snug text-muted"
            >
              未绑定寝室房间
            </p>
          </div>

          <div class="mt-2.5 flex items-center justify-between gap-2 text-[11.5px]">
            <span
              v-if="isDormConfigured"
              data-testid="hero-dorm-room-label"
              class="truncate text-muted"
              :title="board.dormBalance.roomLabel"
            >
              {{ board.dormBalance.roomLabel }}
            </span>

            <button
              v-else
              type="button"
              data-testid="hero-dorm-bind-btn"
              class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground transition-colors hover:underline cursor-pointer"
              @click="navigateToSettings()"
            >
              <span>去设置绑定寝室 →</span>
            </button>
          </div>
        </article>
      </section>

      <!-- COMPACT WORKSPACE TOOLBAR: View-Mode Pills + 本周/下周 Switcher + Quick Refresh -->
      <div
        data-testid="workspace-toolbar"
        class="flex flex-wrap items-center justify-between gap-2"
      >
        <div
          class="hud-seg-track flex flex-wrap items-center gap-0.5"
          role="tablist"
          aria-label="学生工作台视图切换"
        >
          <button
            v-for="pill in VIEW_MODE_PILLS"
            :key="pill.id"
            type="button"
            role="tab"
            :aria-selected="viewMode === pill.id"
            :data-testid="`view-mode-${pill.id}`"
            :class="[
              'hud-seg-pill',
              viewMode === pill.id ? 'hud-seg-pill-active' : '',
            ]"
            @click="viewMode = pill.id"
          >
            {{ pill.label }}
          </button>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <span
            data-testid="timetable-semester-label"
            class="hud-tabular hidden sm:inline-block text-[11.5px] text-muted"
          >
            {{ board.weekTimetable.semesterLabel }} · 第 {{ board.weekTimetable.weekNumber }} 周
          </span>

          <div
            class="hud-seg-track"
            role="group"
            aria-label="课表教学周切换"
          >
            <button
              type="button"
              data-testid="timetable-week-this"
              :aria-pressed="weekMode === 'this'"
              :class="[
                'hud-seg-pill',
                weekMode === 'this' ? 'hud-seg-pill-active' : '',
              ]"
              @click="switchWeekMode('this')"
            >
              本周
            </button>
            <button
              type="button"
              data-testid="timetable-week-next"
              :aria-pressed="weekMode === 'next'"
              :class="[
                'hud-seg-pill',
                weekMode === 'next' ? 'hud-seg-pill-active' : '',
              ]"
              @click="switchWeekMode('next')"
            >
              下周
            </button>
          </div>

          <button
            type="button"
            data-testid="workspace-refresh-btn"
            :disabled="boardLoading"
            class="button button--tertiary button--sm !h-7 !px-3 !text-[11.5px] cursor-pointer"
            @click="loadStudentBoard()"
          >
            <RefreshCw :class="['h-3 w-3', boardLoading ? 'animate-spin' : '']" />
            <span>刷新</span>
          </button>
        </div>
      </div>

      <!-- SECTION A: Full Interactive 周课表矩阵 (周一..周日 × 1-12节) -->
      <section
        v-if="viewMode === 'overview' || viewMode === 'timetable'"
        data-testid="weekly-timetable-section"
        aria-label="周课表矩阵"
        class="overflow-hidden rounded-[18px] bg-surface"
      >
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
          <div class="flex items-center gap-2">
            <Calendar class="h-4 w-4 text-accent" aria-hidden="true" />
            <h3 class="text-[13.5px] font-semibold text-foreground">
              {{ weekMode === "this" ? "本周课表" : "下周课表" }}
            </h3>
            <span class="hud-tabular rounded-full bg-default px-2.5 py-0.5 text-[11px] font-medium text-muted">
              第 {{ board.weekTimetable.weekNumber }} 周 · {{ board.weekTimetable.courses.length }} 门排课
            </span>
          </div>

          <div class="flex items-center gap-3 text-[11px] text-muted">
            <span class="inline-flex items-center gap-1">
              <span class="h-2 w-2 rounded-full bg-success" aria-hidden="true" />
              <span>正在上课</span>
            </span>
            <span class="inline-flex items-center gap-1">
              <span class="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
              <span>下节课</span>
            </span>
          </div>
        </div>

        <!-- Course Action Popover Bar (Shown when clicking any course in the grid) -->
        <div
          v-if="selectedCourse !== null"
          data-testid="timetable-course-popover"
          class="flex flex-wrap items-center justify-between gap-2.5 bg-accent-soft px-4 py-2.5"
        >
          <div class="flex min-w-0 flex-wrap items-center gap-2 text-[12px]">
            <span class="font-semibold text-foreground">
              {{ selectedCourse.courseName }}
            </span>
            <span
              v-if="selectedCourse.campus.length > 0"
              :class="[
                'rounded-full px-2 py-0.5 text-[10.5px] font-medium',
                campusPillClass(selectedCourse.campus),
              ]"
            >
              {{ selectedCourse.campus }}
            </span>
            <span class="hud-tabular text-muted">
              {{ formatWeekdayLabel(selectedCourse.weekday) }} {{ formatSectionRange(selectedCourse) }}
              <template v-if="selectedCourse.timeRange.length > 0">
                · {{ selectedCourse.timeRange }}
              </template>
              <template v-if="selectedCourse.room.length > 0">
                · {{ selectedCourse.room }}
              </template>
              <template v-if="selectedCourse.teacher.length > 0">
                · {{ selectedCourse.teacher }}
              </template>
            </span>
          </div>

          <div class="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              data-testid="course-ask-ai-btn"
              class="button button--primary button--sm !h-7 !px-3 !text-[11.5px] cursor-pointer"
              @click="handleCourseAskAi(selectedCourse)"
            >
              <Sparkles class="h-3 w-3" aria-hidden="true" />
              <span>让 AI 查这门课评价/作业</span>
            </button>

            <button
              type="button"
              data-testid="course-search-yourtj-btn"
              class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] cursor-pointer"
              @click="handleCourseSearchYourtj(selectedCourse)"
            >
              <Search class="h-3 w-3" aria-hidden="true" />
              <span>搜口碑</span>
            </button>

            <button
              type="button"
              aria-label="关闭课程操作栏"
              class="button button--ghost button--sm button--icon-only !h-7 !w-7 !p-0 text-muted hover:text-foreground cursor-pointer"
              @click="selectedCourse = null"
            >
              <X class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <!-- 7-Day × Per-Section Continuous Timetable Grid (1..11 or 1..12; e.g. 1-3 spans exactly rows 1..3) -->
        <div class="hud-bare-scroll overflow-x-auto">
          <div class="min-w-[580px]">
            <!-- Weekday Headers -->
            <div class="grid grid-cols-[52px_repeat(7,minmax(0,1fr))] border-b border-[var(--hud-hairline)] text-[11.5px]">
              <div class="flex items-center justify-center py-2 text-[10.5px] font-medium text-muted">
                节次
              </div>
              <div
                v-for="col in WEEKDAY_COLUMNS"
                :key="col.weekday"
                :data-testid="`timetable-day-header-${col.weekday}`"
                :data-today="col.weekday === board.weekTimetable.todayWeekday ? 'true' : 'false'"
                :class="[
                  'flex items-center justify-center gap-1 border-l border-[var(--hud-hairline)] py-2 font-medium whitespace-nowrap',
                  col.weekday === board.weekTimetable.todayWeekday
                    ? 'bg-accent-soft font-semibold text-accent-soft-foreground'
                    : 'text-muted',
                ]"
              >
                <span>{{ col.label }}</span>
                <span
                  v-if="col.weekday === board.weekTimetable.todayWeekday"
                  class="shrink-0 whitespace-nowrap rounded-full bg-accent px-1.5 py-[1px] text-[9.5px] font-semibold leading-none text-accent-foreground"
                >
                  今天
                </span>
              </div>
            </div>

            <!-- Exact Per-Section CSS Grid -->
            <div
              data-testid="timetable-section-grid"
              class="relative grid"
              :style="{
                gridTemplateColumns: '52px repeat(7, minmax(0, 1fr))',
                gridTemplateRows: `repeat(${visibleTimetableSections.length}, minmax(38px, 1fr))`,
              }"
            >
              <!-- Background section rows & left bell-time axis -->
              <template v-for="slot in visibleTimetableSections" :key="`sec-row-${slot.section}`">
                <div
                  :data-testid="`timetable-section-row-${slot.section}`"
                  :class="[
                    'flex flex-col items-center justify-center border-b px-1 py-1 text-center',
                    slot.partBreakAfter
                      ? 'border-b-[var(--hud-hairline)]'
                      : 'border-b-[var(--hud-hairline)]',
                    slot.section === visibleTimetableSections.length ? 'border-b-0' : '',
                  ]"
                  :style="{ gridColumn: '1', gridRow: String(slot.section) }"
                >
                  <span class="hud-tabular text-[11px] font-semibold leading-tight text-foreground">
                    第{{ slot.section }}节
                  </span>
                  <span class="hud-tabular text-[9.5px] leading-tight text-muted">
                    {{ slot.startTime }}
                  </span>
                </div>

                <div
                  v-for="col in WEEKDAY_COLUMNS"
                  :key="`sec-cell-${slot.section}-${col.weekday}`"
                  :class="[
                    'border-l border-b border-[var(--hud-hairline)] transition-colors',
                    slot.section === visibleTimetableSections.length ? 'border-b-0' : '',
                    col.weekday === board.weekTimetable.todayWeekday ? 'bg-accent-soft/40' : '',
                  ]"
                  :style="{ gridColumn: String(col.weekday + 1), gridRow: String(slot.section) }"
                />
              </template>

              <!-- Continuous Course Cards placed once across exact [startSection, endSection + 1) -->
              <div
                v-for="placed in placedWorkbenchCourses"
                :key="`placed-${placed.course.id}`"
                class="relative z-10 p-1 min-h-0 min-w-0 flex"
                :style="{
                  gridColumn: String(placed.weekdayColumn),
                  gridRow: `${placed.startRow} / ${placed.endRowExclusive}`,
                  width: placed.overlapCount > 1 ? `${100 / placed.overlapCount}%` : '100%',
                  marginLeft:
                    placed.overlapCount > 1
                      ? `${(placed.overlapIndex * 100) / placed.overlapCount}%`
                      : '0',
                }"
              >
                <button
                  type="button"
                  data-testid="timetable-course-card"
                  :data-course-id="placed.course.id"
                  :data-start-section="String(placed.startRow)"
                  :data-end-section="String(placed.endRowExclusive - 1)"
                  :data-current="placed.course.isCurrent ? 'true' : 'false'"
                  :data-next="placed.course.isNext ? 'true' : 'false'"
                  :class="[
                    'hud-spring-card relative group flex w-full flex-1 flex-col justify-between overflow-hidden rounded-xl px-2 py-1.5 text-left cursor-pointer',
                    placed.course.isCurrent
                      ? 'hud-glow-card-active bg-success-soft hover:bg-success-soft-hover'
                      : placed.course.isNext
                        ? 'hud-glow-card-upcoming bg-accent-soft hover:bg-accent-soft-hover'
                        : selectedCourse?.id === placed.course.id
                          ? 'bg-accent-soft'
                          : 'bg-surface-secondary hover:bg-surface-hover',
                  ]"
                  @click="selectCourseSlot(placed.course)"
                >
                  <div class="space-y-0.5 min-w-0">
                    <div class="flex items-start justify-between gap-1">
                      <span class="line-clamp-2 text-[11.5px] font-semibold leading-tight text-foreground">
                        {{ placed.course.courseName }}
                      </span>
                      <span
                        v-if="placed.course.isCurrent"
                        class="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-success"
                        title="正在上课"
                      />
                      <span
                        v-else-if="placed.course.isNext"
                        class="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent"
                        title="下节课"
                      />
                    </div>

                    <p
                      v-if="placed.course.room.length > 0"
                      class="truncate text-[10.5px] text-muted"
                    >
                      {{ placed.course.room }}
                    </p>
                  </div>

                  <div class="mt-1 flex flex-wrap items-center justify-between gap-1">
                    <div class="flex flex-wrap items-center gap-1 min-w-0">
                      <span class="hud-tabular shrink-0 whitespace-nowrap rounded-full bg-default px-1.5 py-[1px] text-[9.5px] font-medium leading-tight text-muted">
                        {{ formatSectionRange(placed.course) }}
                      </span>
                      <span
                        v-if="placed.course.campus.length > 0"
                        :class="[
                          'shrink-0 whitespace-nowrap rounded-full px-1.5 py-[1px] text-[9.5px] font-medium leading-tight',
                          campusPillClass(placed.course.campus),
                        ]"
                      >
                        {{ placed.course.campus }}
                      </span>
                    </div>
                    <span
                      v-if="viewMode === 'timetable' && placed.course.teacher.length > 0"
                      class="truncate text-[10px] text-muted"
                    >
                      {{ placed.course.teacher }}
                    </span>
                  </div>
                </button>
              </div>
            </div>
          </div>
        </div>

        <!-- Empty Schedule Hint Bar -->
        <div
          v-if="board.weekTimetable.courses.length === 0"
          data-testid="timetable-empty-hint"
          class="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--hud-hairline)] bg-surface-secondary px-4 py-2.5 text-[12px] text-muted"
        >
          <span>
            {{
              effectiveAuthenticated
                ? "当前教学周暂无排课记录"
                : "登录同济统一身份认证后自动铺满本周排课，或点击开启演示数据预览"
            }}
          </span>
          <div v-if="!effectiveAuthenticated" class="flex items-center gap-2">
            <button
              type="button"
              class="text-[12px] font-medium text-accent-soft-foreground hover:underline cursor-pointer"
              @click="toggleDemoMode(true)"
            >
              预览样例课表
            </button>
          </div>
        </div>
      </section>

      <!-- SECTION B: 2-Column Split Below Timetable (Canvas 待办清单 + YourTJ 热门 & 选课口碑速查) -->
      <div
        v-if="viewMode !== 'timetable'"
        :class="
          viewMode === 'overview'
            ? 'grid grid-cols-1 @[680px]:grid-cols-2 gap-3.5'
            : 'grid grid-cols-1 gap-3.5'
        "
      >
        <!-- Column 1: Canvas 待办清单 -->
        <section
          v-if="viewMode === 'overview' || viewMode === 'canvas'"
          data-testid="canvas-todos-section"
          aria-label="Canvas 待办清单"
          class="flex flex-col rounded-[18px] bg-surface"
        >
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
            <div class="flex items-center gap-2">
              <Clock class="h-4 w-4 text-accent" aria-hidden="true" />
              <h3 class="text-[13.5px] font-semibold text-foreground">Canvas 待办清单</h3>
              <span class="hud-tabular rounded-full bg-default px-2 py-0.5 text-[11px] font-medium text-muted">
                {{ filteredCanvasTodos.length }}
              </span>
            </div>

            <div class="hud-seg-track" role="tablist" aria-label="Canvas 待办筛选">
              <button
                v-for="filter in CANVAS_FILTER_PILLS"
                :key="filter.id"
                type="button"
                role="tab"
                :aria-selected="canvasFilter === filter.id"
                :data-testid="`canvas-filter-${filter.id}`"
                :class="[
                  'hud-seg-pill !px-2.5 !text-[11px]',
                  canvasFilter === filter.id ? 'hud-seg-pill-active' : '',
                ]"
                @click="canvasFilter = filter.id"
              >
                {{ filter.label }}
              </button>
            </div>
          </div>

          <div v-if="filteredCanvasTodos.length > 0" class="divide-y divide-[var(--hud-hairline)]">
            <div
              v-for="todo in filteredCanvasTodos"
              :key="todo.id"
              data-testid="canvas-todo-item"
              class="hud-spring-card flex items-start justify-between gap-2.5 px-4 py-3 hover:bg-surface-secondary"
            >
              <div class="min-w-0 flex-1 space-y-1">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="rounded-full bg-default px-2 py-0.5 text-[10.5px] font-medium text-muted">
                    {{ todo.courseName }}
                  </span>
                  <span
                    data-testid="canvas-todo-due"
                    :class="[
                      'hud-tabular rounded-full px-2 py-0.5 text-[10.5px] font-semibold',
                      todoUrgencyBadgeClass(todo),
                    ]"
                  >
                    {{ todo.dueLabel }}
                  </span>
                  <span
                    v-if="todo.submitted"
                    class="inline-flex items-center gap-0.5 text-[10.5px] text-success-soft-foreground"
                  >
                    <CheckCircle2 class="h-3 w-3" aria-hidden="true" />
                    已提交
                  </span>
                </div>

                <p class="truncate text-[13px] font-medium text-foreground" :title="todo.title">
                  {{ todo.title }}
                </p>
              </div>

              <div class="flex shrink-0 items-center gap-1.5 pt-0.5">
                <button
                  type="button"
                  data-testid="canvas-todo-ask-btn"
                  class="inline-flex h-7 items-center gap-1 rounded-full bg-accent-soft px-2.5 text-[11px] font-medium text-accent-soft-foreground transition-colors hover:bg-accent-soft-hover active:scale-[0.97] cursor-pointer"
                  @click="prefillFromCanvasTodo(todo)"
                >
                  <Sparkles class="h-3 w-3" aria-hidden="true" />
                  <span>问助手</span>
                </button>

                <a
                  :href="todo.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  aria-label="在 Canvas 打开该作业"
                  class="flex h-7 w-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground"
                  @click="handleExternalLinkClick($event, todo.url)"
                >
                  <ExternalLink class="h-3.5 w-3.5" />
                </a>
              </div>
            </div>
          </div>

          <div
            v-else
            data-testid="canvas-todos-empty"
            class="flex flex-1 flex-col items-center justify-center gap-1.5 px-4 py-8 text-center text-[12px] text-muted"
          >
            <p>
              {{
                board.canvasTodos.status === "login_required" && !isDemoActive
                  ? "登录后自动同步 Canvas 近 7 日待办与截止倒计时"
                  : "当前筛选条件下没有待办作业"
              }}
            </p>
            <a
              :href="board.canvasTodos.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="text-[11.5px] font-medium text-accent-soft-foreground hover:underline"
              @click="handleExternalLinkClick($event, board.canvasTodos.officialUrl)"
            >
              前往 Canvas 官网查看 ↗
            </a>
          </div>
        </section>

        <!-- Column 2: YourTJ 热门话题 & 选课口碑速查 -->
        <section
          v-if="viewMode === 'overview' || viewMode === 'yourtj'"
          data-testid="yourtj-section"
          aria-label="YourTJ 热门话题与选课口碑速查"
          class="flex flex-col rounded-[18px] bg-surface"
        >
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
            <div class="flex items-center gap-2">
              <Flame class="h-4 w-4 text-[var(--hud-peach)]" aria-hidden="true" />
              <h3 class="text-[13.5px] font-semibold text-foreground">
                YourTJ 热门 & 选课口碑
              </h3>
            </div>

            <a
              data-testid="yourtj-official-link"
              :href="board.yourtjHot.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[11.5px] font-medium text-muted transition-colors hover:text-foreground"
              @click="handleExternalLinkClick($event, board.yourtjHot.officialUrl)"
            >
              <span>f.yourtj.de</span>
              <ExternalLink class="h-3 w-3" />
            </a>
          </div>

          <!-- Inline YourTJ Quick Course-Rating Search Box -->
          <div class="border-b border-[var(--hud-hairline)] px-4 py-3 space-y-2.5">
            <form class="flex items-center gap-2" @submit.prevent="runYourtjCourseSearch()">
              <div class="relative flex-1">
                <Search
                  class="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted"
                  aria-hidden="true"
                />
                <input
                  v-model="courseSearchQuery"
                  type="text"
                  data-testid="yourtj-course-search-input"
                  aria-label="搜课程查口碑"
                  placeholder="搜课程查口碑，如：数据结构"
                  class="h-8 w-full rounded-full bg-surface-secondary pl-9 pr-3 text-[12px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                />
              </div>

              <button
                type="button"
                data-testid="yourtj-course-search-btn"
                :disabled="courseSearchLoading"
                class="button button--primary button--sm !h-8 !px-3.5 !text-[11.5px] shrink-0 cursor-pointer"
                @click="runYourtjCourseSearch()"
              >
                <Loader2 v-if="courseSearchLoading" class="h-3 w-3 animate-spin" />
                <span>查口碑</span>
              </button>
            </form>

            <div class="flex flex-wrap items-center justify-between gap-1.5">
              <div class="flex flex-wrap items-center gap-1.5">
                <button
                  v-for="kw in COURSE_QUICK_KEYWORDS"
                  :key="kw"
                  type="button"
                  data-testid="yourtj-quick-keyword"
                  class="rounded-full bg-default px-2.5 py-0.5 text-[10.5px] font-medium text-muted transition-colors hover:bg-default-hover hover:text-foreground cursor-pointer"
                  @click="runYourtjCourseSearch(kw)"
                >
                  {{ kw }}
                </button>
              </div>

              <span
                v-if="courseSearchLatencyLabel !== null"
                data-testid="yourtj-search-latency"
                class="hud-tabular font-mono text-[10px] text-success-soft-foreground"
              >
                {{ courseSearchLatencyLabel }}
              </span>
            </div>

            <p v-if="courseSearchError !== null" class="text-[11.5px] text-danger-soft-foreground">
              {{ courseSearchError }}
            </p>

            <!-- Course Rating Results -->
            <div
              v-if="courseSearchResult !== null"
              data-testid="yourtj-course-results"
              class="space-y-2 pt-0.5"
            >
              <div
                v-for="item in courseSearchResult.courses.slice(0, 3)"
                :key="item.id"
                data-testid="yourtj-course-result-card"
                class="hud-spring-card rounded-2xl bg-surface-secondary px-3 py-2.5 space-y-1 hover:bg-surface-hover"
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="min-w-0 flex items-center gap-1.5">
                    <span class="truncate text-[12.5px] font-semibold text-foreground">
                      {{ item.title }}
                    </span>
                    <span
                      v-if="item.teacher !== null"
                      class="shrink-0 text-[11px] text-muted"
                    >
                      {{ item.teacher }}
                    </span>
                  </div>

                  <span class="hud-tabular inline-flex shrink-0 items-center gap-0.5 rounded-full bg-warning-soft px-2 py-0.5 text-[10.5px] font-semibold text-warning-soft-foreground">
                    <Star class="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                    {{ formatCourseRating(item) }}
                  </span>
                </div>

                <p
                  v-if="item.summary !== null"
                  class="line-clamp-2 text-[11.5px] leading-snug text-muted"
                >
                  {{ item.summary }}
                </p>

                <div class="flex items-center justify-between gap-2 text-[10.5px] text-muted">
                  <span class="hud-tabular">
                    {{ item.reviewCount !== null ? `${item.reviewCount} 条社区评价` : "YourTJ 社区选课参考" }}
                  </span>
                  <button
                    type="button"
                    class="font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                    @click="
                      prefillAssistantPrompt(
                        `结合 YourTJ 口碑帮我分析课程《${item.title}》${item.teacher !== null ? `（${item.teacher}）` : ''}的给分与作业量`,
                      )
                    "
                  >
                    让 AI 总结 →
                  </button>
                </div>
              </div>

              <p
                v-if="courseSearchResult.courses.length === 0"
                class="text-[11.5px] text-muted"
              >
                未找到「{{ courseSearchResult.query }}」相关的 YourTJ 课程评价。
              </p>
            </div>
          </div>

          <!-- Live YourTJ Hot Topics Feed -->
          <div v-if="board.yourtjHot.items.length > 0" class="divide-y divide-[var(--hud-hairline)]">
            <a
              v-for="hot in board.yourtjHot.items"
              :key="hot.id"
              data-testid="yourtj-hot-item"
              :href="hot.url"
              target="_blank"
              rel="noopener noreferrer"
              class="hud-spring-card flex items-start justify-between gap-2.5 px-4 py-3 hover:bg-surface-secondary"
              @click="handleExternalLinkClick($event, hot.url)"
            >
              <div class="min-w-0 flex-1 space-y-1">
                <div class="flex flex-wrap items-center gap-1.5">
                  <span class="rounded-full bg-[var(--hud-purple-tint)] px-2 py-0.5 text-[10px] font-medium text-[var(--hud-purple-text)]">
                    {{ hot.category }}
                  </span>
                  <span class="hud-tabular inline-flex items-center gap-2 text-[10.5px] text-muted">
                    <span class="inline-flex items-center gap-0.5">
                      <MessageSquare class="h-2.5 w-2.5" aria-hidden="true" />
                      {{ hot.replyCount }}
                    </span>
                    <span class="inline-flex items-center gap-0.5">
                      <Eye class="h-2.5 w-2.5" aria-hidden="true" />
                      {{ hot.viewCount }}
                    </span>
                  </span>
                </div>

                <p class="line-clamp-1 text-[12.5px] font-medium text-foreground">
                  {{ hot.title }}
                </p>
              </div>

              <ExternalLink class="mt-1 h-3.5 w-3.5 shrink-0 text-muted" />
            </a>
          </div>

          <div
            v-else
            class="flex flex-1 items-center justify-center px-4 py-6 text-center text-[12px] text-muted"
          >
            可通过上方输入框直接检索课程口碑，或前往 f.yourtj.de 浏览社区热帖
          </div>
        </section>
      </div>
    </main>

    <!-- RIGHT: Redesigned Native HeroUI Docked Multi-Turn Tongji AI Assistant Pane -->
    <aside
      v-if="!assistantCollapsed"
      data-testid="docked-ai-pane"
      aria-label="同济 AI 助手"
      class="w-[396px] xl:w-[430px] shrink-0 bg-[var(--hud-sidebar)] flex flex-col"
    >
      <!-- Clean HeroUI Assistant Header -->
      <header class="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4">
        <div class="flex min-w-0 items-center gap-2">
          <span
            class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-soft-foreground"
            aria-hidden="true"
          >
            <Sparkles class="h-3.5 w-3.5" />
          </span>
          <h2
            data-testid="ai-pane-title"
            class="truncate text-[13.5px] font-semibold text-foreground"
          >
            同济 AI 助手
          </h2>
          <span
            data-testid="ai-latency-pill"
            class="hud-tabular rounded-full bg-default px-2 py-0.5 font-mono text-[10px] font-medium text-muted"
          >
            {{ latestEndToEndMs }} ms
          </span>
        </div>

        <div class="flex shrink-0 items-center gap-1">
          <button
            type="button"
            data-testid="ai-open-fullscreen-btn"
            aria-label="在完整页面打开 AI 助手"
            title="全屏对话"
            class="button button--ghost button--sm button--icon-only !h-7 !w-7 !p-0 text-muted hover:text-foreground cursor-pointer"
            @click="openFullScreenAssistant()"
          >
            <Maximize2 class="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            data-testid="ai-new-conversation-btn"
            aria-label="新建对话"
            title="新建对话"
            class="button button--ghost button--sm button--icon-only !h-7 !w-7 !p-0 text-muted hover:text-foreground cursor-pointer"
            @click="startNewConversation()"
          >
            <Plus class="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            data-testid="toggle-ai-pane-btn"
            aria-label="收起同济 AI 助手"
            title="收起助手侧栏"
            class="button button--ghost button--sm button--icon-only !h-7 !w-7 !p-0 text-muted hover:text-foreground cursor-pointer"
            @click="assistantCollapsed = true"
          >
            <PanelRightClose class="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      <!-- Scrollable Conversation Stream + Floating Jump-To-Latest Pill -->
      <div class="relative flex-1 min-h-0 flex flex-col">
        <div
          ref="streamScrollContainer"
          class="hud-bare-scroll flex-1 min-h-0 overflow-y-auto px-4 py-4"
          @scroll.passive="handleStreamScroll"
        >
          <!-- Vertically Centered HeroUI Empty State -->
          <div
            v-if="currentMessages.length === 0"
            class="flex min-h-full flex-col items-center justify-center py-4 text-center"
          >
            <div
              class="mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-accent-soft text-accent-soft-foreground"
              aria-hidden="true"
            >
              <Sparkles class="h-5 w-5" />
            </div>
            <p class="text-[14.5px] font-semibold tracking-tight text-foreground">
              同济 AI 助手
            </p>
            <p class="mt-1 max-w-[280px] text-[12px] leading-relaxed text-muted">
              结合本机只读 tongji-cli 工具与校方知识库，查课表、作业、评课与办事指南。
            </p>

            <div class="mt-5 grid w-full grid-cols-1 gap-2">
              <button
                v-for="(chip, chipIdx) in AI_STARTER_CHIPS"
                :key="chip"
                type="button"
                data-testid="ai-starter-chip"
                class="group flex items-center gap-2.5 rounded-2xl bg-surface px-3.5 py-2.5 text-left text-[12.5px] font-medium text-foreground transition-all duration-150 hover:bg-surface-hover active:scale-[0.985] cursor-pointer"
                @click="sendQuestion(chip)"
              >
                <span
                  class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-soft-foreground"
                  aria-hidden="true"
                >
                  <Calendar v-if="chipIdx === 0" class="h-3.5 w-3.5" />
                  <Star v-else-if="chipIdx === 1" class="h-3.5 w-3.5" />
                  <BookOpen v-else-if="chipIdx === 2" class="h-3.5 w-3.5" />
                  <Compass v-else class="h-3.5 w-3.5" />
                </span>
                <span class="min-w-0 flex-1 leading-snug">{{ chip }}</span>
              </button>
            </div>
          </div>

          <!-- Conversation Turns -->
          <div v-else class="space-y-5">
            <div v-for="msg in currentMessages" :key="msg.localId" class="space-y-3">
              <!-- HeroUI Accent User Prompt Pill -->
              <div class="flex justify-end">
                <div
                  data-testid="workbench-user-bubble"
                  class="max-w-[85%] rounded-[20px] rounded-br-[6px] bg-accent px-3.5 py-2 text-[13px] leading-[1.55] text-accent-foreground"
                >
                  <p class="whitespace-pre-wrap break-words">{{ msg.question }}</p>
                </div>
              </div>

              <!-- Clean Borderless Assistant Column with Sparkles Avatar & Markdown Prose -->
              <div data-testid="workbench-assistant-turn" class="flex items-start gap-2.5">
                <span
                  class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-soft-foreground"
                  aria-hidden="true"
                >
                  <Sparkles class="h-3 w-3" />
                </span>

                <div class="min-w-0 flex-1 space-y-2">
                  <div class="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                    <span data-testid="turn-timestamp" class="hud-tabular text-muted">
                      {{ msg.timestampHm }}
                    </span>

                    <span
                      v-if="msg.streaming"
                      class="chip chip--accent chip--soft chip--sm !px-2 !py-0.5 gap-1.5"
                    >
                      <span class="inline-flex items-center gap-0.5" aria-hidden="true">
                        <span class="h-1 w-1 rounded-full bg-accent animate-pulse" />
                        <span class="h-1 w-1 rounded-full bg-accent animate-pulse [animation-delay:150ms]" />
                        <span class="h-1 w-1 rounded-full bg-accent animate-pulse [animation-delay:300ms]" />
                      </span>
                      <span>核验回答中</span>
                    </span>

                    <span
                      v-if="turnTraces(msg).length > 0"
                      data-testid="inline-tool-trace"
                      class="chip chip--default chip--soft chip--sm !px-2 !py-0.5 font-mono text-[10px]"
                    >
                      <Terminal class="h-2.5 w-2.5 text-success" />
                      <span>{{ turnTraces(msg).map((t) => t.toolName).join(", ") }}</span>
                    </span>
                  </div>

                  <p
                    v-if="msg.answer?.piiSanitizedWarning"
                    class="inline-flex items-center gap-1 rounded-xl bg-warning-soft px-2.5 py-1 text-[11.5px] text-warning-soft-foreground"
                  >
                    <ShieldAlert class="h-3 w-3 shrink-0" />
                    <span>已自动脱敏提问中的个人敏感信息。</span>
                  </p>

                  <div
                    v-if="msg.errorMessage !== null"
                    role="alert"
                    class="rounded-2xl bg-danger-soft px-3 py-2 text-[12px] text-danger-soft-foreground"
                  >
                    {{ msg.errorMessage }}
                  </div>

                  <!-- First-token streaming skeleton -->
                  <div
                    v-if="msg.streaming && displayProseText(msg).length === 0"
                    class="space-y-2 py-1"
                    aria-hidden="true"
                  >
                    <div class="h-3 w-4/5 rounded-full bg-surface-secondary animate-pulse" />
                    <div class="h-3 w-3/5 rounded-full bg-surface-secondary animate-pulse" />
                  </div>

                  <!-- Rich Markdown Prose Renderer -->
                  <div
                    v-if="displayProseText(msg).length > 0"
                    data-testid="workbench-assistant-prose"
                    class="min-w-0"
                  >
                    <AssistantProse :content="displayProseText(msg)" compact />
                  </div>

                  <!-- Understated Inline Pending-Change / Refusal Link -->
                  <p
                    v-if="
                      msg.answer !== null &&
                      (msg.answer.outcome.resultType === 'partial_pending_change' ||
                        msg.answer.outcome.resultType === 'pending_only') &&
                      msg.answer.outcome.pendingNotices.length > 0
                    "
                    data-testid="inline-pending-note"
                    class="rounded-xl bg-warning-soft px-2.5 py-1.5 text-[11.5px] leading-relaxed text-warning-soft-foreground"
                  >
                    {{ msg.answer.outcome.pendingNotices.map((n) => n.notice).join(" ") }}
                    <a
                      v-if="msg.answer.outcome.pendingNotices[0]"
                      :href="msg.answer.outcome.pendingNotices[0].sourceUrl"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="ml-1 underline"
                      @click="
                        handleExternalLinkClick(
                          $event,
                          msg.answer.outcome.pendingNotices[0].sourceUrl,
                        )
                      "
                    >
                      查看原通知 ↗
                    </a>
                  </p>

                  <div
                    v-if="msg.answer !== null && msg.answer.outcome.resultType === 'refused'"
                    data-testid="inline-refused-actions"
                    class="flex flex-wrap items-center gap-2 pt-0.5 text-[11.5px]"
                  >
                    <a
                      :href="msg.answer.outcome.helpEntryUrl"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] text-accent-soft-foreground"
                      @click="handleExternalLinkClick($event, msg.answer.outcome.helpEntryUrl)"
                    >
                      官方求助通道 ↗
                    </a>
                    <button
                      type="button"
                      :disabled="msg.consultationSubmitted"
                      class="button button--ghost button--sm !h-7 !px-2.5 !text-[11.5px] text-muted hover:text-foreground cursor-pointer"
                      @click="handleSubmitConsultation(msg.answer.turnId, msg.question)"
                    >
                      {{ msg.consultationSubmitted ? "已提交人工咨询" : "转交人工咨询" }}
                    </button>
                  </div>

                  <!-- Citation Disclosure + Quiet Inline Action Bar (Copy / Retry / Feedback / Correction) -->
                  <div v-if="msg.answer !== null" class="space-y-2 pt-1">
                    <div class="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
                      <button
                        type="button"
                        data-testid="citation-disclosure-toggle"
                        :aria-expanded="isCitationExpanded(msg.localId)"
                        class="hud-tabular inline-flex items-center gap-1 rounded-full bg-surface px-2.5 py-1 text-[11px] font-medium text-muted transition-colors hover:bg-surface-hover hover:text-foreground cursor-pointer"
                        @click="toggleCitationDisclosure(msg.localId)"
                      >
                        <ChevronRight
                          :class="[
                            'h-3 w-3 shrink-0 transition-transform duration-150',
                            isCitationExpanded(msg.localId) ? 'rotate-90' : '',
                          ]"
                        />
                        <span>
                          {{ msg.answer.citations.length }} 条依据 · {{ formatTurnLatency(msg) }}
                        </span>
                      </button>

                      <div class="flex items-center gap-0.5 text-[11px]">
                        <button
                          v-if="displayProseText(msg).length > 0"
                          type="button"
                          aria-label="复制回答"
                          title="复制回答"
                          class="flex h-6 w-6 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground cursor-pointer"
                          @click="handleCopyTurnAnswer(msg)"
                        >
                          <Check v-if="copiedTurnId === msg.localId" class="h-3 w-3 text-success" />
                          <Copy v-else class="h-3 w-3" />
                        </button>

                        <button
                          type="button"
                          aria-label="重新生成"
                          title="重试此提问"
                          class="flex h-6 w-6 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground cursor-pointer"
                          @click="sendQuestion(msg.question)"
                        >
                          <RotateCcw class="h-3 w-3" />
                        </button>

                        <button
                          type="button"
                          aria-label="有帮助"
                          title="有帮助"
                          :class="[
                            'flex h-6 w-6 items-center justify-center rounded-full transition-colors cursor-pointer',
                            msg.feedback === true
                              ? 'bg-success-soft text-success-soft-foreground'
                              : 'text-muted hover:bg-default hover:text-foreground',
                          ]"
                          @click="handleFeedback(msg.answer.answerId, true)"
                        >
                          <ThumbsUp class="h-3 w-3" />
                        </button>

                        <button
                          type="button"
                          aria-label="无帮助"
                          title="无帮助"
                          :class="[
                            'flex h-6 w-6 items-center justify-center rounded-full transition-colors cursor-pointer',
                            msg.feedback === false
                              ? 'bg-warning-soft text-warning-soft-foreground'
                              : 'text-muted hover:bg-default hover:text-foreground',
                          ]"
                          @click="handleFeedback(msg.answer.answerId, false)"
                        >
                          <ThumbsDown class="h-3 w-3" />
                        </button>

                        <button
                          type="button"
                          aria-label="提交纠错"
                          title="提交纠错"
                          class="flex h-6 w-6 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground cursor-pointer"
                          @click="openCorrectionModal(msg.answer.answerId)"
                        >
                          <Flag class="h-3 w-3" />
                        </button>
                      </div>
                    </div>

                    <div
                      v-if="isCitationExpanded(msg.localId) && msg.answer.citations.length > 0"
                      data-testid="inline-citation-drawer"
                      class="space-y-1.5"
                    >
                      <div
                        v-for="(cit, cIdx) in msg.answer.citations"
                        :key="`${cit.chunkId}-${cIdx}`"
                        data-testid="inline-citation-card"
                        class="rounded-2xl bg-surface px-3 py-2.5 space-y-1"
                      >
                        <div class="flex items-center justify-between gap-2">
                          <span class="truncate text-[12px] font-semibold text-foreground">
                            {{ cit.sourceTitle }}
                          </span>
                          <a
                            :href="cit.sourceUrl"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-accent-soft-foreground hover:underline"
                            @click="handleExternalLinkClick($event, cit.sourceUrl)"
                          >
                            <span>原文</span>
                            <ExternalLink class="h-2.5 w-2.5" />
                          </a>
                        </div>
                        <p class="text-[11.5px] leading-relaxed text-muted">
                          {{ cit.excerpt }}
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Floating Jump-To-Latest Pill -->
        <button
          v-if="showJumpToLatest && currentMessages.length > 0"
          type="button"
          class="button button--tertiary button--sm !h-7 !px-3 !text-[11px] absolute bottom-2 left-1/2 -translate-x-1/2 shadow-md cursor-pointer"
          @click="scrollToLatestTurn(true)"
        >
          <ArrowDown class="h-3 w-3" />
          <span>回到最新</span>
        </button>
      </div>

      <!-- Native HeroUI Auto-Growing Floating Pill Composer (with Chinese IME Enter Guard) -->
      <div class="shrink-0 px-3.5 pb-3.5 pt-2">
        <form
          data-testid="workbench-composer-form"
          :class="[
            'hud-composer-surface relative rounded-[22px] bg-surface px-3.5 pt-2.5 pb-2 transition-colors focus-within:bg-surface-secondary',
            sending ? 'hud-composer-streaming' : '',
          ]"
          @submit.prevent="sendQuestion()"
        >
          <textarea
            ref="composerInputRef"
            v-model="inputQuestion"
            rows="1"
            maxlength="2000"
            data-testid="workbench-composer-input"
            aria-label="向同济 AI 助手提问"
            placeholder="提问课表、Canvas 作业、选课评价或校园生活..."
            class="max-h-[132px] w-full resize-none bg-transparent text-[13px] leading-[1.55] text-foreground placeholder:text-muted focus:outline-none"
            @keydown="handleComposerKeydown"
          />

          <div class="mt-2 flex items-center justify-between gap-2">
            <button
              type="button"
              role="switch"
              :aria-checked="useTongjiCli"
              data-testid="workbench-toggle-cli"
              :class="[
                'inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[11px] font-medium transition-all active:scale-[0.97] cursor-pointer',
                useTongjiCli
                  ? 'bg-success-soft text-success-soft-foreground'
                  : 'bg-default text-muted hover:text-foreground',
              ]"
              @click="useTongjiCli = !useTongjiCli"
            >
              <Zap class="h-3 w-3" aria-hidden="true" />
              <span>tongji-cli 实时工具</span>
            </button>

            <div class="flex items-center gap-2">
              <span class="hidden xl:inline text-[10.5px] text-muted">Enter 发送</span>
              <button
                v-if="isStreaming"
                type="button"
                data-testid="workbench-stop-btn"
                aria-label="停止回答"
                class="button button--danger button--sm button--icon-only !h-7 !w-7 !p-0 cursor-pointer"
                @click="stopStreaming()"
              >
                <Square class="h-2.5 w-2.5 fill-current" />
              </button>
              <button
                v-else
                type="button"
                data-testid="workbench-send-btn"
                aria-label="发送提问"
                :disabled="inputQuestion.trim().length === 0"
                class="button button--primary button--sm button--icon-only !h-7 !w-7 !p-0 bg-accent text-accent-foreground cursor-pointer"
                @click="sendQuestion()"
              >
                <ArrowUp class="h-3.5 w-3.5 stroke-[2.4]" />
              </button>
            </div>
          </div>
        </form>
      </div>
    </aside>

    <!-- Collapsed Right Dock Rail -->
    <aside
      v-else
      data-testid="docked-ai-collapsed"
      aria-label="同济 AI 助手（已收起）"
      class="flex w-12 shrink-0 flex-col items-center gap-2 bg-[var(--hud-sidebar)] py-3"
    >
      <button
        type="button"
        data-testid="toggle-ai-pane-btn"
        aria-label="展开同济 AI 助手"
        title="展开同济 AI 助手"
        class="button button--ghost button--sm button--icon-only !h-8 !w-8 !p-0 text-accent cursor-pointer"
        @click="assistantCollapsed = false"
      >
        <PanelRightOpen class="h-4 w-4" />
      </button>

      <button
        type="button"
        aria-label="展开并新建对话"
        title="新建 AI 对话"
        class="button button--ghost button--sm button--icon-only !h-8 !w-8 !p-0 text-muted hover:text-foreground cursor-pointer"
        @click="
          assistantCollapsed = false;
          startNewConversation();
        "
      >
        <Plus class="h-3.5 w-3.5" />
      </button>
    </aside>

    <!-- Correction Report Modal -->
    <HModal
      :open="correctionModalOpen"
      title="提交信息纠错"
      subtitle="纠错记录将交由管理员核实官方来源。"
      @close="correctionModalOpen = false"
    >
      <div class="space-y-3.5">
        <div>
          <label for="wb-correction-type" class="block text-xs font-medium text-muted">
            问题类型
          </label>
          <select
            id="wb-correction-type"
            v-model="correctionReportType"
            class="mt-1.5 w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground focus:outline-none focus:ring-2 focus:ring-accent/45"
          >
            <option v-for="code in CORRECTION_REPORT_TYPES" :key="code" :value="code">
              {{ CORRECTION_REPORT_LABELS[code] }}
            </option>
          </select>
        </div>
        <div>
          <label for="wb-correction-desc" class="block text-xs font-medium text-muted">
            纠错说明
          </label>
          <textarea
            id="wb-correction-desc"
            v-model="correctionDescription"
            rows="3"
            maxlength="1000"
            placeholder="请说明有误的内容与最新官方来源..."
            class="mt-1.5 w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground focus:outline-none focus:ring-2 focus:ring-accent/45"
          />
        </div>
        <p v-if="correctionError" role="alert" class="text-xs text-danger-soft-foreground">
          {{ correctionError }}
        </p>
      </div>
      <template #footer>
        <HButton variant="bordered" color="default" size="sm" @click="correctionModalOpen = false">
          取消
        </HButton>
        <HButton
          variant="solid"
          color="primary"
          size="sm"
          :loading="correctionSubmitting"
          @click="handleSubmitCorrection"
        >
          提交纠错
        </HButton>
      </template>
    </HModal>
  </div>
</template>
