import {
  type FetchOptions,
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstString,
  readHttpErrorMessage,
} from "./guards";

export interface EventCreatePayload {
  readonly title: string;
  readonly event_type: "lecture" | "competition" | "club" | "notice";
  readonly starts_at: string;
  readonly valid_until: string;
  readonly location_text: string;
  readonly body_text: string;
  readonly source_url?: string | undefined;
  readonly registration_url?: string | undefined;
}

export interface PublishedEventItem {
  readonly eventId: string;
  readonly knowledgeEntryId: string;
  readonly title: string;
  readonly eventType: string;
  readonly startsAt: string;
  readonly validUntil: string;
  readonly locationText: string;
  readonly sourceUrl: string;
}

export function parsePublishedEvent(raw: unknown): ParseResult<PublishedEventItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "Event payload must be an object" };
  }
  const eventId = pickFirstString(raw, ["event_id", "id"]);
  const knowledgeEntryId = pickFirstString(raw, ["knowledge_entry_id"]);
  const title = pickFirstString(raw, ["title"]);
  const eventType = pickFirstString(raw, ["event_type"]) ?? "lecture";
  const startsAt = pickFirstString(raw, ["starts_at"]);
  const validUntil = pickFirstString(raw, ["valid_until"]);
  const locationText = pickFirstString(raw, ["location_text"]);
  const sourceUrl = pickFirstString(raw, ["source_url"]) ?? "";
  if (!eventId || !knowledgeEntryId || !title || !startsAt || !validUntil || !locationText) {
    return { ok: false, reason: "Incomplete EventDetail payload" };
  }
  return {
    ok: true,
    value: {
      eventId,
      knowledgeEntryId,
      title,
      eventType,
      startsAt,
      validUntil,
      locationText,
      sourceUrl,
    },
  };
}

export async function createCampusEvent(
  payload: EventCreatePayload,
  options: FetchOptions = {},
): Promise<ParseResult<PublishedEventItem>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/events",
    buildRequestInit({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: options.signal,
    }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const raw: unknown = await response.json();
  return parsePublishedEvent(raw);
}
