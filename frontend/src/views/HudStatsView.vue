<script lang="ts">
import {
  type FetchOptions,
  type ParseResult,
  fail,
  ok,
  p,
  requestJson,
} from "../api/guards";
import { runEvalBenchmark } from "../api/ops_and_events";
import {
  type HudHeatmapCell,
  type HudHeatmapSummary,
  isHudHeatmapLevel,
} from "../components/stats/HudSemesterHeatmap.vue";
import {
  type HudChartMode,
  type HudDailyBar,
  type HudEvalComparison,
  type HudEvalFeedback,
  type HudEvalModeMetric,
  type HudSourceShareItem,
  isHudEvalModeName,
  isHudEvalSource,
} from "../components/stats/HudSourceDonutAndBars.vue";

export type {
  HudChartMode,
  HudDailyBar,
  HudEvalComparison,
  HudEvalFeedback,
  HudEvalModeMetric,
  HudHeatmapCell,
  HudHeatmapSummary,
  HudSourceShareItem,
};

export const HUD_STATS_RANGES = ["today", "7d", "semester", "eval"] as const;
export type HudStatsRange = (typeof HUD_STATS_RANGES)[number];

export const HUD_KPI_ACCENTS = ["ok", "warning", "critical", "turn", "peach"] as const;
export type HudKpiAccent = (typeof HUD_KPI_ACCENTS)[number];

export const SPARKLINE_BAR_COUNT = 48;
export const SPARKLINE_HEIGHT = 24;
export const SPARKLINE_BAR_WIDTH = 2.5;
export const SPARKLINE_BAR_GAP = 1.5;
export const SPARKLINE_VIEWBOX_WIDTH =
  SPARKLINE_BAR_COUNT * SPARKLINE_BAR_WIDTH + (SPARKLINE_BAR_COUNT - 1) * SPARKLINE_BAR_GAP;

export interface HudSparklineBar {
  readonly index: number;
  readonly x: number;
  readonly y: number;
  readonly width: number;
  readonly height: number;
  readonly opacity: number;
}

export interface HudKpiItem {
  readonly id: string;
  readonly label: string;
  readonly value: string;
  readonly subtext: string;
  readonly accent: HudKpiAccent;
  readonly sparkline: readonly number[];
}

export interface HudStatisticsData {
  readonly range: HudStatsRange;
  readonly generatedAt: string;
  readonly semesterLabel: string;
  readonly currentWeek: number;
  readonly kpis: readonly HudKpiItem[];
  readonly heatmapCells: readonly HudHeatmapCell[];
  readonly heatmapSummary: HudHeatmapSummary;
  readonly dailyBars: readonly HudDailyBar[];
  readonly evalComparison: HudEvalComparison;
  readonly sourceShare: readonly HudSourceShareItem[];
}

export type HudModuleFilterId =
  | "all"
  | "academics"
  | "canvas"
  | "rag"
  | "library"
  | "life"
  | "yourtj";

export function isHudStatsRange(value: unknown): value is HudStatsRange {
  return value === "today" || value === "7d" || value === "semester" || value === "eval";
}

export function isHudKpiAccent(value: unknown): value is HudKpiAccent {
  return (
    value === "ok" ||
    value === "warning" ||
    value === "critical" ||
    value === "turn" ||
    value === "peach"
  );
}

