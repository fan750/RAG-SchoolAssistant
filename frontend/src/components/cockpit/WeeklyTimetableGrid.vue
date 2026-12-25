<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  AlertTriangle,
  Calendar,
  Clock,
  ExternalLink,
  Lock,
  MapPin,
  RefreshCw,
  Sparkles,
  Timer,
} from "lucide-vue-next";

import {
  type DeadlineUrgency,
  type TongjiCampus,
  type WeekDigestCourse,
  type WeekDigestData,
  type WeekDigestDay,
  type WeekDigestDeadline,
  fetchWeekDigest,
} from "../../api/campus_deep";
import { type CampusServiceEnvelope, formatCampusStatusLabel } from "../../types/domain";
import HBadge, { type BadgeColor } from "../ui/HBadge.vue";
import HButton from "../ui/HButton.vue";
import HCard from "../ui/HCard.vue";
import HChip from "../ui/HChip.vue";
import HSkeleton from "../ui/HSkeleton.vue";
import HTabs, { type TabItem } from "../ui/HTabs.vue";

const props = withDefaults(
  defineProps<{
    authenticated: boolean;
    autoLoad?: boolean;
  }>(),
  {
    autoLoad: true,
  },
);

const emit = defineEmits<{
  "ask-assistant": [question: string, contextLabel: string];
  "request-login": [];
}>();

const SECTIONS = [
  { num: 1, start: "08:00" },
  { num: 2, start: "08:55" },
  { num: 3, start: "10:00" },
  { num: 4, start: "10:55" },
  { num: 5, start: "13:30" },
  { num: 6, start: "14:25" },
  { num: 7, start: "15:30" },
  { num: 8, start: "16:25" },
  { num: 9, start: "17:20" },
  { num: 10, start: "19:00" },
  { num: 11, start: "19:55" },
  { num: 12, start: "20:50" },
] as const;

const WEEKDAY_SPECS = [
  { weekday: 1, label: "周一" },
  { weekday: 2, label: "周二" },
  { weekday: 3, label: "周三" },
  { weekday: 4, label: "周四" },
  { weekday: 5, label: "周五" },
  { weekday: 6, label: "周六" },
  { weekday: 7, label: "周日" },
] as const;

const CAMPUS_LEGEND: readonly TongjiCampus[] = ["四平", "嘉定", "彰武", "沪西"];

const controller = new AbortController();
const activeView = ref<"grid" | "deadlines">("grid");
const urgencyFilter = ref<"all" | DeadlineUrgency>("all");
const loading = ref(false);
const error = ref<string | null>(null);
const envelope = ref<CampusServiceEnvelope<WeekDigestData> | null>(null);

function campusBadgeColor(campus: TongjiCampus): BadgeColor {
  switch (campus) {
    case "四平":
      return "primary";
    case "嘉定":
      return "secondary";
    case "彰武":
      return "success";
    case "沪西":
      return "warning";
    case "未知":
      return "default";
    default: {
      const _exhaustive: never = campus;
      return _exhaustive;
    }
  }
}

function campusBlockClasses(campus: TongjiCampus): string {
  switch (campus) {
    case "四平":
      return "border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/12 text-[var(--hud-ink)] hover:border-[var(--hud-blue,#0a84ff)]/55 hover:bg-[var(--hud-blue,#0a84ff)]/18";
    case "嘉定":
      return "border-[var(--hud-purple,#b699eb)]/30 bg-[var(--hud-purple,#b699eb)]/12 text-[var(--hud-ink)] hover:border-[var(--hud-purple,#b699eb)]/55 hover:bg-[var(--hud-purple,#b699eb)]/18";
    case "彰武":
      return "border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/12 text-[var(--hud-ink)] hover:border-[var(--hud-ok,#3ddc84)]/55 hover:bg-[var(--hud-ok,#3ddc84)]/18";
    case "沪西":
      return "border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/12 text-[var(--hud-ink)] hover:border-[var(--hud-warn,#ffd23f)]/55 hover:bg-[var(--hud-warn,#ffd23f)]/18";
    case "未知":
      return "border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-ink)] hover:border-[var(--hud-dim)]/50 hover:bg-[var(--hud-card-hover)]";
    default: {
      const _exhaustive: never = campus;
      return _exhaustive;
    }
  }
}

