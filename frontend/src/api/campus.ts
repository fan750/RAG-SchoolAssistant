import {
  type AcademicsData,
  type AssignmentItem,
  type CalendarWeekSummary,
  type CampusCardData,
  type CampusNoticeItem,
  type CampusOverviewData,
  type CampusServiceEnvelope,
  type CourseSlotItem,
  type CreditMetricItem,
  type GradeItem,
  type JwExamItem,
  type JwNoticeDetail,
  type JwNoticeItem,
  type JwSchemeDetail,
  type JwSchemeSection,
  type JwSchemeSummary,
  type JwSchemeTable,
  type LibraryBookItem,
  type LibraryLoanItem,
  type LibrarySeatArea,
  type LibrarySeatsData,
  type ServiceGuideItem,
  type TimetableData,
  type TodayAgendaData,
  type YourTjCourseItem,
  type YourTjWikiItem,
  isCampusServiceStatus,
} from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readHttpErrorMessage,
  readOptionalString,
  summarizeUnknownText,
} from "./guards";

export function parseCampusServiceEnvelope<T>(
  raw: unknown,
  parseData: (data: unknown) => T | null,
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
  const parsedData = dataRaw === undefined || dataRaw === null ? null : parseData(dataRaw);

  return {
    ok: true,
    value: {
      status: statusRaw,
      fetchedAt,
      officialPortalUrl,
      data: parsedData,
      notice: noticeRes.value,
    },
  };
}

function unwrapArray(raw: unknown, candidateKeys: readonly string[]): readonly unknown[] {
  if (Array.isArray(raw)) {
    return raw;
  }
  if (isRecord(raw)) {
    for (const key of candidateKeys) {
      const candidate = raw[key];
      if (Array.isArray(candidate)) {
        return candidate;
      }
      if (isRecord(candidate)) {
        for (const nestedKey of ["items", "list", "rows", "data"]) {
          const nested = candidate[nestedKey];
          if (Array.isArray(nested)) {
            return nested;
          }
        }
      }
    }
  }
  return [];
}

function parseWeekday(value: unknown): number | null {
  if (typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= 7) {
    return value;
  }
  if (typeof value === "string") {
    const trimmed = value.trim();
    const numeric = Number(trimmed);
    if (Number.isInteger(numeric) && numeric >= 1 && numeric <= 7) {
      return numeric;
    }
    const dayMap: Readonly<Record<string, number>> = {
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
    const exact = dayMap[trimmed];
    if (exact !== undefined) {
      return exact;
    }
    for (const [token, dayNum] of Object.entries(dayMap)) {
      if (trimmed.includes(token)) {
        return dayNum;
      }
    }
  }
  return null;
}

function parseCourseSlot(raw: unknown): CourseSlotItem | null {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return {
      title: raw.trim(),
      weekday: null,
      section: null,
      time: null,
      location: null,
      teacher: null,
      weeks: null,
    };
  }
  if (!isRecord(raw)) {
    return null;
  }
  const title = pickFirstString(raw, [
    "course_name",
    "courseName",
    "course",
    "title",
    "name",
    "subject",
  ]);
  if (title === null) {
    return null;
  }
  const weekday =
    parseWeekday(raw["weekday"] ?? raw["day_of_week"] ?? raw["day"] ?? raw["day_label"]) ?? null;
  const section = pickFirstString(raw, ["section", "sections", "period", "slot", "jieci"]);
  const startTime = pickFirstString(raw, ["start_time", "start"]);
  const endTime = pickFirstString(raw, ["end_time", "end"]);
  const explicitTime = pickFirstString(raw, ["time", "time_range", "schedule_time"]);
  const time =
    explicitTime ??
    (startTime !== null && endTime !== null ? `${startTime} - ${endTime}` : startTime ?? section);
  const location = pickFirstString(raw, ["location", "room", "classroom", "place", "address"]);
  const teacher = pickFirstString(raw, ["teacher", "instructor", "lecturer", "teachers"]);
  const weeks = pickFirstString(raw, ["weeks", "week_range", "week_text"]);

  return { title, weekday, section, time, location, teacher, weeks };
}

