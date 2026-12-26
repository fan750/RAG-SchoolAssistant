export type ParseResult<T> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly reason: string };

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
