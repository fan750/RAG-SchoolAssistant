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
    current_or_next_class: {
      state: "in_progress",
      course_name: "数据结构与算法",
      status_label: "正在上课",
      time_range: "10:00 - 11:35",
      room: "济事楼 430",
      section_label: "3-4节",
      campus: "嘉定",
      progress_percent: isThisWeek ? 65 : 66,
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
      { path: "/portal", component: { template: "<div />" } },
      { path: "/chat", component: { template: "<div data-testid='chat-page'>chat</div>" } },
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
    vi.unstubAllGlobals();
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
    expect(fetchMock.mock.calls.map(([url]) => String(url))).toContain("/api/v1/auth/tongji/login/start");
    useAuthStore().closeAuthModal();

    // Unbound dorm card renders 1-click "绑定寝室" button navigating to /settings
    const bindBtn = wrapper.find("[data-testid='hero-dorm-bind-btn']");
    expect(bindBtn.exists()).toBe(true);
    expect(bindBtn.text()).toContain("绑定寝室");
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

  it("keeps classes in place while switching weeks, viewing assignments, and searching YourTJ reviews", async () => {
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
    const firstUrl = fetchMock.mock.calls.map(([url]) => String(url)).find((url) => url.includes("/hud/student-board"));
    expect(firstUrl).toContain("week=this");
    expect(firstUrl).toContain("dorm_room=422");

    expect(wrapper.get('[data-testid="hero-next-assignment"]').text()).toContain("红黑树与B+树性能实验");
    expect(wrapper.get('[data-testid="hero-class-room"]').text()).toBe("济事楼 430");
    const heroClass = wrapper.find("[data-testid='hero-card-class']");
    expect(heroClass.attributes("data-class-state")).toBe("in_progress");
    expect(heroClass.classes()).toContain("bg-surface");
    expect(heroClass.classes()).not.toContain("border");
    expect(wrapper.find("[data-testid='hero-class-name']").text()).toBe("数据结构与算法");
    expect(wrapper.find("[data-testid='hero-class-status']").text()).toContain("正在上课");
    expect(wrapper.find("[data-testid='hero-class-campus']").text()).toBe("嘉定");
    expect(wrapper.find("[data-testid='hero-class-progress']").attributes("style")).toContain(
      "width: 65%",
    );

    expect(wrapper.find("[data-testid='hero-canvas-count']").text()).toBe("4 项待办");
    expect(wrapper.find("[data-testid='hero-canvas-overdue']").text()).toBe("含 1 项逾期");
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

    // Docked AI Assistant pane is removed from the main workbench (lives in /chat)
    expect(wrapper.find("[data-testid='docked-ai-pane']").exists()).toBe(false);

    // 3. Weekly Timetable Matrix: exact per-section CSS grid (1..11), today highlighted, ongoing & next classes
    expect(
      wrapper.find("[data-testid='timetable-day-header-3']").attributes("data-today"),
    ).toBe("true");
    expect(wrapper.find("[data-testid='timetable-section-row-1']").text()).toContain("08:00");
    expect(wrapper.find("[data-testid='timetable-section-row-11']").text()).toContain("20:10");
    expect(wrapper.get('[data-testid="timetable-day-header-3"] time').attributes("datetime")).toBe("2026-04-08");
    expect(wrapper.get('[data-testid="timetable-day-header-3"]').attributes("aria-current")).toBe("date");

    const courseCards = wrapper.findAll("[data-testid='timetable-course-card']");
    expect(courseCards).toHaveLength(4);
    expect(wrapper.findAll(".day-heading > span").map(label => label.text())).toEqual([
      "周一", "周二", "周三", "周四", "周五", "周六", "周日",
    ]);
    expect(wrapper.get('[data-course-id="c-wed-7"] .course-title').text()).toBe("计算机网络");
    expect(wrapper.get(".week-matrix").text()).not.toContain("计网");
    const ongoingCard = courseCards.find((c) => c.attributes("data-current") === "true");
    const nextCard = courseCards.find((c) => c.attributes("data-next") === "true");
    expect(ongoingCard?.text()).toContain("数据结构与算法");
    expect(ongoingCard?.text()).toContain("济事楼 430");
    expect(wrapper.get('[data-course-id="c-mon-1"] .course-room').text()).toBe("博楼 B204");
    expect(wrapper.get('[data-course-id="c-mon-1"]').attributes("aria-label")).toContain("博楼 B204");
    const preview = wrapper.get('[data-course-id="c-mon-1"] + .course-preview');
    expect(preview.text()).toContain("操作系统原理");
    expect(preview.text()).toContain("张伟");
    expect(preview.text()).toContain("嘉定 · 博楼 B204");
    expect(preview.text()).toContain("08:00 - 09:35");
    expect(ongoingCard?.text()).toContain("嘉定");
    expect(ongoingCard?.attributes("data-start-section")).toBe("3");
    expect(ongoingCard?.attributes("data-end-section")).toBe("4");
    expect(nextCard?.text()).toContain("计算机网络");
    expect(nextCard?.classes()).toContain("course-cell");
    expect(nextCard?.classes()).not.toContain("border");
    // 9-11 evening course renders once across exact rows 9..11 (grid-row: 9 / 12).
    const eveningCard = courseCards.find((c) => c.text().includes("人工智能前沿讲座"));
    expect(eveningCard?.attributes("data-start-section")).toBe("9");
    expect(eveningCard?.attributes("data-end-section")).toBe("11");
    expect(eveningCard?.element.parentElement?.getAttribute("style")).toContain(
      "grid-row: 9 / 12",
    );

    await ongoingCard?.trigger("click");
    const popover = wrapper.get('[data-testid="timetable-course-popover"]');
    expect(popover.text()).toContain("王磊");
    expect(wrapper.get('[data-testid="weekly-timetable-section"]').text()).not.toContain("查评课");
    await wrapper.get('[data-testid="workspace-refresh-btn"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("王磊");
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("refresh=jw"))).toBe(true);
    expect(popover.find('[data-testid="course-ask-ai-btn"]').exists()).toBe(false);
    expect(popover.get('[data-testid="course-search-yourtj-btn"]').text()).toBe("查评课");
    expect(router.currentRoute.value.path).toBe("/workbench");

    await wrapper.get('[data-testid="timetable-week-next"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="timetable-course-popover"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="timetable-semester-label"]').text()).toContain("第 16 周");
    expect(wrapper.get('[data-testid="hero-class-name"]').text()).toBe("数据结构与算法");
    expect(wrapper.get('[data-testid="hero-class-progress"]').attributes("style")).toContain("width: 66%");
    expect(wrapper.find('[data-today="true"]').exists()).toBe(false);
    expect(wrapper.find('[data-current="true"]').exists()).toBe(false);
    expect(wrapper.find('[data-next="true"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="timetable-day-header-3"] time').attributes("datetime")).toBe("2026-04-15");

    expect(wrapper.findAll('[data-testid="canvas-todo-item"]')).toHaveLength(3);
    await wrapper.get('[data-testid="canvas-filter-overdue"]').trigger("click");
    const overdue = wrapper.findAll('[data-testid="canvas-todo-item"]');
    expect(overdue).toHaveLength(1);
    expect(overdue[0]?.text()).toContain("链表复杂度课前小测 Quiz 2");
    const row = wrapper.get('[data-testid="canvas-todo-item"]');
    expect(row.findAll("button")).toHaveLength(1);
    expect(row.get("a").attributes("href")).toBe("https://canvas.tongji.edu.cn/courses/1/assignments/10");
    await row.get('button[aria-label^="查看作业要求"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="context-insight"]').text()).toContain("链表复杂度课前小测 Quiz 2");
    expect(wrapper.get('[data-testid="context-insight"]').text()).toContain("还没读到作业要求");
    expect(router.currentRoute.value.path).toBe("/workbench");
    await wrapper.get('button[aria-label="关闭详情"]').trigger("click");
    expect(wrapper.get('[data-testid="canvas-filter-overdue"]').attributes("aria-pressed")).toBe("true");

    // The forum remains on screen even while reading the assignment.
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
    expect(resultCards[0]?.text()).toContain("63 评");

    // A second search keeps the cached result on screen while revalidating.
    await wrapper.find("[data-testid='yourtj-course-search-btn']").trigger("click");
    expect(wrapper.get('[data-testid="yourtj-course-results"]').text()).toContain("4.7 分");
    expect(wrapper.findAll('[data-testid="yourtj-hot-item"]')).toHaveLength(2);
    expect(exploreNetworkCalls).toBe(2);
    await flushPromises();

    wrapper.unmount();
  });

  it("clears a stale teaching week and shows the selected week until its number is known", async () => {
    const auth = useAuthStore();
    auth.setSemesterWeekPill("2025-2026学年第二学期 · 第 16 教学周");
    let ready = false;
    vi.stubGlobal("fetch", async (url: string) => {
      if (!url.includes("/hud/student-board")) return jsonResponse({}, 404);
      const week = url.includes("week=next") ? "next" : "this";
      const data = makeStudentBoardPayload({ authenticated: true, week });
      return jsonResponse(ready ? data : {
        ...data, week_timetable: { ...data.week_timetable, semester_label: "", week_number: null, courses: [] },
      });
    });
    const router = makeTestRouter();
    await router.push("/workbench");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    const label = wrapper.get('[data-testid="timetable-semester-label"]');
    expect(label.text()).toBe("本周");
    expect(auth.semesterWeekPill.value).toBe("同济校历");
    await wrapper.get('[data-testid="timetable-week-next"]').trigger("click");
    await flushPromises();
    expect(label.text()).toBe("下周");
    ready = true;
    await wrapper.get('[data-testid="timetable-week-this"]').trigger("click");
    await flushPromises();
    expect(label.text()).toBe("第 15 周");
    expect(auth.semesterWeekPill.value).toContain("15");
    await wrapper.get('[data-testid="timetable-week-next"]').trigger("click");
    await flushPromises();
    expect(label.text()).toBe("第 16 周");
    expect(auth.semesterWeekPill.value).toContain("15");
    wrapper.unmount();
  });

  it("uses the dated class to anchor a next week that spans New Year's Day", async () => {
    const board = makeStudentBoardPayload({ authenticated: true, week: "next" });
    const sundayClass = { ...board.week_timetable.courses[0], date: "2027-01-03", weekday: 7 };
    vi.stubGlobal("fetch", async (url: string) => url.includes("/hud/student-board")
      ? jsonResponse({ ...board, week_timetable: { ...board.week_timetable, courses: [sundayClass] } })
      : jsonResponse({}, 404));
    const router = makeTestRouter();
    await router.push("/workbench?week=next");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-day-header-1"] time').attributes("datetime")).toBe("2026-12-28");
    expect(wrapper.get('[data-testid="timetable-day-header-5"] time').text()).toBe("1/1");
    expect(wrapper.get('[data-testid="timetable-day-header-7"] time').attributes("datetime")).toBe("2027-01-03");
    expect(wrapper.find('[aria-current="date"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="timetable-course-card"]').attributes("aria-label")).toContain("周日");
    wrapper.unmount();
  });

  it("retains the week label and axes during a pending week switch and retires only the previous cards", async () => {
    let finishNextWeek!: (response: Response) => void;
    const nextWeek = new Promise<Response>((resolve) => { finishNextWeek = resolve; });
    vi.stubGlobal("fetch", async (url: string) => {
      if (url.includes("week=next")) return nextWeek;
      if (url.includes("/hud/student-board")) return jsonResponse(makeStudentBoardPayload({ authenticated: true }));
      return jsonResponse({}, 404);
    });
    const router = makeTestRouter();
    await router.push("/workbench");
    const wrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Transition: false, TransitionGroup: false } },
    });
    await flushPromises();
    const row = wrapper.get('[data-testid="timetable-section-row-3"]').element;
    const label = wrapper.get('[data-testid="timetable-semester-label"]').element;
    const oldCards = wrapper.get(".course-layer").element;
    await wrapper.get('[data-testid="timetable-week-next"]').trigger("click");
    expect(wrapper.get(".week-matrix").attributes("aria-busy")).toBe("true");
    expect(label.textContent).toContain("15");
    expect(wrapper.get(".course-layer").element).toBe(oldCards);
    finishNextWeek(jsonResponse(makeStudentBoardPayload({ authenticated: true, week: "next" })));
    await flushPromises();
    expect(wrapper.get(".week-matrix").attributes("aria-busy")).toBe("false");
    expect(label.textContent).toContain("16");
    expect(wrapper.get('[data-testid="timetable-section-row-3"]').element).toBe(row);
    expect(oldCards.hasAttribute("inert")).toBe(true);
    expect(wrapper.get(".course-layer:not([inert])").element).not.toBe(oldCards);
    await wrapper.get('[data-testid="canvas-filter-overdue"]').trigger("click");
    expect(wrapper.get(".canvas-content .rows:not([inert])").text()).toContain("链表复杂度");
    wrapper.unmount();
  });

  it("keeps the timetable, focus and reading positions through consecutive course and assignment changes", async () => {
    const data = makeStudentBoardPayload({ authenticated: true });
    vi.stubGlobal("fetch", async (url: string) =>
      url.includes("/hud/student-board") ? jsonResponse(data) : jsonResponse({}, 404),
    );
    const router = makeTestRouter();
    await router.push("/workbench");
    const wrapper = mount(HudWorkbenchView, { attachTo: document.body, global: { plugins: [router] } });
    await flushPromises();
    const timetable = wrapper.get('[data-testid="timetable-section-grid"]').element;
    const hero = wrapper.get('[data-testid="hero-card-class"]').element;
    const list = wrapper.get(".canvas-content .rows").element;
    list.scrollTop = 34;
    const card = wrapper.get<HTMLButtonElement>('[data-course-id="c-wed-7"]');
    await wrapper.get('[data-course-id="c-mon-1"]').trigger("click");
    card.element.focus();
    await card.trigger("click");
    expect(document.activeElement).toBe(card.element);
    expect(wrapper.get(".canvas-content").element.hasAttribute("inert")).toBe(true);
    const course = wrapper.get('[data-testid="timetable-course-popover"]').element;
    course.scrollTop = 38;
    const task = wrapper.get('[data-testid="course-assignment"]');
    await task.trigger("click", { detail: 0 });
    await flushPromises();
    expect(course.hasAttribute("inert")).toBe(true);
    expect(document.activeElement).toBe(wrapper.get('[data-testid="back-to-course"]').element);
    await wrapper.get('[data-testid="back-to-course"]').trigger("click");
    await flushPromises();
    expect(document.activeElement).toBe(task.element);
    expect(course.hasAttribute("inert")).toBe(false);
    expect(wrapper.get('[data-testid="timetable-course-popover"]').element.scrollTop).toBe(38);
    await task.trigger("keydown", { key: "Escape" });
    await flushPromises();
    expect(document.activeElement).toBe(card.element);
    expect(wrapper.get(".canvas-content").element.hasAttribute("inert")).toBe(false);
    expect(wrapper.get(".canvas-content .rows").element.scrollTop).toBe(34);
    expect(wrapper.get('[data-testid="timetable-section-grid"]').element).toBe(timetable);
    expect(wrapper.get('[data-testid="hero-card-class"]').element).toBe(hero);
    wrapper.unmount();
  });

  it("opens the exact course or assignment from the HUD without changing screens", async () => {
    seedAuthenticatedUser();
    const base = makeStudentBoardPayload({ authenticated: true });
    const requests: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      requests.push(url);
      if (url.includes("/hud/student-board")) {
        return jsonResponse({
          ...base,
          canvas_todos: {
            ...base.canvas_todos,
            items: base.canvas_todos.items.map((item) => ({ ...item, course_id: "45" })),
          },
        });
      }
      if (url === "/api/v1/insights/canvas/45/todo-2") {
        return jsonResponse({
          status: "ok", title: "虚拟内存页表管理 Lab 3", source_url: null,
          original: "作业要求：提交一份 PDF 报告。", facts: [{ label: "格式", text: "PDF" }],
        });
      }
      return jsonResponse({}, 404);
    });
    const router = makeTestRouter();
    await router.push("/workbench?course=c-wed-7");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("计算机网络");
    expect(wrapper.get('[data-course-id="c-wed-7"]').attributes("aria-pressed")).toBe("true");

    await wrapper.get('[data-testid="hero-card-sync-btn"]').trigger("click");
    await flushPromises();
    expect(requests).toContain("/api/v1/hud/student-board?week=this&refresh=card");
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("计算机网络");
    await wrapper.get('button[aria-label="关闭课程详情"]').trigger("click");
    await router.push("/workbench?course=c-wed-7");
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("计算机网络");

    await router.push("/workbench?assignment=todo-2");
    await flushPromises();
    expect(wrapper.get('[data-testid="context-insight"]').text()).toContain("PDF");
    expect(requests.filter((url) => url.includes("/insights/"))).toEqual(["/api/v1/insights/canvas/45/todo-2"]);
    expect(wrapper.get('[data-testid="yourtj-hot-item"]').text()).toContain("数据结构");
    await router.push("/workbench?canvas=overdue");
    await flushPromises();
    expect(wrapper.get('[data-testid="canvas-filter-overdue"]').attributes("aria-pressed")).toBe("true");
    await router.push("/workbench?canvas=pending");
    await flushPromises();
    expect(wrapper.find('[data-testid="context-insight"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="canvas-filter-upcoming"]').attributes("aria-pressed")).toBe("true");
    expect(requests.some((url) => url.includes("/conversations"))).toBe(false);
    wrapper.unmount();
  });

  it("opens next week's timetable directly and consumes a course link for the requested week", async () => {
    const requests: string[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      if (!url.includes("/hud/student-board")) return jsonResponse({}, 404);
      requests.push(url);
      return jsonResponse(makeStudentBoardPayload({
        authenticated: true, week: url.includes("week=next") ? "next" : "this",
      }));
    });
    const router = makeTestRouter();
    await router.push("/workbench?week=next&course=c-wed-7");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(requests).toEqual(["/api/v1/hud/student-board?week=next"]);
    expect(wrapper.get('[data-testid="timetable-semester-label"]').text()).toContain("第 16 周");
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("计算机网络");
    expect(router.currentRoute.value.fullPath).toBe("/workbench");

    await router.push("/workbench?course=c-mon-1");
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-semester-label"]').text()).toContain("第 15 周");
    expect(wrapper.get('[data-course-id="c-mon-1"]').attributes("aria-pressed")).toBe("true");
    await router.push("/workbench?week=next");
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-semester-label"]').text()).toContain("第 16 周");
    expect(wrapper.find('[data-testid="timetable-course-popover"]').exists()).toBe(false);
    expect(router.currentRoute.value.fullPath).toBe("/workbench");
    wrapper.unmount();
  });

  it("matches unsubmitted work by exact course name, then returns to the selected class", async () => {
    const base = makeStudentBoardPayload({ authenticated: true });
    const task = base.canvas_todos.items[2];
    const items = [
      { ...task, course_name: "计算机网络 42034401", course_id: "83" },
      { ...task, id: "submitted", submitted: true },
      { ...task, id: "unknown", submitted: null },
      { ...task, id: "different", course_name: "计算机网络实验 42034401" },
      { ...task, id: "level", course_name: "计算机网络 2" },
    ];
    vi.stubGlobal("fetch", async (url: string) => {
      if (url.includes("/hud/student-board")) {
        return jsonResponse({ ...base, canvas_todos: { ...base.canvas_todos, items } });
      }
      if (url === "/api/v1/insights/canvas/83/todo-3") {
        return jsonResponse({ status: "ok", title: "抓包分析", original: "交报告", facts: [{ label: "提交", text: "交报告" }] });
      }
      return jsonResponse({}, 404);
    });
    const router = makeTestRouter();
    await router.push("/workbench?course=c-wed-7");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(wrapper.findAll('[data-testid="course-assignment"]')).toHaveLength(1);
    await wrapper.get('[data-testid="course-assignment"]').trigger("click");
    await flushPromises();
    expect(wrapper.get('[data-testid="context-insight"]').text()).toContain("交报告");
    await wrapper.get('[data-testid="back-to-course"]').trigger("click");
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("计算机网络");
    expect(wrapper.get('[data-course-id="c-wed-7"]').attributes("aria-pressed")).toBe("true");
    await wrapper.get('[data-course-id="c-mon-1"]').trigger("click");
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).not.toContain("作业");
    wrapper.unmount();
  });

  it.each(["syncing", "unavailable"])("does not turn %s into no classes or zero homework", async (status) => {
    seedAuthenticatedUser();
    const base = makeStudentBoardPayload({ authenticated: true });
    const data = {
      ...base,
      current_or_next_class: { state: status },
      week_timetable: { ...base.week_timetable, courses: [] },
      canvas_todos: { ...base.canvas_todos, status, items: [], total_pending: 0, overdue_count: 0 },
    };
    vi.stubGlobal("fetch", async (url: string) =>
      url.includes("/hud/student-board") ? jsonResponse(data) : jsonResponse({}, 404),
    );
    const router = makeTestRouter();
    await router.push("/workbench");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(wrapper.get('[data-testid="timetable-empty-hint"]').text()).toContain(status === "syncing" ? "同步" : "无法");
    expect(wrapper.get('[data-testid="canvas-todos-empty"]').text()).toContain(status === "syncing" ? "同步" : "无法");
    expect(wrapper.text()).not.toMatch(/无排课|暂无待办|0 项待办|0 逾期/);
    wrapper.unmount();
  });

  it("keeps submitted and unconfirmed assignments out of the next deadline and pending list", async () => {
    const base = makeStudentBoardPayload({ authenticated: true });
    const [submitted, unknown, next] = base.canvas_todos.items;
    const data = {
      ...base,
      canvas_todos: {
        ...base.canvas_todos, total_pending: 1, overdue_count: 0, overdue_known: false,
        items: [{ ...submitted, submitted: true }, { ...unknown, submitted: null }, next],
      },
    };
    vi.stubGlobal("fetch", async (url: string) =>
      url.includes("/hud/student-board") ? jsonResponse(data) : jsonResponse({}, 404),
    );
    const router = makeTestRouter();
    await router.push("/workbench");
    const wrapper = mount(HudWorkbenchView, { global: { plugins: [router] } });
    await flushPromises();
    expect(wrapper.get('[data-testid="hero-next-assignment"]').text()).toContain("Wireshark");
    expect(wrapper.findAll('[data-testid="canvas-todo-item"]')).toHaveLength(1);
    expect(wrapper.get('[data-testid="hero-canvas-count"]').text()).toBe("1 项待办");
    await wrapper.get('[data-testid="canvas-filter-unknown"]').trigger("click");
    expect(wrapper.get('[data-testid="canvas-todo-item"]').text()).toContain("虚拟内存");
    await wrapper.get('[data-testid="canvas-filter-submitted"]').trigger("click");
    expect(wrapper.get('[data-testid="canvas-todo-item"]').text()).toContain("红黑树");
    await wrapper.get('[data-testid="canvas-filter-overdue"]').trigger("click");
    expect(wrapper.get('[data-testid="canvas-todos-empty"]').text()).toBe("逾期情况待核实");
    wrapper.unmount();
  });

  it("provides resilient offline Demo Mode preview, course-popover YourTJ lookup, and forwards /workbench?q=... to /chat", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);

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

    // Click course card -> click "口碑" in course popover -> populates YourTJ course results
    const osCard = wrapper.findAll("[data-testid='timetable-course-card']")[0];
    expect(wrapper.get('[data-start-section="7"]').attributes("aria-label")).toContain("15:30 - 17:05");
    expect(wrapper.get('[data-start-section="9"]').attributes("aria-label")).toContain("18:30 - 20:55");
    await osCard?.trigger("click");
    const hotList = wrapper.get(".yourtj .rows").element;
    hotList.scrollTop = 48;
    await wrapper.find("[data-testid='course-search-yourtj-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='yourtj-course-results']").text()).toContain("操作系统原理");
    expect(wrapper.find("[data-testid='yourtj-course-results']").text()).toContain("4.5 分");
    expect(hotList.scrollTop).toBe(0);
    await wrapper.get('[data-testid="yourtj-course-search-input"]').trigger("keydown", { key: "Escape" });
    expect(wrapper.find('[data-testid="yourtj-course-results"]').exists()).toBe(false);
    expect(wrapper.get('[data-testid="timetable-course-popover"]').text()).toContain("操作系统原理");
    expect(hotList.scrollTop).toBe(48);

    wrapper.unmount();

    // Opening /workbench?q=... seamlessly forwards to /chat?q=...
    await router.push("/workbench?q=图书馆几点开门");
    await flushPromises();
    const qWrapper = mount(HudWorkbenchView, {
      global: { plugins: [router], stubs: { Teleport: true } },
    });
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/chat");
    expect(router.currentRoute.value.query["q"]).toBe("图书馆几点开门");
    qWrapper.unmount();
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

  it("shows branch-level library seats and verifies a classroom separately from directory matches", async () => {
    const calledUrls: string[] = [];
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      calledUrls.push(url);
      if (url.includes("/api/v1/hud/student-board")) {
        return jsonResponse(makeStudentBoardPayload({ authenticated: true }));
      }
      if (url.includes("/api/v1/campus-services/library/seats")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T10:15:00Z",
          official_portal_url: "https://space.tongji.edu.cn/",
          data: {
            seats: [
              { branch: "德文图书馆", available: 60, total: 120 },
              { name: "四平总馆 3F", campus: "四平", available: 35, total: 100 },
            ],
            loans: [],
          },
          notice: null,
        });
      }
      if (url.includes("/api/v1/campus-services/life/rooms")) {
        return jsonResponse({
          status: "ok",
          fetched_at: "2026-04-08T10:15:00Z",
          official_portal_url: "http://classroom.tongji.edu.cn:10010/classroom-info-release/",
          data: {
            query: "南楼",
            buildings: [],
            rooms: url.includes("?room=")
              ? [{ room: "南楼 201", status: "当前空闲", study_time: "剩余 40 分钟" }]
              : [{ name: "南楼 201" }, { name: "南楼 305", status: "不可用" }],
          },
          notice: null,
        });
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

    // Library seats card shows total remaining seats and supports campus filtering
    expect(wrapper.find("[data-testid='home-library-seats-card']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='home-library-seats-total']").text()).toContain("95");
    expect(wrapper.find("[data-testid='home-library-seat-row']").exists()).toBe(false);
    expect(calledUrls.filter((url) => url.includes("/library/seats"))).toEqual([
      "/api/v1/campus-services/library/seats?seats_only=true&cached_only=true",
    ]);
    await wrapper.get("[data-testid='home-library-seats-toggle']").trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="dialog"] a').attributes("href")).toBe("https://space.tongji.edu.cn/");
    expect(wrapper.get('[role="dialog"]').text()).not.toContain("查开放时段");
    expect(wrapper.findAll("[data-testid='home-library-seat-row']")).toHaveLength(2);
    expect(wrapper.get("[data-testid='home-library-seat-row']").text()).toContain("德文图书馆");

    await wrapper.find("[data-testid='seat-campus-嘉定']").trigger("click");
    expect(wrapper.findAll("[data-testid='home-library-seat-row']")).toHaveLength(1);
    expect(wrapper.find("[data-testid='home-library-seats-total']").text()).toContain("60");

    // Live refresh calls seats_only=true without cached_only
    calledUrls.length = 0;
    await wrapper.find("[data-testid='home-library-seats-refresh']").trigger("click");
    await flushPromises();
    expect(
      calledUrls.some((u) => u.includes("/library/seats?seats_only=true") && !u.includes("cached_only")),
    ).toBe(true);

    await wrapper.get("[aria-label='关闭弹窗']").trigger("click");
    await wrapper.get("[data-testid='home-free-rooms-toggle']").trigger("click");
    expect(wrapper.get('[role="dialog"] a').attributes("href")).toContain("classroom.tongji.edu.cn");
    expect(wrapper.get('[role="dialog"]').text()).not.toContain("问自习安排");
    expect(wrapper.find("[data-testid='home-free-rooms-card']").exists()).toBe(true);
    const nanlouChip = wrapper
      .findAll("[data-testid='home-room-building-chip']")
      .find((b) => b.text().trim() === "南楼");
    expect(nanlouChip).toBeDefined();
    await nanlouChip?.trigger("click");
    await flushPromises();
    expect(wrapper.findAll("[data-testid='home-free-room-row']")).toHaveLength(2);

    const summary = wrapper.get("[data-testid='home-free-rooms-count']");
    expect(summary.text()).toContain("1 间待核实");
    expect(wrapper.get("[data-testid='home-free-rooms-list']").text()).toContain("不可用");
    expect(calledUrls.some((url) => url.includes("?room="))).toBe(false);
    await wrapper.get("[data-testid='home-room-check']").trigger("click");
    await flushPromises();
    expect(calledUrls.some((url) => new URL(url, "https://test.local").searchParams.get("room") === "南楼 201")).toBe(true);
    expect(summary.text()).toContain("已确认空闲 1 间");
    expect(wrapper.get("[data-testid='home-free-rooms-list']").text()).toContain("剩余 40 分钟");

    wrapper.unmount();
  });
});
