<script setup lang="ts">
import { computed, ref, watch } from "vue";

import type { SemesterWorkload, WorkloadWeek } from "../../api/campusStats";
import { useListPages } from "../../composables/useListPages";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import FeedPager from "../ui/FeedPager.vue";

const props = defineProps<{ workload: SemesterWorkload; today: string }>();
const metrics = [
  { id: "total", label: "作业与考试", unit: "项" },
  { id: "assignments", label: "作业", unit: "项", source: "canvas" },
  { id: "exams", label: "考试", unit: "场", source: "exams" },
  { id: "sections", label: "课时", unit: "节", source: "jw" },
] as const;
type Metric = typeof metrics[number]["id"];
const singles = metrics.filter(metric => metric.id !== "total");
const dateFormat = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", timeZone: "UTC" });
const requested = ref<Metric>();
const picked = ref<number>();
const chart = ref<HTMLElement>();

const weeks = computed(() => props.workload.weeks.map(week => ({
  ...week,
  current: week.startDate <= props.today && props.today <= week.endDate,
  total: week.assignments === null || week.exams === null ? null : week.assignments + week.exams,
})));
const available = computed(() => metrics.filter(metric => weeks.value.some(w => w[metric.id] !== null)));
const active = computed(() => {
  const chosen = available.value.find(m => m.id === requested.value);
  if (chosen) return chosen;
  // A partially loaded exam calendar should not hide known deadlines on the other weeks.
  const populated = available.value.filter(m => weeks.value.some(w => w[m.id]));
  return populated.find(m => m.id !== "sections" && weeks.value.every(w => w[m.id] !== null)) ??
    populated[0] ?? available.value[0] ?? metrics[0];
});
const bars = computed(() => weeks.value.map(week => {
  const key = active.value.id;
  const count = week[key];
  const label = key === "total" && count !== null
    ? week.assignments + " 项作业、" + week.exams + " 场考试"
    : active.value.label + (count === null ? "未同步" : " " + count + " " + active.value.unit);
  return {
    week, count,
    label: "第 " + week.week + " 周" + (week.current ? "（本周）" : "") +
      " · " + shortDate(week.startDate) + " – " + shortDate(week.endDate) + " · " + label,
    examShare: key === "total" && count ? week.exams! / count : key === "exams" ? 1 : 0,
  };
}));
const peak = computed(() => bars.value.reduce((max, bar) => bar.count !== null && bar.count > max ? bar.count : max, 0));
const top = computed(() => peak.value ? bars.value.filter(bar => bar.count === peak.value) : []);
const selected = computed(() => weeks.value.find(w => w.week === picked.value) ??
  (top.value.find(bar => bar.week.endDate >= props.today) ?? top.value[0])?.week ??
  weeks.value.find(w => w.current) ?? weeks.value[0]);
const peakLabel = computed(() => {
  const { id, unit } = active.value;
  const complete = singles.filter(m => id === "total" ? m.id !== "sections" : m.id === id)
    .every(m => props.workload.sources[m.source] === "ok") && bars.value.every(bar => bar.count !== null);
  if (!peak.value) return id === "sections" ? "暂无排课" : "暂无已公布的" + active.value.label;
  const count = peak.value + " " + unit;
  const nums = top.value.map(bar => bar.week.week);
  if (complete && nums.length === weeks.value.length && nums.length > 1) return "每周 " + count;
  const range = nums.length > 3 ? "共 " + nums.length + " 周" : "第 " + nums.join("、") + " 周";
  if (!complete) return "已知最高 · " + range + " · " + count;
  return range + (nums.length > 1 ? "并列最高" : "最高") + " · " + count;
});
const missing = computed(() => props.workload.status === "syncing" ? "正在同步学期安排" :
  props.workload.status === "login_required" ? "登录后查看学期课业" : "暂未获取学期安排");
const rows = computed(() => {
  const week = selected.value;
  if (!week) return [];
  const key = active.value.id;
  if (key === "sections") {
    return [...week.courses].sort((a, b) => b.sections - a.sections).map(course => ({
      title: course.title, detail: "", when: course.sections + " 节", kind: "",
    }));
  }
  return week.events.filter(e => key === "total" || (key === "exams" ? e.kind === "exam" : e.kind === "assignment"))
    .sort((a, b) => a.date.localeCompare(b.date)).map(event => ({
      title: event.title, detail: event.course !== event.title ? event.course : null,
      when: shortDate(event.date), kind: event.kind === "exam" ? "考试" : "作业截止",
    }));
});
const empty = computed(() => {
  const key = active.value.id;
  if (selected.value![key] === null) return "该周数据尚未同步";
  if (key === "sections") return "该周暂无排课";
  return "该周暂无已公布的" + active.value.label;
});
const { list, page, start, size } = useListPages(computed(() => rows.value.length), 42, 4);
const visible = computed(() => rows.value.slice(start.value, start.value + size.value));
watch([active, () => props.workload.semester], () => { picked.value = undefined; page.value = 1; });
watch(() => selected.value?.week, () => { page.value = 1; });