function parseAssignment(raw: unknown, index: number, defaultOverdue: boolean): AssignmentItem | null {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return {
      id: `assignment-${index}`,
      title: raw.trim(),
      courseName: null,
      dueAt: null,
      status: null,
      overdue: defaultOverdue,
      url: null,
    };
  }
  if (!isRecord(raw)) {
    return null;
  }
  const title = pickFirstString(raw, ["title", "name", "assignment_name", "task"]);
  if (title === null) {
    return null;
  }
  const id = pickFirstString(raw, ["id", "assignment_id"]) ?? `assignment-${index}`;
  const courseName = pickFirstString(raw, ["course_name", "courseName", "course", "context_name"]);
  const dueAt = pickFirstString(raw, ["due_at", "due", "deadline", "scheduled", "due_date"]);
  const status = pickFirstString(raw, ["submission_status", "status", "workflow_state", "state"]);
  const overdueRaw = raw["overdue"];
  const overdue = typeof overdueRaw === "boolean" ? overdueRaw : defaultOverdue;
  const url = pickFirstString(raw, ["html_url", "url", "link"]);

  return { id, title, courseName, dueAt, status, overdue, url };
}

function parseCalendarWeek(raw: unknown): CalendarWeekSummary {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return { semester: null, week: null, label: raw.trim(), dateRange: null };
  }
  if (isRecord(raw)) {
    const inner = isRecord(raw["data"]) ? raw["data"] : raw;
    const semester = pickFirstString(inner, ["semester", "term", "term_name", "academic_term"]);
    const week = pickFirstNumber(inner, ["week", "term_week", "teaching_week", "week_no"]);
    const dateRange = pickFirstString(inner, ["date_range", "range", "dates"]);
    const explicitLabel = pickFirstString(inner, ["label", "summary", "title"]);
    const composedLabel =
      explicitLabel ??
      (semester !== null && week !== null
        ? `${semester} · 第 ${week} 教学周`
        : week !== null
          ? `当前第 ${week} 教学周`
          : semester ?? summarizeUnknownText(inner, "同济校历"));
    return { semester, week, label: composedLabel, dateRange };
  }
  return { semester: null, week: null, label: "同济校历", dateRange: null };
}

export function parseCampusOverviewData(raw: unknown): CampusOverviewData | null {
  if (!isRecord(raw)) {
    return null;
  }
  return {
    calendarWeek: parseCalendarWeek(raw["calendar_week"]),
    libraryHoursSiping: summarizeUnknownText(raw["library_hours_siping"], "四平路校区图书馆 08:00 - 22:00"),
    libraryHoursJiading: summarizeUnknownText(raw["library_hours_jiading"], "嘉定校区图书馆 08:00 - 22:00"),
    clinicGuide: summarizeUnknownText(raw["clinic_guide"], "校医院门诊及急诊指南"),
    shuttleHint: summarizeUnknownText(raw["shuttle_hint"], "四平 ↔ 嘉定班车与地铁短驳"),
  };
}

export function parseTodayAgendaData(raw: unknown): TodayAgendaData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const coursesRaw = unwrapArray(raw["courses_today"] ?? raw["courses"], ["items", "courses", "list"]);
  const assignmentsRaw = unwrapArray(raw["assignments_due_today"] ?? raw["assignments"], [
    "items",
    "assignments",
    "list",
  ]);
  const coursesToday: CourseSlotItem[] = [];
  for (const item of coursesRaw) {
    const parsed = parseCourseSlot(item);
    if (parsed !== null) {
      coursesToday.push(parsed);
    }
  }
  const assignmentsDueToday: AssignmentItem[] = [];
  assignmentsRaw.forEach((item, index) => {
    const parsed = parseAssignment(item, index, false);
    if (parsed !== null) {
      assignmentsDueToday.push(parsed);
    }
  });
  return { coursesToday, assignmentsDueToday };
}