function urgencyBadgeColor(urgency: DeadlineUrgency): BadgeColor {
  switch (urgency) {
    case "critical":
      return "danger";
    case "high":
      return "warning";
    case "medium":
      return "primary";
    case "low":
      return "success";
    default: {
      const _exhaustive: never = urgency;
      return _exhaustive;
    }
  }
}

function urgencyLabel(urgency: DeadlineUrgency): string {
  switch (urgency) {
    case "critical":
      return "紧急 · 24h内";
    case "high":
      return "高优先 · 48h内";
    case "medium":
      return "本周常规";
    case "low":
      return "时间充裕";
    default: {
      const _exhaustive: never = urgency;
      return _exhaustive;
    }
  }
}

function urgencyPriority(urgency: DeadlineUrgency): number {
  switch (urgency) {
    case "critical":
      return 0;
    case "high":
      return 1;
    case "medium":
      return 2;
    case "low":
      return 3;
    default: {
      const _exhaustive: never = urgency;
      return _exhaustive;
    }
  }
}

function formatHoursRemaining(hours: number | null): string | null {
  if (hours === null) return null;
  if (hours < 0) return "已逾期";
  if (hours < 1) return "不足 1 小时";
  if (hours < 24) return `剩余 ${Math.round(hours)} 小时`;
  const days = Math.floor(hours / 24);
  const remHours = Math.round(hours % 24);
  return remHours > 0 ? `剩余 ${days} 天 ${remHours} 小时` : `剩余 ${days} 天`;
}

function formatDateShort(dateText: string | null): string | null {
  if (dateText === null || dateText.trim().length === 0) return null;
  const parts = dateText.trim().split("-");
  if (parts.length === 3 && parts[1] !== undefined && parts[2] !== undefined) {
    return `${parts[1]}/${parts[2]}`;
  }
  return dateText;
}

const digestData = computed<WeekDigestData | null>(() => envelope.value?.data ?? null);

const normalizedDays = computed<readonly WeekDigestDay[]>(() => {
  const byWeekday = new Map<number, WeekDigestDay>();
  for (const day of digestData.value?.days ?? []) {
    byWeekday.set(day.weekday, day);
  }
  return WEEKDAY_SPECS.map((spec) => {
    const existing = byWeekday.get(spec.weekday);
    if (existing !== undefined) {
      return existing;
    }
    return {
      date: null,
      weekday: spec.weekday,
      weekdayLabel: spec.label,
      courses: [],
      deadlines: [],
      freeBlocks: [],
      crossCampusWarning: null,
    };
  });
});

interface PositionedCourse {
  readonly course: WeekDigestCourse;
  readonly startRow: number;
  readonly span: number;
}

function splitDayCourses(day: WeekDigestDay): {
  readonly slotted: readonly PositionedCourse[];
  readonly unslotted: readonly WeekDigestCourse[];
} {
  const slotted: PositionedCourse[] = [];
  const unslotted: WeekDigestCourse[] = [];
  for (const course of day.courses) {
    if (
      course.startSection !== null &&
      course.startSection >= 1 &&
      course.startSection <= 12
    ) {
      const startRow = Math.floor(course.startSection);
      const rawEnd =
        course.endSection !== null && course.endSection >= startRow
          ? Math.floor(course.endSection)
          : startRow;
      const clampedEnd = Math.min(12, rawEnd);
      slotted.push({
        course,
        startRow,
        span: Math.max(1, clampedEnd - startRow + 1),
      });
    } else {
      unslotted.push(course);
    }
  }
  return { slotted, unslotted };
}

interface DayLayout {
  readonly day: WeekDigestDay;
  readonly slotted: readonly PositionedCourse[];
  readonly unslotted: readonly WeekDigestCourse[];
}

const dayLayouts = computed<readonly DayLayout[]>(() =>
  normalizedDays.value.map((day) => {
    const { slotted, unslotted } = splitDayCourses(day);
    return { day, slotted, unslotted };
  }),
);

const hasUnslottedCourses = computed(() =>
  dayLayouts.value.some((layout) => layout.unslotted.length > 0),
);

