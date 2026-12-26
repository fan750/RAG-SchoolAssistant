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
  type Parser,
  buildRequestInit,
  fail,
  isRecord,
  lenientList,
  ok,
  p,
  parseList,
  pickFirstNumber,
  pickFirstString,
  readBoolean,
  readHttpErrorMessage,
  readStringArray,
  requestJson,
  requestVoid,
} from "./guards";

export const parseConversationSummary: Parser<ConversationSummary> = p.object("ConversationSummary", {
  title: p.optStr("title"),
  conversationId: p.custom((obj) => {
    const rawId = obj["conversation_id"] ?? obj["id"];
    return typeof rawId === "string" && isConversationId(rawId) ? ok(rawId) : fail("Invalid conversation_id UUID");
  }),
  sceneFilter: p.optGuarded("scene_filter", isSceneCode, "conversation scene_filter"),
  createdAt: p.custom((obj) => ok(pickFirstString(obj, ["created_at"]) ?? new Date().toISOString())),
  turnCount: p.pickReqNum(["turn_count"], 0),
});

export const parseCitationItem: Parser<CitationItem> = p.object("CitationItem", {
  factKey: p.pickReqStr(["fact_key"], "fact"),
  chunkId: p.guarded("chunk_id", isChunkId, "citation chunk_id"),
  sourceTitle: p.pickReqStr(["source_title"], "校园公告原文"),
  publisherUnit: p.optStr("publisher_unit"),
  publishedAt: p.optStr("published_at"),
  validUntil: p.optStr("valid_until"),
  excerpt: p.pickReqStr(["excerpt"], ""),
  sourceUrl: p.pickReqStr(["source_url"], "https://1.tongji.edu.cn"),
  sourceLocator: p.pickReqStr(["source_locator"], "正文摘录"),
  sourceStatus: p.custom((obj) => {
    const s = obj["source_status"];
    return ok(typeof s === "string" && isCitationSourceStatus(s) ? s : "published");
  }),
});

function parseToolTraceItem(raw: unknown): ToolTraceItem | null {
  if (!isRecord(raw)) return null;
  const toolName = pickFirstString(raw, ["tool_name", "tool", "name"]);
  if (toolName === null) return null;
  const rawKind = pickFirstString(raw, ["source_kind", "sourceKind"]);
  const sourceKind: ToolSourceKind =
    rawKind === "community_yourtj" || toolName.toLowerCase().includes("yourtj")
      ? "community_yourtj"
      : "official_tongji";
  return {
    toolName,
    sourceKind,
    status: pickFirstString(raw, ["status"]) ?? "ok",
    summaryText: pickFirstString(raw, ["summary_text", "summary", "detail"]) ?? "",
    officialUrl: pickFirstString(raw, ["official_url", "url", "official_portal_url"]),
    fetchedAt: pickFirstString(raw, ["fetched_at"]),
  };
}

const parseConfirmedFact: Parser<ConfirmedFact> = p.object("ConfirmedFact", {
  factKey: p.pickReqStr(["fact_key"], "fact"),
  statement: p.pickReqStr(["statement"]),
});

const parsePendingNotice: Parser<PendingNotice> = p.object("PendingNotice", {
  field: p.pickReqStr(["field"], "info"),
  notice: p.pickReqStr(["notice"]),
  sourceUrl: p.pickReqStr(["source_url"], "https://1.tongji.edu.cn"),
});

