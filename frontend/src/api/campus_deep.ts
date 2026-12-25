import { type CampusServiceEnvelope, isCampusServiceStatus } from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readHttpErrorMessage,
  readOptionalNumber,
  readOptionalString,
  readStringArray,
} from "./guards";

export const TONGJI_CAMPUSES = ["四平", "嘉定", "彰武", "沪西", "未知"] as const;
export type TongjiCampus = (typeof TONGJI_CAMPUSES)[number];

export function isTongjiCampus(value: string): value is TongjiCampus {
  return TONGJI_CAMPUSES.some((campus) => campus === value);
}

export const DEADLINE_URGENCIES = ["critical", "high", "medium", "low"] as const;
export type DeadlineUrgency = (typeof DEADLINE_URGENCIES)[number];

export function isDeadlineUrgency(value: string): value is DeadlineUrgency {
  return DEADLINE_URGENCIES.some((level) => level === value);
}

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
  readonly summary: string | null;
  readonly tags: readonly string[];
  readonly url: string | null;
}

export interface CoursePkSection {
  readonly courseCode: string | null;
  readonly courseName: string;
  readonly teacher: string | null;
  readonly campus: TongjiCampus;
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
  readonly semester?: string | undefined;
}

export interface FetchRoomsOptions extends FetchOptions {
  readonly building?: string | undefined;
}

const WEEKDAY_LABELS: Readonly<Record<number, string>> = {
  1: "周一",
  2: "周二",
  3: "周三",
  4: "周四",
  5: "周五",
  6: "周六",
  7: "周日",
};

const SIPING_KEYWORDS = [
  "四平",
  "南楼",
  "北楼",
  "瑞安",
  "衷和",
  "经纬",
  "综合楼",
  "文远",
  "中法",
  "逸夫",
  "一二九",
  "明成",
  "医学楼",
] as const;

const JIADING_KEYWORDS = [
  "嘉定",
  "济事",
  "博楼",
  "安楼",
  "广楼",
  "通达",
  "开物",
  "宁远",
  "智信",
  "复楼",
  "艺嘉",
  "同心",
  "德才",
] as const;

export function normalizeCampus(
  rawCampus: string | null | undefined,
  hintText?: string | null,
): TongjiCampus {
  const candidates = [rawCampus, hintText]
    .filter((item): item is string => typeof item === "string" && item.trim().length > 0)
    .map((item) => item.trim());

  for (const text of candidates) {
    if (isTongjiCampus(text)) {
      return text;
    }
    if (text.includes("嘉定") || JIADING_KEYWORDS.some((kw) => text.includes(kw))) {
      return "嘉定";
    }
    if (text.includes("彰武")) {
      return "彰武";
    }
    if (text.includes("沪西")) {
      return "沪西";
    }
    if (text.includes("四平") || SIPING_KEYWORDS.some((kw) => text.includes(kw))) {
      return "四平";
    }
  }
  return "未知";
}

function parseWeekdayValue(raw: unknown): number | null {
  if (typeof raw === "number" && Number.isInteger(raw) && raw >= 1 && raw <= 7) {
    return raw;
  }
  if (typeof raw === "string") {
    const trimmed = raw.trim();
    const numeric = Number(trimmed);
    if (Number.isInteger(numeric) && numeric >= 1 && numeric <= 7) {
      return numeric;
    }
    const lookup: Readonly<Record<string, number>> = {
      周一: 1,
      星期一: 1,
      Mon: 1,
      Monday: 1,
      周二: 2,
      星期二: 2,
      Tue: 2,
      Tuesday: 2,
      周三: 3,
      星期三: 3,
      Wed: 3,
      Wednesday: 3,
      周四: 4,
      星期四: 4,
      Thu: 4,
      Thursday: 4,
      周五: 5,
      星期五: 5,
      Fri: 5,
      Friday: 5,
      周六: 6,
      星期六: 6,
      Sat: 6,
      Saturday: 6,
      周日: 7,
      周天: 7,
      星期日: 7,
      星期天: 7,
      Sun: 7,
      Sunday: 7,
    };
    const exact = lookup[trimmed];
    if (exact !== undefined) {
      return exact;
    }
    for (const [token, day] of Object.entries(lookup)) {
      if (trimmed.includes(token)) {
        return day;
      }
    }
  }
  return null;
}

