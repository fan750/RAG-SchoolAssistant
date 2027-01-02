import type { CampusServiceEnvelope } from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  fail,
  fetchCampusEnvelope,
  isRecord,
  ok,
  p,
  parseCampusEnvelope,
  parseList,
  pickFirstNumber,
  pickFirstString,
  readOptionalNumber,
  readOptionalString,
  readStringArray,
} from "./guards";

export const TONGJI_CAMPUSES = ["四平", "嘉定", "彰武", "沪西", "未知"] as const;
export type TongjiCampus = (typeof TONGJI_CAMPUSES)[number];
export const isTongjiCampus = (value: string): value is TongjiCampus =>
  TONGJI_CAMPUSES.some((campus) => campus === value);

export const DEADLINE_URGENCIES = ["critical", "high", "medium", "low"] as const;
export type DeadlineUrgency = (typeof DEADLINE_URGENCIES)[number];
export const isDeadlineUrgency = (value: string): value is DeadlineUrgency =>
  DEADLINE_URGENCIES.some((level) => level === value);

export const DEFAULT_YOURTJ_COMMUNITY_NOTICE =
  "数据源自 YourTJ 学生社区 f.yourtj.de，仅供选课与生活参考，非同济大学官方教务结论。";

export interface WeekDigestCourse {
  readonly name: string;
  readonly location: string | null;
  readonly campus: TongjiCampus;
  readonly startSection: number | null;
  readonly endSection: number | null;
  readonly timeRange: string | null;
  readonly teacher: string | null;
}

export interface WeekDigestDeadline {
  readonly title: string;
  readonly course: string | null;
  readonly dueAt: string | null;
  readonly urgency: DeadlineUrgency;
  readonly hoursRemaining: number | null;
}

export interface WeekDigestDay {
  readonly date: string | null;
  readonly weekday: number;
  readonly weekdayLabel: string;
  readonly courses: readonly WeekDigestCourse[];
  readonly deadlines: readonly WeekDigestDeadline[];
  readonly freeBlocks: readonly string[];
  readonly crossCampusWarning: string | null;
}

export interface WeekDigestData {
  readonly weekLabel: string | null;
  readonly days: readonly WeekDigestDay[];
  readonly urgentDeadlines: readonly WeekDigestDeadline[];
  readonly totalCourses: number;
  readonly totalDeadlines: number;
  readonly crossCampusWarnings: readonly string[];
}

export interface CourseExploreItem {
  readonly id: string;
  readonly title: string;
  readonly code: string | null;
  readonly teacher: string | null;
  readonly department: string | null;
  readonly credits: number | null;
  readonly rating: number | null;
  readonly ratingLabel: string | null;
  readonly reviewCount: number | null;
  readonly campus: TongjiCampus | null;
  readonly campuses?: readonly TongjiCampus[];
  readonly recentTerms?: readonly string[];
  readonly summary: string | null;
  readonly tags: readonly string[];
  readonly url: string | null;
}

export interface CoursePkSection {
  readonly courseCode: string | null;
  readonly courseName: string;
  readonly teacher: string | null;
  readonly campus: TongjiCampus;
  readonly campuses?: readonly TongjiCampus[];
  readonly schedule: string | null;
  readonly location: string | null;
  readonly credits: string | null;
  readonly capacity: string | null;
  readonly semester: string | null;
}

export interface CourseExploreData {
  readonly query: string;
  readonly communityNotice: string;
  readonly courses: readonly CourseExploreItem[];
  readonly pkSections: readonly CoursePkSection[];
}

export interface ShuttleNextBus {
  readonly route: string;
  readonly departureTime: string | null;
  readonly fromCampus: string | null;
  readonly toCampus: string | null;
  readonly status: string | null;
  readonly seatsLeft: number | null;
}

export interface ShuttleLine {
  readonly name: string;
  readonly direction: string | null;
  readonly schedule: string | null;
  readonly boardingPoint: string | null;
  readonly campus: TongjiCampus | null;
  readonly note: string | null;
}

export interface CampusShuttleData {
  readonly nextBuses: readonly ShuttleNextBus[];
  readonly shuttleLines: readonly ShuttleLine[];
  readonly degradedNotice: string | null;
}

export interface CampusBuilding {
  readonly id: string;
  readonly name: string;
  readonly campus: TongjiCampus;
  readonly roomCount: number | null;
  readonly freeCount: number | null;
}

