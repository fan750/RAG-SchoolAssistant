import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readHttpErrorMessage,
  readOptionalString,
  readStringArray,
} from "./guards";

export const QUALITY_METRIC_PERIODS = ["daily", "weekly"] as const;
export type QualityMetricPeriod = (typeof QUALITY_METRIC_PERIODS)[number];

export const EVAL_RETRIEVAL_MODES = ["keyword", "vector", "hybrid"] as const;
export type EvalRetrievalMode = (typeof EVAL_RETRIEVAL_MODES)[number];

export const MODERATION_STATUSES = ["pending", "approved", "blocked", "resolved"] as const;
export type ModerationStatus = (typeof MODERATION_STATUSES)[number];

export const MODERATION_RESOLUTION_STATUSES = ["approved", "blocked", "resolved"] as const;
export type ModerationResolutionStatus = (typeof MODERATION_RESOLUTION_STATUSES)[number];

export const EVENT_TYPE_CODES = ["lecture", "competition", "club", "notice"] as const;
export type EventTypeCode = (typeof EVENT_TYPE_CODES)[number];

export const SUBSCRIPTION_STATUSES = ["active", "cancelled"] as const;
export type SubscriptionStatus = (typeof SUBSCRIPTION_STATUSES)[number];

export function isQualityMetricPeriod(value: string): value is QualityMetricPeriod {
  return QUALITY_METRIC_PERIODS.some((item) => item === value);
}

export function isEvalRetrievalMode(value: string): value is EvalRetrievalMode {
  return EVAL_RETRIEVAL_MODES.some((item) => item === value);
}

export function isModerationStatus(value: string): value is ModerationStatus {
  return MODERATION_STATUSES.some((item) => item === value);
}

export function isSubscriptionStatus(value: string): value is SubscriptionStatus {
  return SUBSCRIPTION_STATUSES.some((item) => item === value);
}

export interface SceneQualityMetric {
  readonly scene: string;
  readonly questionCount: number;
  readonly refusalRate: number;
  readonly citationCoverage: number;
  readonly helpfulRate: number;
}

export interface TopUnansweredItem {
  readonly question: string;
  readonly count: number | null;
  readonly scene: string | null;
  readonly resultType: string | null;
}

export interface QualityMetricsSummary {
  readonly periodType: QualityMetricPeriod;
  readonly totalQuestions: number;
  readonly refusalRate: number;
  readonly citationCoverage: number;
  readonly helpfulRate: number;
  readonly byScene: readonly SceneQualityMetric[];
  readonly topUnanswered: readonly TopUnansweredItem[];
  readonly refreshedAt: string | null;
}

export interface SeedEvalDatasetResult {
  readonly datasetVersion: string;
  readonly totalCases: number;
  readonly insertedCount: number;
  readonly updatedCount: number;
  readonly knowledgeEntriesSeeded: number;
  readonly knowledgeChunksSeeded: number;
}

export interface EvalRunSummary {
  readonly runId: string;
  readonly datasetVersion: string;
  readonly retrievalMode: EvalRetrievalMode;
  readonly totalCases: number;
  readonly passedCases: number;
  readonly hitRate: number;
  readonly citationAccuracy: number;
  readonly refusalAccuracy: number;
  readonly avgLatencyMs: number | null;
  readonly p95LatencyMs: number | null;
  readonly executedAt: string | null;
}

export interface EvalBenchmarkRunResponse {
  readonly datasetVersion: string;
  readonly runs: readonly EvalRunSummary[];
  readonly comparison: EvalComparisonReport | null;
}

export interface EvalComparisonDeltas {
  readonly hybridVsKeywordHitDelta: number | null;
  readonly hybridVsVectorHitDelta: number | null;
  readonly hybridVsKeywordCitationDelta: number | null;
  readonly hybridVsVectorCitationDelta: number | null;
  readonly hybridVsKeywordRefusalDelta: number | null;
  readonly hybridVsVectorRefusalDelta: number | null;
}

export interface EvalComparisonReport {
  readonly datasetVersion: string;
  readonly runs: Readonly<Partial<Record<EvalRetrievalMode, EvalRunSummary>>>;
  readonly orderedRuns: readonly EvalRunSummary[];
  readonly deltas: EvalComparisonDeltas;
}

export interface ModerationTicketItem {
  readonly ticketId: string;
  readonly turnId: string;
  readonly blockReason: string;
  readonly restrictedContent: string;
  readonly status: ModerationStatus;
  readonly handlerUserId: string | null;
  readonly handledAt: string | null;
  readonly resolution: string | null;
  readonly questionPreview: string | null;
}

export interface KnowledgeExpirySweepResult {
  readonly scannedCount: number;
  readonly expiredCount: number;
  readonly expiredEntryIds: readonly string[];
}