function parseSectionRangeFromText(text: string | null): {
  readonly start: number | null;
  readonly end: number | null;
} {
  if (text === null) {
    return { start: null, end: null };
  }
  const match = /(\d{1,2})\s*[-~至到]\s*(\d{1,2})/.exec(text);
  if (match !== null) {
    const start = Number(match[1]);
    const end = Number(match[2]);
    if (
      Number.isInteger(start) &&
      Number.isInteger(end) &&
      start >= 1 &&
      start <= 12 &&
      end >= start &&
      end <= 12
    ) {
      return { start, end };
    }
  }
  const single = /(\d{1,2})\s*节/.exec(text);
  if (single !== null) {
    const sec = Number(single[1]);
    if (Number.isInteger(sec) && sec >= 1 && sec <= 12) {
      return { start: sec, end: sec };
    }
  }
  return { start: null, end: null };
}

function parseUrgency(raw: unknown): ParseResult<DeadlineUrgency> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: "medium" };
  }
  if (typeof raw !== "string") {
    return { ok: false, reason: 'Field "urgency" must be a valid urgency string' };
  }
  const normalized = raw.trim().toLowerCase();
  if (isDeadlineUrgency(normalized)) {
    return { ok: true, value: normalized };
  }
  return { ok: false, reason: `Unsupported urgency value "${raw}"` };
}

function parseWeekDigestCourse(raw: unknown): ParseResult<WeekDigestCourse> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "WeekDigestCourse entry must be an object" };
  }
  const name = pickFirstString(raw, ["name", "course_name", "title", "course"]);
  if (name === null) {
    return { ok: false, reason: 'WeekDigestCourse is missing required field "name"' };
  }
  const locationRes = readOptionalString(raw, "location");
  if (!locationRes.ok) {
    return locationRes;
  }
  const campusRes = readOptionalString(raw, "campus");
  if (!campusRes.ok) {
    return campusRes;
  }
  const startRes = readOptionalNumber(raw, "start_section");
  if (!startRes.ok) {
    return startRes;
  }
  const endRes = readOptionalNumber(raw, "end_section");
  if (!endRes.ok) {
    return endRes;
  }
  const timeRangeRes = readOptionalString(raw, "time_range");
  if (!timeRangeRes.ok) {
    return timeRangeRes;
  }
  const teacherRes = readOptionalString(raw, "teacher");
  if (!teacherRes.ok) {
    return teacherRes;
  }

  const location = locationRes.value ?? pickFirstString(raw, ["room", "classroom", "place"]);
  const timeRange = timeRangeRes.value ?? pickFirstString(raw, ["time", "section", "sections"]);
  const inferredRange = parseSectionRangeFromText(
    pickFirstString(raw, ["section", "sections", "time_range"]),
  );
  const startSection = startRes.value ?? inferredRange.start;
  const endSection = endRes.value ?? inferredRange.end ?? startSection;

  return {
    ok: true,
    value: {
      name,
      location,
      campus: normalizeCampus(campusRes.value, location),
      startSection,
      endSection,
      timeRange,
      teacher: teacherRes.value ?? pickFirstString(raw, ["instructor", "lecturer"]),
    },
  };
}

function parseWeekDigestDeadline(raw: unknown): ParseResult<WeekDigestDeadline> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "WeekDigestDeadline entry must be an object" };
  }
  const title = pickFirstString(raw, ["title", "name", "assignment_name"]);
  if (title === null) {
    return { ok: false, reason: 'WeekDigestDeadline is missing required field "title"' };
  }
  const courseRes = readOptionalString(raw, "course");
  if (!courseRes.ok) {
    return courseRes;
  }
  const dueAtRes = readOptionalString(raw, "due_at");
  if (!dueAtRes.ok) {
    return dueAtRes;
  }
  const urgencyRes = parseUrgency(raw["urgency"]);
  if (!urgencyRes.ok) {
    return urgencyRes;
  }
  const hoursRes = readOptionalNumber(raw, "hours_remaining");
  if (!hoursRes.ok) {
    return hoursRes;
  }
  return {
    ok: true,
    value: {
      title,
      course: courseRes.value ?? pickFirstString(raw, ["course_name", "context_name"]),
      dueAt: dueAtRes.value ?? pickFirstString(raw, ["due", "deadline"]),
      urgency: urgencyRes.value,
      hoursRemaining: hoursRes.value,
    },
  };
}

function parseFreeBlocks(raw: unknown): ParseResult<readonly string[]> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: 'Field "free_blocks" must be an array' };
  }
  const blocks: string[] = [];
  for (const item of raw) {
    if (typeof item === "string") {
      const trimmed = item.trim();
      if (trimmed.length > 0) {
        blocks.push(trimmed);
      }
      continue;
    }
    if (isRecord(item)) {
      const label = pickFirstString(item, ["label", "text", "range", "time_range", "sections"]);
      if (label !== null) {
        blocks.push(label);
        continue;
      }
      const start = pickFirstNumber(item, ["start_section", "start"]);
      const end = pickFirstNumber(item, ["end_section", "end"]);
      if (start !== null && end !== null) {
        blocks.push(`第 ${start}-${end} 节`);
        continue;
      }
    }
    return { ok: false, reason: 'Field "free_blocks" contains an invalid item' };
  }
  return { ok: true, value: blocks };
}

