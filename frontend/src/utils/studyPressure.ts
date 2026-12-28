import { normalizeCampus } from "../api/campus_deep";
import type { StudentBoardData, StudentCourseSlot } from "../api/studentBoard";
import { summarizeDeadlines, summarizeWeek } from "./studyWeek";
import { TONGJI_SECTIONS } from "./timetable";

export interface StudyGap {
  readonly date: string;
  readonly start: string;
  readonly end: string;
  readonly minutes: number;
}

const TEACHING_BLOCKS = [0, 4, 8].map(first => ({
  start: clockMinutes(TONGJI_SECTIONS[first]!.startTime),
  end: clockMinutes(TONGJI_SECTIONS[first + 3]!.endTime),
}));

export type StudyPressure = ReturnType<typeof summarizeStudyPressure>;
export type StudyPressureDay = StudyPressure["days"][number];
export type AssignmentPressure = StudyPressure["assignments"][number];
export type CampusTransfer = StudyPressureDay["transfers"][number];

export function summarizeStudyPressure(
  current: StudentBoardData,
  next: StudentBoardData | null,
  now: Date,
  minMinutes = 90,
) {
  const timetable = [current, next].flatMap(board => {
    if (!board) return [];
    const source = board.sources?.jw;
    if (source ? source.status !== "ok" : !board.weekTimetable.courses.length) return [];
    return summarizeWeek(board).days;
  });
  const deadlines = summarizeDeadlines(current.canvasTodos, now);
  const days = deadlines.days.map(({ date, items }) => {
    const day = timetable.find(entry => entry.date === date);
    const courses = day?.courses.map(timedCourse).sort((a, b) => a.start - b.start) ?? [];
    return {
      date,
      weekday: day?.weekday ?? (new Date(date).getUTCDay() || 7),
      sections: day?.sections ?? 0,
      deadlines: items,
      transfers: campusChanges(courses),
      gaps: day ? remainingGaps(date, courses, now, minMinutes) : [],
      incomplete: !day,
    };
  });

  const assignments = days.flatMap((day, index) => {
    const earlier = days.slice(0, index);
    const earlierGaps = earlier.flatMap(entry => entry.gaps);
    const incomplete = day.incomplete || earlier.some(entry => entry.incomplete);
    return day.deadlines.map(item => {
      const deadline = Math.floor(minutesSinceMidnight(day.date, Date.parse(item.dueAt)));
      const onDueDate = day.gaps.flatMap(gap =>
        studyGap(day.date, clockMinutes(gap.start), Math.min(deadline, clockMinutes(gap.end)), minMinutes));
      return { item, dueAt: item.dueAt, gaps: [...earlierGaps, ...onDueDate], incomplete };
    });
  });
  const nearestGap = days.find(day => day.gaps.length)?.gaps[0] ?? null;
  return { days, assignments, unknown: deadlines.unknown, nearestGap, incomplete: days.some(day => day.incomplete) };
}

function timedCourse(course: StudentCourseSlot) {
  const clocks = course.timeRange.normalize("NFKC").match(/\b(?:[01]?\d|2[0-3]):[0-5]\d\b/g);
  const [start, end] = clocks?.length === 2
    ? clocks
    : [TONGJI_SECTIONS[course.startSection - 1]!.startTime, TONGJI_SECTIONS[course.endSection - 1]!.endTime];
  return { course, campus: normalizeCampus(course.campus), start: clockMinutes(start!), end: clockMinutes(end!) };
}

type TimedCourse = ReturnType<typeof timedCourse>;

function campusChanges(courses: TimedCourse[]) {
  return courses.flatMap((to, index) => {
    const from = courses[index - 1];
    if (!from || from.campus === "未知" || to.campus === "未知" || from.campus === to.campus) return [];
    return [{ from: from.course, to: to.course, minutes: to.start - from.end, arrival: to.start }];
  });
}

function remainingGaps(date: string, courses: TimedCourse[], now: Date, minMinutes: number): StudyGap[] {
  const firstMinute = Math.ceil(minutesSinceMidnight(date, now.getTime()));
  const gaps: StudyGap[] = [];
  for (const block of TEACHING_BLOCKS) {
    let start = Math.max(firstMinute, block.start);
    for (const course of courses) {
      if (course.start >= block.end) break;
      if (course.end <= start) continue;
      gaps.push(...studyGap(date, start, course.start, minMinutes));
      start = course.end;
    }
    gaps.push(...studyGap(date, start, block.end, minMinutes));
  }
  return gaps;
}

function studyGap(date: string, start: number, end: number, minMinutes: number): StudyGap[] {
  if (end - start < minMinutes) return [];
  return [{ date, start: clockText(start), end: clockText(end), minutes: end - start }];
}

function minutesSinceMidnight(date: string, instant: number): number {
  return (instant - Date.parse(`${date}T00:00:00+08:00`)) / 60_000;
}

function clockMinutes(clock: string): number {
  return Number(clock.slice(0, -3)) * 60 + Number(clock.slice(-2));
}

function clockText(minutes: number): string {
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}
