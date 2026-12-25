<script lang="ts">
export interface HudDailyBar {
  readonly label: string;
  readonly schedule: number;
  readonly homework: number;
  readonly ragQa: number;
  readonly campusLife: number;
}

export interface HudRenderedDailyBar extends HudDailyBar {
  readonly groupLabel: string;
  readonly sourceIndex: number;
  readonly sliceIndex: number;
  readonly sliceCount: number;
  readonly parentTotal: number;
}

export type HudEvalModeName = "keyword" | "vector" | "hybrid";

export interface HudEvalModeMetric {
  readonly mode: HudEvalModeName;
  readonly hitRate: number;
  readonly citationAccuracy: number;
  readonly refusalAccuracy: number;
  readonly p95LatencyMs: number | null;
}

export type HudEvalSource = "live_eval_runs" | "baseline_reference";

export interface HudEvalComparison {
  readonly datasetVersion: string;
  readonly totalCases: number;
  readonly source: HudEvalSource;
  readonly modes: readonly HudEvalModeMetric[];
}

export interface HudSourceShareItem {
  readonly id: string;
  readonly label: string;
  readonly count: number;
  readonly sharePercent: number;
  readonly color: string;
  readonly detail: string;
}

export type HudChartMode = "daily_bars" | "eval_comparison";

export interface HudEvalFeedback {
  readonly tone: "ok" | "error";
  readonly message: string;
}

export const CHART_HEIGHT = 96;
export const DONUT_SIZE = 124;
export const DONUT_STROKE_WIDTH = 20;
export const DONUT_RADIUS = 48;
export const HIGH_DENSITY_THRESHOLD = 12;
export const HIGH_DENSITY_SLICES_PER_BAR = 3;

export function isHudEvalModeName(value: unknown): value is HudEvalModeName {
  return value === "keyword" || value === "vector" || value === "hybrid";
}

export function isHudEvalSource(value: unknown): value is HudEvalSource {
  return value === "live_eval_runs" || value === "baseline_reference";
}

type CadenceTriplet = readonly [number, number, number];

const SCHEDULE_CADENCE: readonly CadenceTriplet[] = [
  [0.42, 0.38, 0.2],
  [0.35, 0.45, 0.2],
  [0.46, 0.34, 0.2],
];

const HOMEWORK_CADENCE: readonly CadenceTriplet[] = [
  [0.18, 0.32, 0.5],
  [0.22, 0.28, 0.5],
  [0.15, 0.4, 0.45],
];

const RAG_QA_CADENCE: readonly CadenceTriplet[] = [
  [0.28, 0.44, 0.28],
  [0.38, 0.3, 0.32],
  [0.24, 0.38, 0.38],
];

const CAMPUS_LIFE_CADENCE: readonly CadenceTriplet[] = [
  [0.22, 0.33, 0.45],
  [0.28, 0.3, 0.42],
  [0.2, 0.32, 0.48],
];

function splitValueIntoThree(total: number, weights: CadenceTriplet): CadenceTriplet {
  if (total <= 0) {
    return [0, 0, 0];
  }
  const w0 = weights[0];
  const w1 = weights[1];
  const w2 = weights[2];

  if (Number.isInteger(total)) {
    const r0 = total * w0;
    const r1 = total * w1;
    const r2 = total * w2;
    const out: [number, number, number] = [Math.floor(r0), Math.floor(r1), Math.floor(r2)];
    let rem = total - (out[0] + out[1] + out[2]);
    const fracs: { idx: 0 | 1 | 2; frac: number }[] = [
      { idx: 0, frac: r0 - out[0] },
      { idx: 1, frac: r1 - out[1] },
      { idx: 2, frac: r2 - out[2] },
    ];
    fracs.sort((a, b) => (b.frac !== a.frac ? b.frac - a.frac : a.idx - b.idx));
    for (let i = 0; i < fracs.length && rem > 0; i += 1) {
      const entry = fracs[i];
      if (entry !== undefined) {
        out[entry.idx] += 1;
        rem -= 1;
      }
    }
    return out;
  }

  const s0 = Number((total * w0).toFixed(2));
  const s1 = Number((total * w1).toFixed(2));
  const s2 = Number(Math.max(0, total - s0 - s1).toFixed(2));
  return [s0, s1, s2];
}

function formatCadenceSliceLabel(baseLabel: string, sliceIndex: 0 | 1 | 2): string {
  const isWeekLabel = baseLabel.startsWith("第") && baseLabel.endsWith("周");
  const suffixes: readonly [string, string, string] = isWeekLabel
    ? ["周初", "周中", "周末"]
    : ["前段", "中段", "后段"];
  return `${baseLabel} · ${suffixes[sliceIndex]}`;
}

/**
 * Expands 12+ weekly/window bars (e.g. 18 semester weeks -> 54 high-density cadence bars)
 * so every source bar splits cleanly into 3 slices whose 4 series sum back to the exact
 * source bar totals. Keeps smaller arrays (< 12) untouched 1:1.
 */