/** Smoothly upsamples or downsamples `values` into an exact 48-bar vertical micro-histogram. */
export function upsampleSparklineBars(
  values: readonly number[],
  barCount: number = SPARKLINE_BAR_COUNT,
): readonly HudSparklineBar[] {
  const safeCount = Math.max(1, Math.floor(barCount));
  const minBarHeight = 3;
  const maxBarHeight = SPARKLINE_HEIGHT - 1;

  const sampled: number[] = [];
  if (values.length === 0) {
    for (let i = 0; i < safeCount; i += 1) {
      sampled.push(0);
    }
  } else if (values.length === 1) {
    const single = values[0] ?? 0;
    for (let i = 0; i < safeCount; i += 1) {
      sampled.push(single);
    }
  } else {
    const lastIdx = values.length - 1;
    for (let i = 0; i < safeCount; i += 1) {
      const pos = safeCount === 1 ? 0 : (i / (safeCount - 1)) * lastIdx;
      const idx0 = Math.floor(pos);
      const idx1 = Math.min(lastIdx, idx0 + 1);
      const frac = pos - idx0;
      const smooth = frac * frac * (3 - 2 * frac);
      const v0 = values[idx0] ?? 0;
      const v1 = values[idx1] ?? v0;
      sampled.push(v0 + (v1 - v0) * smooth);
    }
  }

  let minVal = sampled[0] ?? 0;
  let maxVal = sampled[0] ?? 0;
  for (const val of sampled) {
    if (val < minVal) minVal = val;
    if (val > maxVal) maxVal = val;
  }
  const span = maxVal - minVal;
  const pitch = SPARKLINE_BAR_WIDTH + SPARKLINE_BAR_GAP;

  return sampled.map((val, idx) => {
    const ratio =
      values.length === 0
        ? 0
        : span === 0
          ? maxVal > 0
            ? 0.45
            : 0.08
          : (val - minVal) / span;
    const clampedRatio = Math.max(0, Math.min(1, ratio));
    const height =
      values.length === 0
        ? minBarHeight
        : minBarHeight + clampedRatio * (maxBarHeight - minBarHeight);
    const x = idx * pitch;
    const y = SPARKLINE_HEIGHT - height;
    const progress = safeCount > 1 ? idx / (safeCount - 1) : 1;
    const opacity =
      values.length === 0 ? 0.28 : 0.46 + 0.34 * progress + 0.2 * clampedRatio;

    return {
      index: idx,
      x: Number(x.toFixed(2)),
      y: Number(y.toFixed(2)),
      width: SPARKLINE_BAR_WIDTH,
      height: Number(height.toFixed(2)),
      opacity: Number(Math.min(1, opacity).toFixed(2)),
    };
  });
}

const parseKpiItem = p.object("HudKpiItem", {
  id: p.reqStr("id"),
  label: p.reqStr("label"),
  value: p.reqStr("value"),
  subtext: p.str("subtext"),
  accent: p.custom((obj): ParseResult<HudKpiAccent> =>
    isHudKpiAccent(obj["accent"]) ? ok(obj["accent"]) : fail("Invalid kpi accent"),
  ),
  sparkline: p.numList("sparkline"),
});

const parseHeatmapCell = p.object("HudHeatmapCell", {
  week: p.num("week", { int: true, min: 1, max: 18 }),
  weekday: p.num("weekday", { int: true, min: 1, max: 7 }),
  date: p.reqStr("date"),
  count: p.num("count", { int: true, min: 0 }),
  level: p.custom((obj): ParseResult<HudHeatmapCell["level"]> =>
    isHudHeatmapLevel(obj["level"]) ? ok(obj["level"]) : fail("Invalid heatmap level"),
  ),
  courses: p.num("courses", { int: true, min: 0 }),
  deadlines: p.num("deadlines", { int: true, min: 0 }),
  events: p.num("events", { int: true, min: 0 }),
  summary: p.str("summary"),
});

const parseHeatmapSummary = p.object("HudHeatmapSummary", {
  activeDays: p.num("active_days", { int: true, min: 0 }),
  totalDays: p.num("total_days", { int: true, min: 0 }),
  dailyAvg: p.num("daily_avg", { min: 0 }),
  peakLabel: p.reqStr("peak_label"),
  streakDays: p.num("streak_days", { int: true, min: 0 }),
});

const parseDailyBar = p.object("HudDailyBar", {
  label: p.reqStr("label"),
  schedule: p.num("schedule", { min: 0 }),
  homework: p.num("homework", { min: 0 }),
  ragQa: p.num("rag_qa", { min: 0 }),
  campusLife: p.num("campus_life", { min: 0 }),
});

