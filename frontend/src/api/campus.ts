import type {
  AcademicsData,
  CalendarWeekSummary,
  CampusNoticeItem,
  CampusOverviewData,
  CampusServiceEnvelope,
  CreditMetricItem,
  GradeItem,
  JwExamItem,
  JwNoticeDetail,
  JwNoticeItem,
  JwSchemeDetail,
  JwSchemeSection,
  JwSchemeSummary,
  JwSchemeTable,
  LibraryBookItem,
  LibraryLoanItem,
  LibrarySeatArea,
  LibrarySeatsData,
  ServiceGuideItem,
  YourTjCourseItem,
  YourTjWikiItem,
} from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  fetchCampusEnvelope,
  isRecord,
  lenientList,
  ok,
  parseCampusEnvelope,
  pickFirstNumber,
  pickFirstString,
  summarizeUnknownText,
} from "./guards";

const DEFAULT_KEYS = ["items", "list", "results", "data"] as const;

export function parseCampusServiceEnvelope<T>(
  raw: unknown,
  parseData: (data: unknown) => T | null,
): ParseResult<CampusServiceEnvelope<T>> {
  return parseCampusEnvelope(raw, (d) => ok(parseData(d) as T), "https://1.tongji.edu.cn");
}

function fetchEnvelope<T>(
  path: string,
  parseData: (data: unknown) => T | null,
  options: FetchOptions = {},
): Promise<ParseResult<CampusServiceEnvelope<T>>> {
  return fetchCampusEnvelope(path, (d) => ok(parseData(d) as T), {
    ...options,
    defaultPortalUrl: "https://1.tongji.edu.cn",
    loginNotice: "请先完成同济统一身份认证后查看个人校务数据。",
  });
}

function parseCalendarWeek(raw: unknown): CalendarWeekSummary {
  if (typeof raw === "string" && raw.trim().length > 0) {
    return { semester: null, week: null, label: raw.trim(), dateRange: null };
  }
  if (!isRecord(raw)) return { semester: null, week: null, label: "同济校历", dateRange: null };
  const inner = isRecord(raw["data"]) ? raw["data"] : raw;
  const semester = pickFirstString(inner, ["semester", "term", "term_name", "academic_term"]);
  const week = pickFirstNumber(inner, ["week", "term_week", "teaching_week", "week_no"]);
  const dateRange = pickFirstString(inner, ["date_range", "range", "dates"]);
  const label =
    pickFirstString(inner, ["label", "summary", "title"]) ??
    (semester !== null && week !== null
      ? `${semester} · 第 ${week} 教学周`
      : week !== null
        ? `当前第 ${week} 教学周`
        : semester ?? summarizeUnknownText(inner, "同济校历"));
  return { semester, week, label, dateRange };
}

function libraryHours(raw: unknown): string {
  const rows = Array.isArray(raw) ? raw : [raw];
  const hours = rows.flatMap((row) => isRecord(row)
    ? row["hours"] ?? row["open_hours"] ?? row["schedule"] ?? row["summary"] : row);
  const values = hours.map((time) => summarizeUnknownText(time, "")).filter(Boolean);
  return Array.from(new Set(values)).join(" · ") || "开放时间待核实";
}

export function parseCampusOverviewData(raw: unknown): CampusOverviewData | null {
  if (!isRecord(raw)) return null;
  return {
    calendarWeek: parseCalendarWeek(raw["calendar_week"]),
    libraryHoursSiping: libraryHours(raw["library_hours_siping"]),
    libraryHoursJiading: libraryHours(raw["library_hours_jiading"]),
    clinicGuide: summarizeUnknownText(raw["clinic_guide"], "校医院门诊及急诊指南"),
    shuttleHint: summarizeUnknownText(raw["shuttle_hint"], "四平 ↔ 嘉定班车与地铁短驳"),
  };
}

