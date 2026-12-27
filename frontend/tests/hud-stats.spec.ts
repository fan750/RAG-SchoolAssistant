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

async function openStats(authenticated = true) {
  const site = authenticated ? "authenticated" : "login_required";
  useAuthStore().authStatus.value = {
    appAuthenticated: authenticated, user: null, cliInstalled: true, checkedAt: now,
    sites: { jw: site, canvas: site, card: "unknown", space: "unknown" },
  };
  const requests: URL[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = new URL(input instanceof Request ? input.url : String(input), "https://test.local");
    requests.push(url);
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
      { path: "/workbench", name: "workbench", component: { template: "<div />" } },
    ],
  });
  await router.push("/stats");
  const view = mount(HudStatsView, { global: { plugins: [router] } });
  await flushPromises();
  return { view, requests };
}

describe("学生学习统计", () => {
  it("counts individual sections and opens the selected day's classes in the workbench", async () => {
    const { view, requests } = await openStats();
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
    const { view, requests } = await openStats();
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
    const { view } = await openStats();
    const canvas = view.get('[data-testid="stats-canvas"]');
    expect(canvas.get('a[href="/workbench?assignment=today"]').text()).toContain("虚拟内存实验");
    expect(canvas.get('a[href="/workbench?assignment=later"]').text()).toContain("路由协议报告");
    expect(canvas.findAll("a").map(link => link.attributes("href"))).toEqual([
      "/workbench?canvas=pending", "/workbench?assignment=today", "/workbench?assignment=later",
      "/workbench?assignment=unknown",
    ]);
    expect(canvas.text()).toContain("提交状态待确认");
    expect(canvas.get('a[href="/workbench?assignment=unknown"]').text()).toContain("提交状态未知的报告");
    expect(canvas.text()).not.toMatch(/进程调度作业|已过期的晨间测验|期末综合设计/);
  });

  it("offers sign-in without displaying zero classes or assignments when signed out", async () => {
    const { view, requests } = await openStats(false);
    expect(view.get('button[data-testid="stats-login"]').isVisible()).toBe(true);
    expect(view.find('[data-testid="stats-week-total"]').exists()).toBe(false);
    expect(view.find('[data-testid="stats-canvas"]').exists()).toBe(false);
    expect(view.text()).not.toMatch(/0\s*(节|门|项|份)/);
    expect(requests.some(url => url.pathname.includes("/hud/statistics"))).toBe(false);
  });
});
