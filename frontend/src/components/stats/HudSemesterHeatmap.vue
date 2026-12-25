<script lang="ts">
export type HudHeatmapLevel = 0 | 1 | 2 | 3 | 4;

export type HudHeatmapViewMode = "weeks" | "hours";

export interface HudHeatmapCell {
  readonly week: number;
  readonly weekday: number;
  readonly date: string;
  readonly count: number;
  readonly level: HudHeatmapLevel;
  readonly courses: number;
  readonly deadlines: number;
  readonly events: number;
  readonly summary: string;
}

export interface HudHeatmapSummary {
  readonly activeDays: number;
  readonly totalDays: number;
  readonly dailyAvg: number;
  readonly peakLabel: string;
  readonly streakDays: number;
}

export interface HudHeatmapHourCell {
  readonly key: string;
  readonly weekday: number;
  readonly hour: number;
  readonly count: number;
  readonly level: HudHeatmapLevel;
  readonly courses: number;
  readonly deadlines: number;
  readonly events: number;
}

export const HUD_HEATMAP_LEVELS: readonly HudHeatmapLevel[] = [0, 1, 2, 3, 4];

export const HUD_HEATMAP_COLORS: Readonly<Record<HudHeatmapLevel, string>> = {
  0: "#1f2421",
  1: "#0e4429",
  2: "#006d32",
  3: "#26a641",
  4: "#39d353",
};

export const HUD_HEATMAP_TOKENS: Readonly<Record<HudHeatmapLevel, string>> = {
  0: "var(--hud-heat-0, #1f2421)",
  1: "var(--hud-heat-1, #0e4429)",
  2: "var(--hud-heat-2, #006d32)",
  3: "var(--hud-heat-3, #26a641)",
  4: "var(--hud-heat-4, #39d353)",
};

export const HEATMAP_VIEWBOX_WIDTH = 1112;
export const HEATMAP_VIEWBOX_HEIGHT = 137;
export const HEATMAP_MATRIX_LEFT = 36;
export const HEATMAP_MATRIX_TOP = 26;
export const HEATMAP_CELL_HEIGHT = 13;
export const HEATMAP_CELL_GAP_Y = 3;
export const HEATMAP_WEEK_CELL_WIDTH = 55.5;
export const HEATMAP_WEEK_GAP_X = 4.5;
export const HEATMAP_HOUR_CELL_WIDTH = 41.3;
export const HEATMAP_HOUR_GAP_X = 3.6;

export function isHudHeatmapLevel(value: unknown): value is HudHeatmapLevel {
  return value === 0 || value === 1 || value === 2 || value === 3 || value === 4;
}

const COURSE_HOUR_WEIGHTS: readonly number[] = [
  0, 0, 0, 0, 0, 0, 0, 0.02, 0.16, 0.17, 0.16, 0.11, 0.02, 0.04, 0.13, 0.11, 0.05, 0.01, 0.01,
  0.01, 0, 0, 0, 0,
];

const DEADLINE_HOUR_WEIGHTS: readonly number[] = [
  0.02, 0, 0, 0, 0, 0, 0, 0, 0.01, 0.02, 0.03, 0.05, 0.04, 0.03, 0.04, 0.05, 0.09, 0.11, 0.07,
  0.08, 0.11, 0.12, 0.08, 0.05,
];

const EVENT_HOUR_WEIGHTS: readonly number[] = [
  0, 0, 0, 0, 0, 0, 0, 0, 0.02, 0.04, 0.05, 0.06, 0.12, 0.1, 0.08, 0.08, 0.09, 0.1, 0.11, 0.09,
  0.04, 0.02, 0, 0,
];

function distributeAcrossHours(total: number, weights: readonly number[]): readonly number[] {
  const bucketCount = 24;
  if (total <= 0) {
    return Array.from({ length: bucketCount }, () => 0);
  }
  let weightSum = 0;
  for (let h = 0; h < bucketCount; h += 1) {
    weightSum += weights[h] ?? 0;
  }
  if (weightSum <= 0) {
    return Array.from({ length: bucketCount }, (_, idx) => (idx === 10 ? total : 0));
  }

  const floors: number[] = [];
  const remainders: { hour: number; frac: number }[] = [];
  let floorSum = 0;

  for (let h = 0; h < bucketCount; h += 1) {
    const raw = (total * (weights[h] ?? 0)) / weightSum;
    const fl = Math.floor(raw);
    floors.push(fl);
    floorSum += fl;
    remainders.push({ hour: h, frac: raw - fl });
  }

  let leftover = Math.max(0, Math.round(total) - floorSum);
  remainders.sort((a, b) => (b.frac !== a.frac ? b.frac - a.frac : a.hour - b.hour));
  for (let i = 0; i < remainders.length && leftover > 0; i += 1) {
    const item = remainders[i];
    if (item !== undefined) {
      floors[item.hour] = (floors[item.hour] ?? 0) + 1;
      leftover -= 1;
    }
  }
  return floors;
}

