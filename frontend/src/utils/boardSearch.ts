import type { StudentBoardData, StudentCourseSlot, TimetableWeekMode } from "../api/studentBoard";
import { summarizeStudyPressure } from "./studyPressure";
import { summarizeWeek } from "./studyWeek";
import { TONGJI_SECTIONS } from "./timetable";

export type SearchBoards = Partial<Record<TimetableWeekMode, StudentBoardData | null>>;

interface SearchItem {
  title: string;
  subtitle: string;
  path: string;
}

interface BoardAnswer {
  label: string;
  items: SearchItem[];
  load?: TimetableWeekMode;
}

const calendar = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });
const dayNames = "一二三四五六日";
const early = /早[八8]|早课/;
const following = /下(?:一?[节次堂门]|回)/;
const weekDay = /周([一二三四五六日天])/;

export function searchBoard(text: string, boards: SearchBoards, now: Date): BoardAnswer | null {
  const query = text.normalize("NFKC").toLowerCase().replace(/[\s?。!，,]/g, "").replace(/(?:个)?星期|礼拜/g, "周");
  if (!query || /^(作业|待办|截止|ddl|课表|课程|教室|教室查询|空教室)$/.test(query)) return null;
  const scope = dateScope(query, now);
  const canvasBoard = boards.this ?? boards.next;
  if (/作业|未交|没交|待交|待办|截止|ddl|要交/.test(query)) {
    if (canvasBoard) return assignments(query, canvasBoard, scope, false);
    return missing(boards.this === null ? null : undefined, "this", "Canvas 作业");
  }
  const free = /有空|空闲|空档|空挡|没(?:有)?课|无课|没(?:有)?早|无早|不用早|没排课/.test(query);
  const next = following.test(query);
  const explicit = next || free || early.test(query) || /上课|教室|什么课|哪些课|几节课|课表|有课|课程/.test(query)
    || /(?:今天|明天|后天|周.|上午|下午|晚上).*课/.test(query);
  const keyword = courseKeyword(query);
  const request = { query, scope, now, keyword, free, next };
  const board = boards[scope.week];
  if (!explicit && !board?.weekTimetable.courses.some(c => matchesCourse(c, keyword))) {
    if (canvasBoard?.canvasTodos.items.some(item => item.title.toLowerCase().includes(query))) {
      return assignments(query, canvasBoard, scope, true);
    }
    return null;
  }
  if (!board) return missing(board, scope.week, "课表");
  const result = timetable(board, request);
  if (!result.items.length && next && !scope.bounded && scope.week === "this") {
    if (!boards.next) return missing(boards.next, "next", "课表");
    return timetable(boards.next, request);
  }
  return result;
}

function missing(board: null | undefined, week: TimetableWeekMode, source: string): BoardAnswer {
  const label = source === "课表" ? (week === "next" ? "下周课表" : "本周课表") : source;
  return board === undefined
    ? { label: `正在读取${label}`, items: [], load: week }
    : { label: source, items: [{ title: `${label}暂不可用`, subtitle: "查看工作台", path: `/workbench?week=${week}` }] };
}

function dateScope(query: string, now: Date) {
  const today = new Date(calendar.format(now));
  const weekday = today.getUTCDay() || 7;
  const monday = today.getTime() - (weekday - 1) * 86400000;
  const offset = /后天/.test(query) ? 2 : /明天|明早|明晚/.test(query) ? 1 : /今天|今早|今晚/.test(query) ? 0 : null;
  const week: TimetableWeekMode = /下周/.test(query) || weekday + (offset ?? 0) > 7 ? "next" : "this";
  const start = monday + (week === "next" ? 7 : 0) * 86400000;
  const named = weekDay.exec(query)?.[1]?.replace("天", "日");
  const day = offset !== null ? (weekday + offset - 1) % 7 + 1 : named ? dayNames.indexOf(named) + 1 : null;
  const bounded = day !== null || /本周|这周|下周|周末/.test(query);
  const period = /上午|早上|明早|今早/.test(query) ? 0 : /下午/.test(query) ? 1 : /晚上|明晚|今晚/.test(query) ? 2 : null;
  return {
    week, bounded, start,
    includes(date: string) {
      const index = (Date.parse(date) - start) / 86400000 + 1;
      return index >= 1 && index <= 7 && (day === null || index === day) && (!query.includes("周末") || index >= 6);
    },
    inPeriod(hour: number) {
      return period === null || period === (hour < 12 ? 0 : hour < 18 ? 1 : 2);
    },
  };
}

type Scope = ReturnType<typeof dateScope>;

function courseKeyword(query: string) {
  return query.replace(following, "").replace(/(?:本|这|下)周[一二三四五六日天]?|周[一二三四五六日天末]|今天|明天|后天|今早|明早|今晚|明晚|早上|上午|下午|晚上/g, "")
    .replace(/在哪(?:个教室|里|儿)?|哪个教室|哪个楼|哪间教室|什么地方|几点钟?|哪里|哪儿|教室|上课|课程|课表|请问|哪天|周几|什么时候|时间|地点|第几节|帮我查|一下|我的?|的|上$|[呢吗呀]/g, "")
    .replace(/^os$/, "操作系统");
}

function matchesCourse(course: StudentCourseSlot, keyword: string) {
  return keyword.length > 0 && [course.courseName, course.teacher, course.room].some(s => s.toLowerCase().includes(keyword));
}

interface TimetableQuery {
  query: string;
  scope: Scope;
  now: Date;
  keyword: string;
  free: boolean;
  next: boolean;
}

