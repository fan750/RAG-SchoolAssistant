<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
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
import HudMicroBars from "../components/ui/HudMicroBars.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import ScheduleInbox from "../components/workbench/ScheduleInbox.vue";
import { shareSearchBoard } from "../composables/useBoardSearch";
import StudySpaceCards from "../components/workbench/StudySpaceCards.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { postNativeHudMessage } from "../composables/useHudTheme";
import { focusFirstInteractive, restoreFocusSafely, vSlidingPill } from "../composables/useSlidingIndicator";
import { useStudentBoardRefresh } from "../composables/useStudentBoardRefresh";
import { summarizeDeadlines, summarizeWeek } from "../utils/studyWeek";
import { courseNameKey } from "../utils/tomorrowPack";
import { TONGJI_SECTIONS, type TimetableSectionSlot } from "../utils/timetable";

type CanvasFilterMode = "upcoming" | "overdue" | "submitted" | "unknown";
const CANVAS_FILTER_PILLS: readonly { id: CanvasFilterMode; label: string }[] = [
  { id: "upcoming", label: "待交" },
  { id: "overdue", label: "逾期" },
  { id: "submitted", label: "已交" },
  { id: "unknown", label: "待确认" },
];

function buildClientDemoStudentBoard(
  week: TimetableWeekMode,
  prefs: StudentPrefsState,
): StudentBoardData {
  const customRoom =
    prefs.dormBuilding.length > 0 || prefs.dormRoom.length > 0
      ? [prefs.dormCampus, prefs.dormBuilding, prefs.dormRoom].filter((s) => s.length > 0).join(" ")
      : "嘉定 友园8号楼 422";
  const isThisWeek = week === "this";
  const sectionTime = (from: number, to: number) =>
    `${TONGJI_SECTIONS[from - 1]!.startTime} - ${TONGJI_SECTIONS[to - 1]!.endTime}`;
  const demoCourses: readonly [string, string, string, string, number, number, number, boolean, boolean][] = [
    ["操作系统原理", "张伟", "博楼 B204", "嘉定", 1, 1, 2, false, !isThisWeek],
    ["软件工程导论", "刘琴", "安楼 A305", "嘉定", 2, 5, 6, false, false],
    ["数据结构与算法", "王磊", "济事楼 430", "嘉定", 3, 3, 4, isThisWeek, false],
    ["计算机网络", "陈明", "通达馆 103", "嘉定", 3, 7, 8, false, isThisWeek],
    ["人工智能与大模型实践", "周航", "南楼 211", "四平", 4, 9, 11, false, false],
    ["概率论与数理统计", "林芳", "广楼 G108", "嘉定", 5, 1, 2, false, false],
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
    currentOrNextClass: { state: "in_progress", courseName: "数据结构与算法", statusLabel: "正在上课", timeRange: sectionTime(3, 4), room: "济事楼 430", sectionLabel: "3-4节", campus: "嘉定", progressPercent: 62 },
    weekTimetable: {
      semesterLabel: "2025-2026学年第二学期",
      weekNumber: isThisWeek ? 8 : 9,
      weekMode: week,
      todayWeekday: 3,
      courses: demoCourses.map(([courseName, teacher, room, campus, weekday, startSection, endSection, isCurrent, isNext], idx) => ({
        id: `demo-${week}-${idx + 1}`, courseName, shortName: courseName, teacher, room, campus, weekday, startSection, endSection, isCurrent, isNext,
        timeRange: sectionTime(startSection, endSection),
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
const studentPrefs = useStudentPrefs();
const lifecycleController = new AbortController();

const board = ref<StudentBoardData>(createFallbackStudentBoard());
const initialLoad = ref(true);
const boardError = ref<string | null>(null);
const weekMode = ref<TimetableWeekMode>("this");
const canvasFilter = ref<CanvasFilterMode>("upcoming");
const canvasTransition = ref("hud-tab-fwd");
const selectedCourseId = ref<string | null>(null);
const selectedAssignmentId = ref<string | null>(null);
const assignmentPane = ref<HTMLElement | null>(null);
let courseTrigger: HTMLElement | null = null;
let assignmentTrigger: HTMLElement | null = null;
const currentRefresh = ref<StudentBoardRefresh>();
const { refresh, invalidate, now } = useStudentBoardRefresh({ board, load: loadStudentBoard });

shareSearchBoard(board, initialLoad, boardError, buildClientDemoStudentBoard);
const dropped = ref<{ id: string; files: File[] }>();
watch(selectedAssignmentId, id => {
  if (id !== dropped.value?.id) dropped.value = undefined;
});
watch([auth.authVersion, () => studentPrefs.prefs.value.demoMode], () => {
  dropped.value = undefined;
  closeDetail();
});

const activeWeek = computed(() => board.value.weekTimetable);
const viewingThisWeek = computed(() => activeWeek.value.weekMode === "this");
const selectedCourse = computed(() => activeWeek.value.weekMode === weekMode.value
  ? activeWeek.value.courses.find((c) => c.id === selectedCourseId.value)
  : undefined);
const selectedAssignment = computed(() => board.value.canvasTodos.items.find((a) => a.id === selectedAssignmentId.value));
const banner = computed(() => board.value.currentOrNextClass);
const realTimeClass = computed(() => banner.value.state === "in_progress" || banner.value.state === "upcoming");
const effectiveAuthenticated = computed(() => auth.isAuthenticated.value || board.value.authState.authenticated);
const isDemoActive = computed(() => studentPrefs.prefs.value.demoMode || board.value.isDemoData);
const showUnauthActionStrip = computed(() => !initialLoad.value && !effectiveAuthenticated.value && !isDemoActive.value);
const isDormConfigured = computed(() => board.value.dormBalance.status !== "unconfigured" || !!studentPrefs.prefs.value.dormRoom);
const weekly = computed(() => summarizeWeek(board.value));
const dayLabels = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const calendarDays = computed(() => {
  const { days } = weekly.value;
  const today = viewingThisWeek.value ? activeWeek.value.todayWeekday : null;
  return days.map(day => ({
    ...day,
    today: day.weekday === today,
    shortDate: day.date.slice(5).split("-").map(Number).join("/"),
  }));
});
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
const deadlineDays = computed(() => summarizeDeadlines(canvas.value, now.value).days);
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
    auth.setTimetableWeek(res.value.weekTimetable);
  } else if (prefs.demoMode) {
    board.value = buildClientDemoStudentBoard(week, prefs);
  } else {
    boardError.value = "连接失败，暂时无法更新";
    weekMode.value = activeWeek.value.weekMode;
  }
}

function selectCourseSlot(course: StudentCourseSlot, event: MouseEvent): void {
  courseTrigger = event.currentTarget as HTMLElement;
  selectedAssignmentId.value = null;
  selectedCourseId.value = selectedCourseId.value === course.id ? null : course.id;
}

function selectAssignment(todo: StudentCanvasTodoItem, event: MouseEvent, fromCourse = false): void {
  assignmentTrigger = event.currentTarget as HTMLElement;
  if (!fromCourse) selectedCourseId.value = null;
  selectedAssignmentId.value = todo.id;
  if (event.detail === 0) void nextTick(() => focusFirstInteractive(assignmentPane.value));
}

function dropAssignment(todo: StudentCanvasTodoItem, event: DragEvent) {
  if (isDemoActive.value || !event.dataTransfer?.files.length) return;
  dropped.value = { id: todo.id, files: Array.from(event.dataTransfer.files) };
  selectAssignment(todo, event);
}

function dropSchedule(event: DragEvent) {
  const data = event.dataTransfer;
  const input = data?.files[0] ?? data?.getData("text/plain");
  if (input && (typeof input === "string" || input.type === "text/plain" || input.type.startsWith("image/"))) {
    window.dispatchEvent(new CustomEvent("hud-schedule-drop", { detail: input }));
  }
}

function backFromDetail(): void {
  if (!selectedAssignment.value && !selectedCourse.value) return;
  const trigger = selectedAssignment.value ? assignmentTrigger : courseTrigger;
  if (selectedAssignment.value) selectedAssignmentId.value = null;
  else selectedCourseId.value = null;
  void nextTick(() => restoreFocusSafely(trigger));
}

function retirePane(el: Element): void {
  el.setAttribute("inert", "");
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

watch(() => route.query, ({ week, course, assignment, canvas, q }) => {
  if (route.path !== "/workbench") return;
  if (typeof q === "string" && q.trim()) {
    void router.replace({ path: "/chat", query: { q: q.trim() } });
    return;
  }
  const courseId = typeof course === "string" ? course : null;
  if (courseId || week === "next" || week === "this") {
    courseTrigger = null;
    switchWeekMode(week === "next" ? "next" : "this");
    selectedCourseId.value = courseId;
    selectedAssignmentId.value = null;
  } else if (typeof assignment === "string") {
    assignmentTrigger = null;
    selectedAssignmentId.value = assignment;
    selectedCourseId.value = null;
  } else if (canvas === "pending" || canvas === "overdue" || canvas === "unknown") {
    closeDetail();
    canvasFilter.value = canvas === "pending" ? "upcoming" : canvas;
  } else {
    return;
  }
  // Consume the handoff so the same notification can reopen a dismissed detail.
  void router.replace({ path: "/workbench" });
}, { immediate: true });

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

watch(canvasFilter, (current, previous) => {
  const order = CANVAS_FILTER_PILLS.map(({ id }) => id);
  canvasTransition.value = order.indexOf(current) > order.indexOf(previous) ? "hud-tab-fwd" : "hud-tab-back";
});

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
  const placed: PlacedWorkbenchCourse[] = [];
  for (const day of calendarDays.value) {
    let cluster: StudentCourseSlot[] = [];
    let clusterMaxEnd = 0;

    const flushCluster = (): void => {
      if (cluster.length === 0) return;
      const count = cluster.length;
      cluster.forEach((course, idx) => {
        placed.push({
          course,
          weekdayColumn: day.weekday + 1,
          startRow: course.startSection,
          endRowExclusive: course.endSection + 1,
          overlapIndex: idx,
          overlapCount: count,
        });
      });
      cluster = [];
      clusterMaxEnd = 0;
    };

    for (const course of day.courses) {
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
  return "周" + "一二三四五六日"[weekday - 1];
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
const forumRows = ref<HTMLElement | null>(null);
let hotScrollTop = 0;
let courseSearchController: AbortController | null = null;

async function runYourtjCourseSearch(preset?: string): Promise<void> {
  if (preset !== undefined) courseSearchQuery.value = preset;
  const keyword = courseSearchQuery.value.trim();
  if (!keyword) return;

  const key = keyword.toLowerCase();
  const cached = courseSwrCache.get(key);
  if (forumRows.value) {
    if (!showReviews.value) hotScrollTop = forumRows.value.scrollTop;
    forumRows.value.scrollTop = 0;
  }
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

function closeReviews(): void {
  if (!showReviews.value) return;
  showReviews.value = false;
  if (forumRows.value) forumRows.value.scrollTop = hotScrollTop;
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
      class="dashboard desk-view hud-bare-scroll min-w-0 flex-1 overflow-y-auto"
      @keydown.esc="backFromDetail" @dragover.prevent @drop.prevent="dropSchedule"
    >
      <div class="board">
        <div
          v-if="showUnauthActionStrip || isDemoActive || boardError"
          :data-testid="isDemoActive ? 'demo-active-strip' : 'unauth-action-strip'"
          class="board-message flex items-center justify-between gap-3 text-xs"
        >
          <span :role="boardError ? 'alert' : 'status'" :class="boardError ? 'font-medium' : 'text-muted'">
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

        <div class="overview-strip">
          <section data-testid="hero-card-class" :data-class-state="banner.state" class="metric hud-spring-card desk-panel now bg-surface">
            <div class="metric-label">
              <span class="desk-dot" :class="{ 'status-active': realTimeClass }" />
              <span data-testid="hero-class-status" class="truncate">
                {{ initialLoad ? "课表" : banner.state === "auth_required" ? "今日课程" : banner.statusLabel }}
              </span>
              <span v-if="realTimeClass" class="ml-auto shrink-0">{{ banner.timeRange }}</span>
            </div>
            <h2 data-testid="hero-class-name" class="metric-value truncate" :title="banner.courseName">
              {{ initialLoad ? "正在获取课表" : banner.state === "auth_required" ? "登录后查看课程" : banner.courseName }}
            </h2>
            <div class="metric-meta">
              <template v-if="realTimeClass">
                <span v-if="banner.campus" data-testid="hero-class-campus" class="truncate">{{ banner.campus }}</span>
                <strong data-testid="hero-class-room" class="truncate" :title="banner.room">{{ banner.room }}</strong>
              </template>
              <span v-else-if="banner.state === 'done_today' && banner.room" class="truncate">{{ banner.timeRange }} · {{ banner.room }}</span>
              <span v-else-if="weekly.sectionCount" class="truncate">{{ viewingThisWeek ? "本周" : "下周" }} {{ weekly.sectionCount }} 节课</span>
              <span v-if="banner.state === 'in_progress'" class="lesson-meter">
                <span data-testid="hero-class-progress" :style="{ width: banner.progressPercent + '%' }" />
              </span>
              <span v-else-if="weekly.sectionCount" class="mini-chart">
                <HudMicroBars :values="weekly.days.map(d => d.sections)" :labels="dayLabels" :active="activeWeek.todayWeekday - 1" />
              </span>
            </div>
          </section>
          <section data-testid="hero-card-canvas" class="metric hud-spring-card deadline desk-panel">
            <div class="metric-label">
              <a data-testid="hero-canvas-link" :href="canvas.officialUrl" target="_blank" rel="noopener noreferrer"
                class="inline-flex items-center gap-1" @click="handleExternalLinkClick($event, canvas.officialUrl)">
                Canvas <MagpieIcon name="open" :size="10" />
              </a>
              <span v-if="pendingKnown" data-testid="hero-canvas-count" class="ml-auto">{{ canvas.totalPending }} 项待办</span>
              <button v-if="canvas.overdueCount > 0" data-testid="hero-canvas-overdue" type="button" class="late"
                @click="closeDetail(); canvasFilter = 'overdue'">含 {{ canvas.overdueCount }} 项逾期</button>
            </div>
            <button v-if="nearestAssignment" class="open-task" type="button" data-testid="hero-next-assignment"
              :title="nearestAssignment.title" @click="selectAssignment(nearestAssignment, $event)">
              <span class="metric-value truncate">{{ nearestAssignment.dueLabel }}</span>
              <span class="metric-meta truncate">{{ nearestAssignment.title }}</span>
              <span class="mini-chart" v-if="deadlineDays.some(d => d.items.length)">
                <HudMicroBars tone="amber" :values="deadlineDays.map(d => d.items.length)" :labels="deadlineDays.map(d => d.date.slice(5))" :active="0" />
              </span>
            </button>
            <span v-else class="metric-value metric-empty">{{ canvasReady && canvas.overdueCount ? "有逾期作业待处理" : canvasSummary }}</span>
          </section>
          <div data-testid="hero-card-balance" class="metric hud-spring-card desk-panel campus-card">
            <div class="metric-label">
              <a :href="board.cardBalance.officialUrl" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1"
                @click="handleExternalLinkClick($event, board.cardBalance.officialUrl)">一卡通 <MagpieIcon name="open" :size="10" /></a>
              <button type="button" class="mini-action ml-auto" data-testid="hero-card-sync-btn" aria-label="同步一卡通余额"
                title="同步一卡通余额" :disabled="sourceBusy('card')" @click="refresh('card')">
                <MagpieIcon name="sync" :size="12" :class="{ 'animate-spin': sourceBusy('card') }" />
              </button>
            </div>
            <strong data-testid="hero-card-balance-value" class="metric-value truncate">{{ cardText }}</strong>
            <span class="metric-meta"><span v-if="board.cardBalance.status === 'ok'" class="desk-dot status-active" />
              <span data-testid="hero-card-status" class="truncate">{{ cardStatus }}</span>
            </span>
          </div>
          <div data-testid="hero-card-dorm" class="metric hud-spring-card desk-panel dorm">
            <div class="metric-label">
              <span>宿舍水电</span>
              <button v-if="isDormConfigured" type="button" class="mini-action ml-auto" aria-label="同步宿舍水电"
                :title="['同步宿舍水电', sourceTime('dorm')].filter(Boolean).join(' · ')" :disabled="sourceBusy('dorm')" @click="refresh('dorm')">
                <MagpieIcon name="sync" :size="12" :class="{ 'animate-spin': sourceBusy('dorm') }" />
              </button>
            </div>
            <template v-if="isDormConfigured">
              <strong data-testid="hero-dorm-balances" class="metric-value utilities" :title="board.dormBalance.notice ?? undefined">
                <span><MagpieIcon name="bolt" :size="13" />{{ formatElectricityText(board.dormBalance.electricityText) }}</span>
                <span>{{ formatWaterText(board.dormBalance.waterText) }}</span>
              </strong>
              <button type="button" data-testid="hero-dorm-edit-btn" class="metric-meta" aria-label="修改寝室" @click="router.push('/settings')">
                <span data-testid="hero-dorm-room-label" class="truncate">{{ board.dormBalance.roomLabel }}</span>
                <MagpieIcon name="sliders" :size="12" />
              </button>
            </template>
            <button v-else type="button" data-testid="hero-dorm-bind-btn" class="metric-value metric-empty" @click="router.push('/settings')">
              绑定寝室 <MagpieIcon name="chev-right" :size="12" />
            </button>
          </div>
        </div>

        <section data-testid="weekly-timetable-section" aria-label="周课表" class="week-sheet panel desk-panel">
          <div class="section-head">
            <h2>课表</h2>
            <span v-if="!initialLoad" data-testid="timetable-semester-label" class="hud-tabular text-xs text-muted">
              {{ activeWeek.weekNumber === null ? (viewingThisWeek ? "本周" : "下周") : `第 ${activeWeek.weekNumber} 周` }}
            </span>
            <span v-if="activeWeek.courses.length" class="source-time truncate">{{ sourceTime('jw') }}</span>
            <div class="ml-auto flex items-center gap-1">
              <ScheduleInbox :board="board" :now="now" />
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

          <div class="week-matrix" :aria-busy="activeWeek.weekMode !== weekMode" :style="{ '--days': calendarDays.length }">
            <div class="calendar-header hud-tabular">
              <div class="text-muted">节次</div>
              <div
                v-for="day in calendarDays" :key="day.weekday"
                :data-testid="`timetable-day-header-${day.weekday}`"
                class="day-heading"
                :data-today="day.today"
                :aria-current="day.today ? 'date' : undefined"
              >
                <span>{{ formatWeekdayLabel(day.weekday) }}</span>
                <time :datetime="day.date">{{ day.shortDate }}</time>
              </div>
            </div>
            <div
              data-testid="timetable-section-grid" class="calendar-grid"
              :style="{ gridTemplateRows: `repeat(${visibleTimetableSections.length}, minmax(19px, 1fr))` }"
            >
              <div
                v-for="day in calendarDays" :key="`day-${day.weekday}`" aria-hidden="true"
                class="calendar-day"
                :data-today="day.today"
                :style="{ gridColumn: day.weekday + 1, gridRow: '1 / -1' }"
              />
              <div
                v-for="slot in visibleTimetableSections" :key="slot.section"
                :data-testid="`timetable-section-row-${slot.section}`"
                class="section-time hud-tabular"
                :data-group-start="slot.section === 5 || slot.section === 9"
                :style="{ gridRow: slot.section }"
              >
                <div><span>{{ slot.section }}</span><time>{{ slot.startTime }}</time></div>
              </div>
              <Transition :name="viewingThisWeek ? 'hud-tab-back' : 'hud-tab-fwd'" @before-leave="retirePane">
                <div :key="activeWeek.weekMode" class="course-layer">
                  <div
                    v-for="placed in placedWorkbenchCourses"
                    :key="placed.course.id" class="course-slot"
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
                      :aria-pressed="selectedCourse?.id === placed.course.id"
                      :aria-label="[placed.course.courseName, placed.course.teacher, placed.course.campus, placed.course.room,
                        formatWeekdayLabel(placed.course.weekday), formatSectionRange(placed.course), placed.course.timeRange].filter(Boolean).join(' · ')"
                      class="course-cell hud-spring-card"
                      @click="selectCourseSlot(placed.course, $event)"
                    >
                      <span class="course-title">{{ placed.course.courseName }}</span>
                      <span v-if="placed.course.room" class="course-room">{{ placed.course.room }}</span>
                      <span class="course-extra">
                        <span>{{ formatSectionRange(placed.course) }}</span>
                        <span>{{ placed.course.campus.replace(/校区$/, "") }}</span>
                      </span>
                    </button>
                    <div class="course-preview" aria-hidden="true"
                      :class="{ 'align-end': placed.course.weekday > calendarDays.length / 2, above: placed.startRow > 5 }">
                      <strong>{{ placed.course.courseName }}</strong>
                      <span v-if="placed.course.teacher">{{ placed.course.teacher }}</span>
                      <div class="hud-tabular">
                        {{ formatWeekdayLabel(placed.course.weekday) }} {{ formatSectionRange(placed.course) }}
                        {{ placed.course.timeRange }}
                      </div>
                      <div>{{ [placed.course.campus, placed.course.room].filter(Boolean).join(" · ") }}</div>
                      <span v-if="viewingThisWeek && (placed.course.isCurrent || placed.course.isNext)" class="preview-status">
                        {{ placed.course.isCurrent ? "正在上课" : "下一节" }}
                      </span>
                    </div>
                  </div>
                  <p v-if="!activeWeek.courses.length" data-testid="timetable-empty-hint" class="empty-calendar" role="status">
                    {{ calendarEmpty }}
                  </p>
                </div>
              </Transition>
            </div>
          </div>
        </section>

        <div class="right-stack" :class="{ compact: filteredTodos.length < 4 && !selectedAssignment && !selectedCourse }">
          <section data-testid="canvas-todos-section" class="panel desk-panel assignment-list" aria-label="Canvas 作业">
            <Transition name="detail" @before-leave="retirePane">
              <div v-if="selectedCourse" :key="selectedCourse.id" :inert="!!selectedAssignment" data-testid="timetable-course-popover" class="detail-pane">
                <div class="section-head">
                  <h2 :title="selectedCourse.courseName">{{ selectedCourse.courseName }}</h2>
                  <button class="mini-action ml-auto" aria-label="关闭课程详情" @click="backFromDetail"><MagpieIcon name="close" :size="14" /></button>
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
                    :title="todo.title" @click="selectAssignment(todo, $event, true)"
                  >
                    <span class="flex-1 truncate">{{ todo.title }}</span>
                    <span :class="['shrink-0 text-xs', todo.urgency === 'critical' ? 'text-danger-soft-foreground' : 'text-muted']">{{ todo.dueLabel }}</span>
                    <MagpieIcon name="chev-right" :size="12" />
                  </button>
                </div>
                <button type="button" data-testid="course-search-yourtj-btn" class="small-pill mt-3 block" @click="runYourtjCourseSearch(selectedCourse.courseName)">查评课</button>
              </div>
            </Transition>
            <Transition name="detail" @before-leave="retirePane">
              <div v-if="selectedAssignment" :key="selectedAssignment.id" ref="assignmentPane" class="detail-pane" data-testid="assignment-detail">
                <button v-if="selectedCourse" type="button" class="quiet-action mb-2 inline-flex items-center gap-1 text-xs"
                  data-testid="back-to-course" @click="backFromDetail">
                  <MagpieIcon name="chev-left" :size="12" />返回课程
                </button>
                <ContextInsight :todo="selectedAssignment" expanded :allow-delivery="!isDemoActive"
                  :initial-files="dropped?.id === selectedAssignment.id ? dropped.files : []" @close="backFromDetail" @submitted="refresh('canvas')" />
              </div>
            </Transition>
            <div :inert="!!(selectedCourse || selectedAssignment)" class="canvas-content">
              <div class="section-head">
                <h2 class="shrink-0"><MagpieIcon name="doc" :size="14" class="assignment-icon" />Canvas 作业</h2>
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
              <Transition :name="canvasTransition" @before-leave="retirePane">
                <TransitionGroup :key="canvasFilter" name="hud-list" tag="div" class="rows hud-bare-scroll" @before-leave="retirePane">
                  <p v-if="!filteredTodos.length" key="empty" data-testid="canvas-todos-empty" class="empty-status" role="status">{{ canvasEmpty }}</p>
                  <div v-for="todo in filteredTodos" :key="todo.id" class="assignment-row hud-spring-card" data-testid="canvas-todo-item"
                    @dragover.prevent @drop.stop.prevent="dropAssignment(todo, $event)">
                    <button type="button" class="h-full min-w-0 flex-1 text-left" :title="todo.title"
                      :aria-label="`查看作业要求 · ${todo.title} · ${todo.courseName} · ${todo.dueLabel}`"
                      @click="selectAssignment(todo, $event)">
                      <span class="desk-dot" :data-urgency="todo.submissionKnown === false || todo.submitted ? 'low' : todo.urgency" />
                      <span class="task-body">
                        <span class="task-name truncate">{{ todo.title }}</span>
                        <span class="task-course truncate">{{ courseNameKey(todo.courseName) }}</span>
                      </span>
                      <time data-testid="canvas-todo-due" class="due"
                        :class="{ dueSoon: !todo.submitted && todo.submissionKnown !== false && todo.urgency === 'critical' }">
                        {{ todo.dueLabel }}
                      </time>
                    </button>
                    <a :href="todo.url" target="_blank" rel="noopener noreferrer" title="在 Canvas 打开" :aria-label="`在 Canvas 打开 ${todo.title}`"
                      class="mini-action" @click="handleExternalLinkClick($event, todo.url)"><MagpieIcon name="open" :size="13" /></a>
                  </div>
                </TransitionGroup>
              </Transition>
            </div>
          </section>

          <section data-testid="yourtj-section" class="panel desk-panel yourtj" aria-label="YourTJ 热门与评课" @keydown.esc.stop="closeReviews">
            <div class="section-head">
              <a data-testid="yourtj-official-link" :href="board.yourtjHot.officialUrl" target="_blank" rel="noopener noreferrer"
                class="inline-flex shrink-0 items-center gap-1.5 hover:text-accent-soft-foreground"
                @click="handleExternalLinkClick($event, board.yourtjHot.officialUrl)">
                <h2><MagpieIcon name="sessions" :size="14" class="community-icon" />YourTJ 热门</h2><MagpieIcon name="open" :size="11" class="text-muted" />
              </a>
              <form class="review-search ml-auto" @submit.prevent="runYourtjCourseSearch()">
                <input v-model="courseSearchQuery" type="search" data-testid="yourtj-course-search-input"
                  placeholder="搜评课" aria-label="搜课程口碑" />
                <button data-testid="yourtj-course-search-btn" type="button" aria-label="搜索评课" :disabled="courseSearchLoading"
                  class="mini-action" @click="runYourtjCourseSearch()">
                  <MagpieIcon :name="courseSearchLoading ? 'spin' : 'search'" :size="13" :class="{ 'animate-spin': courseSearchLoading }" />
                </button>
              </form>
              <button v-if="showReviews" type="button" aria-label="关闭评课" class="mini-action" @click="closeReviews">
                <MagpieIcon name="close" :size="14" />
              </button>
              <button v-else type="button" aria-label="刷新 YourTJ" :title="['刷新 YourTJ', sourceTime('yourtj')].filter(Boolean).join(' · ')" class="mini-action" :disabled="sourceBusy('yourtj')" @click="refresh('yourtj')">
                <MagpieIcon name="sync" :size="13" :class="{ 'animate-spin': sourceBusy('yourtj') }" />
              </button>
            </div>
            <div ref="forumRows" class="rows hud-bare-scroll">
              <TransitionGroup name="hud-list" @before-leave="retirePane">
                <div v-if="showReviews" key="reviews" data-testid="yourtj-course-results" class="review-results">
                  <p v-if="courseSearchLoading || courseSearchError || !courseSearchResult?.courses.length" class="empty-status">
                    {{ courseSearchLoading ? '正在查询评课' : courseSearchError ?? '无匹配课程' }}
                  </p>
                  <div v-for="item in courseSearchResult?.courses" :key="item.id" data-testid="yourtj-course-result-card" class="py-1.5">
                    <div class="flex items-center gap-2">
                      <strong class="truncate text-[13px]">{{ item.title }}</strong>
                      <span class="truncate text-xs text-muted">{{ item.teacher }}</span>
                      <span class="ml-auto shrink-0 text-xs font-medium">{{ formatCourseRating(item) }}</span>
                      <span v-if="item.reviewCount !== null" class="shrink-0 text-xs text-muted">{{ item.reviewCount }} 评</span>
                      <a v-if="item.url" :href="item.url" target="_blank" rel="noopener noreferrer" class="mini-action" title="打开评课"
                        @click="handleExternalLinkClick($event, item.url)"><MagpieIcon name="open" :size="13" /></a>
                    </div>
                    <p v-if="item.summary" class="line-clamp-2 text-xs text-muted">{{ item.summary }}</p>
                  </div>
                </div>
                <a v-for="(hot, i) in board.yourtjHot.items" :key="hot.id"
                  data-testid="yourtj-hot-item" :href="hot.url" target="_blank" rel="noopener noreferrer"
                  class="hot-row hud-spring-card" :title="hot.title" @click="handleExternalLinkClick($event, hot.url)">
                  <span class="rank">{{ String(i + 1).padStart(2, "0") }}</span>
                  <span class="hot-title min-w-0 flex-1 line-clamp-2 text-[13px] leading-4">{{ hot.title }}</span>
                  <span class="hot-category truncate text-[11px] text-muted">{{ hot.category }}</span>
                  <span class="hot-count">{{ hot.replyCount }} 评</span>
                </a>
              </TransitionGroup>
              <p v-if="!board.yourtjHot.items.length && !showReviews" class="empty-status">
                {{ sourceBusy('yourtj') || initialLoad ? "正在同步热门话题" : board.yourtjHot.status === 'ok' ? "暂无热门话题" : "暂时无法获取热门话题" }}
              </p>
            </div>
          </section>
        </div>
        <div class="study-space">
          <RouterLink class="quick-link" to="/portal"><MagpieIcon name="doc" :size="14" />教务公告 <MagpieIcon name="chev-right" :size="12" /></RouterLink>
          <RouterLink class="quick-link" to="/portal?tab=curriculum"><MagpieIcon name="clock" :size="14" />考试安排 <MagpieIcon name="chev-right" :size="12" /></RouterLink>
          <StudySpaceCards
            :is-demo="isDemoActive"
            :is-authenticated="effectiveAuthenticated"
            :preferred-campus="preferredStudyCampus"
          />
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.dashboard { container: dashboard / inline-size; padding: 8px 18px 12px; }
.board {
  --summary-height: 94px;
  display: grid;
  gap: 10px;
  grid-template-columns: minmax(0, 1.58fr) minmax(320px, 1fr);
  grid-template-rows: auto var(--summary-height) minmax(345px, 1fr) auto;
  grid-template-areas: "message message" "summary summary" "calendar aside" "space space";
  margin: 0 auto;
  max-width: 1620px;
  height: 100%;
}
.board:not(:has(.board-message)) {
  grid-template-rows: var(--summary-height) minmax(345px, 1fr) auto;
  grid-template-areas: "summary summary" "calendar aside" "space space";
}
.board-message { grid-area: message; }
.week-sheet { grid-area: calendar; }
.right-stack { grid-area: aside; }
.overview-strip {
  display: grid;
  grid-area: summary;
  grid-template-columns: minmax(0, 1.38fr) minmax(0, 1.29fr) minmax(0, .74fr) minmax(0, 1fr);
  gap: inherit;
}
.board > *, .right-stack > *, .metric { min-width: 0; min-height: 0; }
.metric {
  display: grid;
  grid-template-rows: 20px minmax(0,1fr) 18px;
  padding: 10px 15px 12px;
  container: metric / inline-size;
}
.metric-label, .metric-meta {
  display: flex;
  gap: 7px;
  align-items: center;
  min-width: 0;
  font-size: 12px;
  line-height: 1.35;
  color: var(--muted);
  white-space: nowrap;
}
.metric-meta { font-size: 11.5px; }
.metric-meta strong { color: var(--hud-ink-2); font-weight: 500; }
.metric button, .metric a { cursor: pointer; transition: color .16s; }
.metric button:hover, .metric a:hover { color: var(--foreground); }
.metric-value { font-size: 20px; font-weight: 600; line-height: 1.3; letter-spacing: -.025em; align-self: center; min-width: 0; }
.metric-empty { display: flex; gap: 5px; align-items: center; grid-row: 2 / 4; font-size: 14px; color: var(--hud-ink-2); }
.metric .mini-action { width: 20px; height: 20px; }
.metric .desk-dot { width: 6px; height: 6px; }
.metric .late { color: var(--desk-red); }
.status-active { color: var(--desk-mint); }
.now[data-class-state="upcoming"] .desk-dot { color: var(--desk-blue); }
.lesson-meter { margin-left: auto; width: 26%; min-width: 38px; height: 4px; border-radius: 3px; overflow: hidden; background: var(--desk-track); }
.lesson-meter span { display: block; height: 4px; border-radius: inherit; background: var(--desk-mint); }
.mini-chart { display: block; margin-left: auto; flex: none; width: clamp(50px, 24cqw, 98px); height: 19px; }
.open-task {
  grid-row: 2 / 4;
  display: grid; align-items: center;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-rows: 1fr 18px; gap: 0 8px;
  text-align: left;
}
.open-task .metric-value { color: var(--desk-deadline); }
.open-task .metric-meta { display: block; grid-column: 1 / -1; }
.open-task:hover .metric-meta { color: var(--foreground); }
.open-task .mini-chart { grid-column: 2; grid-row: 1; }
.utilities { display: flex; align-items: center; gap: 12px; white-space: nowrap; font-size: clamp(14px, 8.3cqw, 19px); }
.utilities span { display: inline-flex; gap: 4px; align-items: center; }
.utilities svg { color: var(--desk-amber); }
.dorm .metric-meta { text-align: left; justify-content: space-between; }
.dorm .metric-meta svg { flex: none; }
@container metric (width < 240px) {
  .metric-value:not(.utilities, .metric-empty) { font-size: 17px; }
  .metric-label, .metric-meta { gap: 5px; font-size: 11px; }
  .utilities svg { display: none; }
}
@container metric (width < 185px) {
  .metric-label, .metric-meta { gap: 4px; font-size: 10.5px; }
  .utilities { font-size: 12px; gap: 6px; }
  .open-task .mini-chart { display: none; }
}
@container dashboard (width < 930px) {
  .metric { padding-inline: 10px; }
  .overview-strip { grid-template-columns: minmax(0, 1.25fr) minmax(0, 1.3fr) minmax(0, .75fr) minmax(0, 1fr); }
}
@container dashboard (width < 780px) {
  .metric .mini-chart { display: none; }
  .metric-label { overflow: hidden; }
}
@container dashboard (width < 630px) {
  .overview-strip { grid-template-columns: 1fr 1fr; grid-auto-rows: 86px; }
}
.study-space { grid-area: space; display: grid; grid-template-columns: 1fr 1fr 2.5fr; gap: 8px; }
.quick-link, .study-space :deep(.space-link) {
  height: 35px;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 0 11px;
  font-size: 12px;
  color: var(--hud-ink-2);
  background: var(--surface);
  border-radius: 8px;
  transition: background .14s, color .14s;
}
.quick-link svg:last-child { margin-left: auto; color: var(--muted); }
.quick-link:hover, .study-space :deep(.space-link:hover) { background: var(--default); color: var(--foreground); }
@container dashboard (width < 860px) {
  .study-space { grid-template-columns: 1fr 1fr 3fr; }
  .study-space :deep(.space-link) { gap: 4px; padding: 0 7px; }
}
@container dashboard (width < 630px) {
  .study-space { grid-template-columns: 1fr 1fr; }
  .study-space :deep(.space-links) { grid-column: 1/-1; }
}
.panel { display: flex; flex-direction: column; padding: 0 14px 12px; }
.section-head { min-height: 44px; display: flex; align-items: center; gap: 8px; }
.section-head h2 { font-size: 14px; font-weight: 600; display: inline-flex; align-items: center; gap: 7px; }
.source-time { font-size: 11px; color: var(--muted); }
.section-head .hud-seg-pill { font-size: 11.5px; padding-inline: 9px; }
.week-matrix {
  container: timetable / size;
  --grid-rule: color-mix(in oklab, var(--foreground) 6%, transparent);
  --blue: var(--accent-soft-foreground);
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.calendar-header, .calendar-grid {
  display: grid;
  grid-template-columns: 53px repeat(var(--days), minmax(0, 1fr));
}
.calendar-header {
  align-items: center;
  text-align: center;
  font-size: 11px;
  color: var(--hud-ink-2);
}
.day-heading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding-block: 5px;
  line-height: 1.2;
  font-weight: 550;
}
.day-heading time { font-weight: 400; font-size: 10.5px; color: var(--muted); }
.day-heading[data-today=true] {
  color: var(--blue);
  font-weight: 650;
}
.day-heading[data-today=true] time { color: inherit; }
.calendar-grid { position: relative; flex: 1; }
.calendar-day[data-today=true] { background: color-mix(in oklab, var(--blue) 5%, transparent); }
.section-time {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: subgrid;
  border-top: 1px solid var(--grid-rule);
}
.section-time[data-group-start=true] { border-color: color-mix(in oklab, var(--foreground) 22%, transparent); }
.section-time > div {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  line-height: 1.1;
  font-size: 11px;
  color: var(--hud-ink-2);
}
.section-time span { min-width: 14px; text-align: center; font-weight: 550; }
.section-time time { color: var(--muted); font-size: 10px; }
.course-layer {
  display: grid;
  grid-area: 1 / 1 / -1 / -1;
  grid-template: subgrid / subgrid;
  position: relative;
}
.week-matrix[aria-busy=true] .course-layer { opacity: .58; transition: opacity 150ms; }
.course-slot {
  position: relative;
  display: flex;
  min-height: 0;
  min-width: 0;
  padding: 2px 3px;
}
.course-slot:has(:is(:hover, :focus-visible)) { z-index: 2; }
.course-cell {
  container: course / size;
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 1px;
  flex: 1;
  min-width: 0;
  text-align: left;
  border-radius: 6px;
  background: color-mix(in srgb, var(--foreground) 7%, var(--surface));
  cursor: pointer;
}
.course-cell[data-current=true] {
  background: color-mix(in srgb, var(--desk-mint) 21%, var(--surface));
}
.course-cell[data-next=true] {
  background: color-mix(in srgb, var(--desk-blue) 18%, var(--surface));
}
.course-cell:hover { background: color-mix(in srgb, var(--foreground) 13%, var(--surface)); }
.course-cell[aria-pressed=true] {
  background: color-mix(in srgb, var(--desk-blue) 30%, var(--surface));
}
.course-cell:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.course-cell > span {
  min-width: 0;
  margin-inline: 7px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.course-title { font-size: 12px; line-height: 1.25; font-weight: 600; overflow-wrap: anywhere; }
.course-room { font-size: 11.5px; line-height: 1.25; color: var(--hud-ink-2); }
.course-extra {
  display: flex;
  gap: 6px;
  font-size: 10.5px;
  line-height: 1.4;
  color: var(--muted);
}
.course-extra > span:empty { display: none; }
.course-preview {
  visibility: hidden;
  opacity: 0;
  pointer-events: none;
  position: absolute;
  z-index: 1;
  top: calc(100% + 3px);
  left: 0;
  width: min(220px, 48cqw);
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--surface);
  box-shadow: 0 5px 16px #0002;
  overflow-wrap: anywhere;
  font-size: 11.5px;
  color: var(--hud-ink-2);
}
.course-preview strong { color: var(--foreground); font-size: 13px; margin-right: 6px; }
.course-preview.align-end { left: auto; right: 0; }
.course-preview.above { top: auto; bottom: calc(100% + 3px); }
.course-preview .preview-status { color: var(--foreground); font-weight: 550; }
.course-cell:not([aria-pressed=true]):is(:hover, :focus-visible) + .course-preview {
  opacity: 1;
  visibility: visible;
}
@media (prefers-reduced-motion: no-preference) {
  .course-cell.hud-spring-card {
    transition: background-color 150ms, scale 170ms var(--hud-ease-out);
  }
  .course-cell:active, .small-pill:active { scale: .96; }
  .mini-action:active { scale: .9; }
  .course-preview { translate: 0 4px; }
  .course-cell:is(:hover, :focus-visible) + .course-preview {
    translate: 0 0;
    transition: opacity 160ms var(--hud-ease-island) 100ms, translate 180ms var(--hud-ease-out) 100ms;
  }
}
@container timetable (width < 565px) {
  .calendar-grid, .calendar-header { grid-template-columns: 34px repeat(var(--days), minmax(0, 1fr)); }
  .day-heading { flex-direction: column; gap: 1px; padding-block: 3px; }
  .day-heading time { font-size: 10px; }
  .section-time > div { flex-direction: column; gap: 0; }
  .section-time time { font-size: 9px; }
  .course-slot { padding: 2px; }
}
@container timetable (width >= 565px) and (height >= 410px) {
  .section-time > div { flex-direction: column; gap: 2px; }
  .section-time span { font-size: 12px; }
}
@container course (height >= 42px) {
  .course-cell .course-title { text-wrap: balance; white-space: normal; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
}
@container course (height >= 86px) {
  .course-cell .course-title { -webkit-line-clamp: 3; }
}
@container course (height >= 115px) {
  .course-cell .course-title { -webkit-line-clamp: 5; }
}
@container course (width >= 70px) and (height >= 82px) {
  .course-cell .course-title { margin-top: 7px; }
  .course-cell .course-extra { margin-block: auto 7px; }
}
@container course (height >= 39px) and (width < 85px) {
  .course-cell .course-room {
    white-space: normal;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-height: 1.15;
  }
}
@container course (width < 85px) and (height < 56px) {
  .course-cell .course-title, .course-cell .course-room { line-height: 1.1; }
}
@container course (width < 85px) and (height < 96px) { .course-extra { display: none; } }
@container course (height < 76px) { .course-extra { display: none; } }
@container course (height < 39px) { .course-room { display: none; } }
@container course (width < 85px) {
  .course-cell > span { margin-inline: 4px; }
  .course-title { font-size: 11.5px; }
  .course-room { font-size: 10.5px; }
}
@container course (width < 60px) {
  .course-cell > span { margin-inline: 2px; text-align: center; }
  .course-title { font-size: 11px; }
  .course-room { font-size: 10px; }
  .course-extra { justify-content: center; }
  .course-extra > :last-child { display: none; }
}
@container course (width < 60px) and (height < 48px) {
  .course-cell .course-title { font-size: 10.5px; line-height: 1; }
  .course-cell .course-room { line-height: 1; }
}
.right-stack {
  display: grid;
  grid-template-rows: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 10px;
}
.right-stack:has(.delivery.composing) { grid-template-rows: minmax(0, 1fr) minmax(110px, 29%); }
.right-stack .panel { padding-bottom: 8px; }
.panel.assignment-list {
  display: grid;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  overflow: clip;
}
.canvas-content, .detail-pane {
  grid-area: 1 / 1;
  min-width: 0;
  min-height: 0;
  transition: opacity 220ms var(--hud-ease-island), transform 220ms var(--hud-ease-island);
}
.canvas-content { display: grid; grid-template: auto minmax(0, 1fr) / minmax(0, 1fr); }
.canvas-content .rows { grid-area: 2 / 1; }
.canvas-content .empty-status { display: grid; place-items: center; min-height: 100%; }
.detail-pane { padding-block: 6px; overflow-y: auto; overflow-wrap: anywhere; }
.assignment-list > [inert] { transition-duration: 75ms; }
.canvas-content[inert], .detail-pane[inert]:where(:not(.detail-leave-active)) {
  transform: translateY(-2px);
  opacity: 0;
}
.detail-pane.detail-enter-from, .detail-pane.detail-leave-to {
  opacity: 0;
  transform: translateY(2px);
}
.rows {
  container: rows / size;
  position: relative;
  min-height: 0;
  overflow-y: auto;
}
@media (prefers-reduced-motion: reduce) {
  .canvas-content, .detail-pane { transition: opacity 130ms; }
  .assignment-list > :is(.canvas-content, .detail-pane) { transform: none; }
  .board .hud-seg-pill:active { transform: none; }
}
.assignment-row, .hot-row {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 20%;
  border-radius: 6px;
}
@container rows (height < 175px) { .assignment-row { height: 25%; } }
@container rows (height < 125px) { .hot-row { height: 25%; } }
@container rows (height < 185px) {
  .hot-title { display: block; white-space: nowrap; text-overflow: ellipsis; }
}
.assignment-row:hover, .hot-row:hover { background: var(--surface-secondary); }
.assignment-row { gap: 0; }
.assignment-icon { color: var(--desk-blue); }
.community-icon { color: var(--desk-violet); }
.assignment-row > button {
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 0 5px 0 3px;
}
.assignment-row .desk-dot { color: var(--hud-muted); }
.assignment-row [data-urgency="critical"], .dueSoon { color: var(--desk-amber); }
.assignment-row [data-urgency="high"] { color: var(--desk-blue); }
.assignment-row [data-urgency="medium"] { color: var(--desk-mint); }
.task-body { min-width: 0; flex: 1; display: grid; grid-template-columns: minmax(0,1fr); gap: 2px; }
.task-name { font-size: 13px; font-weight: 510; line-height: 16px; }
.task-course, .due, .hot-count { color: var(--muted); font-size: 11.5px; line-height: 14px; }
.due { white-space: nowrap; text-align: right; }
.due.dueSoon { color: var(--desk-deadline); font-weight: 550; }
.assignment-row > a { color: var(--muted); opacity: .7; }
.assignment-row:hover > a, .assignment-row:focus-within > a { opacity: 1; }
.right-stack.compact { grid-template-rows: minmax(164px, .54fr) minmax(0, 1fr); }
.assignment-row { height: 20%; }
.compact .assignment-row { height: 33.333%; max-height: 56px; }
.hot-row { padding-inline: 3px; gap: 9px; height: 16.66667%; }
.rank { width: 17px; flex-shrink: 0; font-size: 11px; font-weight: 530; color: var(--muted); }
.hot-count { width: 42px; text-align: right; flex-shrink: 0; }
@container rows (height >= 276px) { .hot-row { height: 12.5%; } }
@container rows (height >= 360px) { .hot-row { height: 10%; } }
@container rows (height < 210px) { .hot-row { height: 20%; } }
@container rows (height < 160px) { .hot-row { height: 25%; } }
@container rows (height < 177px) { .assignment-row { height: 25%; } }
@container rows (height < 141px) { .assignment-row { height: 33.333%; } }
@container rows (width < 350px) {
  .assignment-row button { gap: 6px; }
  .task-name { font-size: 12.5px; }
  .task-course, .due { font-size: 11px; }
  .hot-row { gap: 5px; }
}
@container dashboard (width < 940px) {
  .assignment-icon, .community-icon { display: none; }
  .section-head h2 { font-size: 13px; gap: 0; }
  .section-head .hud-seg-pill { font-size: 11px; padding-inline: 5px; }
}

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
.yourtj .rows { flex: 1; overflow-anchor: none; }
.review-results { padding-block: 2px; }
.quiet-action, .mini-action { color: var(--muted); cursor: pointer; }
.quiet-action, .small-pill, .mini-action {
  transition: color 150ms, background-color 150ms, scale 190ms var(--hud-ease-out);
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

  .panel { padding-inline: 11px; }
  .assignment-list .source-time, .hot-category { display: none; }
  .section-head { gap: 5px; }
  .section-head .hud-seg-pill { padding-inline: 6px; }
}
@container dashboard (width < 630px) {
  .board, .board:not(:has(.board-message)) {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: "message" "summary" "calendar" "aside" "space";
    grid-template-rows: auto auto 438px auto auto;
    height: auto;
  }
  .right-stack, .right-stack.compact { grid-template-rows: clamp(185px, 31vh, 245px) clamp(155px, 26vh, 220px); }
}
@media (height < 760px) {
  .dashboard { padding: 6px 14px 9px; }
  .board { gap: 8px; --summary-height: 82px; }
  .metric { padding-block: 7px; }
  .section-head { min-height: 39px; }
  .right-stack { gap: 8px; }
  .right-stack:has(.checklist-trigger, .checklist-view) { grid-template-rows: minmax(0, 1fr) minmax(110px, 31%); }
}
</style>