export interface EventItemSummary {
  readonly eventId: string;
  readonly knowledgeEntryId?: string | undefined;
  readonly organizerUserId?: string | undefined;
  readonly venueId?: string | null | undefined;
  readonly title: string;
  readonly eventType: string;
  readonly startsAt: string;
  readonly validUntil: string;
  readonly locationText: string;
  readonly bodyText?: string | null | undefined;
  readonly registrationUrl?: string | null | undefined;
  readonly sourceUrl?: string | null | undefined;
  readonly subscriberCount?: number | undefined;
  readonly subscribedByMe?: boolean | undefined;
}

export interface EventUpdatePayload {
  readonly title: string;
  readonly event_type: EventTypeCode;
  readonly starts_at: string;
  readonly valid_until: string;
  readonly location_text: string;
  readonly body_text: string;
  readonly venue_id?: string | null | undefined;
  readonly registration_url?: string | null | undefined;
  readonly source_url?: string | null | undefined;
}

export interface UpdatedCampusEventResult extends EventItemSummary {
  readonly notifiedSubscribers: number;
}

export interface SubscriptionNotificationItem {
  readonly notificationId: string;
  readonly triggerReason: string;
  readonly deliveryStatus: string;
  readonly sentAt: string | null;
}

export interface MyEventSubscriptionItem {
  readonly subscriptionId: string;
  readonly eventId: string;
  readonly title: string;
  readonly startsAt: string;
  readonly locationText: string;
  readonly status: SubscriptionStatus;
  readonly notifications: readonly SubscriptionNotificationItem[];
}

export interface EventSubscriptionMutationResult {
  readonly subscriptionId: string;
  readonly eventId: string;
  readonly status: SubscriptionStatus;
  readonly createdAt: string | null;
}

export interface VenueItem {
  readonly venueId: string;
  readonly name: string;
  readonly campus: string;
  readonly address: string;
  readonly latitude: number | null;
  readonly longitude: number | null;
}

interface VenueNavigationBase {
  readonly venueId: string;
  readonly name: string;
  readonly campus: string;
  readonly address: string;
  readonly latitude: number | null;
  readonly longitude: number | null;
  readonly fallbackDirections: string;
}

export type VenueNavigation =
  | (VenueNavigationBase & {
      readonly mapStatus: "ok";
      readonly mapUrl: string;
    })
  | (VenueNavigationBase & {
      readonly mapStatus: "degraded";
      readonly mapUrl: null;
    });

function normalizeRetrievalMode(raw: unknown): EvalRetrievalMode | null {
  if (typeof raw !== "string") {
    return null;
  }
  const lowered = raw.trim().toLowerCase();
  if (lowered === "keyword_only") {
    return "keyword";
  }
  if (lowered === "vector_only") {
    return "vector";
  }
  if (isEvalRetrievalMode(lowered)) {
    return lowered;
  }
  return null;
}

function normalizeModerationStatus(raw: unknown): ModerationStatus | null {
  if (typeof raw !== "string") {
    return null;
  }
  const lowered = raw.trim().toLowerCase();
  if (lowered === "approved_release") {
    return "approved";
  }
  if (lowered === "confirmed_block") {
    return "blocked";
  }
  if (isModerationStatus(lowered)) {
    return lowered;
  }
  return null;
}

function parseSceneQualityMetric(raw: unknown): ParseResult<SceneQualityMetric> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "SceneQualityMetric must be an object" };
  }
  const scene = pickFirstString(raw, ["scene", "period_date"]);
  if (scene === null) {
    return { ok: false, reason: "SceneQualityMetric requires scene" };
  }
  const questionCount = pickFirstNumber(raw, ["question_count", "total_questions"]);
  const refusalRate = pickFirstNumber(raw, ["refusal_rate"]);
  const citationCoverage = pickFirstNumber(raw, ["citation_coverage"]);
  const helpfulRate = pickFirstNumber(raw, ["helpful_rate"]);
  if (
    questionCount === null ||
    refusalRate === null ||
    citationCoverage === null ||
    helpfulRate === null
  ) {
    return { ok: false, reason: "SceneQualityMetric contains invalid numeric fields" };
  }
  return {
    ok: true,
    value: {
      scene,
      questionCount,
      refusalRate,
      citationCoverage,
      helpfulRate,
    },
  };
}

function parseTopUnansweredList(raw: unknown): ParseResult<readonly TopUnansweredItem[]> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "top_unanswered must be an array" };
  }
  const items: TopUnansweredItem[] = [];
  for (const entry of raw) {
    if (typeof entry === "string") {
      const trimmed = entry.trim();
      if (trimmed.length > 0) {
        items.push({ question: trimmed, count: null, scene: null, resultType: null });
      }
      continue;
    }
    if (isRecord(entry)) {
      const question = pickFirstString(entry, ["question", "query", "text", "title"]);
      if (question === null) {
        return { ok: false, reason: "top_unanswered entry missing question text" };
      }
      const count = pickFirstNumber(entry, ["count", "occurrences", "frequency"]);
      const scene = pickFirstString(entry, ["scene"]);
      const resultType = pickFirstString(entry, ["result_type"]);
      items.push({ question, count, scene, resultType });
      continue;
    }
    return { ok: false, reason: "Invalid element in top_unanswered" };
  }
  return { ok: true, value: items };
}