export interface CampusRoom {
  readonly name: string;
  readonly building: string | null;
  readonly campus: TongjiCampus;
  readonly floor: string | null;
  readonly capacity: number | null;
  readonly status: string | null;
  readonly isFree: boolean | null;
  readonly studyTime?: string | null;
  readonly observedAt?: string | null;
}

export interface CampusRoomsData {
  readonly query: string;
  readonly buildings: readonly CampusBuilding[];
  readonly rooms: readonly CampusRoom[];
}

export interface SportsVenueItem {
  readonly name: string;
  readonly campus: TongjiCampus;
  readonly sportType: string | null;
  readonly openHours: string | null;
  readonly location: string | null;
  readonly status: string | null;
  readonly notice: string | null;
}

export interface CampusSportsData {
  readonly semesterLabel: string | null;
  readonly venues: readonly SportsVenueItem[];
}

export interface ExploreCoursesOptions extends FetchOptions {
  readonly sections?: boolean;
  readonly semester?: string | undefined;
}

export interface FetchRoomsOptions extends FetchOptions {
  readonly checkStatus?: boolean;
  readonly building?: string | undefined;
}

const WEEKDAY_LABELS: Readonly<Record<number, string>> = {
  1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日",
};

const WEEKDAY_LOOKUP: Readonly<Record<string, number>> = {
  周一: 1, 星期一: 1, Mon: 1, Monday: 1,
  周二: 2, 星期二: 2, Tue: 2, Tuesday: 2,
  周三: 3, 星期三: 3, Wed: 3, Wednesday: 3,
  周四: 4, 星期四: 4, Thu: 4, Thursday: 4,
  周五: 5, 星期五: 5, Fri: 5, Friday: 5,
  周六: 6, 星期六: 6, Sat: 6, Saturday: 6,
  周日: 7, 周天: 7, 星期日: 7, 星期天: 7, Sun: 7, Sunday: 7,
};

const SIPING_KEYWORDS = [
  "四平", "南楼", "北楼", "瑞安", "衷和", "经纬", "综合楼", "文远", "中法", "逸夫", "一二九", "明成", "医学楼",
] as const;

const JIADING_KEYWORDS = [
  "嘉定", "济事", "博楼", "安楼", "广楼", "通达", "开物", "宁远", "智信", "复楼", "艺嘉", "同心", "德才",
] as const;

export function normalizeCampus(rawCampus: string | null | undefined, hintText?: string | null): TongjiCampus {
  for (const raw of [rawCampus, hintText]) {
    const text = typeof raw === "string" ? raw.trim() : "";
    if (text.length === 0) continue;
    if (isTongjiCampus(text)) return text;
    if (JIADING_KEYWORDS.some((kw) => text.includes(kw))) return "嘉定";
    if (text.includes("彰武")) return "彰武";
    if (text.includes("沪西")) return "沪西";
    if (SIPING_KEYWORDS.some((kw) => text.includes(kw))) return "四平";
  }
  return "未知";
}

function parseWeekdayValue(raw: unknown): number | null {
  if (typeof raw === "number" && Number.isInteger(raw) && raw >= 1 && raw <= 7) return raw;
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim();
  const numeric = Number(trimmed);
  if (Number.isInteger(numeric) && numeric >= 1 && numeric <= 7) return numeric;
  const exact = WEEKDAY_LOOKUP[trimmed];
  if (exact !== undefined) return exact;
  for (const [token, day] of Object.entries(WEEKDAY_LOOKUP)) {
    if (trimmed.includes(token)) return day;
  }
  return null;
}

function parseSectionRangeFromText(text: string | null): { readonly start: number | null; readonly end: number | null } {
  if (text === null) return { start: null, end: null };
  const rangeMatch = /(\d{1,2})\s*[-~至到]\s*(\d{1,2})/.exec(text);
  if (rangeMatch !== null) {
    const [start, end] = [Number(rangeMatch[1]), Number(rangeMatch[2])];
    if (Number.isInteger(start) && Number.isInteger(end) && start >= 1 && end >= start && end <= 12) {
      return { start, end };
    }
  }
  const single = /(\d{1,2})\s*节/.exec(text);
  if (single !== null) {
    const sec = Number(single[1]);
    if (Number.isInteger(sec) && sec >= 1 && sec <= 12) return { start: sec, end: sec };
  }
  return { start: null, end: null };
}

