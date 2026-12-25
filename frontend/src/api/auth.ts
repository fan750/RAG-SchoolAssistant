import type {
  TongjiAuthStatus as DomainTongjiAuthStatus,
  TongjiSiteStatuses,
  UserProfile,
} from "../types/domain";
import { parseUserProfile } from "./client";
import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstString,
  readBoolean,
  readHttpErrorMessage,
  readOptionalString,
} from "./guards";

export type TongjiLoginSite = "jw" | "canvas" | "all";

export const TONGJI_LOGIN_PHASES = [
  "idle",
  "launching_browser",
  "waiting_user_login",
  "authenticated",
  "failed",
  "cancelled",
] as const;

export type TongjiLoginPhase = (typeof TONGJI_LOGIN_PHASES)[number];

export function isTongjiLoginPhase(value: unknown): value is TongjiLoginPhase {
  return (
    typeof value === "string" &&
    TONGJI_LOGIN_PHASES.some((phase) => phase === value)
  );
}

export interface TongjiAuthStatus extends DomainTongjiAuthStatus {
  readonly cliBundled: boolean;
}

export interface TongjiLoginProgress {
  readonly flowId: string;
  readonly phase: TongjiLoginPhase;
  readonly message: string;
  readonly startedAt: string | null;
  readonly updatedAt: string;
  readonly appAuthenticated: boolean;
  readonly user: UserProfile | null;
  readonly cliInstalled: boolean;
  readonly cliBundled: boolean;
  readonly sites: Readonly<Record<string, string>>;
}

export type ApiResult<T> =
  | { readonly ok: true; readonly value: T; readonly status?: number | undefined }
  | { readonly ok: false; readonly reason: string; readonly status?: number | undefined };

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

function parseSitesRecord(raw: unknown): Readonly<Record<string, string>> {
  if (!isRecord(raw)) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, val] of Object.entries(raw)) {
    if (typeof val === "string") {
      out[key] = val;
    }
  }
  return out;
}

export function toTongjiSiteStatuses(
  sites: Readonly<Record<string, string>>,
  fallback?: TongjiSiteStatuses,
): TongjiSiteStatuses {
  return {
    jw: sites["jw"] ?? fallback?.jw ?? "unknown",
    canvas: sites["canvas"] ?? fallback?.canvas ?? "unknown",
    space: sites["space"] ?? fallback?.space ?? "unknown",
    card: sites["card"] ?? fallback?.card ?? "unknown",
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

  const cliBundled = readBoolean(raw, "cli_bundled", cliInstalled.value);
  if (!cliBundled.ok) return cliBundled;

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
      cliBundled: cliBundled.value,
      sites: parseSiteStatuses(raw["sites"]),
      checkedAt,
    },
  };
}

