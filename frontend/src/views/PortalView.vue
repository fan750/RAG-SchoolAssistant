<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  AlertCircle,
  BookOpen,
  Bus,
  Calendar,
  Clock,
  CreditCard,
  ExternalLink,
  Eye,
  EyeOff,
  GraduationCap,
  HeartPulse,
  Library,
  MapPin,
  MessageSquareText,
  RefreshCw,
  Search,
  Sparkles,
  Star,
} from "lucide-vue-next";

import {
  fetchCampusAcademics,
  fetchCampusAssignments,
  fetchCampusCard,
  fetchCampusOverview,
  fetchCampusTimetable,
  fetchCampusToday,
  fetchLibrarySeats,
  searchCampusNotices,
  searchLibraryBooks,
  searchServiceGuides,
  searchYourTjCourses,
  searchYourTjWiki,
} from "../api/campus";
import { fetchPublicEntries } from "../api/client";
import CampusStateGate from "../components/CampusStateGate.vue";
import CampusLifeQuickCards from "../components/cockpit/CampusLifeQuickCards.vue";
import CourseDecisionExplorer from "../components/cockpit/CourseDecisionExplorer.vue";
import WeeklyTimetableGrid from "../components/cockpit/WeeklyTimetableGrid.vue";
import HBadge from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import HCard from "../components/ui/HCard.vue";
import HChip from "../components/ui/HChip.vue";
import HSkeleton from "../components/ui/HSkeleton.vue";
import HTabs, { type TabItem } from "../components/ui/HTabs.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";
import {
  type AcademicsData,
  type AssignmentItem,
  type CampusCardData,
  type CampusNoticeItem,
  type CampusOverviewData,
  type CampusServiceEnvelope,
  type CourseSlotItem,
  type LibraryBookItem,
  type LibrarySeatsData,
  type PublicEntryView,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
  type ServiceGuideItem,
  type TimetableData,
  type TodayAgendaData,
  type YourTjCourseItem,
  type YourTjWikiItem,
} from "../types/domain";

const router = useRouter();
const auth = useAuthStore();
const palette = useCommandPalette();
const controller = new AbortController();

function handleQuickAsk(question: string, contextLabel: string): void {
  palette.openQuickAsk(question, contextLabel);
}

// Hero Omnibar
const omnibarQuery = ref("");
const omnibarSuggestions = [
  "这周是第几教学周？图书馆几点关门？",
  "周五学术讲座的最新时间和地点是什么？",
  "帮我看看本周课表和近期 Canvas 作业",
  "四平到嘉定校车下一班几点？",
  "YourTJ 上有哪些高分通识课推荐？",
] as const;

function jumpToAssistant(question: string): void {
  const trimmed = question.trim();
  if (trimmed.length === 0) {
    void router.push({ path: "/chat" });
    return;
  }
  void router.push({ path: "/chat", query: { q: trimmed } });
}

// Active Tab
const activeTab = ref("schedule");

// 1. Overview (fast browserless)
const overviewEnvelope = ref<CampusServiceEnvelope<CampusOverviewData> | null>(null);
const overviewLoading = ref(false);

// 2. Public verified entries (DES-04)
const publicEntries = ref<readonly PublicEntryView[]>([]);
const publicEntriesLoading = ref(false);
const publicEntriesError = ref<string | null>(null);
const selectedScene = ref<SceneCode | "all">("all");

function makeLoginRequiredEnvelope<T>(portalUrl: string): CampusServiceEnvelope<T> {
  return {
    status: "login_required",
    fetchedAt: new Date().toISOString(),
    officialPortalUrl: portalUrl,
    data: null,
    notice: "请先完成同济统一身份认证后查看个人校务数据。",
  };
}

// 3. Today & Timetable & Assignments (Tab 1)
const todayEnvelope = ref<CampusServiceEnvelope<TodayAgendaData> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const todayLoading = ref(false);
const todayError = ref<string | null>(null);

const timetableWeek = ref<"this" | "next">("this");
const timetableEnvelope = ref<CampusServiceEnvelope<TimetableData> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const timetableLoading = ref(false);
const timetableError = ref<string | null>(null);

const assignmentScope = ref<"upcoming" | "overdue">("upcoming");
const assignmentsEnvelope = ref<CampusServiceEnvelope<readonly AssignmentItem[]> | null>(
  makeLoginRequiredEnvelope("https://canvas.tongji.edu.cn/courses"),
);
const assignmentsLoading = ref(false);
const assignmentsError = ref<string | null>(null);

// 4. Academics & Privacy Mask (Tab 2)
const academicsEnvelope = ref<CampusServiceEnvelope<AcademicsData> | null>(
  makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench"),
);
const academicsLoading = ref(false);
const academicsError = ref<string | null>(null);
const academicsLoaded = ref(false);
const gradesMasked = ref(true);

// 5. Library & Campus Life (Tab 3)
const librarySeatsEnvelope = ref<CampusServiceEnvelope<LibrarySeatsData> | null>(
  makeLoginRequiredEnvelope("https://space.tongji.edu.cn/"),
);
const librarySeatsLoading = ref(false);
const librarySeatsError = ref<string | null>(null);
const librarySeatsLoaded = ref(false);

const cardEnvelope = ref<CampusServiceEnvelope<CampusCardData> | null>(
  makeLoginRequiredEnvelope("https://yikatong.tongji.edu.cn/"),
);
const cardLoading = ref(false);
const cardError = ref<string | null>(null);

const bookKeyword = ref("");
const bookResultsEnvelope = ref<CampusServiceEnvelope<readonly LibraryBookItem[]> | null>(null);
const bookSearchLoading = ref(false);
const bookSearchError = ref<string | null>(null);

const guideKeyword = ref("");
const guideResultsEnvelope = ref<CampusServiceEnvelope<readonly ServiceGuideItem[]> | null>(null);
const guideSearchLoading = ref(false);

const noticeKeyword = ref("");
const noticeResultsEnvelope = ref<CampusServiceEnvelope<readonly CampusNoticeItem[]> | null>(null);
const noticeSearchLoading = ref(false);

// 6. YourTJ Courses & Wiki (Tab 4)
const yourtjCourseKeyword = ref("");
const yourtjCoursesEnvelope = ref<CampusServiceEnvelope<readonly YourTjCourseItem[]> | null>(null);
const yourtjCoursesLoading = ref(false);
const yourtjCoursesError = ref<string | null>(null);

const yourtjWikiKeyword = ref("");
const yourtjWikiEnvelope = ref<CampusServiceEnvelope<readonly YourTjWikiItem[]> | null>(null);
const yourtjWikiLoading = ref(false);
const yourtjWikiError = ref<string | null>(null);

// Derived metrics for Today Focus Strip
const calendarLabel = computed(
  () => overviewEnvelope.value?.data?.calendarWeek.label ?? "2025-2026 学年 · 校历待同步",
);

const todayCourseCount = computed(() => todayEnvelope.value?.data?.coursesToday.length ?? 0);
const upcomingAssignmentCount = computed(
  () =>
    assignmentsEnvelope.value?.data?.length ??
    todayEnvelope.value?.data?.assignmentsDueToday.length ??
    0,
);

