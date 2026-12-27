<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";

import {
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
  type StudentBoardRefresh,
  type TimetableWeekMode,
} from "../api/studentBoard";
import StudyOccupancy from "../components/stats/StudyOccupancy.vue";
import HudMicroBars from "../components/ui/HudMicroBars.vue";
import FeedPager from "../components/ui/FeedPager.vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { vSlidingPill } from "../composables/useSlidingIndicator";
import { useListPages } from "../composables/useListPages";
import { useStudentBoardRefresh } from "../composables/useStudentBoardRefresh";
import { summarizeDeadlines, summarizeWeek } from "../utils/studyWeek";
import { TONGJI_SECTIONS } from "../utils/timetable";

const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const dateLabel = new Intl.DateTimeFormat("zh-CN", { month: "long", day: "numeric", timeZone: "Asia/Shanghai" });
const dueLabel = new Intl.DateTimeFormat("zh-CN", {
  month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Shanghai",
});
const { prefs } = useStudentPrefs();
const auth = useAuthStore();
const board = ref(createFallbackStudentBoard());
const requestedWeek = ref<TimetableWeekMode>("this");
const selectedDay = ref<number>();
const chartMode = ref<"slots" | "days">("slots");
const controller = new AbortController();
const ready = ref(false);
const failed = ref(false);
const refreshing = ref(false);
const { refresh, invalidate, now } = useStudentBoardRefresh({ board, load });

const timetable = computed(() => board.value.weekTimetable);
const canvas = computed(() => board.value.canvasTodos);
const week = computed(() => summarizeWeek(board.value));
const deadlines = computed(() => summarizeDeadlines(canvas.value, now.value));
const loads = computed(() => week.value.courseLoads);
const tasks = computed(() => [...deadlines.value.upcoming, ...deadlines.value.unknown]);
const { list: loadList, page: loadPage, start: loadStart, size: loadSize } =
  useListPages(computed(() => loads.value.length), 30, 7);
const { list: taskList, page: taskPage, start: taskStart, size: taskSize } =
  useListPages(computed(() => tasks.value.length), 46, 5);
const shownCourses = computed(() => loads.value.slice(loadStart.value, loadStart.value + loadSize.value));
const shownTasks = computed(() => tasks.value.slice(taskStart.value, taskStart.value + taskSize.value));
watch(() => week.value.weekStart, () => { loadPage.value = 1; });
const signedOut = computed(() => ready.value && !board.value.isDemoData &&
  !board.value.authState.tongjiConnected && !board.value.authState.authenticated &&
  board.value.currentOrNextClass.state === "auth_required");
