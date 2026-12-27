import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useAuthStore } from "../src/composables/useAuthStore";
import HudStatsView from "../src/views/HudStatsView.vue";

const now = "2026-04-08T10:15:00+08:00";
const courses = {
  this: [
    { id: "math", course_name: "高等数学实验", date: "2026-04-06", weekday: 1, start_section: 1, end_section: 3 },
    { id: "os", course_name: "操作系统原理", date: "2026-04-08", weekday: 3, start_section: 3, end_section: 4 },
    { id: "pe", course_name: "体育专项", date: "2026-04-08", weekday: 3, start_section: 7, end_section: 7 },
    { id: "lab", course_name: "嵌入式系统实验", date: "2026-04-10", weekday: 5, start_section: 1, end_section: 4 },
    { id: "art", course_name: "艺术史", date: "2026-04-12", weekday: 7, start_section: 7, end_section: 8 },
  ],
  next: [
    { id: "net", course_name: "计算机网络", date: "2026-04-15", weekday: 3, start_section: 5, end_section: 7 },
  ],
};

const assignments = [
  { id: "today", title: "虚拟内存实验", due_at: "2026-04-08T23:59:00+08:00", submitted: false },
  { id: "later", title: "路由协议报告", due_at: "2026-04-14T12:00:00+08:00", submitted: false },
  { id: "done", title: "进程调度作业", due_at: "2026-04-09T12:00:00+08:00", submitted: true },
  { id: "past", title: "已过期的晨间测验", due_at: "2026-04-08T09:00:00+08:00", submitted: false },
  { id: "future", title: "期末综合设计", due_at: "2026-04-17T16:00:00+08:00", submitted: false },
  { id: "unknown", title: "提交状态未知的报告", due_at: "2026-04-10T18:00:00+08:00", submitted: null },
];

enableAutoUnmount(afterEach);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(now));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  useAuthStore().resetForTests();
});

const term = {
  status: "ok", semester: "2025-2026 学年第二学期", start_date: "2026-02-23", end_date: "2026-08-30",
  teaching_week_start: 1, teaching_week_end: 16, exam_week_start: 17, exam_week_end: 18,
  exam_start_date: "2026-06-15", exam_end_date: "2026-06-28",
  source: "https://api.tongji.edu.cn/v1/rt/teaching_info/semester", fetched_at: now,
};
const sample = {
  status: "ok", fetched_at: now, official_portal_url: "https://f.yourtj.de/",
  data: { windows: [{
    days: 7, start_date: "2026-04-02", end_date: "2026-04-08", previous_start_date: "2026-03-26",
    total: 21, previous_total: 20, partial: false,
    themes: [{ name: "校车", count: 2, previous_count: 0, examples: [
      { category: "校园", title: "嘉定班车延时", url: "https://f.yourtj.de/p/post/15" },
      { category: "校园", title: "校车班次调整", url: "https://f.yourtj.de/p/post/16" },
    ] }],
  }] },
};

const workload = {
  status: "ok", fetched_at: now, semester: term.semester, is_demo_data: false,
  sources: { jw: "ok", canvas: "ok", exams: "ok" },
  weeks: [
    { week: 1, start_date: "2026-02-23", end_date: "2026-03-01",
      assignments: 1, exams: 1, sections: 2, courses: [{ title: "高等数学实验", sections: 2 }],
      events: [{ kind: "assignment", title: "已交的实验", course: "高等数学实验", date: "2026-02-26" },
        { kind: "exam", title: "软件工程", date: "2026-02-24" }] },
    { week: 2, start_date: "2026-03-02", end_date: "2026-03-08",
      assignments: 0, exams: 0, sections: 3, courses: [{ title: "操作系统原理", sections: 3 }], events: [] },
  ],
};

async function openStats(authenticated = true, community?: () => Promise<Response>) {
  const site = authenticated ? "authenticated" : "login_required";
  useAuthStore().authStatus.value = {
    appAuthenticated: authenticated, user: null, cliInstalled: true, checkedAt: now,
    sites: { jw: site, canvas: site, card: "unknown", space: "unknown" },
  };
  const requests: URL[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "https://test.local");
    requests.push(url);
    if (url.pathname === "/api/v1/public/term-milestones") return Response.json(term);
    if (url.pathname === "/api/v1/public/community-trends") return community ? community() : Response.json(sample);
    if (url.pathname === "/api/v1/hud/semester-workload") return Response.json(workload);
    if (url.pathname !== "/api/v1/hud/student-board") return Response.json({}, { status: 404 });
    const week = url.searchParams.get("week") === "next" ? "next" : "this";
    return Response.json({
      generated_at: now,
      is_demo_data: false,
      auth_state: { authenticated, tongji_connected: authenticated, sites: { jw: site, canvas: site } },
      current_or_next_class: { state: authenticated ? "in_progress" : "auth_required" },
      week_timetable: {
        semester_label: "2025-2026 学年第二学期", week_number: week === "this" ? 7 : 8,
        week_mode: week, today_weekday: 3, courses: authenticated ? courses[week] : [],
      },
      canvas_todos: {
        status: authenticated ? "ok" : "login_required",
        items: authenticated ? assignments : [],
      },
    });
  });

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/stats", name: "stats", component: HudStatsView },
      { path: "/portal", component: { template: "<div />" } },
      { path: "/workbench", name: "workbench", component: { template: "<div />" } },
    ],
  });
  await router.push("/stats");
  const view = mount(HudStatsView, { global: { plugins: [router] } });
  await flushPromises();
  const select = (label: string) => view.findAll("button").find(button => button.text() === label)!.trigger("click");
  return { view, requests, select };
}

