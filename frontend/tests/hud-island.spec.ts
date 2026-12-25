import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  type StudentBoardData,
  parseStudentBoard,
  useStudentPrefs,
} from "../src/api/studentBoard";
import HudNotchIsland, {
  HOVER_CLOSE_GRACE_MS,
  STATE1_PILL_HEIGHT,
  STATE1_PILL_WIDTH,
  STATE2_PANEL_HEIGHT,
  STATE2_PANEL_WIDTH,
  createFallbackHudSnapshot,
  parseHudSnapshot,
} from "../src/components/hud/HudNotchIsland.vue";
import HudVitalRing, {
  type VitalRingLevel,
} from "../src/components/hud/HudVitalRing.vue";
import { useAuthStore } from "../src/composables/useAuthStore";
import { useCommandPalette } from "../src/composables/useCommandPalette";
import { buildRouter } from "../src/router";
import HudOverlayView, {
  DEFAULT_STUDENT_BOARD_POLL_MS,
} from "../src/views/HudOverlayView.vue";

function buildRawSnapshotPayload(authenticated = false): Record<string, unknown> {
  return {
    generated_at: "2026-06-08T06:00:00Z",
    host_label: "同济校园 HUD · 本机服务",
    app_authenticated: authenticated,
    user: authenticated
      ? {
          user_id: "00000000-0000-4000-8000-000000000001",
          display_name: "四平路同学",
          roles: ["user"],
        }
      : null,
    tongji_iam: {
      cli_installed: true,
      sites: {
        jw: authenticated ? "authenticated" : "login_required",
        canvas: authenticated ? "authenticated" : "login_required",
        space: "ok",
        card: authenticated ? "authenticated" : "unknown",
      },
      checked_at: "2026-06-08T06:00:00Z",
      status_label: authenticated ? "已连接同济统一认证" : "需统一身份认证",
    },
    semester_week: {
      semester: "2025-2026学年第二学期",
      week: 15,
      label: "第15周",
      date: "2026-06-08",
    },
    vital_rings: [
      {
        id: "jw_schedule",
        label: "今日教务课表",
        short_label: "教务",
        level: authenticated ? "ok" : "idle",
        percent: authenticated ? 65 : null,
        figure: authenticated ? "2节" : "未认证",
        detail: authenticated ? "下一节 14:00 · 衷和楼" : "登录后同步个人课表",
        subdetail: "1.tongji.edu.cn",
        official_url: "https://1.tongji.edu.cn",
      },
    ],
    active_alerts: [],
    pulse_items: [],
  };
}

interface BuildBoardOptions {
  readonly authenticated?: boolean;
  readonly classState?: "in_progress" | "upcoming" | "done_today" | "auth_required";
  readonly dormConfigured?: boolean;
  readonly includeWeekendCourse?: boolean;
  readonly extraItems?: boolean;
}