export function expandHighDensityBars(
  bars: readonly HudDailyBar[],
): readonly HudRenderedDailyBar[] {
  if (bars.length < HIGH_DENSITY_THRESHOLD) {
    return bars.map((bar, sourceIndex) => ({
      ...bar,
      groupLabel: bar.label,
      sourceIndex,
      sliceIndex: 0,
      sliceCount: 1,
      parentTotal: bar.schedule + bar.homework + bar.ragQa + bar.campusLife,
    }));
  }

  const expanded: HudRenderedDailyBar[] = [];
  const fallbackWeights: CadenceTriplet = [0.34, 0.33, 0.33];

  for (let i = 0; i < bars.length; i += 1) {
    const bar = bars[i];
    if (bar === undefined) {
      continue;
    }
    const phase = i % 3;
    const schedSlices = splitValueIntoThree(
      bar.schedule,
      SCHEDULE_CADENCE[phase] ?? fallbackWeights,
    );
    const hwSlices = splitValueIntoThree(
      bar.homework,
      HOMEWORK_CADENCE[phase] ?? fallbackWeights,
    );
    const qaSlices = splitValueIntoThree(
      bar.ragQa,
      RAG_QA_CADENCE[phase] ?? fallbackWeights,
    );
    const lifeSlices = splitValueIntoThree(
      bar.campusLife,
      CAMPUS_LIFE_CADENCE[phase] ?? fallbackWeights,
    );
    const parentTotal = bar.schedule + bar.homework + bar.ragQa + bar.campusLife;
    const sliceIndices: readonly (0 | 1 | 2)[] = [0, 1, 2];

    for (const sIdx of sliceIndices) {
      expanded.push({
        label: formatCadenceSliceLabel(bar.label, sIdx),
        groupLabel: bar.label,
        sourceIndex: i,
        sliceIndex: sIdx,
        sliceCount: HIGH_DENSITY_SLICES_PER_BAR,
        parentTotal,
        schedule: schedSlices[sIdx],
        homework: hwSlices[sIdx],
        ragQa: qaSlices[sIdx],
        campusLife: lifeSlices[sIdx],
      });
    }
  }
  return expanded;
}
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { CheckCircle2, Play, RefreshCw, ShieldCheck } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    dailyBars: readonly HudDailyBar[];
    evalComparison: HudEvalComparison;
    sourceShare: readonly HudSourceShareItem[];
    chartMode?: HudChartMode;
    selectedSourceId?: string | null;
    evalRunning?: boolean;
    evalFeedback?: HudEvalFeedback | null;
  }>(),
  {
    chartMode: "daily_bars",
    selectedSourceId: null,
    evalRunning: false,
    evalFeedback: null,
  },
);

const emit = defineEmits<{
  (event: "update:chartMode", mode: HudChartMode): void;
  (event: "select-source", sourceId: string | null): void;
  (event: "trigger-eval"): void;
}>();

const STACK_SERIES = [
  { key: "schedule", label: "课表排课", color: "#0a84ff" },
  { key: "homework", label: "Canvas 作业", color: "#e29858" },
  { key: "ragQa", label: "RAG 问答", color: "#3ddc84" },
  { key: "campusLife", label: "校园生活", color: "#b699eb" },
] as const;

const FALLBACK_DONUT_PALETTE: readonly string[] = [
  "#e29858",
  "#3ddc84",
  "#0a84ff",
  "#b699eb",
  "#e38ab5",
];

const EVAL_MODE_META: Readonly<
  Record<
    HudEvalModeName,
    {
      readonly label: string;
      readonly shortLabel: string;
      readonly color: string;
    }
  >
> = {
  keyword: {
    label: "Keyword",
    shortLabel: "Keyword",
    color: "#98989d",
  },
  vector: {
    label: "Vector",
    shortLabel: "Vector",
    color: "#b699eb",
  },
  hybrid: {
    label: "Hybrid RRF",
    shortLabel: "Hybrid RRF",
    color: "#3ddc84",
  },
};

const activeChartMode = ref<HudChartMode>(props.chartMode);
const activeBarIndex = ref<number | null>(null);
const localSelectedSourceId = ref<string | null>(props.selectedSourceId);
const hoveredSourceId = ref<string | null>(null);

watch(
  () => props.chartMode,
  (nextMode) => {
    activeChartMode.value = nextMode;
  },
);

watch(
  () => props.selectedSourceId,
  (nextId) => {
    localSelectedSourceId.value = nextId;
  },
);

watch(
  () => props.dailyBars,
  () => {
    activeBarIndex.value = null;
  },
);

function setChartMode(mode: HudChartMode): void {
  activeChartMode.value = mode;
  emit("update:chartMode", mode);
}

// --- High-Density Vertical Stacked Histogram calculations ---
const renderedBars = computed<readonly HudRenderedDailyBar[]>(() =>
  expandHighDensityBars(props.dailyBars),
);

const isHighDensity = computed<boolean>(() => renderedBars.value.length >= 24);

const renderedBarTotals = computed<readonly number[]>(() =>
  renderedBars.value.map(
    (bar) => bar.schedule + bar.homework + bar.ragQa + bar.campusLife,
  ),
);

const grandTotalLoad = computed<number>(() => {
  let sum = 0;
  for (const bar of props.dailyBars) {
    sum += bar.schedule + bar.homework + bar.ragQa + bar.campusLife;
  }
  return sum;
});

const maxBarTotal = computed<number>(() => {
  let max = 0;
  for (const total of renderedBarTotals.value) {
    if (total > max) {
      max = total;
    }
  }
  return max > 0 ? max : 1;
});

const seriesTotals = computed(() => {
  let schedule = 0;
  let homework = 0;
  let ragQa = 0;
  let campusLife = 0;
  for (const bar of props.dailyBars) {
    schedule += bar.schedule;
    homework += bar.homework;
    ragQa += bar.ragQa;
    campusLife += bar.campusLife;
  }
  return { schedule, homework, ragQa, campusLife };
});

