const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export type EntryId = string & { readonly __brand: "EntryId" };
export type ConversationId = string & { readonly __brand: "ConversationId" };
export type UserId = string & { readonly __brand: "UserId" };

export function isEntryId(value: string): value is EntryId {
  return UUID_RE.test(value);
}

export function isConversationId(value: string): value is ConversationId {
  return UUID_RE.test(value);
}

export function isUserId(value: string): value is UserId {
  return UUID_RE.test(value);
}

export const ROLE_CODES = [
  "visitor",
  "user",
  "organizer",
  "kb_admin",
  "sys_admin",
] as const;
export type RoleCode = (typeof ROLE_CODES)[number];

export function isRoleCode(value: string): value is RoleCode {
  return ROLE_CODES.some((code) => code === value);
}

export const SCENE_CODES = [
  "lecture",
  "competition",
  "venue",
  "daily",
  "guide",
  "notice",
] as const;
export type SceneCode = (typeof SCENE_CODES)[number];

export function isSceneCode(value: string): value is SceneCode {
  return SCENE_CODES.some((code) => code === value);
}

export interface HealthStatus {
  readonly status: "ok" | "degraded";
  readonly appVersion: string;
  readonly database: "ok" | "degraded";
}

export interface UserProfile {
  readonly userId: UserId;
  readonly displayName: string;
  readonly roles: readonly RoleCode[];
}

export type PublicEntryView =
  | {
      readonly kind: "published";
      readonly entryId: EntryId;
      readonly title: string;
      readonly scene: SceneCode;
      readonly confirmedTime: string | null;
      readonly confirmedLocation: string | null;
      readonly sourceUrl: string;
      readonly publishedAt: string | null;
      readonly validUntil: string | null;
    }
  | {
      readonly kind: "pending_change";
      readonly entryId: EntryId;
      readonly title: string;
      readonly scene: SceneCode;
      readonly confirmedTime: string | null;
      readonly pendingFields: readonly string[];
      readonly pendingNotice: string;
      readonly sourceUrl: string;
      readonly publishedAt: string | null;
      readonly validUntil: string | null;
    };

export interface ConfirmedFact {
  readonly factKey: string;
  readonly statement: string;
}

export interface PendingNotice {
  readonly field: string;
  readonly notice: string;
  readonly sourceUrl: string;
}

export type TurnOutcome =
  | {
      readonly resultType: "complete";
      readonly confirmedFacts: readonly ConfirmedFact[];
    }
  | {
      readonly resultType: "partial_missing";
      readonly confirmedFacts: readonly ConfirmedFact[];
      readonly unconfirmedItems: readonly string[];
    }
  | {
      readonly resultType: "partial_pending_change";
      readonly confirmedFacts: readonly ConfirmedFact[];
      readonly pendingNotices: readonly PendingNotice[];
      readonly unconfirmedItems: readonly string[];
    }
  | {
      readonly resultType: "pending_only";
      readonly pendingNotices: readonly PendingNotice[];
    }
  | {
      readonly resultType: "refused";
      readonly helpEntryUrl: string;
    };

export function formatOutcomeLabel(outcome: TurnOutcome): string {
  switch (outcome.resultType) {
    case "complete":
      return "已完整查证";
    case "partial_missing":
      return "部分事项已查证，其余暂未确认";
    case "partial_pending_change":
      return "部分事项已查证，变更字段待核实";
    case "pending_only":
      return "公告有更新，相关字段待核实";
    case "refused":
      return "暂无有效依据，请通过求助入口咨询";
    default: {
      const _exhaustive: never = outcome;
      return _exhaustive;
    }
  }
}
