<script lang="ts">
export interface HudDailyBar {
  readonly label: string;
  readonly schedule: number;
  readonly homework: number;
  readonly ragQa: number;
  readonly campusLife: number;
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

export function isHudEvalModeName(value: unknown): value is HudEvalModeName {
  return value === "keyword" || value === "vector" || value === "hybrid";
}

export function isHudEvalSource(value: unknown): value is HudEvalSource {
  return value === "live_eval_runs" || value === "baseline_reference";
}
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { BarChart3, CheckCircle2, Clock3, Layers, PieChart, ShieldCheck } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    dailyBars: readonly HudDailyBar[];
    evalComparison: HudEvalComparison;
    sourceShare: readonly HudSourceShareItem[];
    chartMode?: HudChartMode;
    selectedSourceId?: string | null;
  }>(),
  {
    chartMode: "daily_bars",
    selectedSourceId: null,
  },
);

const emit = defineEmits<{
  (event: "update:chartMode", mode: HudChartMode): void;
  (event: "select-source", sourceId: string | null): void;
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
] as const;

const EVAL_MODE_META: Readonly<
  Record<
    HudEvalModeName,
    {
      readonly label: string;
      readonly shortLabel: string;
      readonly color: string;
      readonly tint: string;
    }
  >
> = {
  keyword: {
    label: "Keyword 关键词",
    shortLabel: "Keyword",
    color: "#98989d",
    tint: "rgba(152, 152, 157, 0.16)",
  },
  vector: {
    label: "Vector 向量语义",
    shortLabel: "Vector",
    color: "#b699eb",
    tint: "rgba(182, 153, 235, 0.16)",
  },
  hybrid: {
    label: "Hybrid RRF 融合",
    shortLabel: "Hybrid",
    color: "#3ddc84",
    tint: "rgba(61, 220, 132, 0.16)",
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

function setChartMode(mode: HudChartMode): void {
  activeChartMode.value = mode;
  emit("update:chartMode", mode);
}

// --- Stacked Bar Chart calculations ---
const barTotals = computed<readonly number[]>(() =>
  props.dailyBars.map(
    (bar) => bar.schedule + bar.homework + bar.ragQa + bar.campusLife,
  ),
);

const maxBarTotal = computed<number>(() => {
  let max = 0;
  for (const total of barTotals.value) {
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

const selectedBar = computed<HudDailyBar | null>(() => {
  if (activeBarIndex.value !== null) {
    const found = props.dailyBars[activeBarIndex.value];
    if (found !== undefined) {
      return found;
    }
  }
  return props.dailyBars[props.dailyBars.length - 1] ?? null;
});

interface BarSegmentRect {
  readonly key: string;
  readonly color: string;
  readonly y: number;
  readonly height: number;
}

const CHART_HEIGHT = 176;
const CHART_TOP_PAD = 12;
const CHART_USABLE_HEIGHT = CHART_HEIGHT - CHART_TOP_PAD;

function computeBarSegments(bar: HudDailyBar): readonly BarSegmentRect[] {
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
    const segHeight = Math.max(2, (entry.value / maxVal) * CHART_USABLE_HEIGHT);
    const nextY = Math.max(CHART_TOP_PAD, cursorY - segHeight);
    segments.push({
      key: entry.key,
      color: entry.color,
      y: nextY,
      height: Math.max(1, cursorY - nextY),
    });
    cursorY = nextY;
  }
  return segments;
}

// --- 50-Question 3-Mode Retrieval Comparison calculations ---
const orderedEvalModes = computed<readonly HudEvalModeMetric[]>(() => {
  const order: readonly HudEvalModeName[] = ["keyword", "vector", "hybrid"] as const;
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

// --- SVG Donut Ring calculations ---
const DONUT_RADIUS = 62;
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
    const gap = props.sourceShare.length > 1 ? Math.min(2.6, rawLength * 0.25) : 0;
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
    class="grid grid-cols-1 lg:grid-cols-12 gap-4"
  >
    <!-- Left Card (7 cols): Dual-mode visual chart -->
    <div
      class="lg:col-span-7 rounded-2xl border p-4 sm:p-5 flex flex-col justify-between"
      :style="{
        backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
        borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
        color: 'var(--hud-ink, #f5f5f7)',
      }"
    >
      <div>
        <!-- Card header + pill toggle -->
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <BarChart3 class="h-4 w-4 text-[#0a84ff]" aria-hidden="true" />
              <h2 class="text-sm sm:text-[15px] font-semibold tracking-tight">
                {{
                  activeChartMode === "daily_bars"
                    ? "每日校务堆叠分布"
                    : "50 题三路检索对比 (ADR-003)"
                }}
              </h2>
            </div>
            <p class="mt-1 text-xs" :style="{ color: 'var(--hud-dim, #98989d)' }">
              {{
                activeChartMode === "daily_bars"
                  ? "按日聚合教务课表、Canvas 作业、RAG 问答与校园生活频次"
                  : `${evalComparison.datasetVersion} · 共 ${evalComparison.totalCases} 题 · Keyword / Vector / Hybrid 实测对比`
              }}
            </p>
          </div>

          <div
            data-testid="chart-mode-toggle"
            role="tablist"
            aria-label="左侧统计图表模式"
            class="inline-flex items-center rounded-xl border p-0.5 text-xs"
            :style="{
              backgroundColor: 'var(--hud-input, #1c1c1e)',
              borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
            }"
          >
            <button
              type="button"
              role="tab"
              data-testid="chart-mode-daily-bars"
              :aria-selected="activeChartMode === 'daily_bars'"
              class="rounded-[10px] px-2.5 py-1 font-medium transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
              :style="
                activeChartMode === 'daily_bars'
                  ? {
                      backgroundColor: 'rgba(255, 255, 255, 0.12)',
                      color: 'var(--hud-ink, #f5f5f7)',
                    }
                  : { color: 'var(--hud-dim, #98989d)' }
              "
              @click="setChartMode('daily_bars')"
            >
              每日校务堆叠图
            </button>
            <button
              type="button"
              role="tab"
              data-testid="chart-mode-eval"
              :aria-selected="activeChartMode === 'eval_comparison'"
              class="rounded-[10px] px-2.5 py-1 font-medium transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
              :style="
                activeChartMode === 'eval_comparison'
                  ? {
                      backgroundColor: 'rgba(255, 255, 255, 0.12)',
                      color: 'var(--hud-ink, #f5f5f7)',
                    }
                  : { color: 'var(--hud-dim, #98989d)' }
              "
              @click="setChartMode('eval_comparison')"
            >
              50 题三路检索对比 ADR-003
            </button>
          </div>
        </div>

        <!-- Mode A: Stacked Vertical Bar Chart -->
        <div v-if="activeChartMode === 'daily_bars'" data-testid="daily-bars-chart" class="mt-4">
          <!-- Series legend -->
          <div class="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px]">
            <div
              v-for="series in STACK_SERIES"
              :key="series.key"
              class="inline-flex items-center gap-1.5 tabular-nums"
            >
              <span
                class="h-2.5 w-2.5 rounded-[3px] shrink-0"
                :style="{ backgroundColor: series.color }"
                aria-hidden="true"
              />
              <span :style="{ color: 'var(--hud-dim, #98989d)' }">{{ series.label }}</span>
              <strong :style="{ color: 'var(--hud-ink, #f5f5f7)' }">
                {{ seriesTotals[series.key] }}
              </strong>
            </div>
          </div>

          <!-- Stacked bars SVG + axis -->
          <div
            v-if="dailyBars.length > 0"
            class="mt-4 rounded-xl border p-3"
            :style="{
              backgroundColor: 'rgba(0, 0, 0, 0.18)',
              borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
            }"
          >
            <div class="grid grid-cols-[2rem_1fr] gap-2 items-end">
              <!-- Y-axis ticks -->
              <div
                class="flex flex-col justify-between h-[176px] pb-0.5 text-right text-[10px] tabular-nums select-none"
                :style="{ color: 'var(--hud-muted, #6e6e73)' }"
              >
                <span>{{ maxBarTotal }}</span>
                <span>{{ Math.round(maxBarTotal / 2) }}</span>
                <span>0</span>
              </div>

              <!-- Columns -->
              <div class="relative">
                <!-- Horizontal reference lines -->
                <div
                  class="pointer-events-none absolute inset-x-0 top-3 border-t border-dashed"
                  style="border-color: rgba(255, 255, 255, 0.08)"
                />
                <div
                  class="pointer-events-none absolute inset-x-0 top-1/2 border-t border-dashed"
                  style="border-color: rgba(255, 255, 255, 0.08)"
                />

                <div
                  class="grid gap-1.5 items-end"
                  :style="{
                    gridTemplateColumns: `repeat(${dailyBars.length}, minmax(0, 1fr))`,
                  }"
                >
                  <button
                    v-for="(bar, idx) in dailyBars"
                    :key="`bar-${bar.label}-${idx}`"
                    type="button"
                    data-testid="daily-bar-column"
                    :aria-label="`${bar.label}：课表 ${bar.schedule}，作业 ${bar.homework}，问答 ${bar.ragQa}，生活 ${bar.campusLife}`"
                    class="group flex flex-col items-center gap-1.5 cursor-pointer focus-visible:outline-none"
                    @mouseenter="activeBarIndex = idx"
                    @focus="activeBarIndex = idx"
                    @click="activeBarIndex = idx"
                  >
                    <svg
                      :viewBox="`0 0 24 ${CHART_HEIGHT}`"
                      class="w-full max-w-[28px] h-[176px] overflow-visible transition-opacity"
                      :style="{
                        opacity:
                          activeBarIndex === null || activeBarIndex === idx ? 1 : 0.65,
                      }"
                      aria-hidden="true"
                    >
                      <rect
                        v-for="seg in computeBarSegments(bar)"
                        :key="seg.key"
                        x="3"
                        :y="seg.y"
                        width="18"
                        :height="seg.height"
                        rx="2.5"
                        :fill="seg.color"
                      />
                    </svg>
                    <span
                      class="text-[10px] tabular-nums truncate max-w-full"
                      :style="{
                        color:
                          selectedBar?.label === bar.label
                            ? 'var(--hud-ink, #f5f5f7)'
                            : 'var(--hud-muted, #6e6e73)',
                        fontWeight: selectedBar?.label === bar.label ? 600 : 400,
                      }"
                    >
                      {{ bar.label }}
                    </span>
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- Active bar detail readout -->
          <div
            v-if="selectedBar"
            data-testid="daily-bar-readout"
            class="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs"
            :style="{
              backgroundColor: 'rgba(255, 255, 255, 0.03)',
              borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
            }"
          >
            <span class="font-semibold tabular-nums">{{ selectedBar.label }}</span>
            <div class="flex flex-wrap items-center gap-3 text-[11px] tabular-nums">
              <span style="color: #0a84ff">课表 {{ selectedBar.schedule }}</span>
              <span style="color: #e29858">作业 {{ selectedBar.homework }}</span>
              <span style="color: #3ddc84">问答 {{ selectedBar.ragQa }}</span>
              <span style="color: #b699eb">生活 {{ selectedBar.campusLife }}</span>
              <span :style="{ color: 'var(--hud-ink, #f5f5f7)' }" class="font-semibold">
                合计 {{ selectedBar.schedule + selectedBar.homework + selectedBar.ragQa + selectedBar.campusLife }}
              </span>
            </div>
          </div>
        </div>

        <!-- Mode B: 50-Question 3-Mode Retrieval Comparison (ADR-003) -->
        <div
          v-else
          data-testid="eval-comparison-panel"
          class="mt-4 space-y-3.5"
        >
          <!-- Dataset & source status bar -->
          <div class="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div class="flex flex-wrap items-center gap-2">
              <span
                class="inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-medium"
                :style="
                  evalComparison.source === 'live_eval_runs'
                    ? {
                        backgroundColor: 'rgba(61, 220, 132, 0.16)',
                        color: '#3ddc84',
                      }
                    : {
                        backgroundColor: 'rgba(255, 210, 63, 0.16)',
                        color: '#ffd23f',
                      }
                "
              >
                <CheckCircle2 class="h-3 w-3" aria-hidden="true" />
                {{
                  evalComparison.source === "live_eval_runs"
                    ? "实测评测数据 (live_eval_runs)"
                    : "参考基线数据 (baseline_reference)"
                }}
              </span>
              <span
                class="rounded-md border px-2 py-0.5 tabular-nums"
                :style="{
                  borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
                  color: 'var(--hud-dim, #98989d)',
                }"
              >
                {{ evalComparison.datasetVersion }} · {{ evalComparison.totalCases }} 题
              </span>
            </div>

            <span
              v-if="hybridVsKeywordHitGain"
              class="inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold tabular-nums"
              style="background-color: rgba(61, 220, 132, 0.14); color: #3ddc84"
            >
              <ShieldCheck class="h-3 w-3" aria-hidden="true" />
              Hybrid 命中率增益 {{ hybridVsKeywordHitGain }}
            </span>
          </div>

          <!-- Mode summary cards -->
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <div
              v-for="item in orderedEvalModes"
              :key="`summary-${item.mode}`"
              :data-testid="`eval-mode-card-${item.mode}`"
              class="rounded-xl border px-3 py-2"
              :style="{
                backgroundColor: 'rgba(0, 0, 0, 0.2)',
                borderColor:
                  item.mode === 'hybrid'
                    ? 'rgba(61, 220, 132, 0.35)'
                    : 'var(--hud-border, rgba(255, 255, 255, 0.1))',
              }"
            >
              <div class="flex items-center justify-between gap-1">
                <span class="text-xs font-semibold" :style="{ color: EVAL_MODE_META[item.mode].color }">
                  {{ EVAL_MODE_META[item.mode].label }}
                </span>
                <span
                  class="text-[10px] tabular-nums"
                  :style="{ color: 'var(--hud-muted, #6e6e73)' }"
                >
                  {{ item.p95LatencyMs !== null ? `${Math.round(item.p95LatencyMs)} ms` : "--" }}
                </span>
              </div>
              <p class="mt-1 text-lg font-semibold tabular-nums">
                {{ formatPercent(item.hitRate) }}
                <span class="text-[10px] font-normal" :style="{ color: 'var(--hud-dim, #98989d)' }">
                  命中率
                </span>
              </p>
            </div>
          </div>

          <!-- 4 Metric comparison bars -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <!-- Hit Rate -->
            <div
              data-testid="eval-metric-hit-rate"
              class="rounded-xl border p-3 space-y-2"
              :style="{
                backgroundColor: 'rgba(0, 0, 0, 0.18)',
                borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
              }"
            >
              <div class="flex items-center justify-between text-[11px] font-medium">
                <span>命中率 (hit_rate)</span>
                <span :style="{ color: 'var(--hud-muted, #6e6e73)' }">越高越好</span>
              </div>
              <div
                v-for="item in orderedEvalModes"
                :key="`hit-${item.mode}`"
                class="space-y-1"
              >
                <div class="flex items-center justify-between text-[11px] tabular-nums">
                  <span :style="{ color: 'var(--hud-dim, #98989d)' }">
                    {{ EVAL_MODE_META[item.mode].shortLabel }}
                  </span>
                  <span class="font-semibold">{{ formatPercent(item.hitRate) }}</span>
                </div>
                <div class="h-2 rounded-full overflow-hidden" style="background-color: rgba(255, 255, 255, 0.08)">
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
            <div
              data-testid="eval-metric-citation-accuracy"
              class="rounded-xl border p-3 space-y-2"
              :style="{
                backgroundColor: 'rgba(0, 0, 0, 0.18)',
                borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
              }"
            >
              <div class="flex items-center justify-between text-[11px] font-medium">
                <span>引用准确率 (citation_accuracy)</span>
                <span :style="{ color: 'var(--hud-muted, #6e6e73)' }">BR-09</span>
              </div>
              <div
                v-for="item in orderedEvalModes"
                :key="`cit-${item.mode}`"
                class="space-y-1"
              >
                <div class="flex items-center justify-between text-[11px] tabular-nums">
                  <span :style="{ color: 'var(--hud-dim, #98989d)' }">
                    {{ EVAL_MODE_META[item.mode].shortLabel }}
                  </span>
                  <span class="font-semibold">{{ formatPercent(item.citationAccuracy) }}</span>
                </div>
                <div class="h-2 rounded-full overflow-hidden" style="background-color: rgba(255, 255, 255, 0.08)">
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
            <div
              data-testid="eval-metric-refusal-accuracy"
              class="rounded-xl border p-3 space-y-2"
              :style="{
                backgroundColor: 'rgba(0, 0, 0, 0.18)',
                borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
              }"
            >
              <div class="flex items-center justify-between text-[11px] font-medium">
                <span>拒答准确率 (refusal_accuracy)</span>
                <span :style="{ color: 'var(--hud-muted, #6e6e73)' }">零编造</span>
              </div>
              <div
                v-for="item in orderedEvalModes"
                :key="`ref-${item.mode}`"
                class="space-y-1"
              >
                <div class="flex items-center justify-between text-[11px] tabular-nums">
                  <span :style="{ color: 'var(--hud-dim, #98989d)' }">
                    {{ EVAL_MODE_META[item.mode].shortLabel }}
                  </span>
                  <span class="font-semibold">{{ formatPercent(item.refusalAccuracy) }}</span>
                </div>
                <div class="h-2 rounded-full overflow-hidden" style="background-color: rgba(255, 255, 255, 0.08)">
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
            <div
              data-testid="eval-metric-p95-latency"
              class="rounded-xl border p-3 space-y-2"
              :style="{
                backgroundColor: 'rgba(0, 0, 0, 0.18)',
                borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
              }"
            >
              <div class="flex items-center justify-between text-[11px] font-medium">
                <span class="inline-flex items-center gap-1">
                  <Clock3 class="h-3 w-3 text-[#82aaff]" aria-hidden="true" />
                  P95 延迟 (p95_latency_ms)
                </span>
                <span :style="{ color: 'var(--hud-muted, #6e6e73)' }">越低越快</span>
              </div>
              <div
                v-for="item in orderedEvalModes"
                :key="`lat-${item.mode}`"
                class="space-y-1"
              >
                <div class="flex items-center justify-between text-[11px] tabular-nums">
                  <span :style="{ color: 'var(--hud-dim, #98989d)' }">
                    {{ EVAL_MODE_META[item.mode].shortLabel }}
                  </span>
                  <span class="font-semibold">
                    {{ item.p95LatencyMs !== null ? `${Math.round(item.p95LatencyMs)} ms` : "--" }}
                  </span>
                </div>
                <div class="h-2 rounded-full overflow-hidden" style="background-color: rgba(255, 255, 255, 0.08)">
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

    <!-- Right Card (5 cols): Source Share SVG Donut Ring -->
    <div
      class="lg:col-span-5 rounded-2xl border p-4 sm:p-5 flex flex-col justify-between"
      :style="{
        backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
        borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
        color: 'var(--hud-ink, #f5f5f7)',
      }"
    >
      <div>
        <div class="flex items-center justify-between gap-2">
          <div>
            <div class="flex items-center gap-2">
              <PieChart class="h-4 w-4 text-[#e29858]" aria-hidden="true" />
              <h2 class="text-sm sm:text-[15px] font-semibold tracking-tight">
                各校园数据源占比
              </h2>
            </div>
            <p class="mt-1 text-xs" :style="{ color: 'var(--hud-dim, #98989d)' }">
              已发布知识条目与校园实时服务来源构成
            </p>
          </div>
          <button
            v-if="localSelectedSourceId !== null"
            type="button"
            data-testid="donut-clear-selection"
            class="rounded-lg border px-2 py-0.5 text-[11px] font-medium cursor-pointer transition-colors"
            :style="{
              borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.14))',
              color: 'var(--hud-dim, #98989d)',
            }"
            @click="
              localSelectedSourceId = null;
              emit('select-source', null);
            "
          >
            恢复全部
          </button>
        </div>

        <!-- Donut SVG + center total -->
        <div class="mt-4 flex flex-col items-center">
          <div class="relative h-[180px] w-[180px]">
            <svg
              data-testid="source-donut-svg"
              viewBox="0 0 180 180"
              class="h-full w-full"
              role="img"
              aria-label="各校园数据源占比环形图"
            >
              <!-- Background ring -->
              <circle
                cx="90"
                cy="90"
                :r="DONUT_RADIUS"
                fill="none"
                stroke="rgba(255, 255, 255, 0.08)"
                stroke-width="18"
              />
              <!-- Data segments -->
              <circle
                v-for="seg in donutSegments"
                :key="seg.item.id"
                data-testid="donut-segment"
                :data-source-id="seg.item.id"
                cx="90"
                cy="90"
                :r="DONUT_RADIUS"
                fill="none"
                :stroke="seg.strokeColor"
                :stroke-width="focusedSourceId === seg.item.id ? 22 : 18"
                :stroke-dasharray="seg.dashArray"
                :stroke-dashoffset="seg.dashOffset"
                stroke-linecap="butt"
                transform="rotate(-90 90 90)"
                class="transition-all duration-200 cursor-pointer"
                :style="{
                  opacity:
                    focusedSourceId === null || focusedSourceId === seg.item.id ? 1 : 0.35,
                }"
                @mouseenter="hoveredSourceId = seg.item.id"
                @mouseleave="hoveredSourceId = null"
                @click="toggleSourceSelection(seg.item.id)"
              />
            </svg>

            <!-- Center figure -->
            <div
              data-testid="donut-center-figure"
              class="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-5"
            >
              <template v-if="focusedSource">
                <span class="text-xl font-bold tracking-tight tabular-nums">
                  {{ focusedSource.sharePercent.toFixed(1) }}%
                </span>
                <span
                  class="mt-0.5 text-[11px] font-medium truncate max-w-[100px]"
                  :style="{ color: 'var(--hud-dim, #98989d)' }"
                >
                  {{ focusedSource.label }}
                </span>
                <span
                  class="text-[10px] tabular-nums"
                  :style="{ color: 'var(--hud-muted, #6e6e73)' }"
                >
                  {{ focusedSource.count }} 条
                </span>
              </template>
              <template v-else>
                <span class="text-2xl font-bold tracking-tight tabular-nums">
                  {{ totalSourceCount }}
                </span>
                <span
                  class="mt-0.5 text-[11px] font-medium"
                  :style="{ color: 'var(--hud-dim, #98989d)' }"
                >
                  活跃数据条目
                </span>
              </template>
            </div>
          </div>
        </div>

        <!-- Clickable legend list -->
        <div class="mt-3 space-y-1.5" role="list" aria-label="数据源占比图例">
          <button
            v-for="seg in donutSegments"
            :key="`legend-${seg.item.id}`"
            type="button"
            role="listitem"
            data-testid="donut-legend-item"
            :data-source-id="seg.item.id"
            :aria-pressed="localSelectedSourceId === seg.item.id"
            class="w-full flex items-center justify-between gap-2.5 rounded-xl border px-3 py-2 text-left transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
            :style="{
              backgroundColor:
                localSelectedSourceId === seg.item.id
                  ? 'rgba(255, 255, 255, 0.09)'
                  : 'rgba(255, 255, 255, 0.025)',
              borderColor:
                localSelectedSourceId === seg.item.id
                  ? seg.strokeColor
                  : 'var(--hud-border, rgba(255, 255, 255, 0.08))',
            }"
            @mouseenter="hoveredSourceId = seg.item.id"
            @mouseleave="hoveredSourceId = null"
            @click="toggleSourceSelection(seg.item.id)"
          >
            <div class="flex items-center gap-2.5 min-w-0">
              <span
                class="h-2.5 w-2.5 rounded-full shrink-0"
                :style="{ backgroundColor: seg.strokeColor }"
                aria-hidden="true"
              />
              <div class="min-w-0">
                <p class="text-xs font-medium truncate">{{ seg.item.label }}</p>
                <p
                  class="text-[11px] truncate"
                  :style="{ color: 'var(--hud-muted, #6e6e73)' }"
                >
                  {{ seg.item.detail }}
                </p>
              </div>
            </div>
            <div class="text-right shrink-0 tabular-nums">
              <p class="text-xs font-semibold">{{ seg.item.sharePercent.toFixed(1) }}%</p>
              <p class="text-[10px]" :style="{ color: 'var(--hud-dim, #98989d)' }">
                {{ seg.item.count }} 条
              </p>
            </div>
          </button>
        </div>
      </div>

      <!-- Focused source detail strip -->
      <div
        v-if="focusedSource"
        data-testid="donut-selected-detail"
        class="mt-3 flex items-center gap-2 rounded-xl border px-3 py-2 text-[11px]"
        :style="{
          backgroundColor: 'rgba(0, 0, 0, 0.2)',
          borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.1))',
          color: 'var(--hud-dim, #98989d)',
        }"
      >
        <Layers class="h-3.5 w-3.5 shrink-0 text-[#e29858]" aria-hidden="true" />
        <span class="truncate">
          <strong :style="{ color: 'var(--hud-ink, #f5f5f7)' }">{{ focusedSource.label }}</strong>：{{
            focusedSource.detail
          }}
        </span>
      </div>
    </div>
  </section>
</template>