const parseEvalModeMetric = p.object("HudEvalModeMetric", {
  mode: p.custom((obj): ParseResult<HudEvalModeMetric["mode"]> =>
    isHudEvalModeName(obj["mode"]) ? ok(obj["mode"]) : fail("Invalid eval mode"),
  ),
  hitRate: p.num("hit_rate", { min: 0, max: 100 }),
  citationAccuracy: p.num("citation_accuracy", { min: 0, max: 100 }),
  refusalAccuracy: p.num("refusal_accuracy", { min: 0, max: 100 }),
  p95LatencyMs: p.optNum("p95_latency_ms", { min: 0 }),
});

const parseEvalComparison = p.object("HudEvalComparison", {
  datasetVersion: p.reqStr("dataset_version"),
  totalCases: p.num("total_cases", { int: true, min: 0 }),
  source: p.custom((obj): ParseResult<HudEvalComparison["source"]> =>
    isHudEvalSource(obj["source"]) ? ok(obj["source"]) : fail("Invalid eval source"),
  ),
  modes: p.list("modes", parseEvalModeMetric),
});

const parseSourceShareItem = p.object("HudSourceShareItem", {
  id: p.reqStr("id"),
  label: p.reqStr("label"),
  count: p.num("count", { min: 0 }),
  sharePercent: p.num("share_percent", { min: 0, max: 100.5 }),
  color: p.reqStr("color"),
  detail: p.str("detail"),
});

export const parseHudStatistics: (raw: unknown) => ParseResult<HudStatisticsData> = p.object(
  "HudStatisticsData",
  {
    range: p.custom((obj): ParseResult<HudStatsRange> =>
      isHudStatsRange(obj["range"]) ? ok(obj["range"]) : fail("Invalid statistics range"),
    ),
    generatedAt: p.reqStr("generated_at"),
    semesterLabel: p.reqStr("semester_label"),
    currentWeek: p.num("current_week", { int: true, min: 0 }),
    kpis: p.list("kpis", parseKpiItem, 1),
    heatmapCells: p.list("heatmap_cells", parseHeatmapCell),
    heatmapSummary: p.field("heatmap_summary", parseHeatmapSummary),
    dailyBars: p.list("daily_bars", parseDailyBar),
    evalComparison: p.field("eval_comparison", parseEvalComparison),
    sourceShare: p.list("source_share", parseSourceShareItem),
  },
);

export function fetchHudStatistics(
  options: FetchOptions & {
    readonly range?: HudStatsRange | undefined;
  } = {},
): Promise<ParseResult<HudStatisticsData>> {
  const range: HudStatsRange = options.range ?? "semester";
  return requestJson(
    `/api/v1/hud/statistics?range=${encodeURIComponent(range)}`,
    parseHudStatistics,
    options,
  );
}
</script>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import MagpieIcon from "../components/ui/MagpieIcon.vue";

import HudSemesterHeatmap from "../components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars from "../components/stats/HudSourceDonutAndBars.vue";
import { vSlidingPill } from "../composables/useSlidingIndicator";

interface ModuleFilterOption {
  readonly id: HudModuleFilterId;
  readonly label: string;
  readonly badgeLabel: string;
  readonly kpiHints: readonly string[];
  readonly sourceHints: readonly string[];
}

const DEFAULT_MODULE_FILTER: ModuleFilterOption = {
  id: "all",
  label: "全部",
  badgeLabel: "全部模块",
  kpiHints: [],
  sourceHints: [],
};

const MODULE_FILTERS: readonly ModuleFilterOption[] = [
  DEFAULT_MODULE_FILTER,
  {
    id: "academics",
    label: "教务",
    badgeLabel: "教务",
    kpiHints: ["teaching_week", "schedule", "jw"],
    sourceHints: ["academic", "academics", "jw", "schedule", "course"],
  },
  {
    id: "canvas",
    label: "Canvas",
    badgeLabel: "Canvas",
    kpiHints: ["canvas_tasks", "homework", "canvas"],
    sourceHints: ["canvas", "homework", "assignment"],
  },
  {
    id: "rag",
    label: "知识库",
    badgeLabel: "知识库",
    kpiHints: ["rag_citation", "hybrid_eval", "rag", "eval"],
    sourceHints: ["rag", "notice", "announcement", "knowledge", "lecture"],
  },
  {
    id: "library",
    label: "图书馆",
    badgeLabel: "图书馆",
    kpiHints: ["campus_card_space", "library", "space"],
    sourceHints: ["library", "space", "campus_card", "guide"],
  },
  {
    id: "life",
    label: "生活",
    badgeLabel: "生活",
    kpiHints: ["campus_card_space", "life", "shuttle"],
    sourceHints: ["life", "campus_life", "shuttle", "sports", "service", "daily"],
  },
  {
    id: "yourtj",
    label: "YourTJ",
    badgeLabel: "YourTJ",
    kpiHints: ["teaching_week", "rag_citation"],
    sourceHints: ["yourtj", "community", "event", "events", "cli"],
  },
] as const;