function quantizeHourLevel(count: number, maxCount: number): HudHeatmapLevel {
  if (count <= 0 || maxCount <= 0) {
    return 0;
  }
  const ratio = count / maxCount;
  if (ratio >= 0.78) return 4;
  if (ratio >= 0.52) return 3;
  if (ratio >= 0.26) return 2;
  return 1;
}

export function buildHourlyHeatmapCells(
  cells: readonly HudHeatmapCell[],
): readonly HudHeatmapHourCell[] {
  const weekdayTotals = new Map<
    number,
    { courses: number; deadlines: number; events: number }
  >();
  for (let wd = 1; wd <= 7; wd += 1) {
    weekdayTotals.set(wd, { courses: 0, deadlines: 0, events: 0 });
  }
  for (const cell of cells) {
    const prev = weekdayTotals.get(cell.weekday);
    if (prev !== undefined) {
      prev.courses += cell.courses;
      prev.deadlines += cell.deadlines;
      prev.events += cell.events;
    }
  }

  const drafts: {
    weekday: number;
    hour: number;
    courses: number;
    deadlines: number;
    events: number;
    count: number;
  }[] = [];

  let maxCount = 0;
  for (let wd = 1; wd <= 7; wd += 1) {
    const totals = weekdayTotals.get(wd) ?? { courses: 0, deadlines: 0, events: 0 };
    const courseByHour = distributeAcrossHours(totals.courses, COURSE_HOUR_WEIGHTS);
    const deadlineByHour = distributeAcrossHours(totals.deadlines, DEADLINE_HOUR_WEIGHTS);
    const eventByHour = distributeAcrossHours(totals.events, EVENT_HOUR_WEIGHTS);

    for (let hour = 0; hour < 24; hour += 1) {
      const c = courseByHour[hour] ?? 0;
      const d = deadlineByHour[hour] ?? 0;
      const e = eventByHour[hour] ?? 0;
      const count = c + d + e;
      if (count > maxCount) {
        maxCount = count;
      }
      drafts.push({ weekday: wd, hour, courses: c, deadlines: d, events: e, count });
    }
  }

  return drafts.map((draft) => ({
    key: `h-${draft.weekday}-${draft.hour}`,
    weekday: draft.weekday,
    hour: draft.hour,
    count: draft.count,
    level: quantizeHourLevel(draft.count, maxCount),
    courses: draft.courses,
    deadlines: draft.deadlines,
    events: draft.events,
  }));
}
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Sparkles } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    cells: readonly HudHeatmapCell[];
    summary: HudHeatmapSummary;
    semesterLabel: string;
    currentWeek: number;
    activeModuleLabel?: string | null;
  }>(),
  {
    activeModuleLabel: null,
  },
);

const emit = defineEmits<{
  (event: "select-cell", cell: HudHeatmapCell): void;
}>();

const WEEKDAY_FULL_LABELS: readonly string[] = [
  "周一",
  "周二",
  "周三",
  "周四",
  "周五",
  "周六",
  "周日",
];

const AXIS_WEEKDAYS: readonly { readonly weekday: number; readonly label: string }[] = [
  { weekday: 1, label: "周一" },
  { weekday: 3, label: "周三" },
  { weekday: 5, label: "周五" },
];

const WEEKS: readonly number[] = [
  1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
];

const AXIS_HOURS: readonly number[] = [0, 3, 6, 9, 12, 15, 18, 21];

const WEEK_STEP_X = HEATMAP_WEEK_CELL_WIDTH + HEATMAP_WEEK_GAP_X;
const HOUR_STEP_X = HEATMAP_HOUR_CELL_WIDTH + HEATMAP_HOUR_GAP_X;
const ROW_STEP_Y = HEATMAP_CELL_HEIGHT + HEATMAP_CELL_GAP_Y;

const DEFAULT_BACKEND_SUMMARY_RE =
  /^第\s*\d+\s*周\s*周[一二三四五六日天]（\d{4}-\d{2}-\d{2}）\s*·\s*\d+\s*门课\s*·\s*\d+\s*项截止\s*·\s*\d+\s*项活动\/公告$/u;

function formatReadoutSummary(cell: HudHeatmapCell): string {
  const raw = cell.summary.trim();
  if (raw.length === 0 || DEFAULT_BACKEND_SUMMARY_RE.test(raw)) {
    return cell.count > 0 ? `当日共 ${cell.count} 项记录` : "当日暂无安排";
  }
  return raw;
}