function parseWarningStrings(raw: unknown, fieldName: string): ParseResult<readonly string[]> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: `Field "${fieldName}" must be an array` };
  }
  const warnings: string[] = [];
  for (const item of raw) {
    if (typeof item === "string") {
      const trimmed = item.trim();
      if (trimmed.length > 0) {
        warnings.push(trimmed);
      }
      continue;
    }
    if (isRecord(item)) {
      const msg = pickFirstString(item, ["message", "warning", "text", "detail", "summary"]);
      if (msg !== null) {
        warnings.push(msg);
        continue;
      }
      const fromCampus = pickFirstString(item, ["from_campus", "from"]);
      const toCampus = pickFirstString(item, ["to_campus", "to"]);
      if (fromCampus !== null && toCampus !== null) {
        const dayPrefix = pickFirstString(item, ["weekday_label", "day"]);
        warnings.push(
          dayPrefix !== null
            ? `${dayPrefix}：${fromCampus} ↔ ${toCampus} 跨校区连续上课`
            : `${fromCampus} ↔ ${toCampus} 跨校区连续上课`,
        );
        continue;
      }
    }
    return { ok: false, reason: `Field "${fieldName}" contains an invalid warning item` };
  }
  return { ok: true, value: warnings };
}

function parseWeekDigestDay(raw: unknown, index: number): ParseResult<WeekDigestDay> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `Day entry at index ${index} must be an object` };
  }
  const dateRes = readOptionalString(raw, "date");
  if (!dateRes.ok) {
    return dateRes;
  }
  const weekday =
    parseWeekdayValue(raw["weekday"] ?? raw["weekday_label"] ?? raw["day"]) ?? null;
  if (weekday === null) {
    return { ok: false, reason: `Day entry at index ${index} has invalid "weekday"` };
  }
  const labelRes = readOptionalString(raw, "weekday_label");
  if (!labelRes.ok) {
    return labelRes;
  }
  const warningRes = readOptionalString(raw, "cross_campus_warning");
  if (!warningRes.ok) {
    return warningRes;
  }

  const coursesRaw = raw["courses"];
  if (coursesRaw !== undefined && coursesRaw !== null && !Array.isArray(coursesRaw)) {
    return { ok: false, reason: 'Day field "courses" must be an array' };
  }
  const courses: WeekDigestCourse[] = [];
  for (const entry of coursesRaw ?? []) {
    const parsed = parseWeekDigestCourse(entry);
    if (!parsed.ok) {
      return parsed;
    }
    courses.push(parsed.value);
  }

  const deadlinesRaw = raw["deadlines"];
  if (deadlinesRaw !== undefined && deadlinesRaw !== null && !Array.isArray(deadlinesRaw)) {
    return { ok: false, reason: 'Day field "deadlines" must be an array' };
  }
  const deadlines: WeekDigestDeadline[] = [];
  for (const entry of deadlinesRaw ?? []) {
    const parsed = parseWeekDigestDeadline(entry);
    if (!parsed.ok) {
      return parsed;
    }
    deadlines.push(parsed.value);
  }

  const freeBlocksRes = parseFreeBlocks(raw["free_blocks"]);
  if (!freeBlocksRes.ok) {
    return freeBlocksRes;
  }

  return {
    ok: true,
    value: {
      date: dateRes.value,
      weekday,
      weekdayLabel: labelRes.value ?? WEEKDAY_LABELS[weekday] ?? `周${weekday}`,
      courses,
      deadlines,
      freeBlocks: freeBlocksRes.value,
      crossCampusWarning: warningRes.value,
    },
  };
}