const RANGE_OPTIONS: readonly { readonly value: HudStatsRange; readonly label: string }[] = [
  { value: "today", label: "今日" },
  { value: "7d", label: "近 7 天" },
  { value: "semester", label: "本学期" },
  { value: "eval", label: "50 题评测" },
] as const;

const ACCENT_STROKE: Readonly<Record<HudKpiAccent, string>> = {
  ok: "#3ddc84",
  warning: "#ffd23f",
  critical: "#ff453a",
  turn: "#82aaff",
  peach: "#e29858",
};

const selectedRange = ref<HudStatsRange>("semester");
const selectedModule = ref<HudModuleFilterId>("all");
const chartMode = ref<HudChartMode>("daily_bars");
const selectedSourceId = ref<string | null>(null);

const stats = ref<HudStatisticsData | null>(null);
const loading = ref(false);
const errorMessage = ref<string | null>(null);

const evalRunning = ref(false);
const evalFeedback = ref<HudEvalFeedback | null>(null);

let activeController: AbortController | null = null;
let evalController: AbortController | null = null;

const activeModuleOption = computed<ModuleFilterOption>(
  () => MODULE_FILTERS.find((item) => item.id === selectedModule.value) ?? DEFAULT_MODULE_FILTER,
);

const activeModuleLabel = computed<string | null>(() =>
  selectedModule.value === "all" ? null : activeModuleOption.value.badgeLabel,
);

function isKpiFocused(kpiId: string): boolean {
  if (selectedModule.value === "all") {
    return false;
  }
  const lower = kpiId.toLowerCase();
  return activeModuleOption.value.kpiHints.some((hint) => lower.includes(hint));
}

interface KpiCardRenderModel {
  readonly kpi: HudKpiItem;
  readonly stroke: string;
  readonly focused: boolean;
  readonly bars: readonly HudSparklineBar[];
}

const kpiCards = computed<readonly KpiCardRenderModel[]>(() => {
  if (stats.value === null) {
    return [];
  }
  return stats.value.kpis.map((kpi) => ({
    kpi,
    stroke: ACCENT_STROKE[kpi.accent],
    focused: isKpiFocused(kpi.id),
    bars: upsampleSparklineBars(kpi.sparkline, SPARKLINE_BAR_COUNT),
  }));
});

const kpiGridColsClass = computed<string>(() =>
  kpiCards.value.length === 4 ? "lg:grid-cols-4" : "lg:grid-cols-5",
);

function matchSourceForModule(moduleId: HudModuleFilterId): string | null {
  if (moduleId === "all" || stats.value === null) {
    return null;
  }
  const option = MODULE_FILTERS.find((item) => item.id === moduleId);
  if (option === undefined) {
    return null;
  }
  for (const item of stats.value.sourceShare) {
    const haystack = `${item.id} ${item.label}`.toLowerCase();
    if (option.sourceHints.some((hint) => haystack.includes(hint))) {
      return item.id;
    }
  }
  return null;
}

function selectModuleFilter(moduleId: HudModuleFilterId): void {
  selectedModule.value = moduleId;
  selectedSourceId.value = matchSourceForModule(moduleId);
}

