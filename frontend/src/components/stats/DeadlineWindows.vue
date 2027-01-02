<script setup lang="ts">
import { computed, ref, watch } from "vue";

import type { SemesterWorkload } from "../../api/campusStats";
import type { StudentBoardData } from "../../api/studentBoard";
import { useListPages } from "../../composables/useListPages";
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import { studyPlan } from "../../utils/studyPlan";
import { summarizeStudyPressure, type StudyGap } from "../../utils/studyPressure";
import FeedPager from "../ui/FeedPager.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";
import TomorrowPack from "./TomorrowPack.vue";

const props = defineProps<{
  current: StudentBoardData;
  next: StudentBoardData | null;
  now: Date;
  workload: SemesterWorkload | null;
}>();
const options = [{ value: 45, label: "45 分钟" }, { value: 90, label: "90 分钟" }, { value: 120, label: "2 小时" }];
const blocks = ["上午", "下午", "晚上"];
const threshold = ref(90);
const taskId = ref<string>();
const chosenGap = ref<string>();
const pressure = computed(() => summarizeStudyPressure(props.current, props.next, props.now, threshold.value));
const plan = computed(() => studyPlan(pressure.value, props.workload?.weeks.flatMap(week => week.events) ?? [], threshold.value));
const canvas = computed(() => props.current.canvasTodos);
const pending = computed(() => pressure.value.assignments);
const activeTask = computed(() => pending.value.find(row => row.item.id === taskId.value));
const gaps = computed(() => activeTask.value?.gaps ?? pressure.value.days.flatMap(day => day.gaps));
const selected = computed(() => gaps.value.find(gap => gapKey(gap) === chosenGap.value) ?? gaps.value[0]);
const incomplete = computed(() => activeTask.value?.incomplete ?? pressure.value.incomplete);
const firstDate = computed(() => pressure.value.days[0]!.date);
const missing = computed(() => {
  if (props.current.sources?.jw?.refreshing || props.next?.sources?.jw?.refreshing) return "课表更新中";
  return "课表未齐";
});
const calendarDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });
const dayNames = new Intl.DateTimeFormat("zh-CN", { weekday: "short", timeZone: "Asia/Shanghai" });
const shortDate = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", timeZone: "Asia/Shanghai" });
const clock = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Asia/Shanghai" });

const { list, page, start, size } = useListPages(computed(() => pending.value.length), 45, 4);
const visible = computed(() => pending.value.slice(start.value, start.value + size.value));
const blank = computed(() => {
  if (canvas.value.status === "syncing") return "正在同步 Canvas";
  if (canvas.value.status === "login_required") return "登录 Canvas 后查看截止时间";
  if (canvas.value.status !== "ok" || props.current.sources?.canvas?.status === "unavailable") return "Canvas 尚未完整同步";
  if (pressure.value.unknown.length) return "有作业待确认提交状态";
  return "未来 7 天没有待交作业";
});
const chart = computed(() => pressure.value.days.map((day, index) => {
  const spans: StudyGap[][] = [[], [], []];
  for (const gap of gaps.value.filter(gap => gap.date === day.date)) {
    const band = gap.start < "12:00" ? 0 : gap.start < "18:00" ? 1 : 2;
    spans[band]!.push(gap);
  }
  return {
    date: day.date,
    label: index === 0 ? "今天" : index === 1 ? "明天" : dayNames.format(Date.parse(day.date)),
    spans,
    missing: day.incomplete && (!activeTask.value || Date.parse(day.date + "T00:00:00+08:00") < Date.parse(activeTask.value.dueAt)),
  };
}));

const transfer = computed(() => {
  const today = firstDate.value;
  const minute = (props.now.getTime() - Date.parse(today + "T00:00:00+08:00")) / 60000;
  for (const day of pressure.value.days) {
    const change = day.transfers.find(t => day.date !== today || t.arrival > minute);
    if (change) return { ...change, date: day.date };
  }
  return null;
});

watch([taskId, threshold], () => { chosenGap.value = undefined; });
watch(page, () => { taskId.value = undefined; });

function gapKey(gap: StudyGap) {
  return gap.date + gap.end;
}

function duration(minutes: number) {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return (hours ? hours + " 小时" : "") + (rest ? (hours ? " " : "") + rest + " 分钟" : "");
}

function dayLabel(timestamp: number) {
  const date = calendarDay.format(timestamp);
  return date === firstDate.value ? "今天" : date === pressure.value.days[1]!.date ? "明天" : shortDate.format(timestamp);
}