const weekBusy = computed(() => requestedWeek.value !== timetable.value.weekMode || board.value.sources?.jw?.refreshing);
const courseStatus = computed(() => {
  const source = board.value.sources?.jw?.status;
  if (source) return source;
  if (timetable.value.courses.length || board.value.isDemoData || timetable.value.weekMode === "next") return "ok";
  return board.value.currentOrNextClass.state;
});
const weekMessage = computed(() => {
  if (timetable.value.courses.length) return "";
  if (weekBusy.value || courseStatus.value === "syncing") return "正在同步课表";
  if (["login_required", "auth_required"].includes(courseStatus.value)) return "登录后查看课表";
  if (!["ok", "done_today"].includes(courseStatus.value)) return "课表暂未同步";
  return timetable.value.weekMode === "this" ? "本周没有排课" : "下周没有排课";
});
const canvasMessage = computed(() => {
  if (canvas.value.status === "login_required") return "登录后查看作业";
  if (canvas.value.status === "syncing") return "正在同步 Canvas";
  if (!["ok", "partial", "stale"].includes(canvas.value.status)) return "Canvas 暂未同步";
  if (deadlines.value.upcoming.length || deadlines.value.unknown.length) return "";
  if (canvas.value.status !== "ok") return "部分课程暂未同步";
  if (canvas.value.items.some(item => !item.submitted && !item.dueAt)) return "有作业尚未定下截止时间";
  return "未来 7 天没有待交作业";
});
const day = computed(() => {
  const { days } = week.value;
  if (selectedDay.value !== undefined) return days[selectedDay.value - 1];
  const first = timetable.value.weekMode === "this" ? timetable.value.todayWeekday : 1;
  return days.find(d => d.weekday >= first && d.sections) ?? days.find(d => d.sections) ?? days[0];
});
const freeCounts = computed(() => week.value.days.map(d => d.free.length));
const busyDay = computed(() => week.value.days.reduce((most, d) => d.sections > most.sections ? d : most));
const periods = computed(() => {
  const buckets = [
    { label: "上午", color: "var(--desk-mint)", count: 0 },
    { label: "下午", color: "var(--desk-blue)", count: 0 },
    { label: "晚上", color: "var(--desk-violet)", count: 0 },
  ];
  for (const d of week.value.days) {
    for (const { section } of TONGJI_SECTIONS) {
      if (d.courses.some(c => c.startSection <= section && c.endSection >= section)) {
        buckets[Math.floor((section - 1) / 4)]!.count++;
      }
    }
  }
  let offset = 0;
  return buckets.map(bucket => {
    const percent = bucket.count / week.value.sectionCount * 100;
    const segment = { ...bucket, percent, offset };
    offset += percent;
    return segment;
  });
});
const peak = computed(() => Math.max(...week.value.days.map(d => d.sections), 1));
const range = computed(() => {
  const start = week.value.weekStart;
  const end = week.value.days[6]!.date;
  return dateLabel.format(Date.parse(start)) + " – " +
    (start.slice(0, 7) === end.slice(0, 7) ? Number(end.slice(-2)) + "日" : dateLabel.format(Date.parse(end)));
});

async function load(source?: StudentBoardRefresh): Promise<void> {
  const week = requestedWeek.value;
  const demo = prefs.value.demoMode;
  const version = auth.authVersion.value;
  refreshing.value = !!source;
  const result = await fetchStudentBoard({ week, demo, ...(source && { refresh: source }) }, { signal: controller.signal });
  refreshing.value = false;
  if (controller.signal.aborted || week !== requestedWeek.value || demo !== prefs.value.demoMode ||
      version !== auth.authVersion.value) return;
  failed.value = !result.ok;
  if (!result.ok) {
    requestedWeek.value = timetable.value.weekMode;
    return;
  }
  if (timetable.value.weekMode !== result.value.weekTimetable.weekMode) selectedDay.value = undefined;
  board.value = result.value;
  auth.setTimetableWeek(result.value.weekTimetable);
  ready.value = true;
}

watch(requestedWeek, () => void invalidate());
watch([auth.authVersion, () => prefs.value.demoMode], () => {
  ready.value = false;
  selectedDay.value = undefined;
  void invalidate();
});
onUnmounted(() => controller.abort());

function courseLink(course: string) {
  return { path: "/workbench", query: { week: timetable.value.weekMode, course } };
}

function sectionTime(from: number, to: number): string {
  return TONGJI_SECTIONS[from - 1]!.startTime + "–" + TONGJI_SECTIONS[to - 1]!.endTime;
}
</script>

