<script setup lang="ts">
import { computed, ref, watch } from "vue";

import type { StudentBoardData, StudentCourseSlot, TimetableWeekMode } from "../../api/studentBoard";
import { useListPages } from "../../composables/useListPages";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import { compareTimetables, isCrossCampusDay, weekMetrics } from "../../utils/compareTimetables";
import { summarizeWeek } from "../../utils/studyWeek";
import { TONGJI_SECTIONS } from "../../utils/timetable";
import FeedPager from "../ui/FeedPager.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";
import StudyOccupancy from "./StudyOccupancy.vue";

const props = defineProps<{ current: StudentBoardData; next: StudentBoardData | null }>();
const modes = ["this", "next"] as const;
const labels = { this: "本周", next: "下周" };
const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const dateFormat = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", timeZone: "UTC" });
const metrics = [
  { key: "sections", label: "课时", unit: "节" },
  { key: "earlyDays", label: "早八", unit: "天" },
  { key: "eveningDays", label: "晚课", unit: "天" },
  { key: "crossCampusDays", label: "跨校区", unit: "天" },
] as const;
const changeLabel = { moved: "时间不同", room: "地点不同", added: "仅下周", removed: "仅本周" };

const weeks = computed(() => ({ this: readWeek(props.current), next: readWeek(props.next) }));
const comparison = computed(() => {
  const { this: current, next } = weeks.value;
  if (current.ready && next.ready) {
    const result = compareTimetables(current.summary, next.summary);
    return { this: result.current, next: result.next, changes: result.changes };
  }
  return {
    this: current.ready ? weekMetrics(current.summary) : null,
    next: next.ready ? weekMetrics(next.summary) : null,
    changes: null,
  };
});
const cards = computed(() => metrics.map(metric => {
  const before = comparison.value.this?.[metric.key];
  const after = comparison.value.next?.[metric.key];
  const diff = before !== undefined && after !== undefined ? after - before : null;
  return { ...metric, diff };
}));

const requested = ref<TimetableWeekMode>();
const selectedDay = ref<number>();
const mode = computed(() => requested.value ??
  (!weeks.value.this.summary && weeks.value.next.summary ? "next" : "this"));
const week = computed(() => weeks.value[mode.value]);
const day = computed(() => {
  const days = week.value.summary?.days;
  if (!days) return;
  if (selectedDay.value) return days[selectedDay.value - 1];
  const start = mode.value === "this" ? props.current.weekTimetable.todayWeekday : 1;
  return days.find(d => d.weekday >= start && d.sections) ?? days.find(d => d.sections) ?? days[0];
});
const crossCampus = computed(() => week.value.summary?.days.filter(d => isCrossCampusDay(d.courses)) ?? []);
const range = computed(() => {
  const summary = week.value.summary;
  return summary ? dateLabel(summary.weekStart) + " – " + dateLabel(summary.days[6]!.date) : "";
});

const changes = computed(() => comparison.value.changes ?? []);
const differenceMessage = computed(() => {
  if (comparison.value.changes) return "两周排课相同";
  const missing = modes.filter(key => !weeks.value[key].ready);
  return missing.map(key => labels[key] + "课表" + weeks.value[key].message).join("，") + "，暂不比较";
});
const { list, page, start, size } = useListPages(computed(() => changes.value.length), 39, 4);
const visibleChanges = computed(() => changes.value.slice(start.value, start.value + size.value));
watch(() => weeks.value.this.summary?.weekStart, () => { page.value = 1; selectedDay.value = undefined; });

