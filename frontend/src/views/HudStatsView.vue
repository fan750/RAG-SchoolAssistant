<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";

import {
  fetchCommunityTrends, fetchSemesterWorkload, fetchTermMilestones,
  type CommunityWindow, type SemesterWorkload, type TermMilestones,
} from "../api/campusStats";
import {
  createFallbackStudentBoard, fetchStudentBoard, useStudentPrefs,
  type StudentBoardData, type StudentBoardRefresh,
} from "../api/studentBoard";
import CommunityPulse from "../components/stats/CommunityPulse.vue";
import DeadlineWindows from "../components/stats/DeadlineWindows.vue";
import WorkloadChart from "../components/stats/SemesterWorkload.vue";
import TermTimeline from "../components/stats/TermTimeline.vue";
import WeekComparison from "../components/stats/WeekComparison.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { vSlidingPill } from "../composables/useSlidingIndicator";
import { useStudentBoardRefresh } from "../composables/useStudentBoardRefresh";

const { prefs } = useStudentPrefs();
const auth = useAuthStore();
const controller = new AbortController();
const { signal } = controller;
const tabs = { overview: "总览", gaps: "近期空档", changes: "课表变化" } as const;
const tab = ref<keyof typeof tabs>("overview");
const current = ref(createFallbackStudentBoard());
const next = ref<StudentBoardData | null>(null);
const loaded = ref(false);
const failed = ref(false);
const busy = ref(false);
const term = ref<TermMilestones | null>(null);
const termBusy = ref(false);
const workload = ref<SemesterWorkload | null>(null);
const workloadFailed = ref(false);
const trends = ref<{ windows: readonly CommunityWindow[]; fetchedAt: string } | null>(null);
const communityBusy = ref(false);
const communityFailed = ref(false);
const signedIn = computed(() => loaded.value && (current.value.isDemoData ||
  current.value.authState.tongjiConnected || current.value.authState.authenticated));
const liveBoard = computed(() => {
  const other = tab.value !== "overview" && next.value?.sources?.jw;
  return other
    ? { ...current.value, sources: { ...current.value.sources, next: other } }
    : current.value;
});
const { refresh, invalidate, now } = useStudentBoardRefresh({ board: liveBoard, load: loadPersonal });
const shanghaiDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });
const today = computed(() => shanghaiDate.format(now.value));

async function loadPersonal(source?: StudentBoardRefresh) {
  const demo = prefs.value.demoMode;
  const version = auth.authVersion.value;
  const isCurrent = () => !signal.aborted && demo === prefs.value.demoMode && version === auth.authVersion.value;
  const overview = tab.value === "overview";
  // The workload endpoint refreshes the same cached timetable and Canvas sources.
  const result = await fetchStudentBoard({ week: "this", demo, ...(!overview && source && { refresh: source }) }, { signal });
  if (!isCurrent()) return;
  failed.value = !result.ok;
  if (!result.ok) return;
  current.value = result.value;
  loaded.value = true;
  auth.setTimetableWeek(result.value.weekTimetable);
  if (!signedIn.value) {
    next.value = null;
    workload.value = null;
    tab.value = "overview";
    return;
  }
  if (overview || (tab.value === "gaps" && (source === "all" || !workload.value))) {
    const report = await fetchSemesterWorkload(current.value.isDemoData, source === "all", { signal }).catch(() => null);
    if (!isCurrent()) return;
    workloadFailed.value = !report?.ok;
    if (report?.ok) workload.value = report.value;
    if (overview) return;
  }
  // The next timetable shares the same Canvas feed. Refresh only its teaching source.
  const following = await fetchStudentBoard({ week: "next", demo, ...(source && { refresh: "jw" }) }, { signal });
  if (!isCurrent()) return;
  next.value = following.ok ? following.value : null;
}

async function loadCalendar() {
  termBusy.value = true;
  const result = await fetchTermMilestones({ signal }).catch(() => null);
  if (signal.aborted) return;
  termBusy.value = false;
  const data = result?.ok ? result.value : null;
  term.value = data?.startDate && data.endDate && (data.status === "ok" || data.status === "partial") && data.startDate <= today.value && today.value <= data.endDate
    ? data : null;
}

async function loadCommunity(force = false) {
  if (communityBusy.value) return;
  communityBusy.value = true;
  const result = await fetchCommunityTrends({ signal }, force).catch(() => null);
  if (signal.aborted) return;
  communityBusy.value = false;
  communityFailed.value = !result?.ok || !result.value.data || result.value.data.stale;
  if (result?.ok && result.value.data) {
    trends.value = { windows: result.value.data.windows, fetchedAt: result.value.fetchedAt };
  }
}

async function reload() {
  busy.value = true;
  await Promise.all([refresh("all"), loadCalendar(), loadCommunity(true)]);
  busy.value = false;
}

watch([auth.authVersion, () => prefs.value.demoMode], () => {
  loaded.value = false;
  failed.value = false;
  current.value = createFallbackStudentBoard();
  workload.value = null;
  workloadFailed.value = false;
  next.value = null;
  tab.value = "overview";
  void invalidate();
});
watch(() => tab.value === "overview", () => void invalidate());
watch(today, () => void loadCalendar(), { immediate: true });
watch(() => Math.floor(now.value.getTime() / 300_000), () => void loadCommunity(), { immediate: true });
onUnmounted(() => controller.abort());
</script>