export function parseQualityMetrics(raw: unknown): ParseResult<QualityMetricsSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "QualityMetrics payload must be an object" };
  }
  const periodRaw = pickFirstString(raw, ["period_type", "period"]);
  if (periodRaw === null || !isQualityMetricPeriod(periodRaw)) {
    return { ok: false, reason: "Invalid period_type in QualityMetrics" };
  }

  const totalQuestions = pickFirstNumber(raw, ["total_questions", "question_count"]);
  const refusalRate = pickFirstNumber(raw, ["refusal_rate"]);
  const citationCoverage = pickFirstNumber(raw, ["citation_coverage"]);
  const helpfulRate = pickFirstNumber(raw, ["helpful_rate"]);

  if (
    totalQuestions === null ||
    refusalRate === null ||
    citationCoverage === null ||
    helpfulRate === null
  ) {
    return { ok: false, reason: "QualityMetrics missing required numeric KPI fields" };
  }

  const bySceneRaw = raw["by_scene"] ?? raw["items"] ?? [];
  if (!Array.isArray(bySceneRaw)) {
    return { ok: false, reason: "by_scene must be an array" };
  }
  const byScene: SceneQualityMetric[] = [];
  for (const row of bySceneRaw) {
    const parsed = parseSceneQualityMetric(row);
    if (!parsed.ok) {
      return parsed;
    }
    byScene.push(parsed.value);
  }

  const topUnansweredRes = parseTopUnansweredList(raw["top_unanswered"]);
  if (!topUnansweredRes.ok) {
    return topUnansweredRes;
  }

  const refreshedAt = readOptionalString(raw, "refreshed_at");
  if (!refreshedAt.ok) {
    return refreshedAt;
  }

  return {
    ok: true,
    value: {
      periodType: periodRaw,
      totalQuestions,
      refusalRate,
      citationCoverage,
      helpfulRate,
      byScene,
      topUnanswered: topUnansweredRes.value,
      refreshedAt: refreshedAt.value,
    },
  };
}

export function parseSeedEvalDatasetResult(raw: unknown): ParseResult<SeedEvalDatasetResult> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "SeedEvalDataset payload must be an object" };
  }
  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? "tongji-eval-v1";
  const totalCases = pickFirstNumber(raw, [
    "total_cases",
    "case_count",
    "seeded_cases",
    "seeded_count",
    "count",
    "total",
  ]);
  if (totalCases === null) {
    return { ok: false, reason: "SeedEvalDataset missing numeric total_cases" };
  }
  const insertedCount =
    pickFirstNumber(raw, ["cases_created", "inserted_count", "created_count", "inserted"]) ?? 0;
  const updatedCount =
    pickFirstNumber(raw, [
      "cases_updated",
      "updated_count",
      "existing_count",
      "updated",
      "skipped_count",
    ]) ?? 0;
  const knowledgeEntriesSeeded =
    pickFirstNumber(raw, [
      "kb_entries_created",
      "knowledge_entries_seeded",
      "entries_seeded",
      "reference_entries",
    ]) ?? 0;
  const knowledgeChunksSeeded =
    pickFirstNumber(raw, ["kb_chunks_created", "knowledge_chunks_seeded"]) ?? 0;

  return {
    ok: true,
    value: {
      datasetVersion,
      totalCases,
      insertedCount,
      updatedCount,
      knowledgeEntriesSeeded,
      knowledgeChunksSeeded,
    },
  };
}

export function parseEvalRunSummary(
  raw: unknown,
  fallbackMode?: EvalRetrievalMode,
  fallbackDatasetVersion?: string,
): ParseResult<EvalRunSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "EvalRunSummary must be an object" };
  }
  const retrievalMode =
    normalizeRetrievalMode(raw["retrieval_mode"] ?? raw["mode"]) ?? fallbackMode ?? null;
  if (retrievalMode === null) {
    return { ok: false, reason: "EvalRunSummary has invalid retrieval_mode" };
  }

  const hitRate = pickFirstNumber(raw, ["hit_rate"]);
  const citationAccuracy = pickFirstNumber(raw, ["citation_accuracy"]);
  const refusalAccuracy = pickFirstNumber(raw, ["refusal_accuracy"]);
  if (hitRate === null || citationAccuracy === null || refusalAccuracy === null) {
    return { ok: false, reason: "EvalRunSummary missing required accuracy metrics" };
  }

  const datasetVersion =
    pickFirstString(raw, ["dataset_version"]) ?? fallbackDatasetVersion ?? "tongji-eval-v1";
  const runId =
    pickFirstString(raw, ["run_id", "eval_run_id", "id"]) ?? `${datasetVersion}:${retrievalMode}`;
  const totalCases = pickFirstNumber(raw, ["total_cases", "case_count"]) ?? 0;
  const passedCases = pickFirstNumber(raw, ["passed_cases", "passed_count"]) ?? 0;
  const avgLatencyMs = pickFirstNumber(raw, ["avg_latency_ms"]);
  const p95LatencyMs = pickFirstNumber(raw, ["p95_latency_ms"]);
  const executedAt = pickFirstString(raw, ["executed_at", "created_at"]);

  return {
    ok: true,
    value: {
      runId,
      datasetVersion,
      retrievalMode,
      totalCases,
      passedCases,
      hitRate,
      citationAccuracy,
      refusalAccuracy,
      avgLatencyMs,
      p95LatencyMs,
      executedAt,
    },
  };
}