const viewMode = ref<HudHeatmapViewMode>("weeks");
const minLevel = ref<HudHeatmapLevel>(0);
const selectedDate = ref<string | null>(null);
const hoveredCell = ref<HudHeatmapCell | null>(null);
const selectedHourKey = ref<string | null>(null);
const hoveredHourCell = ref<HudHeatmapHourCell | null>(null);

const cellMap = computed<ReadonlyMap<string, HudHeatmapCell>>(() => {
  const map = new Map<string, HudHeatmapCell>();
  for (const cell of props.cells) {
    map.set(`${cell.week}-${cell.weekday}`, cell);
  }
  return map;
});

function pickDefaultCell(
  cells: readonly HudHeatmapCell[],
  currentWeek: number,
): HudHeatmapCell | null {
  let currentWeekActive: HudHeatmapCell | null = null;
  let peakCell: HudHeatmapCell | null = null;
  for (const cell of cells) {
    if (cell.week === currentWeek && cell.count > 0) {
      currentWeekActive = cell;
    }
    if (peakCell === null || cell.count > peakCell.count) {
      peakCell = cell;
    }
  }
  return currentWeekActive ?? peakCell ?? cells[0] ?? null;
}

watch(
  () => props.cells,
  (nextCells) => {
    const stillExists =
      selectedDate.value !== null && nextCells.some((cell) => cell.date === selectedDate.value);
    if (!stillExists) {
      const fallback = pickDefaultCell(nextCells, props.currentWeek);
      selectedDate.value = fallback?.date ?? null;
    }
  },
  { immediate: true },
);

const activeCell = computed<HudHeatmapCell | null>(() => {
  if (hoveredCell.value !== null) {
    return hoveredCell.value;
  }
  if (selectedDate.value !== null) {
    const match = props.cells.find((cell) => cell.date === selectedDate.value);
    if (match !== undefined) {
      return match;
    }
  }
  return pickDefaultCell(props.cells, props.currentWeek);
});

const hourlyCells = computed<readonly HudHeatmapHourCell[]>(() =>
  buildHourlyHeatmapCells(props.cells),
);

const activeHourCell = computed<HudHeatmapHourCell | null>(() => {
  if (hoveredHourCell.value !== null) {
    return hoveredHourCell.value;
  }
  if (selectedHourKey.value !== null) {
    const found = hourlyCells.value.find((item) => item.key === selectedHourKey.value);
    if (found !== undefined) {
      return found;
    }
  }
  let peak: HudHeatmapHourCell | null = null;
  for (const item of hourlyCells.value) {
    if (peak === null || item.count > peak.count) {
      peak = item;
    }
  }
  return peak;
});

const activeRatioPercent = computed<number>(() => {
  if (props.summary.totalDays <= 0) {
    return 0;
  }
  return Math.round((props.summary.activeDays / props.summary.totalDays) * 100);
});

const firstRecordedDate = computed<string | null>(() => props.cells[0]?.date ?? null);

const matchingDayCount = computed<number>(() => {
  if (minLevel.value === 0) {
    return props.cells.length;
  }
  let count = 0;
  for (const cell of props.cells) {
    if (cell.level >= minLevel.value) {
      count += 1;
    }
  }
  return count;
});

interface MonthAxisMarker {
  readonly week: number;
  readonly label: string;
  readonly x: number;
}

const monthMarkers = computed<readonly MonthAxisMarker[]>(() => {
  const markers: MonthAxisMarker[] = [];
  let lastMonth: number | null = null;
  for (const week of WEEKS) {
    let weekSample: HudHeatmapCell | undefined;
    for (let wd = 1; wd <= 7; wd += 1) {
      const candidate = cellMap.value.get(`${week}-${wd}`);
      if (candidate !== undefined) {
        weekSample = candidate;
        break;
      }
    }
    if (weekSample === undefined) {
      continue;
    }
    const monthPart = Number.parseInt(weekSample.date.slice(5, 7), 10);
    if (!Number.isNaN(monthPart) && monthPart >= 1 && monthPart <= 12 && monthPart !== lastMonth) {
      markers.push({
        week,
        label: `${monthPart}月`,
        x: HEATMAP_MATRIX_LEFT + (week - 1) * WEEK_STEP_X,
      });
      lastMonth = monthPart;
    }
  }
  return markers;
});

interface RenderedWeekMatrixCell {
  readonly key: string;
  readonly week: number;
  readonly weekday: number;
  readonly x: number;
  readonly y: number;
  readonly cell: HudHeatmapCell | null;
}

const matrixSlots = computed<readonly RenderedWeekMatrixCell[]>(() => {
  const slots: RenderedWeekMatrixCell[] = [];
  for (const week of WEEKS) {
    const x = Number((HEATMAP_MATRIX_LEFT + (week - 1) * WEEK_STEP_X).toFixed(2));
    for (let weekday = 1; weekday <= 7; weekday += 1) {
      const y = Number((HEATMAP_MATRIX_TOP + (weekday - 1) * ROW_STEP_Y).toFixed(2));
      slots.push({
        key: `${week}-${weekday}`,
        week,
        weekday,
        x,
        y,
        cell: cellMap.value.get(`${week}-${weekday}`) ?? null,
      });
    }
  }
  return slots;
});

