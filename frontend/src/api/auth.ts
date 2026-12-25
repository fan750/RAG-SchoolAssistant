import type { TongjiAuthStatus, TongjiSiteStatuses, UserProfile } from "../types/domain";
import { parseUserProfile } from "./client";
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstString,
  readBoolean,
  readHttpErrorMessage,
} from "./guards";

export type TongjiLoginSite = "jw" | "canvas" | "all";

function parseSiteStatuses(raw: unknown): TongjiSiteStatuses {
  if (!isRecord(raw)) {
    return { jw: "unknown", canvas: "unknown", space: "unknown", card: "unknown" };
  }
  return {
    jw: pickFirstString(raw, ["jw"]) ?? "unknown",
    canvas: pickFirstString(raw, ["canvas"]) ?? "unknown",
    space: pickFirstString(raw, ["space"]) ?? "unknown",
    card: pickFirstString(raw, ["card"]) ?? "unknown",
  };
}

export function parseTongjiAuthStatus(raw: unknown): ParseResult<TongjiAuthStatus> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "Tongji auth status payload must be an object" };
  }
  const appAuthenticated = readBoolean(raw, "app_authenticated");
  if (!appAuthenticated.ok) return appAuthenticated;

  const cliInstalled = readBoolean(raw, "cli_installed", false);
  if (!cliInstalled.ok) return cliInstalled;

  let user: UserProfile | null = null;
  if (raw["user"] !== undefined && raw["user"] !== null) {
    const parsedUser = parseUserProfile(raw["user"]);
    if (!parsedUser.ok) {
      return parsedUser;
    }
    user = parsedUser.value;
  }

  const checkedAt = pickFirstString(raw, ["checked_at"]) ?? new Date().toISOString();

  return {
    ok: true,
    value: {
      appAuthenticated: appAuthenticated.value,
      user,
      cliInstalled: cliInstalled.value,
      sites: parseSiteStatuses(raw["sites"]),
      checkedAt,
    },
  };
}

export async function fetchTongjiAuthStatus(
  options: FetchOptions & {
    readonly probe?: boolean | undefined;
    readonly autoRestore?: boolean | undefined;
  } = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const fetcher = options.fetcher ?? fetch;
  const qs = new URLSearchParams();
  qs.set("probe", options.probe === true ? "true" : "false");
  if (options.autoRestore === true) {
    qs.set("auto_restore", "true");
  }
  const response = await fetcher(
    `/api/v1/auth/tongji/status?${qs.toString()}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseTongjiAuthStatus(json);
}

export async function loginWithTongjiIam(
  payload: {
    readonly site?: TongjiLoginSite | undefined;
    readonly interactive?: boolean | undefined;
    readonly displayName?: string | undefined;
  } = {},
  options: FetchOptions = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const fetcher = options.fetcher ?? fetch;
  const bodyObj: Record<string, unknown> = {
    site: payload.site ?? "all",
    interactive: payload.interactive ?? true,
  };
  if (payload.displayName !== undefined && payload.displayName.trim().length > 0) {
    bodyObj["display_name"] = payload.displayName.trim();
  }
  const response = await fetcher(
    "/api/v1/auth/tongji/login",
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
  return parseTongjiAuthStatus(json);
}

export async function loginWithMockSso(
  code: string,
  options: FetchOptions = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const fetcher = options.fetcher ?? fetch;
  const callbackRes = await fetcher(
    `/api/v1/auth/callback?code=${encodeURIComponent(code)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!callbackRes.ok && callbackRes.status !== 302) {
    return { ok: false, reason: await readHttpErrorMessage(callbackRes) };
  }
  return fetchTongjiAuthStatus({ ...options, probe: false });
}

export async function logoutSession(
  options: FetchOptions = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/auth/logout",
    buildRequestInit({ method: "POST", signal: options.signal }),
  );
  if (!response.ok && response.status !== 204 && response.status !== 401) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  return { ok: true, value: null };
}
