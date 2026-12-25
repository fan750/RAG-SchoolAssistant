import {
  type AnswerId,
  type CitationItem,
  type ConfirmedFact,
  type ConversationId,
  type ConversationSummary,
  type CorrectionReportType,
  type PendingNotice,
  type SceneCode,
  type ToolSourceKind,
  type ToolTraceItem,
  type TurnAnswer,
  type TurnId,
  type TurnOutcome,
  type TurnTimingMs,
  isAnswerId,
  isChunkId,
  isCitationSourceStatus,
  isConversationId,
  isSceneCode,
  isTurnId,
} from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readBoolean,
  readHttpErrorMessage,
  readOptionalString,
  readStringArray,
} from "./guards";

export function parseConversationSummary(raw: unknown): ParseResult<ConversationSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "ConversationSummary must be an object" };
  }
  const rawId = raw["conversation_id"] ?? raw["id"];
  if (typeof rawId !== "string" || !isConversationId(rawId)) {
    return { ok: false, reason: "Invalid conversation_id UUID" };
  }
  const sceneRaw = raw["scene_filter"];
  let sceneFilter: SceneCode | null = null;
  if (sceneRaw !== undefined && sceneRaw !== null) {
    if (typeof sceneRaw !== "string" || !isSceneCode(sceneRaw)) {
      return { ok: false, reason: "Invalid conversation scene_filter" };
    }
    sceneFilter = sceneRaw;
  }
  const createdAt = pickFirstString(raw, ["created_at"]) ?? new Date().toISOString();
  const turnCount = pickFirstNumber(raw, ["turn_count"]) ?? 0;

  return {
    ok: true,
    value: {
      conversationId: rawId,
      sceneFilter,
      createdAt,
      turnCount,
    },
  };
}

export function parseCitationItem(raw: unknown): ParseResult<CitationItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "CitationItem must be an object" };
  }
  const chunkId = raw["chunk_id"];
  if (typeof chunkId !== "string" || !isChunkId(chunkId)) {
    return { ok: false, reason: "Invalid citation chunk_id" };
  }
  const factKey = pickFirstString(raw, ["fact_key"]) ?? "fact";
  const sourceTitle = pickFirstString(raw, ["source_title"]) ?? "校园公告原文";
  const excerpt = pickFirstString(raw, ["excerpt"]) ?? "";
  const sourceUrl = pickFirstString(raw, ["source_url"]) ?? "https://1.tongji.edu.cn";
  const sourceLocator = pickFirstString(raw, ["source_locator"]) ?? "正文摘录";
  const rawStatus = raw["source_status"];
  const sourceStatus =
    typeof rawStatus === "string" && isCitationSourceStatus(rawStatus) ? rawStatus : "published";

  const publisherUnit = readOptionalString(raw, "publisher_unit");
  if (!publisherUnit.ok) return publisherUnit;
  const publishedAt = readOptionalString(raw, "published_at");
  if (!publishedAt.ok) return publishedAt;
  const validUntil = readOptionalString(raw, "valid_until");
  if (!validUntil.ok) return validUntil;

  return {
    ok: true,
    value: {
      factKey,
      chunkId,
      sourceTitle,
      publisherUnit: publisherUnit.value,
      publishedAt: publishedAt.value,
      validUntil: validUntil.value,
      excerpt,
      sourceUrl,
      sourceLocator,
      sourceStatus,
    },
  };
}

export function parseToolTraceItem(raw: unknown): ToolTraceItem | null {
  if (!isRecord(raw)) {
    return null;
  }
  const toolName = pickFirstString(raw, ["tool_name", "tool", "name"]);
  if (toolName === null) {
    return null;
  }
  const rawKind = pickFirstString(raw, ["source_kind", "sourceKind"]);
  const sourceKind: ToolSourceKind =
    rawKind === "community_yourtj" || toolName.toLowerCase().includes("yourtj")
      ? "community_yourtj"
      : "official_tongji";
  const status = pickFirstString(raw, ["status"]) ?? "ok";
  const summaryText = pickFirstString(raw, ["summary_text", "summary", "detail"]) ?? "";
  const officialUrl = pickFirstString(raw, ["official_url", "url", "official_portal_url"]);
  const fetchedAt = pickFirstString(raw, ["fetched_at"]);
  return { toolName, sourceKind, status, summaryText, officialUrl, fetchedAt };
}

