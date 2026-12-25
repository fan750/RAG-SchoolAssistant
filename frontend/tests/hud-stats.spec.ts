import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import HudSemesterHeatmap, {
  HEATMAP_CELL_HEIGHT,
  HEATMAP_VIEWBOX_WIDTH,
  HEATMAP_WEEK_CELL_WIDTH,
  HUD_HEATMAP_COLORS,
  HUD_HEATMAP_LEVELS,
  type HudHeatmapCell,
  type HudHeatmapSummary,
  buildHourlyHeatmapCells,
} from "../src/components/stats/HudSemesterHeatmap.vue";
import HudSourceDonutAndBars, {
  CHART_HEIGHT,
  DONUT_SIZE,
  type HudDailyBar,
  type HudEvalComparison,
  type HudSourceShareItem,
  expandHighDensityBars,
} from "../src/components/stats/HudSourceDonutAndBars.vue";
import HudStatsView, {
  SPARKLINE_BAR_COUNT,
  SPARKLINE_BAR_GAP,
  SPARKLINE_BAR_WIDTH,
  type HudStatsRange,
  fetchHudStatistics,
  parseHudStatistics,
  upsampleSparklineBars,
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

function buildValidRawSnapshot(): Record<string, unknown> {
  return {
    generated_at: "2026-04-08T08:30:00Z",
    host_label: "同济校园 HUD · 本机服务",
    app_authenticated: true,
    user: {
      user_id: "00000000-0000-4000-8000-000000000001",
      display_name: "管理员测试账号",
      roles: ["kb_admin"],
    },
    tongji_iam: {
      cli_installed: true,
      sites: {
        jw: "ready",
        canvas: "ready",
        space: "ready",
        card: "stale",
      },
      checked_at: "2026-04-08T08:29:00Z",
      status_label: "3/4 站点实时在线",
    },
    semester_week: {
      semester: "2025-2026学年第二学期",
      week: 7,
      label: "2025-2026学年第二学期 · 第 7 周",
      date: "2026-04-08",
    },
    vital_rings: [
      {
        id: "jw_schedule",
        label: "1系统教务",
        short_label: "教务",
        level: "ok",
        percent: 92,
        figure: "14 节课",
        detail: "本周排课已同步",
        subdetail: "四平校区",
        official_url: "https://1.tongji.edu.cn",
      },
      {
        id: "canvas_homework",
        label: "Canvas 作业",
        short_label: "Canvas",
        level: "ok",
        percent: 88,
        figure: "3 待办",
        detail: "7 日内截止已校验",
        subdetail: "canvas.tongji",
        official_url: "https://canvas.tongji.edu.cn",
      },
      {
        id: "library_space",
        label: "图书馆空间",
        short_label: "图书馆",
        level: "ok",
        percent: 79,
        figure: "空位充裕",
        detail: "四平/嘉定研习室余量实时",
        subdetail: "lib.tongji",
        official_url: "https://www.lib.tongji.edu.cn",
      },
      {
        id: "campus_card",
        label: "校园一卡通",
        short_label: "一卡通",
        level: "warning",
        percent: 64,
        figure: "¥148.5",
        detail: "SWR 缓存快照有效",
        subdetail: "只读",
        official_url: "https://1.tongji.edu.cn",
      },
    ],
    active_alerts: [],
    recent_sessions: [],
    pulse_items: [],
  };
}

describe("HUD Statistics boundary parser, fetcher & 48-bar sparkline upsampler", () => {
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

  it("upsamples KPI sparklines smoothly into 48 crisp bars with 1.5px gaps", () => {
    const bars = upsampleSparklineBars([10, 14, 18, 22, 16, 25]);
    expect(bars).toHaveLength(SPARKLINE_BAR_COUNT);
    expect(SPARKLINE_BAR_COUNT).toBe(48);

    const bar0 = bars[0];
    const bar1 = bars[1];
    const barLast = bars[47];
    expect(bar0).toBeDefined();
    expect(bar1).toBeDefined();
    expect(barLast).toBeDefined();
    if (bar0 !== undefined && bar1 !== undefined && barLast !== undefined) {
      expect(bar0.width).toBe(SPARKLINE_BAR_WIDTH);
      expect(Number((bar1.x - (bar0.x + bar0.width)).toFixed(2))).toBe(SPARKLINE_BAR_GAP);
      expect(barLast.height).toBeGreaterThan(bar0.height);
    }

    expect(upsampleSparklineBars([])).toHaveLength(48);
    expect(upsampleSparklineBars([42])).toHaveLength(48);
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

  it("renders full-width 126 rx=3 emerald cells, [ 按教学周 | 按时段 ] 24px toggle, bottom-right legend, hover popover, and borderless 4-column footer", async () => {
    const { cells, summary } = getSampleHeatmapProps();
    const wrapper = mount(HudSemesterHeatmap, {
      props: {
        cells,
        summary,
        semesterLabel: "2025-2026学年第二学期",
        currentWeek: 7,
      },
    });

    expect(wrapper.find("h2").text()).toBe("校历活跃热力图");

    // Sleek 24px [ 按教学周 | 按时段 ] segmented toggle at top-right
    const viewToggle = wrapper.find('[data-testid="heatmap-view-toggle"]');
    expect(viewToggle.exists()).toBe(true);
    expect(viewToggle.classes()).toContain("h-[24px]");
    const weeksTab = wrapper.find('[data-testid="heatmap-view-weeks"]');
    const hoursTab = wrapper.find('[data-testid="heatmap-view-hours"]');
    expect(weeksTab.text()).toBe("按教学周");
    expect(hoursTab.text()).toBe("按时段");
    expect(weeksTab.attributes("aria-selected")).toBe("true");
    expect(hoursTab.attributes("aria-selected")).toBe("false");

    // Full-width responsive SVG viewBox spanning full 1112px inner card width
    const heatmapSvg = wrapper.find('[data-testid="heatmap-svg"]');
    expect(heatmapSvg.classes()).toContain("w-full");
    expect(heatmapSvg.attributes("viewBox")).toContain(String(HEATMAP_VIEWBOX_WIDTH));
    expect(HEATMAP_VIEWBOX_WIDTH).toBeGreaterThanOrEqual(1100);

    const renderedCells = wrapper.findAll('[data-testid="heatmap-cell"]');
    expect(renderedCells).toHaveLength(126);
    expect(renderedCells[0]?.attributes("width")).toBe(String(HEATMAP_WEEK_CELL_WIDTH));
    expect(renderedCells[0]?.attributes("height")).toBe(String(HEATMAP_CELL_HEIGHT));
    expect(renderedCells[0]?.attributes("rx")).toBe("3");

    // Bottom-right Less [5 emerald squares] More legend
    const legend = wrapper.find('[data-testid="heatmap-legend"]');
    expect(legend.text()).toContain("少");
    expect(legend.text()).toContain("多");
    expect(legend.findAll("button")).toHaveLength(5);

    // Weekday axis (周一, 周三, 周五), month transitions, and all 18 week headers (第1周..第18周)
    const svgText = heatmapSvg.text();
    expect(svgText).toContain("周一");
    expect(svgText).toContain("周三");
    expect(svgText).toContain("周五");
    expect(svgText).toContain("第1周");
    expect(svgText).toContain("第18周");
    expect(wrapper.findAll('[data-testid="heatmap-month-label"]').length).toBeGreaterThanOrEqual(4);
    expect(wrapper.findAll('[data-testid="heatmap-week-tick"]')).toHaveLength(18);

    // Borderless 4-column summary below single 1px hairline divider (zero nested boxes)
    const summaryContainer = wrapper.find('[data-testid="heatmap-summary-metrics"]');
    expect(summaryContainer.classes()).toContain("border-t");

    const statIds = [
      "summary-metric-active-days",
      "summary-metric-daily-avg",
      "summary-metric-peak",
      "summary-metric-streak",
    ] as const;
    for (const testId of statIds) {
      const col = wrapper.find(`[data-testid="${testId}"]`);
      expect(col.exists()).toBe(true);
      expect(col.classes()).not.toContain("border");
    }

    expect(wrapper.find('[data-testid="summary-metric-active-days"]').text()).toContain("活跃天数");
    expect(wrapper.find('[data-testid="summary-metric-active-days"]').text()).toContain("96 / 126");
    expect(wrapper.find('[data-testid="summary-metric-daily-avg"]').text()).toContain("日均交互");
    expect(wrapper.find('[data-testid="summary-metric-daily-avg"]').text()).toContain("4.3");
    expect(wrapper.find('[data-testid="summary-metric-peak"]').text()).toContain("峰值教学周");
    expect(wrapper.find('[data-testid="summary-metric-peak"]').text()).toContain("第 7 周 (32 项)");
    expect(wrapper.find('[data-testid="summary-metric-streak"]').text()).toContain("连续活跃");
    expect(wrapper.find('[data-testid="summary-metric-streak"]').text()).toContain("19 天");

    // Hover and click cell -> rich hover popover + readout
    const targetCell = wrapper.find('[data-week="10"][data-weekday="4"]');
    expect(targetCell.exists()).toBe(true);
    await targetCell.trigger("mouseenter");

    const popover = wrapper.find('[data-testid="heatmap-popover"]');
    expect(popover.exists()).toBe(true);
    expect(popover.text()).toContain("第 10 周 · 周四");

    await targetCell.trigger("click");
    expect(wrapper.find('[data-testid="heatmap-readout"]').text()).toContain("第 10 周 · 周四");
    expect(wrapper.find('[data-testid="heatmap-readout-summary"]').text()).toContain(
      "第10周第4日",
    );
    expect(wrapper.emitted("select-cell")).toBeTruthy();

    expect(HUD_HEATMAP_COLORS[4]).toBe("#39d353");

    // Legend square click filters intensity
    await wrapper.find('[data-testid="intensity-filter-4"]').trigger("click");
    expect(wrapper.find('[data-testid="heatmap-intensity-bar"]').text()).toContain("/ 126 天");

    // Switch to [ 按时段 ] (24 hours x 7 weekdays = 168 slots) and verify exact sum conservation
    const hourly = buildHourlyHeatmapCells(cells);
    expect(hourly).toHaveLength(168);
    const totalFromDays = cells.reduce((acc, item) => acc + item.count, 0);
    const totalFromHours = hourly.reduce((acc, item) => acc + item.count, 0);
    expect(totalFromHours).toBe(totalFromDays);

    await hoursTab.trigger("click");
    expect(hoursTab.attributes("aria-selected")).toBe("true");
    const hourCells = wrapper.findAll('[data-testid="heatmap-hour-cell"]');
    expect(hourCells).toHaveLength(168);
    expect(wrapper.findAll('[data-testid="heatmap-hour-tick"]')).toHaveLength(8);

    const morningSlot = wrapper.find('[data-testid="heatmap-hour-cell"][data-weekday="1"][data-hour="9"]');
    expect(morningSlot.exists()).toBe(true);
    await morningSlot.trigger("mouseenter");
    expect(wrapper.find('[data-testid="heatmap-popover"]').text()).toContain("周一 · 09:00–10:00");
    expect(wrapper.find('[data-testid="heatmap-readout"]').text()).toContain("周一 · 09:00–10:00");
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

  it("renders thin bars with dashed gridlines, 54-bar high-density semester expansion, 3-mode eval toggle + admin trigger, and 124px SVG donut with borderless legend", async () => {
    const { dailyBars, evalComparison, sourceShare } = getSampleBottomProps();
    const wrapper = mount(HudSourceDonutAndBars, {
      props: {
        dailyBars,
        evalComparison,
        sourceShare,
      },
    });

    expect(CHART_HEIGHT).toBe(96);
    expect(DONUT_SIZE).toBe(124);

    // Left 62% card: [ 每日负载 | 3 模式检索评测 ] segmented switcher + bold 20px total figure
    expect(wrapper.find('[data-testid="chart-mode-daily-bars"]').text()).toBe("每日负载");
    expect(wrapper.find('[data-testid="chart-mode-eval"]').text()).toBe("3 模式检索评测");
    const totalFig = wrapper.find('[data-testid="daily-bars-total-figure"]');
    expect(totalFig.exists()).toBe(true);
    expect(totalFig.classes()).toContain("text-[20px]");
    expect(totalFig.text()).toBe("78");

    expect(wrapper.find('[data-testid="daily-bars-chart"]').exists()).toBe(true);
    expect(wrapper.findAll('[data-testid="daily-bars-gridline"]').length).toBeGreaterThanOrEqual(2);

    const barColumns = wrapper.findAll('[data-testid="daily-bar-column"]');
    expect(barColumns).toHaveLength(7);
    await barColumns[0]?.trigger("click");
    expect(wrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("04-02");
    expect(wrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("合计 10");

    // Verify 18-week semester data expands cleanly into 54 high-density cadence bars summing back to exact weekly totals
    const semesterWeeklyBars: readonly HudDailyBar[] = Array.from({ length: 18 }, (_, idx) => {
      const week = idx + 1;
      return {
        label: `第${week}周`,
        schedule: 10 + (week % 5),
        homework: 2 + (week % 3),
        ragQa: 4 + (week % 6),
        campusLife: 3 + (week % 4),
      };
    });
    const expanded54 = expandHighDensityBars(semesterWeeklyBars);
    expect(expanded54).toHaveLength(54);
    for (let wkIdx = 0; wkIdx < semesterWeeklyBars.length; wkIdx += 1) {
      const src = semesterWeeklyBars[wkIdx];
      const slices = expanded54.filter((item) => item.sourceIndex === wkIdx);
      expect(slices).toHaveLength(3);
      if (src !== undefined) {
        expect(slices.reduce((acc, s) => acc + s.schedule, 0)).toBe(src.schedule);
        expect(slices.reduce((acc, s) => acc + s.homework, 0)).toBe(src.homework);
        expect(slices.reduce((acc, s) => acc + s.ragQa, 0)).toBe(src.ragQa);
        expect(slices.reduce((acc, s) => acc + s.campusLife, 0)).toBe(src.campusLife);
      }
    }

    const semesterWrapper = mount(HudSourceDonutAndBars, {
      props: {
        dailyBars: semesterWeeklyBars,
        evalComparison,
        sourceShare,
      },
    });
    expect(semesterWrapper.findAll('[data-testid="daily-bar-column"]')).toHaveLength(54);
    const axisTicks = semesterWrapper.findAll('[data-testid="daily-bars-axis-tick"]');
    expect(axisTicks[0]?.text()).toBe("第1周");
    expect(axisTicks[axisTicks.length - 1]?.text()).toBe("第18周");
    await semesterWrapper.findAll('[data-testid="daily-bar-column"]')[2]?.trigger("click");
    expect(semesterWrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("第1周 · 周末");
    expect(semesterWrapper.find('[data-testid="daily-bar-readout"]').text()).toContain("第1周周计");

    // Switch to 3 模式检索评测
    await wrapper.find('[data-testid="chart-mode-eval"]').trigger("click");
    expect(wrapper.find('[data-testid="eval-comparison-panel"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="eval-mode-card-keyword"]').text()).toContain("Keyword");
    expect(wrapper.find('[data-testid="eval-mode-card-keyword"]').text()).toContain("80.5%");
    expect(wrapper.find('[data-testid="eval-mode-card-vector"]').text()).toContain("Vector");
    expect(wrapper.find('[data-testid="eval-mode-card-vector"]').text()).toContain("90.2%");
    expect(wrapper.find('[data-testid="eval-mode-card-hybrid"]').text()).toContain("Hybrid RRF");
    expect(wrapper.find('[data-testid="eval-mode-card-hybrid"]').text()).toContain("100.0%");
    expect(wrapper.find('[data-testid="eval-metric-citation-accuracy"]').text()).toContain("98.5%");
    expect(wrapper.find('[data-testid="eval-metric-refusal-accuracy"]').text()).toContain("100.0%");
    expect(wrapper.find('[data-testid="eval-metric-p95-latency"]').text()).toContain("26 ms");

    // Admin one-click trigger emits trigger-eval
    const triggerBtn = wrapper.find('[data-testid="eval-run-trigger-btn"]');
    expect(triggerBtn.exists()).toBe(true);
    await triggerBtn.trigger("click");
    expect(wrapper.emitted("trigger-eval")).toHaveLength(1);

    // Right 38% card: 信息来源分布 with 124px SVG Donut (stroke-width="20") + borderless legend rows
    const donutSvg = wrapper.find('[data-testid="source-donut-svg"]');
    expect(donutSvg.attributes("width")).toBe("124");
    expect(donutSvg.attributes("height")).toBe("124");

    const segments = wrapper.findAll('[data-testid="donut-segment"]');
    expect(segments).toHaveLength(5);
    expect(segments[0]?.attributes("stroke-width")).toBe("20");
    expect(wrapper.find('[data-testid="donut-center-figure"]').text()).toContain("130");

    const legendItems = wrapper.findAll('[data-testid="donut-legend-item"]');
    expect(legendItems).toHaveLength(5);
    for (const row of legendItems) {
      expect(row.classes()).not.toContain("border");
    }
    expect(wrapper.findAll('[data-testid="donut-legend-dot"]')).toHaveLength(5);

    await legendItems[1]?.trigger("click");
    expect(wrapper.find('[data-testid="donut-center-figure"]').text()).toContain("26.9%");
    expect(wrapper.find('[data-testid="donut-selected-detail"]').text()).toContain("校内公告 RAG");
    expect(wrapper.emitted("select-source")?.[0]).toEqual(["rag_notices"]);
  });
});

describe("HudStatsView full view, 48-bar sparklines, 6-card service strip & admin eval run", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders 48-bar KPI sparklines, 6-card live service strip, range/module controls, and triggers admin 3-mode eval", async () => {
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const consoleWarnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url;
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/hud/snapshot")) {
        return jsonResponse(buildValidRawSnapshot());
      }
      if (url.includes("/api/v1/admin/eval/runs") && method === "POST") {
        return jsonResponse({
          dataset_version: "tongji-eval-v1",
          runs: [
            {
              run_id: "run-kw",
              dataset_version: "tongji-eval-v1",
              retrieval_mode: "keyword",
              total_cases: 50,
              passed_cases: 41,
              hit_rate: 0.82,
              citation_accuracy: 0.94,
              refusal_accuracy: 0.9,
              p95_latency_ms: 15,
            },
            {
              run_id: "run-vec",
              dataset_version: "tongji-eval-v1",
              retrieval_mode: "vector",
              total_cases: 50,
              passed_cases: 46,
              hit_rate: 0.92,
              citation_accuracy: 0.96,
              refusal_accuracy: 0.96,
              p95_latency_ms: 29,
            },
            {
              run_id: "run-hyb",
              dataset_version: "tongji-eval-v1",
              retrieval_mode: "hybrid",
              total_cases: 50,
              passed_cases: 50,
              hit_rate: 1.0,
              citation_accuracy: 0.99,
              refusal_accuracy: 1.0,
              p95_latency_ms: 21,
            },
          ],
        });
      }
      if (url.includes("range=eval")) {
        return jsonResponse(buildValidRawStatistics("eval"));
      }
      return jsonResponse(buildValidRawStatistics("semester"));
    });
    vi.stubGlobal("fetch", fetchMock);

    const wrapper = mount(HudStatsView);
    await flushPromises();

    // KPI cards + 48-bar vertical micro-histogram sparklines
    const kpiCards = wrapper.findAll('[data-testid="kpi-card"]');
    expect(kpiCards).toHaveLength(5);
    const sparklines = wrapper.findAll('[data-testid="kpi-sparkline"]');
    expect(sparklines).toHaveLength(5);
    for (const card of kpiCards) {
      expect(card.findAll('[data-testid="kpi-sparkline-bar"]')).toHaveLength(48);
    }

    // 7 module filter buttons & 4 range buttons
    expect(wrapper.findAll('[data-testid="module-filter-chip"]')).toHaveLength(7);
    expect(wrapper.find('[data-testid="range-btn-today"]').text()).toBe("今日");
    expect(wrapper.find('[data-testid="range-btn-7d"]').text()).toBe("近 7 天");
    expect(wrapper.find('[data-testid="range-btn-semester"]').text()).toBe("本学期");
    expect(wrapper.find('[data-testid="range-btn-eval"]').text()).toBe("50 题评测");

    // Bottom 6-card service health strip populated from live snapshot
    const serviceStrip = wrapper.find('[data-testid="hud-service-health-strip"]');
    expect(serviceStrip.exists()).toBe(true);
    expect(serviceStrip.text()).toContain("校内系统与检索引擎实时状态");
    expect(wrapper.find('[data-testid="service-health-source-tag"]').text()).toBe("实时快照已同步");

    const serviceGrid = wrapper.find('[data-testid="service-health-grid"]');
    expect(serviceGrid.exists()).toBe(true);
    expect(serviceGrid.classes()).toContain("xl:grid-cols-6");

    const serviceCards = wrapper.findAll('[data-testid="service-health-card"]');
    expect(serviceCards).toHaveLength(6);
    expect(wrapper.findAll('[data-testid="service-health-bar"]')).toHaveLength(6);

    const expectedServices = [
      "1系统教务",
      "Canvas 课程",
      "图书馆空间",
      "校园一卡通",
      "Hybrid RRF 内存索引",
      "tongji-cli SWR 缓存",
    ] as const;
    for (const title of expectedServices) {
      expect(serviceStrip.text()).toContain(title);
    }
    expect(serviceStrip.text()).toContain("14 节课");
    expect(serviceStrip.text()).toContain("3/4 就绪");

    // Module filter selection highlights heatmap badge
    await wrapper.find('[data-module-id="rag"]').trigger("click");
    expect(wrapper.find('[data-testid="heatmap-module-badge"]').text()).toContain("知识库");

    // Switch range: semester -> eval
    await wrapper.find('[data-testid="range-btn-eval"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-kpi-id="teaching_week"] [data-testid="kpi-value"]').text()).toBe(
      "50 题",
    );
    expect(wrapper.find('[data-testid="eval-comparison-panel"]').exists()).toBe(true);

    // Trigger admin one-click 3-mode evaluation
    await wrapper.find('[data-testid="eval-run-trigger-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="eval-trigger-feedback"]').text()).toContain(
      "已完成 50 题 × 3 模式实测刷新",
    );
    expect(wrapper.find('[data-testid="eval-mode-card-hybrid"]').text()).toContain("21 ms");

    expect(consoleErrorSpy).not.toHaveBeenCalled();
    expect(consoleWarnSpy).not.toHaveBeenCalled();
  });

  it("falls back gracefully in the 6-card service strip when /api/v1/hud/snapshot is offline and recovers from statistics errors", async () => {
    const consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);

    let statsAttempt = 0;
    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const url =
        typeof input === "string"
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url;
      if (url.includes("/api/v1/hud/snapshot")) {
        return jsonResponse({ message: "snapshot offline" }, 503);
      }
      statsAttempt += 1;
      if (statsAttempt === 1) {
        return jsonResponse({ message: "统计服务暂不可用" }, 500);
      }
      return jsonResponse(buildValidRawStatistics("semester"));
    });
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
    expect(wrapper.findAll('[data-testid="service-health-card"]')).toHaveLength(6);
    expect(wrapper.find('[data-testid="service-health-source-tag"]').text()).toBe("离线基线回退");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });
});
