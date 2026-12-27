<script setup lang="ts">
import { computed, ref } from "vue";

import type { summarizeWeek } from "../../utils/studyWeek";
import { TONGJI_SECTIONS } from "../../utils/timetable";

const props = defineProps<{ days: ReturnType<typeof summarizeWeek>["days"]; selected: number }>();
const emit = defineEmits<{ select: [weekday: number] }>();

const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const chart = ref<HTMLElement>();
const preview = ref("");
const columns = computed(() => props.days.map(day => {
  const label = weekdays[day.weekday - 1]!;
  const cells = TONGJI_SECTIONS.map(({ section, startTime, endTime }) => {
    const classes = day.courses
      .filter(course => course.startSection <= section && course.endSection >= section)
      .map(course => ({
        id: course.id,
        name: course.courseName,
        detail: [
          course.timeRange || `${TONGJI_SECTIONS[course.startSection - 1]!.startTime}–${TONGJI_SECTIONS[course.endSection - 1]!.endTime}`,
          course.room,
        ].filter(Boolean).join(" · "),
      }));
    const period = `${label} · 第 ${section} 节` + (classes.length ? "" : ` · ${startTime}–${endTime}`);
    const summary = classes.map(course => `${course.name} ${course.detail}`).join("、") || "空档";
    return { id: `${day.date}-${section}`, section, period, classes, description: `${period}，${summary}` };
  });
  return { weekday: day.weekday, label, sections: day.sections, cells };
}));

function moveFocus(event: KeyboardEvent, weekday: number, section: number) {
  switch (event.key) {
    case "ArrowLeft": weekday--; break;
    case "ArrowRight": weekday++; break;
    case "ArrowUp": section--; break;
    case "ArrowDown": section++; break;
    case "Home": section = 1; break;
    case "End": section = TONGJI_SECTIONS.length; break;
    default: return;
  }
  event.preventDefault();
  chart.value?.querySelector<HTMLElement>(`[data-weekday="${weekday}"] [data-section="${section}"]`)?.focus();
}
</script>

<template>
  <div ref="chart" class="occupancy" role="group" aria-label="每周上课时段" @keydown.esc="preview = ''">
    <div class="column axis" aria-hidden="true">
      <span>节次</span>
      <span v-for="{ section } in TONGJI_SECTIONS" :key="section" :data-section="section">第{{ section }}节</span>
    </div>
    <div v-for="day in columns" :key="day.weekday" class="column day" :data-weekday="day.weekday"
      :class="{ selected: selected === day.weekday }">
      <button type="button" class="label" :data-testid="'stats-day-' + day.weekday" data-section="0"
        :aria-label="day.label + ' ' + day.sections + ' 节'" :aria-pressed="selected === day.weekday"
        @keydown="moveFocus($event, day.weekday, 0)" @click="emit('select', day.weekday)">
        <span>{{ day.label }}</span><span class="count">{{ day.sections }}节</span>
      </button>
      <button v-for="cell in day.cells" :key="cell.id" type="button" class="slot" tabindex="-1"
        :data-section="cell.section" :aria-label="cell.description"
        :class="{ busy: cell.classes.length, conflict: cell.classes.length > 1, active: preview === cell.id }"
        @mouseenter="preview = cell.id" @mouseleave="preview = ''"
        @focus="preview = cell.id" @blur="preview = ''"
        @keydown="moveFocus($event, day.weekday, cell.section)" @click="emit('select', day.weekday)">
        <span v-if="preview === cell.id" role="tooltip" class="tip" :style="{ '--anchor': (cell.section - 1) * 100 / (TONGJI_SECTIONS.length - 1) + '%' }">
          <span>{{ cell.period }}</span>
          <span v-for="course in cell.classes" :key="course.id">
            <strong>{{ course.name }}</strong>
            <span>{{ course.detail }}</span>
          </span>
          <strong v-if="!cell.classes.length">空档</strong>
        </span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.occupancy {
  display: grid;
  grid-template-columns: 34px repeat(7, minmax(0, 1fr));
  gap: 3px;
  width: 100%;
  height: 100%;
  min-height: 0;
  min-width: 0;
  flex: 1;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  color: var(--hud-dim);
  text-align: center;
  container-type: inline-size;
}
.column {
  display: grid;
  grid-auto-flow: column;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: var(--head, 19px) repeat(4, minmax(0, 1fr)) 2px repeat(4, minmax(0, 1fr)) 2px repeat(4, minmax(0, 1fr));
  row-gap: 2px;
}
[data-section="5"] { grid-row: 7; }
[data-section="9"] { grid-row: 12; }
.axis { align-items: center; font-size: 10px; white-space: nowrap; }
.label { display: flex; align-items: center; justify-content: center; gap: 4px; white-space: nowrap; }
.count { font-size: 10px; color: var(--hud-dim); }
@container (max-width: 410px) {
  .column { --head: 23px; row-gap: 1px; }
  .label { flex-direction: column; gap: 1px; }
  .axis, .count { font-size: 9px; }
}
button {
  min-width: 0;
  min-height: 0;
  padding: 0;
  border: 0;
  border-radius: 3px;
  cursor: pointer;
  color: inherit;
  font: inherit;
}
.label, .count { transition: color .12s ease, background-color .12s ease; }
.selected .label { background: color-mix(in srgb, var(--foreground) 12%, transparent); }
.selected, .day:hover { color: var(--foreground); }
.selected .label, .selected .count { font-weight: 650; }
.slot {
  --tone: var(--desk-mint, #2dd4bf);
  --fill: color-mix(in srgb, var(--foreground) 7%, var(--surface));
  position: relative;
  background: var(--fill);
  transition: background-color .22s ease, transform .12s ease;
}
.slot:nth-child(n+6) { --tone: var(--desk-blue, #60a5fa); }
.slot:nth-child(n+10) { --tone: var(--desk-violet, #c084fc); }
.busy { --fill: color-mix(in srgb, var(--tone) 87%, var(--surface)); }
.selected .slot:not(.busy) { background: color-mix(in srgb, var(--foreground) 5%, var(--fill)); }
.slot.conflict { --fill: var(--desk-amber, #fb923c); }
.slot.active { z-index: 1; background: color-mix(in srgb, var(--foreground) 12%, var(--fill)); }
button:focus-visible { z-index: 1; outline: 1.5px solid var(--hud-ink-2); outline-offset: 0; }
.slot:active { transform: scale(.94); }
.tip {
  position: absolute;
  top: var(--anchor);
  left: calc(100% + 6px);
  transform: translateY(calc(-1 * var(--anchor)));
  width: max-content;
  max-width: min(250px, 45cqi);
  display: grid;
  gap: 4px;
  padding: 8px 10px;
  background: color-mix(in srgb, var(--overlay) 65%, var(--surface));
  box-shadow: 0 0 0 .5px color-mix(in srgb, var(--foreground) 10%, transparent), 0 5px 16px rgb(0 0 0 / .2);
  color: var(--hud-ink-2);
  border-radius: 8px;
  pointer-events: none;
  font-size: 11px;
  line-height: 1.4;
  text-align: left;
  overflow-wrap: anywhere;
}
.tip strong { display: block; color: var(--foreground); font-weight: 600; font-size: 12px; }
.day:nth-child(n+5) .tip { left: auto; right: calc(100% + 6px); }
@container (max-width: 410px) {
  .tip { padding: 6px 7px; gap: 3px; font-size: 10px; }
  .tip strong { font-size: 11px; }
}
@media (prefers-reduced-motion: reduce) {
  .occupancy * { transition: none; }
  .slot:active { transform: none; }
}
</style>