const selectedBar = computed<HudRenderedDailyBar | null>(() => {
  if (activeBarIndex.value !== null) {
    const found = renderedBars.value[activeBarIndex.value];
    if (found !== undefined) {
      return found;
    }
  }
  return renderedBars.value[renderedBars.value.length - 1] ?? null;
});

interface BarSegmentRect {
  readonly key: string;
  readonly color: string;
  readonly y: number;
  readonly height: number;
}

const CHART_TOP_PAD = 6;
const CHART_USABLE_HEIGHT = CHART_HEIGHT - CHART_TOP_PAD;

function computeBarSegments(bar: HudRenderedDailyBar): readonly BarSegmentRect[] {
  const maxVal = maxBarTotal.value;
  const entries: readonly { readonly key: string; readonly value: number; readonly color: string }[] =
    [
      { key: "schedule", value: bar.schedule, color: "#0a84ff" },
      { key: "homework", value: bar.homework, color: "#e29858" },
      { key: "ragQa", value: bar.ragQa, color: "#3ddc84" },
      { key: "campusLife", value: bar.campusLife, color: "#b699eb" },
    ];

  const segments: BarSegmentRect[] = [];
  let cursorY = CHART_HEIGHT;
  for (const entry of entries) {
    if (entry.value <= 0) {
      continue;
    }
    const rawHeight = (entry.value / maxVal) * CHART_USABLE_HEIGHT;
    const segHeight = Math.max(2, rawHeight - 0.7);
    const nextY = Math.max(CHART_TOP_PAD, cursorY - segHeight);
    segments.push({
      key: entry.key,
      color: entry.color,
      y: Number(nextY.toFixed(2)),
      height: Number(Math.max(1.4, cursorY - nextY).toFixed(2)),
    });
    cursorY = Math.max(CHART_TOP_PAD, nextY - 0.9);
  }
  return segments;
}

interface XAxisMilestone {
  readonly sourceIndex: number;
  readonly label: string;
  readonly align: "left" | "center" | "right";
  readonly style: Readonly<Record<string, string>>;
}

const xAxisMilestones = computed<readonly XAxisMilestone[]>(() => {
  const count = props.dailyBars.length;
  if (count === 0) {
    return [];
  }
  if (count === 1) {
    const only = props.dailyBars[0];
    return only === undefined
      ? []
      : [{ sourceIndex: 0, label: only.label, align: "left", style: { left: "0%" } }];
  }

  const pickedIndices: number[] = [];
  if (count <= 10) {
    for (let i = 0; i < count; i += 1) {
      pickedIndices.push(i);
    }
  } else {
    const stride = Math.max(2, Math.round(count / 6));
    for (let i = 0; i < count; i += stride) {
      pickedIndices.push(i);
    }
    const lastIdx = count - 1;
    const tail = pickedIndices[pickedIndices.length - 1];
    if (tail !== lastIdx) {
      if (tail !== undefined && lastIdx - tail < 2) {
        pickedIndices[pickedIndices.length - 1] = lastIdx;
      } else {
        pickedIndices.push(lastIdx);
      }
    }
  }

  const milestones: XAxisMilestone[] = [];
  for (let pos = 0; pos < pickedIndices.length; pos += 1) {
    const sourceIdx = pickedIndices[pos];
    if (sourceIdx === undefined) {
      continue;
    }
    const bar = props.dailyBars[sourceIdx];
    if (bar === undefined) {
      continue;
    }
    if (pos === 0) {
      milestones.push({
        sourceIndex: sourceIdx,
        label: bar.label,
        align: "left",
        style: { left: "0%" },
      });
    } else if (pos === pickedIndices.length - 1) {
      milestones.push({
        sourceIndex: sourceIdx,
        label: bar.label,
        align: "right",
        style: { right: "0%" },
      });
    } else {
      const centerPct = ((sourceIdx + 0.5) / count) * 100;
      milestones.push({
        sourceIndex: sourceIdx,
        label: bar.label,
        align: "center",
        style: {
          left: `${centerPct.toFixed(2)}%`,
          transform: "translateX(-50%)",
        },
      });
    }
  }
  return milestones;
});

// --- 3-Mode Retrieval Evaluation calculations ---
const orderedEvalModes = computed<readonly HudEvalModeMetric[]>(() => {
  const order: readonly HudEvalModeName[] = ["keyword", "vector", "hybrid"];
  const result: HudEvalModeMetric[] = [];
  for (const modeName of order) {
    const found = props.evalComparison.modes.find((item) => item.mode === modeName);
    if (found !== undefined) {
      result.push(found);
    }
  }
  return result;
});

function toPercent(rate: number): number {
  const normalized = rate <= 1 ? rate * 100 : rate;
  return Math.max(0, Math.min(100, normalized));
}

function formatPercent(rate: number): string {
  return `${toPercent(rate).toFixed(1)}%`;
}

const maxLatencyMs = computed<number>(() => {
  let max = 0;
  for (const item of orderedEvalModes.value) {
    if (item.p95LatencyMs !== null && item.p95LatencyMs > max) {
      max = item.p95LatencyMs;
    }
  }
  return max > 0 ? max : 100;
});

function latencyWidthPercent(latencyMs: number | null): number {
  if (latencyMs === null || latencyMs <= 0) {
    return 0;
  }
  return Math.max(8, Math.min(100, (latencyMs / maxLatencyMs.value) * 100));
}

