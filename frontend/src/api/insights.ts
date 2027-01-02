import { type FetchOptions, type ParseResult, type Parser, buildRequestInit, fail, ok, p, requestJson } from "./guards";

export interface NoticeSource {
  readonly title: string;
  readonly text: string;
  readonly url?: string | null;
  readonly attachments?: readonly string[];
}

export interface Insight {
  readonly submissionTypes?: readonly string[];
  readonly modelName?: string | null;
  readonly status: "ok" | "empty" | "login_required" | "unavailable";
  readonly title: string;
  readonly sourceUrl: string | null;
  readonly original: string;
  readonly facts: readonly { readonly label: string; readonly text: string }[];
  readonly dueAt: string | null;
  readonly notice: string | null;
}

const parseFact = p.object("Fact", { label: p.reqStr("label"), text: p.reqStr("text") });

const parseInsight: Parser<Insight> = p.object("Insight", {
  submissionTypes: p.strList("submission_types"),
  modelName: p.optStr("model_name"),
  status: p.enumOf("status", ["ok", "empty", "login_required", "unavailable"]),
  title: p.str("title"),
  sourceUrl: p.optStr("source_url"),
  original: p.str("original"),
  facts: p.list("facts", parseFact),
  dueAt: p.optStr("due_at"),
  notice: p.optStr("notice"),
});

async function readInsight(
  url: string,
  options: FetchOptions,
  body?: Pick<NoticeSource, "title" | "text" | "url">,
): Promise<ParseResult<Insight>> {
  const init = body
    ? buildRequestInit({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: options.signal })
    : buildRequestInit({ signal: options.signal });
  const response = await (options.fetcher ?? fetch)(url, init);
  if (response.status === 401) {
    return ok({
      status: "login_required", title: "", sourceUrl: null, original: "", facts: [],
      dueAt: null, notice: "登录后可查看完整内容",
    });
  }
  if (!response.ok) return fail("暂时无法读取原文");
  return parseInsight(await response.json());
}

export function fetchAssignmentInsight(courseId: string, assignmentId: string, options: FetchOptions = {}) {
  return readInsight(
    `/api/v1/insights/canvas/${encodeURIComponent(courseId)}/${encodeURIComponent(assignmentId)}`,
    options,
  );
}

export function fetchNoticeInsight(source: NoticeSource, options: FetchOptions = {}) {
  const { title, text, url } = source;
  return readInsight("/api/v1/insights/notice", options, { title, text, url: url || null });
}

export function fetchNoticeDigest(excerpt: string, signal: AbortSignal) {
  return requestJson("/api/v1/insights/notice/digest", p.object("NoticeDigest", {
    facts: p.list("facts", parseFact),
  }), { jsonBody: { excerpt }, signal });
}

export function askSource(question: string, excerpt: string, signal: AbortSignal) {
  return requestJson("/api/v1/insights/ask", p.object("SourceAnswer", {
    answer: p.optStr("answer"),
  }), { jsonBody: { question, excerpt }, signal });
}

const parseChecklist = p.object("SubmissionChecklist", {
  status: p.enumOf("status", ["ok", "empty", "unavailable"]),
  items: p.list("items", p.object("Requirement", {
    text: p.reqStr("text"),
    quote: p.reqStr("quote"),
  })),
});

export function fetchSubmissionChecklist(excerpt: string, signal: AbortSignal) {
  return requestJson("/api/v1/insights/checklist", parseChecklist, { jsonBody: { excerpt }, signal });
}