function buildRawStudentBoardPayload(
  opts: BuildBoardOptions = {},
): Record<string, unknown> {
  const authenticated = opts.authenticated ?? true;
  const classState =
    opts.classState ?? (authenticated ? "in_progress" : "auth_required");
  const dormConfigured = opts.dormConfigured ?? true;
  const includeWeekendCourse = opts.includeWeekendCourse ?? false;
  const extraItems = opts.extraItems ?? true;

  const bannerByState: Readonly<
    Record<
      "in_progress" | "upcoming" | "done_today" | "auth_required",
      Record<string, unknown>
    >
  > = {
    in_progress: {
      state: "in_progress",
      course_name: "操作系统",
      status_label: "正在上课",
      time_range: "08:00-09:35",
      room: "济事楼417",
      section_label: "1-2节",
      campus: "嘉定校区",
      progress_percent: 48,
    },
    upcoming: {
      state: "upcoming",
      course_name: "计算机网络",
      status_label: "下节课",
      time_range: "14:00-15:35",
      room: "博楼B204",
      section_label: "5-6节",
      campus: "四平路校区",
      progress_percent: 0,
    },
    done_today: {
      state: "done_today",
      course_name: "今日已无排课",
      status_label: "今日结课",
      time_range: "明日 08:00 软件工程",
      room: "",
      section_label: "",
      campus: "",
      progress_percent: 100,
    },
    auth_required: {
      state: "auth_required",
      course_name: "点击登录同济认证",
      status_label: "未登录",
      time_range: "同步课表与 Canvas",
      room: "",
      section_label: "",
      campus: "",
      progress_percent: 0,
    },
  };

  const courses: Record<string, unknown>[] = authenticated
    ? [
        {
          id: "c-os",
          course_name: "操作系统",
          short_name: "操作系统",
          teacher: "张老师",
          room: "济事楼417",
          campus: "嘉定校区",
          weekday: 2,
          start_section: 1,
          end_section: 2,
          time_range: "08:00-09:35",
          is_current: classState === "in_progress",
          is_next: false,
        },
        {
          id: "c-net",
          course_name: "计算机网络",
          short_name: "计网",
          teacher: "李老师",
          room: "博楼B204",
          campus: "四平路校区",
          weekday: 2,
          start_section: 5,
          end_section: 6,
          time_range: "14:00-15:35",
          is_current: false,
          is_next: true,
        },
        {
          id: "c-ai",
          course_name: "人工智能导论",
          short_name: "人工智能",
          teacher: "王老师",
          room: "安楼A101",
          campus: "嘉定校区",
          weekday: 4,
          start_section: 9,
          end_section: 11,
          time_range: "18:30-21:05",
          is_current: false,
          is_next: false,
        },
      ]
    : [];

  if (authenticated && includeWeekendCourse) {
    courses.push({
      id: "c-sat",
      course_name: "创新创业实践",
      short_name: "双创",
      teacher: "陈老师",
      room: "智信馆305",
      campus: "嘉定校区",
      weekday: 6,
      start_section: 3,
      end_section: 4,
      time_range: "10:00-11:35",
      is_current: false,
      is_next: false,
    });
  }

  const canvasItems: Record<string, unknown>[] = authenticated
    ? [
        {
          id: "todo-1",
          title: "Lab 3 进程调度与虚拟内存实验报告",
          course_name: "操作系统",
          due_at: "2026-06-08T15:59:00Z",
          due_label: "今天",
          urgency: "critical",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/101/assignments/1",
        },
        {
          id: "todo-2",
          title: "Wireshark TCP 拥塞控制抓包分析",
          course_name: "计算机网络",
          due_at: "2026-06-09T15:59:00Z",
          due_label: "明天",
          urgency: "high",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/102/assignments/2",
        },
        {
          id: "todo-3",
          title: "数据库 B+ 树并发索引实现",
          course_name: "数据库系统",
          due_at: "2026-06-11T15:59:00Z",
          due_label: "3天后",
          urgency: "medium",
          submitted: false,
          url: "https://canvas.tongji.edu.cn/courses/103/assignments/3",
        },
        ...(extraItems
          ? [
              {
                id: "todo-4",
                title: "第四项超出上限的作业不应渲染",
                course_name: "编译原理",
                due_at: "2026-06-14T15:59:00Z",
                due_label: "6天后",
                urgency: "low",
                submitted: false,
                url: "https://canvas.tongji.edu.cn/courses/104/assignments/4",
              },
              {
                id: "todo-5",
                title: "第五项超出上限的作业不应渲染",
                course_name: "软件工程",
                due_at: "2026-06-15T15:59:00Z",
                due_label: "7天后",
                urgency: "low",
                submitted: false,
                url: "https://canvas.tongji.edu.cn/courses/105/assignments/5",
              },
            ]
          : []),
      ]
    : [];

  const hotItems: Record<string, unknown>[] = [
    {
      id: "hot-1",
      title: "2026 春季学期期末考试周复习教室与通宵自习室汇总",
      category: "学业互助",
      author: "嘉定学长",
      reply_count: 28,
      view_count: 640,
      like_count: 54,
      url: "https://f.yourtj.de/t/topic/1001",
    },
    {
      id: "hot-2",
      title: "操作系统张老师课程实验三踩坑指南",
      category: "课程测评",
      author: "CS同学",
      reply_count: 15,
      view_count: 412,
      like_count: 39,
      url: "https://f.yourtj.de/t/topic/1002",
    },
    {
      id: "hot-3",
      title: "嘉定至四平周末跨校区短驳车加开班次通知",
      category: "校园生活",
      author: "班车君",
      reply_count: 9,
      view_count: 310,
      like_count: 21,
      url: "https://f.yourtj.de/t/topic/1003",
    },
    ...(extraItems
      ? [
          {
            id: "hot-4",
            title: "第四条热帖不应出现在零滚动浮窗中",
            category: "灌水",
            author: "路人甲",
            reply_count: 5,
            view_count: 120,
            like_count: 3,
            url: "https://f.yourtj.de/t/topic/1004",
          },
          {
            id: "hot-5",
            title: "第五条热帖不应出现在零滚动浮窗中",
            category: "灌水",
            author: "路人乙",
            reply_count: 2,
            view_count: 80,
            like_count: 1,
            url: "https://f.yourtj.de/t/topic/1005",
          },
        ]
      : []),
  ];

  return {
    generated_at: "2026-06-08T06:00:00Z",
    is_demo_data: false,
    auth_state: {
      authenticated,
      tongji_connected: authenticated,
      user_name: authenticated ? "嘉定同学" : null,
      sites: {
        jw: authenticated ? "authenticated" : "login_required",
        canvas: authenticated ? "authenticated" : "login_required",
        card: authenticated ? "authenticated" : "login_required",
        space: "ok",
      },
    },
    current_or_next_class: bannerByState[classState],
    week_timetable: {
      semester_label: "2025-2026学年第二学期",
      week_number: 15,
      week_mode: "this",
      today_weekday: 2,
      courses,
    },
    canvas_todos: {
      status: authenticated ? "ok" : "login_required",
      total_pending: canvasItems.length,
      overdue_count: 0,
      official_url: "https://canvas.tongji.edu.cn/",
      items: canvasItems,
    },
    card_balance: {
      status: authenticated ? "ok" : "login_required",
      balance_text: authenticated ? "¥ 86.50" : "--",
      subtitle: authenticated ? "卡状态正常" : "登录后同步余额",
      official_url: "https://yikatong.tongji.edu.cn/",
    },
    dorm_balance: dormConfigured
      ? {
          status: "ok",
          electricity_text: "电 48.2度",
          water_text: "水 9.4吨",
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
      items: hotItems,
    },
  };
}

