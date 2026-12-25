<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import "../style.css";
import {
  type CourseExploreData,
  type CourseExploreItem,
  exploreCampusCourses,
} from "../api/campus_deep";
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
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { vSlidingPill } from "../composables/useSlidingIndicator";

type CanvasFilterMode = "all" | "upcoming" | "overdue";

interface WeekdayColumn {
  readonly weekday: number;
  readonly label: string;
}

const CANVAS_FILTER_PILLS: readonly { readonly id: CanvasFilterMode; readonly label: string }[] = [
  { id: "all", label: "全部" },
  { id: "upcoming", label: "待交" },
  { id: "overdue", label: "逾期" },
] as const;

const WEEKDAY_COLUMNS: readonly WeekdayColumn[] = [
  { weekday: 1, label: "周一" },
  { weekday: 2, label: "周二" },
  { weekday: 3, label: "周三" },
  { weekday: 4, label: "周四" },
  { weekday: 5, label: "周五" },
  { weekday: 6, label: "周六" },
  { weekday: 7, label: "周日" },
] as const;

interface TimetableSectionSlot {
  readonly section: number;
  readonly startTime: string;
  readonly endTime: string;
}

const TONGJI_SECTIONS: readonly TimetableSectionSlot[] = [
  { section: 1, startTime: "08:00", endTime: "08:45" },
  { section: 2, startTime: "08:50", endTime: "09:35" },
  { section: 3, startTime: "10:00", endTime: "10:45" },
  { section: 4, startTime: "10:50", endTime: "11:35" },
  { section: 5, startTime: "13:30", endTime: "14:15" },
  { section: 6, startTime: "14:20", endTime: "15:05" },
  { section: 7, startTime: "15:30", endTime: "16:15" },
  { section: 8, startTime: "16:20", endTime: "17:05" },
  { section: 9, startTime: "18:30", endTime: "19:15" },
  { section: 10, startTime: "19:20", endTime: "20:05" },
  { section: 11, startTime: "20:10", endTime: "20:55" },
  { section: 12, startTime: "21:00", endTime: "21:45" },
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
      subtitle: "校园一卡通",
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
const weekMode = ref<TimetableWeekMode>("this");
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
      return "偏低";
    case "login_required":
      return "待登录";
    default:
      return isDemoActive.value ? "演示" : "待同步";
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

function askInAssistant(prompt: string): void {
  void router.push({ path: "/chat", query: { q: prompt } });
}

function handleHeroClassClick(): void {
  if (board.value.currentOrNextClass.state === "auth_required" && !isDemoActive.value) {
    auth.openAuthModal();
  }
}

function selectCourseSlot(course: StudentCourseSlot): void {
  selectedCourse.value = selectedCourse.value?.id === course.id ? null : course;
}

function handleCourseAskAi(course: StudentCourseSlot): void {
  const teacherPart = course.teacher.length > 0 ? `（${course.teacher}）` : "";
  askInAssistant(`帮我查《${course.courseName}》${teacherPart}的选课评价与近期 Canvas 作业安排`);
  selectedCourse.value = null;
}

function handleCourseSearchYourtj(course: StudentCourseSlot): void {
  selectedCourse.value = null;
  void runYourtjCourseSearch(course.courseName);
}

function askFromCanvasTodo(todo: StudentCanvasTodoItem): void {
  askInAssistant(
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
    courseSearchLatencyLabel.value = "< 1 ms";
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
      courseSearchError.value = res.ok ? (res.value.notice ?? "暂无结果") : res.reason;
    }
  } catch {
    if (!controller.signal.aborted && cached === undefined) {
      courseSearchError.value = "口碑检索暂不可用";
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
  return "评课";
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
    void router.replace({ path: "/chat", query: { q: qText } });
  }
});

onUnmounted(() => {
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:open-auth", handleDesktopOpenAuthEvent);
    window.removeEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  courseSearchController?.abort();
  lifecycleController.abort();
});
</script>