export function parseTongjiLoginProgress(
  raw: unknown,
  httpStatus?: number,
): ApiResult<TongjiLoginProgress> {
  if (!isRecord(raw)) {
    return {
      ok: false,
      reason: "Tongji login progress payload must be an object",
      status: httpStatus,
    };
  }

  if (raw["phase"] === undefined && typeof raw["app_authenticated"] === "boolean") {
    const legacy = parseTongjiAuthStatus(raw);
    if (!legacy.ok) {
      return { ok: false, reason: legacy.reason, status: httpStatus };
    }
    return {
      ok: true,
      status: httpStatus,
      value: {
        flowId: "legacy-sync",
        phase: legacy.value.appAuthenticated ? "authenticated" : "failed",
        message: legacy.value.appAuthenticated
          ? "已完成同济统一身份认证，正在自动同步课表与 Canvas 数据。"
          : "同济统一身份认证未完成，请重试。",
        startedAt: legacy.value.checkedAt,
        updatedAt: legacy.value.checkedAt,
        appAuthenticated: legacy.value.appAuthenticated,
        user: legacy.value.user,
        cliInstalled: legacy.value.cliInstalled,
        cliBundled: legacy.value.cliBundled,
        sites: {
          jw: legacy.value.sites.jw,
          canvas: legacy.value.sites.canvas,
          space: legacy.value.sites.space,
          card: legacy.value.sites.card,
        },
      },
    };
  }

  const rawPhase = raw["phase"];
  if (!isTongjiLoginPhase(rawPhase)) {
    return { ok: false, reason: "Invalid Tongji login phase", status: httpStatus };
  }

  const rawFlowId = raw["flow_id"];
  if (rawFlowId !== undefined && typeof rawFlowId !== "string") {
    return { ok: false, reason: 'Field "flow_id" must be a string', status: httpStatus };
  }
  const flowId = typeof rawFlowId === "string" ? rawFlowId : "";

  const rawMessage = raw["message"];
  if (rawMessage !== undefined && typeof rawMessage !== "string") {
    return { ok: false, reason: 'Field "message" must be a string', status: httpStatus };
  }
  const message = typeof rawMessage === "string" ? rawMessage : "";

  const startedAt = readOptionalString(raw, "started_at");
  if (!startedAt.ok) {
    return { ok: false, reason: startedAt.reason, status: httpStatus };
  }

  const rawUpdatedAt = raw["updated_at"];
  if (rawUpdatedAt !== undefined && typeof rawUpdatedAt !== "string") {
    return { ok: false, reason: 'Field "updated_at" must be a string', status: httpStatus };
  }
  const updatedAt =
    typeof rawUpdatedAt === "string" && rawUpdatedAt.length > 0
      ? rawUpdatedAt
      : new Date().toISOString();

  const appAuthenticated = readBoolean(raw, "app_authenticated");
  if (!appAuthenticated.ok) {
    return { ok: false, reason: appAuthenticated.reason, status: httpStatus };
  }

  const cliInstalled = readBoolean(raw, "cli_installed", false);
  if (!cliInstalled.ok) {
    return { ok: false, reason: cliInstalled.reason, status: httpStatus };
  }

  const cliBundled = readBoolean(raw, "cli_bundled", cliInstalled.value);
  if (!cliBundled.ok) {
    return { ok: false, reason: cliBundled.reason, status: httpStatus };
  }

  let user: UserProfile | null = null;
  if (raw["user"] !== undefined && raw["user"] !== null) {
    const parsedUser = parseUserProfile(raw["user"]);
    if (!parsedUser.ok) {
      return { ok: false, reason: parsedUser.reason, status: httpStatus };
    }
    user = parsedUser.value;
  }

  return {
    ok: true,
    status: httpStatus,
    value: {
      flowId,
      phase: rawPhase,
      message,
      startedAt: startedAt.value,
      updatedAt,
      appAuthenticated: appAuthenticated.value,
      user,
      cliInstalled: cliInstalled.value,
      cliBundled: cliBundled.value,
      sites: parseSitesRecord(raw["sites"]),
    },
  };
}

export async function startTongjiLoginSession(
  site: TongjiLoginSite = "all",
  displayName?: string,
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  const fetcher = options.fetcher ?? fetch;
  const bodyObj: Record<string, unknown> = {
    site,
    interactive: true,
  };
  if (displayName !== undefined && displayName.trim().length > 0) {
    bodyObj["display_name"] = displayName.trim();
  }
  const response = await fetcher(
    "/api/v1/auth/tongji/login/start",
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bodyObj),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return {
      ok: false,
      reason: await readHttpErrorMessage(response),
      status: response.status,
    };
  }
  const json: unknown = await response.json();
  return parseTongjiLoginProgress(json, response.status);
}

export async function fetchTongjiLoginProgress(
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/auth/tongji/login/progress",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return {
      ok: false,
      reason: await readHttpErrorMessage(response),
      status: response.status,
    };
  }
  const json: unknown = await response.json();
  return parseTongjiLoginProgress(json, response.status);
}

export async function cancelTongjiLoginSession(
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/auth/tongji/login/cancel",
    buildRequestInit({ method: "POST", signal: options.signal }),
  );
  if (!response.ok) {
    return {
      ok: false,
      reason: await readHttpErrorMessage(response),
      status: response.status,
    };
  }
  const json: unknown = await response.json();
  return parseTongjiLoginProgress(json, response.status);
}

export async function fetchTongjiAuthStatus(
  options: FetchOptions & {
    readonly probe?: boolean | undefined;
    readonly force?: boolean | undefined;
    readonly autoRestore?: boolean | undefined;
  } = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const fetcher = options.fetcher ?? fetch;
  const qs = new URLSearchParams();
  qs.set("probe", options.probe === true ? "true" : "false");
  if (options.force === true) {
    qs.set("force", "true");
  }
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
