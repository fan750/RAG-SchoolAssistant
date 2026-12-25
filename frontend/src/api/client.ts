import {
  type HealthStatus,
  type PublicEntryView,
  type RoleCode,
  type UserProfile,
  isEntryId,
  isRoleCode,
  isSceneCode,
  isUserId,
} from "../types/domain";

export type ParseResult<T> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly reason: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readOptionalString(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<string | null> {
  const raw = obj[key];
  if (raw === undefined || raw === null) {
    return { ok: true, value: null };
  }
  if (typeof raw === "string") {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be string or null` };
}

export function parseHealthStatus(raw: unknown): ParseResult<HealthStatus> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "Health payload must be an object" };
  }
  const { status, app_version: appVersion, database } = raw;
  if (status !== "ok" && status !== "degraded") {
    return { ok: false, reason: "Invalid health status" };
  }
  if (typeof appVersion !== "string" || appVersion.length === 0) {
    return { ok: false, reason: "Invalid app_version" };
  }
  if (database !== "ok" && database !== "degraded") {
    return { ok: false, reason: "Invalid database status" };
  }
  return { ok: true, value: { status, appVersion, database } };
}

export function parseUserProfile(raw: unknown): ParseResult<UserProfile> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "UserProfile payload must be an object" };
  }
  const { user_id: userId, display_name: displayName, roles } = raw;
  if (typeof userId !== "string" || !isUserId(userId)) {
    return { ok: false, reason: "Invalid user_id UUID" };
  }
  if (typeof displayName !== "string" || displayName.length === 0) {
    return { ok: false, reason: "Invalid display_name" };
  }
  if (!Array.isArray(roles)) {
    return { ok: false, reason: "roles must be an array" };
  }
  const parsedRoles: RoleCode[] = [];
  for (const item of roles) {
    if (typeof item !== "string" || !isRoleCode(item)) {
      return { ok: false, reason: "Invalid role code in UserProfile" };
    }
    parsedRoles.push(item);
  }
  return {
    ok: true,
    value: { userId, displayName, roles: parsedRoles },
  };
}

export function parsePublicEntryCard(raw: unknown): ParseResult<PublicEntryView> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "PublicEntryCard payload must be an object" };
  }
  const {
    entry_id: entryId,
    title,
    scene,
    display_status: displayStatus,
    pending_fields: pendingFields,
    source_url: sourceUrl,
  } = raw;

  if (typeof entryId !== "string" || !isEntryId(entryId)) {
    return { ok: false, reason: "Invalid entry_id UUID" };
  }
  if (typeof title !== "string" || title.length === 0) {
    return { ok: false, reason: "Invalid title" };
  }
  if (typeof scene !== "string" || !isSceneCode(scene)) {
    return { ok: false, reason: "Invalid scene code" };
  }
  if (typeof sourceUrl !== "string" || sourceUrl.length === 0) {
    return { ok: false, reason: "Invalid source_url" };
  }
  if (!Array.isArray(pendingFields) || !pendingFields.every((x) => typeof x === "string")) {
    return { ok: false, reason: "pending_fields must be a string array" };
  }

  const confirmedTime = readOptionalString(raw, "confirmed_time");
  if (!confirmedTime.ok) return confirmedTime;
  const confirmedLocation = readOptionalString(raw, "confirmed_location");
  if (!confirmedLocation.ok) return confirmedLocation;
  const pendingNotice = readOptionalString(raw, "pending_notice");
  if (!pendingNotice.ok) return pendingNotice;
  const publishedAt = readOptionalString(raw, "published_at");
  if (!publishedAt.ok) return publishedAt;
  const validUntil = readOptionalString(raw, "valid_until");
  if (!validUntil.ok) return validUntil;

  if (displayStatus === "pending_change") {
    if (pendingFields.includes("location") && confirmedLocation.value !== null) {
      return {
        ok: false,
        reason: "BR-09 violation: confirmed_location must be null when location is pending",
      };
    }
    return {
      ok: true,
      value: {
        kind: "pending_change",
        entryId,
        title,
        scene,
        confirmedTime: confirmedTime.value,
        pendingFields,
        pendingNotice: pendingNotice.value ?? "公告有更新，部分信息待核实",
        sourceUrl,
        publishedAt: publishedAt.value,
        validUntil: validUntil.value,
      },
    };
  }

  if (displayStatus === "published") {
    return {
      ok: true,
      value: {
        kind: "published",
        entryId,
        title,
        scene,
        confirmedTime: confirmedTime.value,
        confirmedLocation: confirmedLocation.value,
        sourceUrl,
        publishedAt: publishedAt.value,
        validUntil: validUntil.value,
      },
    };
  }

  return { ok: false, reason: "Invalid display_status" };
}

export async function fetchPublicEntries(
  options: {
    readonly fetcher?: typeof fetch;
    readonly signal?: AbortSignal;
  } = {},
): Promise<ParseResult<readonly PublicEntryView[]>> {
  const fetcher = options.fetcher ?? fetch;
  const init: RequestInit =
    options.signal !== undefined
      ? { credentials: "include", headers: { Accept: "application/json" }, signal: options.signal }
      : { credentials: "include", headers: { Accept: "application/json" } };
  const response = await fetcher("/api/v1/public/entries", init);
  if (!response.ok) {
    return { ok: false, reason: `HTTP ${response.status}` };
  }
  const json: unknown = await response.json();
  if (!Array.isArray(json)) {
    return { ok: false, reason: "Expected array from /api/v1/public/entries" };
  }
  const cards: PublicEntryView[] = [];
  for (const item of json) {
    const parsed = parsePublicEntryCard(item);
    if (!parsed.ok) {
      return parsed;
    }
    cards.push(parsed.value);
  }
  return { ok: true, value: cards };
}