describe("校园统计", () => {
  it("shows semester peaks and public themes first and does not fetch a second timetable for the overview", async () => {
    const { view, requests } = await openStats();
    expect(view.get('[data-testid="semester-workload"]').isVisible()).toBe(true);
    expect(view.get('[data-testid="workload-detail"]').text()).toContain("已交的实验");
    expect(view.get('[data-testid="workload-peak"]').text()).toContain("第 1 周最高");
    expect(view.find('[data-testid="stats-canvas"]').exists()).toBe(false);
    expect(view.get('[data-rising-name="校车"]').text()).toContain("+2");
    expect(requests.some(url => url.searchParams.get("week") === "next")).toBe(false);
    expect(requests.some(url => url.pathname.endsWith("community-topics"))).toBe(false);
    await view.get('[data-workload-week="2"]').trigger("click");
    await view.get('[aria-label="刷新统计"]').trigger("click");
    await flushPromises();
    expect(view.get('[data-workload-week="2"]').attributes("aria-pressed")).toBe("true");
    const forced = requests.filter(url => url.searchParams.has("refresh"));
    expect(forced.map(url => url.pathname).sort()).toEqual([
      "/api/v1/hud/semester-workload", "/api/v1/public/community-trends",
    ]);
  });

  it("counts individual sections and opens the selected day's classes in the workbench", async () => {
    const { view, requests, select } = await openStats();
    await select("课表变化");
    const stats = view.get('[data-testid="study-stats"]');
    expect(stats.get('[data-testid="stats-week-total"]').text()).toMatch(/^12\s*节$/);
    for (let day = 1; day <= 7; day++) {
      expect(stats.find(`button[data-testid="stats-day-${day}"]`).exists()).toBe(true);
    }
    await stats.get('[data-testid="stats-day-3"]').trigger("click");
    const agenda = () => stats.get('[data-testid="stats-agenda"]');
    expect(agenda().get('a[href="/workbench?week=this&course=os"]').text()).toContain("操作系统原理");
    expect(agenda().get('a[href="/workbench?week=this&course=pe"]').text()).toContain("体育专项");
    expect(agenda().text()).not.toContain("艺术史");
    await stats.get('[data-testid="stats-day-7"]').trigger("click");
    expect(agenda().text()).toContain("艺术史");
    expect(agenda().text()).not.toContain("操作系统原理");
    expect(stats.find('a[href^="/chat"]').exists()).toBe(false);
    expect(stats.text()).not.toMatch(/AI|问助手|智能问答/);
    expect(requests.map(url => url.pathname)).toContain("/api/v1/hud/student-board");
    expect(requests.some(url => url.pathname.includes("/hud/statistics"))).toBe(false);
  });

  it("switches both the timetable and course destination when changing weeks", async () => {
    const { view, requests, select } = await openStats();
    await select("课表变化");
    const week = (label: string) => view.findAll("button").find(button => button.text() === label)!;
    expect(week("本周").attributes("aria-pressed")).toBe("true");
    expect(week("下周").attributes("aria-pressed")).toBe("false");
    await week("下周").trigger("click");
    await flushPromises();
    expect(requests.some(url => url.pathname === "/api/v1/hud/student-board" && url.searchParams.get("week") === "next")).toBe(true);
    expect(week("下周").attributes("aria-pressed")).toBe("true");
    expect(week("本周").attributes("aria-pressed")).toBe("false");
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^3\s*节$/);
    await view.get('[data-testid="stats-day-3"]').trigger("click");
    const agenda = view.get('[data-testid="stats-agenda"]');
    expect(agenda.get('a[href="/workbench?week=next&course=net"]').text()).toContain("计算机网络");
    expect(agenda.text()).not.toContain("操作系统原理");
    await week("本周").trigger("click");
    await flushPromises();
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^12\s*节$/);
  });

  it("separates unconfirmed Canvas submissions from the seven-day pending list", async () => {
    const { view, select } = await openStats();
    await select("近期空档");
    await flushPromises();
    const canvas = view.get('[data-testid="stats-canvas"]');
    expect(canvas.get('a[href="/workbench?assignment=today"]').attributes("aria-label")).toContain("虚拟内存实验");
    expect(canvas.get('a[href="/workbench?assignment=later"]').attributes("aria-label")).toContain("路由协议报告");
    expect(canvas.findAll("a").map(link => link.attributes("href"))).toEqual([
      "/workbench?canvas=pending", "/workbench?assignment=today", "/workbench?assignment=later",
      "/workbench?canvas=unknown",
    ]);
    expect(canvas.text()).toContain("1 项待确认");
    expect(canvas.get('a[href="/workbench?canvas=unknown"]').attributes("title")).toContain("提交状态未知的报告");
    expect(canvas.findAll('[data-testid="stats-plan-task"]')).toHaveLength(2);
    expect(canvas.text()).not.toMatch(/进程调度作业|已过期的晨间测验|期末综合设计/);
  });

  it("offers sign-in without displaying zero classes or assignments when signed out", async () => {
    const { view, requests } = await openStats(false);
    expect(view.get('button[data-testid="stats-login"]').isVisible()).toBe(true);
    expect(view.get('[data-testid="term-timeline"]').text()).toContain("第 7 教学周");
    expect(view.get('[data-testid="community-pulse"]').text()).toContain("嘉定班车延时");
    expect(requests.some(url => url.searchParams.get("week") === "next")).toBe(false);
    expect(view.find('[data-testid="stats-week-total"]').exists()).toBe(false);
    expect(view.find('[data-testid="stats-canvas"]').exists()).toBe(false);
    expect(view.find('[data-testid="semester-workload"]').exists()).toBe(false);
    expect(requests.some(url => url.pathname.endsWith("semester-workload"))).toBe(false);
    expect(view.text()).not.toMatch(/0\s*(节|门|项|份)/);
    expect(requests.some(url => url.pathname.includes("/hud/statistics"))).toBe(false);
  });

  it("filters real gaps by the chosen assignment and minimum duration, then restores the full week", async () => {
    const { view, select } = await openStats();
    await select("近期空档");
    await flushPromises();
    const gaps = view.get('[data-testid="stats-gaps"]');
    const rows = view.findAll('[data-testid="stats-plan-task"]');
    const count = () => gaps.findAll(".band button").length;
    const all = count();
    await rows[0]!.trigger("click");
    expect(gaps.text()).toContain("虚拟内存实验");
    expect(count()).toBe(2);
    await select("45 分钟");
    expect(count()).toBe(3);
    await select("2 小时");
    expect(count()).toBe(2);
    expect(gaps.get(".selected-gap").text()).toContain("13:30–15:30");
    await gaps.get('[aria-label="今天 18:30 至 21:45"]').trigger("click");
    expect(gaps.get(".selected-gap").text()).toContain("18:30–21:45");
    await rows[1]!.trigger("click");
    expect(gaps.text()).toContain("路由协议报告");
    expect(count()).toBeGreaterThan(1);
    await select("90 分钟");
    await gaps.get(".clear").trigger("click");
    expect(count()).toBe(all);
    expect(view.find('a[href="/portal?tab=library"]').exists()).toBe(true);
  });

  it("does not block the student's calendar on a stalled public feed", async () => {
    let resolve!: (response: Response) => void;
    const pending = new Promise<Response>(finish => { resolve = finish; });
    const { view, select } = await openStats(true, () => pending);
    expect(view.get('[data-testid="workload-detail"]').text()).toContain("已交的实验");
    await select("近期空档");
    expect(view.get('[data-testid="stats-canvas"]').text()).toContain("虚拟内存实验");
    expect(view.get('[data-testid="term-timeline"]').text()).toContain("距考试周");
    resolve(Response.json({}, { status: 503 }));
    await flushPromises();
    expect(view.text()).toContain("暂时无法获取社区趋势");
    expect(view.findAll('[data-testid="stats-plan-task"]')).toHaveLength(2);
  });

  it("refreshes both public and personal sources without resetting filters or leaking calendar data", async () => {
    const { view, requests, select } = await openStats();
    await select("近期空档");
    await flushPromises();
    await select("2 小时");
    await view.get('[aria-label="刷新统计"]').trigger("click");
    await flushPromises();
    const rereads = requests.filter(url => url.searchParams.has("refresh"));
    expect(rereads.find(url => url.pathname.endsWith("community-trends"))?.search).toBe("?refresh=true");
    expect(rereads.find(url => url.searchParams.get("week") === "this")?.searchParams.get("refresh")).toBe("all");
    expect(rereads.find(url => url.searchParams.get("week") === "next")?.searchParams.get("refresh")).toBe("jw");
    expect(view.get('[aria-label="最短空档"] button[aria-pressed="true"]').text()).toBe("2 小时");
    expect(requests.every(url => !url.href.includes("assignment="))).toBe(true);
  });
});
