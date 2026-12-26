import {
  type FetchOptions,
  type ParseResult,
  fail,
  isRecord,
  ok,
  p,
  parseList,
  pickFirstNumber,
  pickFirstString,
  requestJson,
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

export const isQualityMetricPeriod = (value: string): value is QualityMetricPeriod =>
  QUALITY_METRIC_PERIODS.some((item) => item === value);
export const isEvalRetrievalMode = (value: string): value is EvalRetrievalMode =>
  EVAL_RETRIEVAL_MODES.some((item) => item === value);
export const isModerationStatus = (value: string): value is ModerationStatus =>
  MODERATION_STATUSES.some((item) => item === value);
export const isSubscriptionStatus = (value: string): value is SubscriptionStatus =>
  SUBSCRIPTION_STATUSES.some((item) => item === value);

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

interface VenueNavigationBase extends VenueItem {
  readonly fallbackDirections: string;
}

export type VenueNavigation =
  | (VenueNavigationBase & { readonly mapStatus: "ok"; readonly mapUrl: string })
  | (VenueNavigationBase & { readonly mapStatus: "degraded"; readonly mapUrl: null });

const RETRIEVAL_MODE_ALIASES: Readonly<Record<string, EvalRetrievalMode>> = {
  keyword_only: "keyword",
  vector_only: "vector",
};

const MODERATION_STATUS_ALIASES: Readonly<Record<string, ModerationStatus>> = {
  approved_release: "approved",
  confirmed_block: "blocked",
};

function normalizeRetrievalMode(raw: unknown): EvalRetrievalMode | null {
  if (typeof raw !== "string") return null;
  const lowered = raw.trim().toLowerCase();
  return RETRIEVAL_MODE_ALIASES[lowered] ?? (isEvalRetrievalMode(lowered) ? lowered : null);
}

function normalizeModerationStatus(raw: unknown): ModerationStatus | null {
  if (typeof raw !== "string") return null;
  const lowered = raw.trim().toLowerCase();
  return MODERATION_STATUS_ALIASES[lowered] ?? (isModerationStatus(lowered) ? lowered : null);
}

const parseSceneQualityRow = p.object("SceneQualityMetric", {
  scene: p.pickReqStr(["scene", "period_date"]),
  questionCount: p.pickReqNum(["question_count", "total_questions"]),
  refusalRate: p.pickReqNum(["refusal_rate"]),
  citationCoverage: p.pickReqNum(["citation_coverage"]),
  helpfulRate: p.pickReqNum(["helpful_rate"]),
});

function parseTopUnansweredList(raw: unknown): ParseResult<readonly TopUnansweredItem[]> {
  if (raw === undefined || raw === null) return ok([]);
  if (!Array.isArray(raw)) return fail("top_unanswered must be an array");
  const items: TopUnansweredItem[] = [];
  for (const entry of raw) {
    if (typeof entry === "string") {
      const trimmed = entry.trim();
      if (trimmed.length > 0) {
        items.push({ question: trimmed, count: null, scene: null, resultType: null });
      }
    } else if (isRecord(entry)) {
      const question = pickFirstString(entry, ["question", "query", "text", "title"]);
      if (question === null) return fail("top_unanswered entry missing question text");
      items.push({
        question,
        count: pickFirstNumber(entry, ["count", "occurrences", "frequency"]),
        scene: pickFirstString(entry, ["scene"]),
        resultType: pickFirstString(entry, ["result_type"]),
      });
    } else {
      return fail("Invalid element in top_unanswered");
    }
  }
  return ok(items);
}

export const parseQualityMetrics = p.object("QualityMetrics", {
  periodType: p.custom((obj): ParseResult<QualityMetricPeriod> => {
    const raw = pickFirstString(obj, ["period_type", "period"]);
    return raw !== null && isQualityMetricPeriod(raw) ? ok(raw) : fail("Invalid period_type");
  }),
  totalQuestions: p.pickReqNum(["total_questions", "question_count"]),
  refusalRate: p.pickReqNum(["refusal_rate"]),
  citationCoverage: p.pickReqNum(["citation_coverage"]),
  helpfulRate: p.pickReqNum(["helpful_rate"]),
  byScene: p.custom((obj) => parseList(obj["by_scene"] ?? obj["items"] ?? [], parseSceneQualityRow, "by_scene")),
  topUnanswered: p.field("top_unanswered", parseTopUnansweredList),
  refreshedAt: p.optStr("refreshed_at"),
});

export const parseSeedEvalDatasetResult = p.object("SeedEvalDataset", {
  datasetVersion: p.pickReqStr(["dataset_version"], "tongji-eval-v1"),
  totalCases: p.pickReqNum(["total_cases", "case_count", "seeded_cases", "seeded_count", "count", "total"]),
  insertedCount: p.pickReqNum(["cases_created", "inserted_count", "created_count", "inserted"], 0),
  updatedCount: p.pickReqNum(["cases_updated", "updated_count", "existing_count", "updated", "skipped_count"], 0),
  knowledgeEntriesSeeded: p.pickReqNum(
    ["kb_entries_created", "knowledge_entries_seeded", "entries_seeded", "reference_entries"],
    0,
  ),
  knowledgeChunksSeeded: p.pickReqNum(["kb_chunks_created", "knowledge_chunks_seeded"], 0),
});

export function parseEvalRunSummary(
  raw: unknown,
  fallbackMode?: EvalRetrievalMode,
  fallbackDatasetVersion = "tongji-eval-v1",
): ParseResult<EvalRunSummary> {
  if (!isRecord(raw)) return fail("EvalRunSummary must be an object");
  const retrievalMode = normalizeRetrievalMode(raw["retrieval_mode"] ?? raw["mode"]) ?? fallbackMode ?? null;
  if (retrievalMode === null) return fail("EvalRunSummary has invalid retrieval_mode");
  const hitRate = pickFirstNumber(raw, ["hit_rate"]);
  const citationAccuracy = pickFirstNumber(raw, ["citation_accuracy"]);
  const refusalAccuracy = pickFirstNumber(raw, ["refusal_accuracy"]);
  if (hitRate === null || citationAccuracy === null || refusalAccuracy === null) {
    return fail("EvalRunSummary missing required accuracy metrics");
  }
  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? fallbackDatasetVersion;
  return ok({
    runId: pickFirstString(raw, ["run_id", "eval_run_id", "id"]) ?? `${datasetVersion}:${retrievalMode}`,
    datasetVersion,
    retrievalMode,
    totalCases: pickFirstNumber(raw, ["total_cases", "case_count"]) ?? 0,
    passedCases: pickFirstNumber(raw, ["passed_cases", "passed_count"]) ?? 0,
    hitRate,
    citationAccuracy,
    refusalAccuracy,
    avgLatencyMs: pickFirstNumber(raw, ["avg_latency_ms"]),
    p95LatencyMs: pickFirstNumber(raw, ["p95_latency_ms"]),
    executedAt: pickFirstString(raw, ["executed_at", "created_at"]),
  });
}

export function parseEvalBenchmarkRunResponse(
  raw: unknown,
  fallbackDatasetVersion = "tongji-eval-v1",
): ParseResult<EvalBenchmarkRunResponse> {
  if (Array.isArray(raw)) {
    const runs = parseList(raw, (item) => parseEvalRunSummary(item, undefined, fallbackDatasetVersion), "runs");
    if (!runs.ok) return runs;
    return ok({ datasetVersion: runs.value[0]?.datasetVersion ?? fallbackDatasetVersion, runs: runs.value, comparison: null });
  }
  if (!isRecord(raw)) return fail("EvalBenchmarkRun response must be an object or array");
  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? fallbackDatasetVersion;
  if (Array.isArray(raw["runs"])) {
    const runs = parseList(raw["runs"], (item) => parseEvalRunSummary(item, undefined, datasetVersion), "runs");
    if (!runs.ok) return runs;
    const comp = raw["comparison"] !== undefined && raw["comparison"] !== null ? parseEvalComparison(raw["comparison"]) : null;
    return ok({ datasetVersion, runs: runs.value, comparison: comp?.ok ? comp.value : null });
  }
  const single = parseEvalRunSummary(raw, undefined, datasetVersion);
  return single.ok ? ok({ datasetVersion: single.value.datasetVersion, runs: [single.value], comparison: null }) : single;
}

function diffMetric(
  runsMap: Readonly<Partial<Record<EvalRetrievalMode, EvalRunSummary>>>,
  source: Record<string, unknown>,
  key: string,
  other: "keyword" | "vector",
  field: "hitRate" | "citationAccuracy" | "refusalAccuracy",
): number | null {
  const explicit = pickFirstNumber(source, [key]);
  if (explicit !== null) return explicit;
  const h = runsMap.hybrid;
  const o = runsMap[other];
  return h !== undefined && o !== undefined ? h[field] - o[field] : null;
}

function buildComparisonDeltas(
  runsMap: Readonly<Partial<Record<EvalRetrievalMode, EvalRunSummary>>>,
  deltaSource: Record<string, unknown>,
): EvalComparisonDeltas {
  return {
    hybridVsKeywordHitDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_keyword_hit_delta", "keyword", "hitRate"),
    hybridVsVectorHitDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_vector_hit_delta", "vector", "hitRate"),
    hybridVsKeywordCitationDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_keyword_citation_delta", "keyword", "citationAccuracy"),
    hybridVsVectorCitationDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_vector_citation_delta", "vector", "citationAccuracy"),
    hybridVsKeywordRefusalDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_keyword_refusal_delta", "keyword", "refusalAccuracy"),
    hybridVsVectorRefusalDelta: diffMetric(runsMap, deltaSource, "hybrid_vs_vector_refusal_delta", "vector", "refusalAccuracy"),
  };
}

function orderEvalRuns(
  runsMap: Readonly<Partial<Record<EvalRetrievalMode, EvalRunSummary>>>,
): readonly EvalRunSummary[] {
  return EVAL_RETRIEVAL_MODES.flatMap((mode) => (runsMap[mode] !== undefined ? [runsMap[mode]] : []));
}

export function buildEvalComparisonFromRuns(
  datasetVersion: string,
  runsList: readonly EvalRunSummary[],
): EvalComparisonReport {
  const runsMap: Partial<Record<EvalRetrievalMode, EvalRunSummary>> = {};
  for (const run of runsList) runsMap[run.retrievalMode] = run;
  return { datasetVersion, runs: runsMap, orderedRuns: orderEvalRuns(runsMap), deltas: buildComparisonDeltas(runsMap, {}) };
}

export function parseEvalComparison(raw: unknown): ParseResult<EvalComparisonReport> {
  if (!isRecord(raw)) return fail("EvalComparison payload must be an object");
  const datasetVersion = pickFirstString(raw, ["dataset_version"]) ?? "tongji-eval-v1";
  const runsMap: Partial<Record<EvalRetrievalMode, EvalRunSummary>> = {};
  const container = raw["runs"] ?? raw["modes"] ?? raw["by_mode"] ?? raw["latest_runs"];

  if (Array.isArray(container)) {
    const parsed = parseList(container, (item) => parseEvalRunSummary(item, undefined, datasetVersion), "runs");
    if (!parsed.ok) return parsed;
    for (const run of parsed.value) runsMap[run.retrievalMode] = run;
  } else if (isRecord(container)) {
    for (const [modeKey, value] of Object.entries(container)) {
      const mode = value !== null && value !== undefined ? normalizeRetrievalMode(modeKey) : null;
      if (mode === null) continue;
      const parsed = parseEvalRunSummary(value, mode, datasetVersion);
      if (!parsed.ok) return parsed;
      runsMap[mode] = parsed.value;
    }
  } else {
    let sawModeKey = false;
    for (const mode of EVAL_RETRIEVAL_MODES) {
      if (raw[mode] !== undefined && raw[mode] !== null) {
        sawModeKey = true;
        const parsed = parseEvalRunSummary(raw[mode], mode, datasetVersion);
        if (!parsed.ok) return parsed;
        runsMap[mode] = parsed.value;
      }
    }
    if (!sawModeKey && container !== undefined && container !== null) {
      return fail("Invalid runs structure in EvalComparison");
    }
  }

  const deltaContainer = isRecord(raw["deltas"]) ? { ...raw, ...raw["deltas"] } : raw;
  return ok({
    datasetVersion,
    runs: runsMap,
    orderedRuns: orderEvalRuns(runsMap),
    deltas: buildComparisonDeltas(runsMap, deltaContainer),
  });
}

export const parseModerationTicket = p.object("ModerationTicket", {
  ticketId: p.pickReqStr(["ticket_id", "moderation_id", "id"]),
  turnId: p.pickReqStr(["turn_id"]),
  blockReason: p.pickReqStr(["block_reason"]),
  restrictedContent: p.str("restricted_content"),
  status: p.custom((obj): ParseResult<ModerationStatus> => {
    const status = normalizeModerationStatus(obj["status"]);
    return status !== null ? ok(status) : fail("ModerationTicket has invalid status");
  }),
  handlerUserId: p.optStr("handler_user_id"),
  handledAt: p.optStr("handled_at"),
  resolution: p.optStr("resolution"),
  questionPreview: p.optStr("question_preview"),
});

export const parseKnowledgeExpirySweep = p.object("KnowledgeExpirySweep", {
  scannedCount: p.pickReqNum(["scanned_count"]),
  expiredCount: p.pickReqNum(["expired_count"]),
  expiredEntryIds: p.strList("expired_entry_ids"),
});

export const parseEventItemSummary: (raw: unknown) => ParseResult<EventItemSummary> = p.object(
  "EventItemSummary",
  {
    eventId: p.pickReqStr(["event_id", "id"]),
    knowledgeEntryId: p.custom((o) => ok(pickFirstString(o, ["knowledge_entry_id"]) ?? undefined)),
    organizerUserId: p.custom((o) => ok(pickFirstString(o, ["organizer_user_id"]) ?? undefined)),
    venueId: p.pickStr(["venue_id"]),
    title: p.pickReqStr(["title"]),
    eventType: p.pickReqStr(["event_type"], "lecture"),
    startsAt: p.pickReqStr(["starts_at"]),
    validUntil: p.pickReqStr(["valid_until"]),
    locationText: p.pickReqStr(["location_text"]),
    bodyText: p.pickStr(["body_text", "body_markdown"]),
    registrationUrl: p.pickStr(["registration_url"]),
    sourceUrl: p.pickStr(["source_url"]),
    subscriberCount: p.custom((o) => ok(pickFirstNumber(o, ["subscriber_count"]) ?? undefined)),
    subscribedByMe: p.custom((o) =>
      ok(typeof o["subscribed_by_me"] === "boolean" ? o["subscribed_by_me"] : undefined),
    ),
  },
);

export function parseUpdatedCampusEvent(raw: unknown): ParseResult<UpdatedCampusEventResult> {
  const base = parseEventItemSummary(raw);
  if (!base.ok) return base;
  const notifiedSubscribers = isRecord(raw) ? (pickFirstNumber(raw, ["notified_subscribers"]) ?? 0) : 0;
  return ok({ ...base.value, notifiedSubscribers });
}

const parseSubscriptionNotification = p.object("SubscriptionNotification", {
  notificationId: p.pickReqStr(["notification_id", "id"]),
  triggerReason: p.pickReqStr(["trigger_reason"]),
  deliveryStatus: p.pickReqStr(["delivery_status"]),
  sentAt: p.optStr("sent_at"),
});

const subscriptionStatusField = p.custom((obj): ParseResult<SubscriptionStatus> => {
  const raw = pickFirstString(obj, ["status"]);
  return raw !== null && isSubscriptionStatus(raw) ? ok(raw) : fail("Invalid subscription status");
});

export const parseMyEventSubscription = p.object("MyEventSubscription", {
  subscriptionId: p.pickReqStr(["subscription_id", "id"]),
  eventId: p.pickReqStr(["event_id"]),
  title: p.pickReqStr(["title"]),
  startsAt: p.pickReqStr(["starts_at"]),
  locationText: p.pickReqStr(["location_text"]),
  status: subscriptionStatusField,
  notifications: p.optList("notifications", parseSubscriptionNotification),
});

export const parseEventSubscriptionMutation = p.object("EventSubscriptionMutation", {
  subscriptionId: p.pickReqStr(["subscription_id", "id"]),
  eventId: p.pickReqStr(["event_id"]),
  status: subscriptionStatusField,
  createdAt: p.optStr("created_at"),
});

export const parseVenueItem = p.object("Venue", {
  venueId: p.pickReqStr(["venue_id", "id"]),
  name: p.pickReqStr(["name"]),
  campus: p.pickReqStr(["campus"]),
  address: p.pickReqStr(["address"]),
  latitude: p.pickNum(["latitude"]),
  longitude: p.pickNum(["longitude"]),
});

export function parseVenueNavigation(raw: unknown): ParseResult<VenueNavigation> {
  const venue = parseVenueItem(raw);
  if (!venue.ok || !isRecord(raw)) return venue.ok ? fail("Invalid VenueNavigation") : venue;
  const base: VenueNavigationBase = {
    ...venue.value,
    fallbackDirections: pickFirstString(raw, ["fallback_directions"]) ?? `${venue.value.campus} · ${venue.value.address}`,
  };
  const mapUrl = pickFirstString(raw, ["map_url"]);
  const mapStatusRaw = raw["map_status"];
  if (mapStatusRaw === "ok") {
    return mapUrl !== null
      ? ok({ ...base, mapStatus: "ok", mapUrl })
      : fail('VenueNavigation with map_status="ok" requires a non-empty map_url');
  }
  if (mapStatusRaw === "degraded") {
    return ok({ ...base, mapStatus: "degraded", mapUrl: null });
  }
  if (typeof raw["degraded"] === "boolean") {
    return !raw["degraded"] && mapUrl !== null
      ? ok({ ...base, mapStatus: "ok", mapUrl })
      : ok({ ...base, mapStatus: "degraded", mapUrl: null });
  }
  return fail("VenueNavigation has invalid map_status");
}

// ---------------------------------------------------------------------------
// Ops & Eval API functions
// ---------------------------------------------------------------------------

export function fetchQualityMetrics(
  period: QualityMetricPeriod,
  options: FetchOptions = {},
): Promise<ParseResult<QualityMetricsSummary>> {
  const encoded = encodeURIComponent(period);
  return requestJson(
    `/api/v1/admin/metrics/quality?period=${encoded}&period_type=${encoded}`,
    parseQualityMetrics,
    options,
  );
}

export function seedEvalDataset(
  options: FetchOptions & { readonly datasetVersion?: string | undefined } = {},
): Promise<ParseResult<SeedEvalDatasetResult>> {
  return requestJson(
    "/api/v1/admin/eval/datasets/seed",
    parseSeedEvalDatasetResult,
    options.datasetVersion !== undefined
      ? { ...options, method: "POST", jsonBody: { dataset_version: options.datasetVersion } }
      : { ...options, method: "POST" },
  );
}

export function runEvalBenchmark(
  modes: readonly EvalRetrievalMode[],
  options: FetchOptions & { readonly datasetVersion?: string | undefined } = {},
): Promise<ParseResult<EvalBenchmarkRunResponse>> {
  const datasetVersion = options.datasetVersion ?? "tongji-eval-v1";
  const bodyObj: Record<string, unknown> = { dataset_version: datasetVersion, modes: [...modes] };
  if (modes.length === 1 && modes[0] !== undefined) bodyObj["retrieval_mode"] = modes[0];
  return requestJson(
    "/api/v1/admin/eval/runs",
    (raw) => parseEvalBenchmarkRunResponse(raw, datasetVersion),
    { ...options, method: "POST", jsonBody: bodyObj },
  );
}

export function fetchEvalComparison(
  datasetVersion = "tongji-eval-v1",
  options: FetchOptions = {},
): Promise<ParseResult<EvalComparisonReport>> {
  return requestJson(
    `/api/v1/admin/eval/runs/compare?dataset_version=${encodeURIComponent(datasetVersion)}`,
    parseEvalComparison,
    options,
  );
}

export function fetchModerationTickets(
  options: FetchOptions & { readonly status?: ModerationStatus | undefined } = {},
): Promise<ParseResult<readonly ModerationTicketItem[]>> {
  const query = options.status !== undefined ? `?status=${encodeURIComponent(options.status)}` : "";
  return requestJson(
    `/api/v1/admin/moderation${query}`,
    (raw) => parseList(Array.isArray(raw) ? raw : isRecord(raw) ? raw["items"] : null, parseModerationTicket, "moderation"),
    options,
  );
}

export function resolveModerationTicket(
  ticketId: string,
  status: ModerationResolutionStatus,
  resolution: string,
  options: FetchOptions = {},
): Promise<ParseResult<ModerationTicketItem>> {
  return requestJson(
    `/api/v1/admin/moderation/${encodeURIComponent(ticketId)}`,
    parseModerationTicket,
    { ...options, method: "PATCH", jsonBody: { status, resolution: resolution.trim() } },
  );
}

export function triggerKnowledgeExpirySweep(
  options: FetchOptions = {},
): Promise<ParseResult<KnowledgeExpirySweepResult>> {
  return requestJson("/api/v1/admin/entries/run-expiry", parseKnowledgeExpirySweep, { ...options, method: "POST" });
}

// ---------------------------------------------------------------------------
// Events v2 & Venues API functions
// ---------------------------------------------------------------------------

export function fetchCampusEvents(options: FetchOptions = {}): Promise<ParseResult<readonly EventItemSummary[]>> {
  return requestJson("/api/v1/events", (raw) => parseList(raw, parseEventItemSummary, "/api/v1/events"), options);
}

export function fetchMyEventSubscriptions(
  options: FetchOptions = {},
): Promise<ParseResult<readonly MyEventSubscriptionItem[]>> {
  return requestJson(
    "/api/v1/events/subscriptions/me",
    (raw) => parseList(raw, parseMyEventSubscription, "/api/v1/events/subscriptions/me"),
    options,
  );
}

export function subscribeToEvent(
  eventId: string,
  options: FetchOptions = {},
): Promise<ParseResult<EventSubscriptionMutationResult>> {
  return requestJson(`/api/v1/events/${encodeURIComponent(eventId)}/subscriptions`, parseEventSubscriptionMutation, {
    ...options,
    method: "POST",
  });
}

export function unsubscribeFromEvent(
  eventId: string,
  options: FetchOptions = {},
): Promise<ParseResult<EventSubscriptionMutationResult>> {
  return requestJson(`/api/v1/events/${encodeURIComponent(eventId)}/subscriptions`, parseEventSubscriptionMutation, {
    ...options,
    method: "DELETE",
  });
}

export function updateCampusEvent(
  eventId: string,
  payload: EventUpdatePayload,
  options: FetchOptions = {},
): Promise<ParseResult<UpdatedCampusEventResult>> {
  return requestJson(`/api/v1/events/${encodeURIComponent(eventId)}`, parseUpdatedCampusEvent, {
    ...options,
    method: "PUT",
    jsonBody: payload,
  });
}

export function fetchVenues(options: FetchOptions = {}): Promise<ParseResult<readonly VenueItem[]>> {
  return requestJson("/api/v1/venues", (raw) => parseList(raw, parseVenueItem, "/api/v1/venues"), options);
}

export function fetchVenueNavigation(
  venueId: string,
  options: FetchOptions & { readonly simulateMapOutage?: boolean | undefined } = {},
): Promise<ParseResult<VenueNavigation>> {
  const query = options.simulateMapOutage === true ? "?simulate_map_outage=true" : "";
  return requestJson(`/api/v1/venues/${encodeURIComponent(venueId)}/navigation${query}`, parseVenueNavigation, options);
}