const cardBalanceSummary = computed(() => {
  if (cardEnvelope.value?.status === "login_required") return "未认证";
  const bal = cardEnvelope.value?.data?.balance;
  if (bal !== null && bal !== undefined && bal.length > 0) {
    return bal.includes("元") || bal.includes("¥") ? bal : `¥ ${bal}`;
  }
  return "待查询";
});

const shuttleHintText = computed(
  () => overviewEnvelope.value?.data?.shuttleHint ?? "四平 ↔ 嘉定班车与地铁短驳",
);

const publishedEntryCount = computed(
  () => publicEntries.value.filter((item) => item.kind === "published").length,
);
const pendingChangeEntryCount = computed(
  () => publicEntries.value.filter((item) => item.kind === "pending_change").length,
);

const tabs = computed<readonly TabItem[]>(() => [
  { id: "schedule", label: "日程与课表", badge: todayCourseCount.value || undefined },
  { id: "academics", label: "学业与成绩" },
  { id: "life", label: "图书馆与生活" },
  { id: "yourtj", label: "评课与百科" },
  {
    id: "announcements",
    label: "校内讲座与公告",
    badge: publicEntries.value.length || undefined,
  },
]);

const weekdayColumns = [
  { day: 1, label: "周一" },
  { day: 2, label: "周二" },
  { day: 3, label: "周三" },
  { day: 4, label: "周四" },
  { day: 5, label: "周五" },
  { day: 6, label: "周六" },
  { day: 7, label: "周日" },
] as const;

const coursesByWeekday = computed(() => {
  const courses = timetableEnvelope.value?.data?.courses ?? [];
  const grouped = new Map<number, CourseSlotItem[]>();
  for (const col of weekdayColumns) {
    grouped.set(col.day, []);
  }
  for (const item of courses) {
    const day = item.weekday ?? 1;
    const bucket = grouped.get(day);
    if (bucket !== undefined) {
      bucket.push(item);
    }
  }
  return grouped;
});

// Loaders
async function loadOverview(): Promise<void> {
  overviewLoading.value = true;
  try {
    const res = await fetchCampusOverview({ signal: controller.signal });
    if (res.ok) {
      overviewEnvelope.value = res.value;
      if (res.value.data !== null) {
        auth.setSemesterWeekPill(res.value.data.calendarWeek.label);
      }
    }
  } catch {
    // Offline gracefully handled.
  } finally {
    overviewLoading.value = false;
  }
}

async function loadPublicEntries(): Promise<void> {
  publicEntriesLoading.value = true;
  publicEntriesError.value = null;
  try {
    const res = await fetchPublicEntries({
      scene: selectedScene.value === "all" ? undefined : selectedScene.value,
      signal: controller.signal,
    });
    if (res.ok) {
      publicEntries.value = res.value;
    } else {
      publicEntriesError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      publicEntriesError.value = "暂未连接后端服务，无法拉取公开讲座与公告。";
    }
  } finally {
    publicEntriesLoading.value = false;
  }
}

async function loadToday(): Promise<void> {
  todayLoading.value = true;
  todayError.value = null;
  try {
    const res = await fetchCampusToday({ signal: controller.signal });
    if (res.ok) {
      todayEnvelope.value = res.value;
    } else {
      todayError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) todayError.value = "暂未连接后端服务";
  } finally {
    todayLoading.value = false;
  }
}

async function loadTimetable(week: "this" | "next" = timetableWeek.value): Promise<void> {
  timetableWeek.value = week;
  timetableLoading.value = true;
  timetableError.value = null;
  try {
    const res = await fetchCampusTimetable(week, { signal: controller.signal });
    if (res.ok) {
      timetableEnvelope.value = res.value;
    } else {
      timetableError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) timetableError.value = "暂未连接后端服务";
  } finally {
    timetableLoading.value = false;
  }
}

async function loadAssignments(scope: "upcoming" | "overdue" = assignmentScope.value): Promise<void> {
  assignmentScope.value = scope;
  assignmentsLoading.value = true;
  assignmentsError.value = null;
  try {
    const res = await fetchCampusAssignments(scope, { signal: controller.signal });
    if (res.ok) {
      assignmentsEnvelope.value = res.value;
    } else {
      assignmentsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) assignmentsError.value = "暂未连接后端服务";
  } finally {
    assignmentsLoading.value = false;
  }
}

async function loadAcademics(): Promise<void> {
  academicsLoading.value = true;
  academicsError.value = null;
  academicsLoaded.value = true;
  try {
    const res = await fetchCampusAcademics({ signal: controller.signal });
    if (res.ok) {
      academicsEnvelope.value = res.value;
    } else {
      academicsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) academicsError.value = "暂未连接后端服务";
  } finally {
    academicsLoading.value = false;
  }
}

async function loadLibrarySeats(): Promise<void> {
  librarySeatsLoading.value = true;
  librarySeatsError.value = null;
  librarySeatsLoaded.value = true;
  try {
    const res = await fetchLibrarySeats({ signal: controller.signal });
    if (res.ok) {
      librarySeatsEnvelope.value = res.value;
    } else {
      librarySeatsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) librarySeatsError.value = "暂未连接后端服务";
  } finally {
    librarySeatsLoading.value = false;
  }
}

async function loadCard(): Promise<void> {
  cardLoading.value = true;
  cardError.value = null;
  try {
    const res = await fetchCampusCard({ signal: controller.signal });
    if (res.ok) {
      cardEnvelope.value = res.value;
    } else {
      cardError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) cardError.value = "暂未连接后端服务";
  } finally {
    cardLoading.value = false;
  }
}

async function handleBookSearch(): Promise<void> {
  const kw = bookKeyword.value.trim();
  if (kw.length === 0) return;
  bookSearchLoading.value = true;
  bookSearchError.value = null;
  try {
    const res = await searchLibraryBooks(kw, { signal: controller.signal });
    if (res.ok) {
      bookResultsEnvelope.value = res.value;
    } else {
      bookSearchError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) bookSearchError.value = "馆藏检索失败";
  } finally {
    bookSearchLoading.value = false;
  }
}

