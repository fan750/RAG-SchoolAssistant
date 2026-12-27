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

export interface CommunityTopic {
  readonly id: string;
  readonly title: string;
  readonly category: string;
  readonly replyCount: number;
  readonly viewCount: number | null;
  readonly likeCount: number | null;
  readonly url: string;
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
const parseTopic: Parser<CommunityTopic> = p.object("CommunityTopic", {
  id: p.reqStr("id"),
  title: p.reqStr("title"),
  category: p.reqStr("category"),
  replyCount: p.num("reply_count", count),
  viewCount: p.optNum("view_count", count),
  likeCount: p.optNum("like_count", count),
  url: p.guarded("url", (url): url is string => /^https:\/\/f\.yourtj\.de\/p\/post\/\d+$/.test(url)),
});

export function fetchTermMilestones(options: FetchOptions = {}) {
  return requestJson("/api/v1/public/term-milestones", parseMilestones, options);
}

export function fetchCommunityTopics(options: FetchOptions = {}, refresh = false) {
  return fetchCampusEnvelope("/api/v1/public/community-topics" + (refresh ? "?refresh=true" : ""), p.object("CommunitySample", {
    pagesFetched: p.num("pages_fetched", { min: 1, int: true }),
    topics: p.list("topics", parseTopic),
  }), options);
}
