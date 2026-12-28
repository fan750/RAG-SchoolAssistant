import { describe, expect, it } from "vitest";

import { parseStudentBoard, type TimetableWeekMode } from "../src/api/studentBoard";
import { summarizeStudyPressure } from "../src/utils/studyPressure";

const sunday = new Date("2026-12-27T08:10:00+08:00");
const monday = new Date("2026-12-27T16:00:00Z");

function board(now: Date, courses: unknown[], items: unknown[] = [], week: TimetableWeekMode = "this") {
  const parsed = parseStudentBoard({
    generated_at: now.toISOString(),
    week_timetable: { week_mode: week, courses },
    canvas_todos: { status: "ok", items },
  });
  if (!parsed.ok) throw new Error(parsed.reason);
  return parsed.value;
}

function course(weekday: number, start_section: number, end_section: number, campus = "嘉定") {
  return { course_name: "课程", weekday, start_section, end_section, campus };
}

function task(title: string, due_at: string) {
  return { title, due_at, submitted: false };
}

describe("summarizeStudyPressure", () => {
  it("combines independently anchored weeks without shifting dated courses twice", () => {
    const current = board(sunday, [course(7, 1, 2), course(7, 5, 6), course(7, 11, 11)], [
      task("明天下午", "2026-12-28T07:00:00Z"),
      task("刚够", "2026-12-27T11:05:00+08:00"),
      task("差一分钟", "2026-12-27T11:04:00+08:00"),
      task("第七天", "2027-01-02T23:59:59+08:00"),
      task("第八天", "2027-01-03T00:00:00+08:00"),
    ]);
    const next = board(monday, [{ ...course(1, 1, 4), date: "2026-12-28" }], [], "next");
    const { days, assignments, nearestGap, incomplete } = summarizeStudyPressure(current, next, sunday);
    expect(incomplete).toBe(false);
    expect(days.map(d => d.date)).toEqual([
      "2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02",
    ]);
    expect(days.map(d => d.weekday)).toEqual([7, 1, 2, 3, 4, 5, 6]);
    expect(days.map(d => d.sections)).toEqual([5, 4, 0, 0, 0, 0, 0]);
    expect(days.map(d => d.deadlines.length)).toEqual([2, 1, 0, 0, 0, 0, 1]);
    expect(assignments.map(a => a.item.title)).toEqual(["差一分钟", "刚够", "明天下午", "第七天"]);
    expect(nearestGap).toEqual({ date: "2026-12-27", start: "09:35", end: "11:35", minutes: 120 });
    expect(assignments[0]?.gaps).toEqual([]);
    expect(assignments[1]?.gaps).toEqual([{ date: "2026-12-27", start: "09:35", end: "11:05", minutes: 90 }]);
    expect(assignments[2]?.gaps).toEqual([
      nearestGap,
      { date: "2026-12-27", start: "15:05", end: "17:05", minutes: 120 },
      { date: "2026-12-27", start: "18:30", end: "20:10", minutes: 100 },
      { date: "2026-12-28", start: "13:30", end: "15:00", minutes: 90 },
    ]);
    expect(assignments[3]?.gaps.at(-1)).toEqual({ date: "2027-01-02", start: "18:30", end: "21:45", minutes: 195 });
  });

  it("keeps only known, unsubmitted deadlines, without reserving a gap for a particular task", () => {
    const due = "2026-12-27T10:00:00+08:00";
    const current = board(sunday, [course(1, 1, 2)], [
      task("实验", due), task("报告", due),
      { ...task("已提交", due), submitted: true },
      { ...task("未知", due), submission_known: false },
      task("过期", "2026-12-27T08:09:59+08:00"),
      task("未定", "待通知"),
    ]);
    const { assignments, days } = summarizeStudyPressure(current, null, sunday);
    expect(days[0]?.deadlines.map(item => item.title)).toEqual(["实验", "报告"]);
    expect(assignments.map(a => a.gaps)).toEqual([
      [{ date: "2026-12-27", start: "08:10", end: "10:00", minutes: 110 }],
      [{ date: "2026-12-27", start: "08:10", end: "10:00", minutes: 110 }],
    ]);
  });

  it.each([
    [45, [45, 95, 120], [45, 95]],
    [90, [95, 120], [95]],
    [120, [120], []],
  ] as const)("applies a %i minute minimum after clipping to now and the deadline", (min, full, due) => {
    const now = new Date("2026-12-28T10:50:00+08:00");
    const current = board(now, [
      { ...course(1, 7, 8), time_range: "15:05–17:05" },
      { ...course(1, 9, 10), time_range: "18:30 - 19:45" },
    ], [task("晚课前", "2026-12-28T20:29:00+08:00")]);
    const pressure = summarizeStudyPressure(current, null, now, min);
    expect(pressure.days[0]?.gaps.map(gap => gap.minutes)).toEqual(full);
    expect(pressure.assignments[0]?.gaps.map(gap => gap.minutes)).toEqual(due);
    expect(pressure.incomplete).toBe(false);
  });

  it("splits all three teaching blocks, merges overlapping classes and counts shared sections once", () => {
    const current = board(monday, [course(1, 2, 6), course(1, 1, 4), course(1, 10, 12)]);
    const { days } = summarizeStudyPressure(current, null, monday);
    expect(days[0]?.sections).toBe(9);
    expect(days[0]?.gaps).toEqual([{ date: "2026-12-28", start: "15:05", end: "17:05", minutes: 120 }]);
    expect(days[1]?.gaps).toEqual([
      { date: "2026-12-29", start: "08:00", end: "11:35", minutes: 215 },
      { date: "2026-12-29", start: "13:30", end: "17:05", minutes: 215 },
      { date: "2026-12-29", start: "18:30", end: "21:45", minutes: 195 },
    ]);
  });

  it("uses actual end and start times between adjacent known campuses, including timetable clashes", () => {
    const current = board(monday, [
      course(1, 5, 6, "四平路校区"),
      { ...course(1, 3, 4, "四平"), time_range: "10:05–11:35", room: "南楼 203" },
      { ...course(1, 1, 2, "嘉定校区"), time_range: "8:00-09:30", room: "博楼 B101" },
      course(1, 7, 8, "未知"), course(1, 9, 10, "嘉定"),
      course(2, 1, 2, "四平"), course(2, 2, 3, "嘉定"),
    ]);
    const { days } = summarizeStudyPressure(current, null, monday);
    expect(days[0]?.transfers).toMatchObject([{ from: { room: "博楼 B101" }, to: { room: "南楼 203" }, minutes: 35 }]);
    expect(days[1]?.transfers[0]?.minutes).toBe(-45);
  });

  it("only flags deadlines whose window reaches a missing or unsynced week", () => {
    const current = board(sunday, [course(7, 1, 12)], [
      task("今晚", "2026-12-27T23:59:00+08:00"),
      task("明天", "2026-12-28T18:00:00+08:00"),
    ]);
    const next = board(sunday, [course(1, 1, 2)], [], "next");
    for (const missing of [null, current, board(sunday, [], [], "next"), {
      ...next, sources: { jw: { status: "syncing", refreshing: true, fetchedAt: null } },
    }]) {
      const result = summarizeStudyPressure(current, missing, sunday);
      expect(result.incomplete).toBe(true);
      expect(result.nearestGap).toBeNull();
      expect(result.days[1]).toMatchObject({ incomplete: true, gaps: [], weekday: 1, date: "2026-12-28" });
      expect(result.assignments).toMatchObject([{ incomplete: false, gaps: [] }, { incomplete: true, gaps: [] }]);
    }
  });

  it("retains verified gaps before a missing week and skips elapsed teaching blocks", () => {
    const now = new Date("2026-12-27T18:31:10+08:00");
    const current = board(now, [course(1, 1, 2)], [task("明早", "2026-12-28T11:00:00+08:00")]);
    const result = summarizeStudyPressure(current, null, now);
    expect(result.nearestGap).toEqual({ date: "2026-12-27", start: "18:32", end: "21:45", minutes: 193 });
    expect(result.assignments[0]).toMatchObject({ incomplete: true, gaps: [result.nearestGap] });
  });

  it("uses an explicitly verified empty teaching week, not an absent one", () => {
    const empty = board(monday, []);
    const ready = { ...empty, sources: { jw: { status: "ok", refreshing: false, fetchedAt: monday.toISOString() } } };
    expect(summarizeStudyPressure(empty, null, monday).incomplete).toBe(true);
    const result = summarizeStudyPressure(ready, null, monday);
    expect(result.incomplete).toBe(false);
    expect(result.days[0]?.gaps).toHaveLength(3);
  });

  it("starts the search on the next covered day when today's last block has ended", () => {
    const now = new Date("2026-12-27T21:45:00+08:00");
    const current = board(now, [course(1, 1, 2)], [task("明早", "2026-12-28T09:30:00+08:00")]);
    const next = board(now, [course(1, 3, 4)], [], "next");
    const result = summarizeStudyPressure(current, next, now);
    expect(result.days[0]?.gaps).toEqual([]);
    expect(result.nearestGap).toEqual({ date: "2026-12-28", start: "08:00", end: "10:00", minutes: 120 });
    expect(result.assignments[0]?.gaps).toEqual([{ date: "2026-12-28", start: "08:00", end: "09:30", minutes: 90 }]);
  });
});