export function parseAcademicsData(raw: unknown): AcademicsData | null {
  if (!isRecord(raw)) return null;
  const gradesRaw = raw["grades"];
  const creditsRaw = raw["credits"];
  const creditSrc = isRecord(creditsRaw) ? creditsRaw : raw;
  const grades: readonly GradeItem[] = lenientList(gradesRaw, ["items", "grades", "courses", "list", "data"], (r) => {
    const courseName = pickFirstString(r, ["课程名称", "course_name", "courseName", "name", "title", "course"]);
    return courseName === null
      ? null
      : {
          courseName,
          courseCode: pickFirstString(r, ["课程代码", "课程编码", "课程序号", "course_code", "code", "id"]),
          semester: pickFirstString(r, ["学期", "学年学期", "semester", "term", "term_name"]),
          credit: pickFirstString(r, ["学分", "credit", "credits"]),
          score: pickFirstString(r, ["成绩", "总评成绩", "总成绩", "score", "grade", "final_score", "mark"]) ?? "—",
          gradePoint: pickFirstString(r, ["绩点", "成绩绩点", "grade_point", "gpa", "point"]),
        };
  });
  const creditMetrics: readonly CreditMetricItem[] = lenientList(
    creditsRaw,
    ["items", "categories", "groups", "list", "data"],
    (cat) => {
      const label = pickFirstString(cat, ["课程类别", "category", "name", "label", "module", "type"]);
      if (label === null) return null;
      const earned = pickFirstString(cat, ["已完成学分", "earned", "completed", "actual", "value"]);
      const required = pickFirstString(cat, ["培养方案要求学分", "required", "target", "total"]);
      return {
        label,
        value: required === null ? earned ?? "—" : `${earned ?? "—"} / ${required}`,
      };
    },
  );
  return {
    gpa:
      pickFirstString(creditSrc, ["平均绩点", "gpa", "average_gpa", "total_gpa"]) ??
      (isRecord(gradesRaw) ? pickFirstString(gradesRaw, ["平均绩点", "gpa", "average_gpa"]) : null),
    earnedCredits: pickFirstString(creditSrc, ["已完成学分", "earned_credits", "total_credits", "completed_credits", "credits_earned"]),
    creditMetrics,
    grades,
  };
}

function parseLibrarySeatsData(raw: unknown): LibrarySeatsData | null {
  if (!isRecord(raw)) return null;
  const areas: readonly LibrarySeatArea[] = lenientList(
    raw["seats"] ?? raw["areas"] ?? raw["availability"] ?? raw,
    ["areas", "items", "zones", "floors", "data"],
    (r) => {
      const name = pickFirstString(r, ["area", "name", "zone", "floor", "room", "library", "branch"]);
      if (name === null) return null;
      const available = pickFirstNumber(r, ["available", "free", "remaining", "free_seats"]);
      const total = pickFirstNumber(r, ["total", "capacity", "total_seats"]);
      const statusText =
        pickFirstString(r, ["status_text", "status", "summary"]) ??
        (available !== null && total !== null
          ? `余座 ${available} / ${total}`
          : available !== null
            ? `余座 ${available}`
            : "余座待确认");
      return { name, campus: pickFirstString(r, ["campus", "building", "branch"]), available, total, statusText };
    },
  );
  const loans: readonly LibraryLoanItem[] = lenientList(
    raw["loans"] ?? raw["active_loans"],
    ["items", "loans", "list", "data"],
    (r) => {
      const title = pickFirstString(r, ["title", "book_title", "name"]);
      return title === null
        ? null
        : {
            title,
            author: pickFirstString(r, ["author", "authors"]),
            dueDate: pickFirstString(r, ["due_date", "due", "return_date"]),
            location: pickFirstString(r, ["location", "library", "branch"]),
            status: pickFirstString(r, ["status", "state"]),
          };
    },
  );
  return { areas, loans };
}

function parseLibraryBooksData(raw: unknown): readonly LibraryBookItem[] {
  return lenientList(raw, ["items", "books", "results", "records", "data"], (r) => {
    const title = pickFirstString(r, ["title", "name", "book_title"]);
    if (title === null) return null;
    const avail = pickFirstNumber(r, ["available", "available_count", "loanable"]);
    const total = pickFirstNumber(r, ["total", "total_count", "holdings_count"]);
    return {
      title,
      author: pickFirstString(r, ["author", "authors", "creator"]),
      callNumber: pickFirstString(r, ["call_number", "call_no", "isbn"]),
      publisher: pickFirstString(r, ["publisher", "press", "year"]),
      availability:
        pickFirstString(r, ["availability", "status_text"]) ??
        (avail !== null && total !== null ? `可借 ${avail} / 馆藏 ${total}` : avail !== null ? `可借 ${avail} 册` : null),
      location: pickFirstString(r, ["location", "library", "campus"]),
      url: pickFirstString(r, ["url", "detail_url", "link"]),
    };
  });
}

