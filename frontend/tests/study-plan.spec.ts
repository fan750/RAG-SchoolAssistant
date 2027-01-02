import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { parseStudentBoard } from "../src/api/studentBoard";
import DeadlineWindows from "../src/components/stats/DeadlineWindows.vue";
import TomorrowPack from "../src/components/stats/TomorrowPack.vue";
import { studyPlan } from "../src/utils/studyPlan";
import { summarizeStudyPressure } from "../src/utils/studyPressure";

const now = new Date("2026-12-27T08:00:00+08:00");
const lab = { course_name: "物理实验", weekday: 1, start_section: 1, end_section: 2 };
const tomorrow = "2026-12-27T16:05:00Z";
const exam = { kind: "exam", title: "数学", date: "2026-12-28", course: null } as const;

function board(items: unknown[], courses: unknown[], week = "this") {
  const parsed = parseStudentBoard({
    generated_at: now.toISOString(),
    week_timetable: { week_mode: week, courses },
    canvas_todos: { status: "ok", items },
  });
  if (!parsed.ok) throw new Error(parsed.reason);
  return parsed.value;
}

function task(id: string, title: string, due_at: string | null) {
  return { id, title, course_id: "10", due_at, url: "https://canvas.tongji.edu.cn/" + id, submitted: false };
}

enableAutoUnmount(afterEach);
afterEach(() => vi.unstubAllGlobals());

describe("建议安排", () => {
  it("orders work by deadline without double-booking the same free period or consuming time for impossible tasks", () => {
    const due = "2026-12-27T11:35:00+08:00";
    const current = board([
      task("2", "实验", due),
      task("1", "报告", "2026-12-27T09:30:00+08:00"),
      task("0", "太晚", "2026-12-27T09:29:59+08:00"),
      { ...task("3", "状态未知", due), submission_known: false },
      { ...task("4", "已交", due), submitted: true },
      task("5", "未定", null),
    ], [lab]);
    const plan = studyPlan(summarizeStudyPressure(current, null, now), [], 90);
    expect(plan.map(task => task.title)).toEqual(["太晚", "报告", "实验"]);
    expect(plan[0]?.slot).toBeUndefined();
    expect(plan[1]?.slot?.start).toBe(now.getTime());
    expect(plan[1]?.slot?.end).toBe(Date.parse("2026-12-27T09:30:00+08:00"));
    expect(plan[2]?.slot?.start).toBeGreaterThanOrEqual(Date.parse("2026-12-27T09:30:00+08:00"));
    expect(plan[2]?.slot?.end).toBeLessThanOrEqual(Date.parse(due));
  });

  it("keeps the interval between campuses, unknown days and the entire exam date out of the plan", () => {
    const current = board([task("1", "作业", "2026-12-30T09:30:00+08:00")], [
      { ...lab, weekday: 7, campus: "嘉定", time_range: "08:00–09:35" },
      { ...lab, weekday: 7, campus: "四平", time_range: "13:30–17:05" },
      { ...lab, weekday: 7, campus: "四平", time_range: "20:00–21:45" },
    ]);
    const next = board([], [lab], "next");
    const plan = studyPlan(summarizeStudyPressure(current, next, now), [exam], 90);
    expect(plan[0]?.title).toContain("数学");
    expect(plan[0]?.slot?.start).toEqual(Date.parse("2026-12-27T18:30:00+08:00"));
    expect(plan[1]?.slot?.start).toEqual(Date.parse("2026-12-29T08:00:00+08:00"));
    expect(studyPlan(summarizeStudyPressure(current, null, now), [exam], 90)[1]?.slot).toBeUndefined();
  });

  it("updates the linked suggestion when changing the selected duration", async () => {
    const current = board([task("1", "报告", "2026-12-27T09:29:00+08:00")], [lab]);
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: "/workbench", component: { template: "<div/>" } },
      { path: "/portal", component: { template: "<div/>" } },
    ] });
    await router.push("/workbench");
    const view = mount(DeadlineWindows, {
      props: { current, next: null, now, workload: null }, global: { plugins: [router] },
    });
    const suggestion = view.get('[aria-label="建议安排"] a[href="/workbench?assignment=1"]');
    expect(suggestion.text()).not.toContain("08:00");
    await view.get('[aria-label="最短空档"] button').trigger("click");
    expect(suggestion.text()).toContain("今天 08:00–08:45");
  });
});

describe("明天要带什么", () => {
  it("loads only tomorrow's due work and class requirements on request, with literal evidence and source links", async () => {
    const current = board([
      task("1", "明早截止", tomorrow),
      { ...task("2", "实验预习", null), course_name: lab.course_name + " 42034401" },
      task("3", "其他课", null),
      { ...task("4", "往期作业", "2026-12-26T10:00:00Z"), course_name: lab.course_name },
    ], [lab]);
    const next = board([], [lab], "next");
    const fetcher = vi.fn(async (url: string) => url.endsWith("/1")
      ? Response.json({}, { status: 503 })
      : Response.json({
        status: "ok", title: "实验预习", original: "请自备护目镜、实验服。无需携带电脑。按时提交报告。",
        facts: [{ label: "AI", text: "请带身份证。" }], source_url: "https://canvas.tongji.edu.cn/courses/10/assignments/2",
      }));
    vi.stubGlobal("fetch", fetcher);
    const view = mount(TomorrowPack, { props: { board: current, next, now } });
    expect(fetcher).not.toHaveBeenCalled();
    expect(view.text()).not.toMatch(/其他课|往期作业/);
    await view.get("button").trigger("click");
    await flushPromises();
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual(["/api/v1/insights/canvas/10/1", "/api/v1/insights/canvas/10/2"]);
    expect(view.get("label").text()).toBe("请自备护目镜、实验服。");
    expect(view.text()).not.toMatch(/电脑|报告|身份证/);
    expect(view.text()).toContain("暂时无法读取原文");
    expect(view.findAll("a").map(a => a.attributes("href"))).toEqual([
      "https://canvas.tongji.edu.cn/1", "https://canvas.tongji.edu.cn/courses/10/assignments/2",
    ]);
    await view.get('input[type="checkbox"]').setValue(true);
    await view.setProps({ now: new Date("2026-12-27T16:00:00Z") });
    expect(view.text()).not.toMatch(/实验预习|护目镜/);
  });
});