export function parseTimetableData(raw: unknown): TimetableData | null {
  const courses: CourseSlotItem[] = [];
  let weekLabel: string | null = null;
  if (isRecord(raw)) {
    weekLabel = pickFirstString(raw, ["week_label", "week", "term", "semester"]);
    const days = raw["days"];
    if (Array.isArray(days)) {
      for (const dayEntry of days) {
        if (!isRecord(dayEntry)) continue;
        const dayNum = parseWeekday(dayEntry["weekday"] ?? dayEntry["day"] ?? dayEntry["label"]);
        const dayCourses = unwrapArray(dayEntry["courses"] ?? dayEntry["items"], ["items", "courses"]);
        for (const item of dayCourses) {
          const parsed = parseCourseSlot(item);
          if (parsed !== null) {
            courses.push({
              ...parsed,
              weekday: parsed.weekday ?? dayNum,
            });
          }
        }
      }
    }
  }
  if (courses.length === 0) {
    const flat = unwrapArray(raw, ["courses", "items", "timetable", "entries", "data"]);
    for (const item of flat) {
      const parsed = parseCourseSlot(item);
      if (parsed !== null) {
        courses.push(parsed);
      }
    }
  }
  return { weekLabel, courses };
}

export function parseAcademicsData(raw: unknown): AcademicsData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const gradesContainer = raw["grades"];
  const creditsContainer = raw["credits"];

  const gradeItemsRaw = unwrapArray(gradesContainer, ["items", "grades", "courses", "list", "data"]);
  const grades: GradeItem[] = [];
  for (const item of gradeItemsRaw) {
    if (!isRecord(item)) continue;
    const courseName = pickFirstString(item, ["course_name", "courseName", "name", "title", "course"]);
    if (courseName === null) continue;
    grades.push({
      courseName,
      courseCode: pickFirstString(item, ["course_code", "code", "id"]),
      semester: pickFirstString(item, ["semester", "term", "term_name"]),
      credit: pickFirstString(item, ["credit", "credits"]),
      score: pickFirstString(item, ["score", "grade", "final_score", "mark"]) ?? "已出分",
      gradePoint: pickFirstString(item, ["grade_point", "gpa", "point"]),
    });
  }

  let gpa: string | null = null;
  let earnedCredits: string | null = null;
  const creditMetrics: CreditMetricItem[] = [];

  const creditSource = isRecord(creditsContainer) ? creditsContainer : raw;
  gpa =
    pickFirstString(creditSource, ["gpa", "average_gpa", "total_gpa"]) ??
    (isRecord(gradesContainer) ? pickFirstString(gradesContainer, ["gpa", "average_gpa"]) : null);
  earnedCredits = pickFirstString(creditSource, [
    "earned_credits",
    "total_credits",
    "completed_credits",
    "credits_earned",
  ]);

  const creditCategories = unwrapArray(creditsContainer, ["items", "categories", "groups", "list", "data"]);
  for (const cat of creditCategories) {
    if (!isRecord(cat)) continue;
    const label = pickFirstString(cat, ["category", "name", "label", "module", "type"]);
    const earned = pickFirstString(cat, ["earned", "completed", "actual", "value"]);
    const required = pickFirstString(cat, ["required", "target", "total"]);
    if (label !== null) {
      const value =
        earned !== null && required !== null ? `${earned} / ${required}` : earned ?? required ?? "-";
      creditMetrics.push({ label, value });
    }
  }

  return { gpa, earnedCredits, creditMetrics, grades };
}

export function parseAssignmentsData(
  raw: unknown,
  defaultOverdue: boolean,
): readonly AssignmentItem[] {
  const itemsRaw = unwrapArray(raw, ["assignments", "items", "list", "data"]);
  const items: AssignmentItem[] = [];
  itemsRaw.forEach((item, index) => {
    const parsed = parseAssignment(item, index, defaultOverdue);
    if (parsed !== null) {
      items.push(parsed);
    }
  });
  return items;
}