function parseCampusNoticesData(raw: unknown): readonly CampusNoticeItem[] {
  return lenientList(raw, ["items", "notices", ...DEFAULT_KEYS], (r) => {
    const title = pickFirstString(r, ["title", "name", "subject"]);
    return title === null
      ? null
      : {
          title,
          department: pickFirstString(r, ["department", "publisher", "source", "unit"]),
          publishedAt: pickFirstString(r, ["published_at", "date", "time", "created_at"]),
          summary: pickFirstString(r, ["summary", "snippet", "excerpt", "content"]),
          url: pickFirstString(r, ["url", "link", "href"]),
        };
  });
}

function parseServiceGuidesData(raw: unknown): readonly ServiceGuideItem[] {
  return lenientList(raw, ["items", "services", "guides", ...DEFAULT_KEYS], (r) => {
    const title = pickFirstString(r, ["title", "name", "service_name"]);
    if (title === null) return null;
    const sections: { label: string; text: string }[] = [];
    const add = (label: string, text: unknown) => {
      if (typeof text === "string" && text.trim()) sections.push({ label, text: text.trim() });
    };
    add("办理方式", r["method"]);
    add("办理时限", r["processing_time"]);
    add("所需材料", r["materials"]);
    add("办理步骤", r["steps"]);
    if (isRecord(r["guide"])) {
      for (const [label, text] of Object.entries(r["guide"])) add(label, text);
    }
    if (Array.isArray(r["notes"])) {
      for (const note of r["notes"]) add("注意事项", note);
    }
    return {
      title, sections,
      audience: pickFirstString(r, ["audience"]),
      category: pickFirstString(r, ["category", "type", "tag"]),
      department: pickFirstString(r, ["department", "unit", "office"]),
      summary: pickFirstString(r, ["summary", "description", "guide", "snippet"]),
      url: pickFirstString(r, ["url", "link", "portal_url", "source"]),
    };
  });
}

export function parseYourTjCoursesData(raw: unknown): readonly YourTjCourseItem[] {
  return lenientList(raw, ["items", "courses", ...DEFAULT_KEYS], (r) => {
    const title = pickFirstString(r, ["title", "name", "course_name"]);
    return title === null
      ? null
      : {
          title,
          code: pickFirstString(r, ["code", "course_code", "id"]),
          teacher: pickFirstString(r, ["teacher", "teachers", "instructor"]),
          department: pickFirstString(r, ["department", "college", "faculty"]),
          rating: pickFirstString(r, ["rating", "score", "avg_rating", "stars"]),
          reviewCount: pickFirstNumber(r, ["review_count", "reviews_count", "comment_count", "count"]),
          summary: pickFirstString(r, ["summary", "snippet", "excerpt", "latest_review"]),
          url: pickFirstString(r, ["url", "link"]),
        };
  });
}

function parseYourTjWikiData(raw: unknown): readonly YourTjWikiItem[] {
  return lenientList(raw, ["items", "pages", "articles", ...DEFAULT_KEYS], (r) => {
    const title = pickFirstString(r, ["title", "name", "path"]);
    return title === null
      ? null
      : {
          title,
          category: pickFirstString(r, ["category", "section", "namespace"]),
          snippet: pickFirstString(r, ["snippet", "summary", "excerpt", "description"]),
          updatedAt: pickFirstString(r, ["updated_at", "modified_at", "date"]),
          url: pickFirstString(r, ["url", "link"]),
        };
  });
}

function parseJwNoticesData(raw: unknown): readonly JwNoticeItem[] {
  return lenientList(raw, ["items", "notices", "list", "data"], (r, idx) => {
    const title = pickFirstString(r, ["title", "标题", "name"]);
    return title === null
      ? null
      : {
          id: pickFirstString(r, ["id", "notice_id"]) ?? `jw-notice-${idx}`,
          title,
          publishedAt: pickFirstString(r, ["date", "published_at", "publishTime", "发布日期"]),
          url: pickFirstString(r, ["url", "link"]),
        };
  });
}

