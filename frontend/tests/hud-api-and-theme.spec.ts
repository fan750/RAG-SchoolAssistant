import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  fetchHudSnapshot,
  fetchHudStatistics,
  parseHudSnapshot,
  parseHudStatistics,
} from "../src/api/hud";
import { postNativeHudMessage, useHudTheme } from "../src/composables/useHudTheme";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeValidSnapshotPayload(authenticated: boolean) {
  return {
    generated_at: "2026-04-10T08:00:00Z",
    host_label: "同济校园 HUD · 本机服务",
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000001",
          display_name: "嘉定同学",
          roles: ["user", "kb_admin"],
        }
      : null,
    tongji_iam: {
      cli_installed: true,
      sites: {
        jw: authenticated ? "authenticated" : "login_required",
        canvas: authenticated ? "authenticated" : "login_required",
        space: "unknown",
        card: "unknown",
      },
      checked_at: "2026-04-10T07:59:30Z",
      status_label: authenticated ? "同济统一认证已连接" : "待认证",
    },
    semester_week: {
      semester: "2026-2027第1学期",
      week: 15,
      label: "2026-2027第1学期 · 第 15 教学周",
      date: "2026-04-10",
    },
    vital_rings: [
      {
        id: "jw_schedule",
        label: "今日课表",
        short_label: "教务",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 60 : null,
        figure: authenticated ? "3 节" : "未认证",
        detail: authenticated ? "下一节 14:00 · 济事楼 417" : "登录后同步",
        subdetail: "1系统教务",
        official_url: "https://1.tongji.edu.cn",
      },
      {
        id: "canvas_homework",
        label: "Canvas 作业",
        short_label: "作业",
        level: authenticated ? "warning" : "idle",
        percent: authenticated ? 40 : null,
        figure: authenticated ? "2 项" : "待登录",
        detail: "7日内截止",
        subdetail: "Canvas",
        official_url: "https://canvas.tongji.edu.cn",
      },
      {
        id: "library_space",
        label: "图书馆与空间",
        short_label: "空间",
        level: "ok",
        percent: 78,
        figure: "开放中",
        detail: "四平/嘉定 08:00-22:00",
        subdetail: "图书馆",
        official_url: "https://lib.tongji.edu.cn",
      },
      {
        id: "campus_card",
        label: "校园一卡通",
        short_label: "一卡通",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 82 : null,
        figure: authenticated ? "¥ 128.5" : "未认证",
        detail: "卡状态正常",
        subdetail: "一卡通",
        official_url: "https://yikatong.tongji.edu.cn",
      },
      {
        id: "shuttle_notices",
        label: "班车与校内公告",
        short_label: "公告",
        level: "warning",
        percent: 50,
        figure: "1 待核实",
        detail: "含 BR-09 变更提醒",
        subdetail: "公告与班车",
        official_url: "https://news.tongji.edu.cn",
      },
    ],
    active_alerts: [
      {
        id: "alert-br09-1",
        kind: "pending_change",
        severity: "warning",
        badge: "BR-09 地点待核实",
        title: "周五学术讲座存在改址待审更新",
        summary: "时间已确认周五 14:00，地点变更待审核，请核对原公告。",
        command_preview: "rag.verify --entry friday-lecture --mask location",
        primary_action_label: "核对原文",
        primary_action_route: "/admin",
        secondary_action_label: "查看原公告",
        official_url: "https://news.tongji.edu.cn/lectures/1",
        created_at: "2026-04-10T07:50:00Z",
      },
    ],
    recent_sessions: authenticated
      ? [
          {
            conversation_id: "00000000-0000-4000-8000-000000000111",
            title: "周五讲座与图书馆开放时间",
            scene_filter: "lecture",
            turn_count: 2,
            last_result_type: "partial_pending_change",
            updated_at: "2026-04-10T07:58:00Z",
          },
        ]
      : [],
    pulse_items: [
      {
        id: "pulse-1",
        category: "notice",
        title: "周五人工智能前沿学术讲座",
        subtitle: "周五 14:00 · 地点待核实",
        status_badge: "BR-09",
        level: "warning",
        ask_prompt: "周五学术讲座的最新时间与地点是什么？",
        official_url: "https://news.tongji.edu.cn/lectures/1",
      },
    ],
  };
}

