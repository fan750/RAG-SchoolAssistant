import type { StudentBoardData } from "../api/studentBoard";
import { summarizeWeek } from "./studyWeek";
import { TONGJI_SECTIONS } from "./timetable";

export interface ScheduleDraft {
  title: string;
  date: string;
  start: string;
  end: string;
  place: string;
}

export interface ScheduleItem extends ScheduleDraft {
  readonly id: string;
}

const shanghai = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });
const weekdays = /([下本这]?)(?:周|星期|礼拜)([一二三四五六日天])/;
const calendarDate = /(?<!\d)(?:(\d{4})[年./-])?(\d{1,2})[月./-](\d{1,2})[日号]?(?![\d:])/;
const relativeDays = ["今天", "明天", "后天", "大后天"];
const period = /凌晨|早上|上午|中午|下午|傍晚|晚上/;
const pad = (value: number) => String(value).padStart(2, "0");

function readDate(text: string, now: Date): string {
  const today = shanghai.format(now);
  const full = text.match(calendarDate);
  if (full) {
    const year = Number(full[1] ?? today.slice(0, 4));
    const date = `${year}-${pad(Number(full[2]))}-${pad(Number(full[3]))}`;
    const value = new Date(date);
    return Number.isFinite(value.getTime()) && value.toISOString().startsWith(date) ? date : "";
  }

  const weekday = text.match(weekdays);
  const relative = text.match(/今天|明天|大后天|后天/)?.[0];
  let days: number;
  if (relative) {
    days = relativeDays.indexOf(relative);
  } else if (weekday) {
    const day = "一二三四五六日".indexOf(weekday[2] === "天" ? "日" : weekday[2] ?? "") + 1;
    days = day - (new Date(today).getUTCDay() || 7);
    if (weekday[1] === "下" || (!weekday[1] && days < 0)) days += 7;
  } else return "";
  return new Date(Date.parse(today) + days * 86400000).toISOString().slice(0, 10);
}

function readClock(clock: string, ampm: string): string {
  const [hour = "", minute] = clock.split(/[:点时]/);
  const digits = "零一二三四五六七八九";
  const [tens, units] = hour.replace("两", "二").split("十");
  let hours = /^\d+$/.test(hour) ? Number(hour)
    : units === undefined ? digits.indexOf(tens ?? "")
    : (tens ? digits.indexOf(tens) : 1) * 10 + digits.indexOf(units);
  if (hours < 12 && /下午|晚上|傍晚/.test(ampm)) hours += 12;
  if (ampm === "中午" && hours < 6) hours += 12;
  if (ampm === "凌晨" && hours === 12) hours = 0;
  const minutes = minute === "半" ? 30 : Number(minute?.replace("分", "") ?? 0);
  return hours < 24 && minutes < 60 ? `${pad(hours)}:${pad(minutes)}` : "";
}

export function parseSchedule(source: string, now: Date): ScheduleDraft {
  const text = source.normalize("NFKC").trim()
    .replace(/^[\s\S]*?^\d{1,2}:\d{2}[ \t]*\n(?=[\s\S]*(?:\d:\d{2}|[点时]))/m, "")
    .replace(/([今明])晚/g, "$1天晚上").replace(/([今明])早/g, "$1天早上");
  const date = readDate(text, now);
  const body = text.replace(calendarDate, "").replace(weekdays, "").replace(/今天|明天|大后天|后天/, "");
  const clocks = body.match(/\d{1,2}:\d{2}|(?:\d{1,2}|[零一二两三四五六七八九十]{1,3})[点时](?:半|\d{1,2}分?)?/g) ?? [];
  const ampm = body.match(period)?.[0] ?? "";
  const start = clocks[0] ? readClock(clocks[0], ampm) : "";
  const end = clocks[1] ? readClock(clocks[1], body.match(new RegExp(period, "g"))?.[1] ?? ampm) : "";
  const remaining = body.replace(clocks[0] ?? "", "").replace(clocks[1] ?? "", "")
    .replace(new RegExp(period, "g"), "").replace(/时间\s*:?|[~—–至-]|\(\)/g, " ").trim();
  const location = remaining.match(/(?:地点|地址|教室)\s*:?\s*([^,。;\n]+)/)
    ?? remaining.match(/(?:在|@)\s*([^,。;\n]+?)(?=开组会|开会|举行|召开|参加|集合|[\s,。;](?![A-Za-z]?\d)|$)/)
    ?? remaining.match(/([^\s,。;]*(?:楼|馆|室)\s*[A-Za-z]?\d{2,4})/);
  const place = location?.[1]?.trim() ?? "";
  const title = remaining.match(/(?:主题|标题|活动名称)\s*:\s*([^,。;\n]+)/)?.[1]
    ?? remaining.replace(location?.[0] ?? "", "").replace(/^[\s,。:;到]+|[\s,。:;到]+$/g, "").split(/[,。;\n]/)[0];
  return { title: title?.trim() ?? "", date, start, end, place };
}

export function scheduleConflicts(draft: ScheduleDraft, saved: readonly ScheduleItem[], board: StudentBoardData) {
  const day = summarizeWeek(board).days.find(entry => entry.date === draft.date);
  const overlaps = (start: string, end: string) =>
    (draft.end ? start < draft.end : start <= draft.start) && (end ? draft.start < end : draft.start <= start);
  const courses = (day?.courses ?? []).flatMap(course => {
    const times = course.timeRange.normalize("NFKC").match(/\d{1,2}:\d{2}/g);
    const start = times?.[0]?.padStart(5, "0") ?? TONGJI_SECTIONS[course.startSection - 1]?.startTime;
    const end = times?.[1]?.padStart(5, "0") ?? TONGJI_SECTIONS[course.endSection - 1]?.endTime;
    return start && end && overlaps(start, end) ? [course.courseName] : [];
  });
  const personal = saved.filter(item => item.date === draft.date && overlaps(item.start, item.end));
  const source = board.sources?.jw;
  const checked = day && (source ? source.status === "ok" : board.weekTimetable.courses.length > 0);
  return { checked: Boolean(checked), names: [...courses, ...personal.map(item => item.title)] };
}

export function calendarFile(item: ScheduleItem, now: Date): string {
  const escape = (value: string) => value.replace(/[\\,;]/g, "\\$&").replace(/\r\n?|\n/g, "\\n");
  const stamp = (date: Date) => date.toISOString().replace(/[:-]|\.\d{3}/g, "");
  const time = (clock: string) => stamp(new Date(`${item.date}T${clock}:00+08:00`));
  return [
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TongjiHUD//Schedule//ZH", "BEGIN:VEVENT",
    `UID:${item.id}@tongjihud`, `DTSTAMP:${stamp(now)}`, `DTSTART:${time(item.start)}`,
    ...(item.end ? [`DTEND:${time(item.end)}`] : []),
    `SUMMARY:${escape(item.title)}`, `LOCATION:${escape(item.place)}`, "END:VEVENT", "END:VCALENDAR", "",
  ].join("\r\n");
}
