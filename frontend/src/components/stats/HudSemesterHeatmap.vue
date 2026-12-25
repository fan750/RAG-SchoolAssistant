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

export function isHudHeatmapLevel(value: unknown): value is HudHeatmapLevel {
  return value === 0 || value === 1 || value === 2 || value === 3 || value === 4;
}
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { CalendarDays, Flame, Sparkles } from "lucide-vue-next";

type HeatmapViewMode = "matrix" | "intensity";
type MinLevelFilter = 0 | 1 | 2 | 3 | 4;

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

const WEEKDAY_LABELS: readonly string[] = [
  "周一",
  "周二",
  "周三",
  "周四",
  "周五",
  "周六",
  "周日",
] as const;

const WEEKS: readonly number[] = [
  1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
] as const;

const INTENSITY_FILTERS: readonly { readonly value: MinLevelFilter; readonly label: string }[] = [
  { value: 0, label: "全部" },
  { value: 1, label: "L1+" },
  { value: 2, label: "L2+" },
  { value: 3, label: "L3+" },
  { value: 4, label: "高密 L4" },
] as const;

const viewMode = ref<HeatmapViewMode>("matrix");
const minLevel = ref<MinLevelFilter>(0);
const selectedDate = ref<string | null>(null);

const cellMap = computed<ReadonlyMap<string, HudHeatmapCell>>(() => {
  const map = new Map<string, HudHeatmapCell>();
  for (const cell of props.cells) {
    map.set(`${cell.week}-${cell.weekday}`, cell);
  }
  return map;
});

function pickDefaultCell(cells: readonly HudHeatmapCell[], currentWeek: number): HudHeatmapCell | null {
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
  if (selectedDate.value !== null) {
    const match = props.cells.find((cell) => cell.date === selectedDate.value);
    if (match !== undefined) {
      return match;
    }
  }
  return pickDefaultCell(props.cells, props.currentWeek);
});