export function parseEvalBenchmarkRunResponse(
  raw: unknown,
  fallbackDatasetVersion = "tongji-eval-v1",
): ParseResult<EvalBenchmarkRunResponse> {
  if (Array.isArray(raw)) {
    const runs: EvalRunSummary[] = [];
    for (const item of raw) {
      const parsed = parseEvalRunSummary(item, undefined, fallbackDatasetVersion);
      if (!parsed.ok) {
        return parsed;
      }
      runs.push(parsed.value);
    }
    return {
      ok: true,
      value: {
        datasetVersion: runs[0]?.datasetVersion ?? fallbackDatasetVersion,
        runs,
        comparison: null,
      },
    };
  }

  if (!isRecord(raw)) {
    return { ok: false, reason: "EvalBenchmarkRun response must be an object or array" };
  }

  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? fallbackDatasetVersion;
  const runsRaw = raw["runs"];
  if (Array.isArray(runsRaw)) {
    const runs: EvalRunSummary[] = [];
    for (const item of runsRaw) {
      const parsed = parseEvalRunSummary(item, undefined, datasetVersion);
      if (!parsed.ok) {
        return parsed;
      }
      runs.push(parsed.value);
    }
    let parsedComparison: EvalComparisonReport | null = null;
    if (raw["comparison"] !== undefined && raw["comparison"] !== null) {
      const compRes = parseEvalComparison(raw["comparison"]);
      if (compRes.ok) {
        parsedComparison = compRes.value;
      }
    }
    return {
      ok: true,
      value: { datasetVersion, runs, comparison: parsedComparison },
    };
  }

  // Single-run response shape
  const single = parseEvalRunSummary(raw, undefined, datasetVersion);
  if (!single.ok) {
    return single;
  }
  return {
    ok: true,
    value: {
      datasetVersion: single.value.datasetVersion,
      runs: [single.value],
      comparison: null,
    },
  };
}

function buildComparisonDeltas(
  runsMap: Readonly<Partial<Record<EvalRetrievalMode, EvalRunSummary>>>,
  deltaSource: Record<string, unknown>,
): EvalComparisonDeltas {
  const hybrid = runsMap.hybrid;
  const keyword = runsMap.keyword;
  const vector = runsMap.vector;

  const hybridVsKeywordHitDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_keyword_hit_delta"]) ??
    (hybrid !== undefined && keyword !== undefined ? hybrid.hitRate - keyword.hitRate : null);
  const hybridVsVectorHitDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_vector_hit_delta"]) ??
    (hybrid !== undefined && vector !== undefined ? hybrid.hitRate - vector.hitRate : null);
  const hybridVsKeywordCitationDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_keyword_citation_delta"]) ??
    (hybrid !== undefined && keyword !== undefined
      ? hybrid.citationAccuracy - keyword.citationAccuracy
      : null);
  const hybridVsVectorCitationDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_vector_citation_delta"]) ??
    (hybrid !== undefined && vector !== undefined
      ? hybrid.citationAccuracy - vector.citationAccuracy
      : null);
  const hybridVsKeywordRefusalDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_keyword_refusal_delta"]) ??
    (hybrid !== undefined && keyword !== undefined
      ? hybrid.refusalAccuracy - keyword.refusalAccuracy
      : null);
  const hybridVsVectorRefusalDelta =
    pickFirstNumber(deltaSource, ["hybrid_vs_vector_refusal_delta"]) ??
    (hybrid !== undefined && vector !== undefined
      ? hybrid.refusalAccuracy - vector.refusalAccuracy
      : null);

  return {
    hybridVsKeywordHitDelta,
    hybridVsVectorHitDelta,
    hybridVsKeywordCitationDelta,
    hybridVsVectorCitationDelta,
    hybridVsKeywordRefusalDelta,
    hybridVsVectorRefusalDelta,
  };
}

export function buildEvalComparisonFromRuns(
  datasetVersion: string,
  runsList: readonly EvalRunSummary[],
): EvalComparisonReport {
  const runsMap: Partial<Record<EvalRetrievalMode, EvalRunSummary>> = {};
  for (const run of runsList) {
    runsMap[run.retrievalMode] = run;
  }
  const orderedRuns: EvalRunSummary[] = [];
  for (const mode of EVAL_RETRIEVAL_MODES) {
    const found = runsMap[mode];
    if (found !== undefined) {
      orderedRuns.push(found);
    }
  }
  return {
    datasetVersion,
    runs: runsMap,
    orderedRuns,
    deltas: buildComparisonDeltas(runsMap, {}),
  };
}

