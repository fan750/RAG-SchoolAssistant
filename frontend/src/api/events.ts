import { type FetchOptions, type ParseResult, type Parser, p, requestJson } from "./guards";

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

export const parsePublishedEvent: Parser<PublishedEventItem> = p.object("PublishedEvent", {
  eventId: p.pickReqStr(["event_id", "id"]),
  knowledgeEntryId: p.pickReqStr(["knowledge_entry_id"]),
  title: p.pickReqStr(["title"]),
  eventType: p.pickReqStr(["event_type"], "lecture"),
  startsAt: p.pickReqStr(["starts_at"]),
  validUntil: p.pickReqStr(["valid_until"]),
  locationText: p.pickReqStr(["location_text"]),
  sourceUrl: p.pickReqStr(["source_url"], ""),
});

export function createCampusEvent(
  payload: EventCreatePayload,
  options: FetchOptions = {},
): Promise<ParseResult<PublishedEventItem>> {
  return requestJson("/api/v1/events", parsePublishedEvent, {
    ...options,
    method: "POST",
    jsonBody: payload,
  });
}