const matchingDayCount = computed<number>(() => {
  if (viewMode.value === "matrix" || minLevel.value === 0) {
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

const activeRatioPercent = computed<number>(() => {
  if (props.summary.totalDays <= 0) {
    return 0;
  }
  return Math.round((props.summary.activeDays / props.summary.totalDays) * 100);
});

interface HeatmapMatrixSlot {
  readonly week: number;
  readonly cell: HudHeatmapCell | null;
}

interface HeatmapWeekdayRow {
  readonly weekday: number;
  readonly label: string;
  readonly slots: readonly HeatmapMatrixSlot[];
}

const weekdayRows = computed<readonly HeatmapWeekdayRow[]>(() =>
  WEEKDAY_LABELS.map((label, idx) => {
    const weekday = idx + 1;
    const slots: HeatmapMatrixSlot[] = WEEKS.map((week) => ({
      week,
      cell: cellMap.value.get(`${week}-${weekday}`) ?? null,
    }));
    return { weekday, label, slots };
  }),
);

function isCellDimmed(cell: HudHeatmapCell): boolean {
  return viewMode.value === "intensity" && cell.level < minLevel.value;
}

function getWeekdayLabel(weekday: number): string {
  return WEEKDAY_LABELS[weekday - 1] ?? `周${weekday}`;
}

function selectCell(cell: HudHeatmapCell): void {
  selectedDate.value = cell.date;
  emit("select-cell", cell);
}

function setViewMode(mode: HeatmapViewMode): void {
  viewMode.value = mode;
  if (mode === "matrix") {
    minLevel.value = 0;
  } else if (minLevel.value === 0) {
    minLevel.value = 2;
  }
}

function handleLegendLevelClick(level: HudHeatmapLevel): void {
  if (level === 0) {
    viewMode.value = "matrix";
    minLevel.value = 0;
    return;
  }
  viewMode.value = "intensity";
  minLevel.value = level;
}
</script>

<template>
  <section
    data-testid="hud-semester-heatmap"
    aria-label="学业与校园节奏热力图"
    class="rounded-2xl border p-4 sm:p-5 transition-colors"
    :style="{
      backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
      borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
      color: 'var(--hud-ink, #f5f5f7)',
    }"
  >
    <!-- Header row -->
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <span
            class="inline-flex h-2 w-2 rounded-full"
            style="background-color: #39d353; box-shadow: 0 0 8px rgba(57, 211, 83, 0.55)"
            aria-hidden="true"
          />
          <h2 class="text-sm sm:text-[15px] font-semibold tracking-tight">
            学业与校园节奏
          </h2>
          <span
            class="rounded-md border px-2 py-0.5 text-[11px] font-medium tabular-nums"
            :style="{
              borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
              backgroundColor: 'rgba(255, 255, 255, 0.04)',
              color: 'var(--hud-dim, #98989d)',
            }"
          >
            {{ semesterLabel }} · 第 {{ currentWeek }} 周
          </span>
          <span
            v-if="activeModuleLabel"
            data-testid="heatmap-module-badge"
            class="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium"
            style="background-color: rgba(10, 132, 255, 0.16); color: #82aaff"
          >
            <Sparkles class="h-3 w-3" aria-hidden="true" />
            聚焦：{{ activeModuleLabel }}
          </span>
        </div>
        <p
          class="mt-1 text-xs leading-relaxed"
          :style="{ color: 'var(--hud-dim, #98989d)' }"
        >
          每日课程、Canvas 截止、校内讲座与问答密度 · 悬停查看单日详情
        </p>
      </div>

      <!-- Segmented pill toggle -->
      <div
        role="tablist"
        aria-label="热力图展示模式"
        class="inline-flex items-center rounded-xl border p-0.5 text-xs"
        :style="{
          backgroundColor: 'var(--hud-input, #1c1c1e)',
          borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
        }"
      >
        <button
          type="button"
          role="tab"
          data-testid="heatmap-mode-matrix"
          :aria-selected="viewMode === 'matrix'"
          class="rounded-[10px] px-3 py-1 font-medium transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
          :style="
            viewMode === 'matrix'
              ? {
                  backgroundColor: 'rgba(255, 255, 255, 0.12)',
                  color: 'var(--hud-ink, #f5f5f7)',
                }
              : { color: 'var(--hud-dim, #98989d)' }
          "
          @click="setViewMode('matrix')"
        >
          按周矩阵
        </button>
        <button
          type="button"
          role="tab"
          data-testid="heatmap-mode-intensity"
          :aria-selected="viewMode === 'intensity'"
          class="rounded-[10px] px-3 py-1 font-medium transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
          :style="
            viewMode === 'intensity'
              ? {
                  backgroundColor: 'rgba(255, 255, 255, 0.12)',
                  color: 'var(--hud-ink, #f5f5f7)',
                }
              : { color: 'var(--hud-dim, #98989d)' }
          "
          @click="setViewMode('intensity')"
        >
          按强度筛选
        </button>
      </div>
    </div>

    <!-- Optional intensity filter strip -->
    <div
      v-if="viewMode === 'intensity'"
      data-testid="heatmap-intensity-bar"
      class="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs"
      :style="{
        backgroundColor: 'rgba(0, 0, 0, 0.18)',
        borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
      }"
    >
      <div class="flex flex-wrap items-center gap-1.5">
        <span :style="{ color: 'var(--hud-dim, #98989d)' }">密度阈值：</span>
        <button
          v-for="filter in INTENSITY_FILTERS"
          :key="filter.value"
          type="button"
          :data-testid="`intensity-filter-${filter.value}`"
          class="rounded-lg border px-2.5 py-0.5 text-[11px] font-medium transition-colors cursor-pointer tabular-nums"
          :style="
            minLevel === filter.value
              ? {
                  backgroundColor: 'rgba(57, 211, 83, 0.18)',
                  borderColor: 'rgba(57, 211, 83, 0.55)',
                  color: '#3ddc84',
                }
              : {
                  backgroundColor: 'transparent',
                  borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
                  color: 'var(--hud-dim, #98989d)',
                }
          "
          @click="minLevel = filter.value"
        >
          {{ filter.label }}
        </button>
      </div>
      <span class="tabular-nums text-[11px]" :style="{ color: 'var(--hud-dim, #98989d)' }">
        匹配 <strong :style="{ color: 'var(--hud-ink, #f5f5f7)' }">{{ matchingDayCount }}</strong> / {{ cells.length }} 天
      </span>
    </div>

    <!-- 18-week x 7-weekday matrix -->
    <div class="mt-4 overflow-x-auto pb-1">
      <div class="min-w-[600px]">
        <!-- Week axis headers -->
        <div class="grid grid-cols-[2.5rem_repeat(18,minmax(0,1fr))] gap-1.5 mb-1.5 items-center">
          <span class="text-[10px] font-medium" :style="{ color: 'var(--hud-muted, #6e6e73)' }">
            周次
          </span>
          <div
            v-for="week in WEEKS"
            :key="`wk-head-${week}`"
            class="text-center text-[10px] font-medium tabular-nums"
            :style="{
              color:
                week === currentWeek
                  ? 'var(--hud-ok, #3ddc84)'
                  : 'var(--hud-muted, #6e6e73)',
              fontWeight: week === currentWeek ? 700 : 500,
            }"
          >
            W{{ week }}
          </div>
        </div>

        <!-- 7 weekday rows -->
        <div class="space-y-1.5">
          <div
            v-for="row in weekdayRows"
            :key="`wk-row-${row.weekday}`"
            class="grid grid-cols-[2.5rem_repeat(18,minmax(0,1fr))] gap-1.5 items-center"
          >
            <span
              class="text-[11px] font-medium tabular-nums select-none"
              :style="{ color: 'var(--hud-dim, #98989d)' }"
            >
              {{ row.label }}
            </span>

            <template v-for="slot in row.slots" :key="`slot-${slot.week}-${row.weekday}`">
              <button
                v-if="slot.cell !== null"
                type="button"
                data-testid="heatmap-cell"
                :data-week="slot.cell.week"
                :data-weekday="slot.cell.weekday"
                :data-date="slot.cell.date"
                :data-level="slot.cell.level"
                :aria-label="`第${slot.cell.week}周 ${row.label} ${slot.cell.date}：${slot.cell.count} 项事项`"
                :aria-pressed="activeCell?.date === slot.cell.date"
                class="aspect-square w-full min-h-[16px] max-h-[24px] rounded-[5px] border transition-all duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3ddc84]"
                :class="[
                  activeCell?.date === slot.cell.date
                    ? 'scale-110 ring-1 ring-white/85 z-10'
                    : 'hover:scale-110 hover:z-10',
                ]"
                :style="{
                  backgroundColor: HUD_HEATMAP_COLORS[slot.cell.level],
                  borderColor:
                    slot.week === currentWeek
                      ? 'rgba(61, 220, 132, 0.45)'
                      : 'rgba(255, 255, 255, 0.06)',
                  opacity: isCellDimmed(slot.cell) ? 0.2 : 1,
                }"
                @mouseenter="selectCell(slot.cell)"
                @focus="selectCell(slot.cell)"
                @click="selectCell(slot.cell)"
              />
              <div
                v-else
                class="aspect-square w-full min-h-[16px] max-h-[24px] rounded-[5px] border"
                :style="{
                  backgroundColor: '#1f2421',
                  borderColor: 'rgba(255, 255, 255, 0.04)',
                  opacity: 0.4,
                }"
                aria-hidden="true"
              />
            </template>
          </div>
        </div>
      </div>
    </div>

    <!-- Interactive day readout + emerald legend -->
    <div
      class="mt-3.5 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-3 py-2.5"
      :style="{
        backgroundColor: 'rgba(0, 0, 0, 0.2)',
        borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
      }"
    >
      <div
        v-if="activeCell"
        data-testid="heatmap-readout"
        class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs min-w-0"
      >
        <span class="inline-flex items-center gap-1.5 font-semibold tabular-nums">
          <CalendarDays class="h-3.5 w-3.5 text-[#3ddc84]" aria-hidden="true" />
          <span>{{ activeCell.date }}</span>
          <span
            class="rounded px-1.5 py-0.5 text-[10px] font-medium"
            style="background-color: rgba(255, 255, 255, 0.08)"
          >
            第 {{ activeCell.week }} 周 · {{ getWeekdayLabel(activeCell.weekday) }}
          </span>
        </span>
        <span class="tabular-nums text-[11px]" :style="{ color: 'var(--hud-dim, #98989d)' }">
          课程 <strong :style="{ color: '#82aaff' }">{{ activeCell.courses }}</strong> ·
          截止 <strong :style="{ color: '#e29858' }">{{ activeCell.deadlines }}</strong> ·
          活动 <strong :style="{ color: '#3ddc84' }">{{ activeCell.events }}</strong>
        </span>
        <span
          data-testid="heatmap-readout-summary"
          class="text-xs truncate max-w-xl"
          :style="{ color: 'var(--hud-ink, #f5f5f7)' }"
        >
          {{ activeCell.summary }}
        </span>
      </div>
      <div
        v-else
        data-testid="heatmap-readout"
        class="text-xs"
        :style="{ color: 'var(--hud-muted, #6e6e73)' }"
      >
        悬停或点击任意日期方块查看当日课程、截止与校园活动详情
      </div>

      <!-- Less [][][][][] More legend -->
      <div
        data-testid="heatmap-legend"
        class="flex items-center gap-1.5 text-[11px] shrink-0 select-none"
        :style="{ color: 'var(--hud-dim, #98989d)' }"
      >
        <span>少</span>
        <button
          v-for="lvl in HUD_HEATMAP_LEVELS"
          :key="`legend-${lvl}`"
          type="button"
          :aria-label="`筛选强度等级 ${lvl}`"
          class="h-3 w-3 rounded-[3px] border transition-transform hover:scale-125 cursor-pointer"
          :style="{
            backgroundColor: HUD_HEATMAP_COLORS[lvl],
            borderColor:
              viewMode === 'intensity' && minLevel === lvl
                ? '#f5f5f7'
                : 'rgba(255, 255, 255, 0.14)',
          }"
          @click="handleLegendLevelClick(lvl)"
        />
        <span>多</span>
      </div>
    </div>

    <!-- Crisp divider + 4 bottom summary metrics -->
    <div
      data-testid="heatmap-summary-metrics"
      class="mt-4 pt-4 border-t grid grid-cols-2 lg:grid-cols-4 gap-4"
      :style="{ borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))' }"
    >
      <div data-testid="summary-metric-active-days">
        <p class="text-[11px] font-medium" :style="{ color: 'var(--hud-dim, #98989d)' }">
          活跃教学日
        </p>
        <p class="mt-1 text-xl sm:text-2xl font-semibold tracking-tight tabular-nums">
          {{ summary.activeDays }}
          <span class="text-xs font-normal" :style="{ color: 'var(--hud-muted, #6e6e73)' }">
            / {{ summary.totalDays }} 天 ({{ activeRatioPercent }}%)
          </span>
        </p>
      </div>

      <div data-testid="summary-metric-daily-avg">
        <p class="text-[11px] font-medium" :style="{ color: 'var(--hud-dim, #98989d)' }">
          日均校务事项
        </p>
        <p class="mt-1 text-xl sm:text-2xl font-semibold tracking-tight tabular-nums">
          {{ summary.dailyAvg.toFixed(1) }}
          <span class="text-xs font-normal" :style="{ color: 'var(--hud-muted, #6e6e73)' }">
            项 / 日
          </span>
        </p>
      </div>

      <div data-testid="summary-metric-peak">
        <p class="text-[11px] font-medium" :style="{ color: 'var(--hud-dim, #98989d)' }">
          峰值教学周
        </p>
        <p class="mt-1 text-xl sm:text-2xl font-semibold tracking-tight tabular-nums">
          {{ summary.peakLabel }}
        </p>
      </div>

      <div data-testid="summary-metric-streak">
        <p class="text-[11px] font-medium" :style="{ color: 'var(--hud-dim, #98989d)' }">
          当前连续无逾期
        </p>
        <p
          class="mt-1 inline-flex items-baseline gap-1 text-xl sm:text-2xl font-semibold tracking-tight tabular-nums"
          style="color: var(--hud-ok, #3ddc84)"
        >
          <Flame class="h-4 w-4 self-center shrink-0" aria-hidden="true" />
          <span>{{ summary.streakDays }}</span>
          <span class="text-xs font-normal" :style="{ color: 'var(--hud-dim, #98989d)' }">
            天
          </span>
        </p>
      </div>
    </div>
  </section>
</template>