async function loadStatistics(range: HudStatsRange): Promise<void> {
  activeController?.abort();
  const controller = new AbortController();
  activeController = controller;

  loading.value = true;
  errorMessage.value = null;

  try {
    const result = await fetchHudStatistics({
      range,
      signal: controller.signal,
    });
    if (controller.signal.aborted) {
      return;
    }
    if (result.ok) {
      stats.value = result.value;
      if (selectedModule.value !== "all") {
        selectedSourceId.value = matchSourceForModule(selectedModule.value);
      }
      return;
    }
    errorMessage.value = result.reason;
  } catch (err: unknown) {
    if (controller.signal.aborted) {
      return;
    }
    errorMessage.value =
      err instanceof Error && err.message.length > 0
        ? `统计数据加载失败：${err.message}`
        : "统计数据加载失败";
  } finally {
    if (!controller.signal.aborted) {
      loading.value = false;
    }
  }
}

async function handleRangeChange(range: HudStatsRange): Promise<void> {
  if (selectedRange.value === range && stats.value !== null && errorMessage.value === null) {
    return;
  }
  selectedRange.value = range;
  chartMode.value = range === "eval" ? "eval_comparison" : "daily_bars";
  await loadStatistics(range);
}

async function handleTriggerEval(): Promise<void> {
  if (evalRunning.value || stats.value === null) {
    return;
  }
  evalController?.abort();
  const controller = new AbortController();
  evalController = controller;

  evalRunning.value = true;
  evalFeedback.value = null;

  const datasetVersion = stats.value.evalComparison.datasetVersion;
  try {
    const res = await runEvalBenchmark(["keyword", "vector", "hybrid"], {
      datasetVersion,
      signal: controller.signal,
    });
    if (controller.signal.aborted) {
      return;
    }
    if (!res.ok) {
      evalFeedback.value = {
        tone: "error",
        message: res.reason,
      };
      return;
    }

    const updatedModes: HudEvalModeMetric[] = [];
    let maxCases = stats.value.evalComparison.totalCases;
    for (const run of res.value.runs) {
      if (run.totalCases > maxCases) {
        maxCases = run.totalCases;
      }
      updatedModes.push({
        mode: run.retrievalMode,
        hitRate: run.hitRate,
        citationAccuracy: run.citationAccuracy,
        refusalAccuracy: run.refusalAccuracy,
        p95LatencyMs: run.p95LatencyMs,
      });
    }

    if (updatedModes.length > 0) {
      stats.value = {
        ...stats.value,
        evalComparison: {
          datasetVersion: res.value.datasetVersion,
          totalCases: maxCases,
          source: "live_eval_runs",
          modes: updatedModes,
        },
      };
    }

    evalFeedback.value = {
      tone: "ok",
      message: `已完成 ${maxCases} 题 × 3 模式实测刷新`,
    };
  } catch (err: unknown) {
    if (controller.signal.aborted) {
      return;
    }
    evalFeedback.value = {
      tone: "error",
      message:
        err instanceof Error && err.message.length > 0
          ? `评测触发失败：${err.message}`
          : "评测触发失败，请确认管理员会话有效",
    };
  } finally {
    if (!controller.signal.aborted) {
      evalRunning.value = false;
    }
  }
}

onMounted(() => {
  void loadStatistics(selectedRange.value);
});

onUnmounted(() => {
  activeController?.abort();
  activeController = null;
  evalController?.abort();
  evalController = null;
});
</script>

