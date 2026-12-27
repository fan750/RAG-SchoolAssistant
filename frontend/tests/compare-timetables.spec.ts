import { describe, expect, it } from "vitest";

import { parseStudentBoard } from "../src/api/studentBoard";
import { compareTimetables, isCrossCampusDay, weekMetrics } from "../src/utils/compareTimetables";
import { summarizeWeek } from "../src/utils/studyWeek";

function lesson(id: string, weekday: number, start = 1, end = start + 1) {
  return {
    id, course_name: "操作系统原理（实验）", teacher: "张老师", weekday,
    start_section: start, end_section: end, campus: "嘉定校区", room: "博楼 B204",
  };
}

function week(courses: unknown[], mode: "this" | "next" = "this") {
  const result = parseStudentBoard({
    generated_at: "2026-12-26T09:00:00+08:00",
    week_timetable: { week_mode: mode, courses },
  });
  if (!result.ok) throw new Error(result.reason);
  return summarizeWeek(result.value);
}

describe("compareTimetables", () => {
  it("ignores weekly IDs, calendar dates and equivalent spellings of times and locations", () => {
    const current = week([
      { ...lesson("a", 1), date: "2026-12-21", time_range: "8:00 — 09:35" },
      { ...lesson("b", 4), campus: "四平路校区", time_range: "2026-12-24 08:00-09:35" },
      { ...lesson("c", 5), time_range: "" },
    ]);
    const next = week([
      { ...lesson("d", 1), date: "2026-12-28", campus: "嘉定", room: "博楼B204", time_range: "08：00至09：35" },
      { ...lesson("e", 4), campus: "四平", time_range: "2026-12-31 08:00~09:35" },
      { ...lesson("f", 5), time_range: "08:00-09:35" },
    ], "next");
    expect(compareTimetables(current, next).changes).toEqual([]);
  });

  it("matches repeated classes by weekday and sections before looking for the unique remaining move", () => {
    const current = week([lesson("a", 1), lesson("b", 2), lesson("c", 4)]);
    const next = week([
      { ...lesson("moved", 5, 3), room: "南楼 201", campus: "四平路校区" },
      lesson("same", 1), { ...lesson("room", 4), room: "博楼 B205" },
    ], "next");
    const { changes } = compareTimetables(current, next);
    expect(changes).toMatchObject([
      { kind: "moved", before: { id: "b" }, after: { id: "moved", room: "南楼 201", courseName: "操作系统原理（实验）" } },
      { kind: "room", before: { id: "c" }, after: { id: "room" } },
    ]);
    expect(changes[0]?.before).toBe(current.days[1]?.courses[0]);
    expect(changes[0]?.after).toBe(next.days[4]?.courses[0]);
  });

  it("detects changed clocks, shortened sessions, and campus-only changes, ordered by the earlier slot", () => {
    const current = week([
      { ...lesson("a", 1), time_range: "08:00-09:35" },
      { ...lesson("b", 1, 5), course_name: "离散数学" },
      { ...lesson("c", 2), course_name: "软件工程" },
      { ...lesson("d", 7), course_name: "体测" },
    ]);
    const next = week([
      { ...lesson("a2", 1), time_range: "08:10 - 09:45" },
      { ...lesson("b2", 1, 5, 5), course_name: "离散数学" },
      { ...lesson("c2", 2), course_name: "软件工程", campus: "四平" },
      { ...lesson("d2", 1, 3), course_name: "体测" },
    ], "next");
    const { changes } = compareTimetables(current, next);
    expect(changes.map(change => [change.before?.id, change.kind])).toEqual([
      ["a", "moved"], ["d", "moved"], ["b", "moved"], ["c", "room"],
    ]);
  });

  it("keeps name or teacher changes separate even in the same classroom and time slot", () => {
    const current = week([lesson("a", 1), { ...lesson("b", 3), course_name: "操作系统" }]);
    const next = week([
      { ...lesson("aa", 1), teacher: "王老师" },
      { ...lesson("bb", 3), course_name: "操作系统原理" },
    ], "next");
    expect(compareTimetables(current, next).changes).toMatchObject([
      { kind: "removed", before: { id: "a" }, after: null },
      { kind: "added", before: null, after: { id: "aa" } },
      { kind: "removed", before: { id: "b" }, after: null },
      { kind: "added", before: null, after: { id: "bb" } },
    ]);
  });

  it("does not guess a pairing when two classes could have moved to the same new slot", () => {
    const current = week([lesson("a", 1), lesson("b", 3), lesson("c", 6)]);
    const next = week([lesson("aa", 1), lesson("d", 4)], "next");
    expect(compareTimetables(current, next).changes).toMatchObject([
      { kind: "removed", before: { id: "b" }, after: null },
      { kind: "added", before: null, after: { id: "d" } },
      { kind: "removed", before: { id: "c" }, after: null },
    ]);
  });

  it("cancels identical simultaneous records before reporting a classroom swap", () => {
    const current = week([lesson("a", 1), { ...lesson("b", 1), room: "博楼 B206" }]);
    const next = week([{ ...lesson("d", 1), room: "博楼 B206" }, { ...lesson("c", 1), room: "博楼 B207" }], "next");
    expect(compareTimetables(current, next).changes).toMatchObject([
      { kind: "room", before: { id: "a" }, after: { id: "c" } },
    ]);
  });

  it("counts distinct occupied sections and days while ignoring unknown or equivalent campuses", () => {
    const current = week([
      lesson("a", 1), { ...lesson("b", 1), campus: "嘉定" },
      { ...lesson("c", 1, 8, 10), campus: "四平路校区" },
      { ...lesson("d", 1, 11), campus: "沪西" },
      { ...lesson("e", 3), campus: "四平" }, { ...lesson("f", 3, 3), campus: "四平路校区" },
      { ...lesson("g", 3, 5), campus: "未知" },
    ]);
    const next = week([lesson("h", 7, 9, 9)], "next");
    expect(isCrossCampusDay(current.days[0]!.courses)).toBe(true);
    expect(isCrossCampusDay(current.days[2]!.courses)).toBe(false);
    expect(weekMetrics(current)).toEqual({ sections: 13, earlyDays: 2, eveningDays: 1, crossCampusDays: 1 });
    expect(compareTimetables(current, next)).toMatchObject({
      current: weekMetrics(current),
      next: { sections: 1, earlyDays: 0, eveningDays: 1, crossCampusDays: 0 },
    });
  });
});
