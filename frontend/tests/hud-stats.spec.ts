import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import HudSemesterHeatmap, {
  HUD_HEATMAP_COLORS,
  HUD_HEATMAP_LEVELS,
  type HudHeatmapCell,
  type HudHeatmapSummary,
} from "../src/components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars, {
  type HudDailyBar,
  type HudEvalComparison,
  type HudSourceShareItem,
} from "../src/components/stats/HudSourceDonutAndBars.vue";
import HudStatsView, {
  type HudStatsRange,
  fetchHudStatistics,
  parseHudStatistics,
} from "../src/views/HudStatsView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

interface RawKpiPayload {
  id: string;
  label: string;
  value: string;
  subtext: string;
  accent: string;
  sparkline: number[];
}

interface RawHeatmapCellPayload {
  week: number;
  weekday: number;
  date: string;
  count: number;
  level: number;
  courses: number;
  deadlines: number;
  events: number;
  summary: string;
}

interface RawEvalModePayload {
  mode: string;
  hit_rate: number;
  citation_accuracy: number;
  refusal_accuracy: number;
  p95_latency_ms: number | null;
}

interface RawSourceSharePayload {
  id: string;
  label: string;
  count: number;
  share_percent: number;
  color: string;
  detail: string;
}

interface RawStatisticsPayload {
  range: string;
  generated_at: string;
  semester_label: string;
  current_week: number;
  kpis: RawKpiPayload[];
  heatmap_cells: RawHeatmapCellPayload[];
  heatmap_summary: {
    active_days: number;
    total_days: number;
    daily_avg: number;
    peak_label: string;
    streak_days: number;
  };
  daily_bars: Array<{
    label: string;
    schedule: number;
    homework: number;
    rag_qa: number;
    campus_life: number;
  }>;
  eval_comparison: {
    dataset_version: string;
    total_cases: number;
    source: string;
    modes: RawEvalModePayload[];
  };
  source_share: RawSourceSharePayload[];
}

function buildRawHeatmapCells(): RawHeatmapCellPayload[] {
  const cells: RawHeatmapCellPayload[] = [];
  const start = new Date("2026-02-23T00:00:00Z");
  for (let week = 1; week <= 18; week += 1) {
    for (let weekday = 1; weekday <= 7; weekday += 1) {
      const dayIndex = (week - 1) * 7 + (weekday - 1);
      const current = new Date(start.getTime() + dayIndex * 86_400_000);
      const dateStr = current.toISOString().slice(0, 10);
      const level = HUD_HEATMAP_LEVELS[(week + weekday) % HUD_HEATMAP_LEVELS.length] ?? 0;
      const courses = weekday <= 5 ? (week + weekday) % 4 : 0;
      const deadlines = weekday === 3 || weekday === 5 ? 1 : 0;
      const events = level >= 3 ? 2 : level >= 1 ? 1 : 0;
      const count = courses + deadlines + events;
      cells.push({
        week,
        weekday,
        date: dateStr,
        count,
        level,
        courses,
        deadlines,
        events,
        summary: `第${week}周第${weekday}日：${courses} 节课程、${deadlines} 项作业截止、${events} 场校内活动`,
      });
    }
  }
  return cells;
}