function buildParsedStudentBoard(opts: BuildBoardOptions = {}): StudentBoardData {
  const parsed = parseStudentBoard(buildRawStudentBoardPayload(opts));
  if (!parsed.ok) {
    throw new Error(`Invalid test StudentBoard fixture: ${parsed.reason}`);
  }
  return parsed.value;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function createControlledSseResponse(): {
  readonly response: Response;
  readonly push: (chunk: string) => void;
  readonly close: () => void;
} {
  const encoder = new TextEncoder();
  let streamController: ReadableStreamDefaultController<Uint8Array> | null = null;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      streamController = controller;
    },
  });

  return {
    response: new Response(stream, {
      status: 200,
      headers: { "Content-Type": "text/event-stream" },
    }),
    push(chunk: string) {
      streamController?.enqueue(encoder.encode(chunk));
    },
    close() {
      streamController?.close();
    },
  };
}

function installWebkitStub(postMessage: ReturnType<typeof vi.fn>): void {
  Object.defineProperty(window, "webkit", {
    value: {
      messageHandlers: {
        tongjiHud: {
          postMessage,
        },
      },
    },
    configurable: true,
    writable: true,
  });
}

function clearWebkitStub(): void {
  Reflect.deleteProperty(window, "webkit");
}

function assertZeroScrollAcrossSubtree(rootEl: Element): void {
  const nodes = [rootEl, ...Array.from(rootEl.querySelectorAll("*"))];
  for (const el of nodes) {
    expect(el.classList.contains("overflow-auto")).toBe(false);
    expect(el.classList.contains("overflow-y-auto")).toBe(false);
    expect(el.classList.contains("overflow-x-auto")).toBe(false);
    expect(el.classList.contains("overflow-scroll")).toBe(false);
    expect(el.classList.contains("overflow-y-scroll")).toBe(false);
    if (el instanceof HTMLElement) {
      expect(el.scrollHeight).toBeLessThanOrEqual(el.clientHeight);
    }
  }
}

describe("Legacy compatibility exports (parseHudSnapshot & HudVitalRing)", () => {
  it("keeps parseHudSnapshot and createFallbackHudSnapshot working cleanly", () => {
    const fallback = createFallbackHudSnapshot();
    expect(fallback.appAuthenticated).toBe(false);

    const parsed = parseHudSnapshot(buildRawSnapshotPayload(true));
    expect(parsed.ok).toBe(true);
    if (parsed.ok) {
      expect(parsed.value.appAuthenticated).toBe(true);
      expect(parsed.value.user?.displayName).toBe("四平路同学");
      expect(parsed.value.semesterWeek.week).toBe(15);
    }

    expect(parseHudSnapshot(null).ok).toBe(false);
    expect(parseHudSnapshot({ app_authenticated: "bad" }).ok).toBe(false);
  });

  const levelExpectations: readonly {
    readonly level: VitalRingLevel;
    readonly colorToken: string;
    readonly figure: string;
  }[] = [
    { level: "ok", colorToken: "#3ddc84", figure: "¥86.4" },
    { level: "warning", colorToken: "#ffd23f", figure: "1待核" },
    { level: "critical", colorToken: "#ff453a", figure: "逾期" },
    { level: "info", colorToken: "#82aaff", figure: "15m" },
    { level: "idle", colorToken: "#9a9aa0", figure: "未认证" },
  ] as const;

  it.each(levelExpectations)(
    "renders HudVitalRing $level level arc and tabular figure",
    ({ level, colorToken, figure }) => {
      const wrapper = mount(HudVitalRing, {
        props: {
          label: "校园状态",
          shortLabel: "状态",
          figure,
          percent: level === "idle" ? null : 72,
          level,
          size: "sm",
          detail: "状态说明",
        },
      });

      expect(
        wrapper.get('[data-testid="hud-vital-ring"]').attributes("data-level"),
      ).toBe(level);
      expect(
        wrapper.get('[data-testid="hud-vital-ring-arc"]').attributes("stroke"),
      ).toContain(colorToken);
      expect(wrapper.get('[data-testid="hud-vital-ring-figure"]').text()).toBe(
        figure,
      );
    },
  );
});