export function parseLibrarySeatsData(raw: unknown): LibrarySeatsData | null {
  if (!isRecord(raw)) {
    return null;
  }
  const areasRaw = unwrapArray(raw["seats"] ?? raw["areas"] ?? raw["availability"] ?? raw, [
    "areas",
    "items",
    "zones",
    "floors",
    "data",
  ]);
  const areas: LibrarySeatArea[] = [];
  for (const item of areasRaw) {
    if (!isRecord(item)) continue;
    const name = pickFirstString(item, ["area", "name", "zone", "floor", "room", "library"]);
    if (name === null) continue;
    const available = pickFirstNumber(item, ["available", "free", "remaining", "free_seats"]);
    const total = pickFirstNumber(item, ["total", "capacity", "total_seats"]);
    const statusText =
      pickFirstString(item, ["status_text", "status", "summary"]) ??
      (available !== null && total !== null
        ? `余座 ${available} / ${total}`
        : available !== null
          ? `余座 ${available}`
          : "开放中");
    areas.push({
      name,
      campus: pickFirstString(item, ["campus", "building", "branch"]),
      available,
      total,
      statusText,
    });
  }

  const loansRaw = unwrapArray(raw["loans"] ?? raw["active_loans"], ["items", "loans", "list", "data"]);
  const loans: LibraryLoanItem[] = [];
  for (const item of loansRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "book_title", "name"]);
    if (title === null) continue;
    loans.push({
      title,
      author: pickFirstString(item, ["author", "authors"]),
      dueDate: pickFirstString(item, ["due_date", "due", "return_date"]),
      location: pickFirstString(item, ["location", "library", "branch"]),
      status: pickFirstString(item, ["status", "state"]),
    });
  }

  return { areas, loans };
}

export function parseLibraryBooksData(raw: unknown): readonly LibraryBookItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "books", "results", "records", "data"]);
  const books: LibraryBookItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "name", "book_title"]);
    if (title === null) continue;
    const availNum = pickFirstNumber(item, ["available", "available_count", "loanable"]);
    const totalNum = pickFirstNumber(item, ["total", "total_count", "holdings_count"]);
    const availability =
      pickFirstString(item, ["availability", "status_text"]) ??
      (availNum !== null && totalNum !== null
        ? `可借 ${availNum} / 馆藏 ${totalNum}`
        : availNum !== null
          ? `可借 ${availNum} 册`
          : null);
    books.push({
      title,
      author: pickFirstString(item, ["author", "authors", "creator"]),
      callNumber: pickFirstString(item, ["call_number", "call_no", "isbn"]),
      publisher: pickFirstString(item, ["publisher", "press", "year"]),
      availability,
      location: pickFirstString(item, ["location", "library", "campus"]),
      url: pickFirstString(item, ["url", "detail_url", "link"]),
    });
  }
  return books;
}

export function parseCampusCardData(raw: unknown): CampusCardData | null {
  if (typeof raw === "string" || typeof raw === "number") {
    return {
      balance: String(raw),
      status: null,
      updatedAt: null,
      summaryText: null,
    };
  }
  if (!isRecord(raw)) {
    return null;
  }
  const inner = isRecord(raw["data"]) ? raw["data"] : raw;
  const balance = pickFirstString(inner, ["balance", "amount", "card_balance", "remaining", "money"]);
  const status = pickFirstString(inner, ["card_status", "status", "state"]);
  const updatedAt = pickFirstString(inner, ["updated_at", "timestamp", "time"]);
  const summaryText = pickFirstString(inner, ["summary", "detail", "message"]);
  return { balance, status, updatedAt, summaryText };
}

export function parseCampusNoticesData(raw: unknown): readonly CampusNoticeItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "notices", "results", "list", "data"]);
  const notices: CampusNoticeItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "name", "subject"]);
    if (title === null) continue;
    notices.push({
      title,
      department: pickFirstString(item, ["department", "publisher", "source", "unit"]),
      publishedAt: pickFirstString(item, ["published_at", "date", "time", "created_at"]),
      summary: pickFirstString(item, ["summary", "snippet", "excerpt", "content"]),
      url: pickFirstString(item, ["url", "link", "href"]),
    });
  }
  return notices;
}