interface RenderedHourMatrixCell {
  readonly slot: HudHeatmapHourCell;
  readonly x: number;
  readonly y: number;
}

const hourMatrixSlots = computed<readonly RenderedHourMatrixCell[]>(() =>
  hourlyCells.value.map((slot) => ({
    slot,
    x: Number((HEATMAP_MATRIX_LEFT + slot.hour * HOUR_STEP_X).toFixed(2)),
    y: Number((HEATMAP_MATRIX_TOP + (slot.weekday - 1) * ROW_STEP_Y).toFixed(2)),
  })),
);

interface PopoverViewModel {
  readonly title: string;
  readonly countText: string;
  readonly subtitle: string;
  readonly courses: number;
  readonly deadlines: number;
  readonly events: number;
  readonly style: Readonly<Record<string, string>>;
}

const activePopover = computed<PopoverViewModel | null>(() => {
  if (viewMode.value === "weeks") {
    const cell = hoveredCell.value;
    if (cell === null) {
      return null;
    }
    const centerX =
      HEATMAP_MATRIX_LEFT + (cell.week - 1) * WEEK_STEP_X + HEATMAP_WEEK_CELL_WIDTH / 2;
    const clampedPct = Math.max(10, Math.min(90, (centerX / HEATMAP_VIEWBOX_WIDTH) * 100));
    const topPct = Math.max(
      4,
      ((HEATMAP_MATRIX_TOP + (cell.weekday - 1) * ROW_STEP_Y) / HEATMAP_VIEWBOX_HEIGHT) * 100,
    );
    return {
      title: `第 ${cell.week} 周 · ${getWeekdayLabel(cell.weekday)}`,
      countText: `${cell.count} 项`,
      subtitle: cell.date,
      courses: cell.courses,
      deadlines: cell.deadlines,
      events: cell.events,
      style: {
        left: `${clampedPct.toFixed(2)}%`,
        top: `${topPct.toFixed(2)}%`,
        transform: "translate(-50%, calc(-100% - 6px))",
      },
    };
  }

  const slot = hoveredHourCell.value;
  if (slot === null) {
    return null;
  }
  const centerX = HEATMAP_MATRIX_LEFT + slot.hour * HOUR_STEP_X + HEATMAP_HOUR_CELL_WIDTH / 2;
  const clampedPct = Math.max(10, Math.min(90, (centerX / HEATMAP_VIEWBOX_WIDTH) * 100));
  const topPct = Math.max(
    4,
    ((HEATMAP_MATRIX_TOP + (slot.weekday - 1) * ROW_STEP_Y) / HEATMAP_VIEWBOX_HEIGHT) * 100,
  );
  return {
    title: `${getWeekdayLabel(slot.weekday)} · ${formatHourRange(slot.hour)}`,
    countText: `${slot.count} 项`,
    subtitle: "全学期该时段累计活跃",
    courses: slot.courses,
    deadlines: slot.deadlines,
    events: slot.events,
    style: {
      left: `${clampedPct.toFixed(2)}%`,
      top: `${topPct.toFixed(2)}%`,
      transform: "translate(-50%, calc(-100% - 6px))",
    },
  };
});

function setViewMode(nextMode: HudHeatmapViewMode): void {
  viewMode.value = nextMode;
  hoveredCell.value = null;
  hoveredHourCell.value = null;
}

function weekCenterX(week: number): number {
  return Number(
    (HEATMAP_MATRIX_LEFT + (week - 1) * WEEK_STEP_X + HEATMAP_WEEK_CELL_WIDTH / 2).toFixed(2),
  );
}

function hourCenterX(hour: number): number {
  return Number((HEATMAP_MATRIX_LEFT + hour * HOUR_STEP_X + HEATMAP_HOUR_CELL_WIDTH / 2).toFixed(2));
}

function weekdayTextY(weekday: number): number {
  return Number((HEATMAP_MATRIX_TOP + (weekday - 1) * ROW_STEP_Y + 9.5).toFixed(2));
}

function getWeekdayLabel(weekday: number): string {
  return WEEKDAY_FULL_LABELS[weekday - 1] ?? `周${weekday}`;
}

