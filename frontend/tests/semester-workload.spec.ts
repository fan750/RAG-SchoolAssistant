import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { SemesterWorkload, WorkloadWeek } from "../src/api/campusStats";
import SemesterWorkloadView from "../src/components/stats/SemesterWorkload.vue";

enableAutoUnmount(afterEach);

const first: WorkloadWeek = {
  week: 1, startDate: "2026-12-21", endDate: "2026-12-27", sections: 7, assignments: 1, exams: 0,
  courses: [{ title: "网页设计", sections: 2 }, { title: "操作系统原理", sections: 5 }],
  events: [{ kind: "assignment", title: "页面设计", course: "网页设计", date: "2026-12-23" }],
};
const second: WorkloadWeek = {
  week: 2, startDate: "2026-12-28", endDate: "2027-01-03", sections: 4, assignments: 3, exams: 2,
  courses: [{ title: "机器学习", sections: 4 }],
  events: [
    { kind: "exam", title: "线性代数", course: null, date: "2027-01-03" },
    { kind: "exam", title: "机器学习", course: null, date: "2026-12-29" },
    { kind: "assignment", title: "实验报告", course: "机器学习", date: "2026-12-28" },
    { kind: "assignment", title: "特征提取", course: "计算机视觉", date: "2027-01-02" },
    { kind: "assignment", title: "分页管理", course: "操作系统原理", date: "2026-12-31" },
  ],
};
const third: WorkloadWeek = {
  week: 3, startDate: "2027-01-04", endDate: "2027-01-10", sections: 0, assignments: 0, exams: 0,
  courses: [], events: [],
};
const term: SemesterWorkload = {
  status: "ok", semester: "冬学期", isDemoData: false, undatedExamCourses: 0, fetchedAt: "2026-12-23T01:42:00Z",
  sources: { jw: "ok", canvas: "ok", exams: "ok" }, weeks: [first, second, third],
};

function render(overrides: Partial<SemesterWorkload> = {}) {
  const view = mount(SemesterWorkloadView, {
    attachTo: document.body, props: { workload: { ...term, ...overrides }, today: "2026-12-23" },
  });
  const week = (n: number) => view.get('[data-workload-week="' + n + '"]');
  const metric = (name: string) => view.get('[data-metric="' + name + '"]');
  const details = () => view.get('[data-testid="workload-detail"]');
  const peak = () => view.get('[data-testid="workload-peak"]').text();
  return { view, week, metric, details, peak };
}