<template>
  <section class="study desk-view" data-testid="study-stats">
    <header class="study-toolbar">
      <h1>学习统计</h1>
      <span v-if="board.isDemoData" class="muted">演示数据</span>
      <span v-if="failed && ready" role="status" class="muted">未能更新，显示上次结果</span>
      <span class="spacer" />
      <template v-if="ready && !signedOut">
        <span class="range">{{ range }}</span>
        <div v-sliding-pill="requestedWeek" class="hud-seg-track" role="group" aria-label="统计教学周">
          <button v-for="mode in (['this','next'] as const)" :key="mode" type="button"
            :aria-pressed="requestedWeek === mode" :class="['hud-seg-pill', { 'hud-seg-pill-active': requestedWeek === mode }]"
            @click="requestedWeek = mode">{{ mode === "this" ? "本周" : "下周" }}</button>
        </div>
      </template>
      <button v-if="ready && !signedOut" class="sync" type="button" aria-label="刷新课表和作业"
        title="刷新课表和作业" :disabled="refreshing" @click="refresh('all')">
        <MagpieIcon name="sync" :size="14" :class="{ 'animate-spin': refreshing || weekBusy || board.sources?.canvas?.refreshing }" />
      </button>
    </header>
    <div v-if="!ready || signedOut" class="screen-state" role="status">
      <template v-if="failed">
        暂时无法获取学习数据
        <button type="button" class="action" @click="refresh()">重新加载</button>
      </template>
      <template v-else-if="signedOut">
        <MagpieIcon name="lock" :size="24" />
        <button type="button" class="action" data-testid="stats-login" @click="auth.loginOrManage()">登录查看课表与作业</button>
      </template>
      <template v-else>正在读取课表和作业</template>
    </div>
    <div v-else class="body-scroll">
      <div class="study-grid" :class="{ 'no-week': weekMessage }">
        <div v-if="!weekMessage" class="metrics">
          <div class="desk-panel">
            <div>每周课时</div>
            <strong data-testid="stats-week-total">{{ week.sectionCount }} <small>节</small></strong>
            <span>{{ week.courseCount }} 门课 · {{ week.activeDays }} 天有课</span>
            <div class="spark"><HudMicroBars :values="week.days.map(d => d.sections)" :labels="weekdays" :active="(day?.weekday ?? 1) - 1" /></div>
          </div>
          <button class="desk-panel" type="button" @click="selectedDay = busyDay.weekday">
            <div>课最多的一天</div>
            <strong>{{ weekdays[busyDay.weekday - 1] }} <small>{{ busyDay.sections }} 节</small></strong>
            <span>{{ dateLabel.format(Date.parse(busyDay.date)) }}</span>
            <MagpieIcon name="chev-right" :size="13" class="point" />
          </button>
          <div class="desk-panel">
            <div>白天空档</div>
            <strong>{{ freeCounts.reduce((n, count) => n + count, 0) }} <small>段</small></strong>
            <span>连续 2 节及以上</span>
            <div class="spark"><HudMicroBars tone="blue" :values="freeCounts" :labels="weekdays" :active="(day?.weekday ?? 1) - 1" /></div>
          </div>
          <RouterLink class="desk-panel" to="/workbench?canvas=pending">
            <div>7 天内待交</div>
            <strong v-if="deadlines.upcoming.length || (canvas.status === 'ok' && !deadlines.unknown.length)">{{ deadlines.upcoming.length }} <small>项</small></strong>
            <strong v-else>—</strong>
            <span>{{ deadlines.unknown.length ? deadlines.unknown.length + " 项待确认" : "Canvas" }}</span>
            <div v-if="deadlines.upcoming.length" class="spark">
              <HudMicroBars tone="amber" :values="deadlines.days.map(d => d.items.length)" :labels="deadlines.days.map(d => d.date.slice(5))" />
            </div>
          </RouterLink>
        </div>
        <section v-if="weekMessage" class="surface desk-panel week-summary">
          <h2><RouterLink class="task-link" :to="{ path: '/workbench', query: { week: timetable.weekMode } }">
            周课表 <MagpieIcon name="chev-right" :size="12" />
          </RouterLink></h2>
          <span role="status">{{ weekMessage }}</span>
        </section>
        <section v-else class="surface desk-panel weekly" aria-label="每周课时" :aria-busy="weekBusy">
          <div class="chart-area">
            <div class="headline">
              <h2>上课时段</h2>
              <span v-if="courseStatus === 'stale'" class="muted">上次同步</span>
              <span v-if="courseStatus === 'partial'" class="muted">部分同步</span>
              <div v-sliding-pill="chartMode" class="hud-seg-track ml-auto" role="group" aria-label="课时视图">
                <button type="button" class="hud-seg-pill" :class="{ 'hud-seg-pill-active': chartMode === 'slots' }"
                  :aria-pressed="chartMode === 'slots'" @click="chartMode = 'slots'">按节次</button>
                <button type="button" class="hud-seg-pill" :class="{ 'hud-seg-pill-active': chartMode === 'days' }"
                  :aria-pressed="chartMode === 'days'" @click="chartMode = 'days'">按天</button>
              </div>
            </div>
            <div v-if="chartMode === 'slots'" class="slots"><StudyOccupancy :days="week.days" :selected="day?.weekday ?? 1" @select="selectedDay = $event" /></div>
            <div v-else class="chart" role="group" aria-label="按日查看课程">
              <button v-for="d in week.days" :key="d.weekday" type="button"
                :aria-label="weekdays[d.weekday - 1] + ' ' + d.sections + ' 节'"
                :data-testid="'stats-day-' + d.weekday" :aria-pressed="day?.weekday === d.weekday"
                @click="selectedDay = d.weekday">
                <span class="bar-space">
                  <span class="bar" :class="{ zero: !d.sections }"
                    :style="{ transform: 'scaleY(' + d.sections / peak + ')' }" />
                  <b :style="{ bottom: d.sections / peak * 100 + '%' }">{{ d.sections }}</b>
                </span>
                <span class="axis">{{ weekdays[d.weekday - 1] }}<small>{{ Number(d.date.slice(-2)) }}</small></span>
              </button>
            </div>
          </div>
          <div class="agenda" data-testid="stats-agenda">
            <div class="headline">
              <h2 v-if="day">{{ weekdays[day.weekday - 1] }} · {{ dateLabel.format(Date.parse(day.date)) }}</h2>
              <RouterLink class="text-link" :to="{ path: '/workbench', query: { week: timetable.weekMode } }">
                周课表 <MagpieIcon name="chev-right" :size="12" />
              </RouterLink>
            </div>
            <div v-if="day" :key="day.date" class="agenda-content scroll" aria-live="polite">
              <RouterLink v-for="course in day.courses" :key="course.id" :to="courseLink(course.id)" class="row course">
                <time>{{ course.timeRange.replace(/\s*[-–]\s*/u, '–') || sectionTime(course.startSection, course.endSection) }}</time>
                <span class="name" :title="course.courseName">{{ course.courseName }}</span>
                <span v-if="course.room" class="room" :title="course.room">{{ course.room }}</span>
              </RouterLink>
              <p v-if="!day.courses.length" class="no-class">当天没有排课</p>
              <div v-if="day.free.length && !['partial','unavailable'].includes(courseStatus)" class="breaks">
                <span>白天空档</span>
                <time v-for="slot in day.free" :key="slot.from">{{ sectionTime(slot.from, slot.to) }}</time>
              </div>
            </div>
          </div>
        </section>
        <section v-if="loads.length" class="surface desk-panel loads">
          <div class="headline">
            <h2>各科课时</h2>
            <span class="spacer" />
            <FeedPager v-if="loads.length > loadSize" v-model="loadPage" label="课程分布" compact
              :size="loadSize" :total="loads.length" />
          </div>
          <div class="split-load">
            <div class="periods">
              <div class="donut">
                <svg viewBox="0 0 100 100" aria-hidden="true">
                  <circle v-for="part in periods" :key="part.label" cx="50" cy="50" r="43" fill="none"
                    :stroke="part.color" stroke-width="12" pathLength="100" :stroke-dasharray="part.percent + ' 100'"
                    :stroke-dashoffset="-part.offset" transform="rotate(-90 50 50)" />
                </svg>
                <b>{{ week.sectionCount }} 节</b>
              </div>
              <div v-for="part in periods" :key="part.label" class="period">
                <span class="desk-dot" :style="{ color: part.color }" />
                {{ part.label }} <b>{{ part.count }} 节</b>
              </div>
            </div>
            <div ref="loadList" class="rows" :style="{ '--count': loadSize }">
            <RouterLink v-for="course in shownCourses" :key="course.courseId"
              class="row load" :to="courseLink(course.courseId)">
              <span class="name" :title="course.name">{{ course.name }}</span>
              <span class="track"><span :style="{ transform: 'scaleX(' + course.sections / loads[0]!.sections + ')' }" /></span>
              <b>{{ course.sections }} 节</b>
            </RouterLink>
            </div>
          </div>
        </section>
        <section class="surface desk-panel canvas" data-testid="stats-canvas" :class="{ quiet: !!canvasMessage }" :style="{ '--task-count': tasks.length }">
          <div class="headline">
            <h2>
              <RouterLink class="task-link" to="/workbench?canvas=pending" title="全部作业" aria-label="全部作业">
                Canvas 作业 <MagpieIcon name="chev-right" :size="12" />
              </RouterLink>
            </h2>
            <span v-if="!canvasMessage" class="muted">
              未来 7 天
            </span>
            <span v-if="canvas.status === 'partial' && !canvasMessage" class="muted">部分同步</span>
            <span v-else-if="canvas.status === 'stale' && !canvasMessage" class="muted">上次同步</span>
            <span class="spacer" />
            <FeedPager v-if="tasks.length > taskSize" v-model="taskPage" label="作业" compact
              :size="taskSize" :total="tasks.length" />
          </div>
          <div v-if="canvasMessage" class="empty" role="status">{{ canvasMessage }}</div>
          <div v-else ref="taskList" class="rows" :style="{ '--count': taskSize }">
            <RouterLink v-for="item in shownTasks" :key="item.id" class="row assignment" :data-urgency="item.submissionKnown === false ? 'unknown' : item.urgency"
              :to="{ path: '/workbench', query: { assignment: item.id } }">
              <div>
                <span class="name" :title="item.title">{{ item.title }}</span>
                <small>{{ item.courseName }}<span v-if="item.submissionKnown === false"> · 提交状态待确认</span></small>
              </div>
              <time>{{ dueLabel.format(Date.parse(item.dueAt)) }}</time>
            </RouterLink>
          </div>
        </section>
      </div>
    </div>
  </section>
