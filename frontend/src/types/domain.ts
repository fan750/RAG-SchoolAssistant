const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type EntryId = string & { readonly __brand: "EntryId" };
export type ConversationId = string & { readonly __brand: "ConversationId" };
export type UserId = string & { readonly __brand: "UserId" };
export type TurnId = string & { readonly __brand: "TurnId" };
export type AnswerId = string & { readonly __brand: "AnswerId" };
export type VersionId = string & { readonly __brand: "VersionId" };
export type ChunkId = string & { readonly __brand: "ChunkId" };

export function isEntryId(value: string): value is EntryId {
  return UUID_RE.test(value);
}

export function isConversationId(value: string): value is ConversationId {
  return UUID_RE.test(value);
}

export function isUserId(value: string): value is UserId {
  return UUID_RE.test(value);
}

export function isTurnId(value: string): value is TurnId {
  return UUID_RE.test(value);
}

export function isAnswerId(value: string): value is AnswerId {
  return UUID_RE.test(value);
}

export function isVersionId(value: string): value is VersionId {
  return UUID_RE.test(value);
}

export function isChunkId(value: string): value is ChunkId {
  return UUID_RE.test(value);
}

export const ROLE_CODES = [
  "visitor",
  "user",
  "organizer",
  "kb_admin",
  "sys_admin",
] as const;
export type RoleCode = (typeof ROLE_CODES)[number];

export function isRoleCode(value: string): value is RoleCode {
  return ROLE_CODES.some((code) => code === value);
}

export const ROLE_LABELS: Readonly<Record<RoleCode, string>> = {
  visitor: "访客",
  user: "校内师生",
  organizer: "活动组织者",
  kb_admin: "知识库管理员",
  sys_admin: "系统管理员",
};

export const SCENE_CODES = [
  "lecture",
  "competition",
  "venue",
  "daily",
  "guide",
  "notice",
] as const;
export type SceneCode = (typeof SCENE_CODES)[number];

export function isSceneCode(value: string): value is SceneCode {
  return SCENE_CODES.some((code) => code === value);
}

export const SCENE_LABELS: Readonly<Record<SceneCode, string>> = {
  lecture: "学术讲座",
  competition: "学科竞赛",
  venue: "场馆通知",
  daily: "校园生活",
  guide: "办事指南",
  notice: "综合公告",
};

export const CAMPUS_SERVICE_STATUSES = [
  "ok",
  "partial",
  "unverified",
  "login_required",
  "unavailable",
] as const;
export type CampusServiceStatus = (typeof CAMPUS_SERVICE_STATUSES)[number];

export function isCampusServiceStatus(value: string): value is CampusServiceStatus {
  return CAMPUS_SERVICE_STATUSES.some((item) => item === value);
}

export const CITATION_SOURCE_STATUSES = [
  "published",
  "pending_change",
  "expired",
  "withdrawn",
] as const;
export type CitationSourceStatus = (typeof CITATION_SOURCE_STATUSES)[number];

export function isCitationSourceStatus(value: string): value is CitationSourceStatus {
  return CITATION_SOURCE_STATUSES.some((item) => item === value);
}

export const CORRECTION_REPORT_TYPES = [
  "time_error",
  "location_error",
  "expired",
  "missing_citation",
  "other",
] as const;
export type CorrectionReportType = (typeof CORRECTION_REPORT_TYPES)[number];

export const CORRECTION_REPORT_LABELS: Readonly<Record<CorrectionReportType, string>> = {
  time_error: "时间信息有误",
  location_error: "地点信息有误",
  expired: "公告已过期或变更",
  missing_citation: "引用原文不完整",
  other: "其他问题",
};

export interface HealthStatus {
  readonly status: "ok" | "degraded";
  readonly appVersion: string;
  readonly database: "ok" | "degraded";
}

export interface UserProfile {
  readonly userId: UserId;
  readonly displayName: string;
  readonly roles: readonly RoleCode[];
}

export interface TongjiSiteStatuses {
  readonly jw: string;
  readonly canvas: string;
  readonly space: string;
  readonly card: string;
}

export interface TongjiAuthStatus {
  readonly appAuthenticated: boolean;
  readonly user: UserProfile | null;
  readonly cliInstalled: boolean;
  readonly sites: TongjiSiteStatuses;
  readonly checkedAt: string;
}

export type PublicEntryView =
  | {
      readonly kind: "published";
      readonly entryId: EntryId;
      readonly title: string;
      readonly scene: SceneCode;
      readonly confirmedTime: string | null;
      readonly confirmedLocation: string | null;
      readonly sourceUrl: string;
      readonly publishedAt: string | null;
      readonly validUntil: string | null;
    }
  | {
      readonly kind: "pending_change";
      readonly entryId: EntryId;
      readonly title: string;
      readonly scene: SceneCode;
      readonly confirmedTime: string | null;
      readonly pendingFields: readonly string[];
      readonly pendingNotice: string;
      readonly sourceUrl: string;
      readonly publishedAt: string | null;
      readonly validUntil: string | null;
    };