function deadlineLabel(timestamp: number) {
  return dayLabel(timestamp) + " " + clock.format(timestamp);
}
</script>

<template>
  <div class="planning">
    <section data-testid="stats-canvas" class="desk-panel deadlines">
      <header>
        <h2>Canvas 截止</h2>
        <span class="scope">未来 7 天<span v-if="pending.length"> · {{ pending.length }} 项</span></span>
        <FeedPager v-if="pending.length > size" v-model="page" label="待交作业" compact :size="size" :total="pending.length" />
        <RouterLink class="plain" to="/workbench?canvas=pending" aria-label="全部作业" title="全部作业"><MagpieIcon name="open" :size="12" /></RouterLink>
      </header>
      <div v-if="pending.length" ref="list" class="task-list" :style="{ '--n': size }">
        <div v-for="row in visible" :key="row.item.id" class="task" :class="{ active: row === activeTask }">
          <button type="button" data-testid="stats-plan-task" :aria-pressed="row === activeTask" :title="row.item.title"
            @click="taskId = row === activeTask ? undefined : row.item.id">
            <span class="task-name">{{ row.item.title }}</span>
            <time :class="{ urgent: row.item.urgency === 'critical' }" :datetime="row.dueAt">{{ deadlineLabel(Date.parse(row.dueAt)) }}</time>
            <small>{{ row.item.courseName }}</small>
            <small class="supply">{{ row.incomplete && !row.gaps.length ? "待同步" :
              row.gaps.length ? (row.incomplete ? "至少 " : "") + row.gaps.length + " 段空档" : "无匹配空档" }}</small>
          </button>
          <RouterLink class="plain" :to="{ path: '/workbench', query: { assignment: row.item.id } }"
            :aria-label="'查看作业要求 · ' + row.item.title" title="查看作业要求"><MagpieIcon name="chev-right" :size="13" /></RouterLink>
        </div>
      </div>
      <p v-else class="empty" role="status">{{ blank }}</p>
      <footer v-if="pressure.unknown.length || transfer || canvas.status === 'partial' || canvas.overdueCount">
        <RouterLink v-if="pressure.unknown.length" class="fallback" to="/workbench?canvas=unknown"
          :title="pressure.unknown.map(item => item.title).join(' · ')">{{ pressure.unknown.length }} 项待确认</RouterLink>
        <RouterLink v-if="canvas.overdueCount" class="fallback past" to="/workbench?canvas=overdue">{{ canvas.overdueCount }} 项逾期</RouterLink>
        <span v-if="canvas.status === 'partial'">部分同步</span>
        <RouterLink v-if="transfer" to="/portal?tab=life" class="transfer"
          :title="transfer.from.courseName + ' → ' + transfer.to.courseName + ' · 查看校车'">
          {{ shortDate.format(Date.parse(transfer.date)) }} {{ transfer.from.campus }} → {{ transfer.to.campus }}
          {{ transfer.minutes < 0 ? "重叠" : "间隔" }} {{ duration(Math.abs(transfer.minutes)) || "0 分钟" }}
        </RouterLink>
      </footer>
    </section>

    <section class="desk-panel windows" data-testid="stats-gaps">
      <header>
        <h2>课表空档</h2>
        <span class="scope" v-if="incomplete">{{ missing }}</span>
        <div class="duration">
          <span>至少</span>
          <div v-sliding-pill="threshold" class="hud-seg-track" role="group" aria-label="最短空档">
          <button v-for="opt in options" :key="opt.value" type="button"
            :class="['hud-seg-pill', { 'hud-seg-pill-active': threshold === opt.value }]"
            :aria-pressed="threshold === opt.value" @click="threshold = opt.value">{{ opt.label }}</button>
          </div>
        </div>
      </header>
      <div class="context">
        <button v-if="activeTask" type="button" class="clear" title="查看全部空档" @click="taskId = undefined">
          <span>{{ activeTask.item.title }}</span>截止前 <MagpieIcon name="close" :size="11" />
        </button>
        <span v-else>未来 7 天</span>
        <span v-if="!incomplete || gaps.length">{{ incomplete ? "已找到" : "共" }} {{ gaps.length }} 段</span>
      </div>
      <div class="gap-chart" :key="firstDate">
        <div class="block-labels">
          <span />
          <span v-for="label in blocks" :key="label">{{ label }}</span>
        </div>
        <div v-for="d in chart" :key="d.date" class="gap-column">
          <time :datetime="d.date">{{ d.label }} <span>{{ shortDate.format(Date.parse(d.date)) }}</span></time>
          <div v-for="(group, index) in d.spans" :key="index" class="band">
            <button v-for="gap in group" :key="gapKey(gap)" type="button"
              :title="d.label + ' ' + gap.start + '–' + gap.end + ' · ' + duration(gap.minutes)"
              :aria-label="d.label + ' ' + gap.start + ' 至 ' + gap.end" :aria-pressed="gap === selected"
              @click="chosenGap = gapKey(gap)">
              <span>{{ gap.start }}</span><span v-if="group.length === 1" class="end">{{ gap.end }}</span>
            </button>
            <span v-if="!group.length && d.missing" class="unavailable" title="此日课表尚未同步">—</span>
          </div>
        </div>
      </div>
      <footer class="selected-gap" aria-live="polite">
        <template v-if="selected">
          <strong>{{ selected.date === firstDate ? "今天" : shortDate.format(Date.parse(selected.date)) }}
            {{ selected.start }}–{{ selected.end }}</strong>
          <span>{{ duration(selected.minutes) }}</span>
        </template>
        <span v-else>{{ incomplete ? "还有未同步的课表" : "没有达到所选时长的空档" }}</span>
        <RouterLink to="/portal?tab=library" class="fallback">查余座 <MagpieIcon name="chev-right" :size="11" /></RouterLink>
      </footer>
    </section>

    <TomorrowPack :board="current" :next="next" :now="now" />
    <section class="desk-panel study-plan" aria-label="建议安排">
      <header>
        <h2>建议安排</h2>
        <span class="scope">每项 {{ duration(threshold) }}</span>
        <span v-if="workload?.sources.exams !== 'ok' || workload.undatedExamCourses" class="scope">考试时间未齐</span>
      </header>
      <div v-if="plan.length" class="sessions">
        <RouterLink v-for="(task, index) in plan" :key="index" class="session"
          :to="task.assignment ? { path: '/workbench', query: { assignment: task.assignment } } : '/portal?tab=curriculum'">
          <span v-if="task.slot" class="period">{{ deadlineLabel(task.slot.start) }}–{{ clock.format(task.slot.end) }}</span>
          <span v-else class="scope">{{ pressure.incomplete ? "未找到已确认空档" : "没有合适的空档" }}</span>
          <span class="task-name" :title="task.title">{{ task.title }}</span>
          <span class="scope">{{ task.assignment ? deadlineLabel(task.deadline) + " 截止" : dayLabel(task.deadline) + " 考试" }}</span>
          <MagpieIcon name="chev-right" :size="12" />
        </RouterLink>
      </div>
      <p v-else class="empty">暂无可安排的作业或考试复习</p>
    </section>
  </div>
