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
  fail,
  isRecord,
  ok,
  pickFirstString,
  readBoolean,
  readHttpErrorMessage,
  readOptionalString,
  requestJson,
} from "./guards";

export type TongjiLoginSite = "jw" | "canvas" | "space" | "all";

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
  return typeof value === "string" && (TONGJI_LOGIN_PHASES as readonly string[]).includes(value);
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

function parseSitesRecord(raw: unknown): Readonly<Record<string, string>> {
  if (!isRecord(raw)) return {};
  const out: Record<string, string> = {};
  for (const [key, val] of Object.entries(raw)) {
    if (typeof val === "string") out[key] = val;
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

function readAuthBase(raw: Record<string, unknown>): ParseResult<{
  readonly appAuthenticated: boolean;
  readonly cliInstalled: boolean;
  readonly cliBundled: boolean;
  readonly user: UserProfile | null;
  readonly sitesRecord: Readonly<Record<string, string>>;
}> {
  const appAuth = readBoolean(raw, "app_authenticated");
  if (!appAuth.ok) return appAuth;
  const cliInstalled = readBoolean(raw, "cli_installed", false);
  if (!cliInstalled.ok) return cliInstalled;
  const cliBundled = readBoolean(raw, "cli_bundled", cliInstalled.value);
  if (!cliBundled.ok) return cliBundled;
  let user: UserProfile | null = null;
  if (raw["user"] !== undefined && raw["user"] !== null) {
    const parsed = parseUserProfile(raw["user"]);
    if (!parsed.ok) return parsed;
    user = parsed.value;
  }
  return ok({
    appAuthenticated: appAuth.value,
    cliInstalled: cliInstalled.value,
    cliBundled: cliBundled.value,
    user,
    sitesRecord: parseSitesRecord(raw["sites"]),
  });
}

export function parseTongjiAuthStatus(raw: unknown): ParseResult<TongjiAuthStatus> {
  if (!isRecord(raw)) return fail("Tongji auth status payload must be an object");
  const base = readAuthBase(raw);
  if (!base.ok) return base;
  return ok({
    appAuthenticated: base.value.appAuthenticated,
    user: base.value.user,
    cliInstalled: base.value.cliInstalled,
    cliBundled: base.value.cliBundled,
    sites: toTongjiSiteStatuses(base.value.sitesRecord),
    checkedAt: pickFirstString(raw, ["checked_at"]) ?? new Date().toISOString(),
  });
}

export function parseTongjiLoginProgress(
  raw: unknown,
  httpStatus?: number,
): ApiResult<TongjiLoginProgress> {
  const withStatus = (reason: string): ApiResult<TongjiLoginProgress> => ({
    ok: false,
    reason,
    status: httpStatus,
  });
  if (!isRecord(raw)) return withStatus("Tongji login progress payload must be an object");

  if (raw["phase"] === undefined && typeof raw["app_authenticated"] === "boolean") {
    const legacy = parseTongjiAuthStatus(raw);
    if (!legacy.ok) return withStatus(legacy.reason);
    const v = legacy.value;
    return {
      ok: true,
      status: httpStatus,
      value: {
        flowId: "legacy-sync",
        phase: v.appAuthenticated ? "authenticated" : "failed",
        message: v.appAuthenticated
          ? "已完成同济统一身份认证，正在自动同步课表与 Canvas 数据。"
          : "同济统一身份认证未完成，请重试。",
        startedAt: v.checkedAt,
        updatedAt: v.checkedAt,
        appAuthenticated: v.appAuthenticated,
        user: v.user,
        cliInstalled: v.cliInstalled,
        cliBundled: v.cliBundled,
        sites: { jw: v.sites.jw, canvas: v.sites.canvas, space: v.sites.space, card: v.sites.card },
      },
    };
  }

  const rawPhase = raw["phase"];
  if (!isTongjiLoginPhase(rawPhase)) return withStatus("Invalid Tongji login phase");
  for (const key of ["flow_id", "message", "updated_at"] as const) {
    if (raw[key] !== undefined && typeof raw[key] !== "string") {
      return withStatus(`Field "${key}" must be a string`);
    }
  }
  const startedAt = readOptionalString(raw, "started_at");
  if (!startedAt.ok) return withStatus(startedAt.reason);
  const base = readAuthBase(raw);
  if (!base.ok) return withStatus(base.reason);

  const rawUpdated = raw["updated_at"];
  return {
    ok: true,
    status: httpStatus,
    value: {
      flowId: typeof raw["flow_id"] === "string" ? raw["flow_id"] : "",
      phase: rawPhase,
      message: typeof raw["message"] === "string" ? raw["message"] : "",
      startedAt: startedAt.value,
      updatedAt:
        typeof rawUpdated === "string" && rawUpdated.length > 0
          ? rawUpdated
          : new Date().toISOString(),
      appAuthenticated: base.value.appAuthenticated,
      user: base.value.user,
      cliInstalled: base.value.cliInstalled,
      cliBundled: base.value.cliBundled,
      sites: base.value.sitesRecord,
    },
  };
}

async function requestLoginProgress(
  url: string,
  options: FetchOptions & { readonly method?: string; readonly jsonBody?: unknown } = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  const fetcher = options.fetcher ?? fetch;
  const init =
    options.jsonBody !== undefined
      ? buildRequestInit({
          method: options.method ?? "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(options.jsonBody),
          signal: options.signal,
        })
      : buildRequestInit({ method: options.method ?? "GET", signal: options.signal });
  const response = await fetcher(url, init);
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response), status: response.status };
  }
  return parseTongjiLoginProgress(await response.json(), response.status);
}