function timetable(board: StudentBoardData, { query, scope, now, keyword, free, next }: TimetableQuery): BoardAnswer {
  const week = board.weekTimetable.weekMode;
  const path = `/workbench?week=${week}`;
  const label = (board.isDemoData ? "演示 · " : "") + (week === "next" ? "下周课表" : "本周课表");
  const source = board.sources?.jw;
  if (source ? source.status !== "ok" : !board.weekTimetable.courses.length) {
    const login = source?.status === "login_required" || board.currentOrNextClass.state === "auth_required";
    return { label, items: [{ title: login ? "登录后查看课表" : "课表尚未完整同步", subtitle: "查看课表", path }] };
  }
  const days = summarizeWeek(board).days.filter(day => !scope.bounded || scope.includes(day.date));
  if (free && early.test(query)) {
    const names = days.filter(day => !day.courses.some(c => c.startSection === 1)).map(day => "周" + dayNames[day.weekday - 1]);
    return { label, items: [{ title: names.join("、") || "所查日期都有早八", subtitle: names.length ? "没有早八" : "查看课表", path }] };
  }
  if (free) {
    const start = new Date(Math.max(now.getTime(), scope.start - 8 * 3600000));
    const minimum = gapMinutes(query);
    const gaps = summarizeStudyPressure(board, null, start, minimum).days
      .filter(day => scope.includes(day.date))
      .flatMap(day => day.gaps.filter(gap => scope.inPeriod(Number(gap.start.slice(0, 2)))).map(gap => ({
        title: `周${dayNames[day.weekday - 1]} · ${gap.start}–${gap.end}`, subtitle: `${gap.minutes} 分钟`, path,
      })));
    return { label: label + ` · 空档 ≥ ${minimum} 分钟`, items: gaps.length ? gaps : [{ title: "没有符合条件的空档", subtitle: "查看课表", path }] };
  }
  const filterName = keyword && !/什么课|哪些课|几节课|有课|有啥课|哪几节课|早[八8]|早课|^课$|^有$|^是$/.test(keyword);
  const items = days.flatMap(day => day.courses.flatMap(course => {
    if (filterName && !matchesCourse(course, keyword)) return [];
    if (early.test(query) && course.startSection !== 1) return [];
    const start = course.timeRange.match(/\d{1,2}:\d\d/)?.[0]?.padStart(5, "0") ?? TONGJI_SECTIONS[course.startSection - 1]!.startTime;
    if (!scope.inPeriod(Number(start.slice(0, 2)))) return [];
    if (next && Date.parse(`${day.date}T${start}:00+08:00`) <= now.getTime()) return [];
    return [{
      title: course.courseName,
      subtitle: [`周${dayNames[day.weekday - 1]}`, course.timeRange || start, course.campus, course.room || "教室待定"].filter(Boolean).join(" · "),
      path: `${path}&course=${encodeURIComponent(course.id)}`,
    }];
  }));
  return { label: items.length ? label : label + " · 没有匹配的课程", items: next ? items.slice(0, 1) : items };
}

function gapMinutes(query: string) {
  const match = /(\d+(?:\.\d+)?|[一二两三四五六七八九十半])个?(小时|分钟)(半)?/.exec(query);
  if (!match) return 45;
  const value = match[1]!.replace("两", "二");
  const count = value === "半" ? 0.5 : Number(value) || "零一二三四五六七八九十".indexOf(value);
  if (count <= 0) return 45;
  return match[2] === "小时" ? count * 60 + (match[3] ? 30 : 0) : count;
}

function assignments(query: string, board: StudentBoardData, scope: Scope, byTitle: boolean): BoardAnswer {
  const canvas = board.canvasTodos;
  const path = "/workbench?canvas=pending";
  const label = board.isDemoData ? "演示 · Canvas" : "Canvas";
  if (!["ok", "partial", "stale"].includes(canvas.status)) {
    return { label, items: [{ title: canvas.status === "login_required" ? "登录后查看作业" : "作业暂未同步", subtitle: "查看工作台", path }] };
  }
  const name = courseKeyword(query.split(/作业|ddl/)[0] ?? "");
  const specific = name && !/还|剩|哪些|什么|多少|几|要交|待交|没交|未交|截止|待办|有|需要|最近|本学期|要提交|要做|近期|所有/.test(name);
  let missingDue = 0;
  const rows = canvas.items.filter(item => {
    if (byTitle) return item.title.toLowerCase().includes(query);
    if (item.submitted || (specific && !item.courseName.toLowerCase().includes(name))) return false;
    if (!scope.bounded) return true;
    const due = Date.parse(item.dueAt ?? "");
    if (!Number.isFinite(due)) {
      missingDue++;
      return false;
    }
    return scope.includes(calendar.format(due));
  });
  const unknown = rows.filter(item => item.submissionKnown === false).length;
  const summary = [label];
  const partial = canvas.status !== "ok" || board.sources?.canvas?.status === "unavailable";
  const pending = rows.filter(item => !item.submitted && item.submissionKnown !== false).length;
  if (pending || (!partial && !unknown && !missingDue)) summary.push(`未交 ${pending} 项`);
  if (unknown) summary.push(`${unknown} 项待确认`);
  if (missingDue) summary.push(`${missingDue} 项截止时间待定`);
  if (partial) summary.push("同步不完整");
  return {
    label: summary.join(" · "),
    items: rows.map(item => ({
      title: item.title,
      subtitle: [item.submissionKnown === false ? "待确认" : item.submitted ? "已交" : "", item.dueLabel, item.courseName].filter(Boolean).join(" · "),
      path: "/workbench?assignment=" + encodeURIComponent(item.id),
    })),
  };
}
