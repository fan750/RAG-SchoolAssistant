import { type FetchOptions, type Parser, fetchCampusEnvelope, p, requestJson } from "./guards";

export interface TermMilestones {
  readonly status: "ok" | "partial" | "unverified" | "unavailable";
  readonly source: string;
  readonly fetchedAt: string;
  readonly semester: string | null;
  readonly startDate: string | null;
  readonly endDate: string | null;
  readonly teachingWeekStart: number | null;
  readonly teachingWeekEnd: number | null;
  readonly examWeekStart: number | null;
  readonly examWeekEnd: number | null;
  readonly examStartDate: string | null;
  readonly examEndDate: string | null;
  readonly nextTermStartDate: string | null;
}

const isCalendarDate = (value: string): value is string =>
  /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value)) &&
  new Date(value).toISOString().slice(0, 10) === value;

const week = { min: 1, int: true };
const parseMilestones: Parser<TermMilestones> = p.object("TermMilestones", {
  status: p.enumOf("status", ["ok", "partial", "unverified", "unavailable"]),
  source: p.reqStr("source"),
  fetchedAt: p.reqStr("fetched_at"),
  semester: p.optStr("semester"),
  startDate: p.optGuarded("start_date", isCalendarDate),
  endDate: p.optGuarded("end_date", isCalendarDate),
  teachingWeekStart: p.optNum("teaching_week_start", week),
  teachingWeekEnd: p.optNum("teaching_week_end", week),
  examWeekStart: p.optNum("exam_week_start", week),
  examWeekEnd: p.optNum("exam_week_end", week),
  examStartDate: p.optGuarded("exam_start_date", isCalendarDate),
  examEndDate: p.optGuarded("exam_end_date", isCalendarDate),
  nextTermStartDate: p.optGuarded("next_term_start_date", isCalendarDate),
});

const count = { min: 0, int: true };
export function fetchTermMilestones(options: FetchOptions = {}) {
  return requestJson("/api/v1/public/term-milestones", parseMilestones, options);
}

export interface TopicExample {
  readonly title: string;
  readonly category: string;
  readonly url: string;
}

export interface CommunityTheme {
  readonly name: string;
  readonly count: number;
  readonly previousCount: number | null;
  readonly examples: readonly TopicExample[];
}

export interface CommunityWindow {
  readonly days: number;
  readonly startDate: string;
  readonly endDate: string;
  readonly previousStartDate: string;
  readonly total: number;
  readonly previousTotal: number | null;
  readonly partial: boolean;
  readonly themes: readonly CommunityTheme[];
}

const parseExample: Parser<TopicExample> = p.object("TopicExample", {
  title: p.reqStr("title"),
  category: p.reqStr("category"),
  url: p.guarded("url", (url): url is string => /^https:\/\/f\.yourtj\.de\/p\/post\/\d+$/.test(url)),
});
const parseTheme: Parser<CommunityTheme> = p.object("CommunityTheme", {
  name: p.reqStr("name"),
  count: p.num("count", count),
  previousCount: p.optNum("previous_count", count),
  examples: p.list("examples", parseExample),
});
const parseWindow: Parser<CommunityWindow> = p.object("CommunityWindow", {
  days: p.num("days", { int: true, min: 1 }),
  startDate: p.guarded("start_date", isCalendarDate),
  endDate: p.guarded("end_date", isCalendarDate),
  previousStartDate: p.guarded("previous_start_date", isCalendarDate),
  total: p.num("total", count),
  previousTotal: p.optNum("previous_total", count),
  partial: p.bool("partial"),
  themes: p.list("themes", parseTheme),
});

export function fetchCommunityTrends(options: FetchOptions = {}, refresh = false) {
  return fetchCampusEnvelope("/api/v1/public/community-trends" + (refresh ? "?refresh=true" : ""),
    p.object("CommunityTrends", { windows: p.list("windows", parseWindow, 1), stale: p.bool("stale", false) }), options);
}

const workloadStatuses = ["ok", "partial", "syncing", "login_required", "unavailable"] as const;
type WorkloadStatus = typeof workloadStatuses[number];

export interface WorkloadEvent {
  readonly kind: "assignment" | "exam";
  readonly title: string;
  readonly course: string | null;
  readonly date: string;
}

export interface WorkloadWeek {
  readonly week: number;
  readonly startDate: string;
  readonly endDate: string;
  readonly sections: number | null;
  readonly assignments: number | null;
  readonly exams: number | null;
  readonly events: readonly WorkloadEvent[];
  readonly courses: readonly { readonly title: string; readonly sections: number }[];
}

export interface SemesterWorkload {
  readonly status: WorkloadStatus;
  readonly isDemoData: boolean;
  readonly undatedExamCourses: number;
  readonly semester: string | null;
  readonly fetchedAt: string;
  readonly sources: Readonly<Record<"jw" | "canvas" | "exams", WorkloadStatus>>;
  readonly weeks: readonly WorkloadWeek[];
}

const parseEvent: Parser<WorkloadEvent> = p.object("WorkloadEvent", {
  kind: p.enumOf("kind", ["assignment", "exam"]),
  title: p.reqStr("title"),
  course: p.optStr("course"),
  date: p.guarded("date", isCalendarDate),
});
const parseWeek: Parser<WorkloadWeek> = p.object("WorkloadWeek", {
  week: p.num("week", week),
  startDate: p.guarded("start_date", isCalendarDate),
  endDate: p.guarded("end_date", isCalendarDate),
  sections: p.optNum("sections", count),
  assignments: p.optNum("assignments", count),
  exams: p.optNum("exams", count),
  events: p.list("events", parseEvent),
  courses: p.list("courses", p.object("CourseLoad", {
    title: p.reqStr("title"),
    sections: p.num("sections", count),
  })),
});
const parseWorkload: Parser<SemesterWorkload> = p.object("SemesterWorkload", {
  status: p.enumOf("status", workloadStatuses),
  isDemoData: p.bool("is_demo_data"),
  undatedExamCourses: p.num("undated_exam_courses", { ...count, fallback: 0 }),
  semester: p.optStr("semester"),
  fetchedAt: p.reqStr("fetched_at"),
  sources: p.field("sources", p.object("WorkloadSources", {
    jw: p.enumOf("jw", workloadStatuses),
    canvas: p.enumOf("canvas", workloadStatuses),
    exams: p.enumOf("exams", workloadStatuses),
  })),
  weeks: p.list("weeks", parseWeek),
});

export function fetchSemesterWorkload(demo: boolean, refresh: boolean, options: FetchOptions = {}) {
  const query = new URLSearchParams({ demo: String(demo) });
  if (refresh) query.set("refresh", "true");
  return requestJson("/api/v1/hud/semester-workload?" + query, parseWorkload, options);
}