export function parseServiceGuidesData(raw: unknown): readonly ServiceGuideItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "services", "guides", "results", "data"]);
  const guides: ServiceGuideItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "name", "service_name"]);
    if (title === null) continue;
    guides.push({
      title,
      category: pickFirstString(item, ["category", "type", "tag"]),
      department: pickFirstString(item, ["department", "unit", "office"]),
      summary: pickFirstString(item, ["summary", "description", "guide", "snippet"]),
      url: pickFirstString(item, ["url", "link", "portal_url"]),
    });
  }
  return guides;
}

export function parseYourTjCoursesData(raw: unknown): readonly YourTjCourseItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "courses", "results", "list", "data"]);
  const courses: YourTjCourseItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "name", "course_name"]);
    if (title === null) continue;
    courses.push({
      title,
      code: pickFirstString(item, ["code", "course_code", "id"]),
      teacher: pickFirstString(item, ["teacher", "teachers", "instructor"]),
      department: pickFirstString(item, ["department", "college", "faculty"]),
      rating: pickFirstString(item, ["rating", "score", "avg_rating", "stars"]),
      reviewCount: pickFirstNumber(item, ["review_count", "reviews_count", "comment_count", "count"]),
      summary: pickFirstString(item, ["summary", "snippet", "excerpt", "latest_review"]),
      url: pickFirstString(item, ["url", "link"]),
    });
  }
  return courses;
}

export function parseYourTjWikiData(raw: unknown): readonly YourTjWikiItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "pages", "articles", "results", "list", "data"]);
  const items: YourTjWikiItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const title = pickFirstString(item, ["title", "name", "path"]);
    if (title === null) continue;
    items.push({
      title,
      category: pickFirstString(item, ["category", "section", "namespace"]),
      snippet: pickFirstString(item, ["snippet", "summary", "excerpt", "description"]),
      updatedAt: pickFirstString(item, ["updated_at", "modified_at", "date"]),
      url: pickFirstString(item, ["url", "link"]),
    });
  }
  return items;
}

async function fetchEnvelope<T>(
  path: string,
  parseData: (data: unknown) => T | null,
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
        officialPortalUrl: "https://1.tongji.edu.cn",
        data: null,
        notice: "请先完成同济统一身份认证后查看个人校务数据。",
      },
    };
  }
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseCampusServiceEnvelope(json, parseData);
}

