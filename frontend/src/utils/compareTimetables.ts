import { normalizeCampus } from "../api/campus_deep";
import type { StudentCourseSlot } from "../api/studentBoard";
import type { summarizeWeek } from "./studyWeek";
import { TONGJI_SECTIONS } from "./timetable";

type Week = ReturnType<typeof summarizeWeek>;

export interface TimetableChange {
  readonly kind: "moved" | "room" | "added" | "removed";
  readonly before: StudentCourseSlot | null;
  readonly after: StudentCourseSlot | null;
}

export interface TimetableMetrics {
  readonly sections: number;
  readonly earlyDays: number;
  readonly eveningDays: number;
  readonly crossCampusDays: number;
}

export function compareTimetables(current: Week, next: Week) {
  const before = lessons(current);
  const after = lessons(next);
  const changes: TimetableChange[] = [];

  // 完全相同的重复记录可逐一抵消，其余记录只有双向唯一才配对。
  for (const old of before) {
    const same = [...after].find(row =>
      row.slot === old.slot && row.time === old.time && row.location === old.location);
    if (same) {
      before.delete(old);
      after.delete(same);
    }
  }
  for (const key of ["slot", "course"] as const) {
    for (const old of before) {
      const matches = [...after].filter(row => row[key] === old[key]);
      if (matches.length !== 1 || [...before].some(row => row !== old && row[key] === old[key])) continue;
      const replacement = matches[0]!;
      const moved = old.slot !== replacement.slot || (old.time && replacement.time && old.time !== replacement.time);
      if (moved || old.location !== replacement.location) {
        changes.push({ kind: moved ? "moved" : "room", before: old.source, after: replacement.source });
      }
      before.delete(old);
      after.delete(replacement);
    }
  }
  for (const row of before) changes.push({ kind: "removed", before: row.source, after: null });
  for (const row of after) changes.push({ kind: "added", before: null, after: row.source });
  changes.sort((a, b) => earliest(a) - earliest(b));
  return { current: weekMetrics(current), next: weekMetrics(next), changes };
}

export function weekMetrics(week: Week): TimetableMetrics {
  return {
    sections: week.sectionCount,
    earlyDays: week.days.filter(day => day.courses.some(course => course.startSection === 1)).length,
    eveningDays: week.days.filter(day => day.courses.some(course => course.endSection >= 9)).length,
    crossCampusDays: week.days.filter(day => isCrossCampusDay(day.courses)).length,
  };
}

export function isCrossCampusDay(courses: readonly StudentCourseSlot[]): boolean {
  const campuses = new Set(courses.map(course => normalizeCampus(course.campus)));
  campuses.delete("未知");
  return campuses.size > 1;
}

function lessons(week: Week) {
  return new Set(week.days.flatMap(day => day.courses.map(source => {
    const campus = normalizeCampus(source.campus);
    const course = JSON.stringify([source.courseName, source.teacher]);
    const slot = JSON.stringify([course, day.weekday, source.startSection, source.endSection]);
    const location = JSON.stringify([
      campus === "未知" ? source.campus.trim() : campus,
      source.room.replace(/\s+/gu, ""),
    ]);
    return { source, course, slot, location, time: clockRange(source) };
  })));
}

function clockRange(course: StudentCourseSlot): string | null {
  const clocks = course.timeRange.normalize("NFKC").match(/\b(?:[01]?\d|2[0-3]):[0-5]\d\b/g);
  return clocks?.length === 2 ? clocks.map(clock => clock.padStart(5, "0")).join("-") : null;
}

function earliest(change: TimetableChange): number {
  return Math.min(...[change.before, change.after].map(course => {
    if (!course) return Infinity;
    const start = clockRange(course)?.slice(0, 5) ?? TONGJI_SECTIONS[course.startSection - 1]!.startTime;
    return course.weekday * 1440 + Number(start.slice(0, 2)) * 60 + Number(start.slice(3));
  }));
}