export function parseWeekDigestData(raw: unknown): ParseResult<WeekDigestData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "WeekDigestData payload must be an object" };
  }
  const daysRaw = raw["days"];
  if (!Array.isArray(daysRaw)) {
    return { ok: false, reason: 'Field "days" must be an array' };
  }
  const days: WeekDigestDay[] = [];
  for (let i = 0; i < daysRaw.length; i += 1) {
    const parsedDay = parseWeekDigestDay(daysRaw[i], i);
    if (!parsedDay.ok) {
      return parsedDay;
    }
    days.push(parsedDay.value);
  }

  const urgentRaw = raw["urgent_deadlines"];
  if (urgentRaw !== undefined && urgentRaw !== null && !Array.isArray(urgentRaw)) {
    return { ok: false, reason: 'Field "urgent_deadlines" must be an array' };
  }
  const urgentDeadlines: WeekDigestDeadline[] = [];
  for (const item of urgentRaw ?? []) {
    const parsed = parseWeekDigestDeadline(item);
    if (!parsed.ok) {
      return parsed;
    }
    urgentDeadlines.push(parsed.value);
  }

  const totalCoursesRes = readOptionalNumber(raw, "total_courses");
  if (!totalCoursesRes.ok) {
    return totalCoursesRes;
  }
  const totalDeadlinesRes = readOptionalNumber(raw, "total_deadlines");
  if (!totalDeadlinesRes.ok) {
    return totalDeadlinesRes;
  }
  const warningsRes = parseWarningStrings(raw["cross_campus_warnings"], "cross_campus_warnings");
  if (!warningsRes.ok) {
    return warningsRes;
  }
  const weekLabelRes = readOptionalString(raw, "week_label");
  if (!weekLabelRes.ok) {
    return weekLabelRes;
  }

  const computedCourses = days.reduce((sum, day) => sum + day.courses.length, 0);
  const computedDeadlines = Math.max(
    urgentDeadlines.length,
    days.reduce((sum, day) => sum + day.deadlines.length, 0),
  );

  return {
    ok: true,
    value: {
      weekLabel: weekLabelRes.value ?? pickFirstString(raw, ["semester", "week"]),
      days,
      urgentDeadlines,
      totalCourses: totalCoursesRes.value ?? computedCourses,
      totalDeadlines: totalDeadlinesRes.value ?? computedDeadlines,
      crossCampusWarnings: warningsRes.value,
    },
  };
}

function parseCourseExploreItem(raw: unknown, index: number): ParseResult<CourseExploreItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `Course item at index ${index} must be an object` };
  }
  const title = pickFirstString(raw, ["title", "name", "course_name"]);
  if (title === null) {
    return { ok: false, reason: `Course item at index ${index} is missing title` };
  }
  const tagsRes = readStringArray(raw, "tags");
  if (!tagsRes.ok) {
    return tagsRes;
  }
  const reviewCountRaw = raw["review_count"];
  let reviewCount: number | null = null;
  if (reviewCountRaw !== undefined && reviewCountRaw !== null) {
    const parsedReviewCount = readOptionalNumber(raw, "review_count");
    if (!parsedReviewCount.ok) {
      return parsedReviewCount;
    }
    reviewCount = parsedReviewCount.value;
  } else {
    reviewCount = pickFirstNumber(raw, ["reviews_count", "comment_count", "count"]);
  }

  const rating = pickFirstNumber(raw, ["rating", "score", "avg_rating", "stars"]);
  const ratingLabel =
    rating !== null
      ? rating.toFixed(1)
      : pickFirstString(raw, ["rating", "score", "avg_rating", "stars"]);
  const credits = pickFirstNumber(raw, ["credits", "credit"]);
  const rawCampus = pickFirstString(raw, ["campus", "location"]);

  return {
    ok: true,
    value: {
      id: pickFirstString(raw, ["id", "course_id", "code", "course_code"]) ?? `course-${index}`,
      title,
      code: pickFirstString(raw, ["code", "course_code"]),
      teacher: pickFirstString(raw, ["teacher", "teachers", "instructor"]),
      department: pickFirstString(raw, ["department", "college", "faculty"]),
      credits,
      rating,
      ratingLabel,
      reviewCount,
      campus: rawCampus !== null ? normalizeCampus(rawCampus) : null,
      summary: pickFirstString(raw, ["summary", "snippet", "description", "latest_review", "excerpt"]),
      tags: tagsRes.value,
      url: pickFirstString(raw, ["url", "link"]),
    },
  };
}