function joinStringArray(raw: unknown, sep: string): string | null {
  if (!Array.isArray(raw)) return null;
  const parts = raw.filter((v): v is string => typeof v === "string" && v.trim().length > 0);
  return parts.length > 0 ? parts.join(sep) : null;
}

function parseUrgency(raw: unknown): ParseResult<DeadlineUrgency> {
  if (raw === undefined || raw === null) return ok("medium");
  if (typeof raw !== "string") return fail('Field "urgency" must be a valid urgency string');
  const normalized = raw.trim().toLowerCase();
  return isDeadlineUrgency(normalized) ? ok(normalized) : fail(`Unsupported urgency value "${raw}"`);
}

function parseWeekDigestCourse(raw: unknown): ParseResult<WeekDigestCourse> {
  if (!isRecord(raw)) return fail("WeekDigestCourse entry must be an object");
  const name = pickFirstString(raw, ["name", "course_name", "title", "course"]);
  if (name === null) return fail('WeekDigestCourse is missing required field "name"');
  const [locationRes, campusRes, startRes, endRes, timeRes, teacherRes] = [
    readOptionalString(raw, "location"),
    readOptionalString(raw, "campus"),
    readOptionalNumber(raw, "start_section"),
    readOptionalNumber(raw, "end_section"),
    readOptionalString(raw, "time_range"),
    readOptionalString(raw, "teacher"),
  ];
  if (!locationRes.ok) return locationRes;
  if (!campusRes.ok) return campusRes;
  if (!startRes.ok) return startRes;
  if (!endRes.ok) return endRes;
  if (!timeRes.ok) return timeRes;
  if (!teacherRes.ok) return teacherRes;
  const location = locationRes.value ?? pickFirstString(raw, ["room", "classroom", "place"]);
  const inferred = parseSectionRangeFromText(pickFirstString(raw, ["section", "sections", "time_range"]));
  const startSection = startRes.value ?? inferred.start;
  return ok({
    name,
    location,
    campus: normalizeCampus(campusRes.value, location),
    startSection,
    endSection: endRes.value ?? inferred.end ?? startSection,
    timeRange: timeRes.value ?? pickFirstString(raw, ["time", "section", "sections"]),
    teacher: teacherRes.value ?? pickFirstString(raw, ["instructor", "lecturer"]),
  });
}

const parseWeekDigestDeadline = p.object("WeekDigestDeadline", {
  title: p.pickReqStr(["title", "name", "assignment_name"]),
  course: p.custom((obj) => {
    const r = readOptionalString(obj, "course");
    return r.ok ? ok(r.value ?? pickFirstString(obj, ["course_name", "context_name"])) : r;
  }),
  dueAt: p.custom((obj) => {
    const r = readOptionalString(obj, "due_at");
    return r.ok ? ok(r.value ?? pickFirstString(obj, ["due", "deadline"])) : r;
  }),
  urgency: p.field("urgency", parseUrgency),
  hoursRemaining: p.optNum("hours_remaining"),
});

function parseStringOrRecordList(
  raw: unknown,
  fieldName: string,
  fromRecord: (rec: Record<string, unknown>) => string | null,
): ParseResult<readonly string[]> {
  if (raw === undefined || raw === null) return ok([]);
  if (!Array.isArray(raw)) return fail(`Field "${fieldName}" must be an array`);
  const out: string[] = [];
  for (const item of raw) {
    if (typeof item === "string") {
      if (item.trim().length > 0) out.push(item.trim());
    } else if (isRecord(item)) {
      const text = fromRecord(item);
      if (text === null) return fail(`Field "${fieldName}" contains an invalid item`);
      out.push(text);
    } else {
      return fail(`Field "${fieldName}" contains an invalid item`);
    }
  }
  return ok(out);
}

const parseFreeBlocks = (raw: unknown): ParseResult<readonly string[]> =>
  parseStringOrRecordList(raw, "free_blocks", (rec) => {
    const label = pickFirstString(rec, ["label", "text", "range", "time_range", "sections"]);
    if (label !== null) return label;
    const [start, end] = [pickFirstNumber(rec, ["start_section", "start"]), pickFirstNumber(rec, ["end_section", "end"])];
    return start !== null && end !== null ? `第 ${start}-${end} 节` : null;
  });