function parseConfirmedFacts(raw: unknown): ParseResult<readonly ConfirmedFact[]> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "confirmed_facts must be an array" };
  }
  const facts: ConfirmedFact[] = [];
  for (const item of raw) {
    if (!isRecord(item)) {
      return { ok: false, reason: "confirmed_facts entry must be an object" };
    }
    const factKey = pickFirstString(item, ["fact_key"]) ?? "fact";
    const statement = pickFirstString(item, ["statement"]);
    if (statement === null) {
      return { ok: false, reason: "confirmed_facts entry missing statement" };
    }
    facts.push({ factKey, statement });
  }
  return { ok: true, value: facts };
}

function parsePendingNotices(raw: unknown): ParseResult<readonly PendingNotice[]> {
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "pending_notices must be an array" };
  }
  const notices: PendingNotice[] = [];
  for (const item of raw) {
    if (!isRecord(item)) {
      return { ok: false, reason: "pending_notices entry must be an object" };
    }
    const field = pickFirstString(item, ["field"]) ?? "info";
    const notice = pickFirstString(item, ["notice"]);
    const sourceUrl = pickFirstString(item, ["source_url"]) ?? "https://1.tongji.edu.cn";
    if (notice === null) {
      return { ok: false, reason: "pending_notices entry missing notice" };
    }
    notices.push({ field, notice, sourceUrl });
  }
  return { ok: true, value: notices };
}

function parseTiming(raw: unknown): TurnTimingMs | null {
  if (!isRecord(raw)) {
    return null;
  }
  return {
    appProcessingMs: pickFirstNumber(raw, ["app_processing_ms"]),
    llmWaitMs: pickFirstNumber(raw, ["llm_wait_ms"]),
    endToEndMs: pickFirstNumber(raw, ["end_to_end_ms"]),
  };
}

export function parseTurnAnswer(raw: unknown): ParseResult<TurnAnswer> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "TurnAnswer payload must be an object" };
  }
  const turnIdRaw = raw["turn_id"];
  if (typeof turnIdRaw !== "string" || !isTurnId(turnIdRaw)) {
    return { ok: false, reason: "Invalid turn_id UUID" };
  }
  const answerIdRaw = raw["answer_id"];
  if (typeof answerIdRaw !== "string" || !isAnswerId(answerIdRaw)) {
    return { ok: false, reason: "Invalid answer_id UUID" };
  }
  const resultType = raw["result_type"];
  const confirmedFacts = parseConfirmedFacts(raw["confirmed_facts"]);
  if (!confirmedFacts.ok) return confirmedFacts;
  const unconfirmedItems = readStringArray(raw, "unconfirmed_items");
  if (!unconfirmedItems.ok) return unconfirmedItems;
  const pendingNotices = parsePendingNotices(raw["pending_notices"]);
  if (!pendingNotices.ok) return pendingNotices;
  const expiredNotices = readStringArray(raw, "expired_notices");
  if (!expiredNotices.ok) return expiredNotices;

  let outcome: TurnOutcome;
  switch (resultType) {
    case "complete":
      outcome = { resultType: "complete", confirmedFacts: confirmedFacts.value };
      break;
    case "partial_missing":
      outcome = {
        resultType: "partial_missing",
        confirmedFacts: confirmedFacts.value,
        unconfirmedItems: unconfirmedItems.value,
      };
      break;
    case "partial_pending_change":
      outcome = {
        resultType: "partial_pending_change",
        confirmedFacts: confirmedFacts.value,
        pendingNotices: pendingNotices.value,
        unconfirmedItems: unconfirmedItems.value,
      };
      break;
    case "pending_only":
      outcome = {
        resultType: "pending_only",
        pendingNotices: pendingNotices.value,
      };
      break;
    case "refused": {
      const helpUrl = pickFirstString(raw, ["help_entry_url"]) ?? "https://all.tongji.edu.cn/help";
      outcome = { resultType: "refused", helpEntryUrl: helpUrl };
      break;
    }
    default:
      return { ok: false, reason: "Invalid result_type in TurnAnswer" };
  }

  const citationsRaw = raw["citations"];
  const citations: CitationItem[] = [];
  if (Array.isArray(citationsRaw)) {
    for (const item of citationsRaw) {
      const parsed = parseCitationItem(item);
      if (parsed.ok) {
        citations.push(parsed.value);
      }
    }
  }

  const toolTracesRaw = raw["tool_traces"];
  const toolTraces: ToolTraceItem[] = [];
  if (Array.isArray(toolTracesRaw)) {
    for (const item of toolTracesRaw) {
      const parsed = parseToolTraceItem(item);
      if (parsed !== null) {
        toolTraces.push(parsed);
      }
    }
  }

  const piiWarning = readBoolean(raw, "pii_sanitized_warning", false);
  if (!piiWarning.ok) return piiWarning;

  const repairCount = pickFirstNumber(raw, ["repair_count"]) ?? 0;
  const summaryText = pickFirstString(raw, [
    "answer_text",
    "summary_text",
    "summary",
    "synthesized_answer",
  ]);

  return {
    ok: true,
    value: {
      turnId: turnIdRaw,
      answerId: answerIdRaw,
      outcome,
      summaryText,
      citations,
      toolTraces,
      expiredNotices: expiredNotices.value,
      piiSanitizedWarning: piiWarning.value,
      repairCount,
      timingMs: parseTiming(raw["timing_ms"]),
    },
  };
}