function parseCoursePkSection(raw: unknown, index: number): ParseResult<CoursePkSection> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `PK section at index ${index} must be an object` };
  }
  const courseName = pickFirstString(raw, ["course_name", "name", "title", "course"]);
  if (courseName === null) {
    return { ok: false, reason: `PK section at index ${index} is missing course name` };
  }
  const location = pickFirstString(raw, ["location", "room", "classroom", "place"]);
  const campusRaw = pickFirstString(raw, ["campus"]);
  const enrolled = pickFirstNumber(raw, ["enrolled", "selected", "current"]);
  const limit = pickFirstNumber(raw, ["capacity", "limit", "max_capacity", "quota"]);
  const capacityText =
    pickFirstString(raw, ["capacity_text", "enrollment"]) ??
    (enrolled !== null && limit !== null
      ? `${enrolled}/${limit}`
      : pickFirstString(raw, ["capacity", "limit", "quota"]));

  let schedule = pickFirstString(raw, [
    "schedule",
    "time",
    "time_slot",
    "time_text",
    "arrange",
    "teaching_time",
    "slot",
    "sections",
    "section",
  ]);
  if (schedule === null && Array.isArray(raw["time_slots"])) {
    const slots = raw["time_slots"].filter(
      (slot): slot is string => typeof slot === "string" && slot.trim().length > 0,
    );
    if (slots.length > 0) {
      schedule = slots.join(" · ");
    }
  }

  return {
    ok: true,
    value: {
      courseCode: pickFirstString(raw, ["course_code", "code", "class_code", "id"]),
      courseName,
      teacher: pickFirstString(raw, ["teacher", "teachers", "instructor"]),
      campus: normalizeCampus(campusRaw, location),
      schedule,
      location,
      credits: pickFirstString(raw, ["credits", "credit"]),
      capacity: capacityText,
      semester: pickFirstString(raw, ["semester", "term"]),
    },
  };
}

export function parseCourseExploreData(raw: unknown): ParseResult<CourseExploreData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CourseExploreData payload must be an object" };
  }
  const queryRes = readOptionalString(raw, "query");
  if (!queryRes.ok) {
    return queryRes;
  }
  const noticeRes = readOptionalString(raw, "community_notice");
  if (!noticeRes.ok) {
    return noticeRes;
  }
  const coursesRaw = raw["courses"];
  if (!Array.isArray(coursesRaw)) {
    return { ok: false, reason: 'Field "courses" must be an array' };
  }
  const courses: CourseExploreItem[] = [];
  for (let i = 0; i < coursesRaw.length; i += 1) {
    const parsed = parseCourseExploreItem(coursesRaw[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    courses.push(parsed.value);
  }

  const pkRaw = raw["pk_sections"];
  if (pkRaw !== undefined && pkRaw !== null && !Array.isArray(pkRaw)) {
    return { ok: false, reason: 'Field "pk_sections" must be an array' };
  }
  const pkSections: CoursePkSection[] = [];
  for (let i = 0; i < (pkRaw ?? []).length; i += 1) {
    const parsed = parseCoursePkSection(pkRaw?.[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    pkSections.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      query: queryRes.value ?? "",
      communityNotice: noticeRes.value ?? DEFAULT_YOURTJ_COMMUNITY_NOTICE,
      courses,
      pkSections,
    },
  };
}

function parseShuttleNextBus(raw: unknown, index: number): ParseResult<ShuttleNextBus> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return {
      ok: true,
      value: {
        route: raw.trim(),
        departureTime: null,
        fromCampus: null,
        toCampus: null,
        status: null,
        seatsLeft: null,
      },
    };
  }
  if (!isRecord(raw)) {
    return { ok: false, reason: `next_buses[${index}] must be an object` };
  }
  const fromCampus = pickFirstString(raw, ["from_campus", "origin", "from", "start"]);
  const toCampus = pickFirstString(raw, ["to_campus", "destination", "to", "end"]);
  const route =
    pickFirstString(raw, ["route", "line", "name", "direction", "title"]) ??
    (fromCampus !== null && toCampus !== null ? `${fromCampus} → ${toCampus}` : null);
  if (route === null) {
    return { ok: false, reason: `next_buses[${index}] is missing route` };
  }
  const seatsLeftRes = readOptionalNumber(raw, "seats_left");
  if (!seatsLeftRes.ok) {
    return seatsLeftRes;
  }
  const minutesLeft = pickFirstNumber(raw, ["minutes_left", "wait_minutes"]);
  const explicitStatus = pickFirstString(raw, ["status", "note", "remark", "remaining"]);
  return {
    ok: true,
    value: {
      route,
      departureTime: pickFirstString(raw, ["departure_time", "departure", "time", "next_time"]),
      fromCampus,
      toCampus,
      status: explicitStatus ?? (minutesLeft !== null ? `约 ${minutesLeft} 分钟后发车` : null),
      seatsLeft: seatsLeftRes.value ?? pickFirstNumber(raw, ["remaining_seats", "available_seats"]),
    },
  };
}