const parseWarningStrings = (raw: unknown): ParseResult<readonly string[]> =>
  parseStringOrRecordList(raw, "cross_campus_warnings", (rec) => {
    const msg = pickFirstString(rec, ["message", "warning", "text", "detail", "summary"]);
    if (msg !== null) return msg;
    const [from, to] = [pickFirstString(rec, ["from_campus", "from"]), pickFirstString(rec, ["to_campus", "to"])];
    if (from === null || to === null) return null;
    const prefix = pickFirstString(rec, ["weekday_label", "day"]);
    return prefix !== null ? `${prefix}：${from} ↔ ${to} 跨校区连续上课` : `${from} ↔ ${to} 跨校区连续上课`;
  });

function parseWeekDigestDay(raw: unknown): ParseResult<WeekDigestDay> {
  if (!isRecord(raw)) return fail("Day entry must be an object");
  const weekday = parseWeekdayValue(raw["weekday"] ?? raw["weekday_label"] ?? raw["day"]);
  if (weekday === null) return fail('Day entry has invalid "weekday"');
  const [dateRes, labelRes, warnRes, courses, deadlines, freeBlocks] = [
    readOptionalString(raw, "date"),
    readOptionalString(raw, "weekday_label"),
    readOptionalString(raw, "cross_campus_warning"),
    parseList(raw["courses"] ?? [], parseWeekDigestCourse, "courses"),
    parseList(raw["deadlines"] ?? [], parseWeekDigestDeadline, "deadlines"),
    parseFreeBlocks(raw["free_blocks"]),
  ];
  if (!dateRes.ok) return dateRes;
  if (!labelRes.ok) return labelRes;
  if (!warnRes.ok) return warnRes;
  if (!courses.ok) return courses;
  if (!deadlines.ok) return deadlines;
  if (!freeBlocks.ok) return freeBlocks;
  return ok({
    date: dateRes.value,
    weekday,
    weekdayLabel: labelRes.value ?? WEEKDAY_LABELS[weekday] ?? `周${weekday}`,
    courses: courses.value,
    deadlines: deadlines.value,
    freeBlocks: freeBlocks.value,
    crossCampusWarning: warnRes.value,
  });
}

export function parseWeekDigestData(raw: unknown): ParseResult<WeekDigestData> {
  if (!isRecord(raw)) return fail("WeekDigestData payload must be an object");
  const [days, urgent, totalC, totalD, warnings, weekLabel] = [
    parseList(raw["days"], parseWeekDigestDay, "days"),
    parseList(raw["urgent_deadlines"] ?? [], parseWeekDigestDeadline, "urgent_deadlines"),
    readOptionalNumber(raw, "total_courses"),
    readOptionalNumber(raw, "total_deadlines"),
    parseWarningStrings(raw["cross_campus_warnings"]),
    readOptionalString(raw, "week_label"),
  ];
  if (!days.ok) return days;
  if (!urgent.ok) return urgent;
  if (!totalC.ok) return totalC;
  if (!totalD.ok) return totalD;
  if (!warnings.ok) return warnings;
  if (!weekLabel.ok) return weekLabel;
  return ok({
    weekLabel: weekLabel.value ?? pickFirstString(raw, ["semester", "week"]),
    days: days.value,
    urgentDeadlines: urgent.value,
    totalCourses: totalC.value ?? days.value.reduce((s, d) => s + d.courses.length, 0),
    totalDeadlines:
      totalD.value ?? Math.max(urgent.value.length, days.value.reduce((s, d) => s + d.deadlines.length, 0)),
    crossCampusWarnings: warnings.value,
  });
}

function courseCampuses(value: unknown, location: string | null): TongjiCampus[] {
  const names = (Array.isArray(value) ? value : [value])
    .map(campus => normalizeCampus(typeof campus === "string" ? campus : null))
    .filter(campus => campus !== "未知");
  if (names.length) return [...new Set(names)];
  const inferred = normalizeCampus(null, location);
  return inferred === "未知" ? [] : [inferred];
}