function makeValidStatisticsPayload(range: "today" | "7d" | "semester" | "eval" = "semester") {
  return {
    range,
    generated_at: "2026-04-10T08:05:00Z",
    semester_label: "2026-2027第1学期",
    current_week: 15,
    kpis: [
      {
        id: "teaching_week",
        label: "当前教学周",
        value: "第 15 周",
        subtext: "共 18 教学周",
        accent: "turn",
        sparkline: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 15],
      },
      {
        id: "hybrid_eval",
        label: "Hybrid 命中率",
        value: "100.0%",
        subtext: "50 题基准全通过",
        accent: "ok",
        sparkline: [0.8, 0.85, 0.9, 0.92, 0.95, 0.96, 0.98, 0.99, 1, 1, 1, 1],
      },
    ],
    heatmap_cells: [
      {
        week: 1,
        weekday: 1,
        date: "2026-02-23",
        count: 3,
        level: 2,
        courses: 2,
        deadlines: 1,
        events: 0,
        summary: "第 1 周周一：2 节课 · 1 项截止",
      },
      {
        week: 15,
        weekday: 5,
        date: "2026-04-10",
        count: 6,
        level: 4,
        courses: 3,
        deadlines: 2,
        events: 1,
        summary: "第 15 周周五：3 节课 · 2 项截止 · 1 场讲座",
      },
    ],
    heatmap_summary: {
      active_days: 84,
      total_days: 126,
      daily_avg: 2.6,
      peak_label: "第 15 周",
      streak_days: 12,
    },
    daily_bars: [
      { label: "W14", schedule: 14, homework: 4, rag_qa: 7, campus_life: 3 },
      { label: "W15", schedule: 15, homework: 5, rag_qa: 9, campus_life: 4 },
    ],
    eval_comparison: {
      dataset_version: "tongji-eval-v1",
      total_cases: 50,
      source: "live_eval_runs",
      modes: [
        {
          mode: "keyword",
          hit_rate: 0.8049,
          citation_accuracy: 0.9667,
          refusal_accuracy: 0.86,
          p95_latency_ms: 0.25,
        },
        {
          mode: "vector",
          hit_rate: 0.9024,
          citation_accuracy: 0.9167,
          refusal_accuracy: 0.98,
          p95_latency_ms: 6.58,
        },
        {
          mode: "hybrid",
          hit_rate: 1.0,
          citation_accuracy: 1.0,
          refusal_accuracy: 1.0,
          p95_latency_ms: 7.2,
        },
      ],
    },
    source_share: [
      {
        id: "lecture",
        label: "学术讲座",
        count: 9,
        share_percent: 36.0,
        color: "#e29858",
        detail: "已核实公开讲座",
      },
      {
        id: "guide",
        label: "办事指南",
        count: 16,
        share_percent: 64.0,
        color: "#3ddc84",
        detail: "图书馆与校务指南",
      },
    ],
  };
}