function buildLoginBody(site: TongjiLoginSite, interactive: boolean, displayName?: string): Record<string, unknown> {
  const body: Record<string, unknown> = { site, interactive };
  if (displayName !== undefined && displayName.trim().length > 0) {
    body["display_name"] = displayName.trim();
  }
  return body;
}

export function startTongjiLoginSession(
  site: TongjiLoginSite = "all",
  displayName?: string,
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  return requestLoginProgress("/api/v1/auth/tongji/login/start", {
    ...options,
    method: "POST",
    jsonBody: buildLoginBody(site, true, displayName),
  });
}

export function fetchTongjiLoginProgress(
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  return requestLoginProgress("/api/v1/auth/tongji/login/progress", options);
}

export function cancelTongjiLoginSession(
  options: FetchOptions = {},
): Promise<ApiResult<TongjiLoginProgress>> {
  return requestLoginProgress("/api/v1/auth/tongji/login/cancel", { ...options, method: "POST" });
}

export function fetchTongjiAuthStatus(
  options: FetchOptions & {
    readonly probe?: boolean | undefined;
    readonly force?: boolean | undefined;
    readonly autoRestore?: boolean | undefined;
  } = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const qs = new URLSearchParams({ probe: options.probe === true ? "true" : "false" });
  if (options.force === true) qs.set("force", "true");
  if (options.autoRestore === true) qs.set("auto_restore", "true");
  return requestJson(`/api/v1/auth/tongji/status?${qs.toString()}`, parseTongjiAuthStatus, options);
}

export function loginWithTongjiIam(
  payload: {
    readonly site?: TongjiLoginSite | undefined;
    readonly interactive?: boolean | undefined;
    readonly displayName?: string | undefined;
  } = {},
  options: FetchOptions = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  return requestJson("/api/v1/auth/tongji/login", parseTongjiAuthStatus, {
    ...options,
    method: "POST",
    jsonBody: buildLoginBody(payload.site ?? "all", payload.interactive ?? true, payload.displayName),
  });
}

export async function loginWithMockSso(
  code: string,
  options: FetchOptions = {},
): Promise<ParseResult<TongjiAuthStatus>> {
  const fetcher = options.fetcher ?? fetch;
  const res = await fetcher(
    `/api/v1/auth/callback?code=${encodeURIComponent(code)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!res.ok && res.status !== 302) return fail(await readHttpErrorMessage(res));
  return fetchTongjiAuthStatus({ ...options, probe: false });
}

export async function logoutSession(options: FetchOptions = {}): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const res = await fetcher("/api/v1/auth/logout", buildRequestInit({ method: "POST", signal: options.signal }));
  if (!res.ok && res.status !== 204 && res.status !== 401) return fail(await readHttpErrorMessage(res));
  return ok(null);
}
