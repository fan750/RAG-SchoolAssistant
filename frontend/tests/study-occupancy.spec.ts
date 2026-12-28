import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import { parseStudentBoard } from "../src/api/studentBoard";
import StudyOccupancy from "../src/components/stats/StudyOccupancy.vue";
import { summarizeWeek } from "../src/utils/studyWeek";

enableAutoUnmount(afterEach);

function mountChart() {
  const result = parseStudentBoard({
    generated_at: "2026-04-08T10:15:00+08:00",
    week_timetable: { courses: [
      { id: "net", course_name: "计算机网络", room: "南楼 206", time_range: "10:00–11:35", weekday: 3, start_section: 3, end_section: 4 },
      { id: "seminar", course_name: "专题研讨", room: "北楼 301", weekday: 3, start_section: 4, end_section: 4 },
      { id: "lab", course_name: "软件工程实验", weekday: 7, start_section: 11, end_section: 12 },
    ] },
  });
  if (!result.ok) throw new Error(result.reason);
  const { days } = summarizeWeek(result.value);
  return mount(StudyOccupancy, { attachTo: document.body, props: { days, selected: 1 } });
}

describe("StudyOccupancy", () => {
  it("labels each weekday column in full and lists all twelve sections on the vertical axis", () => {
    const chart = mountChart();
    const headings = chart.findAll('[data-testid^="stats-day-"]');
    expect(headings.map(button => button.text())).toEqual([
      "周一0节", "周二0节", "周三2节", "周四0节", "周五0节", "周六0节", "周日2节",
    ]);
    expect(chart.findAll(".axis [data-section]").map(label => label.text())).toEqual([
      "第1节", "第2节", "第3节", "第4节", "第5节", "第6节",
      "第7节", "第8节", "第9节", "第10节", "第11节", "第12节",
    ]);
  });

  it("maps all 84 periods and previews real classes, conflicts and gaps without changing the selected day", async () => {
    const chart = mountChart();
    expect(chart.findAll('button[data-section]:not([data-section="0"])')).toHaveLength(84);
    const wed = chart.get('[data-weekday="3"]');
    const third = wed.get('[data-section="3"]');
    await third.trigger("mouseenter");
    const tip = () => chart.get('[role="tooltip"]').text();
    expect(tip()).toContain("计算机网络");
    expect(tip()).toContain("南楼 206");
    expect(tip()).toContain("10:00–11:35");
    expect(tip()).not.toContain("专题研讨");
    await third.trigger("mouseleave");
    expect(chart.find('[role="tooltip"]').exists()).toBe(false);
    await wed.get('[data-section="4"]').trigger("mouseenter");
    expect(tip()).toContain("计算机网络");
    expect(tip()).toContain("专题研讨");
    expect(tip()).toContain("北楼 301");
    await wed.get('[data-section="5"]').trigger("mouseenter");
    expect(tip()).toContain("空档");
    expect(tip()).toContain("13:30–14:15");
    expect(chart.emitted("select")).toBeUndefined();
  });

  it("commits the clicked weekday, including empty cells, and reflects the parent's selection", async () => {
    const chart = mountChart();
    const day = (weekday: number) => chart.get(`[data-testid="stats-day-${weekday}"]`);
    expect(day(1).attributes("aria-pressed")).toBe("true");
    await day(3).trigger("click");
    await chart.get('[data-weekday="7"] [data-section="12"]').trigger("click");
    await chart.get('[data-weekday="6"] [data-section="1"]').trigger("click");
    expect(chart.emitted("select")).toEqual([[3], [7], [6]]);
    await chart.setProps({ selected: 6 });
    expect(day(6).attributes("aria-pressed")).toBe("true");
    expect(day(1).attributes("aria-pressed")).toBe("false");
  });

  it("navigates across days and sections by keyboard and dismisses the preview with Escape", async () => {
    const chart = mountChart();
    const sat = chart.get('[data-testid="stats-day-6"]');
    await sat.trigger("keydown", { key: "End" });
    const last = chart.get('[data-weekday="6"] [data-section="12"]');
    expect(document.activeElement).toBe(last.element);
    await last.trigger("keydown", { key: "ArrowRight" });
    const sun = chart.get('[data-weekday="7"] [data-section="12"]');
    expect(document.activeElement).toBe(sun.element);
    expect(chart.get('[role="tooltip"]').text()).toContain("软件工程实验");
    await sun.trigger("keydown", { key: "Escape" });
    expect(chart.find('[role="tooltip"]').exists()).toBe(false);
    await sun.trigger("keydown", { key: "ArrowUp" });
    expect(document.activeElement).toBe(chart.get('[data-weekday="7"] [data-section="11"]').element);
    expect(chart.emitted("select")).toBeUndefined();
  });
});