export function parseEvalComparison(raw: unknown): ParseResult<EvalComparisonReport> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "EvalComparison payload must be an object" };
  }
  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? "tongji-eval-v1";
  const runsMap: Partial<Record<EvalRetrievalMode, EvalRunSummary>> = {};

  const container = raw["runs"] ?? raw["modes"] ?? raw["by_mode"] ?? raw["latest_runs"];
  if (Array.isArray(container)) {
    for (const item of container) {
      const parsed = parseEvalRunSummary(item, undefined, datasetVersion);
      if (!parsed.ok) {
        return parsed;
      }
      runsMap[parsed.value.retrievalMode] = parsed.value;
    }
  } else if (isRecord(container)) {
    for (const [modeKey, value] of Object.entries(container)) {
      if (value === null || value === undefined) {
        continue;
      }
      const mode = normalizeRetrievalMode(modeKey);
      if (mode === null) {
        continue;
      }
      const parsed = parseEvalRunSummary(value, mode, datasetVersion);
      if (!parsed.ok) {
        return parsed;
      }
      runsMap[mode] = parsed.value;
    }
  } else {
    let sawModeKey = false;
    for (const mode of EVAL_RETRIEVAL_MODES) {
      const candidate = raw[mode];
      if (candidate !== undefined && candidate !== null) {
        sawModeKey = true;
        const parsed = parseEvalRunSummary(candidate, mode, datasetVersion);
        if (!parsed.ok) {
          return parsed;
        }
        runsMap[mode] = parsed.value;
      }
    }
    if (!sawModeKey && container !== undefined && container !== null) {
      return { ok: false, reason: "Invalid runs structure in EvalComparison" };
    }
  }

  const orderedRuns: EvalRunSummary[] = [];
  for (const mode of EVAL_RETRIEVAL_MODES) {
    const found = runsMap[mode];
    if (found !== undefined) {
      orderedRuns.push(found);
    }
  }

  const deltaContainer = isRecord(raw["deltas"]) ? { ...raw, ...raw["deltas"] } : raw;

  return {
    ok: true,
    value: {
      datasetVersion,
      runs: runsMap,
      orderedRuns,
      deltas: buildComparisonDeltas(runsMap, deltaContainer),
    },
  };
}

export function parseModerationTicket(raw: unknown): ParseResult<ModerationTicketItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "ModerationTicket must be an object" };
  }
  const ticketId = pickFirstString(raw, ["ticket_id", "moderation_id", "id"]);
  const turnId = pickFirstString(raw, ["turn_id"]);
  const blockReason = pickFirstString(raw, ["block_reason"]);
  const restrictedRaw = raw["restricted_content"];
  if (
    ticketId === null ||
    turnId === null ||
    blockReason === null ||
    typeof restrictedRaw !== "string"
  ) {
    return { ok: false, reason: "ModerationTicket missing required fields" };
  }
  const restrictedContent = restrictedRaw;

  const status = normalizeModerationStatus(raw["status"]);
  if (status === null) {
    return { ok: false, reason: "ModerationTicket has invalid status" };
  }

  const handlerUserId = readOptionalString(raw, "handler_user_id");
  if (!handlerUserId.ok) {
    return handlerUserId;
  }
  const handledAt = readOptionalString(raw, "handled_at");
  if (!handledAt.ok) {
    return handledAt;
  }
  const resolution = readOptionalString(raw, "resolution");
  if (!resolution.ok) {
    return resolution;
  }
  const questionPreview = readOptionalString(raw, "question_preview");
  if (!questionPreview.ok) {
    return questionPreview;
  }

  return {
    ok: true,
    value: {
      ticketId,
      turnId,
      blockReason,
      restrictedContent,
      status,
      handlerUserId: handlerUserId.value,
      handledAt: handledAt.value,
      resolution: resolution.value,
      questionPreview: questionPreview.value,
    },
  };
}

export function parseKnowledgeExpirySweep(
  raw: unknown,
): ParseResult<KnowledgeExpirySweepResult> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "KnowledgeExpirySweep payload must be an object" };
  }
  const scannedCount = pickFirstNumber(raw, ["scanned_count"]);
  const expiredCount = pickFirstNumber(raw, ["expired_count"]);
  if (scannedCount === null || expiredCount === null) {
    return { ok: false, reason: "KnowledgeExpirySweep missing numeric counts" };
  }
  const expiredEntryIds = readStringArray(raw, "expired_entry_ids");
  if (!expiredEntryIds.ok) {
    return expiredEntryIds;
  }
  return {
    ok: true,
    value: {
      scannedCount,
      expiredCount,
      expiredEntryIds: expiredEntryIds.value,
    },
  };
}

