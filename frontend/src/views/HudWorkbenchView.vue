<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  type CourseExploreData,
  type CourseExploreItem,
  exploreCampusCourses,
} from "../api/campus_deep";
import {
  type StudentBoardData,
  type StudentBoardRefresh,
  type StudentCanvasTodoItem,
  type StudentCourseSlot,
  type StudentPrefsState,
  type TimetableWeekMode,
  type TodoUrgency,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../api/studentBoard";
import ContextInsight from "../components/ContextInsight.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import StudySpaceCards from "../components/workbench/StudySpaceCards.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";
import { workbenchCourseToneClass } from "../composables/useCoursePalette";
import { postNativeHudMessage } from "../composables/useHudTheme";
import { vSlidingPill } from "../composables/useSlidingIndicator";
import { useStudentBoardRefresh } from "../composables/useStudentBoardRefresh";

type CanvasFilterMode = "upcoming" | "overdue" | "submitted" | "unknown";
const CANVAS_FILTER_PILLS: readonly { id: CanvasFilterMode; label: string }[] = [
  { id: "upcoming", label: "待交" },
  { id: "overdue", label: "逾期" },
  { id: "submitted", label: "已交" },
  { id: "unknown", label: "待确认" },
];

interface WeekdayColumn {
  readonly weekday: number;
  readonly label: string;
}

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

function buildClientDemoStudentBoard(
  week: TimetableWeekMode,
  prefs: StudentPrefsState,
): StudentBoardData {
  const customRoom =
    prefs.dormBuilding.length > 0 || prefs.dormRoom.length > 0
      ? [prefs.dormCampus, prefs.dormBuilding, prefs.dormRoom].filter((s) => s.length > 0).join(" ")
      : "嘉定 友园8号楼 422";
  const isThisWeek = week === "this";
  const demoCourses: readonly [string, string, string, string, string, number, number, number, string, boolean, boolean][] = [
    ["操作系统原理", "操作系统", "张伟", "博楼 B204", "嘉定", 1, 1, 2, "08:00 - 09:35", false, !isThisWeek],
    ["软件工程导论", "软件工程", "刘琴", "安楼 A305", "嘉定", 2, 5, 6, "13:30 - 15:05", false, false],
    ["数据结构与算法", "数据结构", "王磊", "济事楼 430", "嘉定", 3, 3, 4, "10:00 - 11:35", isThisWeek, false],
    ["计算机网络", "计算机网络", "陈明", "通达馆 103", "嘉定", 3, 7, 8, "15:25 - 17:00", false, isThisWeek],
    ["人工智能与大模型实践", "大模型实践", "周航", "南楼 211", "四平", 4, 9, 11, "18:30 - 21:05", false, false],
    ["概率论与数理统计", "概率统计", "林芳", "广楼 G108", "嘉定", 5, 1, 2, "08:00 - 09:35", false, false],
  ];
  const demoTodos: readonly [string, string, string, TodoUrgency, string][] = [
    ["红黑树与跳表性能对比实验报告", "数据结构与算法", "今天 23:59", "critical", "101/assignments/1"],
    ["进程调度与信号量同步 Lab 2", "操作系统原理", "明天 20:00", "high", "102/assignments/2"],
    ["需求分析规约与顺序图小组互评", "软件工程导论", "3天后", "medium", "103/assignments/3"],
    ["贝叶斯估计在线测验 Quiz 3", "概率论与数理统计", "已逾期 1 天", "critical", "104/assignments/4"],
  ];
  const demoHot: readonly [string, string, string, number, number, number, string][] = [
    ["2026 春季学期跨校区选课与嘉定—四平班车避坑指南", "选课攻略", "jiading_walker", 46, 1820, 93, "1024"],
    ["数据结构与算法期末复习重点与历年实验评分细则汇总", "学习交流", "cs_tongji", 31, 1340, 78, "1025"],
    ["嘉定友园食堂夜宵窗口上新测评", "校园生活", "foodie_tj", 19, 860, 41, "1026"],
  ];

  return {
    generatedAt: new Date().toISOString(),
    isDemoData: true,
    authState: {
      authenticated: false,
      tongjiConnected: false,
      userName: "同济演示同学",
      sites: { jw: "demo", canvas: "demo", card: "demo", space: "ok" },
    },
    currentOrNextClass: { state: "in_progress", courseName: "数据结构与算法", statusLabel: "正在上课", timeRange: "10:00 - 11:35", room: "济事楼 430", sectionLabel: "3-4节", campus: "嘉定", progressPercent: 62 },
    weekTimetable: {
      semesterLabel: "2025-2026学年第二学期",
      weekNumber: isThisWeek ? 8 : 9,
      weekMode: week,
      todayWeekday: 3,
      courses: demoCourses.map(([courseName, shortName, teacher, room, campus, weekday, startSection, endSection, timeRange, isCurrent, isNext], idx) => ({
        id: `demo-${week}-${idx + 1}`, courseName, shortName, teacher, room, campus, weekday, startSection, endSection, timeRange, isCurrent, isNext,
      })),
    },
    canvasTodos: {
      status: "ok",
      totalPending: demoTodos.length,
      overdueCount: 1,
      overdueKnown: true,
      officialUrl: "https://canvas.tongji.edu.cn/",
      items: demoTodos.map(([title, courseName, dueLabel, urgency, path], idx) => ({
        id: `demo-todo-${idx + 1}`, title, courseName, dueAt: null, dueLabel, urgency, submitted: false, url: `https://canvas.tongji.edu.cn/courses/${path}`,
      })),
    },
    cardBalance: { status: "ok", balanceText: "¥ 86.50", subtitle: "校园一卡通", officialUrl: "https://yikatong.tongji.edu.cn/" },
    dormBalance: { status: "ok", electricityText: "电 48.2 度", waterText: "水 9.4 吨", roomLabel: customRoom, notice: null },
    yourtjHot: {
      status: "ok",
      officialUrl: "https://f.yourtj.de/?sort=hot",
      items: demoHot.map(([title, category, author, replyCount, viewCount, likeCount, topicId], idx) => ({
        id: `demo-hot-${idx + 1}`, title, category, author, replyCount, viewCount, likeCount, url: `https://f.yourtj.de/d/${topicId}`,
      })),
    },
  };
}

function handleExternalLinkClick(event: MouseEvent, url: string): void {
  if (url.length === 0) return;
  if (postNativeHudMessage({ action: "openExternal", url })) {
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

function isOverdue(item: StudentCanvasTodoItem): boolean {
  return item.dueAt
    ? Date.parse(item.dueAt) < Date.parse(board.value.generatedAt)
    : /逾期|已截止/.test(item.dueLabel);
}

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const studentPrefs = useStudentPrefs();
const lifecycleController = new AbortController();

const board = ref<StudentBoardData>(createFallbackStudentBoard());
const initialLoad = ref(true);
const boardError = ref<string | null>(null);
const weekMode = ref<TimetableWeekMode>("this");
const canvasFilter = ref<CanvasFilterMode>("upcoming");
const selectedCourseId = ref<string | null>(null);
const selectedAssignmentId = ref<string | null>(null);
const currentRefresh = ref<StudentBoardRefresh>();
const { refresh, invalidate, now } = useStudentBoardRefresh({ board, load: loadStudentBoard });

const activeWeek = computed(() => board.value.weekTimetable);
const viewingThisWeek = computed(() => activeWeek.value.weekMode === "this");
const selectedCourse = computed(() => activeWeek.value.courses.find((c) => c.id === selectedCourseId.value));
const selectedAssignment = computed(() => board.value.canvasTodos.items.find((a) => a.id === selectedAssignmentId.value));
const banner = computed(() => board.value.currentOrNextClass);
const realTimeClass = computed(() => banner.value.state === "in_progress" || banner.value.state === "upcoming");
const effectiveAuthenticated = computed(() => auth.isAuthenticated.value || board.value.authState.authenticated);
const isDemoActive = computed(() => studentPrefs.prefs.value.demoMode || board.value.isDemoData);
const showUnauthActionStrip = computed(() => !initialLoad.value && !effectiveAuthenticated.value && !isDemoActive.value);
const isDormConfigured = computed(() => board.value.dormBalance.status !== "unconfigured" || !!studentPrefs.prefs.value.dormRoom);
const calendarDays = computed(() =>
  activeWeek.value.courses.some((course) => course.weekday > 5) ? WEEKDAY_COLUMNS : WEEKDAY_COLUMNS.slice(0, 5),
);
const calendarEmpty = computed(() => {
  if (initialLoad.value || sourceBusy("jw")) return "正在同步课表";
  const status = board.value.sources?.jw?.status;
  if (boardError.value) return "暂时无法获取课表";
  if (activeWeek.value.weekMode !== weekMode.value) return "正在同步课表";
  if (status === "login_required" || banner.value.state === "auth_required") return "登录后查看课表";
  if (status === "syncing" || (viewingThisWeek.value && banner.value.state === "syncing")) return "正在同步课表";
  if (status === "unavailable" || (viewingThisWeek.value && banner.value.state === "unavailable")) return "暂时无法获取课表";
  return viewingThisWeek.value ? "本周无排课" : "下周无排课";
});

const canvas = computed(() => board.value.canvasTodos);
const canvasReady = computed(() => ["ok", "partial", "stale"].includes(canvas.value.status));
const assignments = computed(() => {
  const pending = canvas.value.items.filter((item) => !item.submitted && item.submissionKnown !== false);
  return {
    upcoming: pending.filter((item) => !isOverdue(item)),
    overdue: pending.filter(isOverdue),
    submitted: canvas.value.items.filter((item) => item.submitted),
    unknown: canvas.value.items.filter((item) => item.submissionKnown === false),
  };
});
function courseNameKey(name: string): string {
  return name.trim().replace(/(?:\s+\d{6,}|\s*[（(]\d{6,}[）)])$/u, "");
}

const courseAssignments = computed(() => {
  if (!selectedCourse.value) return [];
  const name = courseNameKey(selectedCourse.value.courseName);
  return [...assignments.value.upcoming, ...assignments.value.overdue].filter(
    (item) => courseNameKey(item.courseName) === name,
  );
});

const pendingKnown = computed(() =>
  canvasReady.value && (
    canvas.value.totalPending > 0 ||
    (canvas.value.status === "ok" && !sourceBusy("canvas") && !assignments.value.unknown.length &&
      !boardError.value && board.value.sources?.canvas?.status !== "unavailable")
  ),
);
const nearestAssignment = computed(() => assignments.value.upcoming[0]);
const filters = computed(() => CANVAS_FILTER_PILLS.filter(({ id }) => id !== "unknown" || assignments.value.unknown.length));
const filteredTodos = computed(() => assignments.value[canvasFilter.value]);
const canvasSummary = computed(() => {
  if (initialLoad.value || canvas.value.status === "syncing" || sourceBusy("canvas")) return "正在同步 Canvas";
  if (boardError.value || board.value.sources?.canvas?.status === "unavailable") return "暂时无法获取作业";
  if (canvas.value.status === "login_required") return "登录后查看作业";
  if (!canvasReady.value) return "暂时无法获取作业";
  if (assignments.value.unknown.length) return "部分作业的提交状态待确认";
  return canvas.value.status === "partial" ? "部分课程暂未同步" : "未来七天暂无待交作业";
});

const canvasEmpty = computed(() => {
  if (!canvasReady.value) return canvasSummary.value;
  if (canvasFilter.value === "overdue") return canvas.value.overdueKnown ? "没有逾期作业" : "逾期情况待核实";
  if (canvasFilter.value === "submitted") return "近七天暂无已交作业";
  return canvasSummary.value;
});

const cardText = computed(() => formatCardBalanceText(board.value.cardBalance.balanceText));
const cardStatus = computed(() => {
  if (sourceBusy("card")) return "同步中";
  switch (board.value.cardBalance.status) {
    case "low":
    case "warning": return "余额偏低";
    case "login_required": return "待登录";
    case "syncing": return "同步中";
    case "ok": return cardText.value === "--" ? "暂未获取" : sourceTime("card") || "已同步";
    default: return "暂未获取";
  }
});

function sourceBusy(key: StudentBoardRefresh): boolean {
  return currentRefresh.value === key || board.value.sources?.[key]?.refreshing === true;
}

function sourceTime(key: StudentBoardRefresh): string {
  const source = board.value.sources?.[key];
  if (sourceBusy(key)) return "更新中";
  if (source?.status === "unavailable") return "更新失败";
  if (source?.status === "partial") return "部分同步";
  if (!source?.fetchedAt || isDemoActive.value) return "";
  const minutes = Math.floor((now.value.getTime() - Date.parse(source.fetchedAt)) / 60_000);
  if (minutes < 1) return "刚刚更新";
  if (minutes < 60) return `${minutes} 分钟前`;
  return new Date(source.fetchedAt).toLocaleString("zh-CN", {
    month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
  });
}

async function loadStudentBoard(source?: StudentBoardRefresh): Promise<void> {
  currentRefresh.value = source;
  const prefs = studentPrefs.prefs.value;
  const week = weekMode.value;
  const res = await fetchStudentBoard(
    {
      ...(source && { refresh: source }),
      week,
      demo: prefs.demoMode,
      dormCampus: prefs.dormCampus,
      dormBuilding: prefs.dormBuilding,
      dormFloor: prefs.dormFloor,
      dormRoom: prefs.dormRoom,
    },
    { signal: lifecycleController.signal },
  );
  currentRefresh.value = undefined;
  if (lifecycleController.signal.aborted || week !== weekMode.value || prefs.demoMode !== studentPrefs.prefs.value.demoMode) return;
  initialLoad.value = false;
  boardError.value = null;
  if (res.ok) {
    board.value = res.value;
    if (!res.value.isDemoData) {
      auth.syncSitesFromBoard(res.value.authState.sites, res.value.authState.authenticated);
    }
    if (week === "this" && res.value.weekTimetable.semesterLabel) {
      auth.setSemesterWeekPill(`${res.value.weekTimetable.semesterLabel} · 第 ${res.value.weekTimetable.weekNumber} 教学周`);
    }
  } else if (prefs.demoMode) {
    board.value = buildClientDemoStudentBoard(week, prefs);
  } else {
    boardError.value = "连接失败，暂时无法更新";
    weekMode.value = activeWeek.value.weekMode;
  }
}

function selectCourseSlot(course: StudentCourseSlot): void {
  selectedAssignmentId.value = null;
  selectedCourseId.value = selectedCourseId.value === course.id ? null : course.id;
}

function selectAssignment(todo: StudentCanvasTodoItem): void {
  selectedCourseId.value = null;
  selectedAssignmentId.value = todo.id;
}

function closeDetail(): void {
  selectedCourseId.value = null;
  selectedAssignmentId.value = null;
}

function switchWeekMode(week: TimetableWeekMode): void {
  if (weekMode.value === week) return;
  selectedCourseId.value = null;
  weekMode.value = week;
}

function handleAuthSucceeded(): void {
  if (studentPrefs.prefs.value.demoMode) studentPrefs.setDemoMode(false);
}

watch(
  [
    weekMode,
    () => studentPrefs.prefs.value.demoMode,
    () => studentPrefs.prefs.value.dormCampus,
    () => studentPrefs.prefs.value.dormBuilding,
    () => studentPrefs.prefs.value.dormFloor,
    () => studentPrefs.prefs.value.dormRoom,
    auth.authVersion,
  ],
  () => void invalidate(),
);

watch(() => route.query, ({ course, assignment, canvas, q }) => {
  if (route.path !== "/workbench") return;
  if (typeof q === "string" && q.trim()) {
    void router.replace({ path: "/chat", query: { q: q.trim() } });
    return;
  }
  if (typeof course === "string") {
    switchWeekMode("this");
    selectedCourseId.value = course;
    selectedAssignmentId.value = null;
  } else if (typeof assignment === "string") {
    selectedAssignmentId.value = assignment;
    selectedCourseId.value = null;
  } else if (canvas === "pending") {
    closeDetail();
    canvasFilter.value = "upcoming";
  } else {
    return;
  }
  // Consume the handoff so the same notification can reopen a dismissed detail.
  void router.replace({ path: "/workbench" });
}, { immediate: true });

watch(() => assignments.value.unknown.length, (count) => {
  if (!count && canvasFilter.value === "unknown") canvasFilter.value = "upcoming";
});

onMounted(() => window.addEventListener("tongji-hud:auth-succeeded", handleAuthSucceeded));
onUnmounted(() => {
  window.removeEventListener("tongji-hud:auth-succeeded", handleAuthSucceeded);
  lifecycleController.abort();
  courseSearchController?.abort();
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
  return TONGJI_SECTIONS.slice(0, maxEnd);
});

const placedWorkbenchCourses = computed<readonly PlacedWorkbenchCourse[]>(() => {
  const byDay = new Map<number, StudentCourseSlot[]>();
  for (const slot of board.value.weekTimetable.courses) {
    const day = slot.weekday;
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
        placed.push({
          course,
          weekdayColumn: day + 1,
          startRow: course.startSection,
          endRowExclusive: course.endSection + 1,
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

const preferredStudyCampus = computed<string>(() => {
  const fromDorm = studentPrefs.prefs.value.dormCampus;
  if (fromDorm.includes("四平")) return "四平";
  if (fromDorm.includes("嘉定")) return "嘉定";
  const fromClass = banner.value.campus;
  if (fromClass.includes("四平")) return "四平";
  if (fromClass.includes("嘉定")) return "嘉定";
  const firstCourseCampus = board.value.weekTimetable.courses[0]?.campus ?? "";
  return firstCourseCampus.includes("四平") ? "四平" : "嘉定";
});

const courseSwrCache = new Map<string, CourseExploreData>();
const courseSearchQuery = ref("");
const courseSearchLoading = ref(false);
const courseSearchError = ref<string | null>(null);
const courseSearchResult = ref<CourseExploreData | null>(null);
const showReviews = ref(false);
let courseSearchController: AbortController | null = null;


function askInAssistant(prompt: string): void {
  palette.openQuickAsk(prompt, "校园速查");
}

async function runYourtjCourseSearch(preset?: string): Promise<void> {
  if (preset !== undefined) courseSearchQuery.value = preset;
  const keyword = courseSearchQuery.value.trim();
  if (!keyword) return;

  const key = keyword.toLowerCase();
  const cached = courseSwrCache.get(key);
  showReviews.value = true;
  courseSearchResult.value = cached ?? null;
  courseSearchError.value = null;
  courseSearchLoading.value = cached === undefined;
  courseSearchController?.abort();
  const controller = new AbortController();
  courseSearchController = controller;

  try {
    const result = await exploreCampusCourses(keyword, { signal: controller.signal });
    if (controller.signal.aborted) return;
    if (result.ok && result.value.data) {
      courseSearchResult.value = result.value.data;
      courseSwrCache.set(key, result.value.data);
    } else if (!cached) {
      courseSearchError.value = result.ok ? result.value.notice ?? "暂无结果" : result.reason;
    }
  } catch {
    if (!cached && !controller.signal.aborted) courseSearchError.value = "暂时无法获取评课";
  } finally {
    if (!controller.signal.aborted) courseSearchLoading.value = false;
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

</script>

<template>
  <div data-testid="hud-workbench-shell" class="flex min-h-0 min-w-0 flex-1 bg-background text-foreground">
    <main
      data-testid="student-dashboard-pane"
      class="dashboard hud-bare-scroll min-w-0 flex-1 overflow-y-auto"
      @keydown.esc="selectedAssignment ? selectedAssignmentId = null : closeDetail()"
    >
      <div class="board">
        <div
          v-if="showUnauthActionStrip || isDemoActive || boardError"
          :data-testid="isDemoActive ? 'demo-active-strip' : 'unauth-action-strip'"
          class="board-message flex items-center justify-between gap-3 text-xs"
        >
          <span :role="boardError ? 'alert' : 'status'" :class="boardError ? 'text-danger-soft-foreground' : 'text-muted'">
            {{ boardError ?? (isDemoActive ? '演示数据' : '同济统一身份认证') }}
          </span>
          <div class="flex items-center gap-3">
            <button v-if="boardError" type="button" class="quiet-action" @click="refresh()">重试</button>
            <button
              v-if="showUnauthActionStrip || isDemoActive"
              type="button"
              class="quiet-action"
              data-testid="demo-mode-toggle-btn"
              @click="studentPrefs.setDemoMode(!isDemoActive)"
            >
              {{ isDemoActive ? "退出演示" : "演示预览" }}
            </button>
            <button
              v-if="!effectiveAuthenticated"
              data-testid="oneclick-login-btn"
              type="button"
              class="button button--sm button--primary !h-7 !px-4 !text-xs"
              @click="auth.loginOrManage()"
            >一键登录</button>
          </div>
        </div>

        <section
          data-testid="hero-card-class"
          :data-class-state="banner.state"
          :class="[
            'focus-course focus-area hud-spring-card',
            banner.state === 'in_progress' ? 'hud-glow-card-active bg-success-soft'
            : banner.state === 'upcoming' ? 'hud-glow-card-upcoming bg-accent-soft' : 'bg-surface',
          ]"
        >
          <div class="flex min-w-0 items-center gap-2 text-xs">
            <span
              data-testid="hero-class-status"
              class="shrink-0 font-medium"
              :class="banner.state === 'in_progress' ? 'text-success-soft-foreground' : 'text-accent-soft-foreground'"
            >
              {{ initialLoad ? "课表" : banner.state === "auth_required" ? "今日课程" : banner.statusLabel }}
            </span>
            <span v-if="realTimeClass" class="hud-tabular truncate text-[var(--hud-ink-2)]">{{ banner.timeRange }}</span>
            <span v-if="banner.campus" data-testid="hero-class-campus" class="ml-auto shrink-0 text-muted">{{ banner.campus }}</span>
          </div>
          <div class="flex min-w-0 items-baseline gap-3">
            <h2 data-testid="hero-class-name" class="focus-name truncate" :title="banner.courseName">
              {{ initialLoad ? "正在获取课表" : banner.state === "auth_required" ? "登录后查看课程" : banner.courseName }}
            </h2>
            <strong
              v-if="realTimeClass && banner.room"
              data-testid="hero-class-room"
              class="max-w-[50%] shrink-0 truncate text-[15px] font-medium"
              :title="banner.room"
            >{{ banner.room }}</strong>
          </div>
          <span v-if="!realTimeClass && banner.state === 'done_today' && banner.room" class="truncate text-xs text-muted">
            {{ banner.timeRange }} · {{ banner.room }}
          </span>
          <div v-if="banner.state === 'in_progress'" class="absolute inset-x-0 bottom-0 h-[3px] bg-success/10">
            <div data-testid="hero-class-progress" class="h-full bg-success" :style="{ width: `${banner.progressPercent}%` }" />
          </div>
        </section>

        <section data-testid="hero-card-canvas" class="focus-deadline focus-area hud-spring-card bg-surface">
          <div class="flex min-w-0 items-center gap-2 text-xs">
            <a
              data-testid="hero-canvas-link"
              :href="canvas.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="quiet-action inline-flex shrink-0 items-center gap-1"
              @click="handleExternalLinkClick($event, canvas.officialUrl)"
            >Canvas <MagpieIcon name="open" :size="11" /></a>
            <span v-if="pendingKnown" data-testid="hero-canvas-count" class="hud-tabular text-muted">{{ canvas.totalPending }} 项待办</span>
            <button v-if="canvas.overdueCount > 0" data-testid="hero-canvas-overdue" type="button"
              class="shrink-0 text-danger-soft-foreground hover:underline"
              @click="closeDetail(); canvasFilter = 'overdue'"
            >含 {{ canvas.overdueCount }} 项逾期</button>
          </div>
          <button
            v-if="nearestAssignment"
            type="button"
            class="flex min-w-0 items-baseline justify-between gap-2 text-left"
            data-testid="hero-next-assignment"
            @click="selectAssignment(nearestAssignment)"
          >
            <span class="deadline-name line-clamp-2 text-[16px] font-semibold leading-tight hover:text-accent-soft-foreground" :title="nearestAssignment.title">{{ nearestAssignment.title }}</span>
            <span :class="['hud-tabular shrink-0 text-[13px] font-semibold', nearestAssignment.urgency === 'critical' ? 'text-danger-soft-foreground' : 'text-[var(--hud-ink-2)]']">
              {{ nearestAssignment.dueLabel }}
            </span>
          </button>
          <strong v-else class="truncate text-[15px] font-medium">
            {{ canvasReady && canvas.overdueCount ? "有逾期作业待处理" : canvasSummary }}
          </strong>
        </section>

        <section data-testid="weekly-timetable-section" aria-label="周课表" class="week-sheet panel">
          <div class="section-head">
            <h2>课表</h2>
            <span v-if="activeWeek.weekMode === weekMode && !initialLoad" data-testid="timetable-semester-label" class="text-xs text-muted">
              第 {{ activeWeek.weekNumber }} 周
            </span>
            <span v-if="activeWeek.courses.length" class="source-time truncate">{{ sourceTime('jw') }}</span>
            <div class="ml-auto flex items-center gap-1">
              <div v-sliding-pill="weekMode" class="hud-seg-track" role="group" aria-label="课表教学周">
                <button
                  v-for="week in (['this','next'] as const)" :key="week"
                  type="button" :data-testid="`timetable-week-${week}`"
                  :aria-pressed="weekMode === week"
                  :class="['hud-seg-pill', { 'hud-seg-pill-active': weekMode === week }]"
                  @click="switchWeekMode(week)"
                >{{ week === 'this' ? '本周' : '下周' }}</button>
              </div>
              <button type="button" data-testid="workspace-refresh-btn" class="mini-action"
                aria-label="刷新课表" :title="['刷新课表', sourceTime('jw')].filter(Boolean).join(' · ')" :disabled="sourceBusy('jw')" @click="refresh('jw')">
                <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': sourceBusy('jw') }" />
              </button>
            </div>
          </div>

          <div class="week-matrix" :style="{ '--days': calendarDays.length }">
            <div class="calendar-header">
              <div class="text-muted">节次</div>
              <div
                v-for="day in calendarDays" :key="day.weekday"
                :data-testid="`timetable-day-header-${day.weekday}`"
                :data-today="viewingThisWeek && day.weekday === activeWeek.todayWeekday"
              >
                {{ day.label }}
              </div>
            </div>
            <div
              data-testid="timetable-section-grid" class="calendar-grid"
              :style="{ gridTemplateRows: `repeat(${visibleTimetableSections.length}, minmax(22px, 1fr))` }"
            >
              <div
                v-for="day in calendarDays" :key="`day-${day.weekday}`" aria-hidden="true"
                :class="['rounded-xl', viewingThisWeek && day.weekday === activeWeek.todayWeekday ? 'bg-accent-soft/40' : 'bg-surface-secondary/55']"
                :style="{ gridColumn: day.weekday + 1, gridRow: '1 / -1' }"
              />
              <div
                v-for="slot in visibleTimetableSections" :key="slot.section"
                :data-testid="`timetable-section-row-${slot.section}`"
                class="section-time hud-tabular"
                :style="{ gridColumn: 1, gridRow: slot.section }"
              >
                <span>{{ slot.section }}</span><time>{{ slot.startTime }}</time>
              </div>
              <div
                v-for="placed in placedWorkbenchCourses"
                :key="placed.course.id" class="relative z-10 flex min-h-0 min-w-0"
                :style="{
                  gridColumn: placed.weekdayColumn,
                  gridRow: `${placed.startRow} / ${placed.endRowExclusive}`,
                  width: `${100 / placed.overlapCount}%`,
                  marginLeft: `${(placed.overlapIndex * 100) / placed.overlapCount}%`,
                }"
              >
                <button
                  type="button"
                  data-testid="timetable-course-card"
                  :data-course-id="placed.course.id"
                  :data-start-section="placed.startRow"
                  :data-end-section="placed.endRowExclusive - 1"
                  :data-current="viewingThisWeek && placed.course.isCurrent"
                  :data-next="viewingThisWeek && placed.course.isNext"
                  :aria-pressed="selectedCourseId === placed.course.id"
                  :aria-label="[placed.course.courseName, placed.course.room, formatSectionRange(placed.course)].filter(Boolean).join(' · ')"
                  :title="[placed.course.courseName, placed.course.room, placed.course.teacher, placed.course.timeRange].filter(Boolean).join(' · ')"
                  :class="[
                    'course-cell hud-spring-card',
                    viewingThisWeek && placed.course.isCurrent ? 'hud-glow-card-active bg-success-soft'
                    : viewingThisWeek && placed.course.isNext ? 'hud-glow-card-upcoming bg-accent-soft'
                    : workbenchCourseToneClass(placed.course.courseName),
                  ]"
                  @click="selectCourseSlot(placed.course)"
                >
                  <span class="course-title">
                    <span class="full-name">{{ placed.course.courseName }}</span>
                    <span class="short-name" aria-hidden="true">{{ placed.course.shortName }}</span>
                  </span>
                  <span v-if="placed.course.room" class="course-room">{{ placed.course.room }}</span>
                  <span class="course-extra">
                    <span>{{ formatSectionRange(placed.course) }}</span>
                    <span class="truncate">{{ placed.course.campus }}</span>
                  </span>
                </button>
              </div>
              <p v-if="!activeWeek.courses.length" data-testid="timetable-empty-hint" class="empty-calendar" role="status">
                {{ calendarEmpty }}
              </p>
            </div>
          </div>
        </section>

        <div class="right-stack">
          <section data-testid="canvas-todos-section" class="panel assignment-list" aria-label="Canvas 作业">
            <div v-if="selectedCourse && !selectedAssignment" :key="selectedCourse.id" data-testid="timetable-course-popover" class="detail-pane">
              <div class="section-head">
                <h2 :title="selectedCourse.courseName">{{ selectedCourse.courseName }}</h2>
                <button class="mini-action ml-auto" aria-label="关闭课程详情" @click="closeDetail"><MagpieIcon name="close" :size="14" /></button>
              </div>
              <div class="flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-[var(--hud-ink-2)]">
                <span>{{ formatWeekdayLabel(selectedCourse.weekday) }} {{ formatSectionRange(selectedCourse) }}</span>
                <span>{{ selectedCourse.timeRange }}</span>
              </div>
              <p class="my-1 text-[15px] font-semibold">{{ [selectedCourse.campus, selectedCourse.room].filter(Boolean).join(" · ") }}</p>
              <span class="text-xs text-muted">{{ selectedCourse.teacher }}</span>
              <div v-if="courseAssignments.length" class="mt-2 space-y-1">
                <h3 class="text-xs text-muted">Canvas 未交作业</h3>
                <button
                  v-for="todo in courseAssignments" :key="todo.id" type="button"
                  data-testid="course-assignment"
                  class="flex w-full cursor-pointer items-center gap-2 py-1 text-left text-[13px] hover:text-accent-soft-foreground"
                  :title="todo.title" @click="selectedAssignmentId = todo.id"
                >
                  <span class="flex-1 truncate">{{ todo.title }}</span>
                  <span :class="['shrink-0 text-xs', todo.urgency === 'critical' ? 'text-danger-soft-foreground' : 'text-muted']">{{ todo.dueLabel }}</span>
                  <MagpieIcon name="chev-right" :size="12" />
                </button>
              </div>
              <div class="mt-3 flex flex-wrap gap-2">
                <button type="button" data-testid="course-search-yourtj-btn" class="small-pill" @click="runYourtjCourseSearch(selectedCourse.courseName)">查评课</button>
                <button type="button" data-testid="course-ask-ai-btn" class="small-pill"
                  @click="palette.openQuickAsk(`查询《${selectedCourse.courseName}》近期作业`, selectedCourse.courseName)"
                >问这门课</button>
              </div>
            </div>
            <div v-else-if="selectedAssignment" class="detail-pane" data-testid="assignment-detail">
              <button v-if="selectedCourse" type="button" class="quiet-action mb-2 inline-flex items-center gap-1 text-xs"
                data-testid="back-to-course" @click="selectedAssignmentId = null">
                <MagpieIcon name="chev-left" :size="12" />返回课程
              </button>
              <ContextInsight :key="selectedAssignment.id" :todo="selectedAssignment" expanded @close="selectedAssignmentId = null" />
            </div>
            <div v-show="!selectedCourse && !selectedAssignment" class="canvas-content">
              <div class="section-head">
                <h2 class="shrink-0">作业</h2>
                <span class="source-time truncate">{{ sourceTime('canvas') }}</span>
                <div v-sliding-pill="canvasFilter" class="hud-seg-track ml-auto" role="group" aria-label="筛选作业">
                  <button v-for="filter in filters" :key="filter.id" type="button"
                    :data-testid="`canvas-filter-${filter.id}`" :aria-pressed="canvasFilter === filter.id"
                    :class="['hud-seg-pill', { 'hud-seg-pill-active': canvasFilter === filter.id }]"
                    @click="canvasFilter = filter.id"
                  >{{ filter.label }}</button>
                </div>
                <button type="button" class="mini-action" data-testid="canvas-refresh-btn" aria-label="刷新 Canvas" :title="['刷新 Canvas', sourceTime('canvas')].filter(Boolean).join(' · ')"
                  :disabled="sourceBusy('canvas')" @click="refresh('canvas')">
                  <MagpieIcon name="sync" :size="13" :class="{ 'animate-spin': sourceBusy('canvas') }" />
                </button>
              </div>
              <TransitionGroup v-if="filteredTodos.length" name="hud-list" tag="div" class="rows hud-bare-scroll">
                <div v-for="todo in filteredTodos" :key="todo.id" class="assignment-row hud-spring-card" data-testid="canvas-todo-item">
                  <button type="button" class="min-w-0 flex-1 text-left" :title="todo.title" @click="selectAssignment(todo)">
                    <span class="block truncate text-[13px] font-medium">{{ todo.title }}</span>
                    <span class="flex items-baseline gap-2 text-[11.5px] text-muted">
                      <span class="truncate">{{ todo.courseName }}</span>
                      <span data-testid="canvas-todo-due" :class="['shrink-0', { 'text-danger-soft-foreground': !todo.submitted && todo.submissionKnown !== false && todo.urgency === 'critical' }]">
                        {{ todo.dueLabel }}
                      </span>
                    </span>
                  </button>
                  <button type="button" data-testid="canvas-todo-ask-btn" class="quiet-action shrink-0 text-xs" :aria-label="`查看作业要求 · ${todo.title}`" @click="selectAssignment(todo)">看要求</button>
                  <a :href="todo.url" target="_blank" rel="noopener noreferrer" title="在 Canvas 打开" :aria-label="`在 Canvas 打开 ${todo.title}`"
                    class="mini-action" @click="handleExternalLinkClick($event, todo.url)"><MagpieIcon name="open" :size="13" /></a>
                </div>
              </TransitionGroup>
              <p v-else data-testid="canvas-todos-empty" class="empty-status" role="status">{{ canvasEmpty }}</p>
            </div>
          </section>

          <section data-testid="yourtj-section" class="panel yourtj" aria-label="YourTJ 热门与评课">
            <div class="section-head">
              <a data-testid="yourtj-official-link" :href="board.yourtjHot.officialUrl" target="_blank" rel="noopener noreferrer"
                class="inline-flex shrink-0 items-center gap-1.5 hover:text-accent-soft-foreground"
                @click="handleExternalLinkClick($event, board.yourtjHot.officialUrl)">
                <h2>YourTJ 热门</h2><MagpieIcon name="open" :size="12" class="text-muted" />
              </a>
              <form class="review-search ml-auto" @submit.prevent="runYourtjCourseSearch()">
                <input v-model="courseSearchQuery" type="search" data-testid="yourtj-course-search-input"
                  placeholder="搜评课" aria-label="搜课程口碑" @keydown.esc="showReviews = false" />
                <button data-testid="yourtj-course-search-btn" type="button" aria-label="搜索评课" :disabled="courseSearchLoading"
                  class="mini-action" @click="runYourtjCourseSearch()">
                  <MagpieIcon :name="courseSearchLoading ? 'spin' : 'search'" :size="13" :class="{ 'animate-spin': courseSearchLoading }" />
                </button>
              </form>
              <button v-if="showReviews" type="button" aria-label="关闭评课" class="mini-action" @click="showReviews = false">
                <MagpieIcon name="close" :size="14" />
              </button>
              <button v-else type="button" aria-label="刷新 YourTJ" :title="['刷新 YourTJ', sourceTime('yourtj')].filter(Boolean).join(' · ')" class="mini-action" :disabled="sourceBusy('yourtj')" @click="refresh('yourtj')">
                <MagpieIcon name="sync" :size="13" :class="{ 'animate-spin': sourceBusy('yourtj') }" />
              </button>
            </div>
            <div class="rows hud-bare-scroll">
              <div v-if="showReviews" data-testid="yourtj-course-results" class="review-results">
                <p v-if="courseSearchLoading || courseSearchError || !courseSearchResult?.courses.length" class="empty-status">
                  {{ courseSearchLoading ? '正在查询评课' : courseSearchError ?? '无匹配课程' }}
                </p>
                <div v-for="item in courseSearchResult?.courses" :key="item.id" data-testid="yourtj-course-result-card" class="py-1.5">
                  <div class="flex items-center gap-2">
                    <strong class="truncate text-[13px]">{{ item.title }}</strong>
                    <span class="truncate text-xs text-muted">{{ item.teacher }}</span>
                    <span class="ml-auto shrink-0 text-xs text-[var(--hud-amber-text)]">{{ formatCourseRating(item) }}</span>
                    <span v-if="item.reviewCount !== null" class="shrink-0 text-xs text-muted">{{ item.reviewCount }} 评</span>
                    <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer" class="mini-action" title="打开评课"
                      @click="handleExternalLinkClick($event, item.url)"><MagpieIcon name="open" :size="13" /></a>
                  </div>
                  <p v-if="item.summary" class="line-clamp-2 text-xs text-muted">{{ item.summary }}</p>
                </div>
              </div>
              <a v-for="hot in board.yourtjHot.items" :key="hot.id"
                data-testid="yourtj-hot-item" :href="hot.url" target="_blank" rel="noopener noreferrer"
                class="hot-row hud-spring-card" :title="hot.title" @click="handleExternalLinkClick($event, hot.url)">
                <span class="min-w-0 flex-1 line-clamp-2 text-[13px]">{{ hot.title }}</span>
                <span class="hot-category truncate text-[11px] text-muted">{{ hot.category }}</span>
                <span class="hud-tabular shrink-0 text-[11px] text-muted">{{ hot.replyCount }} 评</span>
              </a>
              <p v-if="!board.yourtjHot.items.length && !showReviews" class="empty-status">
                {{ sourceBusy('yourtj') || initialLoad ? "正在同步热门话题" : board.yourtjHot.status === 'ok' ? "暂无热门话题" : "暂时无法获取热门话题" }}
              </p>
            </div>
          </section>
        </div>
        <section class="balances hud-tabular">
          <div data-testid="hero-card-balance" class="hud-spring-card balance-band">
            <a :href="board.cardBalance.officialUrl" target="_blank" rel="noopener noreferrer" class="quiet-action inline-flex items-center gap-1"
              @click="handleExternalLinkClick($event, board.cardBalance.officialUrl)">一卡通<MagpieIcon name="open" :size="11" /></a>
            <strong data-testid="hero-card-balance-value">{{ cardText }}</strong>
            <span data-testid="hero-card-status" class="text-xs text-muted">{{ cardStatus }}</span>
            <button type="button" class="mini-action" data-testid="hero-card-sync-btn" aria-label="同步一卡通余额" title="同步一卡通余额"
              :disabled="sourceBusy('card')" @click="refresh('card')"><MagpieIcon name="sync" :size="13" :class="{ 'animate-spin': sourceBusy('card') }" /></button>
          </div>
          <div data-testid="hero-card-dorm" class="hud-spring-card balance-band">
            <span class="text-muted">宿舍水电</span>
            <template v-if="isDormConfigured">
              <strong data-testid="hero-dorm-balances" :title="board.dormBalance.notice ?? undefined">
                {{ formatElectricityText(board.dormBalance.electricityText) }} · {{ formatWaterText(board.dormBalance.waterText) }}
              </strong>
              <button type="button" data-testid="hero-dorm-edit-btn" class="quiet-action inline-flex shrink items-center gap-1 text-xs" aria-label="修改寝室"
                @click="router.push('/settings')">
                <span data-testid="hero-dorm-room-label" class="room-label truncate">{{ board.dormBalance.roomLabel }}</span>
                <MagpieIcon name="sliders" :size="13" />
              </button>
              <button type="button" class="mini-action" aria-label="同步宿舍水电" :title="['同步宿舍水电', sourceTime('dorm')].filter(Boolean).join(' · ')"
                :disabled="sourceBusy('dorm')" @click="refresh('dorm')"><MagpieIcon name="sync" :size="13" :class="{ 'animate-spin': sourceBusy('dorm') }" /></button>
            </template>
            <button v-else type="button" data-testid="hero-dorm-bind-btn" class="text-accent-soft-foreground hover:underline"
              @click="router.push('/settings')">绑定寝室</button>
          </div>
        </section>
        <div class="study-space">
          <StudySpaceCards
            :is-demo="isDemoActive"
            :is-authenticated="effectiveAuthenticated"
            :preferred-campus="preferredStudyCampus"
            @ask-assistant="askInAssistant"
          />
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.dashboard {
  container: dashboard / inline-size;
  padding: 10px 20px 14px;
}

.board {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 1.62fr) minmax(300px, 1fr);
  grid-template-rows: auto var(--summary-height, 92px) minmax(355px, 1fr) auto auto;
  grid-template-areas:
    "message message"
    "focus deadline"
    "calendar aside"
    "balances balances"
    "space space";
  margin-inline: auto;
  max-width: 1450px;
  height: 100%;
}

.board:not(:has(.board-message)) {
  grid-template-rows: var(--summary-height, 92px) minmax(355px, 1fr) auto auto;
  grid-template-areas: "focus deadline" "calendar aside" "balances balances" "space space";
}

.board-message { grid-area: message; }
.focus-course { grid-area: focus; }
.focus-deadline { grid-area: deadline; }
.week-sheet { grid-area: calendar; }
.right-stack { grid-area: aside; }
.balances { grid-area: balances; }
.study-space { grid-area: space; }
.board > *, .right-stack > * { min-width: 0; min-height: 0; }
.board .hud-spring-card { transform: none; }

.focus-area {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  overflow: hidden;
  gap: 7px;
  padding: 12px 18px;
  border-radius: 16px;
}
.focus-name { font-size: 21px; font-weight: 650; line-height: 1.25; }
.focus-deadline button:hover { cursor: pointer; }
.panel {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border-radius: 16px;
  padding: 0 14px 12px;
}
.section-head {
  min-height: 48px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.section-head h2 { font-size: 14px; font-weight: 600; }
.source-time { font-size: 11px; color: var(--muted); }
.section-head .hud-seg-pill { font-size: 11.5px; padding-inline: 9px; }
.week-matrix {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.calendar-header, .calendar-grid {
  display: grid;
  grid-template-columns: 51px repeat(var(--days), minmax(0, 1fr));
  gap: 4px 6px;
}
.calendar-header {
  text-align: center;
  align-items: center;
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--muted);
}
.calendar-header [data-today=true] { color: var(--accent-soft-foreground); font-weight: 650; }
.calendar-grid { position: relative; flex: 1; }
.section-time {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2px;
  font-size: 11px;
  color: var(--muted);
}
.section-time span { flex: 1; color: var(--hud-ink-2); text-align: center; }
.section-time time { font-size: 10px; }
.course-cell {
  container: course / size;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  justify-content: center;
  gap: 2px;
  flex: 1;
  min-width: 0;
  text-align: left;
  border-radius: 10px;
  cursor: pointer;
}
.course-cell[aria-pressed=true] { background: var(--accent); color: var(--accent-foreground); }
.course-cell > span {
  min-width: 0;
  margin-inline: 7px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.short-name { display: none; }
.course-title { font-size: 12.5px; line-height: 1.27; font-weight: 600; }
.course-room { font-size: 11.5px; opacity: .8; }
.course-extra { display: flex; justify-content: space-between; gap: 4px; font-size: 10.5px; opacity: .7; }
@container course (height >= 68px) or ((width < 68px) and (height >= 46px)) {
  .course-cell .course-title { text-wrap: balance; white-space: normal; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
}
@container course (height < 60px) { .course-extra { display: none; } }
@container course (height < 39px) { .course-room { display: none; } }
@container course (width < 80px) {
  .short-name { display: inline; }
  .full-name { display: none; }
}
@container course (width < 85px) {
  .course-cell > span { margin-inline: 4px; }
  .course-title { font-size: 11.5px; }
  .course-room { font-size: 10.5px; line-height: 1.24; }
  .course-extra > :last-child { display: none; }
}
@container course (width < 60px) {
  .course-cell > span { margin-inline: 2px; text-align: center; }
  .course-title { font-size: 11px; }
  .course-room { font-size: 10px; }
  .course-extra { justify-content: center; }
}
.right-stack {
  display: grid;
  grid-template-rows: minmax(0, 1.2fr) minmax(0, 1fr);
  gap: 12px;
}
.canvas-content { display: flex; flex-direction: column; flex: 1; min-height: 0; }
.rows, .detail-pane { min-height: 0; overflow-y: auto; }
.detail-pane { padding-block: 6px; }
@media (prefers-reduced-motion: no-preference) {
  .detail-pane { animation: open-detail 170ms var(--hud-ease-out); }
}
@keyframes open-detail {
  from { transform: translateX(-6px); opacity: .3; }
}
.assignment-row, .hot-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px;
  border-radius: 10px;
}
.hot-row { padding-block: 8px; }
.rows { margin-inline: -6px; }
.assignment-row:hover, .hot-row:hover { background: var(--surface-secondary); }
.assignment-row button { cursor: pointer; }
.hot-category { max-width: 25%; }
.review-search {
  display: flex;
  align-items: center;
  min-width: 0;
  max-width: 155px;
  background: var(--surface-secondary);
  border-radius: 12px;
}
.review-search input {
  min-width: 0;
  width: 100%;
  padding: 5px 0 5px 10px;
  font-size: 12px;
}
.review-results { padding: 2px 8px; }
.balances, .balance-band {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.balances {
  justify-content: space-between;
  gap: 4px 12px;
  padding-inline: 10px;
  font-size: 12.5px;
}
.balances strong { font-variant-numeric: tabular-nums; font-size: 14px; font-weight: 550; }
.quiet-action, .mini-action {
  color: var(--muted);
  cursor: pointer;
  transition: color 150ms, background-color 150ms;
}
.quiet-action:hover, .mini-action:hover { color: var(--foreground); }
.mini-action {
  display: inline-grid;
  place-items: center;
  flex-shrink: 0;
  width: 26px;
  height: 26px;
  border-radius: 50%;
}
.mini-action:hover, .small-pill:hover { background: var(--default); }
.small-pill { background: var(--surface-secondary); border-radius: 16px; padding: 6px 12px; font-size: 12px; cursor: pointer; }
.empty-calendar {
  position: absolute;
  top: 46%;
  left: 50%;
  transform: translateX(-50%);
  padding: 7px 12px;
  background: var(--surface);
  border-radius: 12px;
}
.empty-calendar, .empty-status { font-size: 12px; text-align: center; color: var(--muted); }
.empty-status { margin-block: auto; padding-block: 10px; }

@container dashboard (width < 1000px) {
  .board { grid-template-columns: minmax(0, 1.52fr) minmax(290px, 1fr); gap: 9px; }
  .focus-area { padding-inline: 13px; }
  .focus-name { font-size: 18px; }
  .deadline-name { font-size: 14px; }
  .panel { padding-inline: 11px; }
  .assignment-list .source-time, .hot-category, .room-label { display: none; }
  .section-head { gap: 5px; }
  .section-head .hud-seg-pill { padding-inline: 6px; }
  .calendar-grid, .calendar-header { grid-template-columns: 31px repeat(var(--days), minmax(0, 1fr)); column-gap: 4px; }
  .section-time { flex-direction: column; gap: 0; justify-content: center; line-height: 1.12; }
  .section-time span { flex: none; }
  .section-time time { font-size: 9px; }
}
@container dashboard (width < 630px) {
  .board, .board:not(:has(.board-message)) {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: "message" "focus" "deadline" "aside" "calendar" "balances" "space";
    grid-template-rows: auto 84px 82px auto 438px auto auto;
    height: auto;
  }
  .right-stack { grid-template-rows: auto auto; }
  .rows { max-height: 245px; }
  .detail-pane { max-height: 50vh; }
}
@media (height < 760px) {
  .dashboard { padding: 6px 14px 9px; }
  .board { gap: 8px; --summary-height: 78px; }
  .focus-area { padding-block: 7px; gap: 3px; }
  .section-head { min-height: 39px; }
  .right-stack { gap: 8px; }
  .calendar-grid { row-gap: 3px; }
  .assignment-row { padding-block: 3px; line-height: 1.28; }
  .assignment-row button > span { line-height: 1.32; }
  .hot-row { padding-block: 4px; line-height: 1.3; }
}
</style>