function buildValidRawStatistics(range: HudStatsRange = "semester"): RawStatisticsPayload {
  return {
    range,
    generated_at: "2026-04-08T08:30:00Z",
    semester_label: "2025-2026学年第二学期",
    current_week: 7,
    kpis: [
      {
        id: "teaching_week",
        label: "当前教学周与课次",
        value: range === "eval" ? "50 题" : "第 7 周",
        subtext: range === "eval" ? "ADR-003 评测基线就绪" : "本周 14 节排课 · 四平/嘉定",
        accent: "turn",
        sparkline: [8, 10, 11, 14, 13, 15, 14, 16, 15, 14, 13, 14],
      },
      {
        id: "canvas_tasks",
        label: "Canvas 待交作业",
        value: "3 项",
        subtext: "7 日内截止 · 1 项 48h 内加急",
        accent: "peach",
        sparkline: [5, 4, 6, 3, 2, 4, 5, 3, 2, 3, 4, 3],
      },
      {
        id: "campus_card_space",
        label: "一卡通与图书馆空位",
        value: "¥148.5",
        subtext: "四平/嘉定自习空位充足",
        accent: "ok",
        sparkline: [190, 182, 175, 170, 166, 162, 158, 155, 152, 150, 149, 148.5],
      },
      {
        id: "rag_citation",
        label: "RAG 引用核验率",
        value: "98.6%",
        subtext: "BR-09 变更待核实拦截 1 项",
        accent: "warning",
        sparkline: [91, 93, 94, 95, 96, 97, 97.5, 98, 98.2, 98.4, 98.5, 98.6],
      },
      {
        id: "hybrid_eval",
        label: "Hybrid 50 题命中率",
        value: range === "eval" ? "100.0%" : "96.0%",
        subtext: "较 Keyword +15.5% · 拒答 100%",
        accent: "critical",
        sparkline: [78, 82, 85, 88, 90, 91, 93, 94, 95, 96, 98, 100],
      },
    ],
    heatmap_cells: buildRawHeatmapCells(),
    heatmap_summary: {
      active_days: 96,
      total_days: 126,
      daily_avg: 4.3,
      peak_label: "第 7 周 (32 项)",
      streak_days: 19,
    },
    daily_bars: [
      { label: "04-02", schedule: 4, homework: 1, rag_qa: 3, campus_life: 2 },
      { label: "04-03", schedule: 3, homework: 2, rag_qa: 4, campus_life: 1 },
      { label: "04-04", schedule: 2, homework: 1, rag_qa: 5, campus_life: 3 },
      { label: "04-05", schedule: 0, homework: 2, rag_qa: 2, campus_life: 4 },
      { label: "04-06", schedule: 5, homework: 1, rag_qa: 4, campus_life: 2 },
      { label: "04-07", schedule: 4, homework: 3, rag_qa: 6, campus_life: 2 },
      { label: "04-08", schedule: 3, homework: 1, rag_qa: 5, campus_life: 3 },
    ],
    eval_comparison: {
      dataset_version: "tongji-eval-v1",
      total_cases: 50,
      source: range === "eval" ? "live_eval_runs" : "baseline_reference",
      modes: [
        {
          mode: "keyword",
          hit_rate: 0.805,
          citation_accuracy: 0.94,
          refusal_accuracy: 0.9,
          p95_latency_ms: 18,
        },
        {
          mode: "vector",
          hit_rate: 0.902,
          citation_accuracy: 0.96,
          refusal_accuracy: 0.95,
          p95_latency_ms: 34,
        },
        {
          mode: "hybrid",
          hit_rate: 1.0,
          citation_accuracy: 0.985,
          refusal_accuracy: 1.0,
          p95_latency_ms: 26,
        },
      ],
    },
    source_share: [
      {
        id: "academics_jw",
        label: "1系统教务",
        count: 42,
        share_percent: 32.3,
        color: "#e29858",
        detail: "课表、成绩与考试周排布",
      },
      {
        id: "rag_notices",
        label: "校内公告 RAG",
        count: 35,
        share_percent: 26.9,
        color: "#3ddc84",
        detail: "已发布且经引用核验的官方通知",
      },
      {
        id: "canvas_hw",
        label: "Canvas 作业",
        count: 24,
        share_percent: 18.5,
        color: "#0a84ff",
        detail: "课程作业、实验报告与截止提醒",
      },
      {
        id: "campus_life",
        label: "图书馆与班车",
        count: 17,
        share_percent: 13.1,
        color: "#b699eb",
        detail: "四平/嘉定短驳班车、馆藏与场馆",
      },
      {
        id: "yourtj_community",
        label: "YourTJ 社区",
        count: 12,
        share_percent: 9.2,
        color: "#e38ab5",
        detail: "评课参考、校园百科与讲座订阅",
      },
    ],
  };
}