const hybridVsKeywordHitGain = computed<string | null>(() => {
  const kw = orderedEvalModes.value.find((item) => item.mode === "keyword");
  const hyb = orderedEvalModes.value.find((item) => item.mode === "hybrid");
  if (kw === undefined || hyb === undefined) {
    return null;
  }
  const delta = toPercent(hyb.hitRate) - toPercent(kw.hitRate);
  const sign = delta >= 0 ? "+" : "";
  return `${sign}${delta.toFixed(1)}%`;
});

// --- 124px SVG Donut (stroke-width="20") calculations ---
const DONUT_CENTER = DONUT_SIZE / 2;
const DONUT_CIRCUMFERENCE = 2 * Math.PI * DONUT_RADIUS;

interface DonutSegment {
  readonly item: HudSourceShareItem;
  readonly strokeColor: string;
  readonly dashArray: string;
  readonly dashOffset: string;
}

const totalSourceCount = computed<number>(() => {
  let sum = 0;
  for (const item of props.sourceShare) {
    sum += item.count;
  }
  return sum;
});

const donutSegments = computed<readonly DonutSegment[]>(() => {
  if (props.sourceShare.length === 0) {
    return [];
  }
  const percentSum = props.sourceShare.reduce(
    (acc, item) => acc + Math.max(0, item.sharePercent),
    0,
  );
  const countSum = totalSourceCount.value;
  const usePercent = percentSum > 0;
  const denom = usePercent ? percentSum : countSum > 0 ? countSum : props.sourceShare.length;

  let offset = 0;
  const segments: DonutSegment[] = [];
  for (let i = 0; i < props.sourceShare.length; i += 1) {
    const item = props.sourceShare[i];
    if (item === undefined) {
      continue;
    }
    const rawWeight = usePercent
      ? Math.max(0, item.sharePercent)
      : countSum > 0
        ? Math.max(0, item.count)
        : 1;
    const rawLength = (rawWeight / denom) * DONUT_CIRCUMFERENCE;
    const gap = props.sourceShare.length > 1 ? Math.min(2.2, rawLength * 0.22) : 0;
    const visibleLength = Math.max(0, rawLength - gap);
    const strokeColor =
      item.color.trim().length > 0
        ? item.color
        : (FALLBACK_DONUT_PALETTE[i % FALLBACK_DONUT_PALETTE.length] ?? "#0a84ff");

    segments.push({
      item,
      strokeColor,
      dashArray: `${visibleLength.toFixed(2)} ${(DONUT_CIRCUMFERENCE - visibleLength).toFixed(2)}`,
      dashOffset: `${(-offset).toFixed(2)}`,
    });
    offset += rawLength;
  }
  return segments;
});

const focusedSourceId = computed<string | null>(
  () => hoveredSourceId.value ?? localSelectedSourceId.value,
);

const focusedSource = computed<HudSourceShareItem | null>(() => {
  if (focusedSourceId.value === null) {
    return null;
  }
  return props.sourceShare.find((item) => item.id === focusedSourceId.value) ?? null;
});

function toggleSourceSelection(sourceId: string): void {
  const nextId = localSelectedSourceId.value === sourceId ? null : sourceId;
  localSelectedSourceId.value = nextId;
  emit("select-source", nextId);
}
</script>