function parseShuttleLine(raw: unknown, index: number): ParseResult<ShuttleLine> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return {
      ok: true,
      value: {
        name: raw.trim(),
        direction: null,
        schedule: null,
        boardingPoint: null,
        campus: null,
        note: null,
      },
    };
  }
  if (!isRecord(raw)) {
    return { ok: false, reason: `shuttle_lines[${index}] must be an object` };
  }
  const name = pickFirstString(raw, ["name", "line", "route", "title"]);
  if (name === null) {
    return { ok: false, reason: `shuttle_lines[${index}] is missing name` };
  }
  let schedule = pickFirstString(raw, [
    "schedule",
    "times",
    "departure_times",
    "hours",
    "frequency",
    "interval",
  ]);
  if (schedule === null) {
    const timesRaw = raw["times"] ?? raw["departure_times"] ?? raw["departures"];
    if (Array.isArray(timesRaw)) {
      const tokens = timesRaw.filter((t): t is string => typeof t === "string" && t.trim().length > 0);
      if (tokens.length > 0) {
        schedule = tokens.join(" / ");
      }
    }
  }
  if (schedule === null) {
    const firstBus = pickFirstString(raw, ["first_bus", "start_time"]);
    const lastBus = pickFirstString(raw, ["last_bus", "end_time"]);
    if (firstBus !== null && lastBus !== null) {
      schedule = `${firstBus} - ${lastBus}`;
    }
  }
  const rawCampus = pickFirstString(raw, ["campus", "from_campus"]);
  return {
    ok: true,
    value: {
      name,
      direction: pickFirstString(raw, ["direction", "from_to", "route_desc"]),
      schedule,
      boardingPoint: pickFirstString(raw, ["boarding_point", "stop", "station", "location"]),
      campus: rawCampus !== null ? normalizeCampus(rawCampus, name) : null,
      note: pickFirstString(raw, ["note", "remark", "summary", "weekday_type"]),
    },
  };
}

export function parseCampusShuttleData(raw: unknown): ParseResult<CampusShuttleData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CampusShuttleData payload must be an object" };
  }
  const hasKnownKey =
    "next_buses" in raw || "shuttle_lines" in raw || "degraded_notice" in raw;
  if (!hasKnownKey) {
    return { ok: false, reason: "CampusShuttleData missing shuttle fields" };
  }
  const degradedRes = readOptionalString(raw, "degraded_notice");
  if (!degradedRes.ok) {
    return degradedRes;
  }

  const nextRaw = raw["next_buses"];
  if (nextRaw !== undefined && nextRaw !== null && !Array.isArray(nextRaw)) {
    return { ok: false, reason: 'Field "next_buses" must be an array' };
  }
  const nextBuses: ShuttleNextBus[] = [];
  for (let i = 0; i < (nextRaw ?? []).length; i += 1) {
    const parsed = parseShuttleNextBus(nextRaw?.[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    nextBuses.push(parsed.value);
  }

  const linesRaw = raw["shuttle_lines"];
  if (linesRaw !== undefined && linesRaw !== null && !Array.isArray(linesRaw)) {
    return { ok: false, reason: 'Field "shuttle_lines" must be an array' };
  }
  const shuttleLines: ShuttleLine[] = [];
  for (let i = 0; i < (linesRaw ?? []).length; i += 1) {
    const parsed = parseShuttleLine(linesRaw?.[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    shuttleLines.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      nextBuses,
      shuttleLines,
      degradedNotice: degradedRes.value,
    },
  };
}

function parseCampusBuilding(raw: unknown, index: number): ParseResult<CampusBuilding> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    const name = raw.trim();
    return {
      ok: true,
      value: {
        id: `building-${index}`,
        name,
        campus: normalizeCampus(null, name),
        roomCount: null,
        freeCount: null,
      },
    };
  }
  if (!isRecord(raw)) {
    return { ok: false, reason: `buildings[${index}] must be an object` };
  }
  const name = pickFirstString(raw, ["name", "building_name", "building", "title", "code"]);
  if (name === null) {
    return { ok: false, reason: `buildings[${index}] is missing name` };
  }
  const campusRaw = pickFirstString(raw, ["campus", "campus_name"]);
  return {
    ok: true,
    value: {
      id: pickFirstString(raw, ["id", "code", "building_id"]) ?? name,
      name,
      campus: normalizeCampus(campusRaw, name),
      roomCount: pickFirstNumber(raw, ["room_count", "total_rooms", "count"]),
      freeCount: pickFirstNumber(raw, ["free_count", "available_rooms", "idle_count"]),
    },
  };
}