const allCrossCampusWarnings = computed<readonly string[]>(() => {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const warning of digestData.value?.crossCampusWarnings ?? []) {
    if (!seen.has(warning)) {
      seen.add(warning);
      result.push(warning);
    }
  }
  for (const day of digestData.value?.days ?? []) {
    if (day.crossCampusWarning !== null && day.crossCampusWarning.length > 0) {
      const formatted = day.crossCampusWarning.includes(day.weekdayLabel)
        ? day.crossCampusWarning
        : `${day.weekdayLabel}：${day.crossCampusWarning}`;
      if (!seen.has(formatted) && !seen.has(day.crossCampusWarning)) {
        seen.add(formatted);
        result.push(formatted);
      }
    }
  }
  return result;
});

const sortedDeadlines = computed<readonly WeekDigestDeadline[]>(() => {
  const combined: WeekDigestDeadline[] = [];
  const seenKeys = new Set<string>();
  const addUnique = (item: WeekDigestDeadline): void => {
    const key = `${item.title}::${item.course ?? ""}::${item.dueAt ?? ""}`;
    if (!seenKeys.has(key)) {
      seenKeys.add(key);
      combined.push(item);
    }
  };
  for (const item of digestData.value?.urgentDeadlines ?? []) {
    addUnique(item);
  }
  for (const day of digestData.value?.days ?? []) {
    for (const item of day.deadlines) {
      addUnique(item);
    }
  }
  return combined.sort((a, b) => {
    const prioDiff = urgencyPriority(a.urgency) - urgencyPriority(b.urgency);
    if (prioDiff !== 0) return prioDiff;
    const hoursA = a.hoursRemaining ?? Number.POSITIVE_INFINITY;
    const hoursB = b.hoursRemaining ?? Number.POSITIVE_INFINITY;
    return hoursA - hoursB;
  });
});

const filteredDeadlines = computed<readonly WeekDigestDeadline[]>(() => {
  if (urgencyFilter.value === "all") {
    return sortedDeadlines.value;
  }
  return sortedDeadlines.value.filter((item) => item.urgency === urgencyFilter.value);
});

const urgentCount = computed(
  () =>
    sortedDeadlines.value.filter(
      (item) => item.urgency === "critical" || item.urgency === "high",
    ).length,
);

const campusCounts = computed<Readonly<Record<TongjiCampus, number>>>(() => {
  const counts: Record<TongjiCampus, number> = {
    四平: 0,
    嘉定: 0,
    彰武: 0,
    沪西: 0,
    未知: 0,
  };
  for (const day of digestData.value?.days ?? []) {
    for (const course of day.courses) {
      counts[course.campus] += 1;
    }
  }
  return counts;
});

interface FreeBlockEntry {
  readonly weekdayLabel: string;
  readonly block: string;
}

const freeBlockEntries = computed<readonly FreeBlockEntry[]>(() => {
  const entries: FreeBlockEntry[] = [];
  for (const day of normalizedDays.value) {
    for (const block of day.freeBlocks) {
      entries.push({ weekdayLabel: day.weekdayLabel, block });
    }
  }
  return entries;
});

const viewTabs = computed<readonly TabItem[]>(() => [
  {
    id: "grid",
    label: "本周课表矩阵",
    badge: digestData.value?.totalCourses ?? undefined,
  },
  {
    id: "deadlines",
    label: "7日截止倒计时",
    badge: sortedDeadlines.value.length || undefined,
  },
]);

function handleViewChange(nextTab: string): void {
  if (nextTab === "grid" || nextTab === "deadlines") {
    activeView.value = nextTab;
  }
}

async function loadWeekDigest(): Promise<void> {
  if (!props.authenticated) {
    return;
  }
  loading.value = true;
  error.value = null;
  try {
    const res = await fetchWeekDigest({ signal: controller.signal });
    if (res.ok) {
      envelope.value = res.value;
    } else {
      error.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      error.value = "暂未能连接后端服务获取本周课表总览。";
    }
  } finally {
    loading.value = false;
  }
}