function readWeek(board: StudentBoardData | null) {
  if (!board) return { ready: false, summary: null, message: "暂未同步" } as const;
  const source = board.sources?.jw;
  const hasCourses = board.weekTimetable.courses.length > 0;
  // The banner always refers to today, even on a board requested for next week.
  const banner = board.weekTimetable.weekMode === "this" ? board.currentOrNextClass.state : "unavailable";
  const status = source?.status ?? (hasCourses || board.isDemoData ? "ok" : banner);
  if (!source?.refreshing && (status === "ok" || status === "done_today")) {
    return { ready: true, summary: summarizeWeek(board), message: "" } as const;
  }
  const message = source?.refreshing || status === "syncing" ? "同步中"
    : status === "partial" ? "部分同步" : status === "stale" ? "上次同步"
    : status === "login_required" || status === "auth_required" ? "需登录" : "暂未同步";
  return { ready: false, summary: hasCourses ? summarizeWeek(board) : null, message } as const;
}

function dateLabel(date: string) {
  return dateFormat.format(Date.parse(date));
}

function courseTime(course: StudentCourseSlot) {
  const clocks = course.timeRange.normalize("NFKC").match(/\d{1,2}:\d{2}/gu);
  if (clocks?.length === 2) return clocks.join("–");
  return TONGJI_SECTIONS[course.startSection - 1]!.startTime + "–" + TONGJI_SECTIONS[course.endSection - 1]!.endTime;
}

function location(course: StudentCourseSlot) {
  return [course.campus, course.room].filter(Boolean).join(" · ") || "地点待定";
}

function courseLink(week: TimetableWeekMode, course: StudentCourseSlot) {
  return { path: "/workbench", query: { week, course: course.id } };
}
</script>

<template>
  <div class="week-comparison desk-view" :class="{ quiet: !changes.length }" data-testid="stats-compare">
    <div class="metrics">
      <section v-for="card in cards" :key="card.key" class="desk-panel metric" :aria-label="card.label">
        <header>
          <h3>{{ card.label }}</h3>
          <span v-if="card.diff !== null" class="delta" :class="{ changed: card.diff }">
            {{ card.diff ? '下周' + (card.diff > 0 ? '多' : '少') + Math.abs(card.diff) + card.unit : '持平' }}
          </span>
        </header>
        <div class="values">
          <div v-for="key in modes" :key="key" :class="{ selected: mode === key }">
            <span>{{ labels[key] }}</span>
            <strong v-if="comparison[key]" :data-testid="card.key === 'sections' && mode === key ? 'stats-week-total' : undefined">
              {{ comparison[key][card.key] }} <small>{{ card.unit }}</small>
            </strong>
            <span v-else :title="weeks[key].message" :aria-label="weeks[key].message">—</span>
          </div>
        </div>
      </section>
    </div>

    <section class="desk-panel schedule">
      <div class="chart">
        <header>
          <h2>上课时段</h2>
          <span class="range">{{ range }}</span>
          <div v-sliding-pill="mode" class="hud-seg-track" role="group" aria-label="统计教学周">
            <button v-for="key in modes" :key="key" type="button" :aria-pressed="mode === key"
              :class="['hud-seg-pill', { 'hud-seg-pill-active': mode === key }]" @click="requested = key">
              {{ labels[key] }}
            </button>
          </div>
        </header>
        <StudyOccupancy v-if="week.summary" :days="week.summary.days" :selected="day?.weekday ?? 1"
          @select="selectedDay = $event" />
        <p v-else class="empty" role="status">{{ labels[mode] }}课表{{ week.message }}</p>
      </div>
      <div class="agenda" data-testid="stats-agenda">
        <header>
          <h2 v-if="day">{{ weekdays[day.weekday - 1] }} · {{ dateLabel(day.date) }}</h2>
          <span v-if="week.message && day">{{ week.message }}</span>
          <RouterLink class="open" :to="{ path: '/workbench', query: { week: mode } }">
            周课表 <MagpieIcon name="chev-right" :size="12" />
          </RouterLink>
        </header>
        <div v-if="day" :key="day.date" class="agenda-list" aria-live="polite">
          <RouterLink v-for="course in day.courses" :key="course.id" :to="courseLink(mode, course)" class="course">
            <time>{{ courseTime(course) }}</time>
            <div>
              <strong>{{ course.courseName }}</strong>
              <span>{{ location(course) }}</span>
            </div>
          </RouterLink>
          <p v-if="!day.courses.length" class="empty">
            {{ !week.ready ? "当天课表尚未确认" : !week.summary?.sectionCount ? labels[mode] + "没有排课" : "当天没有排课" }}
          </p>
        </div>
        <div v-if="crossCampus.length" class="transfers">
          <span>跨校区</span>
          <button v-for="d in crossCampus" :key="d.date" type="button" :aria-pressed="d.weekday === day?.weekday"
            @click="selectedDay = d.weekday">{{ weekdays[d.weekday - 1] }} {{ dateLabel(d.date) }}</button>
        </div>
      </div>
    </section>

    <section class="desk-panel differences">
      <template v-if="changes.length">
        <div class="columns headings">
          <header><h2>排课差异</h2><span>{{ changes.length }} 处</span></header>
          <span>本周</span>
          <header>
            <span>下周</span>
            <FeedPager v-if="changes.length > size" v-model="page" label="排课差异" compact :size="size" :total="changes.length" />
          </header>
        </div>
        <div ref="list" class="changes">
          <div v-for="change in visibleChanges" :key="JSON.stringify([change.before?.id, change.after?.id])" class="columns change">
            <div>
              <strong class="clip" :title="(change.before ?? change.after)!.courseName">{{ (change.before ?? change.after)!.courseName }}</strong>
              <span class="kind" :data-kind="change.kind">{{ changeLabel[change.kind] }}</span>
            </div>
            <template v-for="(slot, index) in [change.before, change.after]" :key="index">
              <RouterLink v-if="slot" :to="courseLink(index ? 'next' : 'this', slot)" class="lesson"
                :aria-label="[(index ? '下周' : '本周') + weekdays[slot.weekday - 1], slot.courseName, courseTime(slot), location(slot)].join(' · ')"
                :title="[slot.courseName, courseTime(slot), location(slot)].join(' · ')">
                <time>{{ weekdays[slot.weekday - 1] }} {{ courseTime(slot) }}</time>
                <span class="clip">{{ location(slot) }}</span>
              </RouterLink>
              <span v-else class="absent">—</span>
            </template>
          </div>
        </div>
      </template>
      <header v-else>
        <h2>排课差异</h2>
        <span role="status">{{ differenceMessage }}</span>
      </header>
    </section>
  </div>