export function parseTurnAnswer(raw: unknown): ParseResult<TurnAnswer> {
  if (!isRecord(raw)) return fail("TurnAnswer payload must be an object");
  const turnIdRaw = raw["turn_id"];
  if (typeof turnIdRaw !== "string" || !isTurnId(turnIdRaw)) return fail("Invalid turn_id UUID");
  const answerIdRaw = raw["answer_id"];
  if (typeof answerIdRaw !== "string" || !isAnswerId(answerIdRaw)) return fail("Invalid answer_id UUID");

  const factsRes = p.optList("confirmed_facts", parseConfirmedFact)(raw);
  if (!factsRes.ok) return factsRes;
  const unconfirmedRes = readStringArray(raw, "unconfirmed_items");
  if (!unconfirmedRes.ok) return unconfirmedRes;
  const pendingRes = p.optList("pending_notices", parsePendingNotice)(raw);
  if (!pendingRes.ok) return pendingRes;
  const expiredRes = readStringArray(raw, "expired_notices");
  if (!expiredRes.ok) return expiredRes;
  const piiRes = readBoolean(raw, "pii_sanitized_warning", false);
  if (!piiRes.ok) return piiRes;

  let outcome: TurnOutcome;
  switch (raw["result_type"]) {
    case "complete":
      outcome = { resultType: "complete", confirmedFacts: factsRes.value };
      break;
    case "partial_missing":
      outcome = { resultType: "partial_missing", confirmedFacts: factsRes.value, unconfirmedItems: unconfirmedRes.value };
      break;
    case "partial_pending_change":
      outcome = {
        resultType: "partial_pending_change",
        confirmedFacts: factsRes.value,
        pendingNotices: pendingRes.value,
        unconfirmedItems: unconfirmedRes.value,
      };
      break;
    case "pending_only":
      outcome = { resultType: "pending_only", pendingNotices: pendingRes.value };
      break;
    case "refused":
      outcome = {
        resultType: "refused",
        helpEntryUrl: pickFirstString(raw, ["help_entry_url"]) ?? "https://all.tongji.edu.cn/help",
      };
      break;
    default:
      return fail("Invalid result_type in TurnAnswer");
  }

  const citations = lenientList(raw["citations"], [], (item) => {
    const parsed = parseCitationItem(item);
    return parsed.ok ? parsed.value : null;
  });
  const toolTraces = lenientList(raw["tool_traces"], [], (item) => parseToolTraceItem(item));
  const rawTiming = raw["timing_ms"];
  const timingMs = isRecord(rawTiming)
    ? {
        appProcessingMs: pickFirstNumber(rawTiming, ["app_processing_ms"]),
        llmWaitMs: pickFirstNumber(rawTiming, ["llm_wait_ms"]),
        endToEndMs: pickFirstNumber(rawTiming, ["end_to_end_ms"]),
      }
    : null;

  return ok({
    turnId: turnIdRaw,
    answerId: answerIdRaw,
    outcome,
    summaryText: pickFirstString(raw, ["answer_text", "summary_text", "summary", "synthesized_answer"]),
    citations,
    toolTraces,
    expiredNotices: expiredRes.value,
    piiSanitizedWarning: piiRes.value,
    repairCount: pickFirstNumber(raw, ["repair_count"]) ?? 0,
    timingMs,
  });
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
    return eventName === "answer.delta" && dataText.length > 0 ? { type: "answer.delta", delta: dataText } : null;
  }

  switch (eventName) {
    case "turn.started":
      return { type: "turn.started", turnId: isRecord(payload) ? pickFirstString(payload, ["turn_id"]) : null };
    case "tool.executed": {
      const items = Array.isArray(payload)
        ? payload
        : isRecord(payload) && Array.isArray(payload["traces"])
          ? payload["traces"]
          : isRecord(payload) && isRecord(payload["trace"])
            ? [payload["trace"]]
            : [payload];
      return { type: "tool.executed", traces: lenientList(items, [], (item) => parseToolTraceItem(item)) };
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
      return parsed.ok
        ? { type: "turn.completed", answer: parsed.value }
        : { type: "turn.error", code: "PARSE_ERROR", message: parsed.reason };
    }
    case "turn.error":
      return {
        type: "turn.error",
        code: isRecord(payload) ? pickFirstString(payload, ["code"]) ?? "TURN_ERROR" : "TURN_ERROR",
        message: isRecord(payload) ? pickFirstString(payload, ["message"]) ?? "问答处理失败" : "问答处理失败",
      };
    default:
      return null;
  }
}

export function listConversations(
  options: FetchOptions & { readonly scene?: SceneCode | undefined } = {},
): Promise<ParseResult<readonly ConversationSummary[]>> {
  const query = options.scene !== undefined ? `?scene=${encodeURIComponent(options.scene)}` : "";
  return requestJson(
    `/api/v1/conversations${query}`,
    (json) => parseList(json, parseConversationSummary, "/api/v1/conversations"),
    options,
  );
}

export function createConversation(
  sceneFilter: SceneCode | null,
  options: FetchOptions = {},
): Promise<ParseResult<ConversationSummary>> {
  return requestJson("/api/v1/conversations", parseConversationSummary, {
    ...options,
    method: "POST",
    jsonBody: { scene_filter: sceneFilter },
  });
}

