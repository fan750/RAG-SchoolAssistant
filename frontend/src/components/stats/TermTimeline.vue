<script setup lang="ts">
import { computed, ref } from "vue";
import type { TermMilestones } from "../../api/campusStats";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = defineProps<{ term: TermMilestones; today: string }>();
const DAY = 86_400_000;
const dateLabel = new Intl.DateTimeFormat("zh-CN", { month: "long", day: "numeric", timeZone: "UTC" });
const preview = ref<number | null>(null);
const track = ref<HTMLElement>();

const timeline = computed(() => {
  const { term, today } = props;
  const { startDate, endDate } = term;
  if (term.status !== "ok" && term.status !== "partial") return null;
  if (!startDate || !endDate || today < startDate || today > endDate) return null;

  const start = Date.parse(startDate);
  const end = Date.parse(endDate);
  const now = Date.parse(today);
  // The term's first partial week still counts as week one.
  const monday = start - ((new Date(start).getUTCDay() + 6) % 7) * DAY;
  const current = Math.floor((now - monday) / (7 * DAY)) + 1;
  const count = Math.floor((end - monday) / (7 * DAY)) + 1;
  const weeks = Array.from({ length: count }, (_, index) => {
    const first = monday + index * 7 * DAY;
    const from = Math.max(first, start);
    const to = Math.min(first + 6 * DAY, end);
    const number = index + 1;
    const days = (to - from) / DAY + 1;
    const phase = weekPhase(term, number);
    const name = phase === "教学周" ? `第 ${number} 教学周` : `第 ${number} 周${phase ? " · " + phase : ""}`;
    return {
      number, phase, days,
      label: `${name} · ${dateRange(from, to)}`,
      progress: Math.min(1, Math.max(0, (now - from + DAY) / (days * DAY))),
    };
  });
  const phase = weeks[current - 1]!.phase;
  return {
    start: dateLabel.format(start), end: dateLabel.format(end), weeks, current,
    heading: phase === "教学周" ? `第 ${current} 教学周` : phase || `学期第 ${current} 周`,
    milestone: nextMilestone(term, today),
  };
});

const hovered = computed(() => preview.value === null ? null : timeline.value?.weeks[preview.value]);

function dateRange(start: number, end: number) {
  return start === end ? dateLabel.format(start) : `${dateLabel.format(start)} – ${dateLabel.format(end)}`;
}

function weekPhase(term: TermMilestones, week: number) {
  const { examWeekStart, examWeekEnd, teachingWeekStart, teachingWeekEnd } = term;
  if (examWeekStart && examWeekEnd && week >= examWeekStart && week <= examWeekEnd) return "考试周";
  if (teachingWeekStart && teachingWeekEnd && week >= teachingWeekStart && week <= teachingWeekEnd) return "教学周";
  if (examWeekEnd && week > examWeekEnd) return "考试周后";
  if (teachingWeekEnd && week > teachingWeekEnd) return "教学周已结束";
  if (week === 1 && teachingWeekStart) return "开学周";
  return "";
}

function nextMilestone(term: TermMilestones, today: string) {
  const { examStartDate, examEndDate, nextTermStartDate } = term;
  const until = (date: string) => (Date.parse(date) - Date.parse(today)) / DAY;
  if (examStartDate && (today <= examStartDate || (examEndDate && today <= examEndDate))) {
    const start = Date.parse(examStartDate);
    const dates = examEndDate ? dateRange(start, Date.parse(examEndDate)) : dateLabel.format(start) + "开始";
    if (today < examStartDate) return { label: `距考试周 ${until(examStartDate)} 天`, dates };
    if (!examEndDate) return { label: "考试周今天开始", dates: dateLabel.format(start) };
    return { label: today === examEndDate ? "考试周今天结束" : `距考试周结束 ${until(examEndDate)} 天`, dates };
  }
  if (nextTermStartDate && today < nextTermStartDate) {
    return { label: `距下学期开始 ${until(nextTermStartDate)} 天`, dates: dateLabel.format(Date.parse(nextTermStartDate)) };
  }
  return null;
}