function parseJwNoticeDetailData(raw: unknown): JwNoticeDetail | null {
  if (!isRecord(raw)) return null;
  const inner = isRecord(raw["item"]) ? raw["item"] : raw;
  const title = pickFirstString(inner, ["title", "标题", "name"]);
  if (title === null) return null;
  const attachments = Array.isArray(inner["attachments"])
    ? inner["attachments"].filter((a): a is string => typeof a === "string" && a.trim().length > 0).map((a) => a.trim())
    : [];
  const links = lenientList(inner["links"], [], (entry) => {
    const url = pickFirstString(entry, ["url", "href"]);
    return url === null ? null : { title: pickFirstString(entry, ["title", "text"]) ?? url, url };
  });
  return {
    id: pickFirstString(inner, ["id", "notice_id"]) ?? pickFirstString(raw, ["id"]) ?? "",
    title,
    publishedAt: pickFirstString(inner, ["date", "published_at", "publishTime"]),
    url: pickFirstString(inner, ["url", "link"]),
    body: pickFirstString(inner, ["body", "content", "正文"]) ?? "",
    attachments,
    links,
  };
}

function parseJwSchemesData(raw: unknown): readonly JwSchemeSummary[] {
  return lenientList(raw, ["items", "schemes", "list", "data"], (r) => {
    const name = pickFirstString(r, ["名称", "name", "title"]);
    const id = pickFirstString(r, ["id", "scheme_id"]);
    return name === null || id === null
      ? null
      : { id, name, grade: pickFirstString(r, ["年级", "grade"]), url: pickFirstString(r, ["url", "link"]) };
  });
}

function parseJwSchemeDetailData(raw: unknown): JwSchemeDetail | null {
  if (!isRecord(raw)) return null;
  const inner = isRecord(raw["item"]) ? raw["item"] : raw;
  const name = pickFirstString(inner, ["名称", "name", "title"]);
  if (name === null) return null;
  const sections: readonly JwSchemeSection[] = lenientList(inner["章节"] ?? inner["sections"], [], (sec) => {
    const tables: readonly JwSchemeTable[] = lenientList(sec["表格"] ?? sec["tables"], [], (tbl) => {
      const colsRaw = tbl["列"] ?? tbl["columns"];
      const columns = Array.isArray(colsRaw)
        ? colsRaw.filter((c): c is string => typeof c === "string" && c.trim().length > 0).map((c) => c.trim())
        : [];
      const rows = lenientList(tbl["行"] ?? tbl["rows"], [], (r) => {
        const rec: Record<string, string | null> = {};
        for (const [k, v] of Object.entries(r)) rec[k] = v === null || v === undefined ? null : String(v);
        return rec;
      });
      return columns.length > 0 || rows.length > 0 ? { columns, rows } : null;
    });
    return {
      title: pickFirstString(sec, ["标题", "title", "name"]) ?? "章节",
      body: pickFirstString(sec, ["正文", "body", "content"]) ?? "",
      tables,
    };
  });
  return {
    id: pickFirstString(inner, ["id"]) ?? pickFirstString(raw, ["id"]) ?? "",
    name,
    grade: pickFirstString(inner, ["年级", "grade"]),
    url: pickFirstString(inner, ["url", "link"]),
    sections,
  };
}

function parseJwExamsData(raw: unknown): readonly JwExamItem[] {
  return lenientList(raw, ["items", "exams", "list", "data"], (r) => {
    const courseName = pickFirstString(r, ["课程名称", "course_name", "courseName", "course", "name", "title"]);
    return courseName === null
      ? null
      : {
          courseName,
          courseCode: pickFirstString(r, ["课程代码", "课程序号", "course_code", "code"]),
          examTime: pickFirstString(r, ["考试时间", "exam_time", "time", "date"]),
          location: pickFirstString(r, ["考试地点", "考场", "location", "room", "place"]),
          seat: pickFirstString(r, ["座位号", "seat"]),
          status: pickFirstString(r, ["考试性质", "状态", "status", "type"]),
        };
  });
}

