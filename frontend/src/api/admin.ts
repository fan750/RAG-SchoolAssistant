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
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readHttpErrorMessage,
  readOptionalString,
  readStringArray,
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
  readonly raw_text: string;
  readonly content: string;
  readonly has_text_layer: boolean;
  readonly structured_fields: Readonly<Record<string, string>>;
  readonly poster_confidences?: Readonly<Record<string, number>> | undefined;
}

function parseTablePayload(raw: unknown): {
  readonly headers: readonly string[];
  readonly rows: readonly (readonly string[])[];
} {
  if (!isRecord(raw)) {
    return { headers: [], rows: [] };
  }
  const headersRaw = raw["headers"];
  const rowsRaw = raw["rows"];
  const headers: string[] = Array.isArray(headersRaw)
    ? headersRaw.filter((h): h is string => typeof h === "string")
    : [];
  const rows: string[][] = [];
  if (Array.isArray(rowsRaw)) {
    for (const row of rowsRaw) {
      if (Array.isArray(row)) {
        rows.push(row.map((cell) => (typeof cell === "string" ? cell : String(cell ?? ""))));
      }
    }
  }
  return { headers, rows };
}

function parseChunkPreviews(raw: unknown): readonly ChunkPreview[] {
  if (!Array.isArray(raw)) {
    return [];
  }
  const items: ChunkPreview[] = [];
  raw.forEach((entry, idx) => {
    if (!isRecord(entry)) return;
    const chunkIndex = pickFirstNumber(entry, ["chunk_index"]) ?? idx;
    const chunkText = pickFirstString(entry, ["chunk_text", "text"]) ?? "";
    const locator = pickFirstString(entry, ["locator"]);
    const table = parseTablePayload(entry["table_payload"]);
    items.push({
      chunkIndex,
      chunkText,
      locator,
      tableHeaders: table.headers,
      tableRows: table.rows,
    });
  });
  return items;
}

function parseDiffSummary(raw: unknown): VersionDiffSummary | null {
  if (!isRecord(raw)) {
    return null;
  }
  const currentVersionRaw = raw["current_version_id"];
  const currentVersionId =
    typeof currentVersionRaw === "string" && isVersionId(currentVersionRaw)
      ? currentVersionRaw
      : null;
  const changedFieldsRes = readStringArray(raw, "changed_fields");
  const changedFields = changedFieldsRes.ok ? changedFieldsRes.value : [];
  const addedChunksCount = pickFirstNumber(raw, ["added_chunks_count"]) ?? 0;
  const removedChunksCount = pickFirstNumber(raw, ["removed_chunks_count"]) ?? 0;
  return {
    currentVersionId,
    changedFields,
    addedChunksCount,
    removedChunksCount,
  };
}

function parseStructuredFields(raw: unknown): Readonly<Record<string, string>> {
  if (!isRecord(raw)) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, val] of Object.entries(raw)) {
    if (typeof val === "string") {
      out[key] = val;
    } else if (typeof val === "number" || typeof val === "boolean") {
      out[key] = String(val);
    }
  }
  return out;
}

export function parseAdminVersionDetail(raw: unknown): ParseResult<AdminVersionDetail> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "EntryVersionDetail must be an object" };
  }
  const versionIdRaw = raw["version_id"];
  if (typeof versionIdRaw !== "string" || !isVersionId(versionIdRaw)) {
    return { ok: false, reason: "Invalid version_id UUID" };
  }
  const entryIdRaw = raw["entry_id"];
  if (typeof entryIdRaw !== "string" || !isEntryId(entryIdRaw)) {
    return { ok: false, reason: "Invalid entry_id UUID" };
  }
  const versionNo = pickFirstNumber(raw, ["version_no"]) ?? 1;
  const title = pickFirstString(raw, ["title"]) ?? "未命名公告版本";
  const sourceUrl = pickFirstString(raw, ["source_url"]) ?? "https://1.tongji.edu.cn";

  const reviewRaw = raw["review_status"];
  if (reviewRaw !== "pending" && reviewRaw !== "approved" && reviewRaw !== "rejected") {
    return { ok: false, reason: "Invalid review_status" };
  }
  const indexRaw = raw["index_status"];
  if (indexRaw !== "pending" && indexRaw !== "indexed" && indexRaw !== "failed") {
    return { ok: false, reason: "Invalid index_status" };
  }

  const publisherUnit = readOptionalString(raw, "publisher_unit");
  if (!publisherUnit.ok) return publisherUnit;
  const sourcePublishedAt = readOptionalString(raw, "source_published_at");
  if (!sourcePublishedAt.ok) return sourcePublishedAt;
  const lowConfidence = readStringArray(raw, "low_confidence_fields");
  if (!lowConfidence.ok) return lowConfidence;
  const snapshotUris = readStringArray(raw, "snapshot_uris");
  if (!snapshotUris.ok) return snapshotUris;

  return {
    ok: true,
    value: {
      versionId: versionIdRaw,
      entryId: entryIdRaw,
      versionNo,
      title,
      publisherUnit: publisherUnit.value,
      reviewStatus: reviewRaw,
      indexStatus: indexRaw,
      sourceUrl,
      sourcePublishedAt: sourcePublishedAt.value,
      structuredFields: parseStructuredFields(raw["structured_fields"]),
      lowConfidenceFields: lowConfidence.value,
      snapshotUris: snapshotUris.value,
      chunkPreviews: parseChunkPreviews(raw["chunk_previews"]),
      diffSummary: parseDiffSummary(raw["diff_summary"]),
    },
  };
}