function parseCourseExploreItem(raw: unknown, index: number): ParseResult<CourseExploreItem> {
  if (!isRecord(raw)) return fail(`Course item at index ${index} must be an object`);
  const title = pickFirstString(raw, ["title", "name", "course_name"]);
  if (title === null) return fail(`Course item at index ${index} is missing title`);
  const tagsRes = readStringArray(raw, "tags");
  if (!tagsRes.ok) return tagsRes;
  let reviewCount: number | null = null;
  if (raw["review_count"] !== undefined && raw["review_count"] !== null) {
    const parsed = readOptionalNumber(raw, "review_count");
    if (!parsed.ok) return parsed;
    reviewCount = parsed.value;
  } else {
    reviewCount = pickFirstNumber(raw, ["reviews_count", "comment_count", "count"]);
  }
  const rating = pickFirstNumber(raw, ["rating", "rating_avg", "score", "avg_rating", "stars", "rating_label"]);
  const campuses = courseCampuses(raw["campus"], pickFirstString(raw, ["location"]));
  return ok({
    id: pickFirstString(raw, ["id", "course_id", "code", "course_code"]) ?? `course-${index}`,
    title,
    code: pickFirstString(raw, ["code", "course_code"]),
    teacher: pickFirstString(raw, ["teacher", "teachers", "instructor"]) ?? joinStringArray(raw["teachers"] ?? raw["instructors"], "、"),
    department: pickFirstString(raw, ["department", "college", "faculty"]),
    credits: pickFirstNumber(raw, ["credits", "credit"]),
    rating,
    ratingLabel: rating !== null ? rating.toFixed(1) : pickFirstString(raw, ["rating", "rating_avg", "score", "avg_rating", "stars", "rating_label"]),
    reviewCount,
    campus: campuses[0] ?? null,
    campuses,
    recentTerms: Array.isArray(raw["recent_terms"]) ? raw["recent_terms"].filter((term): term is string => typeof term === "string" && term !== "其他") : [],
    summary: pickFirstString(raw, ["summary", "snippet", "description", "latest_review", "excerpt"]),
    tags: tagsRes.value.length ? tagsRes.value : (Array.isArray(raw["course_nature"]) ? raw["course_nature"].filter((n): n is string => typeof n === "string") : []),
    url: pickFirstString(raw, ["url", "link"]),
  });
}

function parseCoursePkSection(raw: unknown, index: number): ParseResult<CoursePkSection> {
  if (!isRecord(raw)) return fail(`PK section at index ${index} must be an object`);
  const courseName = pickFirstString(raw, ["course_name", "name", "title", "course"]);
  if (courseName === null) return fail(`PK section at index ${index} is missing course name`);
  const location = pickFirstString(raw, ["location", "room", "classroom", "place"]);
  const campuses = courseCampuses(raw["campus"], location);
  const [enrolled, limit] = [
    pickFirstNumber(raw, ["enrolled", "selected", "current"]),
    pickFirstNumber(raw, ["capacity", "limit", "max_capacity", "quota"]),
  ];
  return ok({
    courseCode: pickFirstString(raw, ["course_code", "code", "class_code", "id"]),
    courseName,
    teacher: pickFirstString(raw, ["teacher", "teachers", "instructor"]) ?? joinStringArray(raw["teachers"] ?? raw["instructors"], "、"),
    campus: campuses[0] ?? "未知",
    campuses,
    schedule:
      pickFirstString(raw, ["schedule", "time", "time_slot", "time_text", "arrange", "teaching_time", "slot", "sections", "section"]) ??
      joinStringArray(raw["time_slots"] ?? raw["arrangements"], " · "),
    location,
    credits: pickFirstString(raw, ["credits", "credit"]),
    capacity:
      pickFirstString(raw, ["capacity_text", "enrollment"]) ??
      (enrolled !== null && limit !== null ? `${enrolled}/${limit}` : pickFirstString(raw, ["capacity", "limit", "quota"])),
    semester: pickFirstString(raw, ["semester", "term"]),
  });
}

export const parseCourseExploreData = p.object("CourseExploreData", {
  query: p.custom((obj) => {
    const r = readOptionalString(obj, "query");
    return r.ok ? ok(r.value ?? "") : r;
  }),
  communityNotice: p.custom((obj) => {
    const r = readOptionalString(obj, "community_notice");
    return r.ok ? ok(r.value ?? DEFAULT_YOURTJ_COMMUNITY_NOTICE) : r;
  }),
  courses: p.custom((obj) => parseList(obj["courses"], parseCourseExploreItem, "courses")),
  pkSections: p.custom((obj) => parseList(obj["pk_sections"] ?? [], parseCoursePkSection, "pk_sections")),
});

