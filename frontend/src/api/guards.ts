import type { CampusServiceEnvelope, CampusServiceStatus } from "../types/domain";

export type ParseResult<T> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly reason: string };

export type Parser<T> = (raw: unknown) => ParseResult<T>;
export type FieldReader<T> = (obj: Record<string, unknown>) => ParseResult<T>;

export function ok<T>(value: T): ParseResult<T> {
  return { ok: true, value };
}

export function fail(reason: string): ParseResult<never> {
  return { ok: false, reason };
}

export function clampInt(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, Math.round(value)));
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function readOptionalString(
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

export function readRequiredString(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<string> {
  const raw = obj[key];
  if (typeof raw === "string" && raw.length > 0) {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a non-empty string` };
}

export function readOptionalNumber(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<number | null> {
  const raw = obj[key];
  if (raw === undefined || raw === null) {
    return { ok: true, value: null };
  }
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be number or null` };
}

export function readBoolean(
  obj: Record<string, unknown>,
  key: string,
  fallback?: boolean,
): ParseResult<boolean> {
  const raw = obj[key];
  if (typeof raw === "boolean") {
    return { ok: true, value: raw };
  }
  if (raw === undefined && fallback !== undefined) {
    return { ok: true, value: fallback };
  }
  return { ok: false, reason: `Field "${key}" must be boolean` };
}

export function readStringArray(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<readonly string[]> {
  const raw = obj[key];
  if (raw === undefined || raw === null) {
    return { ok: true, value: [] };
  }
  if (!Array.isArray(raw)) {
    return { ok: false, reason: `Field "${key}" must be a string array` };
  }
  const result: string[] = [];
  for (const item of raw) {
    if (typeof item !== "string") {
      return { ok: false, reason: `Field "${key}" contains non-string element` };
    }
    result.push(item);
  }
  return { ok: true, value: result };
}

export function pickFirstString(
  obj: Record<string, unknown>,
  keys: readonly string[],
): string | null {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === "string" && val.trim().length > 0) {
      return val.trim();
    }
    if (typeof val === "number" && Number.isFinite(val)) {
      return String(val);
    }
  }
  return null;
}

export function pickFirstNumber(
  obj: Record<string, unknown>,
  keys: readonly string[],
): number | null {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === "number" && Number.isFinite(val)) {
      return val;
    }
    if (typeof val === "string" && val.trim().length > 0) {
      const parsed = Number(val.trim());
      if (Number.isFinite(parsed)) {
        return parsed;
      }
    }
  }
  return null;
}