async function handleGuideSearch(): Promise<void> {
  const kw = guideKeyword.value.trim();
  if (kw.length === 0) return;
  guideSearchLoading.value = true;
  try {
    const res = await searchServiceGuides(kw, { signal: controller.signal });
    if (res.ok) {
      guideResultsEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    guideSearchLoading.value = false;
  }
}

async function handleNoticeSearch(): Promise<void> {
  const kw = noticeKeyword.value.trim();
  if (kw.length === 0) return;
  noticeSearchLoading.value = true;
  try {
    const res = await searchCampusNotices(kw, { signal: controller.signal });
    if (res.ok) {
      noticeResultsEnvelope.value = res.value;
    }
  } catch {
    // Keep graceful state.
  } finally {
    noticeSearchLoading.value = false;
  }
}

async function handleYourTjCourseSearch(preset?: string): Promise<void> {
  if (preset !== undefined) {
    yourtjCourseKeyword.value = preset;
  }
  const kw = yourtjCourseKeyword.value.trim();
  if (kw.length === 0) return;
  yourtjCoursesLoading.value = true;
  yourtjCoursesError.value = null;
  try {
    const res = await searchYourTjCourses(kw, { signal: controller.signal });
    if (res.ok) {
      yourtjCoursesEnvelope.value = res.value;
    } else {
      yourtjCoursesError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) yourtjCoursesError.value = "YourTJ 课程检索失败";
  } finally {
    yourtjCoursesLoading.value = false;
  }
}

async function handleYourTjWikiSearch(preset?: string): Promise<void> {
  if (preset !== undefined) {
    yourtjWikiKeyword.value = preset;
  }
  const kw = yourtjWikiKeyword.value.trim();
  if (kw.length === 0) return;
  yourtjWikiLoading.value = true;
  yourtjWikiError.value = null;
  try {
    const res = await searchYourTjWiki(kw, { signal: controller.signal });
    if (res.ok) {
      yourtjWikiEnvelope.value = res.value;
    } else {
      yourtjWikiError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) yourtjWikiError.value = "YourTJ 百科检索失败";
  } finally {
    yourtjWikiLoading.value = false;
  }
}

watch(activeTab, (tab) => {
  if (!auth.isAuthenticated.value) return;
  if (tab === "academics" && !academicsLoaded.value) {
    void loadAcademics();
  }
  if (tab === "life" && !librarySeatsLoaded.value) {
    void loadLibrarySeats();
  }
});

watch(selectedScene, () => {
  void loadPublicEntries();
});

watch(
  () => auth.authVersion.value,
  () => {
    if (!auth.isAuthenticated.value) {
      todayEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      timetableEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      assignmentsEnvelope.value = makeLoginRequiredEnvelope("https://canvas.tongji.edu.cn/courses");
      academicsEnvelope.value = makeLoginRequiredEnvelope("https://1.tongji.edu.cn/workbench");
      librarySeatsEnvelope.value = makeLoginRequiredEnvelope("https://space.tongji.edu.cn/");
      cardEnvelope.value = makeLoginRequiredEnvelope("https://yikatong.tongji.edu.cn/");
      academicsLoaded.value = false;
      librarySeatsLoaded.value = false;
      return;
    }
    void Promise.allSettled([
      loadToday(),
      loadTimetable(timetableWeek.value),
      loadAssignments(assignmentScope.value),
      loadCard(),
      academicsLoaded.value ? loadAcademics() : Promise.resolve(),
      librarySeatsLoaded.value ? loadLibrarySeats() : Promise.resolve(),
    ]);
  },
);

onMounted(() => {
  const initialTasks: Array<Promise<unknown>> = [loadOverview(), loadPublicEntries()];
  if (auth.isAuthenticated.value) {
    initialTasks.push(
      loadToday(),
      loadTimetable("this"),
      loadAssignments("upcoming"),
      loadCard(),
    );
  }
  void Promise.allSettled(initialTasks);
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section class="space-y-6 text-[var(--hud-ink)]">
    <!-- Hero Top Omnibar -->
    <HCard tone="tinted" class="relative overflow-hidden">
      <div class="flex flex-col gap-4">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p class="text-[11.5px] font-medium text-[var(--hud-blue)]">
              校园公开信息浏览 · 个人实时校务工作台
            </p>
            <h1 class="mt-1 text-2xl sm:text-3xl font-semibold tracking-tight text-[var(--hud-ink)]">
              今天想查哪项同济校务或公告？
            </h1>
            <p class="mt-1 text-[13px] text-[var(--hud-dim)]">
              整合官方已审核公告与只读 tongji-cli 实时数据，信息带原文核对且严守改址待核实规范。
            </p>
          </div>
          <HBadge color="success" dot>只读安全接入</HBadge>
        </div>

        <form
          class="flex flex-col gap-2 sm:flex-row"
          @submit.prevent="jumpToAssistant(omnibarQuery)"
        >
          <div class="relative flex-1">
            <Search
              class="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--hud-muted)]"
            />
            <input
              v-model="omnibarQuery"
              type="text"
              placeholder="向同济 AI 助手提问（支持课表、作业、校车、讲座、评课）..."
              class="h-11 w-full rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-input)] pl-10 pr-4 text-[13.5px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
          </div>
          <HButton type="submit" variant="solid" color="primary" size="lg" class="shrink-0">
            <Sparkles class="h-4 w-4" />
            立即问助手
          </HButton>
        </form>

        <div class="flex flex-wrap items-center gap-2">
          <span class="text-xs text-[var(--hud-muted)]">快捷提问：</span>
          <HChip
            v-for="prompt in omnibarSuggestions"
            :key="prompt"
            @click="jumpToAssistant(prompt)"
          >
            {{ prompt }}
          </HChip>
        </div>
      </div>
    </HCard>

    <!-- Today Focus Strip: 4 clean metric cards -->
    <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <HCard hoverable>
        <div class="flex items-start justify-between gap-2">
          <span class="text-xs font-medium text-[var(--hud-dim)]">当前教学周</span>
          <div class="rounded-[8px] bg-[var(--hud-blue)]/14 p-2 text-[var(--hud-blue)]">
            <Calendar class="h-4 w-4" />
          </div>
        </div>
        <HSkeleton v-if="overviewLoading" class="mt-3" height-class="h-6" />
        <template v-else>
          <p class="mt-2.5 text-lg font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular">
            {{
              overviewEnvelope?.data?.calendarWeek.week !== null &&
              overviewEnvelope?.data?.calendarWeek.week !== undefined
                ? `第 ${overviewEnvelope.data.calendarWeek.week} 教学周`
                : calendarLabel
            }}
          </p>
          <p class="mt-1 truncate text-xs text-[var(--hud-dim)]">
            {{ overviewEnvelope?.data?.calendarWeek.semester ?? calendarLabel }}
          </p>
        </template>
      </HCard>

      <HCard hoverable>
        <div class="flex items-start justify-between gap-2">
          <span class="text-xs font-medium text-[var(--hud-dim)]">今日课程与近期作业</span>
          <div class="rounded-[8px] bg-[var(--hud-ok)]/14 p-2 text-[var(--hud-ok)]">
            <Clock class="h-4 w-4" />
          </div>
        </div>
        <p class="mt-2.5 text-lg font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ todayCourseCount }} 节课程 · {{ upcomingAssignmentCount }} 项作业
        </p>
        <p class="mt-1 text-xs text-[var(--hud-dim)]">
          {{
            todayEnvelope?.status === "login_required"
              ? "连接统一认证后自动同步个人日程"
              : "数据实时来源于教务与 Canvas"
          }}
        </p>
      </HCard>

      <HCard hoverable>
        <div class="flex items-start justify-between gap-2">
          <span class="text-xs font-medium text-[var(--hud-dim)]">一卡通与校车速览</span>
          <div class="rounded-[8px] bg-[var(--hud-purple)]/14 p-2 text-[var(--hud-purple)]">
            <CreditCard class="h-4 w-4" />
          </div>
        </div>
        <p class="mt-2.5 text-lg font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ cardBalanceSummary }}
        </p>
        <p class="mt-1 truncate text-xs text-[var(--hud-dim)]" :title="shuttleHintText">
          {{ shuttleHintText }}
        </p>
      </HCard>

      <HCard hoverable>
        <div class="flex items-start justify-between gap-2">
          <span class="text-xs font-medium text-[var(--hud-dim)]">校内讲座与公告状态</span>
          <div class="rounded-[8px] bg-[var(--hud-warn)]/14 p-2 text-[var(--hud-warn)]">
            <AlertCircle class="h-4 w-4" />
          </div>
        </div>
        <p class="mt-2.5 text-lg font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ publishedEntryCount }} 条已核实
          <span
            v-if="pendingChangeEntryCount > 0"
            class="ml-1 text-sm font-medium text-[var(--hud-warn)]"
          >
            · {{ pendingChangeEntryCount }} 待核实变更
          </span>
        </p>
        <p class="mt-1 text-xs text-[var(--hud-dim)]">
          改址待审公告自动隐藏未核实地点（BR-09）
        </p>
      </HCard>
    </div>

    <!-- 5 Segmented Tabs -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <HTabs v-model="activeTab" :items="tabs" aria-label="同济校园工作台视图切换" />
      <HButton
        variant="ghost"
        color="default"
        size="sm"
        @click="loadOverview(); loadPublicEntries();"
      >
        <RefreshCw class="h-3.5 w-3.5" />
        刷新公开概览
      </HButton>
    </div>

    <!-- TAB 1: 日程与课表 -->
    <div v-if="activeTab === 'schedule'" class="space-y-6">
      <WeeklyTimetableGrid
        :authenticated="auth.isAuthenticated.value"
        @ask-assistant="handleQuickAsk"
        @request-login="auth.openAuthModal()"
      />

      <div class="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <!-- Today Timeline -->
        <HCard class="lg:col-span-5">
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Clock class="h-4 w-4 text-[var(--hud-blue)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">今日时间线</h2>
              </div>
              <HButton variant="ghost" color="default" size="sm" @click="loadToday()">
                刷新
              </HButton>
            </div>
          </template>

          <CampusStateGate
            :loading="todayLoading"
            :error="todayError"
            :envelope="todayEnvelope"
            empty-title="登录统一认证查看今日排课与截止作业"
            portal-label="前往 1系统"
            @retry="loadToday()"
          >
            <div class="space-y-4">
              <div>
                <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
                  今日课程
                </p>
                <p
                  v-if="(todayEnvelope?.data?.coursesToday.length ?? 0) === 0"
                  class="mt-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3.5 py-3 text-xs text-[var(--hud-dim)]"
                >
                  今日暂无教务排课，可安心安排自习或阅读。
                </p>
                <ul v-else class="mt-2 space-y-2">
                  <li
                    v-for="(course, idx) in todayEnvelope?.data?.coursesToday ?? []"
                    :key="`${course.title}-${idx}`"
                    class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/70 p-3"
                  >
                    <div class="flex items-start justify-between gap-2">
                      <p class="text-[13px] font-semibold text-[var(--hud-ink)]">{{ course.title }}</p>
                      <HBadge v-if="course.time" color="primary" size="sm">
                        {{ course.time }}
                      </HBadge>
                    </div>
                    <p class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--hud-dim)]">
                      <span v-if="course.location" class="inline-flex items-center gap-1">
                        <MapPin class="h-3 w-3" /> {{ course.location }}
                      </span>
                      <span v-if="course.teacher">{{ course.teacher }}</span>
                    </p>
                  </li>
                </ul>
              </div>

              <div>
                <p class="text-[11px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
                  今日截止作业
                </p>
                <p
                  v-if="(todayEnvelope?.data?.assignmentsDueToday.length ?? 0) === 0"
                  class="mt-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3.5 py-3 text-xs text-[var(--hud-dim)]"
                >
                  今天没有到期的 Canvas 作业。
                </p>
                <ul v-else class="mt-2 space-y-2">
                  <li
                    v-for="task in todayEnvelope?.data?.assignmentsDueToday ?? []"
                    :key="task.id"
                    class="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--hud-warn)]/35 bg-[var(--hud-warn)]/10 px-3.5 py-2.5"
                  >
                    <div class="min-w-0">
                      <p class="truncate text-xs font-semibold text-[var(--hud-ink)]">{{ task.title }}</p>
                      <p v-if="task.courseName" class="text-[11px] text-[var(--hud-dim)]">
                        {{ task.courseName }}
                      </p>
                    </div>
                    <HBadge color="warning" size="sm">{{ task.dueAt ?? "今日截止" }}</HBadge>
                  </li>
                </ul>
              </div>
            </div>
          </CampusStateGate>
        </HCard>

        <!-- Canvas Assignments (7-day / overdue) -->
        <HCard class="lg:col-span-7">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <BookOpen class="h-4 w-4 text-[var(--hud-ok)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">Canvas 作业待办</h2>
              </div>
              <div class="flex items-center gap-1.5">
                <HChip
                  :selected="assignmentScope === 'upcoming'"
                  @click="loadAssignments('upcoming')"
                >
                  未来 7 天
                </HChip>
                <HChip
                  :selected="assignmentScope === 'overdue'"
                  color="warning"
                  @click="loadAssignments('overdue')"
                >
                  已逾期未交
                </HChip>
              </div>
            </div>
          </template>

          <CampusStateGate
            :loading="assignmentsLoading"
            :error="assignmentsError"
            :envelope="assignmentsEnvelope"
            empty-title="登录 Canvas 查看 7 日内待办与逾期作业"
            portal-label="前往 Canvas"
            @retry="loadAssignments(assignmentScope)"
          >
            <p
              v-if="(assignmentsEnvelope?.data?.length ?? 0) === 0"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-8 text-center text-xs text-[var(--hud-dim)]"
            >
              {{
                assignmentScope === "overdue"
                  ? "太棒了，当前没有逾期未提交的 Canvas 作业。"
                  : "未来 7 天内暂无待提交的普通作业。"
              }}
            </p>
            <ul v-else class="divide-y divide-[var(--hud-hairline)]">
              <li
                v-for="item in assignmentsEnvelope?.data ?? []"
                :key="item.id"
                class="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
              >
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-2">
                    <p class="truncate text-[13px] font-medium text-[var(--hud-ink)]">{{ item.title }}</p>
                    <HBadge v-if="item.overdue" color="danger" size="sm">已逾期</HBadge>
                    <HBadge v-else-if="item.status" color="default" size="sm">
                      {{ item.status }}
                    </HBadge>
                  </div>
                  <p class="mt-0.5 text-xs text-[var(--hud-dim)]">
                    {{ item.courseName ?? "Canvas 课程" }}
                  </p>
                </div>
                <div class="flex items-center gap-2">
                  <HBadge :color="item.overdue ? 'danger' : 'primary'" size="sm">
                    {{ item.dueAt ?? "未标注截止时间" }}
                  </HBadge>
                  <a
                    v-if="item.url"
                    :href="item.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="text-xs text-[var(--hud-blue)] hover:underline"
                  >
                    详情
                  </a>
                </div>
              </li>
            </ul>
          </CampusStateGate>
        </HCard>
      </div>

      <!-- Compact Mon-Sun Weekly Timetable -->
      <HCard>
        <template #header>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2">
              <Calendar class="h-4 w-4 text-[var(--hud-blue)]" />
              <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">一周课表总览（周一至周日）</h2>
              <HBadge v-if="timetableEnvelope?.data?.weekLabel" color="default" size="sm">
                {{ timetableEnvelope.data.weekLabel }}
              </HBadge>
            </div>
            <div class="flex items-center gap-1.5">
              <HChip :selected="timetableWeek === 'this'" @click="loadTimetable('this')">
                本周
              </HChip>
              <HChip :selected="timetableWeek === 'next'" @click="loadTimetable('next')">
                下周
              </HChip>
            </div>
          </div>
        </template>

        <CampusStateGate
          :loading="timetableLoading"
          :error="timetableError"
          :envelope="timetableEnvelope"
          empty-title="登录 1系统教务同步本周 / 下周个人课表"
          portal-label="前往 1.tongji.edu.cn"
          @retry="loadTimetable(timetableWeek)"
        >
          <div class="grid grid-cols-1 gap-3 md:grid-cols-7">
            <div
              v-for="col in weekdayColumns"
              :key="col.day"
              class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/70 p-3 flex flex-col gap-2"
            >
              <div class="flex items-center justify-between border-b border-[var(--hud-hairline)] pb-1.5">
                <span class="text-xs font-semibold text-[var(--hud-ink)]">{{ col.label }}</span>
                <span class="text-[11px] text-[var(--hud-muted)] hud-tabular">
                  {{ coursesByWeekday.get(col.day)?.length ?? 0 }} 节
                </span>
              </div>
              <p
                v-if="(coursesByWeekday.get(col.day)?.length ?? 0) === 0"
                class="py-4 text-center text-[11px] text-[var(--hud-muted)]"
              >
                无排课
              </p>
              <div
                v-for="(course, idx) in coursesByWeekday.get(col.day) ?? []"
                :key="`${col.day}-${idx}`"
                class="rounded-[8px] border border-[var(--hud-blue)]/30 bg-[var(--hud-card)] p-2.5"
              >
                <p class="text-xs font-semibold leading-snug text-[var(--hud-ink)]">
                  {{ course.title }}
                </p>
                <p v-if="course.time" class="mt-1 text-[11px] font-medium text-[var(--hud-blue)] hud-tabular">
                  {{ course.time }}
                </p>
                <p v-if="course.location" class="mt-0.5 text-[11px] text-[var(--hud-dim)]">
                  {{ course.location }}
                </p>
              </div>
            </div>
          </div>
        </CampusStateGate>
      </HCard>
    </div>

    <!-- TAB 2: 学业与成绩 -->
    <div v-else-if="activeTab === 'academics'" class="space-y-6">
      <HCard>
        <template #header>
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex items-center gap-2">
              <GraduationCap class="h-4 w-4 text-[var(--hud-blue)]" />
              <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">成绩与学分进度</h2>
              <HBadge :color="gradesMasked ? 'secondary' : 'success'" size="sm">
                {{ gradesMasked ? "隐私遮罩已开启" : "成绩可见" }}
              </HBadge>
            </div>
            <div class="flex items-center gap-2">
              <HButton
                variant="flat"
                color="secondary"
                size="sm"
                data-testid="toggle-grade-privacy"
                @click="gradesMasked = !gradesMasked"
              >
                <Eye v-if="gradesMasked" class="h-3.5 w-3.5" />
                <EyeOff v-else class="h-3.5 w-3.5" />
                {{ gradesMasked ? "显示成绩" : "隐藏成绩" }}
              </HButton>
              <HButton variant="bordered" color="default" size="sm" @click="loadAcademics()">
                <RefreshCw class="h-3.5 w-3.5" />
                同步
              </HButton>
            </div>
          </div>
        </template>

        <CampusStateGate
          :loading="academicsLoading"
          :error="academicsError"
          :envelope="academicsEnvelope"
          empty-title="登录 1系统教务查看个人成绩与分类学分"
          portal-label="前往教务成绩单"
          @retry="loadAcademics()"
        >
          <div class="space-y-5">
            <!-- Summary Strip -->
            <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-4">
                <p class="text-xs text-[var(--hud-dim)]">平均绩点（GPA）</p>
                <p
                  data-testid="gpa-value"
                  :class="[
                    'mt-1.5 text-2xl font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular',
                    gradesMasked ? 'privacy-blur' : '',
                  ]"
                >
                  {{ academicsEnvelope?.data?.gpa ?? "暂无数据" }}
                </p>
              </div>
              <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-4">
                <p class="text-xs text-[var(--hud-dim)]">累计已修学分</p>
                <p
                  :class="[
                    'mt-1.5 text-2xl font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular',
                    gradesMasked ? 'privacy-blur' : '',
                  ]"
                >
                  {{ academicsEnvelope?.data?.earnedCredits ?? "暂无数据" }}
                </p>
              </div>
              <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-4">
                <p class="text-xs text-[var(--hud-dim)]">已收录课程成绩</p>
                <p class="mt-1.5 text-2xl font-semibold tracking-tight text-[var(--hud-ink)] hud-tabular">
                  {{ academicsEnvelope?.data?.grades.length ?? 0 }} 门
                </p>
              </div>
            </div>

            <!-- Credit categories -->
            <div
              v-if="(academicsEnvelope?.data?.creditMetrics.length ?? 0) > 0"
              class="flex flex-wrap gap-2"
            >
              <div
                v-for="metric in academicsEnvelope?.data?.creditMetrics ?? []"
                :key="metric.label"
                class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-1.5 text-xs"
              >
                <span class="text-[var(--hud-dim)]">{{ metric.label }}：</span>
                <span :class="['font-semibold text-[var(--hud-ink)] hud-tabular', gradesMasked ? 'privacy-blur' : '']">
                  {{ metric.value }}
                </span>
              </div>
            </div>

            <!-- Grades table -->
            <div class="overflow-x-auto rounded-[10px] border border-[var(--hud-border)]">
              <table class="min-w-full divide-y divide-[var(--hud-hairline)] text-left text-[13px]">
                <thead class="bg-[var(--hud-sidebar)] text-xs font-semibold text-[var(--hud-dim)]">
                  <tr>
                    <th class="px-4 py-2.5">课程名称</th>
                    <th class="px-4 py-2.5">学期</th>
                    <th class="px-4 py-2.5">学分</th>
                    <th class="px-4 py-2.5">成绩</th>
                    <th class="px-4 py-2.5">绩点</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-[var(--hud-hairline)] bg-[var(--hud-card)]">
                  <tr v-if="(academicsEnvelope?.data?.grades.length ?? 0) === 0">
                    <td colspan="5" class="px-4 py-8 text-center text-xs text-[var(--hud-dim)]">
                      暂无已公开的课程成绩记录。
                    </td>
                  </tr>
                  <tr
                    v-for="(row, idx) in academicsEnvelope?.data?.grades ?? []"
                    :key="`${row.courseName}-${idx}`"
                    class="hover:bg-[var(--hud-card-hover)]"
                  >
                    <td class="px-4 py-2.5 font-medium text-[var(--hud-ink)]">
                      {{ row.courseName }}
                      <span v-if="row.courseCode" class="ml-1 text-xs text-[var(--hud-muted)]">
                        {{ row.courseCode }}
                      </span>
                    </td>
                    <td class="px-4 py-2.5 text-xs text-[var(--hud-dim)]">{{ row.semester ?? "-" }}</td>
                    <td class="px-4 py-2.5 text-xs text-[var(--hud-dim)] hud-tabular">{{ row.credit ?? "-" }}</td>
                    <td class="px-4 py-2.5">
                      <span
                        data-testid="grade-score-cell"
                        :class="[
                          'inline-block rounded-[6px] bg-[var(--hud-blue)]/14 px-2 py-0.5 text-xs font-semibold text-[var(--hud-blue)] hud-tabular',
                          gradesMasked ? 'privacy-blur' : '',
                        ]"
                      >
                        {{ row.score }}
                      </span>
                    </td>
                    <td class="px-4 py-2.5 text-xs text-[var(--hud-ink)] hud-tabular">
                      <span :class="gradesMasked ? 'privacy-blur inline-block' : ''">
                        {{ row.gradePoint ?? "-" }}
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </CampusStateGate>
      </HCard>
    </div>

    <!-- TAB 3: 图书馆与生活 -->
    <div v-else-if="activeTab === 'life'" class="space-y-6">
      <CampusLifeQuickCards @ask-assistant="handleQuickAsk" />

      <div class="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <!-- Library Hours + Clinic + Shuttle -->
        <HCard>
          <template #header>
            <div class="flex items-center gap-2">
              <Library class="h-4 w-4 text-[var(--hud-blue)]" />
              <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">图书馆开馆与校园生活</h2>
            </div>
          </template>
          <div class="space-y-2.5 text-xs">
            <div class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3">
              <p class="font-semibold text-[var(--hud-ink)]">四平路校区图书馆</p>
              <p class="mt-1 text-[var(--hud-dim)]">
                {{ overviewEnvelope?.data?.libraryHoursSiping ?? "常规开放 08:00 - 22:00" }}
              </p>
            </div>
            <div class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3">
              <p class="font-semibold text-[var(--hud-ink)]">嘉定校区图书馆</p>
              <p class="mt-1 text-[var(--hud-dim)]">
                {{ overviewEnvelope?.data?.libraryHoursJiading ?? "常规开放 08:00 - 22:00" }}
              </p>
            </div>
            <div class="rounded-[8px] border border-[var(--hud-blue)]/30 bg-[var(--hud-blue)]/10 p-3">
              <p class="inline-flex items-center gap-1.5 font-semibold text-[var(--hud-blue)]">
                <Bus class="h-3.5 w-3.5" /> 校车与短驳提示
              </p>
              <p class="mt-1 text-[var(--hud-ink)]/90">{{ shuttleHintText }}</p>
            </div>
            <div class="rounded-[8px] border border-[var(--hud-ok)]/30 bg-[var(--hud-ok)]/10 p-3">
              <p class="inline-flex items-center gap-1.5 font-semibold text-[var(--hud-ok)]">
                <HeartPulse class="h-3.5 w-3.5" /> 校医院就诊指南
              </p>
              <p class="mt-1 text-[var(--hud-ink)]/90">
                {{ overviewEnvelope?.data?.clinicGuide ?? "门诊与急诊安排请以校医院最新公告为准" }}
              </p>
            </div>
          </div>
        </HCard>

        <!-- Library Seats & Active Loans -->
        <HCard class="lg:col-span-2">
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <BookOpen class="h-4 w-4 text-[var(--hud-ok)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">余座总览与当前借阅</h2>
              </div>
              <HButton variant="ghost" color="default" size="sm" @click="loadLibrarySeats()">
                刷新
              </HButton>
            </div>
          </template>

          <CampusStateGate
            :loading="librarySeatsLoading"
            :error="librarySeatsError"
            :envelope="librarySeatsEnvelope"
            empty-title="登录统一认证查看图书馆余座与本人借阅清单"
            portal-label="打开图书馆空间预约"
            @retry="loadLibrarySeats()"
          >
            <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div>
                <p class="text-xs font-semibold text-[var(--hud-dim)]">各馆区余座</p>
                <p
                  v-if="(librarySeatsEnvelope?.data?.areas.length ?? 0) === 0"
                  class="mt-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3 text-xs text-[var(--hud-dim)]"
                >
                  暂无余座统计数据。
                </p>
                <ul v-else class="mt-2 space-y-2">
                  <li
                    v-for="(area, idx) in librarySeatsEnvelope?.data?.areas ?? []"
                    :key="`${area.name}-${idx}`"
                    class="flex items-center justify-between rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-2 text-xs"
                  >
                    <span class="font-medium text-[var(--hud-ink)]">
                      {{ area.campus ? `${area.campus} · ` : "" }}{{ area.name }}
                    </span>
                    <HBadge color="success" size="sm">{{ area.statusText }}</HBadge>
                  </li>
                </ul>
              </div>

              <div>
                <p class="text-xs font-semibold text-[var(--hud-dim)]">本人在借图书</p>
                <p
                  v-if="(librarySeatsEnvelope?.data?.loans.length ?? 0) === 0"
                  class="mt-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3 text-xs text-[var(--hud-dim)]"
                >
                  当前没有在借图书。
                </p>
                <ul v-else class="mt-2 space-y-2">
                  <li
                    v-for="(loan, idx) in librarySeatsEnvelope?.data?.loans ?? []"
                    :key="`${loan.title}-${idx}`"
                    class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] p-2.5 text-xs"
                  >
                    <p class="font-semibold text-[var(--hud-ink)]">{{ loan.title }}</p>
                    <p class="mt-0.5 text-[var(--hud-dim)]">
                      应还：{{ loan.dueDate ?? "待核实" }}
                      <span v-if="loan.location"> · {{ loan.location }}</span>
                    </p>
                  </li>
                </ul>
              </div>
            </div>
          </CampusStateGate>
        </HCard>
      </div>

      <!-- Card + Book Search + Service Guide & Notice Search -->
      <div class="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <HCard class="lg:col-span-4">
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <CreditCard class="h-4 w-4 text-[var(--hud-purple)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">校园一卡通</h2>
              </div>
              <HButton variant="ghost" color="default" size="sm" @click="loadCard()">
                刷新
              </HButton>
            </div>
          </template>
          <CampusStateGate
            :loading="cardLoading"
            :error="cardError"
            :envelope="cardEnvelope"
            empty-title="登录查看校园卡余额"
            portal-label="前往一卡通服务"
            @retry="loadCard()"
          >
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-5 text-[var(--hud-ink)]">
              <p class="text-xs text-[var(--hud-dim)]">当前卡内余额</p>
              <p class="mt-2 text-3xl font-semibold tracking-tight hud-tabular">
                {{ cardBalanceSummary }}
              </p>
              <p v-if="cardEnvelope?.data?.status" class="mt-2 text-xs text-[var(--hud-ok)]">
                卡状态：{{ cardEnvelope.data.status }}
              </p>
              <p v-if="cardEnvelope?.data?.summaryText" class="mt-1 text-xs text-[var(--hud-dim)]">
                {{ cardEnvelope.data.summaryText }}
              </p>
            </div>
          </CampusStateGate>
        </HCard>

        <HCard class="lg:col-span-8">
          <template #header>
            <div class="flex items-center gap-2">
              <Search class="h-4 w-4 text-[var(--hud-blue)]" />
              <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">图书馆馆藏检索（免登录直查）</h2>
            </div>
          </template>
          <form class="flex gap-2" @submit.prevent="handleBookSearch">
            <input
              v-model="bookKeyword"
              type="text"
              placeholder="输入书名、作者或关键词，例如：操作系统、线性代数..."
              class="flex-1 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
            <HButton type="submit" variant="solid" color="primary" :loading="bookSearchLoading">
              查馆藏
            </HButton>
          </form>

          <p v-if="bookSearchError" class="mt-3 text-xs text-[var(--hud-crit)]">{{ bookSearchError }}</p>
          <div v-else-if="bookResultsEnvelope" class="mt-4 space-y-2">
            <p
              v-if="(bookResultsEnvelope.data?.length ?? 0) === 0"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-5 text-center text-xs text-[var(--hud-dim)]"
            >
              未检索到匹配馆藏书目，可尝试精简关键词。
            </p>
            <div
              v-for="(book, idx) in bookResultsEnvelope.data ?? []"
              :key="`${book.title}-${idx}`"
              class="flex flex-wrap items-start justify-between gap-2 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/60 p-3 text-xs"
            >
              <div class="min-w-0 flex-1">
                <p class="font-semibold text-[var(--hud-ink)]">{{ book.title }}</p>
                <p class="mt-0.5 text-[var(--hud-dim)]">
                  {{ [book.author, book.publisher, book.callNumber].filter(Boolean).join(" · ") || "同济大学图书馆藏" }}
                </p>
              </div>
              <HBadge v-if="book.availability" color="primary" size="sm">
                {{ book.availability }}
              </HBadge>
            </div>
          </div>
        </HCard>
      </div>

      <!-- Service Guides & Campus Notices Search -->
      <div class="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <HCard>
          <template #header>
            <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">一网通办办事指南检索</h2>
          </template>
          <form class="flex gap-2" @submit.prevent="handleGuideSearch">
            <input
              v-model="guideKeyword"
              type="text"
              placeholder="例如：在读证明、成绩单、校园网、户籍..."
              class="flex-1 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
            <HButton type="submit" variant="flat" color="primary" :loading="guideSearchLoading">
              搜索指南
            </HButton>
          </form>
          <ul v-if="guideResultsEnvelope?.data?.length" class="mt-4 space-y-2">
            <li
              v-for="(guide, idx) in guideResultsEnvelope.data"
              :key="`${guide.title}-${idx}`"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/60 p-3 text-xs"
            >
              <div class="flex items-center justify-between gap-2">
                <p class="font-semibold text-[var(--hud-ink)]">{{ guide.title }}</p>
                <a
                  v-if="guide.url"
                  :href="guide.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-[var(--hud-blue)] hover:underline"
                >
                  办理入口
                </a>
              </div>
              <p v-if="guide.summary" class="mt-1 text-[var(--hud-dim)]">{{ guide.summary }}</p>
            </li>
          </ul>
        </HCard>

        <HCard>
          <template #header>
            <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">同济公开通知即时检索</h2>
          </template>
          <form class="flex gap-2" @submit.prevent="handleNoticeSearch">
            <input
              v-model="noticeKeyword"
              type="text"
              placeholder="例如：选课、放假、奖学金、四六级..."
              class="flex-1 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
            <HButton type="submit" variant="flat" color="primary" :loading="noticeSearchLoading">
              搜通知
            </HButton>
          </form>
          <ul v-if="noticeResultsEnvelope?.data?.length" class="mt-4 space-y-2">
            <li
              v-for="(notice, idx) in noticeResultsEnvelope.data"
              :key="`${notice.title}-${idx}`"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/60 p-3 text-xs"
            >
              <div class="flex items-center justify-between gap-2">
                <p class="font-semibold text-[var(--hud-ink)]">{{ notice.title }}</p>
                <span v-if="notice.publishedAt" class="text-[11px] text-[var(--hud-muted)] hud-tabular">
                  {{ notice.publishedAt }}
                </span>
              </div>
              <p v-if="notice.summary" class="mt-1 text-[var(--hud-dim)]">{{ notice.summary }}</p>
              <a
                v-if="notice.url"
                :href="notice.url"
                target="_blank"
                rel="noopener noreferrer"
                class="mt-1.5 inline-flex items-center gap-1 text-[var(--hud-blue)] hover:underline"
              >
                阅读原文 <ExternalLink class="h-3 w-3" />
              </a>
            </li>
          </ul>
        </HCard>
      </div>
    </div>

    <!-- TAB 4: 评课与百科 (YourTJ Browserless Community) -->
    <div v-else-if="activeTab === 'yourtj'" class="space-y-6">
      <div
        class="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[var(--hud-warn)]/35 bg-[var(--hud-warn)]/10 px-4 py-3 text-xs text-[var(--hud-ink)]"
      >
        <div class="flex items-center gap-2">
          <HBadge color="warning" size="sm" dot>社区经验 · YourTJ</HBadge>
          <span>
            本页数据免登录直连 YourTJ 学生社区（f.yourtj.de），仅供选课与生活经验参考，不代表同济大学官方教务结论。
          </span>
        </div>
        <a
          href="https://f.yourtj.de"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 font-medium text-[var(--hud-warn)] hover:underline"
        >
          访问 YourTJ <ExternalLink class="h-3 w-3" />
        </a>
      </div>

      <div class="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <!-- YourTJ Course Reviews -->
        <HCard>
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Star class="h-4 w-4 text-[var(--hud-warn)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">YourTJ 课程评价检索</h2>
              </div>
              <HBadge color="warning" size="sm">社区经验 · YourTJ</HBadge>
            </div>
          </template>

          <form class="flex gap-2" @submit.prevent="handleYourTjCourseSearch()">
            <input
              v-model="yourtjCourseKeyword"
              type="text"
              placeholder="输入课程名或教师，例如：数据结构、高数、软件工程..."
              class="flex-1 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-warn)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-warn)]/25"
            />
            <HButton type="submit" variant="solid" color="warning" :loading="yourtjCoursesLoading">
              搜评课
            </HButton>
          </form>

          <div class="mt-2.5 flex flex-wrap gap-1.5">
            <HChip
              v-for="sample in ['数据结构', '操作系统', '体育', '通识']"
              :key="sample"
              color="warning"
              @click="handleYourTjCourseSearch(sample)"
            >
              {{ sample }}
            </HChip>
          </div>

          <p v-if="yourtjCoursesError" class="mt-3 text-xs text-[var(--hud-crit)]">{{ yourtjCoursesError }}</p>
          <div v-else-if="yourtjCoursesEnvelope" class="mt-4 space-y-2.5">
            <p
              v-if="yourtjCoursesEnvelope.notice"
              class="text-[11px] text-[var(--hud-warn)]"
            >
              {{ yourtjCoursesEnvelope.notice }}
            </p>
            <p
              v-if="(yourtjCoursesEnvelope.data?.length ?? 0) === 0"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-6 text-center text-xs text-[var(--hud-dim)]"
            >
              暂无匹配的 YourTJ 评课条目。
            </p>
            <div
              v-for="(course, idx) in yourtjCoursesEnvelope.data ?? []"
              :key="`${course.title}-${idx}`"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/65 p-3.5 text-xs"
            >
              <div class="flex items-start justify-between gap-2">
                <div>
                  <p class="font-semibold text-[var(--hud-ink)]">{{ course.title }}</p>
                  <p class="mt-0.5 text-[var(--hud-dim)]">
                    {{ [course.teacher, course.department, course.code].filter(Boolean).join(" · ") }}
                  </p>
                </div>
                <div class="flex items-center gap-1.5">
                  <HBadge v-if="course.rating" color="warning" size="sm">
                    评分 {{ course.rating }}
                  </HBadge>
                  <HBadge v-if="course.reviewCount !== null" color="default" size="sm">
                    {{ course.reviewCount }} 条评价
                  </HBadge>
                </div>
              </div>
              <p v-if="course.summary" class="mt-2 text-[var(--hud-dim)] leading-relaxed">
                {{ course.summary }}
              </p>
              <div class="mt-2 flex items-center justify-between">
                <HBadge color="default" size="sm">社区经验 · YourTJ</HBadge>
                <a
                  v-if="course.url"
                  :href="course.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-[var(--hud-warn)] hover:underline"
                >
                  查看社区原帖
                </a>
              </div>
            </div>
          </div>
        </HCard>

        <!-- YourTJ Campus Wiki -->
        <HCard>
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <BookOpen class="h-4 w-4 text-[var(--hud-dim)]" />
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">YourTJ 校园生存百科</h2>
              </div>
              <HBadge color="warning" size="sm">社区经验 · YourTJ</HBadge>
            </div>
          </template>

          <form class="flex gap-2" @submit.prevent="handleYourTjWikiSearch()">
            <input
              v-model="yourtjWikiKeyword"
              type="text"
              placeholder="输入生活攻略关键词，例如：宿舍、嘉定交通、选课攻略..."
              class="flex-1 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
            <HButton type="submit" variant="solid" color="default" :loading="yourtjWikiLoading">
              搜百科
            </HButton>
          </form>

          <div class="mt-2.5 flex flex-wrap gap-1.5">
            <HChip
              v-for="sample in ['嘉定', '选课', '食堂', '校园网']"
              :key="sample"
              color="default"
              @click="handleYourTjWikiSearch(sample)"
            >
              {{ sample }}
            </HChip>
          </div>

          <p v-if="yourtjWikiError" class="mt-3 text-xs text-[var(--hud-crit)]">{{ yourtjWikiError }}</p>
          <div v-else-if="yourtjWikiEnvelope" class="mt-4 space-y-2.5">
            <p
              v-if="(yourtjWikiEnvelope.data?.length ?? 0) === 0"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-6 text-center text-xs text-[var(--hud-dim)]"
            >
              暂无匹配的校园百科词条。
            </p>
            <div
              v-for="(wiki, idx) in yourtjWikiEnvelope.data ?? []"
              :key="`${wiki.title}-${idx}`"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/65 p-3.5 text-xs"
            >
              <div class="flex items-start justify-between gap-2">
                <p class="font-semibold text-[var(--hud-ink)]">{{ wiki.title }}</p>
                <HBadge v-if="wiki.category" color="default" size="sm">{{ wiki.category }}</HBadge>
              </div>
              <p v-if="wiki.snippet" class="mt-1.5 text-[var(--hud-dim)] leading-relaxed">
                {{ wiki.snippet }}
              </p>
              <div class="mt-2 flex items-center justify-between">
                <HBadge color="warning" size="sm">社区经验 · YourTJ</HBadge>
                <a
                  v-if="wiki.url"
                  :href="wiki.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-[var(--hud-dim)] hover:text-[var(--hud-blue)] hover:underline"
                >
                  阅读百科原文
                </a>
              </div>
            </div>
          </div>
        </HCard>
      </div>

      <CourseDecisionExplorer @ask-assistant="handleQuickAsk" />
    </div>

    <!-- TAB 5: 校内讲座与公告 (DES-04 Verified Public Entries) -->
    <div v-else-if="activeTab === 'announcements'" class="space-y-5">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex flex-wrap items-center gap-1.5">
          <HChip :selected="selectedScene === 'all'" @click="selectedScene = 'all'">
            全部场景
          </HChip>
          <HChip
            v-for="scene in SCENE_CODES"
            :key="scene"
            :selected="selectedScene === scene"
            @click="selectedScene = scene"
          >
            {{ SCENE_LABELS[scene] }}
          </HChip>
        </div>
        <HButton variant="bordered" color="default" size="sm" @click="loadPublicEntries()">
          <RefreshCw class="h-3.5 w-3.5" />
          刷新公告
        </HButton>
      </div>

      <div v-if="publicEntriesLoading" class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <HCard v-for="n in 4" :key="n">
          <HSkeleton :lines="3" />
        </HCard>
      </div>

      <HCard v-else-if="publicEntriesError" tone="subtle">
        <p class="text-[13px] text-[var(--hud-crit)]">{{ publicEntriesError }}</p>
      </HCard>

      <HCard v-else-if="publicEntries.length === 0" tone="subtle">
        <p class="py-8 text-center text-[13px] text-[var(--hud-dim)]">
          当前筛选场景下暂无已发布的公开公告与讲座。
        </p>
      </HCard>

      <div v-else class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <HCard v-for="item in publicEntries" :key="item.entryId" hoverable>
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <HBadge color="primary" size="sm">{{ SCENE_LABELS[item.scene] }}</HBadge>
              <HBadge
                v-if="item.kind === 'pending_change'"
                color="warning"
                size="sm"
                dot
              >
                {{ item.pendingFields.includes("location") ? "地点待核实" : "信息待核实" }}
              </HBadge>
              <HBadge v-else color="success" size="sm" dot>已核实发布</HBadge>
            </div>
            <span v-if="item.publishedAt" class="text-[11px] text-[var(--hud-muted)] hud-tabular">
              发布于 {{ item.publishedAt.slice(0, 10) }}
            </span>
          </div>

          <h3 class="mt-3 text-[15px] font-semibold tracking-tight text-[var(--hud-ink)]">
            {{ item.title }}
          </h3>

          <div class="mt-3 space-y-1.5 text-xs text-[var(--hud-dim)]">
            <p v-if="item.confirmedTime" class="flex items-center gap-1.5">
              <Clock class="h-3.5 w-3.5 text-[var(--hud-muted)]" />
              <span>已确认时间：{{ item.confirmedTime }}</span>
            </p>
            <p
              v-if="item.kind === 'published' && item.confirmedLocation"
              class="flex items-center gap-1.5"
            >
              <MapPin class="h-3.5 w-3.5 text-[var(--hud-muted)]" />
              <span>已确认地点：{{ item.confirmedLocation }}</span>
            </p>
            <div
              v-else-if="item.kind === 'pending_change'"
              class="mt-2 rounded-[8px] border border-[var(--hud-warn)]/35 bg-[var(--hud-warn)]/12 px-3 py-2 text-[var(--hud-warn)]"
            >
              {{ item.pendingNotice }}
            </div>
          </div>

          <template #footer>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <a
                :href="item.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 text-xs font-medium text-[var(--hud-dim)] hover:text-[var(--hud-blue)]"
              >
                查看原公告
                <ExternalLink class="h-3.5 w-3.5" />
              </a>
              <HButton
                variant="flat"
                color="primary"
                size="sm"
                @click="jumpToAssistant(`关于「${item.title}」的最新时间、地点与注意事项是什么？`)"
              >
                <MessageSquareText class="h-3.5 w-3.5" />
                就此公告问助手
              </HButton>
            </div>
          </template>
        </HCard>
      </div>
    </div>
  </section>
</template>