describe("HUD Statistics boundary parser & fetcher", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses valid /api/v1/hud/statistics payloads strictly", () => {
    const raw = buildValidRawStatistics("semester");
    const parsed = parseHudStatistics(raw);
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.value.range).toBe("semester");
      expect(parsed.value.semesterLabel).toBe("2025-2026学年第二学期");
      expect(parsed.value.currentWeek).toBe(7);
      expect(parsed.value.kpis).toHaveLength(5);
      expect(parsed.value.heatmapCells).toHaveLength(126);
      expect(parsed.value.heatmapSummary.streakDays).toBe(19);
      expect(parsed.value.dailyBars).toHaveLength(7);
      expect(parsed.value.evalComparison.totalCases).toBe(50);
      expect(parsed.value.evalComparison.modes).toHaveLength(3);
      expect(parsed.value.sourceShare).toHaveLength(5);
    }
  });

  it("rejects malformed payloads at every boundary", () => {
    expect(parseHudStatistics(null).ok).toBe(false);
    expect(parseHudStatistics("not-json").ok).toBe(false);

    const badRange = buildValidRawStatistics();
    badRange.range = "yearly";
    expect(parseHudStatistics(badRange).ok).toBe(false);

    const emptyKpis = buildValidRawStatistics();
    emptyKpis.kpis = [];
    expect(parseHudStatistics(emptyKpis).ok).toBe(false);

    const badAccent = buildValidRawStatistics();
    if (badAccent.kpis[0] !== undefined) {
      badAccent.kpis[0].accent = "neon";
    }
    expect(parseHudStatistics(badAccent).ok).toBe(false);

    const badSparkline = buildValidRawStatistics();
    if (badSparkline.kpis[0] !== undefined) {
      badSparkline.kpis[0].sparkline = [1, Number.NaN, 3];
    }
    expect(parseHudStatistics(badSparkline).ok).toBe(false);

    const badHeatmapLevel = buildValidRawStatistics();
    if (badHeatmapLevel.heatmap_cells[0] !== undefined) {
      badHeatmapLevel.heatmap_cells[0].level = 5;
    }
    expect(parseHudStatistics(badHeatmapLevel).ok).toBe(false);

    const badWeek = buildValidRawStatistics();
    if (badWeek.heatmap_cells[0] !== undefined) {
      badWeek.heatmap_cells[0].week = 19;
    }
    expect(parseHudStatistics(badWeek).ok).toBe(false);

    const badEvalMode = buildValidRawStatistics();
    if (badEvalMode.eval_comparison.modes[0] !== undefined) {
      badEvalMode.eval_comparison.modes[0].mode = "bm25";
    }
    expect(parseHudStatistics(badEvalMode).ok).toBe(false);

    const badEvalSource = buildValidRawStatistics();
    badEvalSource.eval_comparison.source = "manual_csv";
    expect(parseHudStatistics(badEvalSource).ok).toBe(false);

    const badShare = buildValidRawStatistics();
    if (badShare.source_share[0] !== undefined) {
      badShare.source_share[0].share_percent = 180;
    }
    expect(parseHudStatistics(badShare).ok).toBe(false);
  });

  it("handles HTTP errors and non-JSON responses in fetchHudStatistics", async () => {
    const errFetch = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({ message: "统计聚合超时" }, 503),
    );
    const errRes = await fetchHudStatistics({ range: "7d", fetcher: errFetch });
    expect(errRes.ok).toBe(false);
    if (!errRes.ok) {
      expect(errRes.reason).toContain("统计聚合超时");
    }

    const htmlFetch = vi.fn<typeof fetch>().mockResolvedValueOnce(
      new Response("<html>bad gateway</html>", { status: 200 }),
    );
    const htmlRes = await fetchHudStatistics({ range: "today", fetcher: htmlFetch });
    expect(htmlRes.ok).toBe(false);
  });
});

