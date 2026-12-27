<script setup lang="ts">
import { computed, ref } from "vue";

import type { summarizeWeek } from "../../utils/studyWeek";
import { TONGJI_SECTIONS } from "../../utils/timetable";

const props = defineProps<{ days: ReturnType<typeof summarizeWeek>["days"]; selected: number }>();
const emit = defineEmits<{ select: [weekday: number] }>();

const weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const chart = ref<HTMLElement>();
const preview = ref("");
const rows = computed(() => props.days.map(day => {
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
    case "ArrowLeft": section--; break;
    case "ArrowRight": section++; break;
    case "ArrowUp": weekday--; break;
    case "ArrowDown": weekday++; break;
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
    <div class="line axis" aria-hidden="true">
      <span>节次</span>
      <span v-for="{ section } in TONGJI_SECTIONS" :key="section" :data-section="section">{{ section }}</span>
      <span>合计</span>
    </div>
    <div v-for="row in rows" :key="row.weekday" class="line day" :data-weekday="row.weekday"
      :class="{ selected: selected === row.weekday }">
      <button type="button" class="label" :data-testid="'stats-day-' + row.weekday" data-section="0"
        :aria-label="row.label + ' ' + row.sections + ' 节'" :aria-pressed="selected === row.weekday"
        @keydown="moveFocus($event, row.weekday, 0)" @click="emit('select', row.weekday)">{{ row.label }}</button>
      <button v-for="cell in row.cells" :key="cell.id" type="button" class="slot" tabindex="-1"
        :data-section="cell.section" :aria-label="cell.description"
        :class="{ busy: cell.classes.length, conflict: cell.classes.length > 1, active: preview === cell.id }"
        @mouseenter="preview = cell.id" @mouseleave="preview = ''"
        @focus="preview = cell.id" @blur="preview = ''"
        @keydown="moveFocus($event, row.weekday, cell.section)" @click="emit('select', row.weekday)">
        <span v-if="preview === cell.id" role="tooltip" class="tip">
          <span>{{ cell.period }}</span>
          <span v-for="course in cell.classes" :key="course.id">
            <strong>{{ course.name }}</strong>
            <span>{{ course.detail }}</span>
          </span>
          <strong v-if="!cell.classes.length">空档</strong>
        </span>
      </button>
      <span class="count" aria-hidden="true">{{ row.sections }}</span>
    </div>
  </div>
</template>

<style scoped>
.occupancy {
  display: grid;
  grid-template-rows: 14px repeat(7, minmax(0, 1fr));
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
.line {
  display: grid;
  grid-template-columns: 30px repeat(4, minmax(0, 1fr)) 4px repeat(4, minmax(0, 1fr)) 4px repeat(4, minmax(0, 1fr)) 24px;
  column-gap: 3px;
}
[data-section="5"] { grid-column: 7; }
[data-section="9"] { grid-column: 12; }
.axis { align-items: center; font-size: 10px; }
.count { display: grid; align-items: center; }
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
  top: 50%;
  left: calc(100% + 7px);
  transform: translateY(-50%);
  width: max-content;
  max-width: min(250px, 43cqi);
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
.day:nth-child(-n+3) .tip { top: 0; transform: none; }
.day:nth-child(n+7) .tip { top: auto; bottom: 0; transform: none; }
.slot:nth-child(n+8) .tip { left: auto; right: calc(100% + 7px); }
@media (prefers-reduced-motion: reduce) {
  .occupancy * { transition: none; }
  .slot:active { transform: none; }
}
</style>