export interface ConfirmedFact {
  readonly factKey: string;
  readonly statement: string;
}

export interface PendingNotice {
  readonly field: string;
  readonly notice: string;
  readonly sourceUrl: string;
}

export type TurnOutcome =
  | {
      readonly resultType: "complete";
      readonly confirmedFacts: readonly ConfirmedFact[];
    }
  | {
      readonly resultType: "partial_missing";
      readonly confirmedFacts: readonly ConfirmedFact[];
      readonly unconfirmedItems: readonly string[];
    }
  | {
      readonly resultType: "partial_pending_change";
      readonly confirmedFacts: readonly ConfirmedFact[];
      readonly pendingNotices: readonly PendingNotice[];
      readonly unconfirmedItems: readonly string[];
    }
  | {
      readonly resultType: "pending_only";
      readonly pendingNotices: readonly PendingNotice[];
    }
  | {
      readonly resultType: "refused";
      readonly helpEntryUrl: string;
    };

export function formatOutcomeLabel(outcome: TurnOutcome): string {
  switch (outcome.resultType) {
    case "complete":
      return "已完整查证";
    case "partial_missing":
      return "部分事项已查证，其余暂未确认";
    case "partial_pending_change":
      return "部分事项已查证，变更字段待核实";
    case "pending_only":
      return "公告有更新，相关字段待核实";
    case "refused":
      return "暂无有效依据，请通过求助入口咨询";
    default: {
      const _exhaustive: never = outcome;
      return _exhaustive;
    }
  }
}

