import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useAuthStore } from "../src/composables/useAuthStore";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { isUserId } from "../src/types/domain";
import HudWorkbenchView from "../src/views/HudWorkbenchView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(events: readonly { readonly event: string; readonly data: unknown }[]): Response {
  const payload =
    events
      .map((item) => `event: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`)
      .join("") + "\n";
  return new Response(payload, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

function makeSnapshot(authenticated: boolean) {
  return {
    generated_at: "2026-04-08T09:15:00Z",
    host_label: "同济校园 HUD · 本机服务",
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000001",
          display_name: "四平路同学",
          roles: ["user", "kb_admin"],
        }
      : null,
    tongji_iam: {
      cli_installed: true,
      sites: {
        jw: authenticated ? "authenticated" : "login_required",
        canvas: authenticated ? "authenticated" : "login_required",
        space: "ok",
        card: authenticated ? "authenticated" : "login_required",
      },
      checked_at: "2026-04-08T09:15:00Z",
      status_label: authenticated ? "统一认证已连接" : "等待统一认证",
    },
    semester_week: {
      semester: "2025-2026学年第二学期",
      week: 8,
      label: "2025-2026学年第二学期 · 第 8 教学周",
      date: "2026-04-08",
    },
    vital_rings: [
      {
        id: "jw_schedule",
        label: "教务课表",
        short_label: "教务",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 60 : null,
        figure: authenticated ? "3节" : "待登录",
        detail: "今日 3 节课程",
        subdetail: "1.tongji.edu.cn",
        official_url: "https://1.tongji.edu.cn/workbench",
      },
      {
        id: "canvas_homework",
        label: "Canvas 作业",
        short_label: "作业",
        level: authenticated ? "warning" : "idle",
        percent: authenticated ? 75 : null,
        figure: authenticated ? "2项" : "未认证",
        detail: "48h 内到期 1 项",
        subdetail: "canvas.tongji.edu.cn",
        official_url: "https://canvas.tongji.edu.cn/courses",
      },
      {
        id: "library_space",
        label: "图书馆与空间",
        short_label: "空间",
        level: "ok",
        percent: 78,
        figure: "开放",
        detail: "四平/嘉定图书馆 08:00-22:00",
        subdetail: "space.tongji.edu.cn",
        official_url: "https://space.tongji.edu.cn/",
      },
      {
        id: "campus_card",
        label: "校园一卡通",
        short_label: "¥一卡通",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 82 : null,
        figure: authenticated ? "¥128" : "未认证",
        detail: "本地只读同步",
        subdetail: "yikatong.tongji.edu.cn",
        official_url: "https://yikatong.tongji.edu.cn/",
      },
      {
        id: "shuttle_notices",
        label: "班车与公告",
        short_label: "班车",
        level: "warning",
        percent: 90,
        figure: "1待核",
        detail: "1 条讲座公告待核实变更 (BR-09)",
        subdetail: "1.tongji.edu.cn",
        official_url: "https://1.tongji.edu.cn",
      },
    ],
    active_alerts: [
      ...(authenticated
        ? []
        : [
            {
              id: "alert-auth",
              kind: "auth_required",
              severity: "info",
              badge: "同济统一认证",
              title: "连接同济统一身份认证以同步个人校务",
              summary: "只读拉取课表、作业与一卡通，不在服务端存储隐私数据。",
              command_preview: "$ tongji login --site jw --json",
              primary_action_label: "立即认证",
              primary_action_route: "/auth",
              secondary_action_label: "查看官方源",
              official_url: "https://1.tongji.edu.cn",
              created_at: "2026-04-08T09:15:00Z",
            },
          ]),
      {
        id: "alert-br09-lecture",
        kind: "pending_change",
        severity: "warning",
        badge: "BR-09 核实",
        title: "周五人工智能前沿学术讲座",
        summary: "公告存在待审变更，地点待核实（已隐藏未复核地点）。",
        command_preview: "BR-09 guard: pending_fields=[location]",
        primary_action_label: "确认核实",
        primary_action_route: "/workbench",
        secondary_action_label: "查看官方源",
        official_url: "https://news.tongji.edu.cn/lectures/1",
        created_at: "2026-04-08T09:10:00Z",
      },
    ],
    recent_sessions: authenticated
      ? [
          {
            conversation_id: "00000000-0000-4000-8000-000000000101",
            title: "周五讲座时间与校车查询",
            scene_filter: "lecture",
            turn_count: 2,
            last_result_type: "partial_pending_change",
            updated_at: "2026-04-08T09:12:00Z",
          },
        ]
      : [],
    pulse_items: [
      {
        id: "pulse-1",
        category: "notice",
        title: "周五人工智能前沿学术讲座",
        subtitle: "时间周五 14:00 · 地点待核实",
        status_badge: "BR-09 待核实",
        level: "warning",
        ask_prompt: "周五人工智能前沿学术讲座最新时间和地点是什么？",
        official_url: "https://news.tongji.edu.cn/lectures/1",
      },
      {
        id: "pulse-2",
        category: "life",
        title: "四平 ↔ 嘉定校园班车时刻",
        subtitle: "工作日整点与半点发车",
        status_badge: "实时",
        level: "ok",
        ask_prompt: "四平到嘉定校车下一班几点？",
        official_url: "https://1.tongji.edu.cn",
      },
    ],
  };
}

function makeTestRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/workbench", component: HudWorkbenchView },
      { path: "/admin", component: { template: "<div>admin</div>" } },
      { path: "/organizer", component: { template: "<div>organizer</div>" } },
    ],
  });
}

describe("HudWorkbenchView — Pixel-Authentic Agent HUD 3-Pane Local Workbench", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
    useCommandPalette().resetForTests();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders 3 panes on unauthenticated snapshot with 0 401 calls, 5 vital rings, BR-09 & IAM cards, and SVG timeline", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/hud/snapshot")) {
        return jsonResponse(makeSnapshot(false));
      }
      return jsonResponse({ detail: "Unexpected endpoint" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = makeTestRouter();
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    // 1. Only public /api/v1/hud/snapshot fetched — zero unauthenticated 401-prone calls
    const calledUrls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(calledUrls).toEqual(["/api/v1/hud/snapshot"]);

    // 2. All 3 panes present
    expect(wrapper.find("[data-testid='hud-left-rail']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='hud-domain-tree']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='hud-branch-timeline']").exists()).toBe(true);

    // 3. 5 circular SVG Vital Rings in rail
    expect(wrapper.findAll("[data-testid='rail-vital-ring']")).toHaveLength(5);

    // 4. BR-09 & Tongji IAM action cards rendered in center stream
    const actionCards = wrapper.findAll("[data-testid='hud-action-stream-card']");
    expect(actionCards).toHaveLength(2);
    expect(wrapper.text()).toContain("同济统一认证");
    expect(wrapper.text()).toContain("BR-09 核实");
    expect(wrapper.text()).toContain("$ tongji login --site jw --json");

    // 5. Branching SVG timeline rendered with paths and baseline nodes
    const timeline = wrapper.find("[data-testid='timeline-svg-graph']");
    expect(timeline.exists()).toBe(true);
    expect(timeline.find("svg").exists()).toBe(true);
    expect(timeline.findAll("svg path").length).toBeGreaterThanOrEqual(2);
    expect(timeline.findAll("[data-testid='timeline-node-row']").length).toBe(3);

    // Clicking primary CTA on auth card opens Tongji Auth modal
    const authCardBtn = actionCards[0]?.find("[data-testid='action-card-primary-btn']");
    await authCardBtn?.trigger("click");
    expect(useAuthStore().authModalOpen.value).toBe(true);

    wrapper.unmount();
  });

  it("switches center stage cleanly when selecting sidebar domain items and returns to assistant stream", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/hud/snapshot")) {
        return jsonResponse(makeSnapshot(false));
      }
      if (url.includes("/api/v1/campus-services/life/shuttle")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T09:15:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: { next_buses: [], shuttle_lines: [], degraded_notice: null },
        });
      }
      if (url.includes("/api/v1/campus-services/life/rooms")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T09:15:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: { query: "", buildings: [], rooms: [] },
        });
      }
      if (url.includes("/api/v1/campus-services/life/sports")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T09:15:00Z",
          official_portal_url: "https://1.tongji.edu.cn",
          data: { semester_label: "2026春", venues: [] },
        });
      }
      return jsonResponse([], 200);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = makeTestRouter();
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    // Select 选课探索 -> mounts CourseDecisionExplorer
    await wrapper.find("[data-testid='tree-item-courses']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='workbench-embedded-domain']").exists()).toBe(true);
    expect(wrapper.text()).toContain("YourTJ 学生社区提示");

    // Select 校园生活 -> mounts CampusLifeQuickCards
    await wrapper.find("[data-testid='tree-item-life']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='life-card-shuttle']").exists()).toBe(true);

    // Select 课表矩阵 (unauthenticated -> shows login CTA without firing /week-digest!)
    await wrapper.find("[data-testid='tree-item-timetable']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='timetable-unauth-gate']").exists()).toBe(true);

    // Return to Assistant stream
    await wrapper.find("[data-testid='back-to-assistant-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='workbench-composer-input']").exists()).toBe(true);

    // Right inspector: switch to 脉搏 tab
    await wrapper.find("[data-testid='inspector-tab-pulse']").trigger("click");
    expect(wrapper.findAll("[data-testid='inspector-pulse-card']")).toHaveLength(2);

    wrapper.unmount();
  });

  it("streams an authenticated SSE turn rendering user bubble, +confirmed/-pending counters, branching SVG nodes, and citations", async () => {
    const rawUserId = "00000000-0000-4000-8000-000000000001";
    expect(isUserId(rawUserId)).toBe(true);
    if (isUserId(rawUserId)) {
      useAuthStore().authStatus.value = {
        appAuthenticated: true,
        user: { userId: rawUserId, displayName: "四平路同学", roles: ["user", "kb_admin"] },
        cliInstalled: true,
        sites: { jw: "authenticated", canvas: "authenticated", space: "ok", card: "authenticated" },
        checkedAt: "2026-04-08T09:15:00Z",
      };
    }

    const convId = "00000000-0000-4000-8000-000000000201";
    const turnId = "00000000-0000-4000-8000-000000000301";
    const answerId = "00000000-0000-4000-8000-000000000401";
    const chunkId = "00000000-0000-4000-8000-000000000501";

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/hud/snapshot")) {
        return jsonResponse(makeSnapshot(true));
      }
      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        return jsonResponse({
          conversation_id: convId,
          scene_filter: null,
          created_at: "2026-04-08T09:20:00Z",
          turn_count: 0,
        });
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`) && method === "POST") {
        return sseResponse([
          { event: "turn.started", data: { turn_id: turnId } },
          {
            event: "tool.executed",
            data: {
              traces: [
                {
                  tool_name: "calendar week",
                  source_kind: "official_tongji",
                  status: "ok",
                  summary_text: "当前为 2025-2026 学年第二学期第 8 教学周",
                  official_url: "https://1.tongji.edu.cn",
                  fetched_at: "2026-04-08T09:20:01Z",
                },
              ],
            },
          },
          { event: "evidence.retrieved", data: { count: 1 } },
          { event: "answer.delta", data: { delta: "周五学术讲座时间为 14:00，地点存在待审变更请核对原公告。" } },
          {
            event: "turn.completed",
            data: {
              turn_id: turnId,
              answer_id: answerId,
              result_type: "partial_pending_change",
              answer_text: "周五学术讲座时间为 14:00，地点存在待审变更请核对原公告。",
              confirmed_facts: [
                { fact_key: "time", statement: "讲座时间已核实为本周五 14:00。" },
              ],
              unconfirmed_items: [],
              pending_notices: [
                {
                  field: "location",
                  notice: "公告有更新，地点待核实。",
                  source_url: "https://news.tongji.edu.cn/lectures/1",
                },
              ],
              expired_notices: [],
              citations: [
                {
                  fact_key: "time",
                  chunk_id: chunkId,
                  source_title: "周五人工智能前沿学术讲座通知",
                  publisher_unit: "教务处",
                  published_at: "2026-04-07T10:00:00Z",
                  valid_until: null,
                  excerpt: "讲座定于本周五 14:00 举行，具体会场以最新通知为准。",
                  source_url: "https://news.tongji.edu.cn/lectures/1",
                  source_locator: "第 1 段",
                  source_status: "pending_change",
                },
              ],
              tool_traces: [
                {
                  tool_name: "calendar week",
                  source_kind: "official_tongji",
                  status: "ok",
                  summary_text: "当前为 2025-2026 学年第二学期第 8 教学周",
                  official_url: "https://1.tongji.edu.cn",
                  fetched_at: "2026-04-08T09:20:01Z",
                },
              ],
              pii_sanitized_warning: false,
              repair_count: 0,
              timing_ms: { app_processing_ms: 12, llm_wait_ms: 45, end_to_end_ms: 57 },
            },
          },
        ]);
      }
      return jsonResponse({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = makeTestRouter();
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    // Send a question via bottom Agent HUD composer
    const textarea = wrapper.find("[data-testid='workbench-composer-input']");
    await textarea.setValue("周五学术讲座几点、在哪举行？");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    // 1. User bubble rendered
    const userBubble = wrapper.find("[data-testid='workbench-user-bubble']");
    expect(userBubble.exists()).toBe(true);
    expect(userBubble.text()).toContain("周五学术讲座几点、在哪举行？");

    // 2. Assistant card renders +1 已核实 / -1 待核实 counters and tool trace
    expect(wrapper.find("[data-testid='confirmed-counter']").text()).toContain("+1 已核实");
    expect(wrapper.find("[data-testid='pending-counter']").text()).toContain("-1 待核实");
    expect(wrapper.text()).toContain("calendar week");
    expect(wrapper.text()).toContain("57ms");

    // 3. Branching SVG timeline shows turn spine + tool + RRF + BR-09 guard nodes
    const timelineText = wrapper.find("[data-testid='timeline-svg-graph']").text();
    expect(timelineText).toContain("tongji-cli · calendar week");
    expect(timelineText).toContain("RRF 混合检索召回");
    expect(timelineText).toContain("BR-09 变更字段保护触发");
    expect(wrapper.findAll("[data-testid='timeline-svg-graph'] svg path").length).toBeGreaterThanOrEqual(3);

    // 4. Right inspector Citations tab displays verified citation & BR-09 notice
    await wrapper.find("[data-testid='inspector-tab-citations']").trigger("click");
    const citationCards = wrapper.findAll("[data-testid='inspector-citation-card']");
    expect(citationCards).toHaveLength(1);
    expect(citationCards[0]?.text()).toContain("周五人工智能前沿学术讲座通知");
    expect(wrapper.find("[data-testid='inspector-citations-panel']").text()).toContain(
      "公告有更新，地点待核实",
    );

    wrapper.unmount();
  });
});