export function summarizeUnknownText(value: unknown, fallback = "暂无公开说明"): string {
  if (typeof value === "string") {
    const trimmed = value.trim();
    return trimmed.length > 0 ? trimmed : fallback;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  if (Array.isArray(value)) {
    const parts = value
      .slice(0, 3)
      .map((item) => summarizeUnknownText(item, ""))
      .filter((text) => text.length > 0);
    return parts.length > 0 ? parts.join(" · ") : fallback;
  }
  if (isRecord(value)) {
    const preferred = pickFirstString(value, [
      "summary",
      "label",
      "text",
      "hours",
      "open_hours",
      "schedule",
      "guide",
      "message",
      "detail",
      "notice",
      "hint",
      "title",
      "name",
    ]);
    if (preferred !== null) {
      return preferred;
    }
    if (value["data"] !== undefined) {
      return summarizeUnknownText(value["data"], fallback);
    }
    if (value["items"] !== undefined) {
      return summarizeUnknownText(value["items"], fallback);
    }
    const compactPairs: string[] = [];
    for (const [k, v] of Object.entries(value)) {
      if (k === "status" || k === "source" || k === "fetched_at") {
        continue;
      }
      if (typeof v === "string" && v.trim().length > 0) {
        compactPairs.push(v.trim());
      } else if (typeof v === "number" && Number.isFinite(v)) {
        compactPairs.push(`${k}: ${v}`);
      }
      if (compactPairs.length >= 2) {
        break;
      }
    }
    if (compactPairs.length > 0) {
      return compactPairs.join(" · ");
    }
  }
  return fallback;
}

export async function readHttpErrorMessage(response: Response): Promise<string> {
  try {
    const payload: unknown = await response.json();
    if (isRecord(payload)) {
      const message = pickFirstString(payload, ["message", "detail"]);
      if (message !== null) {
        return message;
      }
    }
  } catch {
    // Ignore non-JSON error responses.
  }
  return `请求失败 (HTTP ${response.status})`;
}

export interface FetchOptions {
  readonly fetcher?: typeof fetch;
  readonly signal?: AbortSignal;
}

export function buildRequestInit(
  init: {
    readonly method?: string;
    readonly headers?: Record<string, string>;
    readonly body?: string;
    readonly signal?: AbortSignal | undefined;
  },
): RequestInit {
  const base: RequestInit = {
    credentials: "include",
    method: init.method ?? "GET",
    headers: {
      Accept: "application/json",
      ...(init.headers ?? {}),
    },
  };
  if (init.body !== undefined) {
    base.body = init.body;
  }
  if (init.signal !== undefined) {
    base.signal = init.signal;
  }
  return base;
}

export function pickFirstBoolean(
  obj: Record<string, unknown>,
  keys: readonly string[],
): boolean | null {
  for (const key of keys) {
    const val = obj[key];
    if (typeof val === "boolean") {
      return val;
    }
  }
  return null;
}

export function parseList<T>(
  raw: unknown,
  parseItem: (item: unknown, index: number) => ParseResult<T>,
  label = "list",
): ParseResult<readonly T[]> {
  if (!Array.isArray(raw)) {
    return { ok: false, reason: `Expected array for ${label}` };
  }
  const items: T[] = [];
  for (let i = 0; i < raw.length; i += 1) {
    const parsed = parseItem(raw[i], i);
    if (!parsed.ok) {
      return parsed;
    }
    items.push(parsed.value);
  }
  return { ok: true, value: items };
}

export async function requestJson<T>(
  url: string,
  parse: (raw: unknown) => ParseResult<T>,
  options: FetchOptions & {
    readonly method?: string;
    readonly jsonBody?: unknown;
  } = {},
): Promise<ParseResult<T>> {
  const fetcher = options.fetcher ?? fetch;
  const init =
    options.jsonBody !== undefined
      ? buildRequestInit({
          method: options.method ?? "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(options.jsonBody),
          signal: options.signal,
        })
      : buildRequestInit({
          method: options.method ?? "GET",
          signal: options.signal,
        });
  const response = await fetcher(url, init);
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  let raw: unknown;
  try {
    raw = await response.json();
  } catch {
    return { ok: false, reason: "接口返回了非 JSON 响应" };
  }
  return parse(raw);
}

export async function requestVoid(
  url: string,
  options: FetchOptions & {
    readonly method?: string;
    readonly jsonBody?: unknown;
  } = {},
): Promise<ParseResult<null>> {
  const fetcher = options.fetcher ?? fetch;
  const init =
    options.jsonBody !== undefined
      ? buildRequestInit({
          method: options.method ?? "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(options.jsonBody),
          signal: options.signal,
        })
      : buildRequestInit({
          method: options.method ?? "POST",
          signal: options.signal,
        });
  const response = await fetcher(url, init);
  return response.ok ? ok(null) : fail(await readHttpErrorMessage(response));
}

export interface NumBounds {
  readonly min?: number | undefined;
  readonly max?: number | undefined;
  readonly int?: boolean | undefined;
  readonly fallback?: number | undefined;
}

function checkNum(raw: unknown, key: string, bounds?: NumBounds): ParseResult<number> {
  if (raw === undefined && bounds?.fallback !== undefined) {
    return ok(bounds.fallback);
  }
  if (typeof raw !== "number" || !Number.isFinite(raw)) {
    return fail(`Field "${key}" must be a finite number`);
  }
  if (bounds?.int && !Number.isInteger(raw)) {
    return fail(`Field "${key}" must be an integer`);
  }
  if (bounds?.min !== undefined && raw < bounds.min) {
    return fail(`Field "${key}" must be >= ${bounds.min}`);
  }
  if (bounds?.max !== undefined && raw > bounds.max) {
    return fail(`Field "${key}" must be <= ${bounds.max}`);
  }
  return ok(raw);
}

type ShapeValue<R> = R extends FieldReader<infer T> ? T : never;
type ObjectFromShape<S extends Record<string, FieldReader<unknown>>> = {
  readonly [K in keyof S]: ShapeValue<S[K]>;
};

export const p = {
  reqStr:
    (key: string): FieldReader<string> =>
    (obj) =>
      readRequiredString(obj, key),

  str:
    (key: string, fallback?: string): FieldReader<string> =>
    (obj) => {
      const raw = obj[key];
      if (typeof raw === "string") return ok(raw);
      if ((raw === undefined || raw === null) && fallback !== undefined) return ok(fallback);
      return fail(`Field "${key}" must be string`);
    },

  optStr:
    (key: string): FieldReader<string | null> =>
    (obj) =>
      readOptionalString(obj, key),

  num:
    (key: string, bounds?: NumBounds): FieldReader<number> =>
    (obj) =>
      checkNum(obj[key], key, bounds),

  optNum:
    (key: string, bounds?: Omit<NumBounds, "fallback">): FieldReader<number | null> =>
    (obj) => {
      const raw = obj[key];
      if (raw === undefined || raw === null) return ok(null);
      return checkNum(raw, key, bounds);
    },

  bool:
    (key: string, fallback?: boolean): FieldReader<boolean> =>
    (obj) =>
      readBoolean(obj, key, fallback),

  enumOf:
    <const V extends readonly string[]>(
      key: string,
      values: V,
      fallback?: V[number],
    ): FieldReader<V[number]> =>
    (obj) => {
      const raw = obj[key];
      if (typeof raw === "string" && (values as readonly string[]).includes(raw)) {
        return ok(raw as V[number]);
      }
      if ((raw === undefined || raw === null) && fallback !== undefined) return ok(fallback);
      return fail(`Field "${key}" is not an allowed enum value`);
    },

  optEnumOf:
    <const V extends readonly string[]>(
      key: string,
      values: V,
    ): FieldReader<V[number] | null> =>
    (obj) => {
      const raw = obj[key];
      if (raw === undefined || raw === null) return ok(null);
      if (typeof raw === "string" && (values as readonly string[]).includes(raw)) {
        return ok(raw as V[number]);
      }
      return fail(`Field "${key}" is not an allowed enum value`);
    },

  guarded:
    <T extends string>(
      key: string,
      guard: (v: string) => v is T,
      label = key,
    ): FieldReader<T> =>
    (obj) => {
      const raw = obj[key];
      return typeof raw === "string" && guard(raw) ? ok(raw) : fail(`Invalid ${label}`);
    },

  optGuarded:
    <T extends string>(
      key: string,
      guard: (v: string) => v is T,
      label = key,
    ): FieldReader<T | null> =>
    (obj) => {
      const raw = obj[key];
      if (raw === undefined || raw === null) return ok(null);
      return typeof raw === "string" && guard(raw) ? ok(raw) : fail(`Invalid ${label}`);
    },

  asParser:
    <T extends string>(guard: (v: string) => v is T, label: string): Parser<T> =>
    (raw) =>
      typeof raw === "string" && guard(raw) ? ok(raw) : fail(`Invalid ${label}`),

  strList:
    (key: string): FieldReader<readonly string[]> =>
    (obj) =>
      readStringArray(obj, key),

  numList:
    (key: string): FieldReader<readonly number[]> =>
    (obj) => {
      const raw = obj[key];
      if (!Array.isArray(raw)) return fail(`Field "${key}" must be an array of numbers`);
      const out: number[] = [];
      for (const item of raw) {
        if (typeof item !== "number" || !Number.isFinite(item)) {
          return fail(`Field "${key}" contains a non-finite number`);
        }
        out.push(item);
      }
      return ok(out);
    },

  list:
    <T>(key: string, itemParser: Parser<T>, minLen = 0): FieldReader<readonly T[]> =>
    (obj) => {
      const res = parseList(obj[key], (item) => itemParser(item), key);
      if (!res.ok) return res;
      if (res.value.length < minLen) return fail(`Field "${key}" must have >= ${minLen} items`);
      return res;
    },

  optList:
    <T>(key: string, itemParser: Parser<T>): FieldReader<readonly T[]> =>
    (obj) => {
      const raw = obj[key];
      if (raw === undefined || raw === null) return ok([]);
      return parseList(raw, (item) => itemParser(item), key);
    },

  field:
    <T>(key: string, parser: Parser<T>): FieldReader<T> =>
    (obj) =>
      parser(obj[key]),

  optField:
    <T>(key: string, parser: Parser<T>): FieldReader<T | null> =>
    (obj) => {
      const raw = obj[key];
      return raw === undefined || raw === null ? ok(null) : parser(raw);
    },

  pickStr:
    (keys: readonly string[], fallback?: string): FieldReader<string | null> =>
    (obj) =>
      ok(pickFirstString(obj, keys) ?? fallback ?? null),

  pickReqStr:
    (keys: readonly string[], fallback?: string): FieldReader<string> =>
    (obj) => {
      const val = pickFirstString(obj, keys) ?? fallback;
      return val !== undefined ? ok(val) : fail(`Missing required string: ${keys.join("|")}`);
    },

  pickNum:
    (keys: readonly string[]): FieldReader<number | null> =>
    (obj) =>
      ok(pickFirstNumber(obj, keys)),

  pickReqNum:
    (keys: readonly string[], fallback?: number): FieldReader<number> =>
    (obj) => {
      const val = pickFirstNumber(obj, keys) ?? fallback;
      return val !== undefined ? ok(val) : fail(`Missing required number: ${keys.join("|")}`);
    },

  custom: <T>(fn: FieldReader<T>): FieldReader<T> => fn,

  object:
    <S extends Record<string, FieldReader<unknown>>>(
      name: string,
      shape: S,
    ): Parser<ObjectFromShape<S>> =>
    (raw) => {
      if (!isRecord(raw)) return fail(`${name} payload must be an object`);
      const result: Record<string, unknown> = {};
      for (const [fieldName, reader] of Object.entries(shape)) {
        const parsed = reader(raw);
        if (!parsed.ok) return parsed;
        result[fieldName] = parsed.value;
      }
      return ok(result as ObjectFromShape<S>);
    },

  refine:
    <T>(parser: Parser<T>, predicate: (value: T) => boolean, reason: string): Parser<T> =>
    (raw) => {
      const res = parser(raw);
      if (!res.ok) return res;
      return predicate(res.value) ? res : fail(reason);
    },
};

export function unwrapRecordArray(
  raw: unknown,
  candidateKeys: readonly string[],
): readonly Record<string, unknown>[] {
  if (Array.isArray(raw)) return raw.filter(isRecord);
  if (isRecord(raw)) {
    for (const key of candidateKeys) {
      const nested = raw[key];
      if (Array.isArray(nested)) return nested.filter(isRecord);
      if (isRecord(nested) && Array.isArray(nested["items"])) {
        return nested["items"].filter(isRecord);
      }
    }
  }
  return [];
}

export function lenientList<T>(
  raw: unknown,
  candidateKeys: readonly string[],
  mapRow: (row: Record<string, unknown>, index: number) => T | null,
): readonly T[] {
  const out: T[] = [];
  const rows = unwrapRecordArray(raw, candidateKeys);
  for (let i = 0; i < rows.length; i += 1) {
    const row = rows[i];
    if (!row) continue;
    const mapped = mapRow(row, i);
    if (mapped !== null) out.push(mapped);
  }
  return out;
}

const CAMPUS_SERVICE_STATUSES = [
  "ok",
  "login_required",
  "partial",
  "unavailable",
  "unverified",
] as const satisfies readonly CampusServiceStatus[];

export function isCampusServiceStatus(value: unknown): value is CampusServiceStatus {
  return (
    typeof value === "string" && (CAMPUS_SERVICE_STATUSES as readonly string[]).includes(value)
  );
}

export function parseCampusEnvelope<T>(
  raw: unknown,
  parseData: (dataRaw: unknown) => ParseResult<T>,
  defaultPortalUrl = "https://1.tongji.edu.cn/workbench",
): ParseResult<CampusServiceEnvelope<T>> {
  if (!isRecord(raw)) return fail("Campus service envelope must be an object");
  const statusRaw = raw["status"];
  if (!isCampusServiceStatus(statusRaw)) {
    return fail(`Invalid campus service status: ${String(statusRaw)}`);
  }
  const fetchedAt = pickFirstString(raw, ["fetched_at"]) ?? new Date().toISOString();
  const officialPortalUrl = pickFirstString(raw, ["official_portal_url"]) ?? defaultPortalUrl;
  const noticeRes = readOptionalString(raw, "notice");
  if (!noticeRes.ok) return noticeRes;
  const notice = noticeRes.value;
  const rawData = raw["data"];
  if (rawData === undefined || rawData === null) {
    return ok({ status: statusRaw, fetchedAt, officialPortalUrl, data: null, notice });
  }
  const parsedData = parseData(rawData);
  if (!parsedData.ok) return parsedData;
  return ok({ status: statusRaw, fetchedAt, officialPortalUrl, data: parsedData.value, notice });
}

export async function fetchCampusEnvelope<T>(
  url: string,
  parseData: (raw: unknown) => ParseResult<T>,
  options: FetchOptions & {
    readonly defaultPortalUrl?: string | undefined;
    readonly loginNotice?: string | undefined;
  } = {},
): Promise<ParseResult<CampusServiceEnvelope<T>>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(url, buildRequestInit({ signal: options.signal }));
  const defaultPortalUrl = options.defaultPortalUrl ?? "https://1.tongji.edu.cn/workbench";
  if (response.status === 401) {
    return ok({
      status: "login_required",
      fetchedAt: new Date().toISOString(),
      officialPortalUrl: defaultPortalUrl,
      data: null,
      notice: options.loginNotice ?? "请先完成同济统一身份认证登录后查看个人校园服务数据",
    });
  }
  if (!response.ok) return fail(await readHttpErrorMessage(response));
  let raw: unknown;
  try {
    raw = await response.json();
  } catch {
    return fail("接口返回了非 JSON 响应");
  }
  return parseCampusEnvelope(raw, parseData, defaultPortalUrl);
}
