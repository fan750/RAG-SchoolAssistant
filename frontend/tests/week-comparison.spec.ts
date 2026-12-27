import { enableAutoUnmount, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";
import { parseStudentBoard, type StudentBoardData, type TimetableWeekMode } from "../src/api/studentBoard";
import WeekComparison from "../src/components/stats/WeekComparison.vue";

enableAutoUnmount(afterEach);

const currentCourses = [
  { id: "os1", course_name: "操作系统原理", weekday: 1, start_section: 1, end_section: 2, campus: "嘉定", room: "济事楼109" },
  { id: "pe", course_name: "体育专项", weekday: 1, start_section: 5, end_section: 6, campus: "四平路", room: "体育馆" },
  { id: "db1", course_name: "数据库系统", weekday: 3, start_section: 9, end_section: 11, room: "博楼201" },
];
const nextCourses = [
  { id: "os2", course_name: "操作系统原理", weekday: 2, start_section: 3, end_section: 4, campus: "嘉定", room: "济事楼109" },
  { id: "db2", course_name: "数据库系统", weekday: 3, start_section: 9, end_section: 11, room: "博楼302" },
  { id: "ai", course_name: "人工智能导论", weekday: 5, start_section: 5, end_section: 5, room: "智信馆" },
];

function board(mode: TimetableWeekMode, courses: unknown[], status = "ok", refreshing = false) {
  const data = parseStudentBoard({
    generated_at: "2026-04-08T15:00:00+08:00",
    sources: { jw: { status, refreshing } },
    week_timetable: { week_mode: mode, today_weekday: 3, courses },
  });
  if (!data.ok) throw new Error(data.reason);
  return data.value;
}

async function open(current: StudentBoardData, next: StudentBoardData | null) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/workbench", component: { template: "<div/>" } }],
  });
  await router.push("/workbench");
  return mount(WeekComparison, { props: { current, next }, global: { plugins: [router] } });
}

describe("课表变化", () => {
  it("compares actual period counts and dates, and links to each week's course", async () => {
    const view = await open(board("this", currentCourses), board("next", nextCourses));
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^7\s*节$/);
    expect(view.get('[aria-label="课时"]').text()).toContain("下周少1节");
    expect(view.get('[aria-label="早八"]').text()).toContain("下周少1天");
    expect(view.get('[aria-label="晚课"]').text()).toContain("持平");
    expect(view.get('[aria-label="跨校区"]').text()).toContain("下周少1天");
    const differences = view.get(".differences");
    expect(differences.text()).not.toMatch(/取消|调课/);
    for (const label of ["时间不同", "地点不同", "仅本周", "仅下周"]) {
      expect(differences.text()).toContain(label);
    }
    expect(differences.get('a[href="/workbench?week=this&course=os1"]').text()).toContain("周一 08:00–09:35");
    expect(differences.get('a[href="/workbench?week=next&course=os2"]').text()).toContain("周二 10:00–11:35");
    expect(differences.get('a[href="/workbench?week=this&course=db1"]').text()).toContain("博楼201");
    expect(differences.get('a[href="/workbench?week=next&course=db2"]').text()).toContain("博楼302");

    const agenda = view.get('[data-testid="stats-agenda"]');
    expect(agenda.text()).toContain("数据库系统");
    const crossCampusDay = agenda.get(".transfers button");
    expect(crossCampusDay.text()).toContain("周一");
    await crossCampusDay.trigger("click");
    expect(agenda.text()).toContain("济事楼109");
    expect(agenda.text()).toContain("四平路 · 体育馆");
    await view.get('[data-testid="stats-day-3"]').trigger("click");
    await view.findAll(".hud-seg-pill")[1]!.trigger("click");
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^6\s*节$/);
    expect(agenda.get('a[href="/workbench?week=next&course=db2"]').text()).toContain("博楼302");
    await view.get('[data-testid="stats-day-7"]').trigger("click");
    expect(agenda.text()).toContain("当天没有排课");
  });

  it.each([
    ["syncing", true], ["partial", false], ["stale", false], ["ok", true], ["unavailable", false],
  ] as const)("does not infer changes from incomplete upcoming data (%s, refreshing %s)", async (status, refreshing) => {
    const view = await open(board("this", currentCourses), board("next", nextCourses, status, refreshing));
    expect(view.text()).toContain("暂不比较");
    expect(view.text()).not.toMatch(/仅本周|仅下周|下周[多少]|地点不同|时间不同|持平/);
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^7\s*节$/);
  });

  it("keeps the available week visible while distinguishing missing data from a confirmed empty week", async () => {
    const view = await open(board("this", currentCourses), null);
    expect(view.text()).toContain("下周课表暂未同步");
    expect(view.text()).not.toContain("仅本周");
    expect(view.get('[data-testid="stats-agenda"]').text()).toContain("数据库系统");
    await view.setProps({ next: board("next", []) });
    expect(view.text()).toContain("仅本周");
    await view.findAll(".hud-seg-pill")[1]!.trigger("click");
    expect(view.get('[data-testid="stats-week-total"]').text()).toMatch(/^0\s*节$/);
    expect(view.get('[data-testid="stats-agenda"]').text()).toContain("下周没有排课");
  });

  it("does not treat today's finished banner as confirmation that next week is empty", async () => {
    const data = board("next", []);
    const next = { ...data, sources: {}, currentOrNextClass: { ...data.currentOrNextClass, state: "done_today" as const } };
    const view = await open(board("this", currentCourses), next);
    expect(view.text()).toContain("下周课表暂未同步");
    expect(view.text()).not.toContain("仅本周");
  });

  it("can inspect next week when this week has not loaded and then show matching weeks", async () => {
    const view = await open(board("this", [], "syncing"), board("next", nextCourses));
    expect(view.text()).toContain("本周课表同步中");
    expect(view.text()).not.toContain("仅下周");
    expect(view.get('[data-testid="stats-agenda"]').text()).toContain("操作系统原理");
    expect(view.get('button[aria-pressed="true"]').text()).toBe("下周");
    await view.setProps({ current: board("this", nextCourses) });
    expect(view.text()).toContain("两周排课相同");
  });
});