<template>
  <div
    data-testid="hud-stats-view"
    class="w-full bg-[var(--hud-bg)] text-[var(--hud-ink)] transition-colors"
  >
    <div class="max-w-[1180px] mx-auto px-5 py-2 space-y-2">
      <!-- Top macOS Filter Bar: 26px Segmented Module Filter (Left) + 26px Range & Refresh (Right) -->
      <header class="flex flex-wrap items-center justify-between gap-2.5">
        <!-- Module Filter 26px Segmented Control -->
        <div
          v-sliding-pill="selectedModule"
          role="group"
          aria-label="校园模块筛选"
          class="hud-segmented relative inline-flex flex-wrap min-h-[26px] items-center rounded-[7px] p-[2px] gap-[1px]"
        >
          <button
            v-for="chip in MODULE_FILTERS"
            :key="chip.id"
            type="button"
            data-testid="module-filter-chip"
            :data-module-id="chip.id"
            :aria-pressed="selectedModule === chip.id"
            class="hud-seg-btn relative z-[1] h-[22px] rounded-[5px] px-2.5 text-[12px] leading-[20px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
            @click="selectModuleFilter(chip.id)"
          >
            {{ chip.label }}
          </button>
        </div>

        <!-- Right Controls: Semester Tag + 26px Range Segmented Control + 26px Refresh -->
        <div class="flex flex-wrap items-center gap-2">
          <span
            v-if="stats !== null"
            data-testid="stats-semester-pill"
            class="hidden sm:inline-flex h-[26px] items-center rounded-[7px] bg-[var(--hud-card)] px-2.5 text-[11.5px] font-medium text-[var(--hud-dim)] hud-tabular"
          >
            {{ stats.semesterLabel }} · 第 {{ stats.currentWeek }} 周
          </span>

          <div
            v-sliding-pill="selectedRange"
            data-testid="range-segmented"
            role="tablist"
            aria-label="统计时间范围"
            class="hud-segmented relative inline-flex h-[26px] items-center rounded-[7px] p-[2px] gap-[1px] shrink-0"
          >
            <button
              v-for="opt in RANGE_OPTIONS"
              :key="opt.value"
              type="button"
              role="tab"
              :data-testid="`range-btn-${opt.value}`"
              :aria-selected="selectedRange === opt.value"
              class="hud-seg-btn relative z-[1] h-[22px] rounded-[5px] px-2.5 text-[12px] leading-[20px] font-medium transition-colors cursor-pointer hud-tabular focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
              @click="handleRangeChange(opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>

          <button
            type="button"
            data-testid="stats-refresh-btn"
            aria-label="刷新校园统计数据"
            :disabled="loading"
            class="inline-flex h-[26px] items-center gap-1 rounded-[7px] bg-surface px-2.5 text-[12px] font-medium text-muted transition-colors hover:bg-surface-hover hover:text-foreground disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent"
            @click="loadStatistics(selectedRange)"
          >
            <MagpieIcon name="sync" :size="12" :class="{ 'animate-spin': loading }" />
          </button>
        </div>
      </header>

      <!-- Error Alert Banner -->
      <div
        v-if="errorMessage !== null"
        role="alert"
        data-testid="stats-error-banner"
        class="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-danger-soft px-3.5 py-2.5 text-[12px] text-danger-soft-foreground"
      >
        <div class="flex items-center gap-2 min-w-0">
          <MagpieIcon name="warn" :size="14" class="text-danger-soft-foreground" />
          <span class="truncate">{{ errorMessage }}</span>
        </div>
        <button
          type="button"
          data-testid="stats-retry-btn"
          class="h-[24px] rounded-full px-2.5 text-[11px] font-medium text-foreground cursor-pointer hover:bg-danger-soft-hover"
          @click="loadStatistics(selectedRange)"
        >
          重试
        </button>
      </div>

      <!-- Initial Loading Skeleton -->
      <div
        v-if="loading && stats === null"
        data-testid="stats-loading-skeleton"
        class="space-y-3.5"
        aria-busy="true"
        aria-label="正在加载统计数据"
      >
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div
            v-for="idx in 5"
            :key="`kpi-skel-${idx}`"
            class="h-[118px] rounded-[18px] bg-surface animate-pulse"
          />
        </div>
        <div class="h-[236px] rounded-[18px] bg-surface animate-pulse" />
      </div>

      <!-- Main Statistics Dashboard -->
      <template v-if="stats !== null">
        <!-- Top Figures KPI Cards with 48-Bar Micro-Histogram Sparkline -->
        <section
          aria-label="核心指标"
          :class="['grid grid-cols-1 sm:grid-cols-2 gap-3', kpiGridColsClass]"
        >
          <article
            v-for="card in kpiCards"
            :key="card.kpi.id"
            data-testid="kpi-card"
            :data-kpi-id="card.kpi.id"
            :class="[
              'rounded-[18px] px-3.5 py-3 flex flex-col justify-between transition-colors',
              card.focused ? 'bg-surface-hover' : 'bg-surface',
            ]"
          >
            <div>
              <h2 class="text-[11.5px] leading-[15px] font-normal text-muted truncate">
                {{ card.kpi.label }}
              </h2>
              <p
                data-testid="kpi-value"
                class="mt-1 text-[22px] leading-[26px] font-bold tracking-tight text-foreground hud-tabular truncate"
              >
                {{ card.kpi.value }}
              </p>
              <p class="mt-0.5 text-[11px] leading-[14px] text-muted truncate">
                {{ card.kpi.subtext }}
              </p>
            </div>

            <!-- Crisp 48-Bar Vertical Micro-Histogram Sparkline -->
            <div class="mt-2">
              <svg
                data-testid="kpi-sparkline"
                :viewBox="`0 0 ${SPARKLINE_VIEWBOX_WIDTH} ${SPARKLINE_HEIGHT}`"
                preserveAspectRatio="none"
                class="w-full h-[22px] block"
                aria-hidden="true"
              >
                <line
                  x1="0"
                  :y1="SPARKLINE_HEIGHT - 0.5"
                  :x2="SPARKLINE_VIEWBOX_WIDTH"
                  :y2="SPARKLINE_HEIGHT - 0.5"
                  stroke="var(--hud-hairline)"
                  stroke-width="0.75"
                />
                <rect
                  v-for="bar in card.bars"
                  :key="`spark-bar-${card.kpi.id}-${bar.index}`"
                  data-testid="kpi-sparkline-bar"
                  :x="bar.x"
                  :y="bar.y"
                  :width="bar.width"
                  :height="bar.height"
                  rx="1.1"
                  ry="1.1"
                  :fill="card.stroke"
                  :fill-opacity="bar.opacity"
                />
              </svg>
            </div>
          </article>
        </section>

        <!-- Centerpiece Semester Heatmap Card -->
        <HudSemesterHeatmap
          :cells="stats.heatmapCells"
          :summary="stats.heatmapSummary"
          :semester-label="stats.semesterLabel"
          :current-week="stats.currentWeek"
          :active-module-label="activeModuleLabel"
        />

        <!-- Middle Split: Daily Bars / 3-Mode Eval + Source Donut -->
        <HudSourceDonutAndBars
          :daily-bars="stats.dailyBars"
          :eval-comparison="stats.evalComparison"
          :source-share="stats.sourceShare"
          :chart-mode="chartMode"
          :selected-source-id="selectedSourceId"
          :eval-running="evalRunning"
          :eval-feedback="evalFeedback"
          @update:chart-mode="chartMode = $event"
          @select-source="selectedSourceId = $event"
          @trigger-eval="handleTriggerEval"
        />
      </template>
    </div>
  </div>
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