describe("HudSemesterHeatmap component", () => {
  function getSampleHeatmapProps(): {
    cells: readonly HudHeatmapCell[];
    summary: HudHeatmapSummary;
  } {
    const parsed = parseHudStatistics(buildValidRawStatistics("semester"));
    if (!parsed.ok) {
      throw new Error(parsed.reason);
    }
    return {
      cells: parsed.value.heatmapCells,
      summary: parsed.value.heatmapSummary,
    };
  }

  it("renders 126 emerald cells, interactive day readout on hover/click, and 4 summary metrics", async () => {
    const { cells, summary } = getSampleHeatmapProps();
    const wrapper = mount(HudSemesterHeatmap, {
      props: {
        cells,
        summary,
        semesterLabel: "2025-2026学年第二学期",
        currentWeek: 7,
      },
    });

    const renderedCells = wrapper.findAll('[data-testid="heatmap-cell"]');
    expect(renderedCells).toHaveLength(126);
    expect(wrapper.find('[data-testid="heatmap-legend"]').text()).toContain("少");
    expect(wrapper.find('[data-testid="heatmap-legend"]').text()).toContain("多");

    // Verify 4 bottom summary metrics
    expect(wrapper.find('[data-testid="summary-metric-active-days"]').text()).toContain("96");
    expect(wrapper.find('[data-testid="summary-metric-daily-avg"]').text()).toContain("4.3");
    expect(wrapper.find('[data-testid="summary-metric-peak"]').text()).toContain("第 7 周 (32 项)");
    expect(wrapper.find('[data-testid="summary-metric-streak"]').text()).toContain("19");

    // Hover and click a specific day cell (week 10, weekday 4)
    const targetCell = wrapper.find('[data-week="10"][data-weekday="4"]');
    expect(targetCell.exists()).toBe(true);
    await targetCell.trigger("mouseenter");
    await targetCell.trigger("click");

    const readout = wrapper.find('[data-testid="heatmap-readout"]');
    expect(readout.text()).toContain("第 10 周 · 周四");
    expect(wrapper.find('[data-testid="heatmap-readout-summary"]').text()).toContain(
      "第10周第4日",
    );
    expect(wrapper.emitted("select-cell")).toBeTruthy();

    // Verify exact emerald palette mapping exists on level-4 cells
    const level4Cell = wrapper.find('[data-testid="heatmap-cell"][data-level="4"]');
    expect(level4Cell.exists()).toBe(true);
    expect(HUD_HEATMAP_COLORS[4]).toBe("#39d353");

    // Switch to intensity filter mode
    await wrapper.find('[data-testid="heatmap-mode-intensity"]').trigger("click");
    expect(wrapper.find('[data-testid="heatmap-intensity-bar"]').exists()).toBe(true);
    await wrapper.find('[data-testid="intensity-filter-4"]').trigger("click");
    expect(wrapper.find('[data-testid="heatmap-intensity-bar"]').text()).toContain("/ 126 天");
  });
});