function parseCampusRoom(raw: unknown, index: number): ParseResult<CampusRoom> {
  if (typeof raw === "string" && raw.trim().length > 0) {
    const name = raw.trim();
    return {
      ok: true,
      value: {
        name,
        building: null,
        campus: normalizeCampus(null, name),
        floor: null,
        capacity: null,
        status: null,
        isFree: null,
      },
    };
  }
  if (!isRecord(raw)) {
    return { ok: false, reason: `rooms[${index}] must be an object` };
  }
  const name = pickFirstString(raw, ["name", "room_name", "room", "code", "title"]);
  if (name === null) {
    return { ok: false, reason: `rooms[${index}] is missing name` };
  }
  const building = pickFirstString(raw, ["building", "building_name"]);
  const campusRaw = pickFirstString(raw, ["campus", "campus_name"]);
  const status = pickFirstString(raw, ["status", "availability", "state", "free_slots"]);
  const rawFree = raw["is_free"] ?? raw["available"] ?? raw["free"];
  let isFree: boolean | null = null;
  if (typeof rawFree === "boolean") {
    isFree = rawFree;
  } else if (status !== null) {
    if (status.includes("空闲") || status.toLowerCase().includes("free") || status.includes("可用")) {
      isFree = true;
    } else if (status.includes("占用") || status.includes("上课") || status.toLowerCase().includes("busy")) {
      isFree = false;
    }
  }

  return {
    ok: true,
    value: {
      name,
      building,
      campus: normalizeCampus(campusRaw, building ?? name),
      floor: pickFirstString(raw, ["floor", "level"]),
      capacity: pickFirstNumber(raw, ["capacity", "seats", "seat_count"]),
      status,
      isFree,
    },
  };
}

export function parseCampusRoomsData(raw: unknown): ParseResult<CampusRoomsData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CampusRoomsData payload must be an object" };
  }
  if (!("buildings" in raw) && !("rooms" in raw)) {
    return { ok: false, reason: 'CampusRoomsData must include "buildings" or "rooms"' };
  }
  const queryRes = readOptionalString(raw, "query");
  if (!queryRes.ok) {
    return queryRes;
  }

  const buildingsRaw = raw["buildings"];
  if (buildingsRaw !== undefined && buildingsRaw !== null && !Array.isArray(buildingsRaw)) {
    return { ok: false, reason: 'Field "buildings" must be an array' };
  }
  const buildings: CampusBuilding[] = [];
  for (let i = 0; i < (buildingsRaw ?? []).length; i += 1) {
    const parsed = parseCampusBuilding(buildingsRaw?.[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    buildings.push(parsed.value);
  }

  const roomsRaw = raw["rooms"];
  if (roomsRaw !== undefined && roomsRaw !== null && !Array.isArray(roomsRaw)) {
    return { ok: false, reason: 'Field "rooms" must be an array' };
  }
  const rooms: CampusRoom[] = [];
  for (let i = 0; i < (roomsRaw ?? []).length; i += 1) {
    const parsed = parseCampusRoom(roomsRaw?.[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    rooms.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      query: queryRes.value ?? "",
      buildings,
      rooms,
    },
  };
}

function parseSportsVenueItem(raw: unknown, index: number): ParseResult<SportsVenueItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: `venues[${index}] must be an object` };
  }
  const name = pickFirstString(raw, ["name", "venue", "venue_name", "title"]);
  if (name === null) {
    return { ok: false, reason: `venues[${index}] is missing name` };
  }
  const location = pickFirstString(raw, ["location", "address", "building"]);
  const campusRaw = pickFirstString(raw, ["campus", "campus_name"]);
  let openHours = pickFirstString(raw, ["open_hours", "hours", "time", "schedule", "opening_hours"]);
  if (openHours === null) {
    const hoursRaw = raw["open_hours"] ?? raw["hours"];
    if (Array.isArray(hoursRaw)) {
      const tokens = hoursRaw.filter((t): t is string => typeof t === "string" && t.trim().length > 0);
      if (tokens.length > 0) {
        openHours = tokens.join(" · ");
      }
    } else if (isRecord(hoursRaw)) {
      const weekdayHours = pickFirstString(hoursRaw, ["weekday", "weekdays", "workday"]);
      const weekendHours = pickFirstString(hoursRaw, ["weekend", "weekends", "holiday"]);
      const segments: string[] = [];
      if (weekdayHours !== null) segments.push(`工作日 ${weekdayHours}`);
      if (weekendHours !== null) segments.push(`周末 ${weekendHours}`);
      if (segments.length > 0) {
        openHours = segments.join(" / ");
      }
    }
  }
  return {
    ok: true,
    value: {
      name,
      campus: normalizeCampus(campusRaw, location ?? name),
      sportType: pickFirstString(raw, ["sport_type", "sport", "category", "type"]),
      openHours,
      location,
      status: pickFirstString(raw, ["status", "state", "availability"]),
      notice: pickFirstString(raw, ["notice", "note", "remark", "fee", "rules"]),
    },
  };
}