export function parseEventItemSummary(raw: unknown): ParseResult<EventItemSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "EventItemSummary must be an object" };
  }
  const eventId = pickFirstString(raw, ["event_id", "id"]);
  const title = pickFirstString(raw, ["title"]);
  const startsAt = pickFirstString(raw, ["starts_at"]);
  const validUntil = pickFirstString(raw, ["valid_until"]);
  const locationText = pickFirstString(raw, ["location_text"]);
  if (
    eventId === null ||
    title === null ||
    startsAt === null ||
    validUntil === null ||
    locationText === null
  ) {
    return { ok: false, reason: "EventItemSummary missing required fields" };
  }
  const eventType = pickFirstString(raw, ["event_type"]) ?? "lecture";
  const knowledgeEntryId = pickFirstString(raw, ["knowledge_entry_id"]) ?? undefined;
  const organizerUserId = pickFirstString(raw, ["organizer_user_id"]) ?? undefined;
  const venueId = pickFirstString(raw, ["venue_id"]);
  const bodyText = pickFirstString(raw, ["body_text", "body_markdown"]);
  const registrationUrl = pickFirstString(raw, ["registration_url"]);
  const sourceUrl = pickFirstString(raw, ["source_url"]);
  const subscriberCount = pickFirstNumber(raw, ["subscriber_count"]) ?? undefined;
  const subscribedByMeRaw = raw["subscribed_by_me"];
  const subscribedByMe = typeof subscribedByMeRaw === "boolean" ? subscribedByMeRaw : undefined;

  return {
    ok: true,
    value: {
      eventId,
      knowledgeEntryId,
      organizerUserId,
      venueId,
      title,
      eventType,
      startsAt,
      validUntil,
      locationText,
      bodyText,
      registrationUrl,
      sourceUrl,
      subscriberCount,
      subscribedByMe,
    },
  };
}

export function parseUpdatedCampusEvent(raw: unknown): ParseResult<UpdatedCampusEventResult> {
  const base = parseEventItemSummary(raw);
  if (!base.ok) {
    return base;
  }
  const notifiedSubscribers = isRecord(raw)
    ? (pickFirstNumber(raw, ["notified_subscribers"]) ?? 0)
    : 0;
  return {
    ok: true,
    value: {
      ...base.value,
      notifiedSubscribers,
    },
  };
}

function parseSubscriptionNotification(
  raw: unknown,
): ParseResult<SubscriptionNotificationItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "SubscriptionNotification must be an object" };
  }
  const notificationId = pickFirstString(raw, ["notification_id", "id"]);
  const triggerReason = pickFirstString(raw, ["trigger_reason"]);
  const deliveryStatus = pickFirstString(raw, ["delivery_status"]);
  if (notificationId === null || triggerReason === null || deliveryStatus === null) {
    return { ok: false, reason: "SubscriptionNotification missing required fields" };
  }
  const sentAt = readOptionalString(raw, "sent_at");
  if (!sentAt.ok) {
    return sentAt;
  }
  return {
    ok: true,
    value: {
      notificationId,
      triggerReason,
      deliveryStatus,
      sentAt: sentAt.value,
    },
  };
}

export function parseMyEventSubscription(raw: unknown): ParseResult<MyEventSubscriptionItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "MyEventSubscription must be an object" };
  }
  const subscriptionId = pickFirstString(raw, ["subscription_id", "id"]);
  const eventId = pickFirstString(raw, ["event_id"]);
  const title = pickFirstString(raw, ["title"]);
  const startsAt = pickFirstString(raw, ["starts_at"]);
  const locationText = pickFirstString(raw, ["location_text"]);
  const statusRaw = pickFirstString(raw, ["status"]);
  if (
    subscriptionId === null ||
    eventId === null ||
    title === null ||
    startsAt === null ||
    locationText === null
  ) {
    return { ok: false, reason: "MyEventSubscription missing required fields" };
  }
  if (statusRaw === null || !isSubscriptionStatus(statusRaw)) {
    return { ok: false, reason: "MyEventSubscription has invalid status" };
  }

  const notificationsRaw = raw["notifications"] ?? [];
  if (!Array.isArray(notificationsRaw)) {
    return { ok: false, reason: "notifications must be an array" };
  }
  const notifications: SubscriptionNotificationItem[] = [];
  for (const item of notificationsRaw) {
    const parsed = parseSubscriptionNotification(item);
    if (!parsed.ok) {
      return parsed;
    }
    notifications.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      subscriptionId,
      eventId,
      title,
      startsAt,
      locationText,
      status: statusRaw,
      notifications,
    },
  };
}

export function parseEventSubscriptionMutation(
  raw: unknown,
): ParseResult<EventSubscriptionMutationResult> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "EventSubscriptionMutation must be an object" };
  }
  const subscriptionId = pickFirstString(raw, ["subscription_id", "id"]);
  const eventId = pickFirstString(raw, ["event_id"]);
  const statusRaw = pickFirstString(raw, ["status"]);
  if (subscriptionId === null || eventId === null) {
    return { ok: false, reason: "EventSubscriptionMutation missing subscription_id or event_id" };
  }
  if (statusRaw === null || !isSubscriptionStatus(statusRaw)) {
    return { ok: false, reason: "EventSubscriptionMutation has invalid status" };
  }
  const createdAt = readOptionalString(raw, "created_at");
  if (!createdAt.ok) {
    return createdAt;
  }
  return {
    ok: true,
    value: {
      subscriptionId,
      eventId,
      status: statusRaw,
      createdAt: createdAt.value,
    },
  };
}

