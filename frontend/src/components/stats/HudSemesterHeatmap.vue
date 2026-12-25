<script lang="ts">
export type HudHeatmapLevel = 0 | 1 | 2 | 3 | 4;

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

export const HUD_HEATMAP_LEVELS: readonly HudHeatmapLevel[] = [0, 1, 2, 3, 4] as const;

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

export function isHudHeatmapLevel(value: unknown): value is HudHeatmapLevel {
  return value === 0 || value === 1 || value === 2 || value === 3 || value === 4;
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
] as const;

const AXIS_WEEKDAYS: readonly { readonly weekday: number; readonly label: string }[] = [
  { weekday: 1, label: "周一" },
  { weekday: 3, label: "周三" },
  { weekday: 5, label: "周五" },
] as const;

const WEEKS: readonly number[] = [
  1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
] as const;

const SVG_AXIS_WEEKS: readonly number[] = [1, 4, 7, 10, 13, 16, 18] as const;

const CELL_SIZE = 13;
const CELL_GAP = 3;
const CELL_STEP = CELL_SIZE + CELL_GAP;
const MATRIX_LEFT = 32;
const MATRIX_TOP = 18;
const SVG_WIDTH = MATRIX_LEFT + WEEKS.length * CELL_STEP - CELL_GAP + 18;
const SVG_HEIGHT = MATRIX_TOP + 7 * CELL_STEP - CELL_GAP + 2;

const DEFAULT_BACKEND_SUMMARY_RE =
  /^第\s*\d+\s*周\s*周[一二三四五六日天]（\d{4}-\d{2}-\d{2}）\s*·\s*\d+\s*门课\s*·\s*\d+\s*项截止\s*·\s*\d+\s*项活动\/公告$/u;

function formatReadoutSummary(cell: HudHeatmapCell): string {
  const raw = cell.summary.trim();
  if (raw.length === 0 || DEFAULT_BACKEND_SUMMARY_RE.test(raw)) {
    return cell.count > 0 ? `当日共 ${cell.count} 项记录` : "当日暂无安排";
  }
  return raw;
}

const minLevel = ref<HudHeatmapLevel>(0);
const selectedDate = ref<string | null>(null);
const hoveredCell = ref<HudHeatmapCell | null>(null);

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

interface RenderedMatrixCell {
  readonly key: string;
  readonly week: number;
  readonly weekday: number;
  readonly x: number;
  readonly y: number;
  readonly cell: HudHeatmapCell | null;
}

