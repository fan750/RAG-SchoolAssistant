import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useStudentPrefs } from "../src/api/studentBoard";
import { useAuthStore } from "../src/composables/useAuthStore";
import { isUserId } from "../src/types/domain";
import HudWorkbenchView from "../src/views/HudWorkbenchView.vue";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function sseResponse(
  events: readonly { readonly event: string; readonly data: unknown }[],
): Response {
  const payload =
    events
      .map((item) => `event: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`)
      .join("") + "\n";
  return new Response(payload, {
    status: 200,
    headers: { "Content-Type": "text/event-stream" },
  });
}

interface MockBoardOptions {
  readonly authenticated: boolean;
  readonly demo?: boolean;
  readonly week?: "this" | "next";
  readonly dormBound?: boolean;
}

function makeStudentBoardPayload(opts: MockBoardOptions) {
  const week = opts.week ?? "this";
  const isDemo = opts.demo === true;
  const hasData = opts.authenticated || isDemo;
  const dormBound = opts.dormBound === true || isDemo;

  if (!hasData) {
    return {
      generated_at: "2026-04-08T10:15:00Z",
      is_demo_data: false,
      auth_state: {
        authenticated: false,
        tongji_connected: false,
        user_name: null,
        sites: { jw: "login_required", canvas: "login_required", card: "login_required", space: "ok" },
      },
      current_or_next_class: {
        state: "auth_required",
        course_name: "点击登录同济认证",
        status_label: "未登录",
        time_range: "同步课表与 Canvas",
        room: "",
        section_label: "",
        campus: "",
        progress_percent: 0,
      },
      week_timetable: {
        semester_label: "2025-2026学年第二学期",
        week_number: 15,
        week_mode: week,
        today_weekday: 3,
        courses: [],
      },
      canvas_todos: {
        status: "login_required",
        total_pending: 0,
        overdue_count: 0,
        official_url: "https://canvas.tongji.edu.cn/",
        items: [],
      },
      card_balance: {
        status: "login_required",
        balance_text: "--",
        subtitle: "登录后同步余额",
        official_url: "https://yikatong.tongji.edu.cn/",
      },
      dorm_balance: dormBound
        ? {
            status: "ok",
            electricity_text: "电 48.2 度",
            water_text: "水 9.4 吨",
            room_label: "嘉定 友园8号楼 422",
            notice: null,
          }
        : {
            status: "unconfigured",
            electricity_text: "--",
            water_text: "--",
            room_label: "未绑定寝室",
            notice: "前往设置绑定寝室查水电",
          },
      yourtj_hot: {
        status: "ok",
        official_url: "https://f.yourtj.de/?sort=hot",
        items: [
          {
            id: "hot-101",
            title: "2026 春季学期跨校区选课与班车时刻整理",
            category: "选课攻略",
            author: "tj_helper",
            reply_count: 42,
            view_count: 1650,
            like_count: 88,
            url: "https://f.yourtj.de/d/101",
          },
        ],
      },
    };
  }

  const isThisWeek = week === "this";

  return {
    generated_at: "2026-04-08T10:15:00Z",
    is_demo_data: isDemo,
    auth_state: {
      authenticated: opts.authenticated,
      tongji_connected: opts.authenticated,
      user_name: isDemo ? "演示同学" : "嘉定同学",
      sites: { jw: "authenticated", canvas: "authenticated", card: "authenticated", space: "ok" },
    },
    current_or_next_class: isThisWeek
      ? {
          state: "in_progress",
          course_name: "数据结构与算法",
          status_label: "正在上课",
          time_range: "10:00 - 11:35",
          room: "济事楼 430",
          section_label: "3-4节",
          campus: "嘉定",
          progress_percent: 65,
        }
      : {
          state: "upcoming",
          course_name: "操作系统原理",
          status_label: "下节 08:00",
          time_range: "08:00 - 09:35",
          room: "博楼 B204",
          section_label: "1-2节",
          campus: "嘉定",
          progress_percent: 0,
        },
    week_timetable: {
      semester_label: "2025-2026学年第二学期",
      week_number: isThisWeek ? 15 : 16,
      week_mode: week,
      today_weekday: 3,
      courses: [
        {
          id: "c-mon-1",
          course_name: "操作系统原理",
          short_name: "操作系统",
          teacher: "张伟",
          room: "博楼 B204",
          campus: "嘉定",
          weekday: 1,
          start_section: 1,
          end_section: 2,
          time_range: "08:00 - 09:35",
          is_current: false,
          is_next: !isThisWeek,
        },
        {
          id: "c-wed-3",
          course_name: "数据结构与算法",
          short_name: "数据结构",
          teacher: "王磊",
          room: "济事楼 430",
          campus: "嘉定",
          weekday: 3,
          start_section: 3,
          end_section: 4,
          time_range: "10:00 - 11:35",
          is_current: isThisWeek,
          is_next: false,
        },
        {
          id: "c-wed-7",
          course_name: "计算机网络",
          short_name: "计网",
          teacher: "陈明",
          room: "通达馆 103",
          campus: "嘉定",
          weekday: 3,
          start_section: 7,
          end_section: 8,
          time_range: "15:25 - 17:00",
          is_current: false,
          is_next: isThisWeek,
        },
        {
          id: "c-thu-9",
          course_name: "人工智能前沿讲座",
          short_name: "AI前沿",
          teacher: "周航",
          room: "南楼 211",
          campus: "四平",
          weekday: 4,
          start_section: 9,
          end_section: 11,
          time_range: "18:30 - 21:05",
          is_current: false,
          is_next: false,
        },
      ],
    },
    canvas_todos: {
      status: "ok",
      total_pending: 4,
      overdue_count: 1,
      official_url: "https://canvas.tongji.edu.cn/",
      items: [
        {
          id: "todo-1",
          title: "红黑树与B+树性能实验",
          course_name: "数据结构与算法",
          due_at: "2026-04-08T23:59:00Z",
          due_label: "今天 23:59",
          urgency: "critical",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/1/assignments/11",
        },
        {
          id: "todo-2",
          title: "虚拟内存页表管理 Lab 3",
          course_name: "操作系统原理",
          due_at: "2026-04-09T20:00:00Z",
          due_label: "明天",
          urgency: "high",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/2/assignments/22",
        },
        {
          id: "todo-3",
          title: "Wireshark TCP 拥塞控制抓包分析",
          course_name: "计算机网络",
          due_at: "2026-04-11T23:59:00Z",
          due_label: "3天后",
          urgency: "medium",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/3/assignments/33",
        },
        {
          id: "todo-4",
          title: "链表复杂度课前小测 Quiz 2",
          course_name: "数据结构与算法",
          due_at: "2026-04-07T23:59:00Z",
          due_label: "已逾期 1 天",
          urgency: "critical",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/1/assignments/10",
        },
      ],
    },
    card_balance: {
      status: "ok",
      balance_text: "86.50",
      subtitle: "校园一卡通 · 正常",
      official_url: "https://yikatong.tongji.edu.cn/",
    },
    dorm_balance: dormBound
      ? {
          status: "ok",
          electricity_text: "48.2 度",
          water_text: "9.4 吨",
          room_label: "嘉定 友园8号楼 422",
          notice: null,
        }
      : {
          status: "unconfigured",
          electricity_text: "--",
          water_text: "--",
          room_label: "未绑定寝室",
          notice: "前往设置绑定寝室查水电",
        },
    yourtj_hot: {
      status: "ok",
      official_url: "https://f.yourtj.de/?sort=hot",
      items: [
        {
          id: "hot-201",
          title: "数据结构王磊老师给分与期末复习经验分享",
          category: "评课社区",
          author: "jiading_cs",
          reply_count: 58,
          view_count: 2410,
          like_count: 112,
          url: "https://f.yourtj.de/d/201",
        },
        {
          id: "hot-202",
          title: "嘉定校区图书馆插座分布与自习室推荐",
          category: "校园生活",
          author: "lib_regular",
          reply_count: 27,
          view_count: 1190,
          like_count: 64,
          url: "https://f.yourtj.de/d/202",
        },
      ],
    },
  };
}

function makeTestRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/workbench", component: HudWorkbenchView },
      { path: "/settings", component: { template: "<div data-testid='settings-page'>settings</div>" } },
    ],
  });
}

function seedAuthenticatedUser(): void {
  const rawUserId = "00000000-0000-4000-8000-000000000001";
  if (!isUserId(rawUserId)) {
    throw new Error("Invalid test UserId");
  }
  useAuthStore().authStatus.value = {
    appAuthenticated: true,
    user: {
      userId: rawUserId,
      displayName: "嘉定同学",
      roles: ["user"],
    },
    cliInstalled: true,
    sites: { jw: "authenticated", canvas: "authenticated", space: "ok", card: "authenticated" },
    checkedAt: "2026-04-08T10:15:00Z",
  };
}

describe("HudWorkbenchView — State 3 Student-First Full Window Workspace", () => {
  beforeEach(() => {
    useAuthStore().resetForTests();
    const prefs = useStudentPrefs();
    prefs.clearDormBinding();
    prefs.setDemoMode(false);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    useAuthStore().resetForTests();
    const prefs = useStudentPrefs();
    prefs.clearDormBinding();
    prefs.setDemoMode(false);
  });

  it("renders sleek unauthenticated top CTA strip, zero governance card spam, 1-click /settings dorm bind navigation, and instant Demo Mode preview", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/hud/student-board")) {
        const isDemo = url.includes("demo=true");
        return jsonResponse(makeStudentBoardPayload({ authenticated: false, demo: isDemo }));
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    const router = makeTestRouter();
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    // Only student-board endpoint called; zero 401-prone conversation calls and zero BR-09 spam
    const initialCalls = fetchMock.mock.calls.map((c) => String(c[0]));
    expect(initialCalls).toEqual(["/api/v1/hud/student-board?week=this"]);
    expect(wrapper.text()).not.toContain("br09.guard");
    expect(wrapper.text()).not.toContain("$ tongji login");
    expect(wrapper.find("[data-testid='hud-action-stream-card']").exists()).toBe(false);

    // Compact unauthenticated CTA strip renders both One-Click SSO button and Demo Mode toggle
    expect(wrapper.find("[data-testid='unauth-action-strip']").exists()).toBe(true);
    await wrapper.find("[data-testid='oneclick-login-btn']").trigger("click");
    expect(useAuthStore().authModalOpen.value).toBe(true);
    useAuthStore().closeAuthModal();

    // Unbound dorm card renders 1-click "去设置绑定寝室 →" button navigating to /settings
    const bindBtn = wrapper.find("[data-testid='hero-dorm-bind-btn']");
    expect(bindBtn.exists()).toBe(true);
    expect(bindBtn.text()).toContain("去设置绑定寝室 →");
    await bindBtn.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/settings");

    // Navigate back to /workbench and enable Demo Mode preview
    await router.push("/workbench");
    await flushPromises();

    await wrapper.find("[data-testid='demo-mode-toggle-btn']").trigger("click");
    await flushPromises();

    expect(useStudentPrefs().prefs.value.demoMode).toBe(true);
    expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("demo=true"))).toBe(true);
    expect(wrapper.find("[data-testid='demo-active-strip']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='hero-class-name']").text()).toBe("数据结构与算法");
    expect(wrapper.find("[data-testid='hero-canvas-count']").text()).toBe("4 项待办");
    expect(wrapper.find("[data-testid='hero-card-balance-value']").text()).toBe("¥ 86.50");
    expect(wrapper.find("[data-testid='hero-dorm-balances']").text()).toContain("电 48.2 度");
    expect(wrapper.find("[data-testid='hero-dorm-balances']").text()).toContain("水 9.4 吨");

    wrapper.unmount();
  });

  it("renders 4-card Hero Strip, interactive Weekly Timetable 本周/下周 switcher & course AI popover, filterable Canvas To-Dos, and YourTJ Hot + <1ms SWR course search", async () => {
    seedAuthenticatedUser();
    useStudentPrefs().setDormBinding("嘉定校区", "友园8号楼", "4层", "422");

    let exploreNetworkCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/hud/student-board")) {
        const week = url.includes("week=next") ? "next" : "this";
        return jsonResponse(
          makeStudentBoardPayload({
            authenticated: true,
            week,
            dormBound: true,
          }),
        );
      }
      if (url.includes("/api/v1/campus-services/courses/explore")) {
        exploreNetworkCalls += 1;
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T10:15:00Z",
          official_portal_url: "https://f.yourtj.de",
          data: {
            query: "数据结构",
            community_notice: "YourTJ 选课社区参考",
            courses: [
              {
                id: "course-ds-1",
                title: "数据结构与算法",
                code: "CS102",
                teacher: "王磊",
                department: "计算机科学与技术学院",
                credits: 4,
                rating: 4.7,
                rating_label: "4.7 分",
                review_count: 63,
                campus: "嘉定",
                summary: "实验设计扎实，期末按平时代码与卷面综合给分。",
                tags: ["硬核", "收获大"],
                url: "https://f.yourtj.de/course/ds",
              },
            ],
            pk_sections: [],
          },
        });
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

    // 1. Dorm prefs passed cleanly to student-board request
    const firstUrl = String(fetchMock.mock.calls[0]?.[0] ?? "");
    expect(firstUrl).toContain("week=this");
    expect(firstUrl).toContain("dorm_room=422");

    // 2. Top Hero Summary Strip (4 cards, flat borderless HeroUI native tonal fills)
    const heroClass = wrapper.find("[data-testid='hero-card-class']");
    expect(heroClass.attributes("data-class-state")).toBe("in_progress");
    expect(heroClass.classes().join(" ")).toContain("bg-success-soft");
    expect(heroClass.classes()).not.toContain("border");
    expect(wrapper.find("[data-testid='hero-class-name']").text()).toBe("数据结构与算法");
    expect(wrapper.find("[data-testid='hero-class-status']").text()).toContain("正在上课");
    expect(wrapper.find("[data-testid='hero-class-campus']").text()).toBe("嘉定");
    expect(wrapper.find("[data-testid='hero-class-progress']").attributes("style")).toContain(
      "width: 65%",
    );

    expect(wrapper.find("[data-testid='hero-canvas-count']").text()).toBe("4 项待办");
    expect(wrapper.find("[data-testid='hero-canvas-overdue']").text()).toBe("1 项已逾期");
    expect(wrapper.find("[data-testid='hero-canvas-link']").attributes("href")).toBe(
      "https://canvas.tongji.edu.cn/",
    );

    expect(wrapper.find("[data-testid='hero-card-balance-value']").text()).toBe("¥ 86.50");
    expect(wrapper.find("[data-testid='hero-card-status']").text()).toBe("已同步");

    expect(wrapper.find("[data-testid='hero-dorm-balances']").text()).toContain("电 48.2 度");
    expect(wrapper.find("[data-testid='hero-dorm-balances']").text()).toContain("水 9.4 吨");
    expect(wrapper.find("[data-testid='hero-dorm-room-label']").text()).toBe(
      "嘉定 友园8号楼 422",
    );

    // 3. Weekly Timetable Matrix: exact per-section CSS grid (1..11), today highlighted, ongoing & next classes
    expect(
      wrapper.find("[data-testid='timetable-day-header-3']").attributes("data-today"),
    ).toBe("true");
    expect(wrapper.find("[data-testid='timetable-section-row-1']").text()).toContain("第1节");
    expect(wrapper.find("[data-testid='timetable-section-row-11']").text()).toContain("第11节");

    const courseCards = wrapper.findAll("[data-testid='timetable-course-card']");
    expect(courseCards).toHaveLength(4);
    const ongoingCard = courseCards.find((c) => c.attributes("data-current") === "true");
    const nextCard = courseCards.find((c) => c.attributes("data-next") === "true");
    expect(ongoingCard?.text()).toContain("数据结构与算法");
    expect(ongoingCard?.text()).toContain("济事楼 430");
    expect(ongoingCard?.text()).toContain("嘉定");
    expect(ongoingCard?.attributes("data-start-section")).toBe("3");
    expect(ongoingCard?.attributes("data-end-section")).toBe("4");
    expect(nextCard?.text()).toContain("计算机网络");
    expect(nextCard?.classes().join(" ")).toContain("bg-accent-soft");
    expect(nextCard?.classes()).not.toContain("border");
    // 9-11 evening course renders once across exact rows 9..11 (grid-row: 9 / 12).
    const eveningCard = courseCards.find((c) => c.text().includes("人工智能前沿讲座"));
    expect(eveningCard?.attributes("data-start-section")).toBe("9");
    expect(eveningCard?.attributes("data-end-section")).toBe("11");
    expect(eveningCard?.element.parentElement?.getAttribute("style")).toContain(
      "grid-row: 9 / 12",
    );

    // Clicking a course opens popover with "让 AI 查这门课评价/作业"
    await ongoingCard?.trigger("click");
    const popover = wrapper.find("[data-testid='timetable-course-popover']");
    expect(popover.exists()).toBe(true);
    expect(popover.text()).toContain("让 AI 查这门课评价/作业");
    await wrapper.find("[data-testid='course-ask-ai-btn']").trigger("click");
    await flushPromises();

    const composerEl = wrapper.find("[data-testid='workbench-composer-input']").element;
    expect(composerEl instanceof HTMLTextAreaElement ? composerEl.value : "").toContain(
      "数据结构与算法",
    );

    // Switch timetable to 下周 -> fetches week=next and updates Hero Card 1 to #0a84ff upcoming class
    await wrapper.find("[data-testid='timetable-week-next']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='hero-card-class']").attributes("data-class-state")).toBe(
      "upcoming",
    );
    expect(wrapper.find("[data-testid='hero-class-name']").text()).toBe("操作系统原理");
    expect(wrapper.find("[data-testid='hero-class-status']").text()).toContain("下节 08:00");
    expect(wrapper.find("[data-testid='timetable-semester-label']").text()).toContain("第 16 周");

    // 4. Canvas 待办清单 filtering (全部 4 / 即将截止 3 / 已逾期 1) & 1-click "问助手" prefill
    expect(wrapper.findAll("[data-testid='canvas-todo-item']")).toHaveLength(4);

    await wrapper.find("[data-testid='canvas-filter-upcoming']").trigger("click");
    expect(wrapper.findAll("[data-testid='canvas-todo-item']")).toHaveLength(3);

    await wrapper.find("[data-testid='canvas-filter-overdue']").trigger("click");
    const overdueTodos = wrapper.findAll("[data-testid='canvas-todo-item']");
    expect(overdueTodos).toHaveLength(1);
    expect(overdueTodos[0]?.text()).toContain("链表复杂度课前小测 Quiz 2");

    await overdueTodos[0]?.find("[data-testid='canvas-todo-ask-btn']").trigger("click");
    await flushPromises();
    const composerAfterTodo = wrapper.find("[data-testid='workbench-composer-input']").element;
    expect(
      composerAfterTodo instanceof HTMLTextAreaElement ? composerAfterTodo.value : "",
    ).toContain("链表复杂度课前小测 Quiz 2");

    // 5. YourTJ Hot Topics & Inline Quick Course-Rating Search with < 1 ms SWR cache
    const hotItems = wrapper.findAll("[data-testid='yourtj-hot-item']");
    expect(hotItems).toHaveLength(2);
    expect(hotItems[0]?.text()).toContain("数据结构王磊老师给分与期末复习经验分享");
    expect(hotItems[0]?.text()).toContain("评课社区");
    expect(hotItems[0]?.attributes("href")).toBe("https://f.yourtj.de/d/201");

    const courseSearchInput = wrapper.find("[data-testid='yourtj-course-search-input']");
    await courseSearchInput.setValue("数据结构");
    await courseSearchInput.trigger("submit");
    await flushPromises();

    expect(exploreNetworkCalls).toBe(1);
    const resultCards = wrapper.findAll("[data-testid='yourtj-course-result-card']");
    expect(resultCards).toHaveLength(1);
    expect(resultCards[0]?.text()).toContain("数据结构与算法");
    expect(resultCards[0]?.text()).toContain("4.7 分");
    expect(resultCards[0]?.text()).toContain("63 条社区评价");

    // Second search for "数据结构" hits SWR cache (< 1 ms · SWR) instantly
    await wrapper.find("[data-testid='yourtj-course-search-btn']").trigger("click");
    expect(wrapper.find("[data-testid='yourtj-search-latency']").text()).toContain("< 1 ms");
    await flushPromises();

    // 6. View-mode pills isolate sections cleanly
    await wrapper.find("[data-testid='view-mode-canvas']").trigger("click");
    expect(wrapper.find("[data-testid='weekly-timetable-section']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='canvas-todos-section']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='yourtj-section']").exists()).toBe(false);

    await wrapper.find("[data-testid='view-mode-overview']").trigger("click");
    expect(wrapper.find("[data-testid='weekly-timetable-section']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='yourtj-section']").exists()).toBe(true);

    wrapper.unmount();
  });

  it("streams multi-turn SSE answers in the collapsible right docked AI Assistant pane with #0a84ff user pills, borderless prose, and expandable citation disclosure", async () => {
    seedAuthenticatedUser();

    const convId = "00000000-0000-4000-8000-000000000201";
    const turnId1 = "00000000-0000-4000-8000-000000000301";
    const answerId1 = "00000000-0000-4000-8000-000000000401";
    const turnId2 = "00000000-0000-4000-8000-000000000302";
    const answerId2 = "00000000-0000-4000-8000-000000000402";
    const chunkId = "00000000-0000-4000-8000-000000000501";

    let turnCallCount = 0;
    const capturedCliFlags: boolean[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/hud/student-board")) {
        return jsonResponse(makeStudentBoardPayload({ authenticated: true, dormBound: true }));
      }
      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        return jsonResponse({
          conversation_id: convId,
          scene_filter: null,
          created_at: "2026-04-08T10:20:00Z",
          turn_count: 0,
        });
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`) && method === "POST") {
        turnCallCount += 1;
        if (typeof init?.body === "string") {
          const parsedBody: unknown = JSON.parse(init.body);
          if (
            typeof parsedBody === "object" &&
            parsedBody !== null &&
            "use_tongji_cli" in parsedBody &&
            typeof parsedBody.use_tongji_cli === "boolean"
          ) {
            capturedCliFlags.push(parsedBody.use_tongji_cli);
          }
        }

        if (turnCallCount === 1) {
          return sseResponse([
            { event: "turn.started", data: { turn_id: turnId1 } },
            {
              event: "answer.delta",
              data: { delta: "四平路与嘉定校区图书馆每日开放时间为 08:00-22:30。" },
            },
            {
              event: "turn.completed",
              data: {
                turn_id: turnId1,
                answer_id: answerId1,
                result_type: "complete",
                answer_text: "四平路与嘉定校区图书馆每日开放时间为 08:00-22:30。",
                confirmed_facts: [
                  { fact_key: "hours", statement: "每日开放时间为 08:00-22:30。" },
                ],
                unconfirmed_items: [],
                pending_notices: [],
                expired_notices: [],
                citations: [
                  {
                    fact_key: "hours",
                    chunk_id: chunkId,
                    source_title: "同济大学图书馆开放时间公告",
                    publisher_unit: "图书馆",
                    published_at: "2026-04-01T08:00:00Z",
                    valid_until: null,
                    excerpt: "四平总馆与嘉定分馆每日 08:00-22:30 开馆。",
                    source_url: "https://lib.tongji.edu.cn/hours",
                    source_locator: "第 1 条",
                    source_status: "published",
                  },
                ],
                tool_traces: [],
                pii_sanitized_warning: false,
                repair_count: 0,
                timing_ms: { app_processing_ms: 1.2, llm_wait_ms: 0.8, end_to_end_ms: 2 },
              },
            },
          ]);
        }

        return sseResponse([
          { event: "turn.started", data: { turn_id: turnId2 } },
          {
            event: "tool.executed",
            data: {
              traces: [
                {
                  tool_name: "life.shuttle",
                  source_kind: "official_tongji",
                  status: "ok",
                  summary_text: "四平至嘉定下一班校车 13:30 发车",
                  official_url: "https://1.tongji.edu.cn",
                  fetched_at: "2026-04-08T10:21:00Z",
                },
              ],
            },
          },
          {
            event: "turn.completed",
            data: {
              turn_id: turnId2,
              answer_id: answerId2,
              result_type: "complete",
              answer_text: "四平到嘉定下一班校车将于 13:30 在大礼堂东侧发车。",
              confirmed_facts: [],
              unconfirmed_items: [],
              pending_notices: [],
              expired_notices: [],
              citations: [],
              tool_traces: [
                {
                  tool_name: "life.shuttle",
                  source_kind: "official_tongji",
                  status: "ok",
                  summary_text: "四平至嘉定下一班校车 13:30 发车",
                  official_url: "https://1.tongji.edu.cn",
                  fetched_at: "2026-04-08T10:21:00Z",
                },
              ],
              pii_sanitized_warning: false,
              repair_count: 0,
              timing_ms: { app_processing_ms: 1.5, llm_wait_ms: 1.5, end_to_end_ms: 3 },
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

    // Verify docked right AI pane header, starter chips, and HeroUI rounded-[22px] composer
    const aiPane = wrapper.find("[data-testid='docked-ai-pane']");
    expect(aiPane.exists()).toBe(true);
    expect(wrapper.find("[data-testid='ai-pane-title']").text()).toBe("同济 AI 助手");
    expect(wrapper.find("[data-testid='workbench-composer-form']").classes()).toContain(
      "rounded-[22px]",
    );
    expect(wrapper.find("[data-testid='workbench-send-btn']").classes()).toContain("bg-accent");

    const starterChips = wrapper.findAll("[data-testid='ai-starter-chip']").map((n) => n.text());
    expect(starterChips).toEqual([
      "今天还有什么课和 DDL？",
      "帮我查《数据结构》选课评价",
      "图书馆几点开门？",
      "四平到嘉定班车时刻",
    ]);

    // Collapse and re-expand docked AI Assistant pane
    await wrapper.find("[data-testid='toggle-ai-pane-btn']").trigger("click");
    expect(wrapper.find("[data-testid='docked-ai-pane']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='docked-ai-collapsed']").exists()).toBe(true);

    await wrapper.find("[data-testid='toggle-ai-pane-btn']").trigger("click");
    expect(wrapper.find("[data-testid='docked-ai-pane']").exists()).toBe(true);

    // Turn 1: click starter chip "图书馆几点开门？"
    await wrapper.findAll("[data-testid='ai-starter-chip']")[2]?.trigger("click");
    await flushPromises();

    const userBubbles1 = wrapper.findAll("[data-testid='workbench-user-bubble']");
    expect(userBubbles1).toHaveLength(1);
    expect(userBubbles1[0]?.classes()).toContain("bg-accent");
    expect(userBubbles1[0]?.text()).toBe("图书馆几点开门？");

    // Borderless prose rendered once (zero duplicate fact boxes!)
    const turn1 = wrapper.findAll("[data-testid='workbench-assistant-turn']")[0];
    expect(turn1?.find("[data-testid='workbench-assistant-prose']").text()).toBe(
      "四平路与嘉定校区图书馆每日开放时间为 08:00-22:30。",
    );
    const proseMatches = turn1?.text().match(/08:00-22:30/g) ?? [];
    expect(proseMatches).toHaveLength(1);

    // Expandable citation disclosure ("1 条依据 · 2 ms")
    const disclosure1 = turn1?.find("[data-testid='citation-disclosure-toggle']");
    expect(disclosure1?.text()).toContain("1 条依据 · 2 ms");
    expect(turn1?.find("[data-testid='inline-citation-drawer']").exists()).toBe(false);
    await disclosure1?.trigger("click");
    expect(turn1?.find("[data-testid='inline-citation-card']").text()).toContain(
      "同济大学图书馆开放时间公告",
    );

    // Turn 2: toggle tongji-cli switch off, test Shift+Enter does not submit, then Enter submits follow-up
    const cliToggle = wrapper.find("[data-testid='workbench-toggle-cli']");
    expect(cliToggle.attributes("aria-checked")).toBe("true");
    await cliToggle.trigger("click");
    expect(cliToggle.attributes("aria-checked")).toBe("false");

    const composer = wrapper.find("[data-testid='workbench-composer-input']");
    await composer.setValue("四平到嘉定班车时刻");
    await composer.trigger("keydown", { key: "Enter", shiftKey: true });
    expect(turnCallCount).toBe(1);

    await composer.trigger("keydown", { key: "Enter", shiftKey: false });
    await flushPromises();

    expect(turnCallCount).toBe(2);
    expect(capturedCliFlags).toEqual([true, false]);
    expect(wrapper.findAll("[data-testid='workbench-user-bubble']")).toHaveLength(2);
    const turn2 = wrapper.findAll("[data-testid='workbench-assistant-turn']")[1];
    expect(turn2?.find("[data-testid='inline-tool-trace']").text()).toContain("life.shuttle");
    expect(turn2?.find("[data-testid='workbench-assistant-prose']").text()).toContain("13:30");

    // Click "+" new conversation button -> resets stream back to starter chips
    await wrapper.find("[data-testid='ai-new-conversation-btn']").trigger("click");
    expect(wrapper.findAll("[data-testid='workbench-user-bubble']")).toHaveLength(0);
    expect(wrapper.findAll("[data-testid='ai-starter-chip']")).toHaveLength(4);

    wrapper.unmount();
  });

  it("provides resilient offline Demo Mode preview, course-popover YourTJ lookup, unauthenticated prompt preservation, and clean refused-turn help link", async () => {
    const convId = "00000000-0000-4000-8000-000000000299";
    const turnId = "00000000-0000-4000-8000-000000000399";
    const answerId = "00000000-0000-4000-8000-000000000499";

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url.includes("/api/v1/hud/student-board")) {
        return jsonResponse({ detail: "Backend offline" }, 503);
      }
      if (url.includes("/api/v1/campus-services/courses/explore")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T10:15:00Z",
          official_portal_url: "https://f.yourtj.de",
          data: {
            query: "操作系统原理",
            community_notice: "YourTJ 社区参考",
            courses: [
              {
                id: "course-os-1",
                title: "操作系统原理",
                code: "CS201",
                teacher: "张伟",
                department: "计算机科学与技术学院",
                credits: 4,
                rating: 4.5,
                rating_label: "4.5",
                review_count: 41,
                campus: "嘉定",
                summary: "Lab 贴近真实内核机制。",
                tags: [],
                url: "https://f.yourtj.de/course/os",
              },
            ],
            pk_sections: [],
          },
        });
      }
      if (url.endsWith("/api/v1/conversations") && method === "POST") {
        return jsonResponse({
          conversation_id: convId,
          scene_filter: null,
          created_at: "2026-04-08T10:25:00Z",
          turn_count: 0,
        });
      }
      if (url.includes(`/api/v1/conversations/${convId}/turns`) && method === "POST") {
        return sseResponse([
          {
            event: "turn.completed",
            data: {
              turn_id: turnId,
              answer_id: answerId,
              result_type: "refused",
              answer_text: "未检索到已核实的校方通知依据。",
              confirmed_facts: [],
              unconfirmed_items: [],
              pending_notices: [],
              expired_notices: [],
              help_entry_url: "https://all.tongji.edu.cn/help",
              citations: [],
              tool_traces: [],
              pii_sanitized_warning: false,
              repair_count: 0,
              timing_ms: { app_processing_ms: 1, llm_wait_ms: 1, end_to_end_ms: 2 },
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

    // Turn on Demo Mode even while student-board returns 503 -> client demo fallback populates full dashboard
    await wrapper.find("[data-testid='demo-mode-toggle-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='hero-class-name']").text()).toBe("数据结构与算法");
    expect(wrapper.find("[data-testid='hero-canvas-count']").text()).toBe("4 项待办");
    expect(wrapper.find("[data-testid='hero-card-balance-value']").text()).toBe("¥ 86.50");

    // Click course card -> click "搜口碑" in course popover -> populates YourTJ course results
    const osCard = wrapper.findAll("[data-testid='timetable-course-card']")[0];
    await osCard?.trigger("click");
    await wrapper.find("[data-testid='course-search-yourtj-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='yourtj-course-results']").text()).toContain("操作系统原理");
    expect(wrapper.find("[data-testid='yourtj-course-results']").text()).toContain("4.5 分");

    // Unauthenticated send preserves draft question and opens auth modal
    const composer = wrapper.find("[data-testid='workbench-composer-input']");
    await composer.setValue("未登录草稿提问");
    await wrapper.find("[data-testid='workbench-send-btn']").trigger("click");
    await flushPromises();
    expect(useAuthStore().authModalOpen.value).toBe(true);
    expect(composer.element instanceof HTMLTextAreaElement ? composer.element.value : "").toBe(
      "未登录草稿提问",
    );

    // Authenticate and send -> refused turn renders understated inline help link without bulky governance cards
    useAuthStore().closeAuthModal();
    seedAuthenticatedUser();
    await wrapper.find("[data-testid='workbench-send-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='inline-refused-actions']").text()).toContain(
      "官方求助通道",
    );
    expect(wrapper.find("[data-testid='hud-action-stream-card']").exists()).toBe(false);

    wrapper.unmount();
  });

  it("renders a 1-3 section course as ONE continuous card spanning rows 1..3 (never split into 1-2 + 3-4)", async () => {
    const base = makeStudentBoardPayload({ authenticated: true, week: "this" });
    const boardWith1to3 = {
      ...base,
      week_timetable: {
        ...base.week_timetable,
        courses: [
          {
            id: "course-1-3-only",
            course_name: "高等数学实验",
            short_name: "高数实验",
            teacher: "李明",
            room: "博楼 201",
            campus: "嘉定",
            weekday: 1,
            start_section: 1,
            end_section: 3,
            time_range: "08:00-10:45",
            is_current: false,
            is_next: true,
          },
          {
            id: "course-4-only",
            course_name: "体育专项",
            short_name: "体育",
            teacher: "张教练",
            room: "体育馆",
            campus: "嘉定",
            weekday: 1,
            start_section: 4,
            end_section: 4,
            time_range: "10:50-11:35",
            is_current: false,
            is_next: false,
          },
        ],
      },
    };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.includes("/api/v1/hud/student-board")) {
        return jsonResponse(boardWith1to3);
      }
      return jsonResponse({ status: "ok", items: [] });
    });
    vi.stubGlobal("fetch", fetchMock);
    seedAuthenticatedUser();

    const router = makeTestRouter();
    await router.push("/workbench");
    await router.isReady();
    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();

    const cards = wrapper.findAll("[data-testid='timetable-course-card']");
    expect(cards).toHaveLength(2);
    const mathCard = cards.find((c) => c.attributes("data-course-id") === "course-1-3-only");
    expect(mathCard?.attributes("data-start-section")).toBe("1");
    expect(mathCard?.attributes("data-end-section")).toBe("3");
    expect(mathCard?.text()).toContain("1-3节");
    expect(mathCard?.element.parentElement?.getAttribute("style")).toContain("grid-row: 1 / 4");

    const peCard = cards.find((c) => c.attributes("data-course-id") === "course-4-only");
    expect(peCard?.attributes("data-start-section")).toBe("4");
    expect(peCard?.attributes("data-end-section")).toBe("4");
    expect(peCard?.element.parentElement?.getAttribute("style")).toContain("grid-row: 4 / 5");

    wrapper.unmount();
  });
});