export function parseCampusSportsData(raw: unknown): ParseResult<CampusSportsData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CampusSportsData payload must be an object" };
  }
  const semesterRes = readOptionalString(raw, "semester_label");
  if (!semesterRes.ok) {
    return semesterRes;
  }
  const venuesRaw = raw["venues"];
  if (!Array.isArray(venuesRaw)) {
    return { ok: false, reason: 'Field "venues" must be an array' };
  }
  const venues: SportsVenueItem[] = [];
  for (let i = 0; i < venuesRaw.length; i += 1) {
    const parsed = parseSportsVenueItem(venuesRaw[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    venues.push(parsed.value);
  }
  return {
    ok: true,
    value: {
      semesterLabel: semesterRes.value,
      venues,
    },
  };
}

export function parseDeepServiceEnvelope<T>(
  raw: unknown,
  parseData: (data: unknown) => ParseResult<T>,
): ParseResult<CampusServiceEnvelope<T>> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CampusServiceEnvelope payload must be an object" };
  }
  const statusRaw = raw["status"];
  if (typeof statusRaw !== "string" || !isCampusServiceStatus(statusRaw)) {
    return { ok: false, reason: "Invalid CampusServiceEnvelope status" };
  }
  const fetchedAt = pickFirstString(raw, ["fetched_at"]) ?? new Date().toISOString();
  const officialPortalUrl =
    pickFirstString(raw, ["official_portal_url"]) ?? "https://1.tongji.edu.cn";
  const noticeRes = readOptionalString(raw, "notice");
  if (!noticeRes.ok) {
    return noticeRes;
  }

  const dataRaw = raw["data"];
  if (dataRaw === undefined || dataRaw === null) {
    return {
      ok: true,
      value: {
        status: statusRaw,
        fetchedAt,
        officialPortalUrl,
        data: null,
        notice: noticeRes.value,
      },
    };
  }

  const parsedData = parseData(dataRaw);
  if (!parsedData.ok) {
    return parsedData;
  }

  return {
    ok: true,
    value: {
      status: statusRaw,
      fetchedAt,
      officialPortalUrl,
      data: parsedData.value,
      notice: noticeRes.value,
    },
  };
}

async function fetchDeepEnvelope<T>(
  path: string,
  parseData: (data: unknown) => ParseResult<T>,
  defaultPortalUrl: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<T>>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(path, buildRequestInit({ signal: options.signal }));
  if (response.status === 401) {
    return {
      ok: true,
      value: {
        status: "login_required",
        fetchedAt: new Date().toISOString(),
        officialPortalUrl: defaultPortalUrl,
        data: null,
        notice: "请先完成同济统一身份认证后查看个人校务数据。",
      },
    };
  }
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseDeepServiceEnvelope(json, parseData);
}

export function fetchWeekDigest(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<WeekDigestData>>> {
  return fetchDeepEnvelope(
    "/api/v1/campus-services/week-digest",
    parseWeekDigestData,
    "https://1.tongji.edu.cn/workbench",
    options,
  );
}

export function exploreCampusCourses(
  query: string,
  options: ExploreCoursesOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CourseExploreData>>> {
  const params = new URLSearchParams();
  params.set("q", query.trim());
  if (options.semester !== undefined && options.semester.trim().length > 0) {
    params.set("semester", options.semester.trim());
  }
  return fetchDeepEnvelope(
    `/api/v1/campus-services/courses/explore?${params.toString()}`,
    parseCourseExploreData,
    "https://f.yourtj.de",
    options,
  );
}

export function fetchCampusShuttle(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusShuttleData>>> {
  return fetchDeepEnvelope(
    "/api/v1/campus-services/life/shuttle",
    parseCampusShuttleData,
    "https://1.tongji.edu.cn",
    options,
  );
}

export function fetchCampusRooms(
  query = "",
  options: FetchRoomsOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusRoomsData>>> {
  const params = new URLSearchParams();
  const trimmedQuery = query.trim();
  if (trimmedQuery.length > 0) {
    params.set("q", trimmedQuery);
  }
  if (options.building !== undefined && options.building.trim().length > 0) {
    params.set("building", options.building.trim());
  }
  const qs = params.toString();
  const path =
    qs.length > 0
      ? `/api/v1/campus-services/life/rooms?${qs}`
      : "/api/v1/campus-services/life/rooms";
  return fetchDeepEnvelope(
    path,
    parseCampusRoomsData,
    "https://1.tongji.edu.cn",
    options,
  );
}

export function fetchCampusSports(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusSportsData>>> {
  return fetchDeepEnvelope(
    "/api/v1/campus-services/life/sports",
    parseCampusSportsData,
    "https://1.tongji.edu.cn",
    options,
  );
}