function parseShuttleNextBus(raw: unknown, index: number): ParseResult<ShuttleNextBus> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return ok({ route: raw.trim(), departureTime: null, fromCampus: null, toCampus: null, status: null, seatsLeft: null });
  }
  if (!isRecord(raw)) return fail(`next_buses[${index}] must be an object`);
  const [fromCampus, toCampus] = [
    pickFirstString(raw, ["from_campus", "origin", "from", "start"]),
    pickFirstString(raw, ["to_campus", "destination", "to", "end"]),
  ];
  const route =
    pickFirstString(raw, ["route", "line", "name", "direction", "title"]) ??
    (fromCampus !== null && toCampus !== null ? `${fromCampus} → ${toCampus}` : null);
  if (route === null) return fail(`next_buses[${index}] is missing route`);
  const seatsLeftRes = readOptionalNumber(raw, "seats_left");
  if (!seatsLeftRes.ok) return seatsLeftRes;
  const minutesLeft = pickFirstNumber(raw, ["minutes_left", "wait_minutes"]);
  return ok({
    route,
    departureTime: pickFirstString(raw, ["departure_time", "departure", "time", "next_time"]),
    fromCampus,
    toCampus,
    status: [
      pickFirstString(raw, ["stop", "boarding_point"]),
      pickFirstString(raw, ["status", "note", "remark", "remaining"]) ?? (minutesLeft !== null ? `约 ${minutesLeft} 分钟后发车` : null),
    ].filter(Boolean).join(" · ") || null,
    seatsLeft: seatsLeftRes.value ?? pickFirstNumber(raw, ["remaining_seats", "available_seats"]),
  });
}

function parseShuttleLine(raw: unknown, index: number): ParseResult<ShuttleLine> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return ok({ name: raw.trim(), direction: null, schedule: null, boardingPoint: null, campus: null, note: null });
  }
  if (!isRecord(raw)) return fail(`shuttle_lines[${index}] must be an object`);
  const name = pickFirstString(raw, ["name", "line", "route", "title"]);
  if (name === null) return fail(`shuttle_lines[${index}] is missing name`);
  const [firstBus, lastBus] = [pickFirstString(raw, ["first_bus", "start_time"]), pickFirstString(raw, ["last_bus", "end_time"])];
  const departures = joinStringArray(raw["departures"] ?? raw["times"] ?? raw["departure_times"], " / ");
  const label = pickFirstString(raw, ["schedule"]);
  const schedule =
    departures ?? label ??
    pickFirstString(raw, ["times", "departure_times", "hours", "frequency", "interval"]) ??
    (firstBus !== null && lastBus !== null ? `${firstBus} - ${lastBus}` : null);
  const rawCampus = pickFirstString(raw, ["campus", "from_campus"]);
  const from = pickFirstString(raw, ["from", "origin"]);
  const to = pickFirstString(raw, ["to", "destination"]);
  return ok({
    name,
    direction: pickFirstString(raw, ["direction", "from_to", "route_desc"]) ?? (from && to ? `${from} → ${to}` : null),
    schedule,
    boardingPoint: pickFirstString(raw, ["boarding_point", "stop", "station", "location"]),
    campus: rawCampus !== null ? normalizeCampus(rawCampus, name) : null,
    note: [departures && label, pickFirstString(raw, ["note", "notes", "remark", "summary", "weekday_type"])]
      .filter(Boolean).join(" · ") || null,
  });
}

export function parseCampusShuttleData(raw: unknown): ParseResult<CampusShuttleData> {
  if (!isRecord(raw)) return fail("CampusShuttleData payload must be an object");
  if (!("next_buses" in raw || "shuttle_lines" in raw || "degraded_notice" in raw)) {
    return fail("CampusShuttleData missing shuttle fields");
  }
  const [degraded, nextBuses, shuttleLines] = [
    readOptionalString(raw, "degraded_notice"),
    parseList(raw["next_buses"] ?? [], parseShuttleNextBus, "next_buses"),
    parseList(raw["shuttle_lines"] ?? [], parseShuttleLine, "shuttle_lines"),
  ];
  if (!degraded.ok) return degraded;
  if (!nextBuses.ok) return nextBuses;
  if (!shuttleLines.ok) return shuttleLines;
  return ok({ nextBuses: nextBuses.value, shuttleLines: shuttleLines.value, degradedNotice: degraded.value });
}