function askAboutWeekOverview(): void {
  const totalCourses = digestData.value?.totalCourses ?? 0;
  const totalDeadlines = sortedDeadlines.value.length;
  emit(
    "ask-assistant",
    `请结合我本周的 ${totalCourses} 节课程与 ${totalDeadlines} 项即将截止的任务，帮我制定一份合理的学习与通勤时间安排建议。`,
    "本周课表总览",
  );
}

function askAboutCourse(course: WeekDigestCourse, weekdayLabel: string): void {
  const loc = course.location !== null ? `（${course.location}）` : "";
  emit(
    "ask-assistant",
    `关于我${weekdayLabel}的课程「${course.name}」${loc}，帮我查看近期作业提醒、教室路线和课程注意事项。`,
    course.name,
  );
}

function askAboutCrossCampus(): void {
  const summary = allCrossCampusWarnings.value.join("；");
  emit(
    "ask-assistant",
    `我本周有跨校区连续上课提醒（${summary}），请帮我推荐最合适的同济班车或地铁换乘方案。`,
    "跨校区通勤冲突",
  );
}

function askAboutFreeBlock(entry: FreeBlockEntry): void {
  emit(
    "ask-assistant",
    `我${entry.weekdayLabel}在 ${entry.block} 有空闲时段，请帮我推荐附近空闲自习教室或图书馆座位安排。`,
    `${entry.weekdayLabel}空闲时段`,
  );
}

function askAboutDeadline(deadline: WeekDigestDeadline): void {
  const coursePrefix = deadline.course !== null ? `「${deadline.course}」` : "";
  const dueSuffix = deadline.dueAt !== null ? `（截止：${deadline.dueAt}）` : "";
  emit(
    "ask-assistant",
    `请帮我拆解${coursePrefix}作业「${deadline.title}」${dueSuffix}的完成步骤和时间规划建议。`,
    deadline.title,
  );
}

watch(
  () => props.authenticated,
  (isAuthed) => {
    if (isAuthed) {
      if (props.autoLoad) {
        void loadWeekDigest();
      }
    } else {
      envelope.value = null;
      error.value = null;
    }
  },
);