<template>
  <section
    data-testid="hud-source-donut-and-bars"
    class="grid grid-cols-1 lg:grid-cols-[62fr_38fr] gap-2.5"
  >
    <!-- Left 62% Card: High-Density 54-Bar Vertical Timeline / 3-Mode Retrieval Eval -->
    <div
      class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3.5 py-2.5 text-[var(--hud-ink)] flex flex-col justify-between"
    >
      <div>
        <!-- Card Header + 24px Segmented Switcher + Bold Right-Aligned 20px Total Figure -->
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div class="min-w-0">
            <h2 class="text-[13.5px] leading-[18px] font-semibold tracking-tight text-[var(--hud-ink)]">
              {{ activeChartMode === "daily_bars" ? "每日负载" : "3 模式检索评测" }}
            </h2>
            <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-dim)]">
              {{
                activeChartMode === "daily_bars"
                  ? "按窗口统计排课、Canvas 作业、RAG 问答与校园生活频次"
                  : `${evalComparison.datasetVersion} · ${evalComparison.totalCases} 题 · Keyword / Vector / Hybrid RRF`
              }}
            </p>
          </div>

          <div class="flex items-center gap-2.5 shrink-0">
            <div
              data-testid="chart-mode-toggle"
              role="tablist"
              aria-label="左侧统计图表模式"
              class="hud-segmented inline-flex h-[24px] items-center rounded-[6px] p-[2px]"
            >
              <button
                type="button"
                role="tab"
                data-testid="chart-mode-daily-bars"
                :aria-selected="activeChartMode === 'daily_bars'"
                class="hud-seg-btn h-[20px] rounded-[4.5px] px-2.5 text-[11.5px] leading-[18px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
                @click="setChartMode('daily_bars')"
              >
                每日负载
              </button>
              <button
                type="button"
                role="tab"
                data-testid="chart-mode-eval"
                :aria-selected="activeChartMode === 'eval_comparison'"
                class="hud-seg-btn h-[20px] rounded-[4.5px] px-2.5 text-[11.5px] leading-[18px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
                @click="setChartMode('eval_comparison')"
              >
                3 模式检索评测
              </button>
            </div>

            <span
              v-if="activeChartMode === 'daily_bars'"
              data-testid="daily-bars-total-figure"
              class="text-[20px] leading-[24px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular text-right"
            >
              {{ grandTotalLoad }}
            </span>
          </div>
        </div>

        <!-- Mode A: High-Density 54-Bar Vertical Multi-Colored Stacked Histogram -->
        <div v-if="activeChartMode === 'daily_bars'" data-testid="daily-bars-chart" class="mt-1.5">
          <!-- Clean Dot Legend -->
          <div class="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-[11px]">
            <div
              v-for="series in STACK_SERIES"
              :key="series.key"
              class="inline-flex items-center gap-1.5 hud-tabular"
            >
              <span
                class="h-[6.5px] w-[6.5px] rounded-full shrink-0"
                :style="{ backgroundColor: series.color }"
                aria-hidden="true"
              />
              <span class="text-[var(--hud-dim)]">{{ series.label }}</span>
              <span class="font-semibold text-[var(--hud-ink)]">
                {{ seriesTotals[series.key] }}
              </span>
            </div>
          </div>

          <!-- Borderless 96px Chart Surface with Faint Dashed Horizontal Gridlines -->
          <div v-if="renderedBars.length > 0" class="mt-1.5 relative pt-0.5">
            <!-- Top peak figure on right (matching 81M in mac-statistics.webp) -->
            <span
              class="pointer-events-none absolute right-0 -top-0.5 text-[10px] text-[var(--hud-muted)] hud-tabular select-none"
            >
              {{ maxBarTotal }}
            </span>

            <div class="relative">
              <!-- Faint dashed horizontal gridlines -->
              <div
                data-testid="daily-bars-gridline"
                class="hud-dashed-gridline pointer-events-none absolute inset-x-0 top-[6px]"
              />
              <div
                data-testid="daily-bars-gridline"
                class="hud-dashed-gridline pointer-events-none absolute inset-x-0 top-[51px]"
              />
              <!-- Crisp 1px baseline -->
              <div
                class="pointer-events-none absolute inset-x-0 top-[96px] h-px bg-[var(--hud-hairline)]"
              />

              <div
                :class="[
                  'grid items-end',
                  isHighDensity ? 'gap-[2px] px-0.5' : 'gap-1 px-2',
                ]"
                :style="{
                  gridTemplateColumns: `repeat(${renderedBars.length}, minmax(0, 1fr))`,
                }"
              >
                <button
                  v-for="(bar, idx) in renderedBars"
                  :key="`bar-${bar.label}-${idx}`"
                  type="button"
                  data-testid="daily-bar-column"
                  :data-bar-label="bar.label"
                  :data-group-label="bar.groupLabel"
                  :aria-label="`${bar.label}：课表 ${bar.schedule}，作业 ${bar.homework}，问答 ${bar.ragQa}，生活 ${bar.campusLife}`"
                  class="group relative flex flex-col items-center justify-end h-[96px] cursor-pointer focus-visible:outline-none overflow-visible"
                  @mouseenter="activeBarIndex = idx"
                  @focus="activeBarIndex = idx"
                  @click="activeBarIndex = idx"
                >
                  <svg
                    :viewBox="isHighDensity ? `0 0 6 ${CHART_HEIGHT}` : `0 0 12 ${CHART_HEIGHT}`"
                    :class="[
                      'w-full h-[96px] overflow-visible transition-opacity',
                      isHighDensity ? 'max-w-[6px]' : 'max-w-[12px]',
                    ]"
                    :style="{
                      opacity: activeBarIndex === null || activeBarIndex === idx ? 1 : 0.62,
                    }"
                    aria-hidden="true"
                  >
                    <rect
                      v-for="seg in computeBarSegments(bar)"
                      :key="seg.key"
                      :x="isHighDensity ? 1.25 : 2.5"
                      :y="seg.y"
                      :width="isHighDensity ? 3.5 : 7"
                      :height="seg.height"
                      :rx="isHighDensity ? 0.9 : 1.5"
                      :fill="seg.color"
                    />
                  </svg>
                </button>
              </div>

              <!-- Clean Non-Clipped X-Axis Milestones (left-anchored start, centered middle, right-anchored end) -->
              <div
                data-testid="daily-bars-xaxis"
                class="relative mt-1 h-[13px] w-full select-none"
              >
                <span
                  v-for="tick in xAxisMilestones"
                  :key="`axis-tick-${tick.sourceIndex}-${tick.label}`"
                  data-testid="daily-bars-axis-tick"
                  class="absolute top-0 text-[10px] leading-[13px] hud-tabular whitespace-nowrap"
                  :class="
                    selectedBar?.sourceIndex === tick.sourceIndex
                      ? 'text-[var(--hud-ink)] font-semibold'
                      : 'text-[var(--hud-muted)]'
                  "
                  :style="tick.style"
                >
                  {{ tick.label }}
                </span>
              </div>
            </div>
          </div>

          <!-- Hairline Readout Strip -->
          <div
            v-if="selectedBar !== null"
            data-testid="daily-bar-readout"
            class="mt-1.5 pt-1.5 border-t border-[var(--hud-hairline)] flex flex-wrap items-center justify-between gap-2 text-[11px] hud-tabular"
          >
            <div class="flex items-center gap-2 min-w-0">
              <span class="font-semibold text-[var(--hud-ink)]">{{ selectedBar.label }}</span>
              <span
                v-if="selectedBar.sliceCount > 1"
                class="text-[10.5px] text-[var(--hud-muted)]"
              >
                {{ selectedBar.groupLabel }}周计 {{ selectedBar.parentTotal }}
              </span>
            </div>
            <div class="flex flex-wrap items-center gap-2.5 text-[11px]">
              <span class="text-[#0a84ff]">课表 {{ selectedBar.schedule }}</span>
              <span class="text-[#e29858]">作业 {{ selectedBar.homework }}</span>
              <span class="text-[#3ddc84]">问答 {{ selectedBar.ragQa }}</span>
              <span class="text-[#b699eb]">生活 {{ selectedBar.campusLife }}</span>
              <span class="font-semibold text-[var(--hud-ink)]">
                合计
                {{
                  selectedBar.schedule +
                  selectedBar.homework +
                  selectedBar.ragQa +
                  selectedBar.campusLife
                }}
              </span>
            </div>
          </div>
        </div>

        <!-- Mode B: 3-Mode Retrieval Evaluation (Keyword / Vector / Hybrid RRF) + Admin Trigger -->
        <div v-else data-testid="eval-comparison-panel" class="mt-2 space-y-2">
          <!-- Status + Admin One-Click Trigger Toolbar -->
          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div class="flex flex-wrap items-center gap-1.5">
              <span
                class="inline-flex items-center gap-1 rounded-[5px] px-2 py-0.5 font-medium"
                :class="
                  evalComparison.source === 'live_eval_runs'
                    ? 'bg-[#3ddc84]/15 text-[#3ddc84]'
                    : 'bg-[#ffd23f]/15 text-[#ffd23f]'
                "
              >
                <CheckCircle2 class="h-3 w-3" aria-hidden="true" />
                <span>
                  {{
                    evalComparison.source === "live_eval_runs"
                      ? "实测记录 (live_eval_runs)"
                      : "基线参考 (baseline_reference)"
                  }}
                </span>
              </span>

              <span
                v-if="hybridVsKeywordHitGain"
                class="inline-flex items-center gap-1 rounded-[5px] bg-[#3ddc84]/12 px-2 py-0.5 font-semibold text-[#3ddc84] hud-tabular"
              >
                <ShieldCheck class="h-3 w-3" aria-hidden="true" />
                <span>Hybrid RRF 增益 {{ hybridVsKeywordHitGain }}</span>
              </span>

              <span
                v-if="evalFeedback"
                data-testid="eval-trigger-feedback"
                role="status"
                class="inline-flex items-center rounded-[5px] px-2 py-0.5 text-[10.5px] font-medium"
                :class="
                  evalFeedback.tone === 'ok'
                    ? 'bg-[#3ddc84]/14 text-[#3ddc84]'
                    : 'bg-[#ff453a]/14 text-[#ff6961]'
                "
              >
                {{ evalFeedback.message }}
              </span>
            </div>

            <!-- Admin One-Click Eval Trigger -->
            <button
              type="button"
              data-testid="eval-run-trigger-btn"
              aria-label="管理员一键触发 3 模式检索评测"
              :disabled="evalRunning"
              class="inline-flex h-[24px] items-center gap-1.5 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-2.5 text-[11px] font-medium text-[var(--hud-ink)] transition-colors hover:bg-[var(--hud-card-hover)] disabled:opacity-55 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
              @click="emit('trigger-eval')"
            >
              <RefreshCw
                v-if="evalRunning"
                class="h-3 w-3 animate-spin text-[#0a84ff]"
                aria-hidden="true"
              />
              <Play v-else class="h-3 w-3 text-[#3ddc84]" aria-hidden="true" />
              <span>{{ evalRunning ? "评测运行中..." : "一键运行评测" }}</span>
            </button>
          </div>

          <!-- 3-Mode Summary Strip (Keyword / Vector / Hybrid RRF) -->
          <div class="grid grid-cols-3 gap-2">
            <div
              v-for="item in orderedEvalModes"
              :key="`summary-${item.mode}`"
              :data-testid="`eval-mode-card-${item.mode}`"
              class="rounded-[8px] border px-2.5 py-1.5"
              :style="{
                borderColor:
                  item.mode === 'hybrid'
                    ? 'rgba(61, 220, 132, 0.35)'
                    : 'var(--hud-border)',
              }"
            >
              <div class="flex items-center justify-between gap-1">
                <span
                  class="inline-flex items-center gap-1.5 text-[11px] font-semibold"
                  :style="{ color: EVAL_MODE_META[item.mode].color }"
                >
                  <span
                    class="h-[6px] w-[6px] rounded-full"
                    :style="{ backgroundColor: EVAL_MODE_META[item.mode].color }"
                  />
                  {{ EVAL_MODE_META[item.mode].label }}
                </span>
                <span class="text-[10px] text-[var(--hud-muted)] hud-tabular">
                  {{ item.p95LatencyMs !== null ? `${Math.round(item.p95LatencyMs)} ms` : "--" }}
                </span>
              </div>
              <p class="mt-0.5 text-[16px] leading-[20px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
                {{ formatPercent(item.hitRate) }}
              </p>
              <p class="text-[10px] leading-[13px] text-[var(--hud-dim)] hud-tabular">
                引用 {{ formatPercent(item.citationAccuracy) }} · 拒答 {{ formatPercent(item.refusalAccuracy) }}
              </p>
            </div>
          </div>

          <!-- 4 Metric Comparison Columns in Single Compact Row (Hit Rate / Citation / Refusal / P95 ms) -->
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-1.5 border-t border-[var(--hud-hairline)]">
            <!-- Hit Rate -->
            <div data-testid="eval-metric-hit-rate" class="space-y-1 min-w-0">
              <div class="flex items-center justify-between text-[10.5px]">
                <span class="font-medium text-[var(--hud-ink)] truncate">命中率</span>
                <span class="text-[9.5px] text-[var(--hud-muted)] shrink-0">Hit</span>
              </div>
              <div v-for="item in orderedEvalModes" :key="`hit-${item.mode}`" class="space-y-0.5">
                <div class="flex items-center justify-between text-[10px] leading-[12px] hud-tabular">
                  <span class="text-[var(--hud-dim)] truncate">{{ EVAL_MODE_META[item.mode].shortLabel }}</span>
                  <span class="font-semibold text-[var(--hud-ink)] shrink-0">{{ formatPercent(item.hitRate) }}</span>
                </div>
                <div class="h-[3px] rounded-full bg-[var(--hud-ring-track)] overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    :style="{
                      width: `${toPercent(item.hitRate)}%`,
                      backgroundColor: EVAL_MODE_META[item.mode].color,
                    }"
                  />
                </div>
              </div>
            </div>

            <!-- Citation Accuracy -->
            <div data-testid="eval-metric-citation-accuracy" class="space-y-1 min-w-0">
              <div class="flex items-center justify-between text-[10.5px]">
                <span class="font-medium text-[var(--hud-ink)] truncate">引用准确率</span>
                <span class="text-[9.5px] text-[var(--hud-muted)] shrink-0">BR-09</span>
              </div>
              <div v-for="item in orderedEvalModes" :key="`cit-${item.mode}`" class="space-y-0.5">
                <div class="flex items-center justify-between text-[10px] leading-[12px] hud-tabular">
                  <span class="text-[var(--hud-dim)] truncate">{{ EVAL_MODE_META[item.mode].shortLabel }}</span>
                  <span class="font-semibold text-[var(--hud-ink)] shrink-0">{{ formatPercent(item.citationAccuracy) }}</span>
                </div>
                <div class="h-[3px] rounded-full bg-[var(--hud-ring-track)] overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    :style="{
                      width: `${toPercent(item.citationAccuracy)}%`,
                      backgroundColor: EVAL_MODE_META[item.mode].color,
                    }"
                  />
                </div>
              </div>
            </div>

            <!-- Refusal Accuracy -->
            <div data-testid="eval-metric-refusal-accuracy" class="space-y-1 min-w-0">
              <div class="flex items-center justify-between text-[10.5px]">
                <span class="font-medium text-[var(--hud-ink)] truncate">拒答准确率</span>
                <span class="text-[9.5px] text-[var(--hud-muted)] shrink-0">零编造</span>
              </div>
              <div v-for="item in orderedEvalModes" :key="`ref-${item.mode}`" class="space-y-0.5">
                <div class="flex items-center justify-between text-[10px] leading-[12px] hud-tabular">
                  <span class="text-[var(--hud-dim)] truncate">{{ EVAL_MODE_META[item.mode].shortLabel }}</span>
                  <span class="font-semibold text-[var(--hud-ink)] shrink-0">{{ formatPercent(item.refusalAccuracy) }}</span>
                </div>
                <div class="h-[3px] rounded-full bg-[var(--hud-ring-track)] overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    :style="{
                      width: `${toPercent(item.refusalAccuracy)}%`,
                      backgroundColor: EVAL_MODE_META[item.mode].color,
                    }"
                  />
                </div>
              </div>
            </div>

            <!-- P95 Latency -->
            <div data-testid="eval-metric-p95-latency" class="space-y-1 min-w-0">
              <div class="flex items-center justify-between text-[10.5px]">
                <span class="font-medium text-[var(--hud-ink)] truncate">P95 延迟</span>
                <span class="text-[9.5px] text-[var(--hud-muted)] shrink-0">ms</span>
              </div>
              <div v-for="item in orderedEvalModes" :key="`lat-${item.mode}`" class="space-y-0.5">
                <div class="flex items-center justify-between text-[10px] leading-[12px] hud-tabular">
                  <span class="text-[var(--hud-dim)] truncate">{{ EVAL_MODE_META[item.mode].shortLabel }}</span>
                  <span class="font-semibold text-[var(--hud-ink)] shrink-0">
                    {{ item.p95LatencyMs !== null ? `${Math.round(item.p95LatencyMs)} ms` : "--" }}
                  </span>
                </div>
                <div class="h-[3px] rounded-full bg-[var(--hud-ring-track)] overflow-hidden">
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    :style="{
                      width: `${latencyWidthPercent(item.p95LatencyMs)}%`,
                      backgroundColor: EVAL_MODE_META[item.mode].color,
                    }"
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Right 38% Card: 信息来源分布 (124px SVG Donut on Left + Borderless Right-Aligned Legend) -->
    <div
      class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3.5 py-2.5 text-[var(--hud-ink)] flex flex-col"
    >
      <div class="flex items-start justify-between gap-2">
        <div>
          <h2 class="text-[13.5px] leading-[18px] font-semibold tracking-tight text-[var(--hud-ink)]">
            信息来源分布
          </h2>
          <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-dim)]">
            知识条目与实时校务占比 · 点击来源高亮详情
          </p>
        </div>
        <button
          v-if="localSelectedSourceId !== null"
          type="button"
          data-testid="donut-clear-selection"
          class="text-[11px] font-medium text-[var(--hud-dim)] hover:text-[var(--hud-ink)] cursor-pointer transition-colors"
          @click="
            localSelectedSourceId = null;
            emit('select-source', null);
          "
        >
          全部来源
        </button>
      </div>

      <!-- Side-by-Side 124px SVG Donut (stroke-width="20") + Borderless Right-Aligned Legend -->
      <div class="my-auto pt-2 grid grid-cols-1 sm:grid-cols-[124px_minmax(0,1fr)] gap-3.5 items-center">
          <!-- 124px SVG Donut -->
          <div class="relative h-[124px] w-[124px] mx-auto sm:mx-0 shrink-0">
            <svg
              data-testid="source-donut-svg"
              :width="DONUT_SIZE"
              :height="DONUT_SIZE"
              :viewBox="`0 0 ${DONUT_SIZE} ${DONUT_SIZE}`"
              class="h-[124px] w-[124px]"
              role="img"
              aria-label="信息来源分布环形图"
            >
              <circle
                :cx="DONUT_CENTER"
                :cy="DONUT_CENTER"
                :r="DONUT_RADIUS"
                fill="none"
                stroke="var(--hud-ring-track)"
                :stroke-width="DONUT_STROKE_WIDTH"
              />
              <circle
                v-for="seg in donutSegments"
                :key="seg.item.id"
                data-testid="donut-segment"
                :data-source-id="seg.item.id"
                :cx="DONUT_CENTER"
                :cy="DONUT_CENTER"
                :r="DONUT_RADIUS"
                fill="none"
                :stroke="seg.strokeColor"
                :stroke-width="DONUT_STROKE_WIDTH"
                :stroke-dasharray="seg.dashArray"
                :stroke-dashoffset="seg.dashOffset"
                stroke-linecap="butt"
                :transform="`rotate(-90 ${DONUT_CENTER} ${DONUT_CENTER})`"
                class="transition-opacity duration-150 cursor-pointer"
                :style="{
                  opacity: focusedSourceId === null || focusedSourceId === seg.item.id ? 1 : 0.32,
                }"
                @mouseenter="hoveredSourceId = seg.item.id"
                @mouseleave="hoveredSourceId = null"
                @click="toggleSourceSelection(seg.item.id)"
              />
            </svg>

            <!-- Center Figure -->
            <div
              data-testid="donut-center-figure"
              class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-3"
            >
              <template v-if="focusedSource !== null">
                <span class="text-[16px] leading-[19px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
                  {{ focusedSource.sharePercent.toFixed(1) }}%
                </span>
                <span class="mt-0.5 text-[10px] leading-[12px] text-[var(--hud-dim)] hud-tabular">
                  {{ focusedSource.count }} 条
                </span>
              </template>
              <template v-else>
                <span class="text-[18px] leading-[21px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular">
                  {{ totalSourceCount }}
                </span>
                <span class="mt-0.5 text-[10px] leading-[12px] text-[var(--hud-dim)]">
                  总条目
                </span>
              </template>
            </div>
          </div>

          <!-- Borderless Right-Aligned Legend Rows -->
          <div
            data-testid="donut-legend-list"
            class="flex flex-col gap-[1px] min-w-0"
            role="list"
            aria-label="信息来源分布图例"
          >
            <button
              v-for="seg in donutSegments"
              :key="`legend-${seg.item.id}`"
              type="button"
              role="listitem"
              data-testid="donut-legend-item"
              :data-source-id="seg.item.id"
              :aria-pressed="localSelectedSourceId === seg.item.id"
              class="w-full flex items-start justify-between gap-2 rounded-[5px] px-2 py-1 text-left transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
              :class="
                localSelectedSourceId === seg.item.id
                  ? 'bg-[var(--hud-card-hover)]'
                  : 'hover:bg-[var(--hud-card-hover)]/70'
              "
              @mouseenter="hoveredSourceId = seg.item.id"
              @mouseleave="hoveredSourceId = null"
              @click="toggleSourceSelection(seg.item.id)"
            >
              <div class="flex items-start gap-2 min-w-0">
                <span
                  data-testid="donut-legend-dot"
                  class="mt-[4.5px] h-[7px] w-[7px] rounded-full shrink-0"
                  :style="{ backgroundColor: seg.strokeColor }"
                  aria-hidden="true"
                />
                <div class="min-w-0">
                  <p class="text-[12px] leading-[15px] font-medium text-[var(--hud-ink)] truncate">
                    {{ seg.item.label }}
                  </p>
                  <p class="text-[10px] leading-[13px] text-[var(--hud-muted)] truncate">
                    {{ seg.item.detail }}
                  </p>
                </div>
              </div>

              <div class="flex items-baseline gap-1.5 shrink-0 text-right hud-tabular">
                <span class="text-[12px] leading-[15px] font-semibold text-[var(--hud-ink)]">
                  {{ seg.item.count }}
                </span>
                <span class="w-[38px] text-[11.5px] leading-[15px] text-[var(--hud-dim)]">
                  {{ seg.item.sharePercent.toFixed(1) }}%
                </span>
              </div>
            </button>
          </div>
        </div>

      <!-- Borderless Hairline Selected Source Footnote -->
      <div
        v-if="focusedSource !== null"
        data-testid="donut-selected-detail"
        class="mt-1.5 pt-1.5 border-t border-[var(--hud-hairline)] text-[10.5px] leading-[14px] text-[var(--hud-dim)] truncate"
      >
        <strong class="font-semibold text-[var(--hud-ink)]">{{ focusedSource.label }}</strong>
        <span> · {{ focusedSource.detail }}</span>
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

.hud-dashed-gridline {
  border-top: 1px dashed rgba(255, 255, 255, 0.06);
}

:global([data-theme="light"]) .hud-dashed-gridline {
  border-top-color: rgba(0, 0, 0, 0.07);
}
</style>