.hud-seg-btn[aria-selected="true"],
.hud-seg-btn[aria-pressed="true"] {
  background-color: rgba(255, 255, 255, 0.22);
  color: var(--hud-ink, #f5f5f7);
}

.hud-segmented[data-sliding-ready="true"] .hud-seg-btn[aria-selected="true"],
.hud-segmented[data-sliding-ready="true"] .hud-seg-btn[aria-pressed="true"] {
  background-color: transparent;
  box-shadow: none;
}

.hud-segmented > [data-hud-sliding-pill="true"] {
  background-color: rgba(255, 255, 255, 0.22);
}

:global([data-theme="light"]) .hud-segmented {
  background-color: rgba(0, 0, 0, 0.07);
}

:global([data-theme="light"]) .hud-seg-btn[aria-selected="true"],
:global([data-theme="light"]) .hud-seg-btn[aria-pressed="true"] {
  background-color: #ffffff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}

:global([data-theme="light"]) .hud-segmented[data-sliding-ready="true"] .hud-seg-btn[aria-selected="true"],
:global([data-theme="light"]) .hud-segmented[data-sliding-ready="true"] .hud-seg-btn[aria-pressed="true"] {
  background-color: transparent;
  box-shadow: none;
}

:global([data-theme="light"]) .hud-segmented > [data-hud-sliding-pill="true"] {
  background-color: #ffffff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
</style>