export function fetchCampusOverview(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusOverviewData>>> {
  return fetchEnvelope("/api/v1/campus-services/overview", parseCampusOverviewData, options);
}

export function fetchCampusToday(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<TodayAgendaData>>> {
  return fetchEnvelope("/api/v1/campus-services/today", parseTodayAgendaData, options);
}

export function fetchCampusTimetable(
  week: "this" | "next",
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<TimetableData>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/timetable?week=${encodeURIComponent(week)}`,
    parseTimetableData,
    options,
  );
}

export function fetchCampusAcademics(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<AcademicsData>>> {
  return fetchEnvelope("/api/v1/campus-services/academics", parseAcademicsData, options);
}

export function fetchCampusAssignments(
  scope: "upcoming" | "overdue",
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly AssignmentItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/assignments?scope=${encodeURIComponent(scope)}`,
    (raw) => parseAssignmentsData(raw, scope === "overdue"),
    options,
  );
}

export function fetchLibrarySeats(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<LibrarySeatsData>>> {
  return fetchEnvelope("/api/v1/campus-services/library/seats", parseLibrarySeatsData, options);
}

export function searchLibraryBooks(
  keyword: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly LibraryBookItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/library/books?keyword=${encodeURIComponent(keyword)}`,
    parseLibraryBooksData,
    options,
  );
}

export function fetchCampusCard(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<CampusCardData>>> {
  return fetchEnvelope("/api/v1/campus-services/card", parseCampusCardData, options);
}

export function parseJwNoticesData(raw: unknown): readonly JwNoticeItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "notices", "list", "data"]);
  const out: JwNoticeItem[] = [];
  itemsRaw.forEach((item, idx) => {
    if (!isRecord(item)) return;
    const title = pickFirstString(item, ["title", "标题", "name"]);
    if (title === null) return;
    const id = pickFirstString(item, ["id", "notice_id"]) ?? `jw-notice-${idx}`;
    out.push({
      id,
      title,
      publishedAt: pickFirstString(item, ["date", "published_at", "publishTime", "发布日期"]),
      url: pickFirstString(item, ["url", "link"]),
    });
  });
  return out;
}

export function parseJwNoticeDetailData(raw: unknown): JwNoticeDetail | null {
  if (!isRecord(raw)) return null;
  const inner = isRecord(raw["item"]) ? raw["item"] : raw;
  const title = pickFirstString(inner, ["title", "标题", "name"]);
  if (title === null) return null;
  const id = pickFirstString(inner, ["id", "notice_id"]) ?? pickFirstString(raw, ["id"]) ?? "";
  const body = pickFirstString(inner, ["body", "content", "正文"]) ?? "";
  const rawAttachments = inner["attachments"];
  const attachments: string[] = [];
  if (Array.isArray(rawAttachments)) {
    for (const att of rawAttachments) {
      if (typeof att === "string" && att.trim().length > 0) {
        attachments.push(att.trim());
      }
    }
  }
  const rawLinks = inner["links"];
  const links: { readonly title: string; readonly url: string }[] = [];
  if (Array.isArray(rawLinks)) {
    for (const entry of rawLinks) {
      if (!isRecord(entry)) continue;
      const url = pickFirstString(entry, ["url", "href"]);
      if (url === null) continue;
      const linkTitle = pickFirstString(entry, ["title", "text"]) ?? url;
      links.push({ title: linkTitle, url });
    }
  }
  return {
    id,
    title,
    publishedAt: pickFirstString(inner, ["date", "published_at", "publishTime"]),
    url: pickFirstString(inner, ["url", "link"]),
    body,
    attachments,
    links,
  };
}

export function parseJwSchemesData(raw: unknown): readonly JwSchemeSummary[] {
  const itemsRaw = unwrapArray(raw, ["items", "schemes", "list", "data"]);
  const out: JwSchemeSummary[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const name = pickFirstString(item, ["名称", "name", "title"]);
    const id = pickFirstString(item, ["id", "scheme_id"]);
    if (name === null || id === null) continue;
    out.push({
      id,
      name,
      grade: pickFirstString(item, ["年级", "grade"]),
      url: pickFirstString(item, ["url", "link"]),
    });
  }
  return out;
}

export function parseJwSchemeDetailData(raw: unknown): JwSchemeDetail | null {
  if (!isRecord(raw)) return null;
  const inner = isRecord(raw["item"]) ? raw["item"] : raw;
  const name = pickFirstString(inner, ["名称", "name", "title"]);
  if (name === null) return null;
  const id = pickFirstString(inner, ["id"]) ?? pickFirstString(raw, ["id"]) ?? "";
  const rawSections = inner["章节"] ?? inner["sections"];
  const sections: JwSchemeSection[] = [];
  if (Array.isArray(rawSections)) {
    for (const sec of rawSections) {
      if (!isRecord(sec)) continue;
      const title = pickFirstString(sec, ["标题", "title", "name"]) ?? "章节";
      const body = pickFirstString(sec, ["正文", "body", "content"]) ?? "";
      const rawTables = sec["表格"] ?? sec["tables"];
      const tables: JwSchemeTable[] = [];
      if (Array.isArray(rawTables)) {
        for (const tbl of rawTables) {
          if (!isRecord(tbl)) continue;
          const colsRaw = tbl["列"] ?? tbl["columns"];
          const rowsRaw = tbl["行"] ?? tbl["rows"];
          const columns: string[] = [];
          if (Array.isArray(colsRaw)) {
            for (const c of colsRaw) {
              if (typeof c === "string" && c.trim().length > 0) {
                columns.push(c.trim());
              }
            }
          }
          const rows: Record<string, string | null>[] = [];
          if (Array.isArray(rowsRaw)) {
            for (const r of rowsRaw) {
              if (!isRecord(r)) continue;
              const record: Record<string, string | null> = {};
              for (const [k, v] of Object.entries(r)) {
                record[k] = v === null || v === undefined ? null : String(v);
              }
              rows.push(record);
            }
          }
          if (columns.length > 0 || rows.length > 0) {
            tables.push({ columns, rows });
          }
        }
      }
      sections.push({ title, body, tables });
    }
  }
  return {
    id,
    name,
    grade: pickFirstString(inner, ["年级", "grade"]),
    url: pickFirstString(inner, ["url", "link"]),
    sections,
  };
}

export function parseJwExamsData(raw: unknown): readonly JwExamItem[] {
  const itemsRaw = unwrapArray(raw, ["items", "exams", "list", "data"]);
  const out: JwExamItem[] = [];
  for (const item of itemsRaw) {
    if (!isRecord(item)) continue;
    const courseName = pickFirstString(item, ["课程名称", "course_name", "courseName", "course", "name", "title"]);
    if (courseName === null) continue;
    out.push({
      courseName,
      courseCode: pickFirstString(item, ["课程代码", "课程序号", "course_code", "code"]),
      examTime: pickFirstString(item, ["考试时间", "exam_time", "time", "date"]),
      location: pickFirstString(item, ["考试地点", "考场", "location", "room", "place"]),
      seat: pickFirstString(item, ["座位号", "seat"]),
      status: pickFirstString(item, ["考试性质", "状态", "status", "type"]),
    });
  }
  return out;
}

export function searchCampusNotices(
  keyword: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly CampusNoticeItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/notices?keyword=${encodeURIComponent(keyword)}`,
    parseCampusNoticesData,
    options,
  );
}

export function fetchLatestCampusNotices(
  source = "all",
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly CampusNoticeItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/notices/latest?source=${encodeURIComponent(source)}`,
    parseCampusNoticesData,
    options,
  );
}

export function fetchJwNotices(
  search?: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly JwNoticeItem[]>>> {
  const qs =
    search !== undefined && search.trim().length > 0
      ? `?search=${encodeURIComponent(search.trim())}`
      : "";
  return fetchEnvelope(`/api/v1/campus-services/jw/notices${qs}`, parseJwNoticesData, options);
}

export function fetchJwNoticeDetail(
  noticeId: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<JwNoticeDetail>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/jw/notices/${encodeURIComponent(noticeId)}`,
    parseJwNoticeDetailData,
    options,
  );
}