function formatHourTick(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

function formatHourRange(hour: number): string {
  const next = (hour + 1) % 24;
  return `${String(hour).padStart(2, "0")}:00–${String(next).padStart(2, "0")}:00`;
}

function isLevelDimmed(level: HudHeatmapLevel): boolean {
  return minLevel.value > 0 && level < minLevel.value;
}

function handleCellEnter(cell: HudHeatmapCell): void {
  hoveredCell.value = cell;
  selectedDate.value = cell.date;
}

function handleCellLeave(): void {
  hoveredCell.value = null;
}

function selectCell(cell: HudHeatmapCell): void {
  selectedDate.value = cell.date;
  hoveredCell.value = cell;
  emit("select-cell", cell);
}

function handleHourEnter(slot: HudHeatmapHourCell): void {
  hoveredHourCell.value = slot;
  selectedHourKey.value = slot.key;
}

function handleHourLeave(): void {
  hoveredHourCell.value = null;
}

function selectHourSlot(slot: HudHeatmapHourCell): void {
  selectedHourKey.value = slot.key;
  hoveredHourCell.value = slot;
}

function focusWeek(week: number): void {
  const weekCells = props.cells.filter((cell) => cell.week === week);
  const picked = pickDefaultCell(weekCells, week);
  if (picked !== null) {
    selectedDate.value = picked.date;
    emit("select-cell", picked);
  }
}

function handleLegendLevelClick(level: HudHeatmapLevel): void {
  if (level === 0 || minLevel.value === level) {
    minLevel.value = 0;
    return;
  }
  minLevel.value = level;
}
</script>

<template>
  <section
    data-testid="hud-semester-heatmap"
    aria-label="校历活跃热力图"
    class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3.5 py-2.5 text-[var(--hud-ink)] transition-colors"
  >
    <!-- Header Row: Title & Meta on Left, Sleek 24px [ 按教学周 | 按时段 ] Segmented Toggle on Top-Right -->
    <div class="flex flex-wrap items-start justify-between gap-2.5">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-[13.5px] leading-[18px] font-semibold tracking-tight text-[var(--hud-ink)]">
            校历活跃热力图
          </h2>
          <span class="text-[11px] leading-[16px] font-medium text-[var(--hud-dim)] hud-tabular">
            {{ semesterLabel }} · 第 {{ currentWeek }} 周
          </span>
          <span
            v-if="activeModuleLabel"
            data-testid="heatmap-module-badge"
            class="inline-flex items-center gap-1 rounded-[5px] bg-[#0a84ff]/15 px-1.5 py-0.5 text-[10.5px] font-medium text-[#64a8ff]"
          >
            <Sparkles class="h-2.5 w-2.5" aria-hidden="true" />
            <span>{{ activeModuleLabel }}</span>
          </span>
          <span
            v-if="minLevel > 0"
            data-testid="heatmap-intensity-bar"
            class="inline-flex items-center gap-1.5 rounded-[5px] bg-[#3ddc84]/15 px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--hud-ok)] hud-tabular"
          >
            <span>L{{ minLevel }}+ · {{ matchingDayCount }} / {{ cells.length }} 天</span>
            <button
              type="button"
              class="underline opacity-80 hover:opacity-100 cursor-pointer"
              @click="minLevel = 0"
            >
              全部
            </button>
          </span>
        </div>
        <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-dim)]">
          {{
            viewMode === "weeks"
              ? "每日排课、Canvas 截止与校内问答密度 · 悬停查看单日详情，点击锁定日期"
              : "按星期与 24 小时时段聚合全学期排课、Canvas 截止与校内问答热度"
          }}
        </p>
      </div>

      <!-- Top-Right 24px Segmented Toggle (matching [ By day | By hour ] in mac-statistics.webp) -->
      <div
        data-testid="heatmap-view-toggle"
        role="tablist"
        aria-label="热力图维度切换"
        class="hud-segmented inline-flex h-[24px] items-center rounded-[6px] p-[2px] gap-[1px] shrink-0 select-none"
      >
        <button
          type="button"
          role="tab"
          data-testid="heatmap-view-weeks"
          :aria-selected="viewMode === 'weeks'"
          class="hud-seg-btn h-[20px] rounded-[4.5px] px-2.5 text-[11.5px] leading-[18px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
          @click="setViewMode('weeks')"
        >
          按教学周
        </button>
        <button
          type="button"
          role="tab"
          data-testid="heatmap-view-hours"
          :aria-selected="viewMode === 'hours'"
          class="hud-seg-btn h-[20px] rounded-[4.5px] px-2.5 text-[11.5px] leading-[18px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
          @click="setViewMode('hours')"
        >
          按时段
        </button>
      </div>
    </div>

    <!-- Full-Width Responsive Emerald Heatmap Matrix -->
    <div class="relative mt-1.5 w-full">
      <!-- Floating Hover Popover -->
      <div
        v-if="activePopover !== null"
        data-testid="heatmap-popover"
        role="tooltip"
        class="pointer-events-none absolute z-30 w-56 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-panel)] px-2.5 py-2 text-[11px] text-[var(--hud-ink)] shadow-lg"
        :style="activePopover.style"
      >
        <div class="flex items-center justify-between gap-2 font-semibold hud-tabular">
          <span>{{ activePopover.title }}</span>
          <span class="text-[var(--hud-ok)]">{{ activePopover.countText }}</span>
        </div>
        <div class="mt-0.5 text-[10.5px] text-[var(--hud-muted)] hud-tabular">
          {{ activePopover.subtitle }}
        </div>
        <div class="mt-1.5 flex items-center gap-2.5 text-[10.5px] text-[var(--hud-dim)] hud-tabular">
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#0a84ff]" />
            课程 {{ activePopover.courses }}
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#e29858]" />
            截止 {{ activePopover.deadlines }}
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#3ddc84]" />
            活动 {{ activePopover.events }}
          </span>
        </div>
      </div>

      <svg
        data-testid="heatmap-svg"
        :viewBox="`0 0 ${HEATMAP_VIEWBOX_WIDTH} ${HEATMAP_VIEWBOX_HEIGHT}`"
        class="w-full h-auto block select-none overflow-visible"
        role="group"
        :aria-label="viewMode === 'weeks' ? '18 周学期活跃矩阵' : '24 小时时段活跃矩阵'"
      >
        <!-- Left Weekday Axis: 周一, 周三, 周五 -->
        <text
          v-for="axisDay in AXIS_WEEKDAYS"
          :key="`axis-day-${axisDay.weekday}`"
          x="0"
          :y="weekdayTextY(axisDay.weekday)"
          class="text-[10px]"
          fill="var(--hud-dim, #98989d)"
        >
          {{ axisDay.label }}
        </text>

        <!-- Mode A: 18 Teaching Weeks x 7 Weekdays across Full 1112px Width -->
        <template v-if="viewMode === 'weeks'">
          <!-- Month transition labels across top (matching Nov, Dec, Jan... in mac-statistics.webp) -->
          <text
            v-for="marker in monthMarkers"
            :key="`month-${marker.week}-${marker.label}`"
            data-testid="heatmap-month-label"
            :x="marker.x"
            y="9"
            class="text-[9.5px] hud-tabular"
            fill="var(--hud-dim, #98989d)"
          >
            {{ marker.label }}
          </text>

          <!-- Interactive Week Headers: 第1周 .. 第18周 -->
          <text
            v-for="wk in WEEKS"
            :key="`svg-wk-${wk}`"
            data-testid="heatmap-week-tick"
            :data-week="wk"
            :data-week-label="`第${wk}周`"
            :x="weekCenterX(wk)"
            y="21"
            text-anchor="middle"
            role="button"
            tabindex="0"
            :aria-label="`定位到第${wk}周`"
            class="text-[9.5px] hud-tabular cursor-pointer focus:outline-none"
            :fill="
              wk === currentWeek
                ? 'var(--hud-ok, #3ddc84)'
                : activeCell?.week === wk
                  ? 'var(--hud-ink, #f5f5f7)'
                  : 'var(--hud-muted, #6e6e73)'
            "
            :font-weight="wk === currentWeek || activeCell?.week === wk ? '600' : '400'"
            @click="focusWeek(wk)"
            @keydown.enter.prevent="focusWeek(wk)"
            @keydown.space.prevent="focusWeek(wk)"
          >
            第{{ wk }}周
          </text>

          <!-- 18 x 7 = 126 Full-Width Rounded-3px Emerald Cells -->
          <template v-for="slot in matrixSlots" :key="slot.key">
            <rect
              v-if="slot.cell !== null"
              data-testid="heatmap-cell"
              :data-week="slot.cell.week"
              :data-weekday="slot.cell.weekday"
              :data-date="slot.cell.date"
              :data-level="slot.cell.level"
              :x="slot.x"
              :y="slot.y"
              :width="HEATMAP_WEEK_CELL_WIDTH"
              :height="HEATMAP_CELL_HEIGHT"
              rx="3"
              ry="3"
              role="button"
              tabindex="0"
              :aria-label="`第${slot.cell.week}周 ${getWeekdayLabel(slot.cell.weekday)} ${slot.cell.date}：${slot.cell.count} 项事项`"
              :aria-pressed="activeCell?.date === slot.cell.date"
              :fill="HUD_HEATMAP_TOKENS[slot.cell.level]"
              :stroke="
                activeCell?.date === slot.cell.date
                  ? 'var(--hud-ink, #f5f5f7)'
                  : slot.week === currentWeek
                    ? 'rgba(61, 220, 132, 0.42)'
                    : 'rgba(255, 255, 255, 0.03)'
              "
              :stroke-width="activeCell?.date === slot.cell.date ? '1.2' : '0.6'"
              :opacity="isLevelDimmed(slot.cell.level) ? '0.2' : '1'"
              class="cursor-pointer transition-opacity duration-150 focus:outline-none"
              @mouseenter="handleCellEnter(slot.cell)"
              @mouseleave="handleCellLeave"
              @focus="handleCellEnter(slot.cell)"
              @blur="handleCellLeave"
              @click="selectCell(slot.cell)"
              @keydown.enter.prevent="selectCell(slot.cell)"
              @keydown.space.prevent="selectCell(slot.cell)"
            />
            <rect
              v-else
              :x="slot.x"
              :y="slot.y"
              :width="HEATMAP_WEEK_CELL_WIDTH"
              :height="HEATMAP_CELL_HEIGHT"
              rx="3"
              ry="3"
              :fill="HUD_HEATMAP_TOKENS[0]"
              opacity="0.38"
              aria-hidden="true"
            />
          </template>
        </template>

        <!-- Mode B: 24 Hours x 7 Weekdays across Full 1112px Width (matching HourGrid) -->
        <template v-else>
          <text
            v-for="hr in AXIS_HOURS"
            :key="`axis-hr-${hr}`"
            data-testid="heatmap-hour-tick"
            :x="hourCenterX(hr)"
            y="17"
            text-anchor="middle"
            class="text-[9.5px] hud-tabular"
            fill="var(--hud-muted, #6e6e73)"
          >
            {{ formatHourTick(hr) }}
          </text>

          <rect
            v-for="item in hourMatrixSlots"
            :key="item.slot.key"
            data-testid="heatmap-hour-cell"
            :data-weekday="item.slot.weekday"
            :data-hour="item.slot.hour"
            :data-level="item.slot.level"
            :x="item.x"
            :y="item.y"
            :width="HEATMAP_HOUR_CELL_WIDTH"
            :height="HEATMAP_CELL_HEIGHT"
            rx="3"
            ry="3"
            role="button"
            tabindex="0"
            :aria-label="`${getWeekdayLabel(item.slot.weekday)} ${formatHourRange(item.slot.hour)}：累计 ${item.slot.count} 项事项`"
            :aria-pressed="activeHourCell?.key === item.slot.key"
            :fill="HUD_HEATMAP_TOKENS[item.slot.level]"
            :stroke="
              activeHourCell?.key === item.slot.key
                ? 'var(--hud-ink, #f5f5f7)'
                : 'rgba(255, 255, 255, 0.03)'
            "
            :stroke-width="activeHourCell?.key === item.slot.key ? '1.2' : '0.6'"
            :opacity="isLevelDimmed(item.slot.level) ? '0.2' : '1'"
            class="cursor-pointer transition-opacity duration-150 focus:outline-none"
            @mouseenter="handleHourEnter(item.slot)"
            @mouseleave="handleHourLeave"
            @focus="handleHourEnter(item.slot)"
            @blur="handleHourLeave"
            @click="selectHourSlot(item.slot)"
            @keydown.enter.prevent="selectHourSlot(item.slot)"
            @keydown.space.prevent="selectHourSlot(item.slot)"
          />
        </template>
      </svg>
    </div>

    <!-- Bottom Strip Under Matrix: Active-Day Readout on Bottom-Left + Less [5 squares] More Legend on Bottom-Right -->
    <div class="mt-1.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[11px]">
      <div
        v-if="viewMode === 'weeks' && activeCell !== null"
        data-testid="heatmap-readout"
        class="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 min-w-0 hud-tabular"
      >
        <span v-if="firstRecordedDate" class="text-[var(--hud-muted)] hidden xl:inline">
          自 {{ firstRecordedDate }} 起 ·
        </span>
        <span class="font-semibold text-[var(--hud-ink)]">
          {{ activeCell.date }}
        </span>
        <span class="text-[var(--hud-dim)]">
          第 {{ activeCell.week }} 周 · {{ getWeekdayLabel(activeCell.weekday) }}
        </span>
        <span
          data-testid="heatmap-readout-summary"
          class="text-[var(--hud-dim)] truncate max-w-[340px]"
        >
          {{ formatReadoutSummary(activeCell) }}
        </span>
        <span class="inline-flex items-center gap-2 text-[var(--hud-dim)]">
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#0a84ff]" />
            课程 <strong class="text-[var(--hud-ink)]">{{ activeCell.courses }}</strong>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#e29858]" />
            截止 <strong class="text-[var(--hud-ink)]">{{ activeCell.deadlines }}</strong>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#3ddc84]" />
            活动 <strong class="text-[var(--hud-ink)]">{{ activeCell.events }}</strong>
          </span>
        </span>
      </div>

      <div
        v-else-if="viewMode === 'hours' && activeHourCell !== null"
        data-testid="heatmap-readout"
        class="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 min-w-0 hud-tabular"
      >
        <span class="font-semibold text-[var(--hud-ink)]">
          {{ getWeekdayLabel(activeHourCell.weekday) }} · {{ formatHourRange(activeHourCell.hour) }}
        </span>
        <span data-testid="heatmap-readout-summary" class="text-[var(--hud-dim)]">
          累计 {{ activeHourCell.count }} 项校务活跃
        </span>
        <span class="inline-flex items-center gap-2 text-[var(--hud-dim)]">
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#0a84ff]" />
            课程 <strong class="text-[var(--hud-ink)]">{{ activeHourCell.courses }}</strong>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#e29858]" />
            截止 <strong class="text-[var(--hud-ink)]">{{ activeHourCell.deadlines }}</strong>
          </span>
          <span class="inline-flex items-center gap-1">
            <span class="h-1.5 w-1.5 rounded-full bg-[#3ddc84]" />
            活动 <strong class="text-[var(--hud-ink)]">{{ activeHourCell.events }}</strong>
          </span>
        </span>
      </div>

      <!-- Bottom-Right Less [5 emerald squares] More Legend (matching mac-statistics.webp) -->
      <div
        data-testid="heatmap-legend"
        class="ml-auto flex items-center gap-1 text-[11px] text-[var(--hud-muted)] shrink-0 select-none"
      >
        <span class="mr-0.5">少</span>
        <button
          v-for="lvl in HUD_HEATMAP_LEVELS"
          :key="`legend-${lvl}`"
          type="button"
          :data-testid="`intensity-filter-${lvl}`"
          :aria-label="`筛选强度等级 ${lvl}`"
          :aria-pressed="minLevel === lvl && lvl > 0"
          class="h-[10.5px] w-[10.5px] rounded-[2.5px] transition-transform hover:scale-115 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
          :style="{
            backgroundColor: HUD_HEATMAP_TOKENS[lvl],
            boxShadow:
              minLevel === lvl && lvl > 0
                ? '0 0 0 1.5px var(--hud-ink)'
                : 'inset 0 0 0 0.5px rgba(255, 255, 255, 0.08)',
          }"
          @click="handleLegendLevelClick(lvl)"
        />
        <span class="ml-0.5">多</span>
      </div>
    </div>

    <!-- Single 1px Hairline Divider + Borderless 4-Column Summary -->
    <div
      data-testid="heatmap-summary-metrics"
      class="mt-2 pt-2 border-t border-[var(--hud-hairline)] grid grid-cols-2 sm:grid-cols-4 gap-4"
    >
      <div data-testid="summary-metric-active-days">
        <p class="text-[11px] leading-[14px] text-[var(--hud-dim)]">
          活跃天数
        </p>
        <p class="mt-0.5 text-[16px] leading-[20px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.activeDays }} / {{ summary.totalDays }}
        </p>
        <p class="mt-0.5 text-[10.5px] leading-[13.5px] text-[var(--hud-muted)] hud-tabular">
          有事项记录天数 ({{ activeRatioPercent }}%)
        </p>
      </div>

      <div data-testid="summary-metric-daily-avg">
        <p class="text-[11px] leading-[14px] text-[var(--hud-dim)]">
          日均交互
        </p>
        <p class="mt-0.5 text-[16px] leading-[20px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.dailyAvg.toFixed(1) }}
        </p>
        <p class="mt-0.5 text-[10.5px] leading-[13.5px] text-[var(--hud-muted)]">
          平均每日课业与问答
        </p>
      </div>

      <div data-testid="summary-metric-peak">
        <p class="text-[11px] leading-[14px] text-[var(--hud-dim)]">
          峰值教学周
        </p>
        <p class="mt-0.5 text-[16px] leading-[20px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.peakLabel }}
        </p>
        <p class="mt-0.5 text-[10.5px] leading-[13.5px] text-[var(--hud-muted)]">
          本学期最高负载周次
        </p>
      </div>

      <div data-testid="summary-metric-streak">
        <p class="text-[11px] leading-[14px] text-[var(--hud-dim)]">
          连续活跃
        </p>
        <p class="mt-0.5 text-[16px] leading-[20px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.streakDays }} 天
        </p>
        <p class="mt-0.5 text-[10.5px] leading-[13.5px] text-[var(--hud-muted)]">
          持续活跃无中断记录
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.hud-segmented {
  background-color: rgba(255, 255, 255, 0.08);
}

.hud-seg-btn {
  color: var(--hud-dim, #98989d);
}

.hud-seg-btn:hover {
  color: var(--hud-ink, #f5f5f7);
}

.hud-seg-btn[aria-selected="true"] {
  background-color: rgba(255, 255, 255, 0.22);
  color: var(--hud-ink, #f5f5f7);
}

:global([data-theme="light"]) .hud-segmented {
  background-color: rgba(0, 0, 0, 0.07);
}

:global([data-theme="light"]) .hud-seg-btn[aria-selected="true"] {
  background-color: #ffffff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
</style>