export function parseVenueItem(raw: unknown): ParseResult<VenueItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "Venue payload must be an object" };
  }
  const venueId = pickFirstString(raw, ["venue_id", "id"]);
  const name = pickFirstString(raw, ["name"]);
  const campus = pickFirstString(raw, ["campus"]);
  const address = pickFirstString(raw, ["address"]);
  if (venueId === null || name === null || campus === null || address === null) {
    return { ok: false, reason: "Venue missing required fields" };
  }
  const latitude = pickFirstNumber(raw, ["latitude"]);
  const longitude = pickFirstNumber(raw, ["longitude"]);
  return {
    ok: true,
    value: {
      venueId,
      name,
      campus,
      address,
      latitude,
      longitude,
    },
  };
}

export function parseVenueNavigation(raw: unknown): ParseResult<VenueNavigation> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "VenueNavigation payload must be an object" };
  }
  const venueId = pickFirstString(raw, ["venue_id", "id"]);
  const name = pickFirstString(raw, ["name"]);
  const campus = pickFirstString(raw, ["campus"]);
  const address = pickFirstString(raw, ["address"]);
  if (venueId === null || name === null || campus === null || address === null) {
    return { ok: false, reason: "VenueNavigation missing required venue fields" };
  }

  const latitude = pickFirstNumber(raw, ["latitude"]);
  const longitude = pickFirstNumber(raw, ["longitude"]);
  const mapUrl = pickFirstString(raw, ["map_url"]);
  const fallbackDirections =
    pickFirstString(raw, ["fallback_directions"]) ?? `${campus} · ${address}`;

  const mapStatusRaw = raw["map_status"];
  if (mapStatusRaw === "ok") {
    if (mapUrl === null) {
      return {
        ok: false,
        reason: 'VenueNavigation with map_status="ok" requires a non-empty map_url',
      };
    }
    return {
      ok: true,
      value: {
        venueId,
        name,
        campus,
        address,
        latitude,
        longitude,
        fallbackDirections,
        mapStatus: "ok",
        mapUrl,
      },
    };
  }

  if (mapStatusRaw === "degraded") {
    return {
      ok: true,
      value: {
        venueId,
        name,
        campus,
        address,
        latitude,
        longitude,
        fallbackDirections,
        mapStatus: "degraded",
        mapUrl: null,
      },
    };
  }

  // Fallback compatibility with boolean `degraded` field from OpenAPI v0.1
  const degradedFlag = raw["degraded"];
  if (typeof degradedFlag === "boolean") {
    if (!degradedFlag && mapUrl !== null) {
      return {
        ok: true,
        value: {
          venueId,
          name,
          campus,
          address,
          latitude,
          longitude,
          fallbackDirections,
          mapStatus: "ok",
          mapUrl,
        },
      };
    }
    return {
      ok: true,
      value: {
        venueId,
        name,
        campus,
        address,
        latitude,
        longitude,
        fallbackDirections,
        mapStatus: "degraded",
        mapUrl: null,
      },
    };
  }

  return { ok: false, reason: "VenueNavigation has invalid map_status" };
}

// ---------------------------------------------------------------------------
// Ops & Eval API functions
// ---------------------------------------------------------------------------

