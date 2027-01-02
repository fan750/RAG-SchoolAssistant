import type { StudentBoardData } from "../api/studentBoard";
import { summarizeWeek } from "./studyWeek";

const calendar = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });

export function courseNameKey(name: string): string {
  return name.trim().replace(/(?:\s+\d{6,}|\s*[（(]\d{6,}[）)])$/u, "");
}

export function tomorrowSources(board: StudentBoardData, next: StudentBoardData | null, now: Date) {
  const date = calendar.format(now.getTime() + 86_400_000);
  const day = [board, next].flatMap(week => {
    if (!week || (week.sources?.jw && week.sources.jw.status !== "ok")) return [];
    return summarizeWeek(week).days;
  }).find(entry => entry.date === date);
  const courses = new Set(day?.courses.map(course => courseNameKey(course.courseName)));
  const sources = board.canvasTodos.items.flatMap(todo => {
    const due = Date.parse(todo.dueAt ?? "");
    const dueTomorrow = Number.isFinite(due) && calendar.format(due) === date;
    const inClass = courses.has(courseNameKey(todo.courseName)) && (!Number.isFinite(due) || due >= now.getTime());
    if (!dueTomorrow && !inClass) return [];
    return [{ todo, reason: inClass ? "明天上课" : "明天截止" }];
  });
  return { date, courses, sources };
}

const bring = /携带|自备|带上|带好|带齐|随身带|请带|须带|需带|自带|记得带|务必带|穿戴|穿好|穿着|\bbring\b/i;
const negative = /(?:无需|无须|不必|不需|不用|请勿|不得|禁止|严禁|不要|不可|不允许|不能).{0,6}(?:带|备|穿)|\b(?:not|never|don’t|don't)\s+bring\b/i;

export function packingQuotes(original: string) {
  const lines = original.split(/(?<=[。！？!?；;])|\r?\n/);
  return [...new Set(lines.map(line => line.trim()).filter(line => bring.test(line) && !negative.test(line)))];
}