describe("State 1: 184x48 Flush Screen-Edge Pill, Ongoing/Next Class & 120Hz Native/Browser Drag", () => {
  beforeEach(() => {
    useStudentPrefs().clearDormBinding();
    useStudentPrefs().setEdgeSide("edge-right");
    useStudentPrefs().setDemoMode(false);
    useAuthStore().resetForTests();
    clearWebkitStub();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearWebkitStub();
  });

  it("renders 184x48 overflow-hidden edge-right and edge-left pills for in_progress, upcoming, done_today, and auth_required states without any notch bar", () => {
    expect(STATE1_PILL_WIDTH).toBe(184);
    expect(STATE1_PILL_HEIGHT).toBe(48);

    // 1. Ongoing class (in_progress) on edge-right (even if legacy mode='notch' is passed!)
    const inProgressWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ classState: "in_progress" }),
        mode: "notch",
      },
    });

    const root = inProgressWrapper.get('[data-testid="hud-edge-root"]');
    expect(root.attributes("data-edge-side")).toBe("edge-right");
    expect(inProgressWrapper.find('[data-testid="hud-notch-trigger"]').exists()).toBe(
      false,
    );

    const pill = inProgressWrapper.get('[data-testid="hud-state1-pill"]');
    expect(pill.classes()).toContain("w-[184px]");
    expect(pill.classes()).toContain("h-[48px]");
    expect(pill.classes()).toContain("overflow-hidden");
    expect(pill.classes()).toContain("rounded-l-[14px]");
    expect(pill.classes()).toContain("border-r-0");
    assertZeroScrollAcrossSubtree(root.element);

    const dot = inProgressWrapper.get('[data-testid="hud-state1-status-dot"]');
    expect(dot.classes()).toContain("hud-status-dot-pulse");
    expect(dot.attributes("style")).toContain("#3ddc84");
    expect(
      inProgressWrapper.get('[data-testid="hud-state1-course-name"]').text(),
    ).toBe("操作系统");
    expect(
      inProgressWrapper.get('[data-testid="hud-state1-course-detail"]').text(),
    ).toBe("正在上课 · 济事楼417");

    // 2. Upcoming class on edge-left
    const upcomingWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ classState: "upcoming" }),
        mode: "edge-left",
      },
    });
    const leftPill = upcomingWrapper.get('[data-testid="hud-state1-pill"]');
    expect(leftPill.classes()).toContain("rounded-r-[14px]");
    expect(leftPill.classes()).toContain("border-l-0");
    const upcomingDot = upcomingWrapper.get('[data-testid="hud-state1-status-dot"]');
    expect(upcomingDot.classes()).not.toContain("hud-status-dot-pulse");
    expect(upcomingDot.attributes("style")).toContain("#0a84ff");
    expect(
      upcomingWrapper.get('[data-testid="hud-state1-course-name"]').text(),
    ).toBe("计算机网络");
    expect(
      upcomingWrapper.get('[data-testid="hud-state1-course-detail"]').text(),
    ).toBe("14:00 · 博楼B204");

    // 3. Done today
    const doneWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ classState: "done_today" }),
        mode: "edge-right",
      },
    });
    expect(doneWrapper.get('[data-testid="hud-state1-course-name"]').text()).toBe(
      "今日已无排课",
    );
    expect(
      doneWrapper.get('[data-testid="hud-state1-status-dot"]').attributes("style"),
    ).toContain("#98989d");

    // 4. Unauthenticated (auth_required)
    const authReqWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({
          authenticated: false,
          classState: "auth_required",
        }),
        mode: "edge-right",
      },
    });
    expect(
      authReqWrapper.get('[data-testid="hud-state1-course-name"]').text(),
    ).toBe("点击登录同济认证");
    expect(
      authReqWrapper.get('[data-testid="hud-state1-course-detail"]').text(),
    ).toBe("同步课表与 Canvas");
    expect(
      authReqWrapper.get('[data-testid="hud-state1-status-dot"]').attributes("style"),
    ).toContain("#ffd23f");
  });

  it("posts { action: 'startOverlayDrag' } to native Swift bridge on State 1 pill mousedown and supports smooth vertical drag in browser preview mode", async () => {
    const postMessage = vi.fn();
    installWebkitStub(postMessage);

    const nativeWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ classState: "in_progress" }),
        mode: "edge-right",
      },
    });

    // Hovering the 6-dot drag grip keeps State 1 collapsed so grabbing never pops State 2
    await nativeWrapper
      .get('[data-testid="hud-state1-drag-grip"]')
      .trigger("mouseenter");
    await nativeWrapper.get('[data-testid="hud-state1-pill"]').trigger("mouseenter");
    expect(nativeWrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(
      false,
    );

    await nativeWrapper
      .get('[data-testid="hud-state1-pill"]')
      .trigger("mousedown", { button: 0, clientY: 200 });
    expect(postMessage).toHaveBeenCalledTimes(1);
    expect(postMessage).toHaveBeenCalledWith({ action: "startOverlayDrag" });
    expect(nativeWrapper.emitted("start-drag")).toHaveLength(1);
    nativeWrapper.unmount();

    // Browser preview mode (no WebKit bridge) -> vertical pointer drag emits drag-move
    clearWebkitStub();
    const browserWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ classState: "upcoming" }),
        mode: "edge-right",
      },
    });

    await browserWrapper
      .get('[data-testid="hud-state1-pill"]')
      .trigger("mousedown", { button: 0, clientY: 180 });
    window.dispatchEvent(
      new MouseEvent("mousemove", { clientY: 245, bubbles: true }),
    );
    await flushPromises();

    expect(browserWrapper.emitted("drag-move")?.[0]).toEqual([245, 65]);
    expect(
      browserWrapper.get('[data-testid="hud-edge-root"]').attributes("style"),
    ).toContain("translate3d(0, 65px, 0)");
    expect(browserWrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(
      false,
    );

    window.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    browserWrapper.unmount();
  });

  it("auto-fetches studentBoard or falls back cleanly when studentBoard prop is omitted", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        jsonResponse(buildRawStudentBoardPayload({ classState: "upcoming" })),
      );

    const wrapper = mount(HudNotchIsland, {
      props: {
        snapshot: createFallbackHudSnapshot(),
      },
    });
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(wrapper.get('[data-testid="hud-state1-course-name"]').text()).toBe(
      "计算机网络",
    );
    wrapper.unmount();
  });
});