export function fetchJwSchemes(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly JwSchemeSummary[]>>> {
  return fetchEnvelope("/api/v1/campus-services/jw/schemes", parseJwSchemesData, options);
}

export function fetchJwSchemeDetail(
  schemeId: string,
  chapter?: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<JwSchemeDetail>>> {
  const qs =
    chapter !== undefined && chapter.trim().length > 0
      ? `?chapter=${encodeURIComponent(chapter.trim())}`
      : "";
  return fetchEnvelope(
    `/api/v1/campus-services/jw/schemes/${encodeURIComponent(schemeId)}${qs}`,
    parseJwSchemeDetailData,
    options,
  );
}

export function fetchJwExams(
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly JwExamItem[]>>> {
  return fetchEnvelope("/api/v1/campus-services/jw/exams", parseJwExamsData, options);
}

export function searchServiceGuides(
  keyword: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly ServiceGuideItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/service-guides?keyword=${encodeURIComponent(keyword)}`,
    parseServiceGuidesData,
    options,
  );
}

export function searchYourTjCourses(
  keyword: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly YourTjCourseItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/yourtj/courses?keyword=${encodeURIComponent(keyword)}`,
    parseYourTjCoursesData,
    options,
  );
}

export function searchYourTjWiki(
  keyword: string,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<readonly YourTjWikiItem[]>>> {
  return fetchEnvelope(
    `/api/v1/campus-services/yourtj/wiki?keyword=${encodeURIComponent(keyword)}`,
    parseYourTjWikiData,
    options,
  );
}