<template>
  <section class="stats desk-view" data-testid="study-stats">
    <header class="stats-toolbar">
      <h1>校园统计</h1>
      <span v-if="current.isDemoData" class="muted">个人数据为演示</span>
      <span v-if="loaded && (failed || (tab === 'overview' && workloadFailed && workload))" class="muted" role="status">个人数据未能更新</span>
      <div v-if="signedIn" v-sliding-pill="tab" role="group" aria-label="统计视图" class="hud-seg-track ml-auto">
        <button v-for="(label, id) in tabs" :key="id" type="button"
          :class="['hud-seg-pill', { 'hud-seg-pill-active': tab === id }]"
          :aria-pressed="tab === id" @click="tab = id">{{ label }}</button>
      </div>
      <button class="sync" :class="{ 'ml-auto': !signedIn }" type="button" title="刷新统计" aria-label="刷新统计"
        :disabled="busy" @click="reload">
        <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': busy }" />
      </button>
    </header>
    <div v-show="tab !== 'changes'" class="overview" :class="{ visitor: !signedIn }">
      <TermTimeline v-if="term" :term="term" :today="today" />
      <div v-else class="desk-panel line calendar-state" role="status">
        <strong>校历</strong>
        <span>{{ termBusy ? "正在读取学期进度" : "暂未获取本学期校历" }}</span>
        <RouterLink class="ml-auto" to="/portal?tab=curriculum">考试安排 <MagpieIcon name="chev-right" :size="12" /></RouterLink>
      </div>
      <template v-if="signedIn">
        <WorkloadChart v-if="workload" v-show="tab === 'overview'" :workload="workload" :today="today" />
        <section v-else-if="tab === 'overview'" class="desk-panel stats-state" aria-label="学期课业">
          <h2>学期课业</h2>
          <div class="line" role="status">
            {{ workloadFailed ? "暂时无法获取学期课业" : "正在同步学期课业" }}
            <button v-if="workloadFailed" type="button" class="action" @click="refresh()">重试</button>
          </div>
        </section>
        <KeepAlive>
          <DeadlineWindows v-if="tab === 'gaps'" :current="current" :next="next" :now="now" :workload="workload" />
        </KeepAlive>
      </template>
      <div v-else class="desk-panel line sign-in">
        <template v-if="failed">
          暂时无法获取课表和作业
          <button type="button" class="action" @click="refresh()">重试</button>
        </template>
        <button v-else-if="loaded" type="button" class="action" data-testid="stats-login" @click="auth.loginOrManage()">
          <MagpieIcon name="lock" :size="13" />登录查看学期课业与课表变化
        </button>
        <span v-else role="status">正在读取课表和作业</span>
      </div>
      <CommunityPulse v-if="trends" v-show="tab !== 'gaps'" :windows="trends.windows" :fetched-at="trends.fetchedAt" :stale="communityFailed" />
      <section v-else v-show="tab !== 'gaps'" class="desk-panel stats-state" aria-label="YourTJ 热议" role="status">
        <h2>YourTJ 热议</h2>
        <div class="line">
          {{ communityBusy ? "正在统计社区话题" : communityFailed ? "暂时无法获取社区趋势" : "暂无社区趋势" }}
          <button v-if="!communityBusy" type="button" class="action" @click="loadCommunity(true)">重新加载</button>
        </div>
      </section>
    </div>
    <KeepAlive v-if="signedIn">
      <WeekComparison v-if="tab === 'changes'" :current="current" :next="next" />
    </KeepAlive>
  </section>
</template>

<style scoped>
.stats {
  --pad: 16px;
  --gap: 10px;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  min-width: 0;
  padding: 6px 18px 12px;
  gap: var(--gap);
  color: var(--foreground);
  container: stats / inline-size;
  font-size: 13px;
}
.stats-toolbar, .line, .action, .sync, .line a { display: flex; align-items: center; gap: 10px; }
.stats-toolbar { min-height: 32px; flex-shrink: 0; }
h1 { font-weight: 630; font-size: 17px; letter-spacing: -.02em; }
h2 { font-weight: 610; font-size: 15px; }
.line, .muted { color: var(--muted); font-size: 12px; }
.line strong { font-size: 14px; font-weight: 600; color: var(--foreground); }
.calendar-state { padding: 0 var(--pad); }
.line a { gap: 4px; }
.sign-in { justify-content: center; }
.action, .sync {
  justify-content: center;
  border-radius: 7px;
  gap: 6px;
  padding: 0 11px;
  height: 30px;
  cursor: pointer;
  color: var(--hud-ink-2);
  transition: background .16s var(--hud-ease-island), transform .14s var(--hud-ease-island);
}
.action { background: var(--hud-pill); }
.sync { width: 30px; padding: 0; }
.sync:hover, .action:hover { background: var(--hud-pill-hover); color: var(--foreground); }
.sync:active { transform: scale(.9); }
.action:active { transform: scale(.96); }
.stats :is(button,a):focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.overview {
  display: grid;
  flex: 1;
  min-height: 0;
  overflow: auto;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: clamp(76px,10vh,94px) minmax(214px,.96fr) minmax(210px,1.04fr);
  gap: var(--gap);
  overscroll-behavior: contain;
}
.overview.visitor { grid-template-rows: clamp(76px,10vh,94px) 52px minmax(210px,1fr); }
.stats-state { display: flex; flex-direction: column; padding: var(--pad); }
.stats-state .line { flex: 1; justify-content: center; }
@media (max-width: 1150px), (max-height: 735px) {
  .stats { --pad: 13px; padding: 6px 14px 12px; }
}
@container stats (width < 680px) {
  .overview, .overview.visitor { grid-template-rows: auto auto auto; }
  .sign-in, .calendar-state { min-height: 48px; }
}
@media (prefers-reduced-motion: no-preference) {
  .overview, .stats :deep(.week-comparison) { animation: hud-content-in 220ms var(--hud-ease-island); }
}
@media (prefers-reduced-motion: reduce) {
  .stats *, .stats *::before, .stats *::after { transition: none !important; animation: none !important; }
}
</style>