function shortDate(date: string) {
  return dateFormat.format(Date.parse(date));
}

function summary(week: WorkloadWeek, metric: typeof singles[number]) {
  const source = props.workload.sources[metric.source];
  const value = week[metric.id];
  if (value !== null) return (source === "partial" ? "≥" : "") + value + " " + metric.unit;
  return source === "syncing" ? "同步中" : source === "login_required" ? "需登录" : "未同步";
}

function move(event: KeyboardEvent, index: number) {
  switch (event.key) {
    case "ArrowRight": index++; break;
    case "ArrowLeft": index--; break;
    case "Home": index = 0; break;
    case "End": index = weeks.value.length - 1; break;
    default: return;
  }
  event.preventDefault();
  const week = weeks.value[index];
  if (!week) return;
  picked.value = week.week;
  (chart.value!.children[index] as HTMLElement).focus();
}
</script>

<template>
  <div class="workload" data-testid="semester-workload">
    <section v-if="!available.length" class="desk-panel state">
      <h2>学期课业</h2>
      <p class="empty" role="status">{{ missing }}</p>
    </section>
    <template v-else-if="selected">
      <section class="desk-panel detail" data-testid="workload-detail" aria-label="学期明细">
        <header>
          <h2 aria-live="polite">第 {{ selected.week }} 周</h2>
          <span class="dates">{{ shortDate(selected.startDate) }} – {{ shortDate(selected.endDate) }}</span>
          <FeedPager v-if="rows.length > size" v-model="page" label="学期明细" compact :size="size" :total="rows.length" />
        </header>
        <div class="summary">
          <span v-for="m in singles" :key="m.id">
            {{ m.label }} <strong>{{ summary(selected, m) }}</strong>
          </span>
        </div>
        <div v-if="rows.length" ref="list" class="events" :style="{ '--n': size }">
          <div v-for="(row, index) in visible" :key="selected.week + '-' + active.id + '-' + (start + index)" class="event">
            <div>
              <strong :title="row.title">{{ row.title }}</strong>
              <small v-if="row.detail" :title="row.detail">{{ row.detail }}</small>
            </div>
            <div>
              <span>{{ row.when }}</span>
              <small v-if="row.kind">{{ row.kind }}</small>
            </div>
          </div>
        </div>
        <p v-else class="empty" role="status">{{ empty }}</p>
      </section>

      <section class="desk-panel trend">
        <header>
          <h2>学期课业</h2>
          <div v-sliding-pill="active.id" class="hud-seg-track" role="group" aria-label="课业指标">
            <button v-for="m in metrics" :key="m.id" type="button" class="hud-seg-pill" :data-metric="m.id"
              :class="{ 'hud-seg-pill-active': active.id === m.id }" :aria-pressed="active.id === m.id"
              :disabled="!available.includes(m)" @click="requested = m.id">{{ m.label }}</button>
          </div>
        </header>
        <div class="caption">
          <strong data-testid="workload-peak"
            :title="top.length > 3 ? '第 ' + top.map(b => b.week.week).join('、') + ' 周' : undefined">{{ peakLabel }}</strong>
          <span v-if="active.id === 'total'"><i class="desk-dot" />作业截止</span>
          <span v-if="active.id === 'total' || active.id === 'exams'">
            <i class="desk-dot exam" />已排考试
            <small v-if="workload.undatedExamCourses" class="undated"
              title="教务表未列考试时间的课程不计入周统计">另 {{ workload.undatedExamCourses }} 门未列时间</small>
          </span>
        </div>
        <div ref="chart" class="chart" role="group" :aria-label="'每周' + active.label"
          data-testid="workload-chart" :class="{ classes: active.id === 'sections' }">
          <button v-for="(bar, index) in bars" :key="bar.week.week" type="button"
            :data-workload-week="bar.week.week" :class="{ peak: top.includes(bar), 'key-week': top.length <= 3 && top.includes(bar) }"
            :title="bar.label" :aria-label="bar.label" :aria-current="bar.week.current ? 'date' : undefined"
            :aria-pressed="selected === bar.week" :tabindex="selected === bar.week ? 0 : -1"
            @click="picked = bar.week.week" @keydown="move($event, index)">
            <span class="plot">
              <span class="value">{{ bar.count ?? '—' }}</span>
              <span class="bar" :style="{ height: (bar.count ? bar.count / peak * 100 : 0) + '%' }">
                <span class="exam-fill" :style="{ height: bar.examShare * 100 + '%' }" />
              </span>
            </span>
            <span class="week-number">{{ bar.week.week }}</span>
          </button>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.workload {
  display: grid;
  grid-template-columns: minmax(0, 38fr) minmax(0, 62fr);
  gap: 10px;
  min-width: 0;
  min-height: 0;
  container: workload / inline-size;
}
.desk-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: var(--pad, 16px);
  container-type: inline-size;
}
.state { grid-column: 1 / -1; }
header, .summary, .event, .caption, .caption span { display: flex; align-items: center; white-space: nowrap; }
header { gap: 9px; min-height: 26px; flex: none; }
h2 { font-size: 15px; font-weight: 610; letter-spacing: -.01em; }
.hud-seg-track, header :deep(.pt-pager) { margin-left: auto; }
.hud-seg-pill:disabled { opacity: .48; cursor: default; }
.dates, .summary, .caption, .event small, .empty { font-size: 12px; color: var(--hud-dim); }
.summary, .caption { margin-top: 5px; min-height: 19px; gap: 14px; }
.summary strong, .caption strong { font-weight: 510; color: var(--hud-ink-2); }
.events { display: grid; flex: 1; min-height: 0; grid-template-rows: repeat(var(--n), minmax(0, 1fr)); margin-top: 5px; }
.event { justify-content: space-between; gap: 10px; line-height: 1.4; }
.event > div { display: grid; min-width: 0; gap: 1px; }
.event > div:last-child { flex: none; text-align: right; color: var(--hud-ink-2); }
.event strong { font-weight: 510; }
.event strong, .event small { overflow: hidden; text-overflow: ellipsis; }
.empty { margin: auto; text-align: center; }
.caption strong { margin-right: auto; }
.undated { font-size: inherit; margin-left: 4px; }
.caption span { gap: 5px; }
.desk-dot { color: var(--desk-mint); }
.desk-dot.exam { color: var(--desk-amber); }
.chart {
  display: grid;
  flex: 1;
  min-height: 0;
  margin-top: 8px;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  font-size: 11px;
  color: var(--hud-dim);
  line-height: 1;
  --fill: var(--desk-mint);
}
.chart.classes { --fill: var(--desk-blue); }
.chart button {
  display: grid;
  grid-template-rows: minmax(0, 1fr) 24px;
  container-type: inline-size;
  min-width: 0;
  cursor: pointer;
  border-radius: 5px;
  transition: background-color .16s var(--hud-ease-island);
}
.chart button:hover, .chart button[aria-pressed=true] { background: var(--hud-pill); }
button:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
.plot { display: flex; flex-direction: column; justify-content: end; align-items: center; padding-top: 20px; }
.value { margin-top: -20px; height: 20px; padding-top: 4px; }
.bar {
  display: block;
  width: 68%;
  max-width: 32px;
  background: var(--fill);
  border-radius: 3px;
  overflow: hidden;
  opacity: .65;
}
.exam-fill { display: block; background: var(--desk-amber); }
.week-number { align-self: center; position: relative; }
[aria-current=date] .week-number { color: var(--foreground); font-weight: 650; }
[aria-current=date] .week-number::after {
  content: "";
  position: absolute;
  inset: calc(100% + 2px) auto auto 50%;
  width: 4px;
  height: 4px;
  transform: translateX(-50%);
  border-radius: 50%;
  background: var(--foreground);
}
.peak .value, .chart button:is(:hover,[aria-pressed=true]) { color: var(--foreground); font-weight: 600; }
.peak .bar, .chart button:is(:hover,[aria-pressed=true]) .bar { opacity: .95; }
@container (width < 17px) {
  .chart button:nth-child(even):not(:last-child, :hover, [aria-current], [aria-pressed=true], .key-week) .week-number,
  .chart button:nth-child(even):not(:hover, [aria-pressed=true], .key-week) .value { visibility: hidden; }
}
@container (width < 500px) {
  .hud-seg-pill { padding-inline: 7px; }
  .caption { gap: 7px; font-size: 11px; flex-wrap: wrap; }
}
@container (width < 380px) {
  header, .caption, .summary { gap: 6px; }
  .dates, .summary, .caption, .event small, .chart { font-size: 11px; }
  .event { font-size: 12px; }
  .hud-seg-pill { padding-inline: 5px; font-size: 11px; }
}
@container (width < 260px) { header:has(.pt-pager) .dates { font-size: 10px; } }
@container workload (width < 680px) {
  .desk-panel { grid-column: 1 / -1; min-height: 220px; }
}
@media (prefers-reduced-motion: no-preference) {
  .event { animation: hud-content-in 220ms var(--hud-ease-island); }
  .bar, .exam-fill { transition: height .24s var(--hud-ease-island), opacity .16s var(--hud-ease-island); }
}
</style>