describe("学期课业", () => {
  it("opens the busiest deadline and exam week and orders its events across New Year", async () => {
    const { week, details, peak } = render();
    expect(week(1).attributes("aria-current")).toBe("date");
    expect(week(2).attributes("aria-pressed")).toBe("true");
    expect(week(2).attributes("aria-label")).toContain("3 项作业、2 场考试");
    expect(peak()).toBe("第 2 周最高 · 5 项");
    expect(details().text()).toContain("12/28 – 1/3");
    expect(details().findAll(".event strong").map(row => row.text())).toEqual([
      "实验报告", "机器学习", "分页管理", "特征提取",
    ]);
    await details().get('[aria-label="学期明细下一页"]').trigger("click");
    expect(details().get(".event strong").text()).toBe("线性代数");
    await week(1).trigger("click");
    expect(details().text()).toContain("页面设计");
    expect(peak()).toContain("第 2 周");
    await week(2).trigger("click");
    expect(details().find(".event strong").text()).toBe("实验报告");
  });

  it("switches metrics and explains full course titles and section counts without combining units", async () => {
    const { metric, week, details, peak } = render();
    await metric("sections").trigger("click");
    expect(peak()).toBe("第 1 周最高 · 7 节");
    expect(week(1).attributes("aria-pressed")).toBe("true");
    expect(details().findAll(".event").map(row => row.text())).toEqual(["操作系统原理5 节", "网页设计2 节"]);
    await metric("exams").trigger("click");
    expect(peak()).toBe("第 2 周最高 · 2 场");
    expect(details().findAll(".event strong").map(row => row.text())).toEqual(["机器学习", "线性代数"]);
    await metric("assignments").trigger("click");
    expect(peak()).toBe("第 2 周最高 · 3 项");
    expect(details().findAll(".event")).toHaveLength(3);
    expect(details().text()).not.toContain("线性代数");
  });

  it("marks ties and lets keyboard users inspect empty weeks without losing the current week", async () => {
    const { view, week, details, peak } = render({ weeks: [first, { ...second, assignments: 1, exams: 0, events: [
      { kind: "assignment", title: "实验报告", course: "机器学习", date: "2026-12-28" },
    ] }, third] });
    expect(peak()).toContain("第 1、2 周并列最高");
    expect(view.findAll('[data-workload-week][tabindex="0"]')).toHaveLength(1);
    await week(1).trigger("keydown", { key: "ArrowRight" });
    expect(document.activeElement).toBe(week(2).element);
    expect(details().text()).toContain("实验报告");
    await week(2).trigger("keydown", { key: "End" });
    expect(details().text()).toContain("该周暂无已公布的作业与考试");
    expect(week(1).attributes("aria-current")).toBe("date");
    await week(3).trigger("keydown", { key: "Home" });
    expect(document.activeElement).toBe(week(1).element);
  });

  it("uses only available metrics and leaves unsynced weeks unknown", async () => {
    const { view, week, metric, details, peak } = render({
      status: "partial", sources: { jw: "ok", canvas: "partial", exams: "syncing" },
      weeks: [{ ...first, exams: null }, { ...third, exams: null, assignments: null }],
    });
    expect(metric("total").attributes("disabled")).toBeDefined();
    expect(metric("exams").attributes("disabled")).toBeDefined();
    expect(metric("assignments").attributes("aria-pressed")).toBe("true");
    expect(peak()).toContain("已知最高");
    expect(details().text()).toContain("考试 同步中");
    expect(week(3).text()).toContain("—");
    await week(3).trigger("click");
    expect(details().text()).toContain("尚未同步");
    await view.setProps({ workload: term });
    expect(metric("total").attributes("aria-pressed")).toBe("true");
    expect(peak()).toBe("第 2 周最高 · 5 项");
  });

  it("keeps the full assignment timeline visible when only a few exam weeks have loaded", async () => {
    const { metric, week, peak } = render({
      status: "partial", sources: { jw: "ok", canvas: "ok", exams: "partial" },
      weeks: [{ ...first, exams: null }, second, { ...third, exams: null }],
    });
    expect(metric("assignments").attributes("aria-pressed")).toBe("true");
    expect(week(1).attributes("aria-label")).toContain("作业 1 项");
    expect(peak()).toContain("3 项");
    await metric("total").trigger("click");
    expect(peak()).toContain("已知最高");
    expect(week(1).text()).toContain("—");
    expect(week(2).text()).toContain("5");
  });

  it("keeps undated courses outside scheduled exam totals", async () => {
    const { view, metric, peak, week } = render({ undatedExamCourses: 5 });
    expect(peak()).toContain("5 项");
    expect(view.get(".undated").text()).toContain("5 门未列时间");
    await metric("exams").trigger("click");
    expect(peak()).toContain("2 场");
    expect(week(1).attributes("aria-label")).toContain("考试 0 场");
    await metric("assignments").trigger("click");
    expect(view.find(".undated").exists()).toBe(false);
  });

  it("does not promote all-zero weeks to peaks or report a missing record as zero", async () => {
    const { view, peak } = render({ weeks: [third] });
    expect(peak()).toContain("暂无已公布");
    expect(view.find(".peak").exists()).toBe(false);
    const pending = { ...third, sections: null, assignments: null, exams: null };
    await view.setProps({ workload: { ...term, weeks: [pending], status: "syncing" } });
    expect(view.text()).toContain("正在同步学期安排");
    expect(view.text()).not.toMatch(/最高|0\s*[项场节]/);
    await view.setProps({ workload: { ...term, weeks: [], status: "unavailable" } });
    expect(view.text()).toContain("暂未获取学期安排");
  });
});