describe("HudSourceDonutAndBars component", () => {
  function getSampleBottomProps(): {
    dailyBars: readonly HudDailyBar[];
    evalComparison: HudEvalComparison;
    sourceShare: readonly HudSourceShareItem[];
  } {
    const parsed = parseHudStatistics(buildValidRawStatistics("eval"));
    if (!parsed.ok) {
      throw new Error(parsed.reason);
    }
    return {
      dailyBars: parsed.value.dailyBars,
      evalComparison: parsed.value.evalComparison,
      sourceShare: parsed.value.sourceShare,
    };
  }

  it("renders stacked bars, switches to 50-question 3-mode eval comparison, and renders clickable SVG donut segments", async () => {
    const { dailyBars, evalComparison, sourceShare } = getSampleBottomProps();
    const wrapper = mount(HudSourceDonutAndBars, {
      props: {
        dailyBars,
        evalComparison,
        sourceShare,
      },
    });

    // Default: stacked vertical bars
    expect(wrapper.find('[data-testid="daily-bars-chart"]').exists()).toBe(true);
    const barColumns = wrapper.findAll('[data-testid="daily-bar-column"]');
    expect(barColumns).toHaveLength(7);

    await barColumns[0]?.trigger("click");
    expect(wrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("04-02");
    expect(wrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("合计 10");

    // Switch to 50-question 3-mode ADR-003 comparison
    await wrapper.find('[data-testid="chart-mode-eval"]').trigger("click");
    expect(wrapper.find('[data-testid="eval-comparison-panel"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="eval-mode-card-keyword"]').text()).toContain("80.5%");
    expect(wrapper.find('[data-testid="eval-mode-card-vector"]').text()).toContain("90.2%");
    expect(wrapper.find('[data-testid="eval-mode-card-hybrid"]').text()).toContain("100.0%");
    expect(wrapper.find('[data-testid="eval-metric-citation-accuracy"]').text()).toContain("98.5%");
    expect(wrapper.find('[data-testid="eval-metric-refusal-accuracy"]').text()).toContain("100.0%");
    expect(wrapper.find('[data-testid="eval-metric-p95-latency"]').text()).toContain("26 ms");

    // Right card: SVG donut segments + interactive legend
    const segments = wrapper.findAll('[data-testid="donut-segment"]');
    expect(segments).toHaveLength(5);
    expect(segments[0]?.attributes("stroke-dasharray")).toBeTruthy();
    expect(wrapper.find('[data-testid="donut-center-figure"]').text()).toContain("130");

    const legendItems = wrapper.findAll('[data-testid="donut-legend-item"]');
    expect(legendItems).toHaveLength(5);
    await legendItems[1]?.trigger("click");
    expect(wrapper.find('[data-testid="donut-center-figure"]').text()).toContain("26.9%");
    expect(wrapper.find('[data-testid="donut-selected-detail"]').text()).toContain("校内公告 RAG");
    expect(wrapper.emitted("select-source")?.[0]).toEqual(["rag_notices"]);
  });
});

describe("HudStatsView full view & range switching", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders 5 KPI sparkline cards and switches range (semester -> eval) with fresh fetch and zero console errors", async () => {
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const consoleWarnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const url =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url;
      if (url.includes("range=eval")) {
        return jsonResponse(buildValidRawStatistics("eval"));
      }
      return jsonResponse(buildValidRawStatistics("semester"));
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(HudStatsView);
    await flushPromises();

    // Verify initial semester fetch
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain(
      "/api/v1/hud/statistics?range=semester",
    );

    // Verify 5 KPI sparkline cards & 7 filter chips
    const kpiCards = wrapper.findAll('[data-testid="kpi-card"]');
    expect(kpiCards).toHaveLength(5);
    expect(wrapper.findAll('[data-testid="kpi-sparkline"]')).toHaveLength(5);
    expect(wrapper.findAll('[data-testid="module-filter-chip"]')).toHaveLength(7);

    // Heatmap and bottom cards mounted
    expect(wrapper.findAll('[data-testid="heatmap-cell"]')).toHaveLength(126);
    expect(wrapper.find('[data-testid="daily-bars-chart"]').exists()).toBe(true);

    // Filter chip interaction
    await wrapper.find('[data-module-id="rag"]').trigger("click");
    expect(wrapper.find('[data-testid="heatmap-module-badge"]').text()).toContain("校内公告 RAG");

    // Switch range: semester -> eval
    await wrapper.find('[data-testid="range-btn-eval"]').trigger("click");
    await flushPromises();

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1]?.[0])).toContain("/api/v1/hud/statistics?range=eval");

    // KPI updated & left chart automatically switched to 50-question 3-mode comparison
    expect(wrapper.find('[data-kpi-id="teaching_week"] [data-testid="kpi-value"]').text()).toBe(
      "50 题",
    );
    expect(wrapper.find('[data-testid="eval-comparison-panel"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="eval-comparison-panel"]').text()).toContain(
      "live_eval_runs",
    );

    expect(consoleErrorSpy).not.toHaveBeenCalled();
    expect(consoleWarnSpy).not.toHaveBeenCalled();
  });

  it("displays accessible error banner on network error and recovers on retry", async () => {
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ message: "统计服务暂不可用" }, 500))
      .mockResolvedValueOnce(jsonResponse(buildValidRawStatistics("semester")));
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(HudStatsView);
    await flushPromises();

    const alertBanner = wrapper.find('[data-testid="stats-error-banner"]');
    expect(alertBanner.exists()).toBe(true);
    expect(alertBanner.attributes("role")).toBe("alert");
    expect(alertBanner.text()).toContain("统计服务暂不可用");

    await wrapper.find('[data-testid="stats-retry-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="stats-error-banner"]').exists()).toBe(false);
    expect(wrapper.findAll('[data-testid="kpi-card"]')).toHaveLength(5);
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });
});