onMounted(() => {
  if (props.authenticated && props.autoLoad) {
    void loadWeekDigest();
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <HCard tone="default">
    <template #header>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <div class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-blue,#0a84ff)]">
            <Calendar class="h-4 w-4" />
          </div>
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">同济 7 日课表矩阵与截止倒计时</h2>
              <HBadge v-if="digestData?.weekLabel" color="primary" size="sm">
                {{ digestData.weekLabel }}
              </HBadge>
              <HBadge v-if="envelope" color="default" size="sm">
                {{ formatCampusStatusLabel(envelope.status) }}
              </HBadge>
            </div>
            <p class="text-[11px] text-[var(--hud-dim)]">
              周一至周日 1–12 节可视化排课 · 自动识别跨校区换乘冲突与 Canvas 7 日截止紧急度
            </p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <HTabs
            v-if="authenticated"
            :model-value="activeView"
            :items="viewTabs"
            size="sm"
            aria-label="课表矩阵与截止倒计时视图切换"
            @update:model-value="handleViewChange"
          />
          <HButton
            v-if="authenticated"
            variant="ghost"
            color="default"
            size="sm"
            :loading="loading"
            @click="loadWeekDigest()"
          >
            <RefreshCw class="h-3.5 w-3.5" />
            刷新
          </HButton>
          <HButton
            v-if="authenticated && digestData !== null"
            variant="flat"
            color="primary"
            size="sm"
            data-testid="timetable-ask-week-btn"
            @click="askAboutWeekOverview()"
          >
            <Sparkles class="h-3.5 w-3.5" />
            问助手规划本周
          </HButton>
        </div>
      </div>
    </template>

    <!-- Unauthenticated Gate: ZERO network calls fired -->
    <div
      v-if="!authenticated"
      data-testid="timetable-unauth-gate"
      class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-6 text-center"
    >
      <div class="mx-auto flex h-10 w-10 items-center justify-center rounded-[10px] bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-blue,#0a84ff)]">
        <Lock class="h-5 w-5" />
      </div>
      <h3 class="mt-3 text-[13px] font-semibold text-[var(--hud-ink)]">
        登录同济统一身份认证，解锁本周 12 节课表矩阵与 7 日截止倒计时
      </h3>
      <p class="mx-auto mt-1.5 max-w-lg text-xs text-[var(--hud-dim)]">
        比 1.tongji.edu.cn 更直观：自动按校区着色（四平蓝 / 嘉定紫 / 彰武绿 / 沪西琥珀）、标注跨校区连堂风险、提取空闲自习段并汇总 Canvas 7 日紧急截止任务。
      </p>
      <div class="mt-4 flex flex-wrap items-center justify-center gap-2">
        <HBadge color="primary" size="sm">四平蓝</HBadge>
        <HBadge color="secondary" size="sm">嘉定紫</HBadge>
        <HBadge color="success" size="sm">彰武绿</HBadge>
        <HBadge color="warning" size="sm">沪西琥珀</HBadge>
      </div>
      <div class="mt-5 flex flex-wrap items-center justify-center gap-2.5">
        <HButton
          variant="solid"
          color="primary"
          size="sm"
          data-testid="timetable-login-cta"
          @click="emit('request-login')"
        >
          连接同济统一认证
        </HButton>
        <a
          href="https://1.tongji.edu.cn/workbench"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex items-center gap-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3 py-1.5 text-xs font-medium text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)]"
        >
          打开 1.tongji.edu.cn
          <ExternalLink class="h-3.5 w-3.5" />
        </a>
      </div>
    </div>

    <!-- Loading Skeleton -->
    <div v-else-if="loading" class="space-y-4 py-2">
      <HSkeleton :lines="4" height-class="h-5" />
    </div>

    <!-- Login required / unavailable / error -->
    <div
      v-else-if="envelope?.status === 'login_required'"
      class="rounded-[10px] border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/10 p-5 text-center"
    >
      <p class="text-[13px] font-medium text-[var(--hud-ink)]">同济校务登录态已过期，请重新连接统一身份认证</p>
      <p class="mt-1 text-xs text-[var(--hud-dim)]">
        {{ envelope.notice ?? "需重新授权后同步本周课表与 Canvas 截止列表。" }}
      </p>
      <div class="mt-3">
        <HButton variant="solid" color="primary" size="sm" @click="emit('request-login')">
          重新连接认证
        </HButton>
      </div>
    </div>

    <div
      v-else-if="error !== null || envelope?.status === 'unavailable' || envelope?.status === 'unverified'"
      role="alert"
      class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-4"
    >
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="flex items-start gap-2.5">
          <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
          <div>
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">暂未能拉取本周课表与截止总览</p>
            <p class="mt-1 text-xs text-[var(--hud-dim)]">
              {{ envelope?.notice ?? error ?? "请稍后重试或前往官方门户核对。" }}
            </p>
          </div>
        </div>
        <HButton variant="bordered" color="default" size="sm" @click="loadWeekDigest()">
          <RefreshCw class="h-3.5 w-3.5" />
          重试
        </HButton>
      </div>
    </div>

    <!-- Authenticated Data Content -->
    <div v-else-if="digestData !== null" class="space-y-4">
      <!-- 7-Day Urgency Summary Bar -->
      <div
        data-testid="week-summary-bar"
        class="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-3.5 py-2.5"
      >
        <div class="flex flex-wrap items-center gap-3 text-xs">
          <span class="inline-flex items-center gap-1.5 font-semibold text-[var(--hud-ink)] hud-tabular">
            <Calendar class="h-3.5 w-3.5 text-[var(--hud-blue,#0a84ff)]" />
            本周 {{ digestData.totalCourses }} 节课
          </span>
          <span class="h-3.5 w-px bg-[var(--hud-hairline)]" aria-hidden="true" />
          <span class="inline-flex items-center gap-1.5 font-semibold text-[var(--hud-ink)] hud-tabular">
            <Timer class="h-3.5 w-3.5 text-[var(--hud-warn,#ffd23f)]" />
            7日截止 {{ digestData.totalDeadlines }} 项
            <HBadge v-if="urgentCount > 0" color="danger" size="sm">
              {{ urgentCount }} 项加急
            </HBadge>
          </span>
          <span class="h-3.5 w-px bg-[var(--hud-hairline)]" aria-hidden="true" />
          <HBadge
            v-if="allCrossCampusWarnings.length > 0"
            color="warning"
            size="sm"
            dot
          >
            {{ allCrossCampusWarnings.length }} 处跨校区换乘提醒
          </HBadge>
          <HBadge v-else color="success" size="sm" dot>无跨校区连堂冲突</HBadge>
        </div>

        <div class="flex flex-wrap items-center gap-1.5">
          <HBadge
            v-for="campus in CAMPUS_LEGEND"
            :key="campus"
            :color="campusBadgeColor(campus)"
            size="sm"
          >
            {{ campus }}
            <span v-if="campusCounts[campus] > 0" class="hud-tabular">
              {{ campusCounts[campus] }}
            </span>
          </HBadge>
        </div>
      </div>

      <!-- Cross-Campus Conflict Warning Banner -->
      <div
        v-if="allCrossCampusWarnings.length > 0"
        data-testid="cross-campus-warning-banner"
        class="rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/35 bg-[var(--hud-warn,#ffd23f)]/10 p-3.5"
      >
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="flex items-start gap-2.5">
            <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-[var(--hud-warn,#ffd23f)]" />
            <div class="space-y-1">
              <p class="text-xs font-semibold text-[var(--hud-warn,#ffd23f)]">
                检测到跨校区连续课程冲突，建议提前规划校车/地铁换乘
              </p>
              <ul class="space-y-0.5 text-xs text-[var(--hud-ink)]">
                <li v-for="(warn, idx) in allCrossCampusWarnings" :key="idx">
                  • {{ warn }}
                </li>
              </ul>
            </div>
          </div>
          <HButton
            variant="bordered"
            color="warning"
            size="sm"
            data-testid="ask-cross-campus-btn"
            @click="askAboutCrossCampus()"
          >
            <Sparkles class="h-3.5 w-3.5" />
            问助手通勤方案
          </HButton>
        </div>
      </div>

      <!-- VIEW 1: Mon-Sun x 12-Section Timetable Matrix -->
      <div v-if="activeView === 'grid'" data-testid="timetable-matrix-view" class="space-y-4">
        <div class="overflow-x-auto rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-input)]">
          <div class="min-w-[820px]">
            <!-- Header Row -->
            <div class="grid grid-cols-[4.5rem_repeat(7,minmax(0,1fr))] border-b border-[var(--hud-border)] bg-[var(--hud-sidebar)]">
              <div class="flex items-center justify-center border-r border-[var(--hud-hairline)] py-2 text-[11px] font-medium text-[var(--hud-dim)]">
                节次
              </div>
              <div
                v-for="day in normalizedDays"
                :key="day.weekday"
                class="flex flex-col items-center justify-center border-r border-[var(--hud-hairline)] px-2 py-2 last:border-r-0"
              >
                <div class="flex items-center gap-1">
                  <span class="text-xs font-semibold text-[var(--hud-ink)]">{{ day.weekdayLabel }}</span>
                  <span
                    v-if="day.crossCampusWarning !== null"
                    class="h-1.5 w-1.5 rounded-full bg-[var(--hud-warn,#ffd23f)]"
                    :title="day.crossCampusWarning"
                  />
                </div>
                <span class="text-[11px] text-[var(--hud-muted)] hud-tabular">
                  {{ formatDateShort(day.date) ?? `${day.courses.length} 节` }}
                </span>
              </div>
            </div>

            <!-- 12-Section Matrix Body -->
            <div class="grid grid-cols-[4.5rem_repeat(7,minmax(0,1fr))]">
              <!-- Left Axis: Sections 1..12 -->
              <div
                class="grid border-r border-[var(--hud-hairline)] bg-[var(--hud-sidebar)]"
                style="grid-template-rows: repeat(12, minmax(2.75rem, auto))"
              >
                <div
                  v-for="sec in SECTIONS"
                  :key="sec.num"
                  :class="[
                    'flex flex-col items-center justify-center border-b px-1 text-center',
                    sec.num === 4 || sec.num === 9
                      ? 'border-b-[var(--hud-border)]'
                      : 'border-b-[var(--hud-hairline)]',
                  ]"
                >
                  <span class="text-[11px] font-semibold text-[var(--hud-dim)] hud-tabular">
                    {{ sec.num }}
                  </span>
                  <span class="text-[10px] text-[var(--hud-muted)] hud-tabular">{{ sec.start }}</span>
                </div>
              </div>

              <!-- 7 Weekday Columns -->
              <div
                v-for="layout in dayLayouts"
                :key="`col-${layout.day.weekday}`"
                class="relative grid border-r border-[var(--hud-hairline)] last:border-r-0"
                style="grid-template-rows: repeat(12, minmax(2.75rem, auto))"
              >
                <!-- Subtle background slot guidelines -->
                <div
                  v-for="sec in SECTIONS"
                  :key="`slot-${layout.day.weekday}-${sec.num}`"
                  :style="{ gridRow: `${sec.num} / span 1`, gridColumn: '1' }"
                  :class="[
                    'border-b',
                    sec.num === 4 || sec.num === 9
                      ? 'border-b-[var(--hud-border)]'
                      : 'border-b-[var(--hud-hairline)]',
                  ]"
                />

                <!-- Positioned Course Cards -->
                <div
                  v-for="(item, idx) in layout.slotted"
                  :key="`${layout.day.weekday}-${item.course.name}-${idx}`"
                  :style="{ gridRow: `${item.startRow} / span ${item.span}`, gridColumn: '1' }"
                  :class="[
                    'z-10 m-1 flex flex-col justify-between rounded-[8px] border p-2 text-left transition-colors',
                    campusBlockClasses(item.course.campus),
                  ]"
                  data-testid="timetable-course-card"
                >
                  <div class="space-y-1">
                    <div class="flex items-start justify-between gap-1">
                      <p class="line-clamp-2 text-xs font-semibold leading-snug text-[var(--hud-ink)]">
                        {{ item.course.name }}
                      </p>
                      <HBadge :color="campusBadgeColor(item.course.campus)" size="sm">
                        {{ item.course.campus }}
                      </HBadge>
                    </div>
                    <p
                      v-if="item.course.location !== null"
                      class="flex items-center gap-1 text-[11px] text-[var(--hud-dim)]"
                    >
                      <MapPin class="h-3 w-3 shrink-0" />
                      <span class="truncate">{{ item.course.location }}</span>
                    </p>
                    <p v-if="item.course.timeRange !== null" class="text-[10px] text-[var(--hud-dim)] hud-tabular">
                      {{ item.course.timeRange }}
                    </p>
                  </div>
                  <div class="mt-1.5 flex items-center justify-between gap-1">
                    <span class="truncate text-[10px] text-[var(--hud-muted)]">
                      {{ item.course.teacher ?? "" }}
                    </span>
                    <button
                      type="button"
                      class="inline-flex shrink-0 items-center gap-0.5 rounded-[6px] border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/15 px-1.5 py-0.5 text-[10px] font-medium text-[var(--hud-blue,#0a84ff)] transition-colors hover:bg-[var(--hud-blue,#0a84ff)]/25 cursor-pointer"
                      @click="askAboutCourse(item.course, layout.day.weekdayLabel)"
                    >
                      <Sparkles class="h-2.5 w-2.5" />
                      问助手
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Unslotted Courses Fallback (courses without section bounds) -->
        <div
          v-if="hasUnslottedCourses"
          class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5"
        >
          <p class="text-xs font-semibold text-[var(--hud-dim)]">其他弹性时段课程</p>
          <div class="mt-2 flex flex-wrap gap-2">
            <template v-for="layout in dayLayouts" :key="`unslotted-${layout.day.weekday}`">
              <div
                v-for="(course, idx) in layout.unslotted"
                :key="`u-${layout.day.weekday}-${idx}`"
                class="flex items-center gap-2 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 py-1.5 text-xs"
              >
                <span class="font-medium text-[var(--hud-dim)]">{{ layout.day.weekdayLabel }}</span>
                <span class="font-semibold text-[var(--hud-ink)]">{{ course.name }}</span>
                <HBadge :color="campusBadgeColor(course.campus)" size="sm">
                  {{ course.campus }}
                </HBadge>
              </div>
            </template>
          </div>
        </div>

        <!-- Free-Block Chips Bar -->
        <div
          v-if="freeBlockEntries.length > 0"
          data-testid="free-blocks-bar"
          class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5"
        >
          <div class="flex flex-wrap items-center gap-2">
            <span class="inline-flex items-center gap-1 text-xs font-medium text-[var(--hud-dim)]">
              <Clock class="h-3.5 w-3.5 text-[var(--hud-ok,#3ddc84)]" />
              本周空闲自习段（点击问助手找空教室）：
            </span>
            <HChip
              v-for="(entry, idx) in freeBlockEntries"
              :key="`${entry.weekdayLabel}-${entry.block}-${idx}`"
              data-testid="free-block-chip"
              @click="askAboutFreeBlock(entry)"
            >
              {{ entry.weekdayLabel }} · {{ entry.block }}
            </HChip>
          </div>
        </div>
      </div>

      <!-- VIEW 2: 7-Day Urgency-Sorted Deadlines -->
      <div v-else data-testid="timetable-deadlines-view" class="space-y-4">
        <div class="flex flex-wrap items-center gap-2">
          <HChip
            :selected="urgencyFilter === 'all'"
            @click="urgencyFilter = 'all'"
          >
            全部 ({{ sortedDeadlines.length }})
          </HChip>
          <HChip
            :selected="urgencyFilter === 'critical'"
            color="warning"
            @click="urgencyFilter = 'critical'"
          >
            紧急 24h
          </HChip>
          <HChip
            :selected="urgencyFilter === 'high'"
            color="warning"
            @click="urgencyFilter = 'high'"
          >
            高优先 48h
          </HChip>
          <HChip
            :selected="urgencyFilter === 'medium'"
            @click="urgencyFilter = 'medium'"
          >
            本周常规
          </HChip>
          <HChip
            :selected="urgencyFilter === 'low'"
            color="secondary"
            @click="urgencyFilter = 'low'"
          >
            时间充裕
          </HChip>
        </div>

        <p
          v-if="filteredDeadlines.length === 0"
          class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-6 text-center text-xs text-[var(--hud-dim)]"
        >
          当前筛选下暂无 7 日内到期的作业或截止事项。
        </p>

        <ul
          v-else
          class="overflow-hidden rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] divide-y divide-[var(--hud-hairline)]"
        >
          <li
            v-for="(deadline, idx) in filteredDeadlines"
            :key="`${deadline.title}-${idx}`"
            data-testid="deadline-row"
            class="flex flex-wrap items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-[var(--hud-card-hover)]"
          >
            <div class="min-w-0 space-y-1">
              <div class="flex flex-wrap items-center gap-2">
                <HBadge :color="urgencyBadgeColor(deadline.urgency)" size="sm" dot>
                  {{ urgencyLabel(deadline.urgency) }}
                </HBadge>
                <span
                  v-if="formatHoursRemaining(deadline.hoursRemaining) !== null"
                  class="text-xs font-medium text-[var(--hud-dim)] hud-tabular"
                >
                  {{ formatHoursRemaining(deadline.hoursRemaining) }}
                </span>
              </div>
              <p class="text-[13px] font-semibold text-[var(--hud-ink)]">{{ deadline.title }}</p>
              <p class="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-[var(--hud-dim)]">
                <span v-if="deadline.course !== null">{{ deadline.course }}</span>
                <span v-if="deadline.dueAt !== null" class="hud-tabular">
                  截止：{{ deadline.dueAt }}
                </span>
              </p>
            </div>
            <HButton
              variant="flat"
              color="primary"
              size="sm"
              data-testid="deadline-ask-btn"
              @click="askAboutDeadline(deadline)"
            >
              <Sparkles class="h-3.5 w-3.5" />
              问助手拆解任务
            </HButton>
          </li>
        </ul>
      </div>
    </div>

    <div
      v-else
      class="rounded-[10px] border border-dashed border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-4 py-6 text-center"
    >
      <p class="text-xs text-[var(--hud-dim)]">点击加载本周 7 日课表矩阵与 Canvas 截止提醒。</p>
      <div class="mt-3">
        <HButton variant="bordered" color="primary" size="sm" @click="loadWeekDigest()">
          <RefreshCw class="h-3.5 w-3.5" />
          立即同步本周课表
        </HButton>
      </div>
    </div>
  </HCard>
</template>