export type TurnStreamEvent =
  | { readonly type: "turn.started"; readonly turnId: string | null }
  | { readonly type: "tool.executed"; readonly traces: readonly ToolTraceItem[] }
  | { readonly type: "evidence.retrieved"; readonly count: number }
  | { readonly type: "answer.delta"; readonly delta: string }
  | { readonly type: "turn.completed"; readonly answer: TurnAnswer }
  | { readonly type: "turn.error"; readonly code: string; readonly message: string };

export function parseSseEvent(eventName: string, dataText: string): TurnStreamEvent | null {
  let payload: unknown;
  try {
    payload = JSON.parse(dataText);
  } catch {
    if (eventName === "answer.delta" && dataText.length > 0) {
      return { type: "answer.delta", delta: dataText };
    }
    return null;
  }

  switch (eventName) {
    case "turn.started": {
      const turnId = isRecord(payload) ? pickFirstString(payload, ["turn_id"]) : null;
      return { type: "turn.started", turnId };
    }
    case "tool.executed": {
      const traces: ToolTraceItem[] = [];
      if (Array.isArray(payload)) {
        for (const item of payload) {
          const parsed = parseToolTraceItem(item);
          if (parsed !== null) traces.push(parsed);
        }
      } else if (isRecord(payload)) {
        if (Array.isArray(payload["traces"])) {
          for (const item of payload["traces"]) {
            const parsed = parseToolTraceItem(item);
            if (parsed !== null) traces.push(parsed);
          }
        } else if (isRecord(payload["trace"])) {
          const parsed = parseToolTraceItem(payload["trace"]);
          if (parsed !== null) traces.push(parsed);
        } else {
          const parsed = parseToolTraceItem(payload);
          if (parsed !== null) traces.push(parsed);
        }
      }
      return { type: "tool.executed", traces };
    }
    case "evidence.retrieved": {
      const count = isRecord(payload)
        ? pickFirstNumber(payload, ["count", "evidence_count", "citation_count", "chunk_count"]) ??
          (Array.isArray(payload["citations"]) ? payload["citations"].length : 0)
        : 0;
      return { type: "evidence.retrieved", count };
    }
    case "answer.delta": {
      const delta = isRecord(payload)
        ? pickFirstString(payload, ["delta", "text", "content", "chunk"]) ?? ""
        : typeof payload === "string"
          ? payload
          : "";
      return { type: "answer.delta", delta };
    }
    case "turn.completed": {
      const parsed = parseTurnAnswer(payload);
      if (parsed.ok) {
        return { type: "turn.completed", answer: parsed.value };
      }
      return { type: "turn.error", code: "PARSE_ERROR", message: parsed.reason };
    }
    case "turn.error": {
      const code = isRecord(payload) ? pickFirstString(payload, ["code"]) ?? "TURN_ERROR" : "TURN_ERROR";
      const message = isRecord(payload)
        ? pickFirstString(payload, ["message"]) ?? "问答处理失败"
        : "问答处理失败";
      return { type: "turn.error", code, message };
    }
    default:
      return null;
  }
}

export async function listConversations(
  options: FetchOptions & { readonly scene?: SceneCode | undefined } = {},
): Promise<ParseResult<readonly ConversationSummary[]>> {
  const fetcher = options.fetcher ?? fetch;
  const query = options.scene !== undefined ? `?scene=${encodeURIComponent(options.scene)}` : "";
  const response = await fetcher(
    `/api/v1/conversations${query}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  if (!Array.isArray(json)) {
    return { ok: false, reason: "Expected array from /api/v1/conversations" };
  }
  const items: ConversationSummary[] = [];
  for (const row of json) {
    const parsed = parseConversationSummary(row);
    if (!parsed.ok) return parsed;
    items.push(parsed.value);
  }
  return { ok: true, value: items };
}

export async function createConversation(
  sceneFilter: SceneCode | null,
  options: FetchOptions = {},
): Promise<ParseResult<ConversationSummary>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/conversations",
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scene_filter: sceneFilter }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseConversationSummary(json);
}

export async function updateConversationScene(
  conversationId: ConversationId,
  sceneFilter: SceneCode | null,
  options: FetchOptions = {},
): Promise<ParseResult<ConversationSummary>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    buildRequestInit({
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scene_filter: sceneFilter }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseConversationSummary(json);
}

export async function deleteConversation(
  conversationId: ConversationId,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}`,
    buildRequestInit({ method: "DELETE", signal: options.signal }),
  );
  if (!response.ok && response.status !== 204) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}