export function updateConversationScene(
  conversationId: ConversationId,
  sceneFilter: SceneCode | null,
  options: FetchOptions = {},
): Promise<ParseResult<ConversationSummary>> {
  return requestJson(`/api/v1/conversations/${encodeURIComponent(conversationId)}`, parseConversationSummary, {
    ...options,
    method: "PATCH",
    jsonBody: { scene_filter: sceneFilter },
  });
}

export function deleteConversation(
  conversationId: ConversationId,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  return requestVoid(`/api/v1/conversations/${encodeURIComponent(conversationId)}`, {
    ...options,
    method: "DELETE",
  });
}

function processSseBuffer(rawBuffer: string, onEvent: (event: TurnStreamEvent) => void): string {
  const blocks = rawBuffer.replace(/\r\n/g, "\n").split("\n\n");
  const remainder = blocks.pop() ?? "";
  for (const block of blocks) {
    if (block.trim().length === 0) continue;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith(":")) continue;
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (dataLines.length === 0) continue;
    const parsed = parseSseEvent(eventName, dataLines.join("\n"));
    if (parsed !== null) onEvent(parsed);
  }
  return remainder;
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
      headers: { Accept: "text/event-stream", "Content-Type": "application/json" },
      body: JSON.stringify({ question: params.question, stream: true, use_tongji_cli: params.useTongjiCli }),
      signal: options.signal,
    }),
  );
  if (!response.ok) return fail(await readHttpErrorMessage(response));

  if ((response.headers.get("content-type") ?? "").includes("application/json")) {
    const parsed = parseTurnAnswer(await response.json());
    if (!parsed.ok) return parsed;
    params.onEvent({ type: "turn.completed", answer: parsed.value });
    return ok(null);
  }
  if (response.body === null) {
    processSseBuffer((await response.text()) + "\n\n", params.onEvent);
    return ok(null);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        if (buffer.trim().length > 0) processSseBuffer(buffer + "\n\n", params.onEvent);
        break;
      }
      buffer = processSseBuffer(buffer + decoder.decode(value, { stream: true }), params.onEvent);
    }
  } finally {
    reader.releaseLock();
  }
  return ok(null);
}

export interface ConversationTurnHistoryItem {
  readonly turnId: TurnId;
  readonly turnIndex: number;
  readonly question: string;
  readonly verificationStatus: string;
  readonly answer: TurnAnswer | null;
}

export function listConversationTurns(
  conversationId: ConversationId,
  options: FetchOptions = {},
): Promise<ParseResult<readonly ConversationTurnHistoryItem[]>> {
  return requestJson(
    `/api/v1/conversations/${encodeURIComponent(conversationId)}/turns`,
    (raw) => {
      if (!Array.isArray(raw)) return fail("Expected array from /turns");
      return ok(
        lenientList(raw, [], (row, idx) => {
          const rawTurnId = row["turn_id"];
          if (typeof rawTurnId !== "string" || !isTurnId(rawTurnId)) return null;
          const ansRaw = row["answer"];
          const parsedAns = ansRaw !== null && ansRaw !== undefined ? parseTurnAnswer(ansRaw) : null;
          return {
            turnId: rawTurnId,
            turnIndex: pickFirstNumber(row, ["turn_index"]) ?? idx + 1,
            question: pickFirstString(row, ["sanitized_question", "question"]) ?? "",
            verificationStatus: pickFirstString(row, ["verification_status"]) ?? "completed",
            answer: parsedAns && parsedAns.ok ? parsedAns.value : null,
          };
        }),
      );
    },
    options,
  );
}

export const submitAnswerFeedback = (answerId: AnswerId, helpful: boolean, options: FetchOptions = {}) =>
  requestVoid(`/api/v1/answers/${encodeURIComponent(answerId)}/feedback`, {
    ...options,
    method: "PUT",
    jsonBody: { helpful },
  });

export const submitAnswerCorrection = (
  answerId: AnswerId,
  payload: { readonly reportType: CorrectionReportType; readonly description: string },
  options: FetchOptions = {},
) =>
  requestVoid(`/api/v1/answers/${encodeURIComponent(answerId)}/corrections`, {
    ...options,
    method: "POST",
    jsonBody: { report_type: payload.reportType, description: payload.description },
  });

export const submitConsultationTicket = (
  turnId: TurnId,
  questionSummary: string,
  options: FetchOptions = {},
) => {
  const text = questionSummary.trim() || "请求人工核实校园信息";
  return requestVoid(`/api/v1/turns/${encodeURIComponent(turnId)}/consultations`, {
    ...options,
    method: "POST",
    jsonBody: { question_summary: text, note: text },
  });
};
