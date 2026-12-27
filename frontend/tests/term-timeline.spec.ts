import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { TermMilestones } from "../src/api/campusStats";
import TermTimeline from "../src/components/stats/TermTimeline.vue";
import { buildRouter } from "../src/router";

enableAutoUnmount(afterEach);

const autumn: TermMilestones = {
  status: "ok",
  source: "https://api.tongji.edu.cn/v1/rt/teaching_info/semester",
  fetchedAt: "2026-12-27T00:00:00Z",
  semester: "2026-2027第1学期",
  startDate: "2026-09-14",
  endDate: "2027-02-21",
  teachingWeekStart: 1,
  teachingWeekEnd: 16,
  examWeekStart: 17,
  examWeekEnd: 18,
  examStartDate: "2027-01-04",
  examEndDate: "2027-01-17",
  nextTermStartDate: "2027-02-22",
};

function render(today: string, overrides: Partial<TermMilestones> = {}) {
  return mount(TermTimeline, {
    attachTo: document.body,
    props: { today, term: { ...autumn, ...overrides } },
    global: { plugins: [buildRouter(true)] },
  });
}

describe("校历进度", () => {
  it("uses the official exam period across New Year and links to the personal schedule", async () => {
    const panel = render("2026-12-27");
    expect(panel.text()).toContain(autumn.semester);
    expect(panel.text()).toContain("第 15 教学周");
    expect(panel.findAll("[data-week]")).toHaveLength(23);
    expect(panel.get("[aria-current=date]").attributes("data-week")).toBe("15");
    expect(panel.get("a").text()).toContain("距考试周 8 天");
    expect(panel.get("a").text()).toContain("1月4日 – 1月17日");
    expect(panel.get("a").attributes("href")).toBe("/portal?tab=curriculum");
    await panel.get('[data-week="16"]').trigger("mouseenter");
    expect(panel.get('[role="tooltip"]').text()).toContain("12月28日 – 1月3日");
    await panel.get('[aria-label="校历周次"]').trigger("mouseleave");
    expect(panel.find('[role="tooltip"]').exists()).toBe(false);
    await panel.setProps({ today: "2027-01-03" });
    expect(panel.text()).toContain("第 16 教学周");
    expect(panel.text()).toContain("距考试周 1 天");
  });

  it("keeps partial first and last weeks within term dates, including keyboard exploration", async () => {
    const panel = render("2026-09-16", {
      startDate: "2026-09-16", endDate: "2027-02-18", teachingWeekStart: 2,
    });
    const week = (n: number) => panel.get(`[data-week="${n}"]`);
    expect(panel.text()).toContain("开学周");
    expect(panel.findAll('[tabindex="0"]')).toHaveLength(1);
    await week(1).trigger("focus");
    expect(panel.get('[role="tooltip"]').text()).toContain("9月16日 – 9月20日");
    await week(1).trigger("keydown", { key: "ArrowRight" });
    expect(document.activeElement).toBe(week(2).element);
    expect(panel.get('[role="tooltip"]').text()).toContain("9月21日 – 9月27日");
    await week(2).trigger("keydown", { key: "End" });
    expect(panel.get('[role="tooltip"]').text()).toContain("2月15日 – 2月18日");
    await week(23).trigger("keydown", { key: "ArrowLeft" });
    expect(document.activeElement).toBe(week(22).element);
    await week(22).trigger("keydown", { key: "Home" });
    expect(document.activeElement).toBe(week(1).element);
    await week(1).trigger("keydown", { key: "Escape" });
    expect(panel.find('[role="tooltip"]').exists()).toBe(false);
  });

  it("distinguishes exam weeks and the next term without assuming holiday dates", async () => {
    const panel = render("2027-01-04");
    expect(panel.get(".term strong").text()).toBe("考试周");
    expect(panel.text()).toContain("距考试周结束 13 天");
    expect(panel.text()).not.toContain("教学周");
    expect(panel.text()).not.toContain("个人考试");
    await panel.setProps({ today: "2027-01-17" });
    expect(panel.text()).toContain("考试周今天结束");
    await panel.setProps({ today: "2027-01-18" });
    expect(panel.text()).toContain("考试周后");
    expect(panel.text()).not.toMatch(/假期|放假|返校/);
    expect(panel.text()).toContain("距下学期开始 35 天");
    await panel.setProps({ today: "2027-02-21" });
    expect(panel.text()).toContain("距下学期开始 1 天");
    await panel.setProps({ today: "2027-02-22" });
    expect(panel.find("section").exists()).toBe(false);
  });

  it("uses only the official semester dates when no week ranges are available", async () => {
    const panel = render("2026-09-14", {
      status: "partial", teachingWeekStart: null, teachingWeekEnd: null, examWeekStart: null,
      examWeekEnd: null, examStartDate: null, examEndDate: null,
    });
    expect(panel.text()).toContain("学期第 1 周");
    expect(panel.text()).toContain("距下学期开始 161 天");
    expect(panel.text()).not.toMatch(/返校|开学|教学周|考试周|假期/);
    await panel.setProps({ term: { ...autumn, status: "unverified" } });
    expect(panel.find("section").exists()).toBe(false);
  });

  it("uses partial records without inventing teaching weeks or dates", async () => {
    const term = {
      ...autumn, status: "partial" as const, teachingWeekEnd: null, examEndDate: null,
      examWeekEnd: null, nextTermStartDate: null, semester: null,
    };
    const panel = render("2026-12-27", term);
    expect(panel.text()).toContain("学期第 15 周");
    expect(panel.text()).toContain("距考试周 8 天");
    expect(panel.text()).toContain("1月4日开始");
    expect(panel.text()).not.toContain("1月17日");
    await panel.setProps({ term: { ...term, examStartDate: null, examWeekStart: null } });
    expect(panel.text()).not.toContain("考试周");
    expect(panel.get("a").text()).toContain("查看考试安排");
    await panel.setProps({ term: { ...term, startDate: null } });
    expect(panel.find("section").exists()).toBe(false);
  });
});