</template>

<style scoped>
.study {
  --gap: 10px;
  --pad: 16px;
  --col: minmax(0, 1.51fr) minmax(340px, 1fr);
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  padding: 6px 18px 12px;
  gap: var(--gap);
  container: study / inline-size;
  color: var(--hud-ink);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.study-toolbar, .headline, .text-link, .row, .breaks { display: flex; align-items: center; }
.study-toolbar { flex: none; min-height: 32px; gap: 12px; }
h1 { font-size: 17px; letter-spacing: -.02em; font-weight: 630; }
h2 { font-size: 15px; letter-spacing: -.01em; font-weight: 610; }
.spacer { flex: 1; }
.range { color: var(--hud-ink-2); }
.sync, .action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 30px;
  border-radius: 8px;
  color: var(--hud-ink-2);
  cursor: pointer;
  transition: background .15s, transform .15s;
}
.sync { width: 30px; }
.action { padding: 0 14px; background: var(--hud-pill); }
.sync:hover, .action:hover { color: var(--foreground); background: var(--hud-pill-hover); }
.sync:active { transform: scale(.9); }
.action:active { transform: scale(.96); }
.study :is(button, a):focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
.body-scroll, .scroll { min-height: 0; flex: 1; overflow: auto; overscroll-behavior: contain; }
.study-grid {
  display: grid;
  height: 100%;
  min-height: 465px;
  grid-template-columns: var(--col);
  grid-template-rows: 86px minmax(0, 1fr) minmax(0, 1fr);
  gap: var(--gap);
}
.surface {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border-radius: 10px;
  min-width: 0;
  min-height: 0;
  padding: var(--pad);
}
.weekly {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: var(--col);
  grid-template-rows: minmax(0, 1fr);
  padding: var(--pad) 0;
  gap: var(--gap);
}
.chart-area, .agenda { position: relative; display: flex; flex-direction: column; padding: 0 var(--pad); min-width: 0; }
.agenda::before { content: ""; position: absolute; top: 0; bottom: 0; left: calc(var(--gap) * -.5); width: 1px; background: var(--hud-hairline); }
.headline { min-height: 23px; gap: 10px; flex-shrink: 0; }
.muted, .room, .text-link { font-size: 12px; color: var(--hud-dim); }
.text-link { margin-left: auto; gap: 2px; transition: color .15s; }
.text-link:hover { color: var(--foreground); }
.metrics { grid-column: 1/-1; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--gap); }
.metrics > * {
  container-type: inline-size;
  position: relative;
  display: grid;
  min-width: 0;
  align-items: center;
  padding: 9px var(--pad);
  text-align: left;
  color: var(--muted);
  font-size: 12px;
  transition: background .16s ease;
}
.metrics :is(a,button) { cursor: pointer; }
.metrics :is(a,button):hover { background: var(--default); }
.metrics strong { font-size: 21px; font-weight: 610; line-height: 1.2; color: var(--foreground); }
.metrics strong small { font-size: 13px; font-weight: 500; }
.metrics > * > span { font-size: 11.5px; }
.spark { position: absolute; width: 28%; max-width: 105px; height: 28px; right: var(--pad); top: 50%; transform: translateY(-50%); }
.point { position: absolute; top: calc(50% - 6px); right: var(--pad); }
.slots { min-height: 0; flex: 1; padding: 10px 0 0; }
.split-load { display: flex; min-height: 0; flex: 1; gap: 8%; }
.periods { display: flex; flex-direction: column; align-self: center; align-items: center; gap: 5px; width: 24%; }
.donut { position: relative; display: grid; place-items: center; width: min(100%, 15vh); aspect-ratio: 1; margin-bottom: 6px; }
.donut svg { position: absolute; inset: 0; width: 100%; height: 100%; }
.donut circle { transition: stroke-dasharray .32s var(--hud-ease-island), stroke-dashoffset .32s var(--hud-ease-island); }
.donut b { font-size: 16px; font-weight: 600; }
.period { display: flex; align-items: center; gap: 6px; width: 98px; font-size: 12px; color: var(--hud-ink-2); }
.period b { margin-left: auto; font-weight: 500; color: var(--foreground); }
@container study (max-width: 915px) { .periods { display:none; } }
@media (max-height: 690px) { .periods { display: none; } }
.chart { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); flex: 1; min-height: 0; margin: 12px -4px 0; }
.chart button { display: flex; flex-direction: column; align-items: center; gap: 10px; min-width: 0; padding-top: 22px; border-radius: 8px; cursor: pointer; color: var(--hud-dim); }
.bar-space { position: relative; display: flex; justify-content: center; width: 100%; flex: 1; }
.bar-space::after { content: ""; position: absolute; inset: auto 0 0; background: var(--hud-hairline); height: 1px; }
.bar {
  width: min(58%, 52px);
  border-radius: 5px 5px 1px 1px;
  background: color-mix(in srgb, var(--hud-ink-2) 32%, var(--surface));
  transform-origin: bottom;
  transition: transform .32s var(--hud-ease-island), background .16s ease;
}
.bar-space b { position: absolute; margin-bottom: 5px; font-size: 12px; font-weight: 550; transition: bottom .32s var(--hud-ease-island); }
.axis { display: inline-flex; align-items: baseline; gap: 5px; font-size: 12px; white-space: nowrap; }
.axis small { font-size: 11px; }
.chart button:hover { color: var(--foreground); }
.chart button:hover .bar { background: var(--hud-muted); }
.chart button[aria-pressed=true] { color: var(--accent-soft-foreground); font-weight: 550; }
.chart button[aria-pressed=true] .bar { background: var(--accent); }
.chart button[aria-pressed=true] .zero { transform: none !important; align-self: end; height: 2px; }
.scroll { margin: 10px -8px -6px; padding: 0 0 6px; }
.row { gap: 14px; min-height: 43px; padding: 8px; border-radius: 8px; transition: background .15s, transform .14s; }
.row:hover { background: var(--hud-pill); }
.row:active { background: var(--surface-secondary); }
.name, .room, .assignment small { display: block; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.row time { flex-shrink: 0; font-size: 12px; color: var(--hud-ink-2); }
.course .name { flex: 1; }
.room { max-width: 30%; }
.breaks { margin: 10px 8px 0; padding: 16px 0 4px; border-top: 1px solid var(--hud-hairline); gap: 10px 14px; flex-wrap: wrap; font-size: 12px; color: var(--hud-dim); }
.breaks time { color: var(--hud-ink-2); }
.no-class { padding: 13px 8px; color: var(--hud-ink-2); }
.loads .headline { justify-content: space-between; }
.load .name { flex: 0 1 43%; }
.track { height: 6px; flex: 1; border-radius: 4px; background: var(--hud-pill); }
.track span { display: block; height: 100%; background: color-mix(in srgb, var(--desk-mint) 75%, var(--surface)); border-radius: inherit; transform-origin: left; transition: transform .3s var(--hud-ease-island); }
.load b { text-align: right; width: 36px; white-space: nowrap; font-weight: 500; }
.assignment { justify-content: space-between; min-height: 54px; }
.assignment small { margin-top: 3px; color: var(--hud-dim); font-size: 12px; }
.rows { display: grid; grid-template-rows: repeat(var(--count), minmax(0, 1fr)); flex: 1; min-height: 0; margin: 8px -8px -4px; }
.split-load .rows { margin: 6px 0 0; min-width: 0; }
.split-load .load { padding-inline: 5px; }
.rows .row { min-height: 0; padding-block: 0; animation: hud-content-in 220ms var(--hud-ease-island); }
.rows .assignment { line-height: 1.3; }
.assignment::before { content: ""; width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; background: var(--desk-amber); }
.assignment[data-urgency="high"]::before { background: var(--desk-blue); }
.assignment[data-urgency="medium"]::before { background: var(--desk-mint); }
.assignment:is([data-urgency="low"],[data-urgency="unknown"])::before { background: var(--muted); }
.assignment div { flex: 1; min-width: 0; }
.rows .assignment small { margin-top: 2px; }
.no-week { grid-template-rows: auto minmax(0, 1fr); grid-template-columns: minmax(0, 1fr); }
.week-summary { flex-direction: row; align-items: center; gap: 14px; color: var(--hud-dim); }
.week-summary h2, .no-week .quiet h2 { color: var(--foreground); min-width: 100px; }
.no-week .canvas:not(.quiet) { align-self: start; height: min(100%, calc(82px + var(--task-count) * 54px)); min-height: 142px; }
.no-week .quiet { flex-direction: row; align-items: center; gap: 14px; align-self: start; }
.no-week .quiet .headline { flex: none; }
.no-week .quiet .empty { flex: none; }
.canvas { container: tasks / inline-size; }
.canvas .headline { white-space: nowrap; }
.task-link { display: inline-flex; align-items: center; gap: 5px; }
.task-link:hover { color: var(--hud-ink-2); }
@container tasks (max-width: 354px) {
  .canvas .headline { gap: 6px; }
}
@container tasks (max-width: 300px) {
  .canvas .headline > .muted:not(:first-of-type) { display: none; }
}
.empty, .screen-state { display: flex; flex-direction: column; align-items: center; justify-content: center; flex: 1; color: var(--hud-dim); gap: 12px; }
.agenda-content { animation: hud-content-in 220ms var(--hud-ease-island); }
.slots, .chart { animation: hud-content-in 220ms var(--hud-ease-island); }
@media (max-width: 1150px), (max-height: 735px) {
  .study { --gap: 9px; --pad: 13px; padding: 6px 14px 12px; }
  .row { min-height: 36px; gap: 10px; padding: 7px 8px; }
  .study-grid:not(.no-week) { grid-template-rows: 72px minmax(0, 1.1fr) minmax(0, 1fr); }
  .metrics > * { padding-block: 6px; }
  .metrics strong { font-size: 18px; }
  .scroll { margin-top: 6px; }
  .breaks { gap: 8px; padding-top: 12px; }
}
@container study (max-width: 885px) {
  .study-grid { --col: minmax(0, 1.1fr) minmax(315px, 1fr); }
  .axis small { display: none; }
  .course .room { max-width: 25%; }
}
@container study (max-width: 679px) {
  .study-grid { height: auto; grid-template-columns: minmax(0,1fr); grid-template-rows: auto; }
  .weekly { display: flex; gap: 22px; }
  .chart-area { height: 244px; }
  .metrics { grid-template-columns: 1fr 1fr; grid-auto-rows: 77px; }
  .study-grid:not(.no-week) { grid-template-rows: auto; }
  .agenda::before, .range { display: none; }
  .scroll { overflow: visible; }
  .loads, .canvas:not(.quiet) { height: 300px; }

  .study-toolbar { gap: 6px; }
}
@media (prefers-reduced-motion: reduce) {
  .study *, .study *::before, .study *::after { transition: none !important; animation: none !important; }
}
</style>
