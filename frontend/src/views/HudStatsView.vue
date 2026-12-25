<script lang="ts">
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  readHttpErrorMessage,
  readOptionalNumber,
  readRequiredString,
} from "../api/guards";
import {
  type HudHeatmapCell,
  type HudHeatmapSummary,
  isHudHeatmapLevel,
} from "../components/stats/HudSemesterHeatmap.vue";
import {
  type HudChartMode,
  type HudDailyBar,
  type HudEvalComparison,
  type HudEvalModeMetric,
  type HudSourceShareItem,
  isHudEvalModeName,
  isHudEvalSource,
} from "../components/stats/HudSourceDonutAndBars.vue";

export type {
  HudChartMode,
  HudDailyBar,
  HudEvalComparison,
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

function readStringField(obj: Record<string, unknown>, key: string): ParseResult<string> {
  const raw = obj[key];
  if (typeof raw === "string") {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a string` };
}

function readNonNegativeNumber(obj: Record<string, unknown>, key: string): ParseResult<number> {
  const raw = obj[key];
  if (typeof raw === "number" && Number.isFinite(raw) && raw >= 0) {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a non-negative finite number` };
}

function readNonNegativeInt(obj: Record<string, unknown>, key: string): ParseResult<number> {
  const raw = obj[key];
  if (typeof raw === "number" && Number.isInteger(raw) && raw >= 0) {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a non-negative integer` };
}

function readFiniteNumberArray(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<readonly number[]> {
  const raw = obj[key];
  if (!Array.isArray(raw)) {
    return { ok: false, reason: `Field "${key}" must be an array of numbers` };
  }
  const values: number[] = [];
  for (const item of raw) {
    if (typeof item !== "number" || !Number.isFinite(item)) {
      return { ok: false, reason: `Field "${key}" contains a non-finite number` };
    }
    values.push(item);
  }
  return { ok: true, value: values };
}

function parseKpiItem(raw: unknown, index: number): ParseResult<HudKpiItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `kpis[${index}] must be an object` };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const value = readRequiredString(raw, "value");
  if (!value.ok) return value;
  const subtext = readStringField(raw, "subtext");
  if (!subtext.ok) return subtext;
  const accent = raw["accent"];
  if (!isHudKpiAccent(accent)) {
    return { ok: false, reason: `kpis[${index}].accent is invalid` };
  }
  const sparkline = readFiniteNumberArray(raw, "sparkline");
  if (!sparkline.ok) return sparkline;

  return {
    ok: true,
    value: {
      id: id.value,
      label: label.value,
      value: value.value,
      subtext: subtext.value,
      accent,
      sparkline: sparkline.value,
    },
  };
}

function parseHeatmapCell(raw: unknown, index: number): ParseResult<HudHeatmapCell> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `heatmap_cells[${index}] must be an object` };
  }
  const week = readNonNegativeInt(raw, "week");
  if (!week.ok || week.value < 1 || week.value > 18) {
    return { ok: false, reason: `heatmap_cells[${index}].week must be an integer between 1 and 18` };
  }
  const weekday = readNonNegativeInt(raw, "weekday");
  if (!weekday.ok || weekday.value < 1 || weekday.value > 7) {
    return {
      ok: false,
      reason: `heatmap_cells[${index}].weekday must be an integer between 1 and 7`,
    };
  }
  const date = readRequiredString(raw, "date");
  if (!date.ok) return date;
  const count = readNonNegativeInt(raw, "count");
  if (!count.ok) return count;
  const level = raw["level"];
  if (!isHudHeatmapLevel(level)) {
    return { ok: false, reason: `heatmap_cells[${index}].level must be 0..4` };
  }
  const courses = readNonNegativeInt(raw, "courses");
  if (!courses.ok) return courses;
  const deadlines = readNonNegativeInt(raw, "deadlines");
  if (!deadlines.ok) return deadlines;
  const events = readNonNegativeInt(raw, "events");
  if (!events.ok) return events;
  const summary = readStringField(raw, "summary");
  if (!summary.ok) return summary;

  return {
    ok: true,
    value: {
      week: week.value,
      weekday: weekday.value,
      date: date.value,
      count: count.value,
      level,
      courses: courses.value,
      deadlines: deadlines.value,
      events: events.value,
      summary: summary.value,
    },
  };
}

function parseHeatmapSummary(raw: unknown): ParseResult<HudHeatmapSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "heatmap_summary must be an object" };
  }
  const activeDays = readNonNegativeInt(raw, "active_days");
  if (!activeDays.ok) return activeDays;
  const totalDays = readNonNegativeInt(raw, "total_days");
  if (!totalDays.ok) return totalDays;
  const dailyAvg = readNonNegativeNumber(raw, "daily_avg");
  if (!dailyAvg.ok) return dailyAvg;
  const peakLabel = readRequiredString(raw, "peak_label");
  if (!peakLabel.ok) return peakLabel;
  const streakDays = readNonNegativeInt(raw, "streak_days");
  if (!streakDays.ok) return streakDays;

  return {
    ok: true,
    value: {
      activeDays: activeDays.value,
      totalDays: totalDays.value,
      dailyAvg: dailyAvg.value,
      peakLabel: peakLabel.value,
      streakDays: streakDays.value,
    },
  };
}

function parseDailyBar(raw: unknown, index: number): ParseResult<HudDailyBar> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `daily_bars[${index}] must be an object` };
  }
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const schedule = readNonNegativeNumber(raw, "schedule");
  if (!schedule.ok) return schedule;
  const homework = readNonNegativeNumber(raw, "homework");
  if (!homework.ok) return homework;
  const ragQa = readNonNegativeNumber(raw, "rag_qa");
  if (!ragQa.ok) return ragQa;
  const campusLife = readNonNegativeNumber(raw, "campus_life");
  if (!campusLife.ok) return campusLife;

  return {
    ok: true,
    value: {
      label: label.value,
      schedule: schedule.value,
      homework: homework.value,
      ragQa: ragQa.value,
      campusLife: campusLife.value,
    },
  };
}

function parseEvalModeMetric(raw: unknown, index: number): ParseResult<HudEvalModeMetric> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `eval_comparison.modes[${index}] must be an object` };
  }
  const mode = raw["mode"];
  if (!isHudEvalModeName(mode)) {
    return { ok: false, reason: `eval_comparison.modes[${index}].mode is invalid` };
  }
  const hitRate = readNonNegativeNumber(raw, "hit_rate");
  if (!hitRate.ok || hitRate.value > 100) {
    return { ok: false, reason: `eval_comparison.modes[${index}].hit_rate must be in [0, 100]` };
  }
  const citationAccuracy = readNonNegativeNumber(raw, "citation_accuracy");
  if (!citationAccuracy.ok || citationAccuracy.value > 100) {
    return {
      ok: false,
      reason: `eval_comparison.modes[${index}].citation_accuracy must be in [0, 100]`,
    };
  }
  const refusalAccuracy = readNonNegativeNumber(raw, "refusal_accuracy");
  if (!refusalAccuracy.ok || refusalAccuracy.value > 100) {
    return {
      ok: false,
      reason: `eval_comparison.modes[${index}].refusal_accuracy must be in [0, 100]`,
    };
  }
  const p95Latency = readOptionalNumber(raw, "p95_latency_ms");
  if (!p95Latency.ok || (p95Latency.value !== null && p95Latency.value < 0)) {
    return {
      ok: false,
      reason: `eval_comparison.modes[${index}].p95_latency_ms must be non-negative or null`,
    };
  }

  return {
    ok: true,
    value: {
      mode,
      hitRate: hitRate.value,
      citationAccuracy: citationAccuracy.value,
      refusalAccuracy: refusalAccuracy.value,
      p95LatencyMs: p95Latency.value,
    },
  };
}

function parseEvalComparison(raw: unknown): ParseResult<HudEvalComparison> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "eval_comparison must be an object" };
  }
  const datasetVersion = readRequiredString(raw, "dataset_version");
  if (!datasetVersion.ok) return datasetVersion;
  const totalCases = readNonNegativeInt(raw, "total_cases");
  if (!totalCases.ok) return totalCases;
  const source = raw["source"];
  if (!isHudEvalSource(source)) {
    return { ok: false, reason: "eval_comparison.source is invalid" };
  }
  const rawModes = raw["modes"];
  if (!Array.isArray(rawModes)) {
    return { ok: false, reason: "eval_comparison.modes must be an array" };
  }
  const modes: HudEvalModeMetric[] = [];
  for (let i = 0; i < rawModes.length; i += 1) {
    const parsed = parseEvalModeMetric(rawModes[i], i);
    if (!parsed.ok) return parsed;
    modes.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      datasetVersion: datasetVersion.value,
      totalCases: totalCases.value,
      source,
      modes,
    },
  };
}

function parseSourceShareItem(raw: unknown, index: number): ParseResult<HudSourceShareItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `source_share[${index}] must be an object` };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const count = readNonNegativeNumber(raw, "count");
  if (!count.ok) return count;
  const sharePercent = readNonNegativeNumber(raw, "share_percent");
  if (!sharePercent.ok || sharePercent.value > 100.5) {
    return { ok: false, reason: `source_share[${index}].share_percent must be in [0, 100.5]` };
  }
  const color = readRequiredString(raw, "color");
  if (!color.ok) return color;
  const detail = readStringField(raw, "detail");
  if (!detail.ok) return detail;

  return {
    ok: true,
    value: {
      id: id.value,
      label: label.value,
      count: count.value,
      sharePercent: sharePercent.value,
      color: color.value,
      detail: detail.value,
    },
  };
}

export function parseHudStatistics(raw: unknown): ParseResult<HudStatisticsData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "HUD statistics payload must be an object" };
  }
  const range = raw["range"];
  if (!isHudStatsRange(range)) {
    return { ok: false, reason: "Invalid statistics range" };
  }
  const generatedAt = readRequiredString(raw, "generated_at");
  if (!generatedAt.ok) return generatedAt;
  const semesterLabel = readRequiredString(raw, "semester_label");
  if (!semesterLabel.ok) return semesterLabel;
  const currentWeek = readNonNegativeInt(raw, "current_week");
  if (!currentWeek.ok) return currentWeek;

  const rawKpis = raw["kpis"];
  if (!Array.isArray(rawKpis) || rawKpis.length === 0) {
    return { ok: false, reason: "kpis must be a non-empty array" };
  }
  const kpis: HudKpiItem[] = [];
  for (let i = 0; i < rawKpis.length; i += 1) {
    const parsed = parseKpiItem(rawKpis[i], i);
    if (!parsed.ok) return parsed;
    kpis.push(parsed.value);
  }

  const rawCells = raw["heatmap_cells"];
  if (!Array.isArray(rawCells)) {
    return { ok: false, reason: "heatmap_cells must be an array" };
  }
  const heatmapCells: HudHeatmapCell[] = [];
  for (let i = 0; i < rawCells.length; i += 1) {
    const parsed = parseHeatmapCell(rawCells[i], i);
    if (!parsed.ok) return parsed;
    heatmapCells.push(parsed.value);
  }

  const heatmapSummary = parseHeatmapSummary(raw["heatmap_summary"]);
  if (!heatmapSummary.ok) return heatmapSummary;

  const rawBars = raw["daily_bars"];
  if (!Array.isArray(rawBars)) {
    return { ok: false, reason: "daily_bars must be an array" };
  }
  const dailyBars: HudDailyBar[] = [];
  for (let i = 0; i < rawBars.length; i += 1) {
    const parsed = parseDailyBar(rawBars[i], i);
    if (!parsed.ok) return parsed;
    dailyBars.push(parsed.value);
  }

  const evalComparison = parseEvalComparison(raw["eval_comparison"]);
  if (!evalComparison.ok) return evalComparison;

  const rawSources = raw["source_share"];
  if (!Array.isArray(rawSources)) {
    return { ok: false, reason: "source_share must be an array" };
  }
  const sourceShare: HudSourceShareItem[] = [];
  for (let i = 0; i < rawSources.length; i += 1) {
    const parsed = parseSourceShareItem(rawSources[i], i);
    if (!parsed.ok) return parsed;
    sourceShare.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      range,
      generatedAt: generatedAt.value,
      semesterLabel: semesterLabel.value,
      currentWeek: currentWeek.value,
      kpis,
      heatmapCells,
      heatmapSummary: heatmapSummary.value,
      dailyBars,
      evalComparison: evalComparison.value,
      sourceShare,
    },
  };
}

export async function fetchHudStatistics(
  options: FetchOptions & {
    readonly range?: HudStatsRange | undefined;
  } = {},
): Promise<ParseResult<HudStatisticsData>> {
  const fetcher = options.fetcher ?? fetch;
  const range: HudStatsRange = options.range ?? "semester";
  const response = await fetcher(
    `/api/v1/hud/statistics?range=${encodeURIComponent(range)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    return { ok: false, reason: "统计接口返回了非 JSON 响应" };
  }
  return parseHudStatistics(payload);
}
</script>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { Activity, AlertCircle, CalendarDays, RefreshCw } from "lucide-vue-next";

import HudSemesterHeatmap from "../components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars from "../components/stats/HudSourceDonutAndBars.vue";

interface ModuleFilterOption {
  readonly id: HudModuleFilterId;
  readonly label: string;
  readonly kpiHints: readonly string[];
  readonly sourceHints: readonly string[];
}

const DEFAULT_MODULE_FILTER: ModuleFilterOption = {
  id: "all",
  label: "全部模块",
  kpiHints: [],
  sourceHints: [],
};

const MODULE_FILTERS: readonly ModuleFilterOption[] = [
  DEFAULT_MODULE_FILTER,
  {
    id: "academics",
    label: "1系统教务",
    kpiHints: ["teaching_week", "schedule", "jw"],
    sourceHints: ["academic", "academics", "jw", "schedule", "course"],
  },
  {
    id: "canvas",
    label: "Canvas 作业",
    kpiHints: ["canvas_tasks", "homework", "canvas"],
    sourceHints: ["canvas", "homework", "assignment"],
  },
  {
    id: "rag",
    label: "校内公告 RAG",
    kpiHints: ["rag_citation", "hybrid_eval", "rag", "eval"],
    sourceHints: ["rag", "notice", "announcement", "knowledge", "lecture"],
  },
  {
    id: "library",
    label: "图书馆与空间",
    kpiHints: ["campus_card_space", "library", "space"],
    sourceHints: ["library", "space", "campus_card"],
  },
  {
    id: "life",
    label: "班车与体育",
    kpiHints: ["campus_card_space", "life", "shuttle"],
    sourceHints: ["life", "campus_life", "shuttle", "sports", "service"],
  },
  {
    id: "yourtj",
    label: "YourTJ 社区",
    kpiHints: ["teaching_week", "rag_citation"],
    sourceHints: ["yourtj", "community", "event", "events"],
  },
] as const;

const RANGE_OPTIONS: readonly { readonly value: HudStatsRange; readonly label: string }[] = [
  { value: "today", label: "今天" },
  { value: "7d", label: "7 天" },
  { value: "semester", label: "本学期" },
  { value: "eval", label: "50题评测" },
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

let activeController: AbortController | null = null;

const activeModuleOption = computed<ModuleFilterOption>(
  () => MODULE_FILTERS.find((item) => item.id === selectedModule.value) ?? DEFAULT_MODULE_FILTER,
);

const activeModuleLabel = computed<string | null>(() =>
  selectedModule.value === "all" ? null : activeModuleOption.value.label,
);

const formattedGeneratedAt = computed<string>(() => {
  if (stats.value === null) {
    return "";
  }
  return formatTimestamp(stats.value.generatedAt);
});

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso.slice(0, 16).replace("T", " ");
  }
  const yyyy = date.getFullYear();
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const dd = String(date.getDate()).padStart(2, "0");
  const hh = String(date.getHours()).padStart(2, "0");
  const min = String(date.getMinutes()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd} ${hh}:${min}`;
}

interface SparklineGeometry {
  readonly polylinePoints: string;
  readonly areaPath: string;
  readonly endX: number;
  readonly endY: number;
}

function buildSparklineGeometry(values: readonly number[]): SparklineGeometry {
  const width = 120;
  const height = 32;
  const padX = 2;
  const padTop = 5;
  const padBottom = 5;
  const innerWidth = width - padX * 2;
  const innerHeight = height - padTop - padBottom;

  if (values.length === 0) {
    return {
      polylinePoints: `${padX},22 ${width - padX},22`,
      areaPath: `M ${padX},30 L ${padX},22 L ${width - padX},22 L ${width - padX},30 Z`,
      endX: width - padX,
      endY: 22,
    };
  }
  if (values.length === 1) {
    const midY = Math.round(height / 2);
    return {
      polylinePoints: `${padX},${midY} ${width - padX},${midY}`,
      areaPath: `M ${padX},30 L ${padX},${midY} L ${width - padX},${midY} L ${width - padX},30 Z`,
      endX: width - padX,
      endY: midY,
    };
  }

  let minVal = values[0] ?? 0;
  let maxVal = values[0] ?? 0;
  for (const val of values) {
    if (val < minVal) minVal = val;
    if (val > maxVal) maxVal = val;
  }
  const span = maxVal - minVal;

  const coords: { readonly x: number; readonly y: number }[] = values.map((val, idx) => {
    const x = padX + (idx / (values.length - 1)) * innerWidth;
    const y =
      span === 0
        ? height / 2
        : height - padBottom - ((val - minVal) / span) * innerHeight;
    return { x: Number(x.toFixed(2)), y: Number(y.toFixed(2)) };
  });

  const polylinePoints = coords.map((pt) => `${pt.x},${pt.y}`).join(" ");
  const first = coords[0];
  const last = coords[coords.length - 1];
  const lineSegments = coords.map((pt) => `L ${pt.x},${pt.y}`).join(" ");
  const areaPath =
    first !== undefined && last !== undefined
      ? `M ${first.x},30 ${lineSegments} L ${last.x},30 Z`
      : "";

  return {
    polylinePoints,
    areaPath,
    endX: last?.x ?? width - padX,
    endY: last?.y ?? height / 2,
  };
}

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
  readonly geometry: SparklineGeometry;
}

const kpiCards = computed<readonly KpiCardRenderModel[]>(() => {
  if (stats.value === null) {
    return [];
  }
  return stats.value.kpis.map((kpi) => ({
    kpi,
    stroke: ACCENT_STROKE[kpi.accent],
    focused: isKpiFocused(kpi.id),
    geometry: buildSparklineGeometry(kpi.sparkline),
  }));
});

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
        : "统计数据加载失败，请确认本地后端服务正在运行";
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

onMounted(() => {
  void loadStatistics(selectedRange.value);
});

onUnmounted(() => {
  activeController?.abort();
  activeController = null;
});
</script>

<template>
  <div
    data-testid="hud-stats-view"
    class="rounded-2xl border p-4 sm:p-6 space-y-4 transition-colors"
    :style="{
      backgroundColor: 'var(--hud-bg, #282828)',
      borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
      color: 'var(--hud-ink, #f5f5f7)',
    }"
  >
    <!-- Window heading strip -->
    <header class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex flex-wrap items-center gap-2.5 min-w-0">
        <div
          class="flex h-8 w-8 items-center justify-center rounded-xl border shrink-0"
          :style="{
            backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
            borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
          }"
        >
          <Activity class="h-4 w-4 text-[#3ddc84]" aria-hidden="true" />
        </div>
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <h1 class="text-base sm:text-lg font-semibold tracking-tight">
              统计与学业节奏
            </h1>
            <span
              v-if="stats"
              data-testid="stats-semester-pill"
              class="inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[11px] font-medium tabular-nums"
              :style="{
                backgroundColor: 'rgba(61, 220, 132, 0.12)',
                borderColor: 'rgba(61, 220, 132, 0.3)',
                color: '#3ddc84',
              }"
            >
              <CalendarDays class="h-3 w-3" aria-hidden="true" />
              {{ stats.semesterLabel }} · 第 {{ stats.currentWeek }} 教学周
            </span>
          </div>
          <p class="text-xs mt-0.5 tabular-nums" :style="{ color: 'var(--hud-dim, #98989d)' }">
            同济校园 HUD 全景观测
            <span v-if="formattedGeneratedAt"> · 更新于 {{ formattedGeneratedAt }}</span>
          </p>
        </div>
      </div>

      <button
        type="button"
        data-testid="stats-refresh-btn"
        aria-label="刷新校园统计数据"
        :disabled="loading"
        class="inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
        :style="{
          backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
          borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
          color: 'var(--hud-ink, #f5f5f7)',
        }"
        @click="loadStatistics(selectedRange)"
      >
        <RefreshCw class="h-3.5 w-3.5" :class="{ 'animate-spin': loading }" aria-hidden="true" />
        <span>{{ loading ? "刷新中" : "刷新" }}</span>
      </button>
    </header>

    <!-- Filter chip strip + right time-range segmented control -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div
        role="group"
        aria-label="校园模块筛选"
        class="flex flex-wrap items-center gap-1.5"
      >
        <button
          v-for="chip in MODULE_FILTERS"
          :key="chip.id"
          type="button"
          data-testid="module-filter-chip"
          :data-module-id="chip.id"
          :aria-pressed="selectedModule === chip.id"
          class="rounded-full border px-3 py-1 text-xs font-medium transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
          :style="
            selectedModule === chip.id
              ? {
                  backgroundColor: 'rgba(10, 132, 255, 0.2)',
                  borderColor: 'rgba(10, 132, 255, 0.6)',
                  color: 'var(--hud-ink, #f5f5f7)',
                }
              : {
                  backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
                  borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
                  color: 'var(--hud-dim, #98989d)',
                }
          "
          @click="selectModuleFilter(chip.id)"
        >
          {{ chip.label }}
        </button>
      </div>

      <!-- Time-range segmented control -->
      <div
        data-testid="range-segmented"
        role="tablist"
        aria-label="统计时间范围"
        class="inline-flex items-center rounded-xl border p-0.5 text-xs shrink-0"
        :style="{
          backgroundColor: 'var(--hud-input, #1c1c1e)',
          borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
        }"
      >
        <button
          v-for="opt in RANGE_OPTIONS"
          :key="opt.value"
          type="button"
          role="tab"
          :data-testid="`range-btn-${opt.value}`"
          :aria-selected="selectedRange === opt.value"
          class="rounded-[10px] px-3 py-1.5 font-medium transition-all cursor-pointer tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff]/60"
          :style="
            selectedRange === opt.value
              ? {
                  backgroundColor: 'rgba(255, 255, 255, 0.14)',
                  color: 'var(--hud-ink, #f5f5f7)',
                }
              : { color: 'var(--hud-dim, #98989d)' }
          "
          @click="handleRangeChange(opt.value)"
        >
          {{ opt.label }}
        </button>
      </div>
    </div>

    <!-- Error alert banner -->
    <div
      v-if="errorMessage"
      role="alert"
      data-testid="stats-error-banner"
      class="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs"
      style="
        background-color: rgba(255, 69, 58, 0.12);
        border-color: rgba(255, 69, 58, 0.35);
        color: #ffb4ae;
      "
    >
      <div class="flex items-center gap-2 min-w-0">
        <AlertCircle class="h-4 w-4 shrink-0 text-[#ff453a]" aria-hidden="true" />
        <span class="truncate">{{ errorMessage }}</span>
      </div>
      <button
        type="button"
        data-testid="stats-retry-btn"
        class="rounded-lg border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
        style="border-color: rgba(255, 69, 58, 0.45); color: #f5f5f7"
        @click="loadStatistics(selectedRange)"
      >
        重试
      </button>
    </div>

    <!-- Initial loading skeleton -->
    <div
      v-if="loading && stats === null"
      data-testid="stats-loading-skeleton"
      class="space-y-4"
      aria-busy="true"
      aria-label="正在加载统计数据"
    >
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div
          v-for="idx in 5"
          :key="`kpi-skel-${idx}`"
          class="h-32 rounded-2xl border animate-pulse"
          :style="{
            backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
            borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
          }"
        />
      </div>
      <div
        class="h-64 rounded-2xl border animate-pulse"
        :style="{
          backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
          borderColor: 'var(--hud-border, rgba(255, 255, 255, 0.12))',
        }"
      />
    </div>

    <!-- Main dashboard content -->
    <template v-if="stats !== null">
      <!-- 5 Top KPI Sparkline Cards -->
      <section
        aria-label="核心校务指标概览"
        class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3"
      >
        <article
          v-for="card in kpiCards"
          :key="card.kpi.id"
          data-testid="kpi-card"
          :data-kpi-id="card.kpi.id"
          class="rounded-2xl border p-4 flex flex-col justify-between transition-all"
          :style="{
            backgroundColor: 'var(--hud-card, rgba(255, 255, 255, 0.05))',
            borderColor: card.focused
              ? card.stroke
              : 'var(--hud-border, rgba(255, 255, 255, 0.12))',
          }"
        >
          <div>
            <div class="flex items-center justify-between gap-2">
              <h2
                class="text-xs font-medium truncate"
                :style="{ color: 'var(--hud-dim, #98989d)' }"
              >
                {{ card.kpi.label }}
              </h2>
              <span
                class="h-2 w-2 rounded-full shrink-0"
                :style="{ backgroundColor: card.stroke }"
                aria-hidden="true"
              />
            </div>

            <p
              data-testid="kpi-value"
              class="mt-2 text-2xl font-semibold tracking-tight tabular-nums leading-none"
            >
              {{ card.kpi.value }}
            </p>
            <p
              class="mt-1.5 text-[11px] truncate"
              :style="{ color: 'var(--hud-muted, #6e6e73)' }"
            >
              {{ card.kpi.subtext }}
            </p>
          </div>

          <!-- Bottom SVG area + polyline sparkline -->
          <div class="mt-3 pt-1">
            <svg
              data-testid="kpi-sparkline"
              viewBox="0 0 120 32"
              preserveAspectRatio="none"
              class="w-full h-8 overflow-visible"
              aria-hidden="true"
            >
              <defs>
                <linearGradient :id="`kpi-grad-${card.kpi.id}`" x1="0" y1="0" x2="0" y2="1">
                  <stop
                    offset="0%"
                    :stop-color="card.stroke"
                    stop-opacity="0.28"
                  />
                  <stop
                    offset="100%"
                    :stop-color="card.stroke"
                    stop-opacity="0"
                  />
                </linearGradient>
              </defs>
              <path
                :d="card.geometry.areaPath"
                :fill="`url(#kpi-grad-${card.kpi.id})`"
              />
              <polyline
                :points="card.geometry.polylinePoints"
                fill="none"
                :stroke="card.stroke"
                stroke-width="1.75"
                stroke-linecap="round"
                stroke-linejoin="round"
              />
              <circle
                :cx="card.geometry.endX"
                :cy="card.geometry.endY"
                r="2.4"
                :fill="card.stroke"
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

      <!-- Bottom 2-Column Split: Stacked Bars / 50-Q Eval Comparison + Source Donut -->
      <HudSourceDonutAndBars
        :daily-bars="stats.dailyBars"
        :eval-comparison="stats.evalComparison"
        :source-share="stats.sourceShare"
        :chart-mode="chartMode"
        :selected-source-id="selectedSourceId"
        @update:chart-mode="chartMode = $event"
        @select-source="selectedSourceId = $event"
      />
    </template>
  </div>
</template>