const matrixSlots = computed<readonly RenderedMatrixCell[]>(() => {
  const slots: RenderedMatrixCell[] = [];
  for (const week of WEEKS) {
    const x = MATRIX_LEFT + (week - 1) * CELL_STEP;
    for (let weekday = 1; weekday <= 7; weekday += 1) {
      const y = MATRIX_TOP + (weekday - 1) * CELL_STEP;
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

interface WeeklyLoadBucket {
  readonly week: number;
  readonly label: string;
  readonly total: number;
  readonly heightPercent: number;
}

const weeklyBuckets = computed<readonly WeeklyLoadBucket[]>(() => {
  const sums = new Map<number, number>();
  for (const week of WEEKS) {
    sums.set(week, 0);
  }
  for (const cell of props.cells) {
    sums.set(cell.week, (sums.get(cell.week) ?? 0) + cell.count);
  }
  let maxTotal = 1;
  for (const val of sums.values()) {
    if (val > maxTotal) {
      maxTotal = val;
    }
  }
  return WEEKS.map((week) => {
    const total = sums.get(week) ?? 0;
    const heightPercent = total <= 0 ? 8 : Math.max(14, Math.round((total / maxTotal) * 100));
    return {
      week,
      label: `第${week}周`,
      total,
      heightPercent,
    };
  });
});

const popoverStyle = computed<Record<string, string>>(() => {
  const cell = hoveredCell.value;
  if (cell === null) {
    return {};
  }
  const centerX = MATRIX_LEFT + (cell.week - 1) * CELL_STEP + CELL_SIZE / 2;
  const clampedLeft = Math.max(96, Math.min(SVG_WIDTH - 96, centerX));
  const topPx = Math.max(2, MATRIX_TOP + (cell.weekday - 1) * CELL_STEP - 6);
  return {
    left: `${clampedLeft}px`,
    top: `${topPx}px`,
    transform: "translate(-50%, -100%)",
  };
});

function weekCenterX(week: number): number {
  return MATRIX_LEFT + (week - 1) * CELL_STEP + CELL_SIZE / 2;
}

function weekdayTextY(weekday: number): number {
  return MATRIX_TOP + (weekday - 1) * CELL_STEP + 9.5;
}

function getWeekdayLabel(weekday: number): string {
  return WEEKDAY_FULL_LABELS[weekday - 1] ?? `周${weekday}`;
}

function isCellDimmed(cell: HudHeatmapCell): boolean {
  return minLevel.value > 0 && cell.level < minLevel.value;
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
    class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] p-4 text-[var(--hud-ink)] transition-colors"
  >
    <!-- Header Row: Title on Left, Emerald Legend on Top-Right -->
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-[14px] leading-[18px] font-semibold tracking-tight text-[var(--hud-ink)]">
            校历活跃热力图
          </h2>
          <span
            class="text-[11px] leading-[16px] font-medium text-[var(--hud-dim)] hud-tabular"
          >
            {{ semesterLabel }} · 第 {{ currentWeek }} 周
          </span>
          <span
            v-if="activeModuleLabel"
            data-testid="heatmap-module-badge"
            class="inline-flex items-center gap-1 rounded-[5px] bg-[#0a84ff]/15 px-1.5 py-0.5 text-[11px] font-medium text-[#64a8ff]"
          >
            <Sparkles class="h-2.5 w-2.5" aria-hidden="true" />
            <span>{{ activeModuleLabel }}</span>
          </span>
          <span
            v-if="minLevel > 0"
            data-testid="heatmap-intensity-bar"
            class="inline-flex items-center gap-1.5 rounded-[5px] bg-[#3ddc84]/15 px-1.5 py-0.5 text-[11px] font-medium text-[var(--hud-ok)] hud-tabular"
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
        <p class="mt-0.5 text-[11.5px] leading-[15px] text-[var(--hud-dim)]">
          每日排课、Canvas 截止与校内问答密度 · 悬停查看单日详情，点击锁定日期
        </p>
      </div>

      <!-- Top-Right Less [5 emerald squares] More Legend -->
      <div
        data-testid="heatmap-legend"
        class="flex items-center gap-1 text-[11px] text-[var(--hud-dim)] shrink-0 select-none pt-0.5"
      >
        <span class="mr-0.5">少</span>
        <button
          v-for="lvl in HUD_HEATMAP_LEVELS"
          :key="`legend-${lvl}`"
          type="button"
          :data-testid="`intensity-filter-${lvl}`"
          :aria-label="`筛选强度等级 ${lvl}`"
          :aria-pressed="minLevel === lvl && lvl > 0"
          class="h-[11px] w-[11px] rounded-[2.5px] transition-transform hover:scale-115 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
          :style="{
            backgroundColor: HUD_HEATMAP_TOKENS[lvl],
            boxShadow:
              minLevel === lvl && lvl > 0
                ? '0 0 0 1.5px var(--hud-ink)'
                : 'inset 0 0 0 0.5px rgba(255, 255, 255, 0.1)',
          }"
          @click="handleLegendLevelClick(lvl)"
        />
        <span class="ml-0.5">多</span>
      </div>
    </div>

    <!-- Heatmap Matrix + Companion 18-Week Teaching Rhythm & Day Readout -->
    <div class="mt-3.5 flex flex-col lg:flex-row lg:items-end justify-between gap-5">
      <!-- Left: Exact 13px rx=3 SVG Squares with 3px Spacing + Floating Hover Popover -->
      <div class="relative overflow-x-auto pb-0.5 shrink-0">
        <!-- Rich Floating Hover Popover -->
        <div
          v-if="hoveredCell !== null"
          data-testid="heatmap-popover"
          role="tooltip"
          class="pointer-events-none absolute z-30 w-56 rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-panel)] px-2.5 py-2 text-[11px] text-[var(--hud-ink)] shadow-lg"
          :style="popoverStyle"
        >
          <div class="flex items-center justify-between gap-2 font-semibold hud-tabular">
            <span>第 {{ hoveredCell.week }} 周 · {{ getWeekdayLabel(hoveredCell.weekday) }}</span>
            <span class="text-[var(--hud-ok)]">{{ hoveredCell.count }} 项</span>
          </div>
          <div class="mt-0.5 text-[10.5px] text-[var(--hud-muted)] hud-tabular">
            {{ hoveredCell.date }}
          </div>
          <div class="mt-1.5 flex items-center gap-2.5 text-[10.5px] text-[var(--hud-dim)] hud-tabular">
            <span class="inline-flex items-center gap-1">
              <span class="h-1.5 w-1.5 rounded-full bg-[#0a84ff]" />
              课程 {{ hoveredCell.courses }}
            </span>
            <span class="inline-flex items-center gap-1">
              <span class="h-1.5 w-1.5 rounded-full bg-[#e29858]" />
              截止 {{ hoveredCell.deadlines }}
            </span>
            <span class="inline-flex items-center gap-1">
              <span class="h-1.5 w-1.5 rounded-full bg-[#3ddc84]" />
              活动 {{ hoveredCell.events }}
            </span>
          </div>
        </div>

        <svg
          data-testid="heatmap-svg"
          :width="SVG_WIDTH"
          :height="SVG_HEIGHT"
          :viewBox="`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`"
          class="block select-none overflow-visible"
          role="group"
          aria-label="18 周学期活跃矩阵"
        >
          <!-- Top Week Milestone Axis (第1周..第18周) -->
          <text
            v-for="wk in SVG_AXIS_WEEKS"
            :key="`svg-wk-${wk}`"
            :x="weekCenterX(wk)"
            y="11"
            text-anchor="middle"
            class="text-[9.5px] hud-tabular"
            :fill="wk === currentWeek ? 'var(--hud-ok, #3ddc84)' : 'var(--hud-muted, #6e6e73)'"
            :font-weight="wk === currentWeek ? '600' : '400'"
          >
            第{{ wk }}周
          </text>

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

          <!-- 18 x 7 = 126 Squares (13px x 13px, rx="3", 3px gap) -->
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
              :width="CELL_SIZE"
              :height="CELL_SIZE"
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
                    ? 'rgba(61, 220, 132, 0.45)'
                    : 'rgba(255, 255, 255, 0.04)'
              "
              :stroke-width="activeCell?.date === slot.cell.date ? '1.2' : '0.6'"
              :opacity="isCellDimmed(slot.cell) ? '0.2' : '1'"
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
              :width="CELL_SIZE"
              :height="CELL_SIZE"
              rx="3"
              ry="3"
              :fill="HUD_HEATMAP_TOKENS[0]"
              opacity="0.38"
              aria-hidden="true"
            />
          </template>
        </svg>

        <div class="mt-1.5 flex items-center justify-between text-[11px] text-[var(--hud-muted)] hud-tabular">
          <span v-if="firstRecordedDate">自 {{ firstRecordedDate }} 起记录</span>
          <span>共 18 个教学周</span>
        </div>
      </div>

      <!-- Right: Borderless 18-Week Teaching Rhythm Strip (第1周..第18周) + Active Day Readout -->
      <div class="flex-1 min-w-0 flex flex-col justify-between gap-3">
        <!-- 18-Week Interactive Micro-Columns with Full Week Labels 第1周..第18周 -->
        <div>
          <div class="flex items-center justify-between text-[11px] text-[var(--hud-dim)] mb-1.5">
            <span>教学周密度分布（第1周 – 第18周）</span>
            <span class="hud-tabular text-[var(--hud-muted)]">当前：第 {{ currentWeek }} 周</span>
          </div>
          <div class="grid grid-cols-18 gap-1 items-end h-[58px]">
            <button
              v-for="bucket in weeklyBuckets"
              :key="`wk-bucket-${bucket.week}`"
              type="button"
              data-testid="heatmap-week-tick"
              :data-week="bucket.week"
              :data-week-label="bucket.label"
              :title="`${bucket.label}：${bucket.total} 项校务活动`"
              :aria-label="`${bucket.label}：共 ${bucket.total} 项`"
              class="group flex flex-col items-center justify-end h-full gap-1 cursor-pointer focus-visible:outline-none"
              @click="focusWeek(bucket.week)"
            >
              <span
                class="w-full max-w-[10px] rounded-t-[2px] transition-all"
                :style="{
                  height: `${bucket.heightPercent}%`,
                  backgroundColor:
                    activeCell?.week === bucket.week
                      ? 'var(--hud-ok, #3ddc84)'
                      : bucket.week === currentWeek
                        ? 'rgba(61, 220, 132, 0.6)'
                        : 'var(--hud-ring-track, rgba(255, 255, 255, 0.16))',
                }"
              />
              <span
                class="text-[9px] leading-none hud-tabular select-none truncate max-w-full"
                :class="
                  bucket.week === currentWeek || activeCell?.week === bucket.week
                    ? 'text-[var(--hud-ink)] font-semibold'
                    : 'text-[var(--hud-muted)]'
                "
              >
                {{ bucket.week }}
              </span>
            </button>
          </div>
          <!-- Screen-reader & DOM explicit week axis catalog 第1周..第18周 -->
          <div class="sr-only" aria-hidden="false">
            <span v-for="bucket in weeklyBuckets" :key="`sr-${bucket.week}`">
              {{ bucket.label }}
            </span>
          </div>
        </div>

        <!-- Borderless Active Day Readout -->
        <div
          v-if="activeCell !== null"
          data-testid="heatmap-readout"
          class="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 pt-2 border-t border-[var(--hud-hairline)] text-[11.5px]"
        >
          <div class="flex flex-wrap items-center gap-2 min-w-0">
            <span class="font-semibold text-[var(--hud-ink)] hud-tabular">
              {{ activeCell.date }}
            </span>
            <span class="text-[var(--hud-dim)] hud-tabular">
              第 {{ activeCell.week }} 周 · {{ getWeekdayLabel(activeCell.weekday) }}
            </span>
            <span
              data-testid="heatmap-readout-summary"
              class="text-[var(--hud-dim)] truncate max-w-md"
            >
              {{ formatReadoutSummary(activeCell) }}
            </span>
          </div>

          <div class="flex items-center gap-3 text-[11px] hud-tabular shrink-0">
            <span class="inline-flex items-center gap-1 text-[var(--hud-dim)]">
              <span class="h-1.5 w-1.5 rounded-full bg-[#0a84ff]" />
              课程 <strong class="text-[var(--hud-ink)]">{{ activeCell.courses }}</strong>
            </span>
            <span class="inline-flex items-center gap-1 text-[var(--hud-dim)]">
              <span class="h-1.5 w-1.5 rounded-full bg-[#e29858]" />
              截止 <strong class="text-[var(--hud-ink)]">{{ activeCell.deadlines }}</strong>
            </span>
            <span class="inline-flex items-center gap-1 text-[var(--hud-dim)]">
              <span class="h-1.5 w-1.5 rounded-full bg-[#3ddc84]" />
              活动 <strong class="text-[var(--hud-ink)]">{{ activeCell.events }}</strong>
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- Single 1px Hairline Divider + Borderless 4-Column Summary (NO nested boxes!) -->
    <div
      data-testid="heatmap-summary-metrics"
      class="mt-3.5 pt-3.5 border-t border-[var(--hud-hairline)] grid grid-cols-2 sm:grid-cols-4 gap-4"
    >
      <div data-testid="summary-metric-active-days">
        <p class="text-[11px] leading-[15px] text-[var(--hud-dim)]">
          活跃天数
        </p>
        <p class="mt-0.5 text-[18px] leading-[22px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.activeDays }} / {{ summary.totalDays }}
        </p>
        <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-muted)] hud-tabular">
          有事项记录天数 ({{ activeRatioPercent }}%)
        </p>
      </div>

      <div data-testid="summary-metric-daily-avg">
        <p class="text-[11px] leading-[15px] text-[var(--hud-dim)]">
          日均交互
        </p>
        <p class="mt-0.5 text-[18px] leading-[22px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.dailyAvg.toFixed(1) }}
        </p>
        <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-muted)]">
          平均每日课业与问答
        </p>
      </div>

      <div data-testid="summary-metric-peak">
        <p class="text-[11px] leading-[15px] text-[var(--hud-dim)]">
          峰值教学周
        </p>
        <p class="mt-0.5 text-[18px] leading-[22px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.peakLabel }}
        </p>
        <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-muted)]">
          本学期最高负载周次
        </p>
      </div>

      <div data-testid="summary-metric-streak">
        <p class="text-[11px] leading-[15px] text-[var(--hud-dim)]">
          连续活跃
        </p>
        <p class="mt-0.5 text-[18px] leading-[22px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
          {{ summary.streakDays }} 天
        </p>
        <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-muted)]">
          持续活跃无中断记录
        </p>
      </div>
    </div>
  </section>
</template>