</template>

<style scoped>
.planning {
  display: grid;
  min-width: 0;
  min-height: 0;
  grid-template-columns: minmax(0, 38fr) minmax(0, 62fr);
  grid-row: span 2;
  grid-template-rows: repeat(2, minmax(0, 1fr));
  gap: 10px;
  container: plan / inline-size;
}
.sessions { overflow: auto; margin: 5px -6px 0; }
.session {
  display: grid;
  grid-template-columns: 10em minmax(0, 1fr) auto 12px;
  gap: 8px;
  align-items: center;
  padding: 10px 6px;
  border-radius: 7px;
}
.session:hover { background: var(--hud-pill); }
.period { font-size: 12px; color: var(--accent-soft-foreground); }
.desk-panel {
  padding: var(--pad, 16px);
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  container-type: inline-size;
}
header, footer, .task, .plain, .context, .clear, .fallback { display: flex; align-items: center; }
header { gap: 9px; min-height: 26px; flex: none; white-space: nowrap; }
h2 { font-size: 15px; font-weight: 610; letter-spacing: -.01em; }
header :deep(.pt-pager), .duration, .plain { margin-left: auto; }
.duration { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
header :deep(.pt-pager) + .plain { margin-left: 0; }
.scope, footer, .context, .empty, .task small, .task time { font-size: 12px; color: var(--hud-dim); }
.plain { justify-content: center; width: 22px; height: 24px; flex: none; color: var(--muted); border-radius: 6px; }
.plain:hover { background: var(--hud-pill-hover); color: var(--foreground); }
.task-list { display: grid; flex: 1; min-height: 0; grid-template-rows: repeat(var(--n),minmax(0,1fr)); margin: 5px -6px 0; }
.task { min-width: 0; border-radius: 7px; padding: 0 4px 0 6px; transition: background .16s var(--hud-ease-island); }
.task:hover, .task.active { background: var(--hud-pill); }
.task button {
  display: grid;
  flex: 1;
  min-width: 0;
  grid-template-columns: minmax(0,1fr) auto;
  align-items: center;
  cursor: pointer;
  gap: 2px 8px;
  padding-right: 6px;
  text-align: left;
  height: 100%;
  align-content: center;
  line-height: 1.4;
}
.task-name, .task small, .transfer, .clear > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.task-name { font-weight: 510; }
.task .urgent { color: var(--desk-deadline); }
.task time, .supply { text-align: right; }
.active .supply { color: var(--accent-soft-foreground); }
button:focus-visible, a:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
.empty { display: grid; place-items: center; flex: 1; }
.context { gap: 8px; min-width: 0; height: 25px; flex: none; }
.context > span, .clear { white-space: nowrap; }
.clear { gap: 4px; cursor: pointer; min-width: 0; color: var(--hud-ink-2); }
.gap-chart { display: grid; flex: 1; min-height: 0; grid-template-columns: 34px repeat(7, minmax(0, 1fr)); gap: 4px; }
.gap-column, .block-labels { display: grid; grid-template-rows: 23px repeat(3, minmax(0, 1fr)); gap: 4px; }
.gap-column time, .block-labels, .unavailable { font-size: 11px; color: var(--muted); }
.gap-column time, .block-labels span { display: flex; align-items: center; }
.gap-column time { white-space: nowrap; justify-content: center; gap: 5px; }
.gap-column:nth-child(2) time { color: var(--hud-ink); }
.band { display: flex; flex-direction: column; gap: 2px; min-width: 0; background: var(--surface-secondary); border-radius: 5px; }
.band:nth-child(2) { --color: var(--desk-mint); }
.band:nth-child(3) { --color: var(--desk-blue); }
.band:nth-child(4) { --color: var(--desk-violet); }
.band button {
  display: flex; flex: 1; min-height: 0; align-items: center; justify-content: center;
  background: color-mix(in srgb, var(--color) 15%, var(--surface));
  cursor: pointer; font-size: 11.5px; font-weight: 500; border-radius: 5px; gap: 1px;
  color: var(--foreground); line-height: 1.1;
  transition: background .16s var(--hud-ease-island), transform .14s var(--hud-ease-island);
}
.band button[aria-pressed=true] { background: color-mix(in srgb, var(--color) 40%, var(--surface)); }
.band button:hover { background: color-mix(in srgb, var(--color) 30%, var(--surface)); }
.band button:active { transform: scale(.96); }
.end::before { content: "–"; margin-right: 1px; }
.unavailable { margin: auto; }
footer { flex: none; gap: 9px; min-height: 21px; margin-top: 7px; white-space: nowrap; }
.fallback { gap: 3px; flex: none; }
.fallback:hover, .transfer:hover, .clear:hover { color: var(--foreground); }
.transfer, .selected-gap .fallback { margin-left: auto; }
.selected-gap strong { font-size: 12px; color: var(--foreground); font-weight: 550; }
.past { color: var(--desk-deadline); }
@container (width < 700px) { .end { display: none; } }
@container (width < 532px) {
  .gap-column time span, .duration > span { display: none; }
  .gap-chart { grid-template-columns: 29px repeat(7, minmax(0, 1fr)); gap: 3px; }
  .hud-seg-pill { padding-inline: 7px; }
}
@container (width < 380px) {
  header { gap: 5px; }
  .task button { gap: 2px 4px; padding-right: 0; }
  .transfer { max-width: 100%; }
  .task small, .task time, footer, .scope { font-size: 11px; }
  .task-name { font-size: 12px; }
  .hud-seg-pill { padding-inline: 5px; font-size: 11px; }
}
@container (width < 310px) {
  header:has(.pt-pager) .scope, .windows .scope { display: none; }
  .selected-gap strong, .band button { font-size: 11px; }
}
@container plan (width < 680px) {
  .desk-panel { grid-column: 1/-1; height: 230px; }
}
@container (width < 480px) {
  .session { grid-template-columns: 1fr auto 12px; gap: 3px 6px; }
  .session .task-name { grid-column: 1/-1; grid-row: 1; }
  .study-plan header { flex-wrap: wrap; }
}
@container (width < 420px) { .windows .scope { display: none; } }
@media (prefers-reduced-motion: reduce) { .band button, .task { transition: none; transform: none; } }
</style>