describe("useHudTheme & Native WebKit Bridge", () => {
  beforeEach(() => {
    Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
    Reflect.deleteProperty(window, "webkit");
    useHudTheme().resetForTests();
  });

  afterEach(() => {
    Reflect.deleteProperty(window, "__TONGJI_HUD_DESKTOP__");
    Reflect.deleteProperty(window, "webkit");
    vi.restoreAllMocks();
  });

  it("defaults to dark theme and edge-right surface mode, migrates legacy notch storage, and persists edge side", () => {
    const hud = useHudTheme();
    expect(hud.theme.value).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(hud.floatingHudVisible.value).toBe(false);

    hud.toggleTheme();
    expect(hud.theme.value).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem("tongji-hud:theme")).toBe("light");

    hud.setTheme("dark");
    expect(hud.theme.value).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    hud.setHudSurfaceMode("edge-left");
    expect(hud.hudSurfaceMode.value).toBe("edge-left");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-left");

    // Legacy notch mode migrates cleanly to edge-right
    hud.setHudSurfaceMode("notch");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-right");

    window.localStorage.setItem("tongji-hud:surface-mode", "notch");
    expect(hud.refreshSurfaceModeFromStorage()).toBe("edge-right");
    expect(hud.hudSurfaceMode.value).toBe("edge-right");
    expect(window.localStorage.getItem("tongji-hud:surface-mode")).toBe("edge-right");

    hud.toggleFloatingHud();
    expect(hud.floatingHudVisible.value).toBe(true);
    hud.toggleFloatingHud();
    expect(hud.floatingHudVisible.value).toBe(false);
  });

  it("detects desktop app flag and forwards native bridge messages including window drag and edge controls safely", () => {
    const hud = useHudTheme();
    expect(hud.isDesktopApp.value).toBe(false);
    expect(
      postNativeHudMessage({ action: "resize", width: 528, height: 464, mode: "edge-right" }),
    ).toBe(false);

    Reflect.set(window, "__TONGJI_HUD_DESKTOP__", true);
    expect(hud.refreshDesktopAppFlag()).toBe(true);
    expect(hud.isDesktopApp.value).toBe(true);

    const postMessageSpy = vi.fn();
    Reflect.set(window, "webkit", {
      messageHandlers: {
        tongjiHud: {
          postMessage: postMessageSpy,
        },
      },
    });

    expect(postNativeHudMessage({ action: "openRoute", path: "/settings" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "openRoute", path: "/settings" });

    expect(postNativeHudMessage({ action: "startWindowDrag" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startWindowDrag" });

    expect(postNativeHudMessage({ action: "toggleWindowZoom" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleWindowZoom" });

    expect(postNativeHudMessage({ action: "startOverlayDrag" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "startOverlayDrag" });

    expect(postNativeHudMessage({ action: "toggleHud" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "toggleHud" });

    expect(postNativeHudMessage({ action: "setMode", mode: "edge-left" })).toBe(true);
    expect(postMessageSpy).toHaveBeenCalledWith({ action: "setMode", mode: "edge-left" });

    const throwingSpy = vi.fn(() => {
      throw new Error("bridge disconnected");
    });
    Reflect.set(window, "webkit", {
      messageHandlers: {
        tongjiHud: {
          postMessage: throwingSpy,
        },
      },
    });
    expect(postNativeHudMessage({ action: "openTongjiAuth" })).toBe(false);
  });
});

describe("HUD API boundary parsers and clients", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses valid unauthenticated and authenticated HUD snapshots", async () => {
    const unauth = parseHudSnapshot(makeValidSnapshotPayload(false));
    expect(unauth.ok).toBe(true);
    if (unauth.ok) {
      expect(unauth.value.appAuthenticated).toBe(false);
      expect(unauth.value.user).toBeNull();
      expect(unauth.value.vitalRings).toHaveLength(5);
      expect(unauth.value.activeAlerts[0]?.kind).toBe("pending_change");
      expect(unauth.value.recentSessions).toHaveLength(0);
    }

    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse(makeValidSnapshotPayload(true)),
    );
    const fetched = await fetchHudSnapshot({ fetcher });
    expect(fetched.ok).toBe(true);
    if (fetched.ok) {
      expect(fetched.value.user?.displayName).toBe("嘉定同学");
      expect(fetched.value.recentSessions).toHaveLength(1);
      expect(fetched.value.recentSessions[0]?.sceneFilter).toBe("lecture");
    }
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe("/api/v1/hud/snapshot");
  });

  it("rejects malformed HUD snapshot payloads cleanly", () => {
    expect(parseHudSnapshot(null).ok).toBe(false);
    expect(parseHudSnapshot({ host_label: "x" }).ok).toBe(false);

    const badRing = makeValidSnapshotPayload(false);
    const mutatedRings = {
      ...badRing,
      vital_rings: [{ ...badRing.vital_rings[0], id: "unknown_ring" }],
    };
    expect(parseHudSnapshot(mutatedRings).ok).toBe(false);

    const badSession = makeValidSnapshotPayload(true);
    const mutatedSession = {
      ...badSession,
      recent_sessions: [{ ...badSession.recent_sessions[0], conversation_id: "not-a-uuid" }],
    };
    expect(parseHudSnapshot(mutatedSession).ok).toBe(false);
  });

  it("parses valid HUD statistics and rejects malformed statistics payloads", async () => {
    const fetcher = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse(makeValidStatisticsPayload("eval")),
    );
    const res = await fetchHudStatistics("eval", { fetcher });
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.value.range).toBe("eval");
      expect(res.value.kpis).toHaveLength(2);
      expect(res.value.heatmapCells[1]?.level).toBe(4);
      expect(res.value.evalComparison.source).toBe("live_eval_runs");
      expect(res.value.evalComparison.modes[2]?.hitRate).toBe(1);
    }
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0]?.[0]).toBe("/api/v1/hud/statistics?range=eval");

    const badRange = { ...makeValidStatisticsPayload("semester"), range: "yearly" };
    expect(parseHudStatistics(badRange).ok).toBe(false);

    const baseStats = makeValidStatisticsPayload("semester");
    const badHeatLevel = {
      ...baseStats,
      heatmap_cells: [{ ...baseStats.heatmap_cells[0], level: 5 }],
    };
    expect(parseHudStatistics(badHeatLevel).ok).toBe(false);

    const errorFetcher = vi.fn(async () => jsonResponse({ message: "服务暂不可用" }, 503));
    const errRes = await fetchHudStatistics("today", { fetcher: errorFetcher });
    expect(errRes).toEqual({ ok: false, reason: "服务暂不可用" });
  });
});
