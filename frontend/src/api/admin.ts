import {
  type AdminVersionDetail,
  type ChunkPreview,
  type EntryId,
  type SceneCode,
  type VersionDiffSummary,
  type VersionId,
  isEntryId,
  isVersionId,
} from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  type Parser,
  isRecord,
  lenientList,
  ok,
  p,
  parseList,
  pickFirstNumber,
  pickFirstString,
  readStringArray,
  requestJson,
  requestVoid,
} from "./guards";

export interface ImportTaskResult {
  readonly id: string;
  readonly fileName: string;
  readonly status: string;
  readonly versionId: VersionId | null;
  readonly failureReason: string | null;
}

export interface AdminImportItemPayload {
  readonly file_name: string;
  readonly title: string;
  readonly scene: SceneCode;
  readonly source_url: string;
  readonly publisher_unit?: string | undefined;
  readonly source_published_at?: string | null | undefined;
  readonly body_text: string;
  readonly has_text_layer: boolean;
  readonly structured_fields: Readonly<Record<string, string>>;
  readonly poster_confidences?: Readonly<Record<string, number>> | undefined;
}

const REVIEW_STATUSES = ["pending", "approved", "rejected"] as const;
const INDEX_STATUSES = ["pending", "indexed", "failed"] as const;

function parseChunkPreviews(raw: unknown): readonly ChunkPreview[] {
  return lenientList(raw, [], (entry, idx) => {
    const tbl = isRecord(entry["table_payload"]) ? entry["table_payload"] : null;
    const headers =
      tbl && Array.isArray(tbl["headers"])
        ? tbl["headers"].filter((h): h is string => typeof h === "string")
        : [];
    const rows =
      tbl && Array.isArray(tbl["rows"])
        ? tbl["rows"]
            .filter(Array.isArray)
            .map((row) => row.map((cell) => (typeof cell === "string" ? cell : String(cell ?? ""))))
        : [];
    return {
      chunkIndex: pickFirstNumber(entry, ["chunk_index"]) ?? idx,
      chunkText: pickFirstString(entry, ["chunk_text", "text"]) ?? "",
      locator: pickFirstString(entry, ["locator"]),
      tableHeaders: headers,
      tableRows: rows,
    };
  });
}

function parseDiffSummary(raw: unknown): VersionDiffSummary | null {
  if (!isRecord(raw)) return null;
  const cur = raw["current_version_id"];
  const changed = readStringArray(raw, "changed_fields");
  return {
    currentVersionId: typeof cur === "string" && isVersionId(cur) ? cur : null,
    changedFields: changed.ok ? changed.value : [],
    addedChunksCount: pickFirstNumber(raw, ["added_chunks_count"]) ?? 0,
    removedChunksCount: pickFirstNumber(raw, ["removed_chunks_count"]) ?? 0,
  };
}

function parseStructuredFields(raw: unknown): Readonly<Record<string, string>> {
  if (!isRecord(raw)) return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw)) {
    if (typeof v === "string") out[k] = v;
    else if (typeof v === "number" || typeof v === "boolean") out[k] = String(v);
  }
  return out;
}

export const parseAdminVersionDetail: Parser<AdminVersionDetail> = p.object("AdminVersionDetail", {
  versionId: p.guarded("version_id", isVersionId, "version_id UUID"),
  entryId: p.guarded("entry_id", isEntryId, "entry_id UUID"),
  versionNo: p.pickReqNum(["version_no"], 1),
  title: p.pickReqStr(["title"], "未命名公告版本"),
  publisherUnit: p.optStr("publisher_unit"),
  reviewStatus: p.enumOf("review_status", REVIEW_STATUSES),
  indexStatus: p.enumOf("index_status", INDEX_STATUSES),
  sourceUrl: p.pickReqStr(["source_url"], "https://1.tongji.edu.cn"),
  sourcePublishedAt: p.optStr("source_published_at"),
  structuredFields: p.custom((obj) => ok(parseStructuredFields(obj["structured_fields"]))),
  lowConfidenceFields: p.strList("low_confidence_fields"),
  snapshotUris: p.strList("snapshot_uris"),
  chunkPreviews: p.custom((obj) => ok(parseChunkPreviews(obj["chunk_previews"]))),
  diffSummary: p.custom((obj) => ok(parseDiffSummary(obj["diff_summary"]))),
});

const parseImportTaskResult: Parser<ImportTaskResult> = p.object("ImportTaskResult", {
  id: p.pickReqStr(["id"], "import-task"),
  fileName: p.pickReqStr(["file_name"], "notice.md"),
  status: p.pickReqStr(["status"], "parsed"),
  versionId: p.custom((obj) => {
    const v = obj["version_id"];
    return ok(typeof v === "string" && isVersionId(v) ? v : null);
  }),
  failureReason: p.pickStr(["failure_reason"]),
});

export function fetchPendingReviews(
  options: FetchOptions = {},
): Promise<ParseResult<readonly AdminVersionDetail[]>> {
  return requestJson(
    "/api/v1/admin/reviews/pending",
    (raw) => parseList(raw, parseAdminVersionDetail, "/api/v1/admin/reviews/pending"),
    options,
  );
}

export function fetchEntryVersionDetail(
  entryId: EntryId,
  versionId: VersionId,
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  return requestJson(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}`,
    parseAdminVersionDetail,
    options,
  );
}

export function reviewEntryVersion(
  entryId: EntryId,
  versionId: VersionId,
  payload: {
    readonly decision: "approve" | "reject";
    readonly comment?: string | undefined;
    readonly confirmedFields?: Readonly<Record<string, string>> | undefined;
  },
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  const bodyObj: Record<string, unknown> = { decision: payload.decision };
  if (payload.comment !== undefined && payload.comment.trim().length > 0) {
    bodyObj["comment"] = payload.comment.trim();
  }
  if (payload.confirmedFields !== undefined && Object.keys(payload.confirmedFields).length > 0) {
    bodyObj["confirmed_fields"] = payload.confirmedFields;
  }
  return requestJson(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}/review`,
    parseAdminVersionDetail,
    { ...options, method: "POST", jsonBody: bodyObj },
  );
}

export function retryVersionIndex(
  entryId: EntryId,
  versionId: VersionId,
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  return requestJson(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}/retry-index`,
    parseAdminVersionDetail,
    { ...options, method: "POST" },
  );
}

export function withdrawEntry(
  entryId: EntryId,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  return requestVoid(`/api/v1/admin/entries/${encodeURIComponent(entryId)}/withdraw`, options);
}

export function submitAdminImport(
  items: readonly AdminImportItemPayload[],
  options: FetchOptions = {},
): Promise<ParseResult<readonly ImportTaskResult[]>> {
  return requestJson(
    "/api/v1/admin/imports",
    (json) => {
      const listRaw = Array.isArray(json)
        ? json
        : isRecord(json) && Array.isArray(json["items"])
          ? json["items"]
          : [];
      const results: ImportTaskResult[] = [];
      for (const row of listRaw) {
        const parsed = parseImportTaskResult(row);
        if (parsed.ok) results.push(parsed.value);
      }
      return ok(results);
    },
    { ...options, method: "POST", jsonBody: { items } },
  );
}