export const fetchCampusOverview = (options: FetchOptions = {}) =>
  fetchEnvelope("/api/v1/campus-services/overview", parseCampusOverviewData, options);

export const fetchCampusAcademics = (options: FetchOptions = {}) =>
  fetchEnvelope("/api/v1/campus-services/academics", parseAcademicsData, options);

export function fetchLibrarySeats(
  options: FetchOptions & { readonly seatsOnly?: boolean | undefined; readonly cachedOnly?: boolean | undefined } = {},
): Promise<ParseResult<CampusServiceEnvelope<LibrarySeatsData>>> {
  const params = new URLSearchParams();
  if (options.seatsOnly === true) params.set("seats_only", "true");
  if (options.cachedOnly === true) params.set("cached_only", "true");
  const qs = params.toString();
  return fetchEnvelope(
    qs.length > 0 ? `/api/v1/campus-services/library/seats?${qs}` : "/api/v1/campus-services/library/seats",
    parseLibrarySeatsData,
    options,
  );
}

export const searchLibraryBooks = (keyword: string, options: FetchOptions = {}) =>
  fetchEnvelope(`/api/v1/campus-services/library/books?keyword=${encodeURIComponent(keyword)}`, parseLibraryBooksData, options);

async function fetchDepartmentPage(path: string, options: FetchOptions) {
  const result = await fetchEnvelope(path, (raw) => ({
    items: parseCampusNoticesData(raw),
    hasNext: isRecord(raw) && typeof raw["has_next"] === "boolean" ? raw["has_next"] : null,
  }), options);
  if (!result.ok) return result;
  const { data } = result.value;
  return ok({ ...result.value, data: data?.items ?? null, hasNext: data?.hasNext ?? null });
}

export function searchCampusNotices(keyword: string, options: FetchOptions = {}, page = 1, source = "all") {
  const query = new URLSearchParams({ keyword });
  if (page !== 1) query.set("page", String(page));
  if (source !== "all") query.set("source", source);
  return fetchDepartmentPage(`/api/v1/campus-services/notices?${query}`, options);
}

export function fetchLatestCampusNotices(source = "all", options: FetchOptions = {}, page = 1) {
  const query = new URLSearchParams({ source });
  if (page !== 1) query.set("page", String(page));
  return fetchDepartmentPage(`/api/v1/campus-services/notices/latest?${query}`, options);
}

export const fetchJwNotices = (search?: string, options: FetchOptions = {}) => {
  const qs = search !== undefined && search.trim().length > 0 ? `?search=${encodeURIComponent(search.trim())}` : "";
  return fetchEnvelope(`/api/v1/campus-services/jw/notices${qs}`, parseJwNoticesData, options);
};

export const fetchJwNoticeDetail = (noticeId: string, options: FetchOptions = {}) =>
  fetchEnvelope(`/api/v1/campus-services/jw/notices/${encodeURIComponent(noticeId)}`, parseJwNoticeDetailData, options);

export const fetchJwSchemes = (options: FetchOptions = {}) =>
  fetchEnvelope("/api/v1/campus-services/jw/schemes", parseJwSchemesData, options);

export const fetchJwSchemeDetail = (schemeId: string, chapter?: string, options: FetchOptions = {}) => {
  const qs = chapter !== undefined && chapter.trim().length > 0 ? `?chapter=${encodeURIComponent(chapter.trim())}` : "";
  return fetchEnvelope(`/api/v1/campus-services/jw/schemes/${encodeURIComponent(schemeId)}${qs}`, parseJwSchemeDetailData, options);
};

export const fetchJwExams = (options: FetchOptions = {}) =>
  fetchEnvelope("/api/v1/campus-services/jw/exams", parseJwExamsData, options);

export const searchServiceGuides = (keyword: string, options: FetchOptions = {}) =>
  fetchEnvelope(`/api/v1/campus-services/service-guides?keyword=${encodeURIComponent(keyword)}`, parseServiceGuidesData, options);

export const searchYourTjWiki = (keyword: string, options: FetchOptions = {}) =>
  fetchEnvelope(`/api/v1/campus-services/yourtj/wiki?keyword=${encodeURIComponent(keyword)}`, parseYourTjWikiData, options);
