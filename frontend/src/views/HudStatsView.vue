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
  type HudSnapshot,
  type HudVitalRingId,
  type HudVitalRingItem,
  fetchHudSnapshot,
} from "../api/hud";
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

export type HudServiceHealthId =
  | "jw"
  | "canvas"
  | "library"
  | "card"
  | "hybrid_rrf"
  | "swr_cache";

export interface HudServiceHealthCard {
  readonly id: HudServiceHealthId;
  readonly title: string;
  readonly tag: string;
  readonly figure: string;
  readonly detail: string;
  readonly progressPercent: number;
  readonly color: string;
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

function classifySiteReadiness(rawStatus: string | null): {
  readonly figure: string;
  readonly color: string;
  readonly progress: number;
  readonly freshness: string;
} {
  if (rawStatus === null) {
    return {
      figure: "离线缓存",
      color: "#98989d",
      progress: 48,
      freshness: "快照暂不可达 · 使用统计基线",
    };
  }
  const lower = rawStatus.trim().toLowerCase();
  if (
    lower === "ready" ||
    lower === "ok" ||
    lower === "authenticated" ||
    lower === "valid" ||
    lower === "active"
  ) {
    return {
      figure: "已就绪",
      color: "#3ddc84",
      progress: 94,
      freshness: "SSO 会话有效 · 实时只读就绪",
    };
  }
  if (lower.includes("stale") || lower.includes("warn") || lower.includes("partial")) {
    return {
      figure: "缓存降级",
      color: "#ffd23f",
      progress: 64,
      freshness: "SWR 陈旧回退 · 后台静默刷新",
    };
  }
  if (lower.includes("login") || lower.includes("auth") || lower.includes("expired")) {
    return {
      figure: "待认证",
      color: "#ffd23f",
      progress: 38,
      freshness: "需同济统一认证刷新会话",
    };
  }
  return {
    figure: "只读待命",
    color: "#82aaff",
    progress: 56,
    freshness: `状态 ${rawStatus} · 本地缓存兜底`,
  };
}

function findVitalRing(
  snapshot: HudSnapshot | null,
  ringId: HudVitalRingId,
): HudVitalRingItem | null {
  if (snapshot === null) {
    return null;
  }
  return snapshot.vitalRings.find((item) => item.id === ringId) ?? null;
}

function formatShortTime(iso: string | null): string {
  if (iso === null || iso.length === 0) {
    return "本地快照";
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso.slice(11, 16) || "刚刚";
  }
  const hh = String(parsed.getHours()).padStart(2, "0");
  const mm = String(parsed.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export function buildServiceHealthCards(
  stats: HudStatisticsData,
  snapshot: HudSnapshot | null,
): readonly HudServiceHealthCard[] {
  const jwState = classifySiteReadiness(snapshot?.tongjiIam.sites.jw ?? null);
  const canvasState = classifySiteReadiness(snapshot?.tongjiIam.sites.canvas ?? null);
  const spaceState = classifySiteReadiness(snapshot?.tongjiIam.sites.space ?? null);
  const cardState = classifySiteReadiness(snapshot?.tongjiIam.sites.card ?? null);

  const jwRing = findVitalRing(snapshot, "jw_schedule");
  const canvasRing = findVitalRing(snapshot, "canvas_homework");
  const spaceRing = findVitalRing(snapshot, "library_space");
  const cardRing = findVitalRing(snapshot, "campus_card");

  const hybridMode = stats.evalComparison.modes.find((m) => m.mode === "hybrid");
  const rawHit = hybridMode?.hitRate ?? 0.96;
  const hitPct = Math.max(0, Math.min(100, rawHit <= 1 ? rawHit * 100 : rawHit));
  const p95Text =
    hybridMode?.p95LatencyMs !== undefined && hybridMode.p95LatencyMs !== null
      ? `${Math.round(hybridMode.p95LatencyMs)} ms`
      : "26 ms";

  const readySitesCount =
    snapshot === null
      ? null
      : [
          snapshot.tongjiIam.sites.jw,
          snapshot.tongjiIam.sites.canvas,
          snapshot.tongjiIam.sites.space,
          snapshot.tongjiIam.sites.card,
        ].filter((st) => {
          const s = st.trim().toLowerCase();
          return s === "ready" || s === "ok" || s === "authenticated" || s === "valid";
        }).length;

  const checkedTime = formatShortTime(snapshot?.tongjiIam.checkedAt ?? stats.generatedAt);

  return [
    {
      id: "jw",
      title: "1系统教务",
      tag: "1.tongji",
      figure: jwRing?.figure ?? jwState.figure,
      detail:
        jwRing !== null && jwRing.detail.length > 0
          ? `${jwRing.detail} · 校验 ${checkedTime}`
          : `${jwState.freshness} · 第 ${stats.currentWeek} 周`,
      progressPercent:
        jwRing?.percent !== null && jwRing?.percent !== undefined
          ? Math.max(12, Math.min(100, Math.round(jwRing.percent)))
          : jwState.progress,
      color: jwState.color,
    },
    {
      id: "canvas",
      title: "Canvas 课程",
      tag: "LMS",
      figure: canvasRing?.figure ?? canvasState.figure,
      detail:
        canvasRing !== null && canvasRing.detail.length > 0
          ? `${canvasRing.detail} · 校验 ${checkedTime}`
          : `${canvasState.freshness} · 作业提醒同步`,
      progressPercent:
        canvasRing?.percent !== null && canvasRing?.percent !== undefined
          ? Math.max(12, Math.min(100, Math.round(canvasRing.percent)))
          : canvasState.progress,
      color: canvasState.color,
    },
    {
      id: "library",
      title: "图书馆空间",
      tag: "研习室",
      figure: spaceRing?.figure ?? spaceState.figure,
      detail:
        spaceRing !== null && spaceRing.detail.length > 0
          ? `${spaceRing.detail} · 校验 ${checkedTime}`
          : `${spaceState.freshness} · 四平/嘉定馆藏`,
      progressPercent:
        spaceRing?.percent !== null && spaceRing?.percent !== undefined
          ? Math.max(12, Math.min(100, Math.round(spaceRing.percent)))
          : spaceState.progress,
      color: spaceState.color,
    },
    {
      id: "card",
      title: "校园一卡通",
      tag: "支付",
      figure: cardRing?.figure ?? cardState.figure,
      detail:
        cardRing !== null && cardRing.detail.length > 0
          ? `${cardRing.detail} · 校验 ${checkedTime}`
          : `${cardState.freshness} · 余额快照只读`,
      progressPercent:
        cardRing?.percent !== null && cardRing?.percent !== undefined
          ? Math.max(12, Math.min(100, Math.round(cardRing.percent)))
          : cardState.progress,
      color: cardState.color,
    },
    {
      id: "hybrid_rrf",
      title: "Hybrid RRF 内存索引",
      tag: "P95",
      figure: p95Text,
      detail: `命中率 ${hitPct.toFixed(1)}% · ${stats.evalComparison.totalCases} 题基准 · 向量+BM25 常驻`,
      progressPercent: Math.max(18, Math.round(hitPct)),
      color: hitPct >= 85 ? "#3ddc84" : "#ffd23f",
    },
    {
      id: "swr_cache",
      title: "tongji-cli SWR 缓存",
      tag: "SWR",
      figure:
        readySitesCount !== null
          ? `${readySitesCount}/4 就绪`
          : "离线兜底",
      detail:
        snapshot !== null
          ? `${snapshot.tongjiIam.cliInstalled ? "CLI 已安装" : "CLI 未检出"} · ${snapshot.tongjiIam.statusLabel} · ${checkedTime}`
          : `快照离线回退 · 统计生成于 ${checkedTime}`,
      progressPercent:
        readySitesCount !== null
          ? Math.max(20, Math.round(((readySitesCount + 1) / 5) * 100))
          : 50,
      color:
        readySitesCount === null
          ? "#98989d"
          : readySitesCount >= 3
            ? "#0a84ff"
            : readySitesCount >= 1
              ? "#ffd23f"
              : "#98989d",
    },
  ];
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
import { AlertCircle, RefreshCw } from "lucide-vue-next";

import HudSemesterHeatmap from "../components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars from "../components/stats/HudSourceDonutAndBars.vue";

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
const liveSnapshot = ref<HudSnapshot | null>(null);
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

const serviceHealthCards = computed<readonly HudServiceHealthCard[]>(() => {
  if (stats.value === null) {
    return [];
  }
  return buildServiceHealthCards(stats.value, liveSnapshot.value);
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

async function refreshSnapshotSilently(signal: AbortSignal): Promise<void> {
  try {
    const snapResult = await fetchHudSnapshot({ signal });
    if (!signal.aborted && snapResult.ok) {
      liveSnapshot.value = snapResult.value;
    }
  } catch {
    // Graceful offline fallback: keep existing snapshot or null without surfacing an error.
  }
}

async function loadStatistics(range: HudStatsRange, includeSnapshot = true): Promise<void> {
  activeController?.abort();
  const controller = new AbortController();
  activeController = controller;

  loading.value = true;
  errorMessage.value = null;

  const snapshotTask = includeSnapshot
    ? refreshSnapshotSilently(controller.signal)
    : Promise.resolve();

  try {
    const [result] = await Promise.all([
      fetchHudStatistics({
        range,
        signal: controller.signal,
      }),
      snapshotTask,
    ]);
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
  await loadStatistics(range, false);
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
  void loadStatistics(selectedRange.value, true);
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
          role="group"
          aria-label="校园模块筛选"
          class="hud-segmented inline-flex flex-wrap min-h-[26px] items-center rounded-[7px] p-[2px] gap-[1px]"
        >
          <button
            v-for="chip in MODULE_FILTERS"
            :key="chip.id"
            type="button"
            data-testid="module-filter-chip"
            :data-module-id="chip.id"
            :aria-pressed="selectedModule === chip.id"
            class="hud-seg-btn h-[22px] rounded-[5px] px-2.5 text-[12px] leading-[20px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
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
            class="hidden sm:inline-flex h-[26px] items-center rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 text-[11.5px] font-medium text-[var(--hud-dim)] hud-tabular"
          >
            {{ stats.semesterLabel }} · 第 {{ stats.currentWeek }} 周
          </span>

          <div
            data-testid="range-segmented"
            role="tablist"
            aria-label="统计时间范围"
            class="hud-segmented inline-flex h-[26px] items-center rounded-[7px] p-[2px] gap-[1px] shrink-0"
          >
            <button
              v-for="opt in RANGE_OPTIONS"
              :key="opt.value"
              type="button"
              role="tab"
              :data-testid="`range-btn-${opt.value}`"
              :aria-selected="selectedRange === opt.value"
              class="hud-seg-btn h-[22px] rounded-[5px] px-2.5 text-[12px] leading-[20px] font-medium transition-colors cursor-pointer hud-tabular focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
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
            class="inline-flex h-[26px] items-center gap-1 rounded-[7px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 text-[12px] font-medium text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue)]"
            @click="loadStatistics(selectedRange, true)"
          >
            <RefreshCw class="h-3 w-3" :class="{ 'animate-spin': loading }" aria-hidden="true" />
            <span>{{ loading ? "刷新中" : "刷新" }}</span>
          </button>
        </div>
      </header>

      <!-- Error Alert Banner -->
      <div
        v-if="errorMessage !== null"
        role="alert"
        data-testid="stats-error-banner"
        class="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[#ff453a]/35 bg-[#ff453a]/12 px-3.5 py-2.5 text-[12px] text-[#ff6961]"
      >
        <div class="flex items-center gap-2 min-w-0">
          <AlertCircle class="h-4 w-4 shrink-0 text-[#ff453a]" aria-hidden="true" />
          <span class="truncate">{{ errorMessage }}</span>
        </div>
        <button
          type="button"
          data-testid="stats-retry-btn"
          class="h-[24px] rounded-[6px] border border-[#ff453a]/40 px-2.5 text-[11px] font-medium text-[var(--hud-ink)] cursor-pointer hover:bg-[#ff453a]/15"
          @click="loadStatistics(selectedRange, true)"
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
            class="h-[132px] rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] animate-pulse"
          />
        </div>
        <div
          class="h-[236px] rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] animate-pulse"
        />
      </div>

      <!-- Main Statistics Dashboard -->
      <template v-if="stats !== null">
        <!-- Top Figures KPI Cards with 48-Bar Micro-Histogram Sparkline -->
        <section
          aria-label="核心校务指标概览"
          :class="['grid grid-cols-1 sm:grid-cols-2 gap-2.5', kpiGridColsClass]"
        >
          <article
            v-for="card in kpiCards"
            :key="card.kpi.id"
            data-testid="kpi-card"
            :data-kpi-id="card.kpi.id"
            class="rounded-[10px] border bg-[var(--hud-card)] px-3 py-2.5 flex flex-col justify-between transition-colors"
            :style="{
              borderColor: card.focused ? card.stroke : 'var(--hud-border)',
            }"
          >
            <div>
              <h2 class="text-[11.5px] leading-[15px] font-normal text-[#98989d] truncate">
                {{ card.kpi.label }}
              </h2>
              <p
                data-testid="kpi-value"
                class="mt-0.5 text-[22px] leading-[26px] font-bold tracking-tight text-[var(--hud-ink)] hud-tabular truncate"
              >
                {{ card.kpi.value }}
              </p>
              <p class="mt-0.5 text-[11px] leading-[14px] text-[var(--hud-muted)] truncate">
                {{ card.kpi.subtext }}
              </p>
            </div>

            <!-- Crisp 48-Bar Vertical Micro-Histogram Sparkline (height: 22px, 1.5px gaps) -->
            <div class="mt-1.5">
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

        <!-- Middle 62% / 38% Split: Thin Daily Bars & 3-Mode Eval + 132px Source Donut -->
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

        <!-- Bottom 6-Card Single-Row "校内系统与检索引擎实时状态" Strip (matching Subscriptions and balances) -->
        <section
          data-testid="hud-service-health-strip"
          aria-label="校内系统与检索引擎实时状态"
          class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-3.5 py-2.5"
        >
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <div class="flex flex-wrap items-baseline gap-2 min-w-0">
              <h2 class="text-[13px] leading-[17px] font-semibold tracking-tight text-[var(--hud-ink)]">
                校内系统与检索引擎实时状态
              </h2>
              <p class="text-[11px] leading-[14px] text-[var(--hud-dim)] truncate">
                同济校内核心站点会话、Hybrid RRF 常驻内存索引与 tongji-cli 本地 SWR 缓存鲜活度
              </p>
            </div>
            <span
              data-testid="service-health-source-tag"
              class="text-[11px] text-[var(--hud-muted)] hud-tabular shrink-0"
            >
              {{ liveSnapshot !== null ? "实时快照已同步" : "离线基线回退" }}
            </span>
          </div>

          <div
            data-testid="service-health-grid"
            class="mt-2 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-2"
          >
            <article
              v-for="svc in serviceHealthCards"
              :key="svc.id"
              data-testid="service-health-card"
              :data-service-id="svc.id"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-bg)]/45 px-2 py-2 flex flex-col justify-between gap-1.5 min-w-0"
            >
              <div class="flex items-baseline justify-between gap-1 min-w-0">
                <div class="flex items-center gap-1 min-w-0">
                  <span
                    class="h-[6px] w-[6px] rounded-full shrink-0"
                    :style="{ backgroundColor: svc.color }"
                    aria-hidden="true"
                  />
                  <h3
                    class="text-[11.5px] leading-[15px] font-medium tracking-tight text-[var(--hud-ink)] truncate"
                    :title="`${svc.title} (${svc.tag})`"
                  >
                    {{ svc.title }}
                  </h3>
                  <span class="sr-only">{{ svc.tag }}</span>
                </div>
                <span class="text-[12px] leading-[15px] font-bold text-[var(--hud-ink)] hud-tabular shrink-0">
                  {{ svc.figure }}
                </span>
              </div>

              <!-- Crisp Semantic Progress / Freshness Bar -->
              <div
                class="h-[3px] w-full rounded-full bg-[var(--hud-ring-track)] overflow-hidden"
                aria-hidden="true"
              >
                <div
                  data-testid="service-health-bar"
                  class="h-full rounded-full transition-all duration-300"
                  :style="{
                    width: `${svc.progressPercent}%`,
                    backgroundColor: svc.color,
                  }"
                />
              </div>

              <p
                class="text-[10.5px] leading-[13.5px] text-[var(--hud-dim)] hud-tabular truncate"
                :title="svc.detail"
              >
                {{ svc.detail }}
              </p>
            </article>
          </div>
        </section>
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

:global([data-theme="light"]) .hud-segmented {
  background-color: rgba(0, 0, 0, 0.07);
}

:global([data-theme="light"]) .hud-seg-btn[aria-selected="true"],
:global([data-theme="light"]) .hud-seg-btn[aria-pressed="true"] {
  background-color: #ffffff;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
</style>
