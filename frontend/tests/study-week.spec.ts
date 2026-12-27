import { describe, expect, expectTypeOf, it } from "vitest";

import { parseStudentBoard, type TimetableWeekMode } from "../src/api/studentBoard";
import { summarizeDeadlines, summarizeWeek } from "../src/utils/studyWeek";

function readBoard(raw: unknown) {
  const parsed = parseStudentBoard(raw);
  if (!parsed.ok) throw new Error(parsed.reason);
  return parsed.value;
}

function board(courses: unknown[], weekMode: TimetableWeekMode = "this", generatedAt = "2025-12-28T16:00:00Z") {
  return readBoard({
    generated_at: generatedAt,
    week_timetable: { week_mode: weekMode, courses },
  });
}

describe("summarizeWeek", () => {
  it.each([
    ["2025-12-28T15:59:59Z", "this", "2025-12-22"],
    ["2025-12-28T15:59:59Z", "next", "2025-12-29"],
    ["2025-12-28T16:00:00Z", "this", "2025-12-29"],
    ["2025-12-28T16:00:00Z", "next", "2026-01-05"],
  ] as const)("uses Shanghai calendar weeks at %s (%s)", (generatedAt, mode, expected) => {
    const result = summarizeWeek(board([], mode, generatedAt));
    expect(result.weekStart).toBe(expected);
    expect(result).toMatchObject({ sectionCount: 0, courseCount: 0, activeDays: 0, courseLoads: [] });
    expect(result.days[0]).toEqual({
      weekday: 1, date: expected, sections: 0, courses: [],
      free: [{ from: 1, to: 4 }, { from: 5, to: 8 }],
    });
  });

  it("anchors the selected week to an actual course date, even after a week rollover", () => {
    const result = summarizeWeek(board([
      { course_name: "实验", weekday: 1, start_section: 3, end_section: 3 },
      { course_name: "高数", weekday: 7, date: "2026-01-04", start_section: 1, end_section: 2 },
    ], "next"));
    expect(result.weekStart).toBe("2025-12-29");
    expect(result.days.map((day) => day.date)).toEqual([
      "2025-12-29", "2025-12-30", "2025-12-31", "2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04",
    ]);
    expect(result.days.map((day) => day.sections)).toEqual([1, 0, 0, 0, 0, 0, 2]);
  });

  it.each(["日期未知", "2026-02-29", "2026-13-01", "2026-01-01T00:00:00Z"])(
    "falls back to the course weekday for invalid calendar date %s", (date) => {
      const data = board([{ course_name: "实验", weekday: 3, date, start_section: 1, end_section: 2 }]);
      expect(data.weekTimetable.courses[0]?.date).toBeNull();
      expect(summarizeWeek(data).days[2]).toMatchObject({ date: "2025-12-31", sections: 2 });
    },
  );

  it.each(["日期未知", "2026-02-30T10:00:00Z", "2026-01-01T27:00:00Z"])(
    "uses a valid fallback for invalid generatedAt %s", (generatedAt) => {
      const data = board([], "this", generatedAt);
      expect(data.generatedAt).not.toBe(generatedAt);
      expect(summarizeWeek(data).days).toHaveLength(7);
    },
  );

  it("counts conflicting periods once while preserving each course's own workload", () => {
    const data = board([
      { id: "physics", course_name: "物理", weekday: 2, start_section: 3, end_section: 5 },
      { id: "math-2", course_name: "高数", weekday: 2, start_section: 2, end_section: 3 },
      { id: "math-1", course_name: "高数", weekday: 2, start_section: 1, end_section: 2 },
      { id: "math-3", course_name: "高数", weekday: 6, start_section: 1, end_section: 2 },
    ]);
    const result = summarizeWeek(data);
    expect(result).toMatchObject({
      sectionCount: 7, courseCount: 2, activeDays: 2,
      courseLoads: [
        { courseId: "math-1", name: "高数", sections: 5 },
        { courseId: "physics", name: "物理", sections: 3 },
      ],
    });
    expect(result.days[1]?.courses.map((course) => course.startSection)).toEqual([1, 2, 3]);
    expect(data.weekTimetable.courses[0]?.courseName).toBe("物理");
    expect(result.days[1]?.free).toEqual([{ from: 6, to: 8 }]);
  });

  it("keeps free periods inside each half day and counts evening classes only as occupied time", () => {
    const result = summarizeWeek(board([
      { course_name: "英语", weekday: 1, start_section: 1, end_section: 3 },
      { course_name: "体育", weekday: 1, start_section: 6, end_section: 8 },
      { course_name: "研讨", weekday: 1, start_section: 10, end_section: 12 },
      { course_name: "设计", weekday: 2, start_section: 3, end_section: 6 },
    ]));
    expect(result.days[0]).toMatchObject({ sections: 9, free: [] });
    expect(result.days[1]?.free).toEqual([{ from: 1, to: 2 }, { from: 7, to: 8 }]);
    expect(result.sectionCount).toBe(13);
  });
});