function parseCampusBuilding(raw: unknown, index: number): ParseResult<CampusBuilding> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    const name = raw.trim();
    return ok({ id: `building-${index}`, name, campus: normalizeCampus(null, name), roomCount: null, freeCount: null });
  }
  if (!isRecord(raw)) return fail(`buildings[${index}] must be an object`);
  const name = pickFirstString(raw, ["name", "building_name", "building", "title", "code"]);
  if (name === null) return fail(`buildings[${index}] is missing name`);
  return ok({
    id: pickFirstString(raw, ["id", "code", "building_id"]) ?? name,
    name,
    campus: normalizeCampus(pickFirstString(raw, ["campus", "campus_name"]), name),
    roomCount: pickFirstNumber(raw, ["room_count", "total_rooms", "count"]),
    freeCount: pickFirstNumber(raw, ["free_count", "available_rooms", "idle_count"]),
  });
}

function roomAvailability(status: string | null, flag: unknown): boolean | null {
  // “不可用”和“非空闲”也含有肯定词，只有明确的当前状态才可计入空闲。
  if (status && /不可用|无法使用|非空闲|不空闲|占用|上课|关闭|停用|不可自习|busy|occupied|unavailable|not free/i.test(status)) return false;
  if (typeof flag === "boolean") return flag;
  if (status && /^(?:当前|现在|目前)?(?:可用|空闲中?|可自习|可供自习|free|available)$/i.test(status)) return true;
  return null;
}

function parseCampusRoom(raw: unknown, index: number): ParseResult<CampusRoom> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    const name = raw.trim();
    return ok({ name, building: null, campus: normalizeCampus(null, name), floor: null, capacity: null, status: null, isFree: null });
  }
  if (!isRecord(raw)) return fail(`rooms[${index}] must be an object`);
  const name = pickFirstString(raw, ["name", "room_name", "room", "code", "title"]);
  if (name === null) return fail(`rooms[${index}] is missing name`);
  const building = pickFirstString(raw, ["building", "building_name"]);
  const status = pickFirstString(raw, ["status", "availability", "state", "free_slots"]);
  const isFree = roomAvailability(status, raw["is_free"] ?? raw["available"] ?? raw["free"]);
  return ok({
    name,
    building,
    campus: normalizeCampus(pickFirstString(raw, ["campus", "campus_name"]), building ?? name),
    floor: pickFirstString(raw, ["floor", "level"]),
    capacity: pickFirstNumber(raw, ["capacity", "seats", "seat_count"]),
    status,
    isFree,
    studyTime: pickFirstString(raw, ["study_time"]),
    observedAt: pickFirstString(raw, ["observed_at"]),
  });
}

export function parseCampusRoomsData(raw: unknown): ParseResult<CampusRoomsData> {
  if (!isRecord(raw)) return fail("CampusRoomsData payload must be an object");
  if (!("buildings" in raw) && !("rooms" in raw)) return fail('CampusRoomsData must include "buildings" or "rooms"');
  const [queryRes, buildings, rooms] = [
    readOptionalString(raw, "query"),
    parseList(raw["buildings"] ?? [], parseCampusBuilding, "buildings"),
    parseList(raw["rooms"] ?? [], parseCampusRoom, "rooms"),
  ];
  if (!queryRes.ok) return queryRes;
  if (!buildings.ok) return buildings;
  if (!rooms.ok) return rooms;
  return ok({ query: queryRes.value ?? "", buildings: buildings.value, rooms: rooms.value });
}