export async function fetchQualityMetrics(
  period: QualityMetricPeriod,
  options: FetchOptions = {},
): Promise<ParseResult<QualityMetricsSummary>> {
  const fetcher = options.fetcher ?? fetch;
  const encoded = encodeURIComponent(period);
  const response = await fetcher(
    `/api/v1/admin/metrics/quality?period=${encoded}&period_type=${encoded}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseQualityMetrics(raw);
}

export async function seedEvalDataset(
  options: FetchOptions & { readonly datasetVersion?: string | undefined } = {},
): Promise<ParseResult<SeedEvalDatasetResult>> {
  const fetcher = options.fetcher ?? fetch;
  const init =
    options.datasetVersion !== undefined
      ? buildRequestInit({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dataset_version: options.datasetVersion }),
          signal: options.signal,
        })
      : buildRequestInit({
          method: "POST",
          signal: options.signal,
        });
  const response = await fetcher("/api/v1/admin/eval/datasets/seed", init);
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseSeedEvalDatasetResult(raw);
}

export async function runEvalBenchmark(
  modes: readonly EvalRetrievalMode[],
  options: FetchOptions & { readonly datasetVersion?: string | undefined } = {},
): Promise<ParseResult<EvalBenchmarkRunResponse>> {
  const fetcher = options.fetcher ?? fetch;
  const datasetVersion = options.datasetVersion ?? "tongji-eval-v1";
  const bodyObj: Record<string, unknown> = {
    dataset_version: datasetVersion,
    modes: [...modes],
  };
  if (modes.length === 1 && modes[0] !== undefined) {
    bodyObj["retrieval_mode"] = modes[0];
  }
  const response = await fetcher(
    "/api/v1/admin/eval/runs",
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bodyObj),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseEvalBenchmarkRunResponse(raw, datasetVersion);
}

export async function fetchEvalComparison(
  datasetVersion = "tongji-eval-v1",
  options: FetchOptions = {},
): Promise<ParseResult<EvalComparisonReport>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/admin/eval/runs/compare?dataset_version=${encodeURIComponent(datasetVersion)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseEvalComparison(raw);
}

export async function fetchModerationTickets(
  options: FetchOptions & { readonly status?: ModerationStatus | undefined } = {},
): Promise<ParseResult<readonly ModerationTicketItem[]>> {
  const fetcher = options.fetcher ?? fetch;
  const query =
    options.status !== undefined ? `?status=${encodeURIComponent(options.status)}` : "";
  const response = await fetcher(
    `/api/v1/admin/moderation${query}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  const listRaw = Array.isArray(raw)
    ? raw
    : isRecord(raw) && Array.isArray(raw["items"])
      ? raw["items"]
      : null;
  if (listRaw === null) {
    return { ok: false, reason: "Expected array from /api/v1/admin/moderation" };
  }
  const tickets: ModerationTicketItem[] = [];
  for (const item of listRaw) {
    const parsed = parseModerationTicket(item);
    if (!parsed.ok) {
      return parsed;
    }
    tickets.push(parsed.value);
  }
  return { ok: true, value: tickets };
}

export async function resolveModerationTicket(
  ticketId: string,
  status: ModerationResolutionStatus,
  resolution: string,
  options: FetchOptions = {},
): Promise<ParseResult<ModerationTicketItem>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/admin/moderation/${encodeURIComponent(ticketId)}`,
    buildRequestInit({
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status,
        resolution: resolution.trim(),
      }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseModerationTicket(raw);
}

export async function triggerKnowledgeExpirySweep(
  options: FetchOptions = {},
): Promise<ParseResult<KnowledgeExpirySweepResult>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/admin/entries/run-expiry",
    buildRequestInit({
      method: "POST",
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseKnowledgeExpirySweep(raw);
}

// ---------------------------------------------------------------------------
// Events v2 & Venues API functions
// ---------------------------------------------------------------------------

export async function fetchCampusEvents(
  options: FetchOptions = {},
): Promise<ParseResult<readonly EventItemSummary[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/events",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "Expected array from /api/v1/events" };
  }
  const events: EventItemSummary[] = [];
  for (const item of raw) {
    const parsed = parseEventItemSummary(item);
    if (!parsed.ok) {
      return parsed;
    }
    events.push(parsed.value);
  }
  return { ok: true, value: events };
}

export async function fetchMyEventSubscriptions(
  options: FetchOptions = {},
): Promise<ParseResult<readonly MyEventSubscriptionItem[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/events/subscriptions/me",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "Expected array from /api/v1/events/subscriptions/me" };
  }
  const subscriptions: MyEventSubscriptionItem[] = [];
  for (const item of raw) {
    const parsed = parseMyEventSubscription(item);
    if (!parsed.ok) {
      return parsed;
    }
    subscriptions.push(parsed.value);
  }
  return { ok: true, value: subscriptions };
}

export async function subscribeToEvent(
  eventId: string,
  options: FetchOptions = {},
): Promise<ParseResult<EventSubscriptionMutationResult>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/events/${encodeURIComponent(eventId)}/subscriptions`,
    buildRequestInit({
      method: "POST",
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseEventSubscriptionMutation(raw);
}

export async function unsubscribeFromEvent(
  eventId: string,
  options: FetchOptions = {},
): Promise<ParseResult<EventSubscriptionMutationResult>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/events/${encodeURIComponent(eventId)}/subscriptions`,
    buildRequestInit({
      method: "DELETE",
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseEventSubscriptionMutation(raw);
}

export async function updateCampusEvent(
  eventId: string,
  payload: EventUpdatePayload,
  options: FetchOptions = {},
): Promise<ParseResult<UpdatedCampusEventResult>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/events/${encodeURIComponent(eventId)}`,
    buildRequestInit({
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseUpdatedCampusEvent(raw);
}

export async function fetchVenues(
  options: FetchOptions = {},
): Promise<ParseResult<readonly VenueItem[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/venues",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "Expected array from /api/v1/venues" };
  }
  const venues: VenueItem[] = [];
  for (const item of raw) {
    const parsed = parseVenueItem(item);
    if (!parsed.ok) {
      return parsed;
    }
    venues.push(parsed.value);
  }
  return { ok: true, value: venues };
}

export async function fetchVenueNavigation(
  venueId: string,
  options: FetchOptions & { readonly simulateMapOutage?: boolean | undefined } = {},
): Promise<ParseResult<VenueNavigation>> {
  const fetcher = options.fetcher ?? fetch;
  const query = options.simulateMapOutage === true ? "?simulate_map_outage=true" : "";
  const response = await fetcher(
    `/api/v1/venues/${encodeURIComponent(venueId)}/navigation${query}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parseVenueNavigation(raw);
}