</template>

<style scoped>
.week-comparison {
  --gap: 10px;
  --pad: 16px;
  display: grid;
  grid-template-rows: auto minmax(195px, 1.12fr) minmax(118px, 1fr);
  gap: var(--gap);
  flex: 1;
  min-height: 0;
  min-width: 0;
  height: 100%;
  overflow: auto;
  container: compare / inline-size;
  font-size: 13px;
  line-height: 1.35;
}
.quiet { grid-template-rows: auto minmax(195px, 1fr) auto; }
.desk-panel { min-width: 0; min-height: 0; padding: var(--pad); }
header, .values, .values > div, .open, .transfers, .course { display: flex; align-items: center; }
header { gap: 10px; flex-shrink: 0; min-height: 24px; }
h2 { color: var(--foreground); font-size: 15px; font-weight: 610; letter-spacing: -.01em; white-space: nowrap; }
h3 { color: var(--hud-ink-2); font-size: 13px; font-weight: 550; }
header > span, .open, .values, .headings, .absent, .lesson span, .course span, .empty { color: var(--hud-dim); font-size: 12px; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--gap); }
.metric { padding-block: 10px; }
.metric header { justify-content: space-between; min-height: 20px; }
.delta { font-size: 11.5px; white-space: nowrap; }
.changed { color: var(--hud-ink-2); }
.values { margin-top: 8px; justify-content: space-between; gap: 8px; }
.values > div { gap: 7px; align-items: baseline; white-space: nowrap; }
.values strong { font-size: 20px; font-weight: 580; }
.values small { font-size: 12px; font-weight: 500; }
.selected strong { color: var(--foreground); }
.schedule { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(270px, 1fr); gap: 28px; }
.chart, .agenda, .differences { display: flex; min-width: 0; min-height: 0; flex-direction: column; }
.chart, .agenda { gap: 10px; }
.chart :deep(.occupancy) { grid-template-rows: minmax(0, 1fr); }
.hud-seg-track, .open, .differences :deep(.pt-pager) { margin-left: auto; }
.open { gap: 3px; }
.open:hover { color: var(--foreground); }
.agenda-list { min-height: 0; flex: 1; overflow-y: auto; }
.agenda header { padding-left: 6px; }
.course { min-height: 42px; gap: 14px; padding: 5px 6px; border-radius: 6px; }
.course time { font-size: 12px; color: var(--hud-ink-2); white-space: nowrap; }
.course strong, .course span { display: block; overflow-wrap: anywhere; }
strong { font-weight: 550; }
.transfers { padding-left: 6px; flex: none; gap: 2px; font-size: 12px; flex-wrap: wrap; }
.transfers span { color: var(--desk-amber); font-weight: 550; margin-right: 5px; }
.transfers button { padding: 3px 5px; cursor: pointer; border-radius: 5px; }
.transfers button[aria-pressed=true] { background: var(--hud-pill); }
.differences { padding-block: 10px; }
.columns { display: grid; grid-template-columns: minmax(0, 1.12fr) repeat(2, minmax(0, 1fr)); gap: 14px; align-items: center; }
.headings { margin-bottom: 5px; }
.changes { display: grid; grid-auto-rows: minmax(39px, 50px); align-content: start; flex: 1; min-height: 0; }
.headings > :not(:first-child), .absent { padding-left: 6px; }
.change { font-size: 13px; min-height: 39px; }
.kind { font-size: 11px; color: var(--hud-dim); }
.kind[data-kind="moved"] { color: var(--desk-blue); }
.kind[data-kind="room"] { color: var(--desk-violet); }
.clip { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lesson { display: block; min-width: 0; padding: 2px 6px; border-radius: 6px; }
.lesson, .course, .transfers button { transition: background-color 160ms var(--hud-ease-island); }
.lesson:hover, .course:hover, .transfers button:hover { background: var(--hud-pill); }
.empty { margin: auto; padding: 10px 4px; }
.agenda-list .empty { text-align: center; }
@container compare (max-width: 875px) {
  .desk-panel { --pad: 11px; }
  .schedule { gap: 16px; }
  .values > div { gap: 4px; }
  .values strong { font-size: 17px; }
  .values, .values small { font-size: 11px; }
}
@container compare (max-width: 710px) {
  .metric header { gap: 3px; }
  .metric { padding-inline: 8px; }
  .headings header { gap: 4px; }
  .values > div { flex-direction: column; align-items: flex-start; gap: 0; }
  .delta { font-size: 10.5px; }
  .range { display: none; }
  .schedule { grid-template-columns: minmax(0, 1fr) minmax(225px, .78fr); gap: 12px; }
  .course { gap: 8px; padding-inline: 3px; }
  .course span { font-size: 11.5px; }
  .agenda header, .transfers { padding-left: 3px; }
}
@media (max-height: 650px) {
  .week-comparison { --gap: 8px; --pad: 10px; }
  .values { margin-top: 3px; }
  .metric { padding-block: 4px; }
  .metric header { min-height: 17px; }
  .chart, .agenda { gap: 4px; }
  .schedule { padding-block: 6px; }
  .differences { padding-block: 6px; }
  .headings { margin-bottom: 2px; }
  .chart :deep(.column) { row-gap: 1px; }
  .chart :deep(.axis) { font-size: 9px; }
}
</style>