describe("State 2: 516x452 Zero-Scroll Bento Canvas (All 6 Modules, 180ms Hysteresis & Inline Chat Focus Pinning)", () => {
  beforeEach(() => {
    useStudentPrefs().clearDormBinding();
    useStudentPrefs().setEdgeSide("edge-right");
    useStudentPrefs().setDemoMode(false);
    useAuthStore().resetForTests();
    clearWebkitStub();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearWebkitStub();
  });

  it("renders all 6 modules on a fixed 516x452 overflow-hidden canvas with max-3 caps on Canvas & YourTJ and zero scrollbars anywhere", async () => {
    expect(STATE2_PANEL_WIDTH).toBe(516);
    expect(STATE2_PANEL_HEIGHT).toBe(452);

    const wrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({
          authenticated: true,
          classState: "in_progress",
          dormConfigured: true,
          extraItems: true,
        }),
        mode: "edge-right",
      },
    });

    await wrapper.get('[data-testid="hud-state1-pill"]').trigger("mouseenter");

    const panel = wrapper.get('[data-testid="hud-state2-panel"]');
    expect(panel.classes()).toContain("w-[516px]");
    expect(panel.classes()).toContain("h-[452px]");
    expect(panel.classes()).toContain("overflow-hidden");
    expect(panel.classes()).toContain("hud-origin-right");

    // Strictly zero scrolling across the entire State 2 DOM subtree
    assertZeroScrollAcrossSubtree(panel.element);

    // Top bar: week/weekday + ongoing class pill + settings + expand full window
    expect(wrapper.get('[data-testid="hud-state2-week-label"]').text()).toBe(
      "第 15 周 · 周二",
    );
    expect(wrapper.get('[data-testid="hud-state2-class-pill"]').text()).toBe(
      "正在上课：操作系统 · 济事楼417",
    );
    expect(wrapper.find('[data-testid="hud-state2-auth-btn"]').exists()).toBe(false);

    await wrapper.get('[data-testid="hud-state2-settings-btn"]').trigger("click");
    expect(wrapper.emitted("open-route")?.[0]).toEqual(["/settings"]);

    await wrapper.get('[data-testid="hud-state2-expand-btn"]').trigger("click");
    expect(wrapper.emitted("open-route")?.[1]).toEqual(["/workbench"]);

    // Module 1: 周课表 Mini Matrix (h-[244px], 5 period rows x 5 weekday cols, live hover detail)
    const timetable = wrapper.get('[data-testid="hud-module-timetable"]');
    expect(timetable.classes()).toContain("h-[244px]");
    expect(timetable.classes()).toContain("overflow-hidden");
    expect(wrapper.get('[data-testid="hud-timetable-hover-detail"]').text()).toBe(
      "本周排课",
    );

    const courseCells = wrapper.findAll('[data-testid="hud-timetable-course-cell"]');
    expect(courseCells).toHaveLength(3);
    expect(courseCells[0]?.attributes("data-course-current")).toBe("true");
    expect(courseCells[1]?.attributes("data-course-next")).toBe("true");

    const firstCourseCell = courseCells[0];
    expect(firstCourseCell).toBeDefined();
    if (firstCourseCell === undefined) {
      throw new Error("Expected first timetable course cell");
    }
    await firstCourseCell.trigger("mouseenter");
    expect(wrapper.get('[data-testid="hud-timetable-hover-detail"]').text()).toBe(
      "操作系统 · 济事楼417",
    );
    await firstCourseCell.trigger("mouseleave");
    expect(wrapper.get('[data-testid="hud-timetable-hover-detail"]').text()).toBe(
      "本周排课",
    );

    // Module 2: Canvas 待办 (h-[157px], strictly capped at max 3 items even though fixture had 5!)
    const canvasMod = wrapper.get('[data-testid="hud-module-canvas"]');
    expect(canvasMod.classes()).toContain("h-[157px]");
    expect(canvasMod.classes()).toContain("overflow-hidden");
    expect(wrapper.get('[data-testid="hud-canvas-pending-pill"]').text()).toBe(
      "5 项",
    );
    const canvasRows = wrapper.findAll('[data-testid="hud-canvas-todo-row"]');
    expect(canvasRows).toHaveLength(3);
    for (const row of canvasRows) {
      expect(row.classes()).toContain("h-[36px]");
      expect(row.classes()).toContain("overflow-hidden");
    }
    expect(canvasMod.text()).toContain("今天");
    expect(canvasMod.text()).toContain("明天");
    expect(canvasMod.text()).toContain("3天后");
    expect(canvasMod.text()).not.toContain("第四项超出上限");

    const firstCanvasRow = canvasRows[0];
    expect(firstCanvasRow).toBeDefined();
    if (firstCanvasRow === undefined) {
      throw new Error("Expected first Canvas todo row");
    }
    await firstCanvasRow.trigger("click");
    expect(wrapper.emitted("open-external")?.[0]).toEqual([
      "https://canvas.tongji.edu.cn/courses/101/assignments/1",
    ]);

    // Module 3: 一卡通余额 (16px bold tabular)
    const cardMod = wrapper.get('[data-testid="hud-module-card"]');
    expect(cardMod.classes()).toContain("overflow-hidden");
    const cardVal = wrapper.get('[data-testid="hud-card-balance-value"]');
    expect(cardVal.text()).toBe("¥ 86.50");
    expect(cardVal.classes()).toContain("text-[16px]");
    expect(cardVal.classes()).toContain("hud-tabular");

    // Module 4: 宿舍水电余额
    const dormMod = wrapper.get('[data-testid="hud-module-dorm"]');
    expect(dormMod.classes()).toContain("overflow-hidden");
    expect(wrapper.get('[data-testid="hud-dorm-balance-value"]').text()).toBe(
      "电 48.2度 · 水 9.4吨",
    );

    // Module 5: YourTJ 热门 (h-[157px], strictly capped at max 3 items even though fixture had 5!)
    const yourtjMod = wrapper.get('[data-testid="hud-module-yourtj"]');
    expect(yourtjMod.classes()).toContain("h-[157px]");
    expect(yourtjMod.classes()).toContain("overflow-hidden");
    const hotRows = wrapper.findAll('[data-testid="hud-yourtj-hot-row"]');
    expect(hotRows).toHaveLength(3);
    for (const row of hotRows) {
      expect(row.classes()).toContain("h-[36px]");
      expect(row.classes()).toContain("overflow-hidden");
    }
    expect(yourtjMod.text()).toContain("28评");
    expect(yourtjMod.text()).not.toContain("第四条热帖");

    const firstHotRow = hotRows[0];
    expect(firstHotRow).toBeDefined();
    if (firstHotRow === undefined) {
      throw new Error("Expected first YourTJ hot row");
    }
    await firstHotRow.trigger("click");
    expect(wrapper.emitted("open-external")?.[1]).toEqual([
      "https://f.yourtj.de/t/topic/1001",
    ]);

    // Module 6: Inline Assistant Chat (h-[72px], prompt chips + input + send)
    const chatMod = wrapper.get('[data-testid="hud-module-chat"]');
    expect(chatMod.classes()).toContain("h-[72px]");
    expect(chatMod.classes()).toContain("overflow-hidden");
    const chips = wrapper.findAll('[data-testid="hud-inline-prompt-chip"]');
    expect(chips.map((c) => c.text())).toEqual([
      "今日课表",
      "近期 DDL",
      "班车/图书馆",
    ]);
  });

  it("switches to 7-column timetable when weekend courses exist and renders unconfigured dorm CTA & unauthenticated login CTAs cleanly", async () => {
    // Weekend courses -> 7 weekday headers
    const weekendWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({
          authenticated: true,
          includeWeekendCourse: true,
          dormConfigured: false,
        }),
        mode: "edge-left",
        initialExpanded: true,
      },
    });

    const panel = weekendWrapper.get('[data-testid="hud-state2-panel"]');
    expect(panel.classes()).toContain("hud-origin-left");
    expect(
      weekendWrapper.findAll('[data-testid="hud-timetable-course-cell"]'),
    ).toHaveLength(4);

    // Unconfigured dorm -> '绑定寝室 >' routes to /settings
    const bindBtn = weekendWrapper.get('[data-testid="hud-dorm-bind-btn"]');
    expect(bindBtn.text()).toContain("绑定寝室");
    await bindBtn.trigger("click");
    expect(weekendWrapper.emitted("open-route")?.[0]).toEqual(["/settings"]);
    weekendWrapper.unmount();

    // Unauthenticated -> topbar 同济认证 pill + Canvas login CTA + inline chat routes to full window
    const unauthWrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({
          authenticated: false,
          classState: "auth_required",
          dormConfigured: false,
        }),
        initialExpanded: true,
      },
    });

    const topAuthBtn = unauthWrapper.get('[data-testid="hud-state2-auth-btn"]');
    expect(topAuthBtn.text()).toBe("同济认证");
    await topAuthBtn.trigger("click");
    expect(unauthWrapper.emitted("open-auth")).toHaveLength(1);

    await unauthWrapper.get('[data-testid="hud-canvas-auth-cta"]').trigger("click");
    expect(unauthWrapper.emitted("open-auth")).toHaveLength(2);

    const chatInput = unauthWrapper.get('[data-testid="hud-inline-chat-input"]');
    await chatInput.setValue("今天下午有什么课？");
    await unauthWrapper.get('[data-testid="hud-inline-chat-form"]').trigger("submit");
    expect(unauthWrapper.emitted("open-route")?.slice(-1)[0]).toEqual([
      "/workbench",
    ]);
    unauthWrapper.unmount();
  });

  it("enforces 180ms hover-leave hysteresis and pins State 2 open while inline chat input is focused or streaming", async () => {
    vi.useFakeTimers();
    const sse = createControlledSseResponse();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input: RequestInfo | URL) => {
        const url = typeof input === "string" ? input : input.toString();
        if (url === "/api/v1/conversations") {
          return jsonResponse({
            conversation_id: "00000000-0000-4000-8000-000000000777",
            title: "边栏速问",
            scene_filter: null,
            created_at: "2026-06-08T06:00:00Z",
            updated_at: "2026-06-08T06:00:00Z",
          });
        }
        if (url.includes("/turns")) {
          return sse.response;
        }
        return jsonResponse({}, 404);
      });

    const wrapper = mount(HudNotchIsland, {
      props: {
        studentBoard: buildParsedStudentBoard({ authenticated: true }),
        mode: "edge-right",
      },
    });

    expect(HOVER_CLOSE_GRACE_MS).toBe(180);

    // 1. Hover expands immediately
    await wrapper.get('[data-testid="hud-state1-pill"]').trigger("mouseenter");
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);
    expect(wrapper.emitted("hover-change")?.slice(-1)[0]).toEqual([true]);

    // 2. Leave for 120ms (< 180ms) then re-enter -> stays open
    await wrapper.get('[data-testid="hud-edge-root"]').trigger("mouseleave");
    await vi.advanceTimersByTimeAsync(120);
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);

    await wrapper.get('[data-testid="hud-state2-panel"]').trigger("mouseenter");
    await vi.advanceTimersByTimeAsync(300);
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);

    // 3. Focus inline chat input -> emits keyboard-focus(true) and pins open even after mouseleave > 500ms!
    const input = wrapper.get('[data-testid="hud-inline-chat-input"]');
    await input.trigger("focus");
    expect(wrapper.emitted("keyboard-focus")?.[0]).toEqual([true]);

    await wrapper.get('[data-testid="hud-edge-root"]').trigger("mouseleave");
    await vi.advanceTimersByTimeAsync(600);
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);

    // 4. Submit question -> streams inline SSE answer AND stays pinned even if input blurs mid-stream!
    await input.setValue("嘉定图书馆几点闭馆？");
    const submitPromise = wrapper
      .get('[data-testid="hud-inline-chat-form"]')
      .trigger("submit");
    await submitPromise;
    await flushPromises();

    await input.trigger("blur");
    await vi.advanceTimersByTimeAsync(500);
    // Still streaming -> must remain pinned open!
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);

    sse.push(
      'event: answer.delta\ndata: {"delta":"嘉定校区图书馆今日开放至 22:00。"}\n\n',
    );
    await flushPromises();
    expect(wrapper.get('[data-testid="hud-inline-reply-text"]').text()).toContain(
      "嘉定校区图书馆今日开放至 22:00。",
    );

    // Clicking 继续对话 ↗ routes to /workbench
    await wrapper.get('[data-testid="hud-inline-continue-btn"]').trigger("click");
    expect(wrapper.emitted("open-route")?.slice(-1)[0]).toEqual(["/workbench"]);

    sse.close();
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(2);

    // 5. After stream completes with pointer outside & input blurred -> collapses cleanly after 180ms and emits keyboard-focus(false)
    await vi.advanceTimersByTimeAsync(179);
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(true);

    await vi.advanceTimersByTimeAsync(1);
    expect(wrapper.find('[data-testid="hud-state2-panel"]').exists()).toBe(false);
    expect(wrapper.emitted("hover-change")?.slice(-1)[0]).toEqual([false]);
    expect(wrapper.emitted("keyboard-focus")?.slice(-1)[0]).toEqual([false]);

    wrapper.unmount();
  });
});