function parseSportsVenueItem(raw: unknown, index: number): ParseResult<SportsVenueItem> {
  if (!isRecord(raw)) return fail(`venues[${index}] must be an object`);
  const name = pickFirstString(raw, ["name", "venue", "venue_name", "title"]);
  if (name === null) return fail(`venues[${index}] is missing name`);
  const location = pickFirstString(raw, ["location", "address", "building"]);
  let openHours = pickFirstString(raw, ["open_hours", "hours", "time", "schedule", "opening_hours"]);
  if (openHours === null) {
    const hoursRaw = raw["open_hours"] ?? raw["hours"];
    openHours = joinStringArray(hoursRaw, " · ");
    if (openHours === null && isRecord(hoursRaw)) {
      const segments: string[] = [];
      const wd = pickFirstString(hoursRaw, ["weekday", "weekdays", "workday"]);
      const we = pickFirstString(hoursRaw, ["weekend", "weekends", "holiday"]);
      if (wd !== null) segments.push(`工作日 ${wd}`);
      if (we !== null) segments.push(`周末 ${we}`);
      if (segments.length > 0) openHours = segments.join(" / ");
    }
  }
  return ok({
    name,
    campus: normalizeCampus(pickFirstString(raw, ["campus", "campus_name"]), location ?? name),
    sportType: pickFirstString(raw, ["sport_type", "sport", "category", "type"]),
    openHours,
    location,
    status: pickFirstString(raw, ["status", "state", "availability"]),
    notice: pickFirstString(raw, ["notice", "note", "remark", "fee", "rules"]),
  });
}

export const parseCampusSportsData = p.object("CampusSportsData", {
  semesterLabel: p.optStr("semester_label"),
  venues: p.custom((obj) => parseList(obj["venues"], parseSportsVenueItem, "venues")),
});

export function parseDeepServiceEnvelope<T>(
  raw: unknown,
  parseData: (data: unknown) => ParseResult<T>,
): ParseResult<CampusServiceEnvelope<T>> {
  return parseCampusEnvelope(raw, parseData, "https://1.tongji.edu.cn");
}

const DEEP_LOGIN_NOTICE = "请先完成同济统一身份认证后查看个人校务数据。";

export function fetchWeekDigest(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<WeekDigestData>>> {
  return fetchCampusEnvelope("/api/v1/campus-services/week-digest", parseWeekDigestData, {
    ...options,
    defaultPortalUrl: "https://1.tongji.edu.cn/workbench",
    loginNotice: DEEP_LOGIN_NOTICE,
  });
}

export function fetchCourseReviews(
  id: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly string[]>>> {
  return fetchCampusEnvelope(
    `/api/v1/campus-services/courses/${encodeURIComponent(id)}/reviews`,
    raw => isRecord(raw) ? readStringArray(raw, "reviews") : fail("Invalid course reviews"),
    { ...options, defaultPortalUrl: "https://f.yourtj.de/courses" },
  );
}

export function exploreCampusCourses(
  query: string,
  options: ExploreCoursesOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CourseExploreData>>> {
  const params = new URLSearchParams({ q: query.trim() });
  if (options.semester?.trim()) params.set("semester", options.semester.trim());
  if (options.sections) params.set("sections", "true");
  return fetchCampusEnvelope(`/api/v1/campus-services/courses/explore?${params.toString()}`, parseCourseExploreData, {
    ...options,
    defaultPortalUrl: "https://f.yourtj.de",
    loginNotice: DEEP_LOGIN_NOTICE,
  });
}

export function fetchCampusShuttle(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusShuttleData>>> {
  return fetchCampusEnvelope("/api/v1/campus-services/life/shuttle", parseCampusShuttleData, {
    ...options,
    defaultPortalUrl: "https://1.tongji.edu.cn",
    loginNotice: DEEP_LOGIN_NOTICE,
  });
}

export function fetchCampusRooms(
  query = "",
  options: FetchRoomsOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusRoomsData>>> {
  const params = new URLSearchParams();
  if (query.trim()) params.set(options.checkStatus ? "room" : "q", query.trim());
  if (options.building?.trim()) params.set("building", options.building.trim());
  const qs = params.toString();
  return fetchCampusEnvelope(
    qs ? `/api/v1/campus-services/life/rooms?${qs}` : "/api/v1/campus-services/life/rooms",
    parseCampusRoomsData,
    { ...options, defaultPortalUrl: "https://1.tongji.edu.cn", loginNotice: DEEP_LOGIN_NOTICE },
  );
}

export function fetchCampusSports(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusSportsData>>> {
  return fetchCampusEnvelope("/api/v1/campus-services/life/sports", parseCampusSportsData, {
    ...options,
    defaultPortalUrl: "https://1.tongji.edu.cn",
    loginNotice: DEEP_LOGIN_NOTICE,
  });
}
