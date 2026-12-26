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
  readonly evalComparison: HudEvalComparison | null;
  readonly sourceShare: readonly HudSourceShareItem[];
}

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

const activityFields = {
  ragQa: p.num("rag_qa", { int: true, min: 0 }),
  notices: p.num("notices", { int: true, min: 0 }),
  events: p.num("events", { int: true, min: 0 }),
};

const parseHour = p.object("HudHourActivity", {
  hour: p.num("hour", { int: true, min: 0, max: 23 }),
  ...activityFields,
});

const parseHeatmapCell = p.object("HudHeatmapCell", {
  week: p.num("week", { int: true, min: 1, max: 18 }),
  weekday: p.num("weekday", { int: true, min: 1, max: 7 }),
  date: p.reqStr("date"),
  count: p.num("count", { int: true, min: 0 }),
  level: p.custom((obj): ParseResult<HudHeatmapCell["level"]> =>
    isHudHeatmapLevel(obj["level"]) ? ok(obj["level"]) : fail("Invalid heatmap level"),
  ),
  ...activityFields,
  hours: p.list("hours", parseHour),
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
  ...activityFields,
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
    evalComparison: p.optField("eval_comparison", parseEvalComparison),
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
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useAuthStore } from "../composables/useAuthStore";
import MagpieIcon from "../components/ui/MagpieIcon.vue";

import HudSemesterHeatmap from "../components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars from "../components/stats/HudSourceDonutAndBars.vue";
import { vSlidingPill } from "../composables/useSlidingIndicator";

const auth = useAuthStore();
const RANGE_OPTIONS: readonly { readonly value: HudStatsRange; readonly label: string }[] = [
  { value: "today", label: "今日" },
  { value: "7d", label: "近 7 天" },
  { value: "semester", label: "本学期" },
] as const;

const ACCENT_STROKE: Readonly<Record<HudKpiAccent, string>> = {
  ok: "#3ddc84",
  warning: "#ffd23f",
  critical: "#ff453a",
  turn: "#82aaff",
  peach: "#e29858",
};

const selectedRange = ref<HudStatsRange>("semester");
const chartMode = ref<HudChartMode>("daily_bars");
const selectedSourceId = ref<string | null>(null);

const stats = ref<HudStatisticsData | null>(null);
const loading = ref(false);
const errorMessage = ref<string | null>(null);

const evalRunning = ref(false);
const evalFeedback = ref<HudEvalFeedback | null>(null);

let activeController: AbortController | null = null;
let evalController: AbortController | null = null;

const kpiCards = computed(() =>
  (stats.value?.kpis ?? []).map((kpi) => ({
    kpi,
    stroke: ACCENT_STROKE[kpi.accent],
    max: Math.max(0, ...kpi.sparkline),
  })),
);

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
      return;
    }
    if (stats.value) selectedRange.value = stats.value.range;
    errorMessage.value = result.reason;
  } catch (err: unknown) {
    if (controller.signal.aborted) {
      return;
    }
    if (stats.value) selectedRange.value = stats.value.range;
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
  chartMode.value = "daily_bars";
  await loadStatistics(range);
}

async function handleTriggerEval(): Promise<void> {
  if (evalRunning.value || !stats.value?.evalComparison) {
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
    let maxCases = 0;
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
      message: `已完成 ${maxCases} 题 × ${updatedModes.length} 模式实测刷新`,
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

watch(auth.authVersion, () => {
  evalController?.abort();
  evalRunning.value = false;
  evalFeedback.value = null;
  selectedSourceId.value = null;
  stats.value = null;
  chartMode.value = "daily_bars";
  void loadStatistics(selectedRange.value);
});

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
      <header class="flex flex-wrap items-center justify-between gap-2.5 py-2">
        <h1 class="text-[17px] font-semibold text-foreground">问答与校园动态</h1>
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
        <section
          aria-label="核心指标"
          class="grid grid-cols-2 gap-x-5 gap-y-3 rounded-[18px] bg-surface p-4 md:grid-cols-5"
        >
          <article
            v-for="card in kpiCards"
            :key="card.kpi.id"
            data-testid="kpi-card"
            :data-kpi-id="card.kpi.id"
            :title="card.kpi.subtext"
          >
            <h2 class="text-xs text-muted">{{ card.kpi.label }}</h2>
            <div class="mt-1 flex flex-wrap items-end gap-x-3">
              <p data-testid="kpi-value" class="text-xl font-semibold text-foreground hud-tabular">
                {{ card.kpi.value }}
              </p>
              <svg
                v-if="card.max > 0"
                data-testid="kpi-sparkline"
                :viewBox="`0 0 ${card.kpi.sparkline.length * 4} 20`"
                class="mb-1 h-4 max-w-[45%]"
                aria-hidden="true"
              >
                <rect
                  v-for="(value, idx) in card.kpi.sparkline"
                  :key="idx"
                  data-testid="kpi-sparkline-bar"
                  :x="idx * 4"
                  :y="20 - (value / card.max) * 20"
                  width="3"
                  :height="(value / card.max) * 20"
                  rx="1"
                  :fill="card.stroke"
                />
              </svg>
            </div>
          </article>
        </section>
        <!-- Centerpiece Semester Heatmap Card -->
        <HudSemesterHeatmap
          v-if="stats.range === 'semester' && stats.heatmapSummary.activeDays > 0"
          :cells="stats.heatmapCells"
          :summary="stats.heatmapSummary"
          :semester-label="stats.semesterLabel"
          :current-week="stats.currentWeek"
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