export async function streamConversationTurn(
  params: {
    readonly conversationId: ConversationId;
    readonly question: string;
    readonly useTongjiCli: boolean;
    readonly onEvent: (event: TurnStreamEvent) => void;
  },
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/conversations/${encodeURIComponent(params.conversationId)}/turns`,
    buildRequestInit({
      method: "POST",
      headers: {
        Accept: "text/event-stream",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        question: params.question,
        stream: true,
        use_tongji_cli: params.useTongjiCli,
      }),
      signal: options.signal,
    }),
  );

  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    const json: unknown = await response.json();
    const parsed = parseTurnAnswer(json);
    if (!parsed.ok) {
      return parsed;
    }
    params.onEvent({ type: "turn.completed", answer: parsed.value });
    return { ok: true, value: null };
  }

  if (response.body === null) {
    const fallbackText = await response.text();
    processSseBuffer(fallbackText + "\n\n", params.onEvent);
    return { ok: true, value: null };
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        if (buffer.trim().length > 0) {
          processSseBuffer(buffer + "\n\n", params.onEvent);
        }
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      buffer = processSseBuffer(buffer, params.onEvent);
    }
  } finally {
    reader.releaseLock();
  }

  return { ok: true, value: null };
}

function processSseBuffer(
  rawBuffer: string,
  onEvent: (event: TurnStreamEvent) => void,
): string {
  const normalized = rawBuffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";

  for (const block of blocks) {
    if (block.trim().length === 0) continue;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) continue;
    const parsed = parseSseEvent(eventName, dataLines.join("\n"));
    if (parsed !== null) {
      onEvent(parsed);
    }
  }
  return remainder;
}

export interface ConversationTurnHistoryItem {
  readonly turnId: TurnId;
  readonly turnIndex: number;
  readonly question: string;
  readonly verificationStatus: string;
  readonly answer: TurnAnswer | null;
}

export async function listConversationTurns(
  conversationId: ConversationId,
  options: FetchOptions = {},
): Promise<ParseResult<readonly ConversationTurnHistoryItem[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/turns`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  if (!Array.isArray(raw)) {
    return { ok: false, reason: "Expected array from /turns" };
  }
  const items: ConversationTurnHistoryItem[] = [];
  for (const row of raw) {
    if (!isRecord(row)) continue;
    const rawTurnId = row["turn_id"];
    if (typeof rawTurnId !== "string" || !isTurnId(rawTurnId)) continue;
    const turnIndex = pickFirstNumber(row, ["turn_index"]) ?? items.length + 1;
    const question = pickFirstString(row, ["sanitized_question", "question"]) ?? "";
    const verificationStatus = pickFirstString(row, ["verification_status"]) ?? "completed";
    let answer: TurnAnswer | null = null;
    if (row["answer"] !== null && row["answer"] !== undefined) {
      const parsedAns = parseTurnAnswer(row["answer"]);
      if (parsedAns.ok) {
        answer = parsedAns.value;
      }
    }
    items.push({
      turnId: rawTurnId,
      turnIndex,
      question,
      verificationStatus,
      answer,
    });
  }
  return { ok: true, value: items };
}

export async function submitAnswerFeedback(
  answerId: AnswerId,
  helpful: boolean,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/answers/${encodeURIComponent(answerId)}/feedback`,
    buildRequestInit({
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ helpful }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}

export async function submitAnswerCorrection(
  answerId: AnswerId,
  payload: {
    readonly reportType: CorrectionReportType;
    readonly description: string;
  },
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/answers/${encodeURIComponent(answerId)}/corrections`,
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        report_type: payload.reportType,
        description: payload.description,
      }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}

export async function submitConsultationTicket(
  turnId: TurnId,
  questionSummary: string,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const text = questionSummary.trim() || "请求人工核实校园信息";
  const response = await fetcher(
    `/api/v1/turns/${encodeURIComponent(turnId)}/consultations`,
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question_summary: text,
        note: text,
      }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}