<template>
  <div
    data-testid="hud-workbench-shell"
    class="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-background text-foreground"
  >
    <main
      data-testid="student-dashboard-pane"
      class="@container hud-bare-scroll flex-1 min-w-0 overflow-y-auto px-5 py-4"
    >
      <div class="mx-auto max-w-[1440px] space-y-4">
        <!-- Unauthenticated / Demo Strip -->
        <div
          v-if="showUnauthActionStrip"
          data-testid="unauth-action-strip"
          class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-accent-soft px-4 py-2"
        >
          <div class="flex min-w-0 items-center gap-2 text-[12.5px] font-medium text-foreground">
            <MagpieIcon name="lock" :size="13" class="text-accent" />
            <span class="truncate">同济统一身份认证</span>
          </div>

          <div class="flex shrink-0 items-center gap-2">
            <button
              type="button"
              data-testid="demo-mode-toggle-btn"
              class="button button--tertiary button--sm !h-7 !px-3 !text-[11.5px] cursor-pointer"
              @click="toggleDemoMode(true)"
            >
              演示预览
            </button>
            <button
              type="button"
              data-testid="oneclick-login-btn"
              class="button button--primary button--sm !h-7 !px-3.5 !text-[12px] cursor-pointer"
              @click="auth.openAuthModal()"
            >
              一键登录
            </button>
          </div>
        </div>

        <div
          v-else-if="isDemoActive"
          data-testid="demo-active-strip"
          class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-success-soft px-4 py-2 text-[12px]"
        >
          <div class="flex min-w-0 items-center gap-2 font-medium text-foreground">
            <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-success" aria-hidden="true" />
            <span class="truncate">演示数据</span>
          </div>

          <div class="flex shrink-0 items-center gap-2">
            <button
              v-if="!effectiveAuthenticated"
              type="button"
              data-testid="oneclick-login-btn"
              class="button button--primary button--sm !h-[26px] !px-3 !text-[11.5px] cursor-pointer"
              @click="auth.openAuthModal()"
            >
              一键登录
            </button>
            <button
              type="button"
              data-testid="demo-mode-toggle-btn"
              class="button button--tertiary button--sm !h-[26px] !px-2.5 !text-[11px] cursor-pointer"
              @click="toggleDemoMode(false)"
            >
              退出演示
            </button>
          </div>
        </div>

        <div
          v-if="boardError !== null"
          role="alert"
          class="flex items-center gap-2 rounded-2xl bg-warning-soft px-3.5 py-2 text-[12px] text-warning-soft-foreground"
        >
          <MagpieIcon name="warn" :size="13" />
          <span>{{ boardError }}</span>
        </div>

        <!-- 1. TOP 4-CARD SUMMARY STRIP -->
        <section
          data-testid="hero-summary-strip"
          aria-label="核心状态"
          class="grid grid-cols-1 @[480px]:grid-cols-2 @[920px]:grid-cols-4 gap-3"
        >
          <!-- Card 1: Current / Next Class -->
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
                    'inline-flex max-w-full items-center gap-1.5 truncate whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-semibold leading-none',
                    heroClassPillClasses(),
                  ]"
                >
                  <MagpieIcon name="clock" :size="11" />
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
                <span class="inline-flex items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                  <MagpieIcon name="rules" :size="12" />
                  <span>Canvas</span>
                </span>

                <span
                  v-if="board.canvasTodos.overdueCount > 0"
                  data-testid="hero-canvas-overdue"
                  class="hud-tabular shrink-0 whitespace-nowrap rounded-full bg-danger-soft px-2 py-0.5 text-[10.5px] font-semibold leading-none text-danger-soft-foreground"
                >
                  {{ board.canvasTodos.overdueCount }} 逾期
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
                    ? "--"
                    : `${board.canvasTodos.totalPending} 项待办`
                }}
              </p>
            </div>

            <div class="mt-2.5 flex items-center justify-between gap-2 text-[11.5px]">
              <span class="truncate text-muted">近 7 日</span>

              <a
                data-testid="hero-canvas-link"
                :href="board.canvasTodos.officialUrl"
                target="_blank"
                rel="noopener noreferrer"
                aria-label="打开 Canvas"
                class="inline-flex shrink-0 items-center gap-1 whitespace-nowrap font-medium text-accent-soft-foreground hover:underline"
                @click="handleExternalLinkClick($event, board.canvasTodos.officialUrl)"
              >
                <span>Canvas</span>
                <MagpieIcon name="open" :size="11" />
              </a>
            </div>
          </article>

          <!-- Card 3: 一卡通 -->
          <article
            data-testid="hero-card-balance"
            class="hud-spring-card flex min-w-0 flex-col justify-between rounded-[18px] bg-surface p-4 hover:bg-surface-hover"
          >
            <div class="space-y-1.5 min-w-0">
              <div class="flex items-center justify-between gap-1.5">
                <span class="inline-flex items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                  <MagpieIcon name="gauge" :size="12" />
                  <span>一卡通</span>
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
                    title="同步"
                    :disabled="boardLoading"
                    class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground disabled:opacity-50 cursor-pointer"
                    @click="loadStudentBoard()"
                  >
                    <MagpieIcon name="sync" :size="12" :class="boardLoading ? 'animate-spin' : ''" />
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
                class="inline-flex shrink-0 items-center gap-1 whitespace-nowrap text-muted transition-colors hover:text-foreground"
                @click="handleExternalLinkClick($event, board.cardBalance.officialUrl)"
              >
                <span>充值</span>
                <MagpieIcon name="open" :size="11" />
              </a>
            </div>
          </article>

          <!-- Card 4: 宿舍水电 -->
          <article
            data-testid="hero-card-dorm"
            class="hud-spring-card flex min-w-0 flex-col justify-between rounded-[18px] bg-surface p-4 hover:bg-surface-hover"
          >
            <div class="space-y-1.5 min-w-0">
              <div class="flex items-center justify-between gap-1.5">
                <span class="inline-flex items-center gap-1.5 whitespace-nowrap text-[11.5px] font-medium text-muted">
                  <MagpieIcon name="bolt" :size="12" />
                  <span>宿舍水电</span>
                </span>

                <button
                  v-if="isDormConfigured"
                  type="button"
                  data-testid="hero-dorm-edit-btn"
                  aria-label="修改宿舍绑定"
                  title="修改宿舍"
                  class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground cursor-pointer"
                  @click="navigateToSettings()"
                >
                  <MagpieIcon name="sliders" :size="12" />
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
              <p v-else class="text-[15px] font-semibold leading-snug text-muted">
                未绑定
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
                <span>绑定寝室</span>
                <MagpieIcon name="chev-right" :size="12" />
              </button>
            </div>
          </article>
        </section>

        <!-- 2. FULL-WIDTH ASYMMETRIC DESKTOP WORKSPACE: Timetable (8/12) + Canvas & YourTJ (4/12) -->
        <div class="grid grid-cols-1 @[980px]:grid-cols-12 gap-4 items-start">
          <!-- LEFT 8 COLS: Continuous Weekly Timetable -->
          <section
            data-testid="weekly-timetable-section"
            aria-label="周课表"
            class="@[980px]:col-span-8 overflow-hidden rounded-[18px] bg-surface"
          >
            <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
              <div class="flex min-w-0 flex-wrap items-center gap-2">
                <MagpieIcon name="clock" :size="14" class="text-muted" />
                <h3 class="text-[13.5px] font-semibold text-foreground">
                  {{ weekMode === "this" ? "本周课表" : "下周课表" }}
                </h3>
                <span
                  data-testid="timetable-semester-label"
                  class="hud-tabular rounded-full bg-default px-2.5 py-0.5 text-[11px] font-medium text-muted"
                >
                  第 {{ board.weekTimetable.weekNumber }} 周 · {{ board.weekTimetable.courses.length }} 门
                </span>
              </div>

              <div class="flex items-center gap-2">
                <div class="hidden sm:flex items-center gap-2.5 text-[11px] text-muted mr-1">
                  <span class="inline-flex items-center gap-1">
                    <span class="h-2 w-2 rounded-full bg-success" aria-hidden="true" />
                    <span>上课中</span>
                  </span>
                  <span class="inline-flex items-center gap-1">
                    <span class="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
                    <span>下节</span>
                  </span>
                </div>

                <div
                  v-sliding-pill="weekMode"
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
                  aria-label="刷新课表与看板"
                  title="刷新"
                  :disabled="boardLoading"
                  class="button button--tertiary button--sm button--icon-only !h-7 !w-7 !p-0 cursor-pointer"
                  @click="loadStudentBoard()"
                >
                  <MagpieIcon name="sync" :size="13" :class="boardLoading ? 'animate-spin' : ''" />
                </button>
              </div>
            </div>

            <!-- Course Selection Action Bar -->
            <Transition name="hud-reveal">
              <div
                v-if="selectedCourse !== null"
                data-testid="timetable-course-popover"
                class="flex flex-wrap items-center justify-between gap-2 bg-accent-soft px-4 py-2.5"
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
                    <MagpieIcon name="sessions" :size="12" />
                    <span>问助手</span>
                  </button>

                  <button
                    type="button"
                    data-testid="course-search-yourtj-btn"
                    class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] cursor-pointer"
                    @click="handleCourseSearchYourtj(selectedCourse)"
                  >
                    <MagpieIcon name="search" :size="12" />
                    <span>口碑</span>
                  </button>

                  <button
                    type="button"
                    aria-label="关闭课程操作栏"
                    class="button button--ghost button--sm button--icon-only !h-7 !w-7 !p-0 text-muted hover:text-foreground cursor-pointer"
                    @click="selectedCourse = null"
                  >
                    <MagpieIcon name="close" :size="13" />
                  </button>
                </div>
              </div>
            </Transition>

            <!-- 7-Day × Exact Section Matrix -->
            <div class="hud-bare-scroll overflow-x-auto">
              <Transition :name="weekMode === 'next' ? 'hud-tab-fwd' : 'hud-tab-back'" mode="out-in">
              <div :key="weekMode" class="min-w-[600px]">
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
                      今
                    </span>
                  </div>
                </div>

                <div
                  data-testid="timetable-section-grid"
                  class="relative grid"
                  :style="{
                    gridTemplateColumns: '52px repeat(7, minmax(0, 1fr))',
                    gridTemplateRows: `repeat(${visibleTimetableSections.length}, minmax(40px, 1fr))`,
                  }"
                >
                  <template v-for="slot in visibleTimetableSections" :key="`sec-row-${slot.section}`">
                    <div
                      :data-testid="`timetable-section-row-${slot.section}`"
                      :class="[
                        'flex flex-col items-center justify-center border-b border-[var(--hud-hairline)] px-1 py-1 text-center',
                        slot.section === visibleTimetableSections.length ? 'border-b-0' : '',
                      ]"
                      :style="{ gridColumn: '1', gridRow: String(slot.section) }"
                    >
                      <span class="hud-tabular text-[11px] font-semibold leading-tight text-foreground">
                        {{ slot.section }}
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

                      <div class="mt-1 flex flex-wrap items-center gap-1 min-w-0">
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
                    </button>
                  </div>
                </div>
              </div>
              </Transition>
            </div>

            <div
              v-if="board.weekTimetable.courses.length === 0"
              data-testid="timetable-empty-hint"
              class="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--hud-hairline)] bg-surface-secondary px-4 py-2.5 text-[12px] text-muted"
            >
              <span>{{ effectiveAuthenticated ? "本周无排课" : "登录后同步本周排课" }}</span>
              <button
                v-if="!effectiveAuthenticated"
                type="button"
                class="text-[12px] font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                @click="toggleDemoMode(true)"
              >
                演示预览
              </button>
            </div>
          </section>

          <!-- RIGHT 4 COLS: Stacked Canvas To-Dos + YourTJ -->
          <div class="@[980px]:col-span-4 space-y-4 min-w-0">
            <!-- Canvas To-Dos -->
            <section
              data-testid="canvas-todos-section"
              aria-label="Canvas 待办"
              class="flex flex-col rounded-[18px] bg-surface"
            >
              <div class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
                <div class="flex items-center gap-2">
                  <MagpieIcon name="rules" :size="14" class="text-muted" />
                  <h3 class="text-[13.5px] font-semibold text-foreground">Canvas 待办</h3>
                  <span class="hud-tabular rounded-full bg-default px-2 py-0.5 text-[11px] font-medium text-muted">
                    {{ filteredCanvasTodos.length }}
                  </span>
                </div>

                <div
                  v-sliding-pill="canvasFilter"
                  class="hud-seg-track"
                  role="tablist"
                  aria-label="Canvas 待办筛选"
                >
                  <button
                    v-for="filter in CANVAS_FILTER_PILLS"
                    :key="filter.id"
                    type="button"
                    role="tab"
                    :aria-selected="canvasFilter === filter.id"
                    :data-testid="`canvas-filter-${filter.id}`"
                    :class="[
                      'hud-seg-pill !px-2 !text-[11px]',
                      canvasFilter === filter.id ? 'hud-seg-pill-active' : '',
                    ]"
                    @click="canvasFilter = filter.id"
                  >
                    {{ filter.label }}
                  </button>
                </div>
              </div>

              <TransitionGroup
                v-if="filteredCanvasTodos.length > 0"
                name="hud-list"
                tag="div"
                class="relative divide-y divide-[var(--hud-hairline)]"
              >
                <div
                  v-for="todo in filteredCanvasTodos"
                  :key="todo.id"
                  data-testid="canvas-todo-item"
                  class="hud-spring-card flex items-start justify-between gap-2 px-4 py-3 hover:bg-surface-secondary"
                >
                  <div class="min-w-0 flex-1 space-y-1">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <span class="truncate max-w-[140px] rounded-full bg-default px-2 py-0.5 text-[10.5px] font-medium text-muted">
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
                        class="inline-flex items-center gap-1 text-[10.5px] text-success-soft-foreground"
                      >
                        <MagpieIcon name="check" :size="11" />
                        已交
                      </span>
                    </div>

                    <p class="truncate text-[12.5px] font-medium text-foreground" :title="todo.title">
                      {{ todo.title }}
                    </p>
                  </div>

                  <div class="flex shrink-0 items-center gap-1 pt-0.5">
                    <button
                      type="button"
                      data-testid="canvas-todo-ask-btn"
                      aria-label="在 AI 助手中询问该作业"
                      title="问助手"
                      class="flex h-7 w-7 items-center justify-center rounded-full bg-accent-soft text-accent-soft-foreground transition-colors hover:bg-accent-soft-hover cursor-pointer"
                      @click="askFromCanvasTodo(todo)"
                    >
                      <MagpieIcon name="sessions" :size="13" />
                    </button>

                    <a
                      :href="todo.url"
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label="在 Canvas 打开"
                      title="打开原页面"
                      class="flex h-7 w-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground"
                      @click="handleExternalLinkClick($event, todo.url)"
                    >
                      <MagpieIcon name="open" :size="13" />
                    </a>
                  </div>
                </div>
              </TransitionGroup>

              <div
                v-else
                data-testid="canvas-todos-empty"
                class="flex items-center justify-between gap-2 px-4 py-5 text-[12px] text-muted"
              >
                <span>{{ board.canvasTodos.status === "login_required" && !isDemoActive ? "待登录" : "暂无待办" }}</span>
                <a
                  :href="board.canvasTodos.officialUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 text-[11.5px] font-medium text-accent-soft-foreground hover:underline"
                  @click="handleExternalLinkClick($event, board.canvasTodos.officialUrl)"
                >
                  <span>Canvas</span>
                  <MagpieIcon name="open" :size="11" />
                </a>
              </div>
            </section>

            <!-- YourTJ Hot & Quick Course Search -->
            <section
              data-testid="yourtj-section"
              aria-label="YourTJ 热门与查课"
              class="flex flex-col rounded-[18px] bg-surface"
            >
              <div class="flex items-center justify-between gap-2 border-b border-[var(--hud-hairline)] px-4 py-3">
                <div class="flex items-center gap-2">
                  <MagpieIcon name="people" :size="14" class="text-muted" />
                  <h3 class="text-[13.5px] font-semibold text-foreground">YourTJ</h3>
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
                  <MagpieIcon name="open" :size="12" />
                </a>
              </div>

              <div class="border-b border-[var(--hud-hairline)] px-4 py-3 space-y-2.5">
                <form class="flex items-center gap-2" @submit.prevent="runYourtjCourseSearch()">
                  <div class="relative flex-1">
                    <MagpieIcon
                      name="search"
                      :size="13"
                      class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                    />
                    <input
                      v-model="courseSearchQuery"
                      type="text"
                      data-testid="yourtj-course-search-input"
                      aria-label="搜课程查口碑"
                      placeholder="搜课程口碑"
                      class="h-8 w-full rounded-full bg-surface-secondary pl-9 pr-3 text-[12px] text-foreground placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/45"
                    />
                  </div>

                  <button
                    type="button"
                    data-testid="yourtj-course-search-btn"
                    aria-label="检索口碑"
                    :disabled="courseSearchLoading"
                    class="button button--primary button--sm !h-8 !px-3 !text-[11.5px] shrink-0 cursor-pointer"
                    @click="runYourtjCourseSearch()"
                  >
                    <MagpieIcon v-if="courseSearchLoading" name="spin" :size="12" class="animate-spin" />
                    <span v-else>搜索</span>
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

                <TransitionGroup
                  v-if="courseSearchResult !== null"
                  name="hud-list"
                  tag="div"
                  data-testid="yourtj-course-results"
                  class="relative space-y-2 pt-0.5"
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
                        <span v-if="item.teacher !== null" class="shrink-0 text-[11px] text-muted">
                          {{ item.teacher }}
                        </span>
                      </div>

                      <span class="hud-tabular inline-flex shrink-0 items-center rounded-full bg-warning-soft px-2 py-0.5 text-[10.5px] font-semibold text-warning-soft-foreground">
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
                        {{ item.reviewCount !== null ? `${item.reviewCount} 评` : "YourTJ" }}
                      </span>
                      <button
                        type="button"
                        class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground hover:underline cursor-pointer"
                        @click="
                          askInAssistant(
                            `结合 YourTJ 口碑帮我分析课程《${item.title}》${item.teacher !== null ? `（${item.teacher}）` : ''}的给分与作业量`,
                          )
                        "
                      >
                        <MagpieIcon name="sessions" :size="11" />
                        <span>AI 总结</span>
                      </button>
                    </div>
                  </div>

                  <p
                    v-if="courseSearchResult.courses.length === 0"
                    key="yourtj-empty"
                    class="text-[11.5px] text-muted"
                  >
                    无匹配课程
                  </p>
                </TransitionGroup>
              </div>

              <div v-if="board.yourtjHot.items.length > 0" class="divide-y divide-[var(--hud-hairline)]">
                <a
                  v-for="hot in board.yourtjHot.items.slice(0, 5)"
                  :key="hot.id"
                  data-testid="yourtj-hot-item"
                  :href="hot.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="hud-spring-card flex items-start justify-between gap-2 px-4 py-2.5 hover:bg-surface-secondary"
                  @click="handleExternalLinkClick($event, hot.url)"
                >
                  <div class="min-w-0 flex-1 space-y-1">
                    <div class="flex flex-wrap items-center gap-1.5">
                      <span class="rounded-full bg-[var(--hud-purple-tint)] px-2 py-0.5 text-[10px] font-medium text-[var(--hud-purple-text)]">
                        {{ hot.category }}
                      </span>
                      <span class="hud-tabular inline-flex items-center gap-2 text-[10.5px] text-muted">
                        <span>{{ hot.replyCount }} 评</span>
                        <span>{{ hot.viewCount }} 阅</span>
                      </span>
                    </div>

                    <p class="line-clamp-1 text-[12.5px] font-medium text-foreground">
                      {{ hot.title }}
                    </p>
                  </div>

                  <MagpieIcon name="open" :size="13" class="mt-1 text-muted" />
                </a>
              </div>
            </section>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>