describe("summarizeDeadlines", () => {
  const now = new Date("2025-12-30T15:30:00Z");

  it("groups pending work by Shanghai calendar day and orders it by the deadline", () => {
    const { canvasTodos } = readBoard({ canvas_todos: { items: [
      { title: "第八天", due_at: "2026-01-05T16:00:00Z", submitted: false },
      { title: "第七天", due_at: "2026-01-05T23:59:59+08:00", submitted: false },
      { title: "明天零点", due_at: "2025-12-30T16:00:00Z", submitted: false },
      { title: "今晚", due_at: "2025-12-30T23:40:00+08:00", submitted: false },
      { title: "此刻", due_at: "2025-12-30T15:30:00Z", submitted: false },
      { title: "今天已过期", due_at: "2025-12-30T15:29:59Z", submitted: false },
    ] } });
    const result = summarizeDeadlines(canvasTodos, now);
    expectTypeOf(result.days).items.toHaveProperty("items").items.toHaveProperty("dueAt").toEqualTypeOf<string>();
    expectTypeOf(result.upcoming).items.toHaveProperty("dueAt").toEqualTypeOf<string>();
    expectTypeOf(result.unknown).items.toHaveProperty("dueAt").toEqualTypeOf<string>();
    expect(result.days.map((day) => day.date)).toEqual([
      "2025-12-30", "2025-12-31", "2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05",
    ]);
    expect(result.days.map((day) => day.items.length)).toEqual([2, 1, 0, 0, 0, 0, 1]);
    expect(result.upcoming.map((item) => item.title)).toEqual(["此刻", "今晚", "明天零点", "第七天"]);
    expect(result.unknown).toEqual([]);
  });

  it("separates unknown submissions and skips submitted work or unusable deadlines", () => {
    const due_at = "2025-12-31T09:00:00+08:00";
    const { canvasTodos } = readBoard({ canvas_todos: { items: [
      { title: "已交", due_at, submitted: true },
      { title: "已确认未交", due_at, submitted: false },
      { title: "提交状态未知", due_at, submitted: false, submission_known: false },
      { title: "没有状态", due_at: "2025-12-30T23:55:00+08:00" },
      { title: "未知已过期", due_at: "2025-12-30T12:00:00Z", submitted: null },
      { title: "未知超出七天", due_at: "2026-01-06T00:00:00+08:00", submitted: null },
      { title: "截止时间错误", due_at: "待发布", submitted: false },
      { title: "没有截止时间", due_at: null, submitted: false },
    ] } });
    const result = summarizeDeadlines(canvasTodos, now);
    expect(result.unknown.map((item) => item.title)).toEqual(["没有状态", "提交状态未知"]);
    expect(result.upcoming.map((item) => item.title)).toEqual(["已确认未交"]);
    expect(result.days.map((day) => day.items.length)).toEqual([0, 1, 0, 0, 0, 0, 0]);
  });
});