function moveFocus(event: KeyboardEvent, index: number) {
  const cells = track.value!.children;
  switch (event.key) {
    case "ArrowLeft": index--; break;
    case "ArrowRight": index++; break;
    case "Home": index = 0; break;
    case "End": index = cells.length - 1; break;
    default: return;
  }
  event.preventDefault();
  (cells[index] as HTMLElement | undefined)?.focus();
}
</script>

<template>
  <section v-if="timeline" class="term-timeline desk-panel" aria-label="学期进度" data-testid="term-timeline">
    <div class="term">
      <span>{{ term.semester || "校历" }}</span>
      <strong>{{ timeline.heading }}</strong>
    </div>
    <div class="term-weeks" @keydown.esc="preview = null">
      <div ref="track" class="track" role="group" aria-label="校历周次" @mouseleave="preview = null">
        <button v-for="(week, i) in timeline.weeks" :key="week.number" type="button"
          :aria-label="week.label" :aria-current="week.number === timeline.current ? 'date' : undefined"
          :tabindex="week.number === timeline.current ? 0 : -1" :data-week="week.number"
          :class="{ exam: week.phase === '考试周', active: i === preview }" :style="{ flexGrow: week.days }"
          @mouseenter="preview = i" @focus="preview = i" @blur="preview = null"
          @click="preview = i" @keydown="moveFocus($event, i)">
          <span class="segment"><span :style="{ transform: 'scaleX(' + week.progress + ')' }" /></span>
        </button>
      </div>
      <div class="axis">
        <span>{{ timeline.start }}</span>
        <span v-if="hovered" role="tooltip">{{ hovered.label }}</span>
        <span>{{ timeline.end }}</span>
      </div>
    </div>
    <RouterLink class="milestone" to="/portal?tab=curriculum" title="查看考试安排">
      <span>
        <strong>{{ timeline.milestone?.label || "查看考试安排" }}</strong>
        <span v-if="timeline.milestone">{{ timeline.milestone.dates }}</span>
      </span>
      <MagpieIcon name="chev-right" :size="13" />
    </RouterLink>
  </section>
</template>

<style scoped>
.term-timeline {
  grid-column: 1 / -1;
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: clamp(16px, 2.2vw, 36px);
  min-height: 76px;
  padding: 10px var(--pad, 16px);
  color: var(--hud-dim);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
}
.term, .milestone > span { display: grid; gap: 4px; }
.term strong { font-size: 20px; line-height: 1.2; }
strong { color: var(--foreground); font-weight: 610; }
.term-weeks { container-type: inline-size; min-width: 0; }
.track { display: flex; align-items: center; }
.track button {
  --tone: var(--desk-mint);
  display: flex;
  align-items: center;
  flex-basis: 0;
  height: 28px;
  min-width: 0;
  padding: 0 1.5px;
  cursor: pointer;
}
.segment {
  display: block;
  height: 10px;
  width: 100%;
  overflow: hidden;
  border-radius: 3px;
  background: var(--desk-track);
  transition: height 160ms var(--hud-ease-island), background-color 160ms;
}
.segment span {
  display: block;
  height: 100%;
  background: color-mix(in srgb, var(--tone) 78%, var(--surface));
  transform-origin: left;
}
.track .exam { --tone: var(--desk-amber); }
.exam .segment { background: color-mix(in srgb, var(--tone) 38%, var(--surface)); }
[aria-current] .segment { height: 16px; }
[aria-current] .segment span { background: var(--tone); }
.track :is(.active, button:focus-visible) .segment { height: 20px; background: color-mix(in srgb, var(--tone) 46%, var(--surface)); }
.axis { display: flex; justify-content: space-between; font-size: 11px; white-space: nowrap; }
.axis [role=tooltip] { color: var(--hud-ink-2); }
.milestone { display: flex; align-items: center; gap: 7px; padding: 6px 8px; margin-right: -8px; border-radius: 7px; text-align: right; }
.milestone strong { font-size: 15px; }
.milestone:hover { background: var(--hud-pill); color: var(--hud-ink); }
.milestone:active { transform: scale(.97); }
.milestone { transition: background-color 160ms, transform 140ms var(--hud-ease-island); }
@container (width < 340px) {
  .axis:has([role=tooltip]) { justify-content: center; }
  .axis:has([role=tooltip]) span:not([role=tooltip]) { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .segment, .milestone { transition: none; }
  .milestone:active { transform: none; }
}
</style>