export function formatCampusStatusLabel(status: CampusServiceStatus): string {
  switch (status) {
    case "ok":
      return "实时同步";
    case "partial":
      return "部分可用";
    case "unverified":
      return "待核实";
    case "login_required":
      return "需统一认证";
    case "unavailable":
      return "暂不可用";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

export interface CampusServiceEnvelope<T> {
  readonly status: CampusServiceStatus;
  readonly fetchedAt: string;
  readonly officialPortalUrl: string;
  readonly data: T | null;
  readonly notice: string | null;
}

export interface CalendarWeekSummary {
  readonly semester: string | null;
  readonly week: number | null;
  readonly label: string;
  readonly dateRange: string | null;
}

export interface CampusOverviewData {
  readonly calendarWeek: CalendarWeekSummary;
  readonly libraryHoursSiping: string;
  readonly libraryHoursJiading: string;
  readonly clinicGuide: string;
  readonly shuttleHint: string;
}

export interface CourseSlotItem {
  readonly title: string;
  readonly weekday: number | null;
  readonly section: string | null;
  readonly time: string | null;
  readonly location: string | null;
  readonly teacher: string | null;
  readonly weeks: string | null;
}

export interface AssignmentItem {
  readonly id: string;
  readonly title: string;
  readonly courseName: string | null;
  readonly dueAt: string | null;
  readonly status: string | null;
  readonly overdue: boolean;
  readonly url: string | null;
}

export interface TodayAgendaData {
  readonly coursesToday: readonly CourseSlotItem[];
  readonly assignmentsDueToday: readonly AssignmentItem[];
}

export interface TimetableData {
  readonly weekLabel: string | null;
  readonly courses: readonly CourseSlotItem[];
}

export interface CreditMetricItem {
  readonly label: string;
  readonly value: string;
}

export interface GradeItem {
  readonly courseName: string;
  readonly courseCode: string | null;
  readonly semester: string | null;
  readonly credit: string | null;
  readonly score: string;
  readonly gradePoint: string | null;
}

export interface AcademicsData {
  readonly gpa: string | null;
  readonly earnedCredits: string | null;
  readonly creditMetrics: readonly CreditMetricItem[];
  readonly grades: readonly GradeItem[];
}

export interface LibrarySeatArea {
  readonly name: string;
  readonly campus: string | null;
  readonly available: number | null;
  readonly total: number | null;
  readonly statusText: string;
}

export interface LibraryLoanItem {
  readonly title: string;
  readonly author: string | null;
  readonly dueDate: string | null;
  readonly location: string | null;
  readonly status: string | null;
}

export interface LibrarySeatsData {
  readonly areas: readonly LibrarySeatArea[];
  readonly loans: readonly LibraryLoanItem[];
}

export interface LibraryBookItem {
  readonly title: string;
  readonly author: string | null;
  readonly callNumber: string | null;
  readonly publisher: string | null;
  readonly availability: string | null;
  readonly location: string | null;
  readonly url: string | null;
}

export interface CampusCardData {
  readonly balance: string | null;
  readonly status: string | null;
  readonly updatedAt: string | null;
  readonly summaryText: string | null;
}

export interface CampusNoticeItem {
  readonly title: string;
  readonly department: string | null;
  readonly publishedAt: string | null;
  readonly summary: string | null;
  readonly url: string | null;
}

export interface JwNoticeItem {
  readonly id: string;
  readonly title: string;
  readonly publishedAt: string | null;
  readonly url: string | null;
}

export interface JwNoticeDetail {
  readonly id: string;
  readonly title: string;
  readonly publishedAt: string | null;
  readonly url: string | null;
  readonly body: string;
  readonly attachments: readonly string[];
  readonly links: readonly { readonly title: string; readonly url: string }[];
}

export interface JwSchemeSummary {
  readonly id: string;
  readonly name: string;
  readonly grade: string | null;
  readonly url: string | null;
}

export interface JwSchemeTable {
  readonly columns: readonly string[];
  readonly rows: readonly Readonly<Record<string, string | null>>[];
}

export interface JwSchemeSection {
  readonly title: string;
  readonly body: string;
  readonly tables: readonly JwSchemeTable[];
}

export interface JwSchemeDetail {
  readonly id: string;
  readonly name: string;
  readonly grade: string | null;
  readonly url: string | null;
  readonly sections: readonly JwSchemeSection[];
}

export interface JwExamItem {
  readonly courseName: string;
  readonly courseCode: string | null;
  readonly examTime: string | null;
  readonly location: string | null;
  readonly seat: string | null;
  readonly status: string | null;
}

export interface ServiceGuideItem {
  readonly title: string;
  readonly category: string | null;
  readonly department: string | null;
  readonly summary: string | null;
  readonly url: string | null;
}

export interface YourTjCourseItem {
  readonly title: string;
  readonly code: string | null;
  readonly teacher: string | null;
  readonly department: string | null;
  readonly rating: string | null;
  readonly reviewCount: number | null;
  readonly summary: string | null;
  readonly url: string | null;
}

export interface YourTjWikiItem {
  readonly title: string;
  readonly category: string | null;
  readonly snippet: string | null;
  readonly updatedAt: string | null;
  readonly url: string | null;
}

export interface ConversationSummary {
  readonly conversationId: ConversationId;
  readonly sceneFilter: SceneCode | null;
  readonly createdAt: string;
  readonly turnCount: number;
}

export interface CitationItem {
  readonly factKey: string;
  readonly chunkId: ChunkId;
  readonly sourceTitle: string;
  readonly publisherUnit: string | null;
  readonly publishedAt: string | null;
  readonly validUntil: string | null;
  readonly excerpt: string;
  readonly sourceUrl: string;
  readonly sourceLocator: string;
  readonly sourceStatus: CitationSourceStatus;
}

export type ToolSourceKind = "official_tongji" | "community_yourtj";

export interface ToolTraceItem {
  readonly toolName: string;
  readonly sourceKind: ToolSourceKind;
  readonly status: string;
  readonly summaryText: string;
  readonly officialUrl: string | null;
  readonly fetchedAt: string | null;
}

export interface TurnTimingMs {
  readonly appProcessingMs: number | null;
  readonly llmWaitMs: number | null;
  readonly endToEndMs: number | null;
}

export interface TurnAnswer {
  readonly turnId: TurnId;
  readonly answerId: AnswerId;
  readonly outcome: TurnOutcome;
  readonly summaryText: string | null;
  readonly citations: readonly CitationItem[];
  readonly toolTraces: readonly ToolTraceItem[];
  readonly expiredNotices: readonly string[];
  readonly piiSanitizedWarning: boolean;
  readonly repairCount: number;
  readonly timingMs: TurnTimingMs | null;
}

export interface ChunkPreview {
  readonly chunkIndex: number;
  readonly chunkText: string;
  readonly locator: string | null;
  readonly tableHeaders: readonly string[];
  readonly tableRows: readonly (readonly string[])[];
}

export interface VersionDiffSummary {
  readonly currentVersionId: VersionId | null;
  readonly changedFields: readonly string[];
  readonly addedChunksCount: number;
  readonly removedChunksCount: number;
}

export interface AdminVersionDetail {
  readonly versionId: VersionId;
  readonly entryId: EntryId;
  readonly versionNo: number;
  readonly title: string;
  readonly publisherUnit: string | null;
  readonly reviewStatus: "pending" | "approved" | "rejected";
  readonly indexStatus: "pending" | "indexed" | "failed";
  readonly sourceUrl: string;
  readonly sourcePublishedAt: string | null;
  readonly structuredFields: Readonly<Record<string, string>>;
  readonly lowConfidenceFields: readonly string[];
  readonly snapshotUris: readonly string[];
  readonly chunkPreviews: readonly ChunkPreview[];
  readonly diffSummary: VersionDiffSummary | null;
}