export function parseImportTaskResult(raw: unknown): ParseResult<ImportTaskResult> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "ImportTaskItem must be an object" };
  }
  const id = pickFirstString(raw, ["id"]) ?? "import-task";
  const fileName = pickFirstString(raw, ["file_name"]) ?? "notice.md";
  const status = pickFirstString(raw, ["status"]) ?? "parsed";
  const versionRaw = raw["version_id"];
  const versionId = typeof versionRaw === "string" && isVersionId(versionRaw) ? versionRaw : null;
  const failureReason = pickFirstString(raw, ["failure_reason"]);
  return {
    ok: true,
    value: { id, fileName, status, versionId, failureReason },
  };
}

export async function fetchPendingReviews(
  options: FetchOptions = {},
): Promise<ParseResult<readonly AdminVersionDetail[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/admin/reviews/pending",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  if (!Array.isArray(json)) {
    return { ok: false, reason: "Expected array from /api/v1/admin/reviews/pending" };
  }
  const items: AdminVersionDetail[] = [];
  for (const row of json) {
    const parsed = parseAdminVersionDetail(row);
    if (!parsed.ok) return parsed;
    items.push(parsed.value);
  }
  return { ok: true, value: items };
}

export async function fetchEntryVersionDetail(
  entryId: EntryId,
  versionId: VersionId,
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseAdminVersionDetail(json);
}

export async function reviewEntryVersion(
  entryId: EntryId,
  versionId: VersionId,
  payload: {
    readonly decision: "approve" | "reject";
    readonly comment?: string | undefined;
    readonly confirmedFields?: Readonly<Record<string, string>> | undefined;
  },
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  const fetcher = options.fetcher ?? fetch;
  const bodyObj: Record<string, unknown> = {
    decision: payload.decision,
  };
  if (payload.comment !== undefined && payload.comment.trim().length > 0) {
    bodyObj["comment"] = payload.comment.trim();
  }
  if (payload.confirmedFields !== undefined && Object.keys(payload.confirmedFields).length > 0) {
    bodyObj["confirmed_fields"] = payload.confirmedFields;
  }
  const response = await fetcher(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}/review`,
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
  const json: unknown = await response.json();
  return parseAdminVersionDetail(json);
}

export async function retryVersionIndex(
  entryId: EntryId,
  versionId: VersionId,
  options: FetchOptions = {},
): Promise<ParseResult<AdminVersionDetail>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/versions/${encodeURIComponent(versionId)}/retry-index`,
    buildRequestInit({
      method: "POST",
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseAdminVersionDetail(json);
}

export async function withdrawEntry(
  entryId: EntryId,
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/admin/entries/${encodeURIComponent(entryId)}/withdraw`,
    buildRequestInit({
      method: "POST",
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}

export async function submitAdminImport(
  items: readonly AdminImportItemPayload[],
  options: FetchOptions = {},
): Promise<ParseResult<readonly ImportTaskResult[]>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/admin/imports",
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items }),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  const listRaw = Array.isArray(json)
    ? json
    : isRecord(json) && Array.isArray(json["items"])
      ? json["items"]
      : [];
  const results: ImportTaskResult[] = [];
  for (const row of listRaw) {
    const parsed = parseImportTaskResult(row);
    if (parsed.ok) {
      results.push(parsed.value);
    }
  }
  return { ok: true, value: results };
}
