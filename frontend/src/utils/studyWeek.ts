import type { StudentBoardData, StudentCanvasTodoItem, StudentCanvasTodos } from "../api/studentBoard";

const DAY_MS = 86_400_000;
const shanghaiDate = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });

type DeadlineItem = StudentCanvasTodoItem & { readonly dueAt: string };

export function summarizeWeek(board: StudentBoardData) {
  const monday = weekMonday(board);
  const loads = new Map<string, { courseId: string; slots: Set<string> }>();
  const days = Array.from({ length: 7 }, (_, index) => {
    const weekday = index + 1;
    const date = dateAt(monday, index);
    const courses = board.weekTimetable.courses
      .filter((course) => course.date ? course.date === date : course.weekday === weekday)
      .sort((a, b) => a.startSection - b.startSection || b.endSection - a.endSection);
    const occupied = new Set<number>();
    for (const course of courses) {
      const load = loads.get(course.courseName) ?? { courseId: course.id, slots: new Set<string>() };
      for (let section = course.startSection; section <= course.endSection; section++) {
        occupied.add(section);
        load.slots.add(`${weekday}-${section}`);
      }
      loads.set(course.courseName, load);
    }
    return { weekday, date, sections: occupied.size, courses, free: freeBlocks(occupied) };
  });
  const courseLoads = Array.from(loads, ([name, { courseId, slots }]) => ({ name, courseId, sections: slots.size }))
    .sort((a, b) => b.sections - a.sections);

  return {
    days,
    sectionCount: days.reduce((sum, day) => sum + day.sections, 0),
    courseCount: courseLoads.length,
    activeDays: days.filter((day) => day.sections > 0).length,
    courseLoads,
    weekStart: dateAt(monday, 0),
  };
}

export function summarizeDeadlines(todos: StudentCanvasTodos, now: Date) {
  const today = Date.parse(shanghaiDate.format(now));
  const days = Array.from({ length: 7 }, (_, index) => ({
    date: dateAt(today, index),
    items: new Array<DeadlineItem>(),
  }));
  const unknown: DeadlineItem[] = [];
  const deadlines = todos.items.flatMap((item) => {
    if (item.submitted || !hasDeadline(item)) return [];
    const due = Date.parse(item.dueAt);
    if (!Number.isFinite(due) || due < now.getTime()) return [];
    const date = shanghaiDate.format(due);
    const day = days.find((bucket) => bucket.date === date);
    return day ? [{ item, due, day }] : [];
  });
  for (const { item, day } of deadlines.sort((a, b) => a.due - b.due)) {
    if (item.submissionKnown === false) unknown.push(item);
    else day.items.push(item);
  }
  return { days, upcoming: days.flatMap((day) => day.items), unknown };
}

function hasDeadline(item: StudentCanvasTodoItem): item is DeadlineItem {
  return item.dueAt !== null;
}

function dateAt(start: number, index: number): string {
  return new Date(start + index * DAY_MS).toISOString().slice(0, 10);
}

function weekMonday({ weekTimetable, generatedAt }: StudentBoardData): number {
  const courseDate = weekTimetable.courses.find((course) => course.date)?.date;
  // 课程日期已属于所选周，只有看板生成时间才需要按“下周”偏移。
  const anchor = new Date(courseDate ?? shanghaiDate.format(new Date(generatedAt)));
  const daysSinceMonday = (anchor.getUTCDay() + 6) % 7;
  const offset = !courseDate && weekTimetable.weekMode === "next" ? 7 : 0;
  return anchor.getTime() + (offset - daysSinceMonday) * DAY_MS;
}

function freeBlocks(occupied: Set<number>) {
  const free: Array<{ from: number; to: number }> = [];
  for (const start of [1, 5]) {
    let from = start;
    for (let section = start; section <= start + 4; section++) {
      if (section < start + 4 && !occupied.has(section)) continue;
      if (section - from >= 2) free.push({ from, to: section - 1 });
      from = section + 1;
    }
  }
  return free;
}
