import {
  type HealthStatus,
  type PublicEntryView,
  type SceneCode,
  type UserProfile,
  isEntryId,
  isRoleCode,
  isSceneCode,
  isUserId,
} from "../types/domain";
import {
  type FetchOptions,
  type ParseResult,
  type Parser,
  buildRequestInit,
  fail,
  ok,
  p,
  parseList,
  readHttpErrorMessage,
  requestJson,
} from "./guards";

export type { ParseResult };

const HEALTH_STATES = ["ok", "degraded"] as const;
const ENTRY_STATUSES = ["published", "pending_change"] as const;

export const parseHealthStatus: Parser<HealthStatus> = p.object("HealthStatus", {
  status: p.enumOf("status", HEALTH_STATES),
  appVersion: p.reqStr("app_version"),
  database: p.enumOf("database", HEALTH_STATES),
});

export const parseUserProfile: Parser<UserProfile> = p.object("UserProfile", {
  userId: p.guarded("user_id", isUserId, "user_id UUID"),
  displayName: p.reqStr("display_name"),
  roles: p.list("roles", p.asParser(isRoleCode, "role code")),
});

const parseRawPublicEntry = p.object("PublicEntryCard", {
  entryId: p.guarded("entry_id", isEntryId, "entry_id UUID"),
  title: p.reqStr("title"),
  scene: p.guarded("scene", isSceneCode, "scene code"),
  displayStatus: p.enumOf("display_status", ENTRY_STATUSES),
  pendingFields: p.strList("pending_fields"),
  sourceUrl: p.reqStr("source_url"),
  confirmedTime: p.optStr("confirmed_time"),
  confirmedLocation: p.optStr("confirmed_location"),
  pendingNotice: p.optStr("pending_notice"),
  publishedAt: p.optStr("published_at"),
  validUntil: p.optStr("valid_until"),
});

export function parsePublicEntryCard(raw: unknown): ParseResult<PublicEntryView> {
  const parsed = parseRawPublicEntry(raw);
  if (!parsed.ok) return parsed;
  const v = parsed.value;
  if (v.displayStatus === "pending_change") {
    if (v.pendingFields.includes("location") && v.confirmedLocation !== null) {
      return fail("BR-09 violation: confirmed_location must be null when location is pending");
    }
    return ok({
      kind: "pending_change",
      entryId: v.entryId,
      title: v.title,
      scene: v.scene,
      confirmedTime: v.confirmedTime,
      pendingFields: v.pendingFields,
      pendingNotice: v.pendingNotice ?? "公告有更新，部分信息待核实",
      sourceUrl: v.sourceUrl,
      publishedAt: v.publishedAt,
      validUntil: v.validUntil,
    });
  }
  return ok({
    kind: "published",
    entryId: v.entryId,
    title: v.title,
    scene: v.scene,
    confirmedTime: v.confirmedTime,
    confirmedLocation: v.confirmedLocation,
    sourceUrl: v.sourceUrl,
    publishedAt: v.publishedAt,
    validUntil: v.validUntil,
  });
}

export function fetchPublicEntries(
  options: FetchOptions & { readonly scene?: SceneCode | undefined } = {},
): Promise<ParseResult<readonly PublicEntryView[]>> {
  const query = options.scene !== undefined ? `?scene=${encodeURIComponent(options.scene)}` : "";
  return requestJson(
    `/api/v1/public/entries${query}`,
    (raw) => parseList(raw, parsePublicEntryCard, "/api/v1/public/entries"),
    options,
  );
}

export async function fetchPublicEntriesPage(
  options: FetchOptions & { readonly scene?: SceneCode | undefined; readonly page: number; readonly pageSize: number },
): Promise<ParseResult<{ items: readonly PublicEntryView[]; total: number }>> {
  const { scene, page, pageSize, signal, fetcher = fetch } = options;
  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  if (scene) query.set("scene", scene);
  const response = await fetcher(`/api/v1/public/entries?${query}`, buildRequestInit({ signal }));
  if (!response.ok) return fail(await readHttpErrorMessage(response));
  const raw: unknown = await response.json().catch(() => null);
  const parsed = parseList(raw, parsePublicEntryCard, "/api/v1/public/entries");
  if (!parsed.ok) return parsed;
  const items = parsed.value;
  const count = response.headers.get("X-Total-Count");
  // Older servers return a bare list. Its last visible row is the known lower bound.
  const total = count === null ? (page - 1) * pageSize + items.length : Number(count);
  if (!Number.isSafeInteger(total) || total < 0) return fail("公告总数无效");
  return ok({ items, total });
}