describe("HudOverlayView standalone /hud native & browser integration", () => {
  beforeEach(() => {
    useStudentPrefs().clearDormBinding();
    useStudentPrefs().setEdgeSide("edge-right");
    useStudentPrefs().setDemoMode(false);
    useAuthStore().resetForTests();
    useCommandPalette().resetForTests();
    clearWebkitStub();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    clearWebkitStub();
  });

  it("defaults to edge-right, fetches /api/v1/hud/student-board with dorm & demo params, and forwards hudHoverChanged, startOverlayDrag, setKeyboardFocus, openRoute, openExternal, openTongjiAuth & mode-change", async () => {
    const postMessage = vi.fn();
    installWebkitStub(postMessage);

    useStudentPrefs().setDormBinding("嘉定校区", "友园8号楼", "4层", "422");
    useStudentPrefs().setDemoMode(true);

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse(
        buildRawStudentBoardPayload({
          authenticated: false,
          classState: "auth_required",
          dormConfigured: true,
        }),
      ),
    );

    const wrapper = mount(HudOverlayView, {
      props: {
        pollIntervalMs: 0,
      },
    });
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const requestedUrl = String(fetchSpy.mock.calls[0]?.[0] ?? "");
    expect(requestedUrl).toContain("/api/v1/hud/student-board?");
    expect(requestedUrl).toContain("demo=true");
    expect(requestedUrl).toContain(
      `dorm_campus=${encodeURIComponent("嘉定校区")}`,
    );
    expect(requestedUrl).toContain("dorm_room=422");

    const stage = wrapper.get('[data-testid="hud-overlay-view"]');
    expect(stage.attributes("data-edge-side")).toBe("edge-right");
    expect(stage.attributes("data-board-live")).toBe("true");
    expect(stage.classes()).toContain("justify-end");

    // 1. State 1 pill mousedown -> forwards startOverlayDrag ONCE
    await wrapper
      .get('[data-testid="hud-state1-pill"]')
      .trigger("mousedown", { button: 0, clientY: 160 });
    expect(
      postMessage.mock.calls.filter(
        (call) => call[0]?.action === "startOverlayDrag",
      ),
    ).toHaveLength(1);

    // 2. Hover -> forwards hudHoverChanged(true)
    await wrapper.get('[data-testid="hud-state1-pill"]').trigger("mouseenter");
    expect(postMessage).toHaveBeenCalledWith({
      action: "hudHoverChanged",
      expanded: true,
    });

    // 3. Focus chat input -> forwards setKeyboardFocus(true)
    await wrapper.get('[data-testid="hud-inline-chat-input"]').trigger("focus");
    expect(postMessage).toHaveBeenCalledWith({
      action: "setKeyboardFocus",
      enabled: true,
    });

    // 4. Settings & expand buttons -> forward openRoute
    await wrapper.get('[data-testid="hud-state2-settings-btn"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openRoute",
      path: "/settings",
    });

    await wrapper.get('[data-testid="hud-state2-expand-btn"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openRoute",
      path: "/workbench",
    });

    // 5. Auth button -> forwards openTongjiAuth
    await wrapper.get('[data-testid="hud-state2-auth-btn"]').trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openTongjiAuth",
    });

    // 6. YourTJ hot item -> forwards openExternal
    const overlayHotRow = wrapper.findAll('[data-testid="hud-yourtj-hot-row"]')[0];
    expect(overlayHotRow).toBeDefined();
    if (overlayHotRow === undefined) {
      throw new Error("Expected YourTJ hot row in overlay view");
    }
    await overlayHotRow.trigger("click");
    expect(postMessage).toHaveBeenCalledWith({
      action: "openExternal",
      url: "https://f.yourtj.de/t/topic/1001",
    });

    // 7. Swift native tongji-hud:mode-change event updates dock side cleanly
    window.dispatchEvent(
      new CustomEvent("tongji-hud:mode-change", { detail: { mode: "edge-left" } }),
    );
    await flushPromises();
    expect(stage.attributes("data-edge-side")).toBe("edge-left");
    expect(stage.classes()).toContain("justify-start");
    expect(useStudentPrefs().prefs.value.edgeSide).toBe("edge-left");

    wrapper.unmount();
  });

  it("polls /api/v1/hud/student-board every 45s cleanly and falls back to vue-router & useAuthStore when offline in browser mode", async () => {
    vi.useFakeTimers();
    expect(DEFAULT_STUDENT_BOARD_POLL_MS).toBe(45_000);

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockRejectedValue(new Error("Network offline"));

    const router = buildRouter(true);
    router.addRoute({
      path: "/settings",
      name: "settings-stub",
      component: { template: "<div />" },
    });
    await router.push("/workbench");
    await router.isReady();

    const wrapper = mount(HudOverlayView, {
      global: {
        plugins: [router],
      },
    });
    await flushPromises();

    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(
      wrapper.get('[data-testid="hud-overlay-view"]').attributes("data-board-live"),
    ).toBe("false");
    expect(wrapper.get('[data-testid="hud-state1-course-name"]').text()).toBe(
      "点击登录同济认证",
    );

    // Advance 45s -> polls cleanly
    await vi.advanceTimersByTimeAsync(45_000);
    await flushPromises();
    expect(fetchSpy).toHaveBeenCalledTimes(2);

    // Browser fallbacks when WebKit bridge is absent
    await wrapper.get('[data-testid="hud-state1-pill"]').trigger("mouseenter");
    await wrapper.get('[data-testid="hud-state2-auth-btn"]').trigger("click");
    expect(useAuthStore().authModalOpen.value).toBe(true);

    const pushSpy = vi.spyOn(router, "push");
    await wrapper.get('[data-testid="hud-state2-settings-btn"]').trigger("click");
    expect(pushSpy).toHaveBeenCalledWith("/settings");

    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(90_000);
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });
});
