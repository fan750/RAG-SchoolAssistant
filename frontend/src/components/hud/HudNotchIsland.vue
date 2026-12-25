<script lang="ts">
import {
  type ParseResult,
  isRecord,
  readBoolean,
  readOptionalNumber,
  readOptionalString,
  readStringArray,
} from "../../api/guards";
import type {
  EdgeDockSide,
  NextClassState,
  StudentBoardData,
  StudentClassBanner,
  TodoUrgency,
} from "../../api/studentBoard";
import type { HudAppearance, VitalRingLevel } from "./HudVitalRing.vue";

export type HudSurfaceMode = "notch" | "edge-left" | "edge-right";
export type HudPillShape = "notch" | "island";

export const HOVER_CLOSE_GRACE_MS = 160;
export const STALE_BOARD_THRESHOLD_MS = 20_000;
export const STATE1_PILL_WIDTH = 40;
export const STATE1_PILL_HEIGHT = 196;
export const STATE1_VERTICAL_MAX_CHARS = 7;
export const STATE2_PANEL_WIDTH = 516;
export const STATE2_PANEL_HEIGHT = 452;

const NATIVE_COMPACT_WIDTH = 68;
const NATIVE_COMPACT_HEIGHT = 228;
const NATIVE_EXPANDED_WIDTH = 560;
const NATIVE_EXPANDED_HEIGHT = 528;

export type HudAlertSeverity = "warning" | "critical" | "info" | "ok";

export type HudAlertKind =
  | "pending_change"
  | "deadline"
  | "auth_required"
  | "shuttle"
  | "event_update"
  | "offline";

export type HudPulseCategory =
  | "schedule"
  | "homework"
  | "notice"
  | "life"
  | "community";

export interface HudSnapshotUser {
  readonly userId: string | null;
  readonly displayName: string;
  readonly roles: readonly string[];
}

export interface HudTongjiSites {
  readonly jw: string;
  readonly canvas: string;
  readonly space: string;
  readonly card: string;
}

export interface HudTongjiIamInfo {
  readonly cliInstalled: boolean;
  readonly sites: HudTongjiSites;
  readonly checkedAt: string;
  readonly statusLabel: string;
}

export interface HudSemesterWeekInfo {
  readonly semester: string;
  readonly week: number | null;
  readonly label: string;
  readonly date: string;
}

export interface HudVitalRingItem {
  readonly id: string;
  readonly label: string;
  readonly shortLabel: string;
  readonly level: VitalRingLevel;
  readonly percent: number | null;
  readonly figure: string;
  readonly detail: string;
  readonly subdetail: string;
  readonly officialUrl: string;
}

export interface HudActiveAlertItem {
  readonly id: string;
  readonly kind: HudAlertKind;
  readonly severity: HudAlertSeverity;
  readonly badge: string;
  readonly title: string;
  readonly summary: string;
  readonly commandPreview: string;
  readonly primaryActionLabel: string;
  readonly primaryActionRoute: string;
  readonly secondaryActionLabel: string;
  readonly officialUrl: string;
  readonly createdAt: string;
}

export interface HudPulseItem {
  readonly id: string;
  readonly category: HudPulseCategory;
  readonly title: string;
  readonly subtitle: string;
  readonly statusBadge: string;
  readonly level: VitalRingLevel;
  readonly askPrompt: string;
  readonly officialUrl: string;
}

export interface HudSnapshotData {
  readonly generatedAt: string;
  readonly hostLabel: string;
  readonly appAuthenticated: boolean;
  readonly user: HudSnapshotUser | null;
  readonly tongjiIam: HudTongjiIamInfo;
  readonly semesterWeek: HudSemesterWeekInfo;
  readonly vitalRings: readonly HudVitalRingItem[];
  readonly activeAlerts: readonly HudActiveAlertItem[];
  readonly pulseItems: readonly HudPulseItem[];
}

const VALID_RING_LEVELS: readonly VitalRingLevel[] = [
  "ok",
  "warning",
  "critical",
  "info",
  "idle",
];
const VALID_ALERT_SEVERITIES: readonly HudAlertSeverity[] = [
  "warning",
  "critical",
  "info",
  "ok",
];
const VALID_ALERT_KINDS: readonly HudAlertKind[] = [
  "pending_change",
  "deadline",
  "auth_required",
  "shuttle",
  "event_update",
  "offline",
];
const VALID_PULSE_CATEGORIES: readonly HudPulseCategory[] = [
  "schedule",
  "homework",
  "notice",
  "life",
  "community",
];

export function isHudSurfaceMode(value: unknown): value is HudSurfaceMode {
  return value === "notch" || value === "edge-left" || value === "edge-right";
}

export function isHudPillShape(value: unknown): value is HudPillShape {
  return value === "notch" || value === "island";
}

export function isHudAppearance(value: unknown): value is HudAppearance {
  return value === "dark" || value === "light";
}

export function isNativeDesktopHost(): boolean {
  const win: unknown = typeof window === "undefined" ? null : window;
  return Boolean(isRecord(win) && win["__TONGJI_HUD_DESKTOP__"] === true);
}

export function resolveEdgeDockSide(
  mode: HudSurfaceMode | EdgeDockSide | undefined,
  fallback: EdgeDockSide = "edge-right",
): EdgeDockSide {
  if (mode === "edge-left") {
    return "edge-left";
  }
  if (mode === "edge-right") {
    return "edge-right";
  }
  return fallback;
}

export function resolveClassStateDotColor(state: NextClassState): string {
  switch (state) {
    case "in_progress":
      return "#3ddc84";
    case "upcoming":
      return "#0a84ff";
    case "done_today":
      return "#82aaff";
    case "auth_required":
      return "#ffd23f";
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}

export function resolveState1SpinePercent(banner: StudentClassBanner): number {
  if (banner.state === "in_progress") {
    const clamped = Math.max(0, Math.min(100, Math.round(banner.progressPercent)));
    return Math.max(28, clamped);
  }
  return 55;
}

export function resolveHudGlowStops(
  board: StudentBoardData,
  isStreaming: boolean,
): readonly string[] {
  const classStop = resolveClassStateDotColor(board.currentOrNextClass.state);
  const hasOverdue =
    board.canvasTodos.overdueCount > 0 ||
    board.canvasTodos.items.some((item) => item.urgency === "critical");
  const hasUrgent = board.canvasTodos.items.some((item) => item.urgency === "high");
  const canvasStop = hasOverdue ? "#ff453a" : hasUrgent ? "#ffd23f" : "#6cd8ac";

  if (isStreaming) {
    return ["#82aaff", classStop, canvasStop];
  }
  return [classStop, canvasStop];
}

export function extractStartTimeToken(timeRange: string): string {
  const trimmed = timeRange.trim();
  const match = /^(\d{1,2}:\d{2})/u.exec(trimmed);
  if (match !== null && match[1] !== undefined) {
    return match[1];
  }
  return trimmed;
}

export function formatState1VerticalCourse(banner: StudentClassBanner): string {
  if (banner.state === "auth_required") {
    return "同济统一认证";
  }

  const stripped = banner.courseName
    .trim()
    .replace(/(?:\s*[（(][^（）()]*[）)])+\s*$/u, "")
    .replace(/\s+/gu, "")
    .trim();

  if (
    stripped === "今日已无排课" ||
    (banner.state === "done_today" && stripped.length === 0)
  ) {
    return "今日无排课";
  }
  if (stripped === "点击登录同济认证") {
    return "同济统一认证";
  }
  if (stripped.length > 0) {
    return Array.from(stripped).slice(0, STATE1_VERTICAL_MAX_CHARS).join("");
  }

  switch (banner.state) {
    case "in_progress":
      return "正在上课";
    case "upcoming":
      return "即将上课";
    case "done_today":
      return "今日无排课";
    default: {
      const _exhaustive: never = banner.state;
      return _exhaustive;
    }
  }
}

export function formatState1MicroBadge(banner: StudentClassBanner): string {
  switch (banner.state) {
    case "in_progress":
      return "进行";
    case "upcoming": {
      const token = extractStartTimeToken(banner.timeRange);
      return /^\d{1,2}:\d{2}$/u.test(token) ? token : "待上";
    }
    case "done_today":
      return "结课";
    case "auth_required":
      return "认证";
    default: {
      const _exhaustive: never = banner.state;
      return _exhaustive;
    }
  }
}

export function formatState1CourseLine(banner: StudentClassBanner): string {
  const name = banner.courseName.trim();
  if (name.length > 0) {
    return name;
  }
  switch (banner.state) {
    case "in_progress":
      return "正在上课";
    case "upcoming":
      return "下节课";
    case "done_today":
      return "今日已无排课";
    case "auth_required":
      return "点击登录同济认证";
    default: {
      const _exhaustive: never = banner.state;
      return _exhaustive;
    }
  }
}

export function formatState1DetailLine(banner: StudentClassBanner): string {
  const room = banner.room.trim();
  const timeRange = banner.timeRange.trim();
  const statusLabel = banner.statusLabel.trim();

  switch (banner.state) {
    case "in_progress": {
      if (room.length > 0) {
        return `正在上课 · ${room}`;
      }
      if (timeRange.length > 0) {
        return `正在上课 · ${timeRange}`;
      }
      return "正在上课";
    }
    case "upcoming": {
      const startToken = extractStartTimeToken(timeRange);
      if (startToken.length > 0 && room.length > 0) {
        return `${startToken} · ${room}`;
      }
      if (room.length > 0) {
        return `下节课 · ${room}`;
      }
      if (startToken.length > 0) {
        return `下节课 · ${startToken}`;
      }
      return statusLabel.length > 0 ? statusLabel : "下节课";
    }
    case "done_today": {
      if (timeRange.length > 0) {
        return timeRange;
      }
      return statusLabel.length > 0 ? statusLabel : "今日排课已结束";
    }
    case "auth_required": {
      return timeRange.length > 0 ? timeRange : "同步课表与 Canvas";
    }
    default: {
      const _exhaustive: never = banner.state;
      return _exhaustive;
    }
  }
}

export function formatState2ClassBanner(banner: StudentClassBanner): string {
  const course = formatState1CourseLine(banner);
  const room = banner.room.trim();
  const startToken = extractStartTimeToken(banner.timeRange);

  switch (banner.state) {
    case "in_progress":
      return room.length > 0
        ? `正在上课：${course} · ${room}`
        : `正在上课：${course}`;
    case "upcoming": {
      const parts = [course];
      if (startToken.length > 0) {
        parts.push(startToken);
      }
      if (room.length > 0) {
        parts.push(room);
      }
      return `下节课：${parts.join(" · ")}`;
    }
    case "done_today":
      return "今日已无排课";
    case "auth_required":
      return "未连接教务与 Canvas";
    default: {
      const _exhaustive: never = banner.state;
      return _exhaustive;
    }
  }
}

function resolveState1BadgeTintClasses(state: NextClassState): string {
  switch (state) {
    case "in_progress":
      return "bg-[#3ddc84]/16 text-[#3ddc84] border border-[#3ddc84]/35";
    case "upcoming":
      return "bg-[#0a84ff]/16 text-[#64a8ff] border border-[#0a84ff]/35";
    case "done_today":
      return "bg-[#82aaff]/14 text-[#82aaff] border border-[#82aaff]/30";
    case "auth_required":
      return "bg-[#ffd23f]/16 text-[#ffd23f] border border-[#ffd23f]/35";
    default: {
      const _exhaustive: never = state;
      return _exhaustive;
    }
  }
}

function parseNativeHoverExpanded(event: Event): boolean | null {
  if (!("detail" in event)) {
    return null;
  }
  const detail: unknown = event.detail;
  if (typeof detail === "boolean") {
    return detail;
  }
  if (isRecord(detail) && typeof detail["expanded"] === "boolean") {
    return detail["expanded"];
  }
  return null;
}

function formatWeekdayLabel(weekday: number): string {
  const names: readonly string[] = [
    "周一",
    "周二",
    "周三",
    "周四",
    "周五",
    "周六",
    "周日",
  ];
  const idx = Math.max(1, Math.min(7, Math.round(weekday))) - 1;
  return names[idx] ?? "周一";
}

function formatWeekdayColumnHeader(weekday: number, compact: boolean): string {
  const full: readonly string[] = [
    "周一",
    "周二",
    "周三",
    "周四",
    "周五",
    "周六",
    "周日",
  ];
  const short: readonly string[] = ["一", "二", "三", "四", "五", "六", "日"];
  const idx = Math.max(1, Math.min(7, Math.round(weekday))) - 1;
  return compact ? (short[idx] ?? "一") : (full[idx] ?? "周一");
}

function formatCardBalanceText(raw: string): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0 || trimmed === "--") {
    return "--";
  }
  if (trimmed.startsWith("¥") || trimmed.startsWith("￥")) {
    return trimmed;
  }
  if (/^-?\d+(\.\d+)?$/u.test(trimmed)) {
    return `¥ ${trimmed}`;
  }
  return trimmed;
}

function formatDormReadout(electricityText: string, waterText: string): string {
  const rawElec = electricityText.trim();
  const rawWater = waterText.trim();
  const elecPart =
    rawElec.length === 0
      ? "电 --"
      : rawElec.startsWith("电")
        ? rawElec
        : `电 ${rawElec}`;
  const waterPart =
    rawWater.length === 0
      ? "水 --"
      : rawWater.startsWith("水")
        ? rawWater
        : `水 ${rawWater}`;
  return `${elecPart} · ${waterPart}`;
}

function resolveUrgencyBadgeClasses(urgency: TodoUrgency): string {
  switch (urgency) {
    case "critical":
      return "bg-[#ff453a]/18 text-[#ff6961] border border-[#ff453a]/35";
    case "high":
      return "bg-[#ffd23f]/16 text-[#ffd23f] border border-[#ffd23f]/35";
    case "medium":
      return "bg-[#0a84ff]/16 text-[#64a8ff] border border-[#0a84ff]/30";
    case "low":
      return "bg-white/[0.06] text-[#98989d] border border-white/[0.08]";
    default: {
      const _exhaustive: never = urgency;
      return _exhaustive;
    }
  }
}

function postWebkitOverlayDragDirect(): boolean {
  const win: unknown = typeof window === "undefined" ? null : window;
  if (!isRecord(win)) {
    return false;
  }
  const webkit = win["webkit"];
  if (!isRecord(webkit)) {
    return false;
  }
  const handlers = webkit["messageHandlers"];
  if (!isRecord(handlers)) {
    return false;
  }
  const tongjiHud = handlers["tongjiHud"];
  if (!isRecord(tongjiHud)) {
    return false;
  }
  const postMessage = tongjiHud["postMessage"];
  if (typeof postMessage !== "function") {
    return false;
  }
  try {
    Reflect.apply(postMessage, tongjiHud, [{ action: "startOverlayDrag" }]);
    return true;
  } catch {
    return false;
  }
}

function hasWebkitHudBridge(): boolean {
  const win: unknown = typeof window === "undefined" ? null : window;
  if (!isRecord(win)) return false;
  const webkit = win["webkit"];
  if (!isRecord(webkit)) return false;
  const handlers = webkit["messageHandlers"];
  if (!isRecord(handlers)) return false;
  const tongjiHud = handlers["tongjiHud"];
  if (!isRecord(tongjiHud)) return false;
  return typeof tongjiHud["postMessage"] === "function";
}

function isVitalRingLevel(value: unknown): value is VitalRingLevel {
  return (
    typeof value === "string" &&
    VALID_RING_LEVELS.some((level) => level === value)
  );
}

function isAlertSeverity(value: unknown): value is HudAlertSeverity {
  return (
    typeof value === "string" &&
    VALID_ALERT_SEVERITIES.some((severity) => severity === value)
  );
}

function parseAlertKind(value: unknown): HudAlertKind | null {
  if (typeof value !== "string" || value.trim().length === 0) {
    return null;
  }
  for (const kind of VALID_ALERT_KINDS) {
    if (kind === value) {
      return kind;
    }
  }
  return "event_update";
}

function parsePulseCategory(value: unknown): HudPulseCategory | null {
  if (typeof value !== "string" || value.trim().length === 0) {
    return null;
  }
  for (const category of VALID_PULSE_CATEGORIES) {
    if (category === value) {
      return category;
    }
  }
  return "notice";
}

function parseVitalRingItem(raw: unknown): ParseResult<HudVitalRingItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "vital_rings item must be an object" };
  }
  const id = readOptionalString(raw, "id");
  if (!id.ok || id.value === null || id.value.trim().length === 0) {
    return { ok: false, reason: "vital_rings item requires non-empty id" };
  }
  const label = readOptionalString(raw, "label");
  if (!label.ok || label.value === null || label.value.trim().length === 0) {
    return { ok: false, reason: "vital_rings item requires non-empty label" };
  }
  const shortLabel = readOptionalString(raw, "short_label");
  if (!shortLabel.ok || shortLabel.value === null || shortLabel.value.trim().length === 0) {
    return { ok: false, reason: "vital_rings item requires non-empty short_label" };
  }
  const rawLevel = raw["level"];
  if (!isVitalRingLevel(rawLevel)) {
    return { ok: false, reason: `Invalid vital_rings level for ${id.value}` };
  }
  const percent = readOptionalNumber(raw, "percent");
  if (!percent.ok) return percent;
  const figure = readOptionalString(raw, "figure");
  if (!figure.ok) return figure;
  const detail = readOptionalString(raw, "detail");
  if (!detail.ok) return detail;
  const subdetail = readOptionalString(raw, "subdetail");
  if (!subdetail.ok) return subdetail;
  const officialUrl = readOptionalString(raw, "official_url");
  if (!officialUrl.ok) return officialUrl;
  return {
    ok: true,
    value: {
      id: id.value,
      label: label.value,
      shortLabel: shortLabel.value,
      level: rawLevel,
      percent: percent.value,
      figure: figure.value ?? "--",
      detail: detail.value ?? "",
      subdetail: subdetail.value ?? "",
      officialUrl: officialUrl.value ?? "",
    },
  };
}

function parseActiveAlertItem(raw: unknown): ParseResult<HudActiveAlertItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "active_alerts item must be an object" };
  }
  const id = readOptionalString(raw, "id");
  if (!id.ok || id.value === null || id.value.trim().length === 0) {
    return { ok: false, reason: "active_alerts item requires non-empty id" };
  }
  const kind = parseAlertKind(raw["kind"]);
  if (kind === null) {
    return { ok: false, reason: "active_alerts item requires valid kind" };
  }
  const rawSeverity = raw["severity"];
  if (!isAlertSeverity(rawSeverity)) {
    return { ok: false, reason: "active_alerts item requires valid severity" };
  }
  const badge = readOptionalString(raw, "badge");
  if (!badge.ok) return badge;
  const title = readOptionalString(raw, "title");
  if (!title.ok || title.value === null || title.value.trim().length === 0) {
    return { ok: false, reason: "active_alerts item requires non-empty title" };
  }
  const summary = readOptionalString(raw, "summary");
  if (!summary.ok) return summary;
  const commandPreview = readOptionalString(raw, "command_preview");
  if (!commandPreview.ok) return commandPreview;
  const primaryActionLabel = readOptionalString(raw, "primary_action_label");
  if (!primaryActionLabel.ok) return primaryActionLabel;
  const primaryActionRoute = readOptionalString(raw, "primary_action_route");
  if (!primaryActionRoute.ok) return primaryActionRoute;
  const secondaryActionLabel = readOptionalString(raw, "secondary_action_label");
  if (!secondaryActionLabel.ok) return secondaryActionLabel;
  const officialUrl = readOptionalString(raw, "official_url");
  if (!officialUrl.ok) return officialUrl;
  const createdAt = readOptionalString(raw, "created_at");
  if (!createdAt.ok) return createdAt;

  return {
    ok: true,
    value: {
      id: id.value,
      kind,
      severity: rawSeverity,
      badge: badge.value ?? "提示",
      title: title.value,
      summary: summary.value ?? "",
      commandPreview: commandPreview.value ?? "",
      primaryActionLabel: primaryActionLabel.value ?? "查看详情",
      primaryActionRoute: primaryActionRoute.value ?? "/workbench",
      secondaryActionLabel: secondaryActionLabel.value ?? "查看官方源",
      officialUrl: officialUrl.value ?? "",
      createdAt: createdAt.value ?? "",
    },
  };
}

function parsePulseItem(raw: unknown): ParseResult<HudPulseItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "pulse_items entry must be an object" };
  }
  const id = readOptionalString(raw, "id");
  if (!id.ok || id.value === null || id.value.trim().length === 0) {
    return { ok: false, reason: "pulse_items entry requires non-empty id" };
  }
  const category = parsePulseCategory(raw["category"]);
  if (category === null) {
    return { ok: false, reason: "pulse_items entry requires valid category" };
  }
  const title = readOptionalString(raw, "title");
  if (!title.ok || title.value === null || title.value.trim().length === 0) {
    return { ok: false, reason: "pulse_items entry requires non-empty title" };
  }
  const subtitle = readOptionalString(raw, "subtitle");
  if (!subtitle.ok) return subtitle;
  const statusBadge = readOptionalString(raw, "status_badge");
  if (!statusBadge.ok) return statusBadge;
  const rawLevel = raw["level"];
  const level: VitalRingLevel = isVitalRingLevel(rawLevel) ? rawLevel : "idle";
  const askPrompt = readOptionalString(raw, "ask_prompt");
  if (!askPrompt.ok) return askPrompt;
  const officialUrl = readOptionalString(raw, "official_url");
  if (!officialUrl.ok) return officialUrl;

  return {
    ok: true,
    value: {
      id: id.value,
      category,
      title: title.value,
      subtitle: subtitle.value ?? "",
      statusBadge: statusBadge.value ?? "",
      level,
      askPrompt: askPrompt.value ?? title.value,
      officialUrl: officialUrl.value ?? "",
    },
  };
}

export function parseHudSnapshot(raw: unknown): ParseResult<HudSnapshotData> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "HUD snapshot payload must be an object" };
  }

  const appAuthenticated = readBoolean(raw, "app_authenticated");
  if (!appAuthenticated.ok) {
    return appAuthenticated;
  }

  const generatedAt = readOptionalString(raw, "generated_at");
  if (!generatedAt.ok) return generatedAt;
  const hostLabel = readOptionalString(raw, "host_label");
  if (!hostLabel.ok) return hostLabel;

  let user: HudSnapshotUser | null = null;
  const rawUser = raw["user"];
  if (rawUser !== null && rawUser !== undefined) {
    if (!isRecord(rawUser)) {
      return { ok: false, reason: 'Field "user" must be an object or null' };
    }
    const displayName = readOptionalString(rawUser, "display_name");
    if (!displayName.ok || displayName.value === null || displayName.value.trim().length === 0) {
      return { ok: false, reason: 'Field "user.display_name" must be non-empty string' };
    }
    const roles = readStringArray(rawUser, "roles");
    if (!roles.ok) return roles;
    const userId = readOptionalString(rawUser, "user_id");
    if (!userId.ok) return userId;
    user = {
      userId: userId.value,
      displayName: displayName.value,
      roles: roles.value,
    };
  }

  const rawIam = raw["tongji_iam"];
  if (!isRecord(rawIam)) {
    return { ok: false, reason: 'Field "tongji_iam" must be an object' };
  }
  const cliInstalled = readBoolean(rawIam, "cli_installed", false);
  if (!cliInstalled.ok) return cliInstalled;
  const rawSites = rawIam["sites"];
  if (!isRecord(rawSites)) {
    return { ok: false, reason: 'Field "tongji_iam.sites" must be an object' };
  }
  const siteJw = readOptionalString(rawSites, "jw");
  if (!siteJw.ok) return siteJw;
  const siteCanvas = readOptionalString(rawSites, "canvas");
  if (!siteCanvas.ok) return siteCanvas;
  const siteSpace = readOptionalString(rawSites, "space");
  if (!siteSpace.ok) return siteSpace;
  const siteCard = readOptionalString(rawSites, "card");
  if (!siteCard.ok) return siteCard;
  const checkedAt = readOptionalString(rawIam, "checked_at");
  if (!checkedAt.ok) return checkedAt;
  const statusLabel = readOptionalString(rawIam, "status_label");
  if (!statusLabel.ok) return statusLabel;

  const rawSemesterWeek = raw["semester_week"];
  if (!isRecord(rawSemesterWeek)) {
    return { ok: false, reason: 'Field "semester_week" must be an object' };
  }
  const semester = readOptionalString(rawSemesterWeek, "semester");
  if (!semester.ok) return semester;
  const week = readOptionalNumber(rawSemesterWeek, "week");
  if (!week.ok) return week;
  const weekLabel = readOptionalString(rawSemesterWeek, "label");
  if (!weekLabel.ok) return weekLabel;
  const weekDate = readOptionalString(rawSemesterWeek, "date");
  if (!weekDate.ok) return weekDate;

  const rawRings = raw["vital_rings"];
  if (!Array.isArray(rawRings)) {
    return { ok: false, reason: 'Field "vital_rings" must be an array' };
  }
  const vitalRings: HudVitalRingItem[] = [];
  for (const item of rawRings) {
    const parsed = parseVitalRingItem(item);
    if (!parsed.ok) return parsed;
    vitalRings.push(parsed.value);
  }

  const activeAlerts: HudActiveAlertItem[] = [];
  const rawAlerts = raw["active_alerts"];
  if (rawAlerts !== undefined && rawAlerts !== null) {
    if (!Array.isArray(rawAlerts)) {
      return { ok: false, reason: 'Field "active_alerts" must be an array' };
    }
    for (const item of rawAlerts) {
      const parsed = parseActiveAlertItem(item);
      if (!parsed.ok) return parsed;
      activeAlerts.push(parsed.value);
    }
  }

  const pulseItems: HudPulseItem[] = [];
  const rawPulse = raw["pulse_items"];
  if (rawPulse !== undefined && rawPulse !== null) {
    if (!Array.isArray(rawPulse)) {
      return { ok: false, reason: 'Field "pulse_items" must be an array' };
    }
    for (const item of rawPulse) {
      const parsed = parsePulseItem(item);
      if (!parsed.ok) return parsed;
      pulseItems.push(parsed.value);
    }
  }

  return {
    ok: true,
    value: {
      generatedAt: generatedAt.value ?? "",
      hostLabel: hostLabel.value ?? "同济校园 HUD · 本机服务",
      appAuthenticated: appAuthenticated.value,
      user,
      tongjiIam: {
        cliInstalled: cliInstalled.value,
        sites: {
          jw: siteJw.value ?? "unknown",
          canvas: siteCanvas.value ?? "unknown",
          space: siteSpace.value ?? "unknown",
          card: siteCard.value ?? "unknown",
        },
        checkedAt: checkedAt.value ?? "",
        statusLabel: statusLabel.value ?? "待连接",
      },
      semesterWeek: {
        semester: semester.value ?? "同济校历",
        week: week.value,
        label: weekLabel.value ?? "同济 HUD",
        date: weekDate.value ?? "",
      },
      vitalRings,
      activeAlerts,
      pulseItems,
    },
  };
}

export function createFallbackHudSnapshot(): HudSnapshotData {
  return {
    generatedAt: "",
    hostLabel: "同济校园 HUD · 离线待机",
    appAuthenticated: false,
    user: null,
    tongjiIam: {
      cliInstalled: false,
      sites: {
        jw: "offline",
        canvas: "offline",
        space: "offline",
        card: "offline",
      },
      checkedAt: "",
      statusLabel: "离线待机",
    },
    semesterWeek: {
      semester: "同济校历",
      week: null,
      label: "离线待机",
      date: "",
    },
    vitalRings: [
      {
        id: "jw_schedule",
        label: "今日教务课表",
        shortLabel: "教务",
        level: "idle",
        percent: null,
        figure: "未认证",
        detail: "连接本地服务并完成统一认证后同步",
        subdetail: "1.tongji.edu.cn",
        officialUrl: "https://1.tongji.edu.cn",
      },
      {
        id: "canvas_homework",
        label: "Canvas 作业截止",
        shortLabel: "作业",
        level: "idle",
        percent: null,
        figure: "待登录",
        detail: "暂未读取个人作业列表",
        subdetail: "canvas.tongji.edu.cn",
        officialUrl: "https://canvas.tongji.edu.cn",
      },
      {
        id: "library_space",
        label: "图书馆与空间",
        shortLabel: "空间",
        level: "idle",
        percent: null,
        figure: "待同步",
        detail: "本地校园服务恢复后自动刷新",
        subdetail: "lib.tongji.edu.cn",
        officialUrl: "https://www.lib.tongji.edu.cn",
      },
      {
        id: "campus_card",
        label: "校园一卡通",
        shortLabel: "一卡通",
        level: "idle",
        percent: null,
        figure: "未认证",
        detail: "登录后查看实时校园卡余额",
        subdetail: "card.tongji.edu.cn",
        officialUrl: "https://card.tongji.edu.cn",
      },
      {
        id: "shuttle_notices",
        label: "班车与校内公告",
        shortLabel: "公告",
        level: "idle",
        percent: null,
        figure: "离线",
        detail: "点击打开工作台重新连接后端服务",
        subdetail: "tongji.edu.cn",
        officialUrl: "https://www.tongji.edu.cn",
      },
    ],
    activeAlerts: [],
    pulseItems: [],
  };
}
</script>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { Settings } from "lucide-vue-next";

import { createConversation, streamConversationTurn } from "../../api/chat";
import {
  type StudentCanvasTodoItem,
  type StudentCourseSlot,
  type YourtjHotItem,
  createFallbackStudentBoard,
  fetchStudentBoard,
  useStudentPrefs,
} from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { type ConversationId, formatOutcomeLabel } from "../../types/domain";
import HudGlowLayer, {
  AGENT_HUD_ALERT_ACCENTS,
  AGENT_HUD_GLOW_DEFAULTS,
  type GlowAlertSpan,
  type GlowEffect,
  type GlowStyle,
} from "./HudGlowLayer.vue";

interface QuickPromptChip {
  readonly id: string;
  readonly label: string;
  readonly prompt: string;
}

const DEFAULT_MINI_TIMETABLE_SECTIONS = 11;

const QUICK_PROMPT_CHIPS: readonly QuickPromptChip[] = [
  { id: "today-classes", label: "今日课表", prompt: "今天我有哪些课？几点在哪上？" },
  { id: "upcoming-ddl", label: "近期 DDL", prompt: "近期有哪些 Canvas 待办和截止作业？" },
  { id: "shuttle-lib", label: "班车/图书馆", prompt: "今天四平与嘉定校区班车和图书馆开放时间？" },
];

const props = withDefaults(
  defineProps<{
    readonly studentBoard?: StudentBoardData | undefined;
    readonly snapshot?: HudSnapshotData | undefined;
    readonly mode?: HudSurfaceMode | undefined;
    readonly pillShape?: HudPillShape | undefined;
    readonly theme?: HudAppearance | undefined;
    readonly initialExpanded?: boolean | undefined;
    readonly delegateNativeBridge?: boolean | undefined;
  }>(),
  {
    studentBoard: undefined,
    snapshot: undefined,
    mode: undefined,
    pillShape: "notch",
    theme: "dark",
    initialExpanded: false,
    delegateNativeBridge: false,
  },
);

const emit = defineEmits<{
  "open-route": [path: string];
  "open-auth": [];
  "open-quick-ask": [question: string, contextLabel: string];
  "open-external": [url: string];
  "resize-native": [width: number, height: number, mode: HudSurfaceMode];
  "hover-change": [expanded: boolean];
  "start-drag": [];
  "drag-move": [clientY: number, deltaY: number];
  "change-mode": [mode: HudSurfaceMode];
  "change-pill-shape": [shape: HudPillShape];
  "keyboard-focus": [enabled: boolean];
}>();

const studentPrefs = useStudentPrefs();
const authStore = useAuthStore();

const internalBoard = ref<StudentBoardData>(createFallbackStudentBoard());
const internalBoardLoaded = ref<boolean>(false);
let lastInternalBoardFetchAt = 0;

const chatInputRef = ref<HTMLInputElement | null>(null);

const isPointerInside = ref<boolean>(false);
const isHovered = ref<boolean>(false);
const isManualPinned = ref<boolean>(props.initialExpanded === true);
const isChatInputFocused = ref<boolean>(false);
const isChatStreaming = ref<boolean>(false);
const keyboardFocusActive = ref<boolean>(false);
const isHoveringDragGrip = ref<boolean>(false);
const glowPulseKey = ref<number>(props.initialExpanded === true ? 1 : 0);

const hoveredCourse = ref<StudentCourseSlot | null>(null);
const chatDraft = ref<string>("");
const inlineReply = ref<string>("");
const inlineChatError = ref<string | null>(null);
const lastAskedQuestion = ref<string>("");
const inlineConversationId = ref<ConversationId | null>(null);

const browserDragOffsetY = ref<number>(0);
const isBrowserDragging = ref<boolean>(false);
let didMoveDuringDrag = false;
let removeBrowserDragListeners: (() => void) | null = null;
let lastEmittedHoverExpanded: boolean = props.initialExpanded === true;

let hoverCloseTimer: ReturnType<typeof setTimeout> | null = null;
let boardFetchController: AbortController | null = null;
let chatStreamController: AbortController | null = null;

const edgeSide = computed<EdgeDockSide>(() =>
  resolveEdgeDockSide(props.mode, studentPrefs.prefs.value.edgeSide),
);

const resolvedTheme = computed<HudAppearance>(() => props.theme ?? "dark");

const board = computed<StudentBoardData>(
  () => props.studentBoard ?? internalBoard.value,
);

const isBoardAuthenticated = computed<boolean>(
  () =>
    board.value.authState.authenticated ||
    board.value.authState.tongjiConnected ||
    authStore.isAuthenticated.value,
);

const isExpanded = computed<boolean>(
  () =>
    isHovered.value ||
    isManualPinned.value ||
    isChatInputFocused.value ||
    isChatStreaming.value,
);

const classBanner = computed<StudentClassBanner>(() => board.value.currentOrNextClass);

const statusDotHex = computed<string>(() =>
  resolveClassStateDotColor(classBanner.value.state),
);

const isStatusPulsing = computed<boolean>(
  () => classBanner.value.state === "in_progress",
);

const glowEnabled = computed<boolean>(() => studentPrefs.prefs.value.glowEnabled);
const glowStyle = computed<GlowStyle>(() => studentPrefs.prefs.value.glowStyle);
const glowEffect = computed<GlowEffect>(() => studentPrefs.prefs.value.glowEffect);

const glowStops = computed<readonly string[]>(() =>
  resolveHudGlowStops(board.value, isChatStreaming.value),
);

const hasOverdueCanvasAlert = computed<boolean>(
  () =>
    board.value.canvasTodos.overdueCount > 0 ||
    board.value.canvasTodos.items.some((item) => item.urgency === "critical"),
);

const glowAlertColor = computed<string>(() =>
  isChatStreaming.value
    ? AGENT_HUD_ALERT_ACCENTS.turn
    : hasOverdueCanvasAlert.value
      ? AGENT_HUD_ALERT_ACCENTS.warning
      : AGENT_HUD_ALERT_ACCENTS.calm,
);

const glowAlertWarning = computed<boolean>(
  () => !isChatStreaming.value && hasOverdueCanvasAlert.value,
);

const glowAlertSpan = computed<GlowAlertSpan | null>(() => {
  const count = Math.max(1, glowStops.value.length);
  if (isChatStreaming.value) {
    return { from: 0, to: 1 / count, feather: 0.15 / count };
  }
  if (hasOverdueCanvasAlert.value && count >= 2) {
    return { from: (count - 1) / count, to: 1, feather: 0.15 / count };
  }
  return null;
});

const dockedShoulderStyles = computed<readonly Record<string, string>[]>(() => {
  const flare = AGENT_HUD_GLOW_DEFAULTS.dockedFlare;
  const fill = "#111216";
  if (edgeSide.value === "edge-left") {
    return [
      {
        position: "absolute",
        width: `${flare}px`,
        height: `${flare}px`,
        top: `${-flare}px`,
        left: "0px",
        pointerEvents: "none",
        background: `radial-gradient(circle at 100% 0%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
      },
      {
        position: "absolute",
        width: `${flare}px`,
        height: `${flare}px`,
        bottom: `${-flare}px`,
        left: "0px",
        pointerEvents: "none",
        background: `radial-gradient(circle at 100% 100%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
      },
    ];
  }
  return [
    {
      position: "absolute",
      width: `${flare}px`,
      height: `${flare}px`,
      top: `${-flare}px`,
      right: "0px",
      pointerEvents: "none",
      background: `radial-gradient(circle at 0% 0%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
    },
    {
      position: "absolute",
      width: `${flare}px`,
      height: `${flare}px`,
      bottom: `${-flare}px`,
      right: "0px",
      pointerEvents: "none",
      background: `radial-gradient(circle at 0% 100%, transparent ${flare - 0.5}px, ${fill} ${flare}px)`,
    },
  ];
});

const isStripGlowActive = computed<boolean>(
  () =>
    classBanner.value.state === "in_progress" ||
    board.value.canvasTodos.overdueCount > 0 ||
    board.value.canvasTodos.items.some((item) => item.urgency === "critical"),
);

const isPanelGlowActive = computed<boolean>(
  () =>
    isChatStreaming.value ||
    isChatInputFocused.value ||
    isStripGlowActive.value,
);

const state1AriaCourseText = computed<string>(() =>
  formatState1CourseLine(classBanner.value),
);

const state1AriaDetailText = computed<string>(() =>
  formatState1DetailLine(classBanner.value),
);

const state1VerticalCourseText = computed<string>(() =>
  formatState1VerticalCourse(classBanner.value),
);

const state1MicroBadgeText = computed<string>(() =>
  formatState1MicroBadge(classBanner.value),
);

const state1BadgeTintClass = computed<string>(() =>
  resolveState1BadgeTintClasses(classBanner.value.state),
);

const state1SpineStyle = computed<Record<string, string>>(() => {
  const heightPct = resolveState1SpinePercent(classBanner.value);
  return {
    height: `${heightPct}%`,
    backgroundColor: statusDotHex.value,
    boxShadow: `0 0 10px ${statusDotHex.value}`,
  };
});

const state1StatusDotStyle = computed<Record<string, string>>(() => ({
  backgroundColor: statusDotHex.value,
  boxShadow: `0 0 0 2.5px ${statusDotHex.value}2e, 0 0 8px ${statusDotHex.value}99`,
}));

const state1VerticalTextStyle: Readonly<Record<string, string>> = {
  writingMode: "vertical-rl",
  textOrientation: "upright",
  letterSpacing: "0.08em",
};

const state2ModuleEntranceClass = computed<string>(() =>
  isExpanded.value
    ? "hud-inner-visible"
    : edgeSide.value === "edge-left"
      ? "hud-inner-hidden-left"
      : "hud-inner-hidden-right",
);

const state2WeekHeader = computed<string>(() => {
  const weekNum = board.value.weekTimetable.weekNumber;
  const weekday = formatWeekdayLabel(board.value.weekTimetable.todayWeekday);
  return `第 ${weekNum} 周 · ${weekday}`;
});

const state2ClassPillText = computed<string>(() =>
  formatState2ClassBanner(classBanner.value),
);

const state2ClassPillStyle = computed<string>(() => {
  switch (classBanner.value.state) {
    case "in_progress":
      return "bg-[#3ddc84]/16 text-[#3ddc84] border-[#3ddc84]/35";
    case "upcoming":
      return "bg-[#0a84ff]/16 text-[#64a8ff] border-[#0a84ff]/35";
    case "done_today":
      return "bg-[#82aaff]/14 text-[#82aaff] border-[#82aaff]/30";
    case "auth_required":
      return "bg-[#ffd23f]/14 text-[#ffd23f] border-[#ffd23f]/30";
    default: {
      const _exhaustive: never = classBanner.value.state;
      return _exhaustive;
    }
  }
});

const hasWeekendCourses = computed<boolean>(() =>
  board.value.weekTimetable.courses.some((course) => course.weekday >= 6),
);

const visibleWeekdays = computed<readonly number[]>(() =>
  hasWeekendCourses.value ? [1, 2, 3, 4, 5, 6, 7] : [1, 2, 3, 4, 5],
);

const timetableHeaderDetail = computed<string>(() => {
  const hovered = hoveredCourse.value;
  if (hovered === null) {
    return "本周排课";
  }
  const secLabel =
    hovered.startSection === hovered.endSection
      ? `第${hovered.startSection}节`
      : `${hovered.startSection}-${hovered.endSection}节`;
  const room = hovered.room.trim();
  return room.length > 0
    ? `${hovered.courseName} · ${secLabel} · ${room}`
    : `${hovered.courseName} · ${secLabel}`;
});

const cappedCanvasTodos = computed<readonly StudentCanvasTodoItem[]>(() =>
  board.value.canvasTodos.items.slice(0, 3),
);

const cappedYourtjHot = computed<readonly YourtjHotItem[]>(() =>
  board.value.yourtjHot.items.slice(0, 3),
);

const formattedCardBalance = computed<string>(() =>
  formatCardBalanceText(board.value.cardBalance.balanceText),
);

const isDormUnconfigured = computed<boolean>(
  () => board.value.dormBalance.status === "unconfigured",
);

const formattedDormBalance = computed<string>(() =>
  formatDormReadout(
    board.value.dormBalance.electricityText,
    board.value.dormBalance.waterText,
  ),
);

const showInlineReplyBar = computed<boolean>(
  () =>
    isChatStreaming.value ||
    inlineReply.value.trim().length > 0 ||
    inlineChatError.value !== null,
);

const sanitizedInlineReply = computed<string>(() => {
  if (inlineChatError.value !== null) {
    return inlineChatError.value;
  }
  const cleaned = inlineReply.value.replace(/\s+/gu, " ").trim();
  if (cleaned.length > 0) {
    return cleaned;
  }
  return "正在检索同济知识库与实时工具...";
});

const rootTransformStyle = computed<Record<string, string>>(() => {
  if (browserDragOffsetY.value === 0) {
    return {};
  }
  return {
    transform: `translate3d(0, ${browserDragOffsetY.value}px, 0)`,
  };
});

interface PlacedMiniCourse {
  readonly course: StudentCourseSlot;
  readonly columnIndex: number;
  readonly startRow: number;
  readonly endRowExclusive: number;
  readonly sectionSpanLabel: string;
}

const miniTimetableTotalSections = computed<number>(() => {
  const maxEnd = board.value.weekTimetable.courses.reduce(
    (acc, slot) => Math.max(acc, slot.endSection),
    DEFAULT_MINI_TIMETABLE_SECTIONS,
  );
  return Math.min(12, Math.max(DEFAULT_MINI_TIMETABLE_SECTIONS, maxEnd));
});

const miniTimetableSectionNumbers = computed<readonly number[]>(() =>
  Array.from({ length: miniTimetableTotalSections.value }, (_, idx) => idx + 1),
);

const placedMiniCourses = computed<readonly PlacedMiniCourse[]>(() => {
  const weekdays = visibleWeekdays.value;
  const maxSec = miniTimetableTotalSections.value;
  const placed: PlacedMiniCourse[] = [];
  for (const slot of board.value.weekTimetable.courses) {
    const colIdx = weekdays.indexOf(slot.weekday);
    if (colIdx < 0) {
      continue;
    }
    const startSec = Math.max(1, Math.min(maxSec, Math.round(slot.startSection)));
    const endSec = Math.max(startSec, Math.min(maxSec, Math.round(slot.endSection)));
    placed.push({
      course: slot,
      columnIndex: colIdx + 2,
      startRow: startSec,
      endRowExclusive: endSec + 1,
      sectionSpanLabel: startSec === endSec ? `${startSec}` : `${startSec}-${endSec}`,
    });
  }
  return placed;
});

function resolveCourseCellClasses(slot: StudentCourseSlot): string {
  if (slot.isCurrent) {
    return "bg-[#3ddc84]/22 text-[#3ddc84] border border-[#3ddc84]/50 font-semibold";
  }
  if (slot.isNext) {
    return "bg-[#0a84ff]/22 text-[#64a8ff] border border-[#0a84ff]/50 font-semibold";
  }
  return "bg-white/[0.08] text-[#f5f5f7] border border-white/[0.09] hover:bg-white/[0.14]";
}

function triggerGlowPulse(): void {
  glowPulseKey.value += 1;
}

function emitHoverChangeIfNeeded(expanded: boolean): void {
  if (lastEmittedHoverExpanded === expanded) {
    return;
  }
  lastEmittedHoverExpanded = expanded;
  emit("hover-change", expanded);
}

function clearHoverCloseTimer(): void {
  if (hoverCloseTimer !== null) {
    clearTimeout(hoverCloseTimer);
    hoverCloseTimer = null;
  }
}

function scheduleHoverClose(): void {
  if (isNativeDesktopHost()) {
    return;
  }
  clearHoverCloseTimer();
  hoverCloseTimer = setTimeout(() => {
    hoverCloseTimer = null;
    if (!isPointerInside.value && !isChatInputFocused.value && !isChatStreaming.value) {
      isHovered.value = false;
      isManualPinned.value = false;
      hoveredCourse.value = null;
    }
  }, HOVER_CLOSE_GRACE_MS);
}

function handlePillMouseEnter(): void {
  isPointerInside.value = true;
  clearHoverCloseTimer();
  if (isNativeDesktopHost() || isBrowserDragging.value || isHoveringDragGrip.value) {
    return;
  }
  const wasExpanded = isExpanded.value;
  isHovered.value = true;
  if (!wasExpanded) {
    triggerGlowPulse();
  }
}

function handleGripMouseEnter(): void {
  isHoveringDragGrip.value = true;
}

function handleGripMouseLeave(): void {
  isHoveringDragGrip.value = false;
}

function handlePanelMouseEnter(): void {
  isPointerInside.value = true;
  clearHoverCloseTimer();
  if (isNativeDesktopHost()) {
    return;
  }
  isHovered.value = true;
}

function handleSurfaceMouseLeave(): void {
  isPointerInside.value = false;
  isHoveringDragGrip.value = false;
  if (isNativeDesktopHost() || isChatInputFocused.value || isChatStreaming.value) {
    return;
  }
  scheduleHoverClose();
}

function handlePillClick(): void {
  if (didMoveDuringDrag) {
    didMoveDuringDrag = false;
    return;
  }
  if (isNativeDesktopHost()) {
    return;
  }
  clearHoverCloseTimer();
  const wasExpanded = isExpanded.value;
  isHovered.value = true;
  if (!wasExpanded) {
    triggerGlowPulse();
  }
}

function collapseImmediately(forceEmitHoverFalse: boolean): void {
  clearHoverCloseTimer();
  if (chatStreamController !== null) {
    chatStreamController.abort();
    chatStreamController = null;
  }
  isChatStreaming.value = false;
  isPointerInside.value = false;
  isHoveringDragGrip.value = false;
  isChatInputFocused.value = false;
  isManualPinned.value = false;
  isHovered.value = false;
  hoveredCourse.value = null;
  chatInputRef.value?.blur();
  keyboardFocusActive.value = false;
  emit("keyboard-focus", false);
  if (forceEmitHoverFalse) {
    lastEmittedHoverExpanded = false;
    emit("hover-change", false);
  }
}

function handleNativeHoverEvent(event: Event): void {
  const nextExpanded = parseNativeHoverExpanded(event);
  if (nextExpanded === null) {
    return;
  }
  if (nextExpanded) {
    clearHoverCloseTimer();
    isPointerInside.value = true;
    isHovered.value = true;
    triggerGlowPulse();
    refreshInternalBoardIfStale();
    return;
  }
  collapseImmediately(false);
}

function teardownBrowserDrag(): void {
  if (removeBrowserDragListeners !== null) {
    removeBrowserDragListeners();
    removeBrowserDragListeners = null;
  }
  isBrowserDragging.value = false;
}

function handlePillMouseDown(event: MouseEvent): void {
  if (event.button !== 0) {
    return;
  }
  didMoveDuringDrag = false;
  emit("start-drag");

  let handledByNative =
    props.delegateNativeBridge === true &&
    (hasWebkitHudBridge() || isNativeDesktopHost());
  if (!props.delegateNativeBridge) {
    handledByNative = postWebkitOverlayDragDirect();
  }

  if (handledByNative || isNativeDesktopHost() || typeof window === "undefined") {
    return;
  }

  teardownBrowserDrag();
  const originClientY = event.clientY;
  const startOffsetY = browserDragOffsetY.value;

  const onMouseMove = (moveEvent: MouseEvent): void => {
    const deltaY = moveEvent.clientY - originClientY;
    if (!didMoveDuringDrag && Math.abs(deltaY) < 3) {
      return;
    }
    didMoveDuringDrag = true;
    isBrowserDragging.value = true;
    clearHoverCloseTimer();
    isHovered.value = false;
    const maxOffset =
      typeof window !== "undefined" && window.innerHeight > 120
        ? Math.round(window.innerHeight * 0.42)
        : 320;
    const clampedOffset = Math.max(
      -maxOffset,
      Math.min(maxOffset, Math.round(startOffsetY + deltaY)),
    );
    browserDragOffsetY.value = clampedOffset;
    emit("drag-move", moveEvent.clientY, deltaY);
  };

  const onMouseUp = (): void => {
    teardownBrowserDrag();
  };

  window.addEventListener("mousemove", onMouseMove);
  window.addEventListener("mouseup", onMouseUp);
  removeBrowserDragListeners = () => {
    window.removeEventListener("mousemove", onMouseMove);
    window.removeEventListener("mouseup", onMouseUp);
  };
}

function setNativeKeyboardFocus(enabled: boolean): void {
  if (keyboardFocusActive.value === enabled) {
    return;
  }
  keyboardFocusActive.value = enabled;
  emit("keyboard-focus", enabled);
}

function handleChatInputFocus(): void {
  clearHoverCloseTimer();
  isChatInputFocused.value = true;
  setNativeKeyboardFocus(true);
}

function handleChatInputBlur(): void {
  isChatInputFocused.value = false;
  if (isNativeDesktopHost()) {
    if (!isChatStreaming.value) {
      setNativeKeyboardFocus(false);
    }
    return;
  }
  if (!isPointerInside.value && !isChatStreaming.value) {
    scheduleHoverClose();
  }
}

function handleEscapeCollapse(): void {
  collapseImmediately(false);
}

function handleOpenRoute(path: string): void {
  if (isNativeDesktopHost()) {
    collapseImmediately(true);
  } else {
    setNativeKeyboardFocus(false);
  }
  emit("open-route", path);
}

function handleOpenAuth(): void {
  if (isNativeDesktopHost()) {
    collapseImmediately(true);
  } else {
    setNativeKeyboardFocus(false);
  }
  emit("open-auth");
}

function handleOpenExternal(url: string): void {
  const trimmed = url.trim();
  if (trimmed.startsWith("https://") || trimmed.startsWith("http://")) {
    emit("open-external", trimmed);
  }
}

function handleCanvasItemClick(item: StudentCanvasTodoItem): void {
  handleOpenExternal(item.url);
}

function handleYourtjItemClick(item: YourtjHotItem): void {
  if (item.url.startsWith("https://") || item.url.startsWith("http://")) {
    handleOpenExternal(item.url);
    return;
  }
  void submitInlineQuestion(`帮我看看 YourTJ 热帖：${item.title}`);
}

function handleContinueInFullWindow(): void {
  handleOpenRoute("/workbench");
}

function handlePromptChipClick(chip: QuickPromptChip): void {
  void submitInlineQuestion(chip.prompt);
}

async function submitInlineQuestion(overridePrompt?: string): Promise<void> {
  const question = (overridePrompt ?? chatDraft.value).trim();
  if (question.length === 0 || isChatStreaming.value) {
    return;
  }

  if (!isBoardAuthenticated.value) {
    if (typeof window !== "undefined") {
      try {
        window.sessionStorage.setItem(
          "tongji_hud_pending_ask",
          JSON.stringify({ question, contextLabel: "来自边栏 HUD 提问" }),
        );
      } catch {
        // Ignore sandboxed storage restrictions cleanly.
      }
    }
    handleOpenRoute("/workbench");
    handleOpenAuth();
    return;
  }

  lastAskedQuestion.value = question;
  chatDraft.value = "";
  inlineChatError.value = null;
  inlineReply.value = "";
  isChatStreaming.value = true;
  triggerGlowPulse();

  if (chatStreamController !== null) {
    chatStreamController.abort();
  }
  const controller = new AbortController();
  chatStreamController = controller;

  let pulsedFirstDelta = false;

  try {
    let activeConvId = inlineConversationId.value;
    if (activeConvId === null) {
      const created = await createConversation(null, { signal: controller.signal });
      if (!created.ok) {
        if (!controller.signal.aborted) {
          inlineChatError.value = created.reason;
        }
        return;
      }
      activeConvId = created.value.conversationId;
      inlineConversationId.value = activeConvId;
    }

    const result = await streamConversationTurn(
      {
        conversationId: activeConvId,
        question,
        useTongjiCli: true,
        onEvent: (event) => {
          switch (event.type) {
            case "turn.started":
            case "tool.executed":
            case "evidence.retrieved":
              return;
            case "answer.delta":
              inlineReply.value += event.delta;
              if (!pulsedFirstDelta) {
                pulsedFirstDelta = true;
                triggerGlowPulse();
              }
              return;
            case "turn.completed": {
              const summary = event.answer.summaryText?.trim() ?? "";
              if (summary.length > 0) {
                inlineReply.value = summary;
              } else if (inlineReply.value.trim().length === 0) {
                const firstFact =
                  "confirmedFacts" in event.answer.outcome
                    ? event.answer.outcome.confirmedFacts[0]?.statement
                    : undefined;
                inlineReply.value =
                  firstFact ?? formatOutcomeLabel(event.answer.outcome);
              }
              return;
            }
            case "turn.error":
              inlineChatError.value = event.message;
              return;
            default: {
              const _exhaustive: never = event;
              return _exhaustive;
            }
          }
        },
      },
      { signal: controller.signal },
    );

    if (!result.ok && !controller.signal.aborted) {
      inlineChatError.value = result.reason;
    }
  } catch (err: unknown) {
    if (!controller.signal.aborted) {
      inlineChatError.value = err instanceof Error ? err.message : "助手响应失败";
    }
  } finally {
    if (chatStreamController === controller) {
      chatStreamController = null;
    }
    isChatStreaming.value = false;
    if (isNativeDesktopHost()) {
      if (!isChatInputFocused.value) {
        setNativeKeyboardFocus(false);
      }
    } else if (!isPointerInside.value && !isChatInputFocused.value && !isManualPinned.value) {
      scheduleHoverClose();
    }
  }
}

async function loadInternalStudentBoard(): Promise<void> {
  if (props.studentBoard !== undefined) {
    return;
  }
  if (boardFetchController !== null) {
    boardFetchController.abort();
  }
  const controller = new AbortController();
  boardFetchController = controller;
  lastInternalBoardFetchAt = Date.now();

  const p = studentPrefs.prefs.value;
  const result = await fetchStudentBoard(
    {
      demo: p.demoMode,
      dormCampus: p.dormCampus,
      dormBuilding: p.dormBuilding,
      dormFloor: p.dormFloor,
      dormRoom: p.dormRoom,
    },
    { signal: controller.signal },
  );
  if (!controller.signal.aborted && result.ok) {
    internalBoard.value = result.value;
    internalBoardLoaded.value = true;
    lastInternalBoardFetchAt = Date.now();
  }
}

function refreshInternalBoardIfStale(): void {
  if (props.studentBoard !== undefined) {
    return;
  }
  if (
    !internalBoardLoaded.value ||
    Date.now() - lastInternalBoardFetchAt >= STALE_BOARD_THRESHOLD_MS
  ) {
    void loadInternalStudentBoard();
  }
}

function handleAuthSucceededEvent(): void {
  if (props.studentBoard === undefined) {
    void loadInternalStudentBoard();
  }
}

watch(
  isExpanded,
  (expanded, previousExpanded) => {
    const width = expanded ? NATIVE_EXPANDED_WIDTH : NATIVE_COMPACT_WIDTH;
    const height = expanded ? NATIVE_EXPANDED_HEIGHT : NATIVE_COMPACT_HEIGHT;
    emit("resize-native", width, height, edgeSide.value);

    if (previousExpanded !== undefined && expanded !== previousExpanded) {
      emitHoverChangeIfNeeded(expanded);
      if (!expanded) {
        setNativeKeyboardFocus(false);
      }
    }
  },
  { immediate: true },
);

watch(
  [
    () => props.studentBoard === undefined,
    () => studentPrefs.prefs.value.demoMode,
    () => studentPrefs.prefs.value.dormCampus,
    () => studentPrefs.prefs.value.dormBuilding,
    () => studentPrefs.prefs.value.dormFloor,
    () => studentPrefs.prefs.value.dormRoom,
    () => props.snapshot?.generatedAt,
  ],
  ([needsSelfFetch]) => {
    if (needsSelfFetch) {
      void loadInternalStudentBoard();
    }
  },
);

onMounted(() => {
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:native-hover", handleNativeHoverEvent);
    window.addEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  if (props.studentBoard === undefined) {
    void loadInternalStudentBoard();
  }
});

onUnmounted(() => {
  clearHoverCloseTimer();
  teardownBrowserDrag();
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:native-hover", handleNativeHoverEvent);
    window.removeEventListener("tongji-hud:auth-succeeded", handleAuthSucceededEvent);
  }
  if (boardFetchController !== null) {
    boardFetchController.abort();
    boardFetchController = null;
  }
  if (chatStreamController !== null) {
    chatStreamController.abort();
    chatStreamController = null;
  }
});
</script>

<template>
  <div
    data-testid="hud-edge-root"
    data-theme="dark"
    :data-hud-theme="resolvedTheme"
    :data-edge-side="edgeSide"
    :data-expanded="isExpanded ? 'true' : 'false'"
    :data-class-state="classBanner.state"
    :style="rootTransformStyle"
    class="hud-edge-root relative h-[528px] w-[560px] shrink-0 overflow-visible select-none pointer-events-none"
    @mouseleave="handleSurfaceMouseLeave"
    @keydown.escape="handleEscapeCollapse"
  >
    <!-- STATE 1: Always-Mounted Pre-Warmed Vertical Screen-Edge Tab (40px x 196px, Zero Flex Collision) -->
    <div
      data-testid="hud-state1-shell"
      :data-visible="!isExpanded ? 'true' : 'false'"
      :aria-hidden="isExpanded ? 'true' : 'false'"
      class="hud-state1-shell absolute top-1/2 flex shrink-0 items-center overflow-visible"
      :class="[
        edgeSide === 'edge-left'
          ? 'left-0 justify-start hud-origin-left hud-state1-edge-left'
          : 'right-0 justify-end hud-origin-right hud-state1-edge-right',
        !isExpanded ? 'hud-state1-visible' : 'hud-state1-hidden',
      ]"
    >
      <HudGlowLayer
        v-if="glowEnabled"
        :edge-side="edgeSide"
        variant="strip"
        :width="STATE1_PILL_WIDTH"
        :height="STATE1_PILL_HEIGHT"
        :radius="16"
        :flare="AGENT_HUD_GLOW_DEFAULTS.dockedFlare"
        :attached="true"
        :glow-style="glowStyle"
        :glow-effect="glowEffect"
        :stops="glowStops"
        :active="isStripGlowActive"
        :paused="isExpanded"
        :pulse-key="glowPulseKey"
        :alert-color="glowAlertColor"
        :alert-warning="glowAlertWarning"
        :alert-span="glowAlertSpan"
      />

      <!-- AgentHUD DOCKED_FLARE (8px) concave screen-edge contact shoulders -->
      <span
        v-for="(shoulderStyle, shoulderIdx) in dockedShoulderStyles"
        :key="`shoulder-${shoulderIdx}`"
        data-testid="hud-state1-shoulder"
        aria-hidden="true"
        class="z-10"
        :style="shoulderStyle"
      />

      <div
        data-testid="hud-state1-pill"
        role="button"
        :tabindex="isExpanded ? -1 : 0"
        :aria-label="`${state1AriaCourseText} · ${state1AriaDetailText}`"
        class="hud-state1-pill hud-obsidian-strip relative z-10 w-[40px] h-[196px] shrink-0 overflow-hidden border border-white/[0.15] shadow-[0_10px_28px_rgba(0,0,0,0.48),inset_0_1px_0_rgba(255,255,255,0.14)] flex flex-col items-center justify-between py-2.5 px-0.5 cursor-grab active:cursor-grabbing hover:brightness-110 active:scale-[0.985] transition-[filter,transform] duration-150"
        :class="
          edgeSide === 'edge-left'
            ? 'rounded-r-[16px] border-l-0 hud-origin-left'
            : 'rounded-l-[16px] border-r-0 hud-origin-right'
        "
        @mouseenter="handlePillMouseEnter"
        @mousedown="handlePillMouseDown"
        @click="handlePillClick"
        @keydown.enter.prevent="handlePillClick"
      >
        <!-- Luminous Screen-Edge Energy Spine (2.5px flush docked accent bar) -->
        <span
          data-testid="hud-state1-energy-spine"
          aria-hidden="true"
          class="pointer-events-none absolute inset-y-0 my-auto w-[2.5px] rounded-full transition-[height,background-color] duration-300"
          :class="edgeSide === 'edge-left' ? 'left-0' : 'right-0'"
          :style="state1SpineStyle"
        />

        <!-- Top Cluster: Compact Horizontal 3x2 Micro Drag Grip + Glowing 8px Status Jewel Dot -->
        <div class="flex shrink-0 flex-col items-center gap-1.5 overflow-hidden">
          <span
            data-testid="hud-state1-drag-grip"
            aria-hidden="true"
            class="grid shrink-0 grid-cols-3 gap-[2px] px-0.5 py-0.5 opacity-45 hover:opacity-85 transition-opacity"
            @mouseenter="handleGripMouseEnter"
            @mouseleave="handleGripMouseLeave"
          >
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
            <span class="h-[2px] w-[2px] rounded-full bg-[#98989d]" />
          </span>

          <span
            data-testid="hud-state1-status-dot"
            :data-state="classBanner.state"
            aria-hidden="true"
            class="h-[8px] w-[8px] shrink-0 rounded-full"
            :class="isStatusPulsing ? 'hud-status-dot-pulse' : ''"
            :style="state1StatusDotStyle"
          />
        </div>

        <!-- Center Vertical Course Title (upright vertical-rl, capped at 7 glyphs, 0 overflow) -->
        <div
          data-testid="hud-state1-course-name"
          class="hud-vertical-upright text-[12px] font-semibold text-[#f5f5f7] leading-none flex-1 flex items-center justify-center overflow-hidden py-1"
          :style="state1VerticalTextStyle"
        >
          {{ state1VerticalCourseText }}
        </div>

        <!-- Bottom Micro Status Badge -->
        <span
          data-testid="hud-state1-course-detail"
          class="text-[8.5px] tracking-tight font-semibold leading-none px-[3px] py-0.5 rounded-[5px] hud-tabular shrink-0 whitespace-nowrap overflow-hidden"
          :class="state1BadgeTintClass"
        >
          {{ state1MicroBadgeText }}
        </span>
      </div>
    </div>

    <!-- STATE 2: Always-Mounted Pre-Warmed 120Hz Liquid Morph Panel (516px x 452px, ZERO Scroll, ZERO v-if Mount Lag!) -->
    <div
      data-testid="hud-state2-shell"
      :data-visible="isExpanded ? 'true' : 'false'"
      :aria-hidden="!isExpanded ? 'true' : 'false'"
      class="hud-state2-shell absolute top-1/2 flex shrink-0 items-center overflow-visible"
      :class="[
        edgeSide === 'edge-left'
          ? 'left-0 justify-start hud-origin-left hud-shell-edge-left'
          : 'right-0 justify-end hud-origin-right hud-shell-edge-right',
        isExpanded ? 'hud-state2-visible' : 'hud-state2-hidden',
      ]"
    >
      <HudGlowLayer
        v-if="glowEnabled"
        :edge-side="edgeSide"
        variant="panel"
        :width="STATE2_PANEL_WIDTH"
        :height="STATE2_PANEL_HEIGHT"
        :radius="16"
        :flare="0"
        :attached="true"
        :glow-style="glowStyle"
        :glow-effect="glowEffect"
        :stops="glowStops"
        :active="isPanelGlowActive"
        :paused="!isExpanded"
        :pulse-key="glowPulseKey"
        :alert-color="glowAlertColor"
        :alert-warning="glowAlertWarning"
        :alert-span="glowAlertSpan"
      />

      <section
        data-testid="hud-state2-panel"
        :data-visible="isExpanded ? 'true' : 'false'"
        aria-label="同济边栏悬浮速览面板"
        class="hud-state2-panel hud-obsidian-panel relative z-10 h-[452px] w-[516px] shrink-0 overflow-hidden border border-[var(--hud-border-strong)] px-3 py-2 flex flex-col gap-1.5 text-[#f5f5f7] shadow-[0_22px_54px_rgba(0,0,0,0.58),inset_0_1px_0_rgba(255,255,255,0.08)]"
        :class="
          edgeSide === 'edge-left'
            ? 'rounded-r-[16px] border-l-0 hud-origin-left'
            : 'rounded-l-[16px] border-r-0 hud-origin-right'
        "
        @mouseenter="handlePanelMouseEnter"
        @mouseleave="handleSurfaceMouseLeave"
      >
          <!-- 1. Top Bar (h-[28px]) -->
          <header
            data-testid="hud-state2-topbar"
            class="hud-stagger-0 h-[28px] shrink-0 flex items-center justify-between gap-2 overflow-hidden"
            :class="state2ModuleEntranceClass"
          >
            <div class="min-w-0 flex flex-1 items-center gap-1.5 overflow-hidden">
              <span
                data-testid="hud-state2-week-label"
                class="hud-tabular shrink-0 text-[11.5px] font-semibold text-[#f5f5f7]"
              >
                {{ state2WeekHeader }}
              </span>

              <span
                v-if="board.isDemoData"
                data-testid="hud-state2-demo-pill"
                class="shrink-0 rounded-[4px] bg-white/[0.08] px-1 py-0.5 text-[9.5px] font-medium text-[#98989d]"
              >
                演示
              </span>

              <span
                data-testid="hud-state2-class-pill"
                class="hud-tabular min-w-0 truncate rounded-full border px-2 py-0.5 text-[10.5px] font-medium"
                :class="state2ClassPillStyle"
              >
                {{ state2ClassPillText }}
              </span>
            </div>

            <div class="flex shrink-0 items-center gap-1">
              <button
                v-if="!isBoardAuthenticated"
                type="button"
                data-testid="hud-state2-auth-btn"
                class="h-[22px] shrink-0 rounded-full border border-[#0a84ff]/40 bg-[#0a84ff]/18 px-2 text-[10.5px] font-semibold text-[#64a8ff] hover:bg-[#0a84ff]/28 hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                @click="handleOpenAuth"
              >
                同济认证
              </button>

              <button
                type="button"
                data-testid="hud-state2-settings-btn"
                aria-label="打开设置"
                title="设置"
                class="inline-flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[6px] border border-transparent text-[#98989d] hover:border-[var(--hud-border)] hover:bg-white/[0.06] hover:text-[#f5f5f7] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                @click="handleOpenRoute('/settings')"
              >
                <Settings class="h-3.5 w-3.5" aria-hidden="true" />
              </button>

              <button
                type="button"
                data-testid="hud-state2-expand-btn"
                class="inline-flex h-[22px] shrink-0 items-center gap-0.5 rounded-[6px] border border-[var(--hud-border)] bg-white/[0.05] px-2 text-[10.5px] font-medium text-[#f5f5f7] hover:bg-white/[0.1] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                @click="handleOpenRoute('/workbench')"
              >
                <span>展开完整窗口</span>
                <span aria-hidden="true">↗</span>
              </button>
            </div>
          </header>

          <!-- 2. Middle Bento Grid (h-[322px]) -->
          <div
            data-testid="hud-state2-bento-grid"
            class="h-[322px] shrink-0 grid grid-cols-[288px_1fr] gap-2 overflow-hidden"
          >
            <!-- Left Column: Module 1 (周课表 244px) + Modules 3 & 4 (一卡通 + 宿舍水电 70px) -->
            <div
              class="hud-stagger-1 flex h-full min-h-0 flex-col gap-2 overflow-hidden"
              :class="state2ModuleEntranceClass"
            >
              <!-- Module 1: 周课表 Mini Matrix (h-[244px]) -->
              <div
                data-testid="hud-module-timetable"
                class="relative h-[244px] shrink-0 rounded-[10px] border border-[var(--hud-border)] bg-white/[0.04] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] p-2 flex flex-col overflow-hidden"
              >
                <div class="h-[20px] shrink-0 flex items-center justify-between gap-2 overflow-hidden">
                  <span class="shrink-0 text-[11px] font-semibold text-[#f5f5f7]">
                    周课表
                  </span>
                  <span
                    data-testid="hud-timetable-hover-detail"
                    class="hud-tabular min-w-0 truncate text-[10px] text-[#98989d]"
                  >
                    {{ timetableHeaderDetail }}
                  </span>
                </div>

                <!-- Weekday Column Header -->
                <div
                  class="mt-1 h-[16px] shrink-0 grid items-center gap-[3px] overflow-hidden"
                  :style="{
                    gridTemplateColumns: `18px repeat(${visibleWeekdays.length}, minmax(0, 1fr))`,
                  }"
                >
                  <span class="text-[9px] text-[#6e6e73]" aria-hidden="true" />
                  <span
                    v-for="wd in visibleWeekdays"
                    :key="`wd-${wd}`"
                    :data-today="wd === board.weekTimetable.todayWeekday ? 'true' : 'false'"
                    class="truncate text-center text-[9.5px] leading-none"
                    :class="
                      wd === board.weekTimetable.todayWeekday
                        ? 'font-semibold text-[#64a8ff]'
                        : 'font-medium text-[#98989d]'
                    "
                  >
                    {{ formatWeekdayColumnHeader(wd, visibleWeekdays.length > 5) }}
                  </span>
                </div>

                <!-- Exact Per-Section Matrix (1..11 or 1..12 rows; e.g. 1-3 spans rows 1..3 continuously) -->
                <div
                  data-testid="hud-timetable-section-grid"
                  class="mt-1 flex-1 min-h-0 grid gap-x-[3px] gap-y-[1px] overflow-hidden"
                  :style="{
                    gridTemplateColumns: `18px repeat(${visibleWeekdays.length}, minmax(0, 1fr))`,
                    gridTemplateRows: `repeat(${miniTimetableTotalSections}, minmax(0, 1fr))`,
                  }"
                >
                  <!-- Section axis labels + faint per-section background cells -->
                  <template v-for="sec in miniTimetableSectionNumbers" :key="`mini-sec-${sec}`">
                    <span
                      class="hud-tabular flex items-center justify-center text-[7.5px] leading-none text-[#8e8e93]"
                      :class="sec === 4 || sec === 8 ? 'border-b border-white/[0.09]' : ''"
                      :style="{ gridColumn: '1', gridRow: String(sec) }"
                    >
                      {{ sec }}
                    </span>

                    <div
                      v-for="(wd, wdIdx) in visibleWeekdays"
                      :key="`mini-bg-${sec}-${wd}`"
                      class="min-h-0 min-w-0 rounded-[2px]"
                      :class="[
                        wd === board.weekTimetable.todayWeekday
                          ? 'bg-[#0a84ff]/[0.055]'
                          : 'bg-white/[0.018]',
                        sec === 4 || sec === 8 ? 'border-b border-white/[0.09]' : '',
                      ]"
                      :style="{ gridColumn: String(wdIdx + 2), gridRow: String(sec) }"
                    />
                  </template>

                  <!-- Single continuous spanning course blocks -->
                  <button
                    v-for="item in placedMiniCourses"
                    :key="`mini-course-${item.course.id}`"
                    type="button"
                    data-testid="hud-timetable-course-cell"
                    :data-course-id="item.course.id"
                    :data-start-section="String(item.startRow)"
                    :data-end-section="String(item.endRowExclusive - 1)"
                    :data-course-current="item.course.isCurrent ? 'true' : 'false'"
                    :data-course-next="item.course.isNext ? 'true' : 'false'"
                    class="relative z-10 h-full w-full overflow-hidden rounded-[4px] px-0.5 flex flex-col items-center justify-center text-center hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    :class="resolveCourseCellClasses(item.course)"
                    :style="{
                      gridColumn: String(item.columnIndex),
                      gridRow: `${item.startRow} / ${item.endRowExclusive}`,
                    }"
                    @mouseenter="hoveredCourse = item.course"
                    @mouseleave="hoveredCourse = null"
                    @click="handleOpenRoute('/workbench')"
                  >
                    <span class="w-full truncate text-[9px] tracking-tight leading-tight">
                      {{ item.course.shortName }}
                    </span>
                    <span
                      v-if="item.endRowExclusive - item.startRow >= 3"
                      class="hud-tabular w-full truncate text-[7.5px] leading-none opacity-75 mt-0.5"
                    >
                      {{ item.sectionSpanLabel }}节
                    </span>
                  </button>
                </div>

                <!-- Unauthenticated subtle CTA overlay when 0 courses loaded -->
                <div
                  v-if="!isBoardAuthenticated && board.weekTimetable.courses.length === 0"
                  class="pointer-events-none absolute inset-x-2 bottom-2 top-[44px] flex items-center justify-center"
                >
                  <button
                    type="button"
                    data-testid="hud-timetable-auth-cta"
                    class="pointer-events-auto rounded-full border border-[#0a84ff]/35 bg-[#161618]/90 px-3 py-1 text-[10.5px] font-medium text-[#64a8ff] hover:bg-[#0a84ff]/20 hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleOpenAuth"
                  >
                    一键同济认证同步课表
                  </button>
                </div>
              </div>

              <!-- Modules 3 & 4: 一卡通余额 + 宿舍水电余额 (h-[70px]) -->
              <div class="h-[70px] shrink-0 grid grid-cols-2 gap-2 overflow-hidden">
                <!-- Module 3: 一卡通余额 -->
                <div
                  data-testid="hud-module-card"
                  class="h-full rounded-[10px] border border-[var(--hud-border)] bg-white/[0.04] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] px-2.5 py-1.5 flex flex-col justify-between overflow-hidden"
                >
                  <div class="flex items-center justify-between gap-1 overflow-hidden">
                    <span class="truncate text-[10.5px] font-medium text-[#98989d]">
                      一卡通
                    </span>
                    <span
                      class="h-1.5 w-1.5 shrink-0 rounded-full"
                      :class="
                        formattedCardBalance !== '--' ? 'bg-[#3ddc84]' : 'bg-[#98989d]'
                      "
                      aria-hidden="true"
                    />
                  </div>

                  <div
                    data-testid="hud-card-balance-value"
                    class="hud-tabular truncate text-[16px] font-bold leading-none text-[#f5f5f7]"
                  >
                    {{ formattedCardBalance }}
                  </div>

                  <div class="truncate text-[9.5px] leading-none text-[#98989d]">
                    {{ board.cardBalance.subtitle }}
                  </div>
                </div>

                <!-- Module 4: 宿舍水电余额 -->
                <div
                  data-testid="hud-module-dorm"
                  class="h-full rounded-[10px] border border-[var(--hud-border)] bg-white/[0.04] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] px-2.5 py-1.5 flex flex-col justify-between overflow-hidden"
                >
                  <div class="flex items-center justify-between gap-1 overflow-hidden">
                    <span class="shrink-0 text-[10.5px] font-medium text-[#98989d]">
                      宿舍水电
                    </span>
                    <span
                      class="h-1.5 w-1.5 shrink-0 rounded-full"
                      :class="
                        board.dormBalance.status === 'ok'
                          ? 'bg-[#3ddc84]'
                          : board.dormBalance.status === 'partial'
                            ? 'bg-[#ffd23f]'
                            : 'bg-[#98989d]'
                      "
                      aria-hidden="true"
                    />
                  </div>

                  <button
                    v-if="isDormUnconfigured"
                    type="button"
                    data-testid="hud-dorm-bind-btn"
                    class="truncate text-left text-[12px] font-semibold leading-tight text-[#64a8ff] hover:underline hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleOpenRoute('/settings')"
                  >
                    绑定寝室 &gt;
                  </button>
                  <div
                    v-else
                    data-testid="hud-dorm-balance-value"
                    class="hud-tabular truncate text-[11.5px] font-semibold leading-tight text-[#f5f5f7]"
                  >
                    {{ formattedDormBalance }}
                  </div>

                  <div class="truncate text-[9.5px] leading-none text-[#98989d]">
                    {{
                      isDormUnconfigured
                        ? board.dormBalance.notice ?? "前往设置绑定寝室"
                        : board.dormBalance.roomLabel
                    }}
                  </div>
                </div>
              </div>
            </div>

            <!-- Right Column: Module 2 (Canvas 待办 157px) + Module 5 (YourTJ 热门 157px) -->
            <div
              class="hud-stagger-2 flex h-full min-h-0 flex-col gap-2 overflow-hidden"
              :class="state2ModuleEntranceClass"
            >
              <!-- Module 2: Canvas 待办 (h-[157px], strictly max 3 items) -->
              <div
                data-testid="hud-module-canvas"
                class="h-[157px] shrink-0 rounded-[10px] border border-[var(--hud-border)] bg-white/[0.04] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] p-2 flex flex-col overflow-hidden"
              >
                <div class="h-[20px] shrink-0 flex items-center justify-between gap-1.5 overflow-hidden">
                  <span class="truncate text-[11px] font-semibold text-[#f5f5f7]">
                    Canvas 待办
                  </span>
                  <span
                    data-testid="hud-canvas-pending-pill"
                    class="hud-tabular shrink-0 rounded-full px-1.5 py-0.5 text-[9.5px] font-medium"
                    :class="
                      board.canvasTodos.totalPending > 0
                        ? 'bg-[#0a84ff]/18 text-[#64a8ff]'
                        : 'bg-white/[0.06] text-[#98989d]'
                    "
                  >
                    {{
                      !isBoardAuthenticated && cappedCanvasTodos.length === 0
                        ? "待登录"
                        : `${board.canvasTodos.totalPending} 项`
                    }}
                  </span>
                </div>

                <div
                  v-if="cappedCanvasTodos.length > 0"
                  class="mt-1 flex-1 min-h-0 flex flex-col gap-0.5 overflow-hidden"
                >
                  <button
                    v-for="todo in cappedCanvasTodos"
                    :key="todo.id"
                    type="button"
                    data-testid="hud-canvas-todo-row"
                    class="h-[36px] w-full shrink-0 overflow-hidden rounded-[6px] px-1.5 flex items-center justify-between gap-1.5 text-left hover:bg-white/[0.07] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleCanvasItemClick(todo)"
                  >
                    <div class="min-w-0 flex-1 overflow-hidden leading-tight">
                      <div class="truncate text-[11px] font-medium text-[#f5f5f7]">
                        {{ todo.title }}
                      </div>
                      <div class="truncate text-[9.5px] text-[#98989d]">
                        {{ todo.courseName }}
                      </div>
                    </div>
                    <span
                      class="hud-tabular shrink-0 rounded-[4px] px-1.5 py-0.5 text-[9.5px] font-medium leading-none"
                      :class="resolveUrgencyBadgeClasses(todo.urgency)"
                    >
                      {{ todo.dueLabel }}
                    </span>
                  </button>
                </div>

                <div
                  v-else
                  class="mt-1 flex-1 min-h-0 flex items-center justify-center overflow-hidden"
                >
                  <button
                    v-if="!isBoardAuthenticated || board.canvasTodos.status === 'login_required'"
                    type="button"
                    data-testid="hud-canvas-auth-cta"
                    class="rounded-full border border-[#0a84ff]/35 bg-[#0a84ff]/14 px-2.5 py-1 text-[10.5px] font-medium text-[#64a8ff] hover:bg-[#0a84ff]/24 hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleOpenAuth"
                  >
                    登录同步 Canvas 作业
                  </button>
                  <span v-else class="truncate text-[10.5px] text-[#98989d]">
                    近期无待交作业
                  </span>
                </div>
              </div>

              <!-- Module 5: YourTJ 热门 (h-[157px], strictly max 3 items) -->
              <div
                data-testid="hud-module-yourtj"
                class="h-[157px] shrink-0 rounded-[10px] border border-[var(--hud-border)] bg-white/[0.04] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)] p-2 flex flex-col overflow-hidden"
              >
                <div class="h-[20px] shrink-0 flex items-center justify-between gap-1.5 overflow-hidden">
                  <span class="truncate text-[11px] font-semibold text-[#f5f5f7]">
                    YourTJ 热门
                  </span>
                  <button
                    type="button"
                    data-testid="hud-yourtj-domain-link"
                    class="shrink-0 text-[9.5px] text-[#98989d] hover:text-[#f5f5f7] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleOpenExternal(board.yourtjHot.officialUrl)"
                  >
                    f.yourtj.de
                  </button>
                </div>

                <div
                  v-if="cappedYourtjHot.length > 0"
                  class="mt-1 flex-1 min-h-0 flex flex-col gap-0.5 overflow-hidden"
                >
                  <button
                    v-for="post in cappedYourtjHot"
                    :key="post.id"
                    type="button"
                    data-testid="hud-yourtj-hot-row"
                    class="h-[36px] w-full shrink-0 overflow-hidden rounded-[6px] px-1.5 flex items-center justify-between gap-1.5 text-left hover:bg-white/[0.07] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleYourtjItemClick(post)"
                  >
                    <div class="min-w-0 flex-1 overflow-hidden leading-tight">
                      <div class="truncate text-[11px] font-medium text-[#f5f5f7]">
                        {{ post.title }}
                      </div>
                      <div class="truncate text-[9.5px] text-[#98989d]">
                        {{ post.category }}
                      </div>
                    </div>
                    <span
                      class="hud-tabular shrink-0 rounded-[4px] bg-white/[0.06] px-1.5 py-0.5 text-[9.5px] font-medium leading-none text-[#98989d]"
                    >
                      {{ post.replyCount }}评
                    </span>
                  </button>
                </div>

                <div
                  v-else
                  class="mt-1 flex-1 min-h-0 flex items-center justify-center overflow-hidden"
                >
                  <button
                    type="button"
                    class="truncate text-[10.5px] text-[#98989d] hover:text-[#f5f5f7] active:scale-[0.985] transition-all duration-150 cursor-pointer"
                    @click="handleOpenExternal(board.yourtjHot.officialUrl)"
                  >
                    查看 YourTJ 社区热榜 ↗
                  </button>
                </div>
              </div>
            </div>
          </div>

          <!-- 3. Bottom Module 6: Inline Assistant Chat (h-[72px], #82aaff glowing outline while AI streaming) -->
          <div
            data-testid="hud-module-chat"
            :data-streaming="isChatStreaming ? 'true' : 'false'"
            class="hud-stagger-3 h-[72px] shrink-0 rounded-[10px] border bg-[#1c1c1e] px-2.5 py-1.5 flex flex-col justify-between overflow-hidden transition-[border-color,box-shadow] duration-200"
            :class="[
              state2ModuleEntranceClass,
              isChatStreaming
                ? 'border-[#82aaff]/75 shadow-[0_0_16px_rgba(130,170,255,0.28),inset_0_1px_0_rgba(130,170,255,0.26)]'
                : 'border-[var(--hud-border)] shadow-[inset_0_1px_0_rgba(255,255,255,0.08)]',
            ]"
          >
            <!-- Top Line (h-[24px]): Streaming/Verified Reply Preview OR Quick Prompt Chips -->
            <div
              v-if="showInlineReplyBar"
              data-testid="hud-inline-reply-bar"
              class="h-[24px] shrink-0 flex items-center justify-between gap-2 overflow-hidden"
            >
              <div class="min-w-0 flex flex-1 items-center gap-1.5 overflow-hidden">
                <span
                  class="h-1.5 w-1.5 shrink-0 rounded-full"
                  :class="
                    inlineChatError !== null
                      ? 'bg-[#ff453a]'
                      : isChatStreaming
                        ? 'bg-[#82aaff] hud-status-dot-pulse'
                        : 'bg-[#3ddc84]'
                  "
                  aria-hidden="true"
                />
                <span
                  data-testid="hud-inline-reply-text"
                  class="min-w-0 truncate text-[11px]"
                  :class="
                    inlineChatError !== null ? 'text-[#ff6961]' : 'text-[#f5f5f7]'
                  "
                >
                  {{ sanitizedInlineReply }}
                </span>
              </div>

              <button
                type="button"
                data-testid="hud-inline-continue-btn"
                class="shrink-0 text-[10px] font-medium text-[#64a8ff] hover:underline hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                @click="handleContinueInFullWindow"
              >
                继续对话 ↗
              </button>
            </div>

            <div
              v-else
              data-testid="hud-inline-prompt-chips"
              class="h-[24px] shrink-0 flex items-center gap-1.5 overflow-hidden"
            >
              <button
                v-for="chip in QUICK_PROMPT_CHIPS"
                :key="chip.id"
                type="button"
                data-testid="hud-inline-prompt-chip"
                class="h-[20px] shrink-0 rounded-full border border-white/[0.1] bg-white/[0.05] px-2 text-[10px] font-medium text-[#98989d] hover:border-[#0a84ff]/40 hover:bg-[#0a84ff]/15 hover:text-[#f5f5f7] hover:brightness-110 active:scale-[0.985] transition-all duration-150 cursor-pointer"
                @click="handlePromptChipClick(chip)"
              >
                {{ chip.label }}
              </button>
            </div>

            <!-- Bottom Line (h-[30px]): Compact Input + Circular Blue Send Button -->
            <form
              data-testid="hud-inline-chat-form"
              class="h-[30px] shrink-0 flex items-center gap-1.5 overflow-hidden"
              @submit.prevent="submitInlineQuestion()"
            >
              <input
                ref="chatInputRef"
                v-model="chatDraft"
                type="text"
                data-testid="hud-inline-chat-input"
                placeholder="向同济助手提问，Enter 发送..."
                autocomplete="off"
                class="h-[26px] min-w-0 flex-1 rounded-[7px] border border-white/[0.08] bg-black/35 px-2.5 text-[11.5px] text-[#f5f5f7] placeholder:text-[#6e6e73] focus:border-[#0a84ff]/65 focus:outline-none"
                @focus="handleChatInputFocus"
                @blur="handleChatInputBlur"
              />
              <button
                type="submit"
                data-testid="hud-inline-chat-send"
                aria-label="发送提问"
                :disabled="isChatStreaming"
                class="inline-flex h-[24px] w-[24px] shrink-0 items-center justify-center rounded-full bg-[#0a84ff] text-[12px] font-bold leading-none text-white hover:bg-[#2190ff] hover:brightness-110 active:scale-[0.985] disabled:opacity-50 transition-all duration-150 cursor-pointer"
              >
                ↑
              </button>
            </form>
          </div>
        </section>
      </div>
  </div>
</template>

<style scoped>
.hud-edge-root {
  --hud-border: rgba(255, 255, 255, 0.11);
  --hud-border-strong: rgba(255, 255, 255, 0.18);
}

.hud-obsidian-strip {
  background-color: #111216;
}

.hud-obsidian-panel {
  background:
    radial-gradient(90% 45% at 100% 0%, rgba(255, 255, 255, 0.055), transparent 60%),
    rgba(20, 21, 25, 0.97);
}

.hud-tabular {
  font-variant-numeric: tabular-nums;
  font-feature-settings: "tnum" 1;
}

.hud-vertical-upright {
  writing-mode: vertical-rl;
  text-orientation: upright;
  letter-spacing: 0.08em;
}

.hud-origin-right {
  transform-origin: right center;
}

.hud-origin-left {
  transform-origin: left center;
}

/* Pre-warmed 120Hz GPU-only State 1 <-> State 2 continuous morph (zero v-if mount lag, zero flex collision) */
.hud-state1-shell {
  backface-visibility: hidden;
  will-change: transform, opacity;
}

.hud-state1-visible {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  transform: translate3d(0, -50%, 0) scale3d(1, 1, 1);
  transition:
    transform 220ms cubic-bezier(0.22, 1, 0.36, 1) 60ms,
    opacity 150ms ease-out 60ms,
    visibility 0ms linear 50ms;
}

.hud-state1-hidden {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translate3d(0, -50%, 0) scale3d(0.94, 0.94, 1);
  transition:
    transform 140ms cubic-bezier(0.22, 1, 0.36, 1),
    opacity 100ms ease-out,
    visibility 0ms linear 105ms;
}

.hud-state2-shell {
  backface-visibility: hidden;
  will-change: transform, opacity;
}

.hud-state2-visible {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  transform: translate3d(0, -50%, 0) scale3d(1, 1, 1);
  transition:
    transform 320ms cubic-bezier(0.22, 1, 0.36, 1),
    opacity 180ms cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0ms linear 0ms;
}

.hud-state2-hidden {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transition:
    transform 200ms cubic-bezier(0.32, 0.72, 0, 1),
    opacity 150ms ease-out,
    visibility 0ms linear 200ms;
}

.hud-shell-edge-right.hud-state2-hidden {
  transform: translate3d(18px, -50%, 0) scale3d(0.88, 0.88, 1);
}

.hud-shell-edge-left.hud-state2-hidden {
  transform: translate3d(-18px, -50%, 0) scale3d(0.88, 0.88, 1);
}

/* Crisp subtle content glide synced with uniform 0.88 -> 1.0 AgentHUD bloom */
.hud-inner-visible {
  opacity: 1;
  transform: translate3d(0, 0, 0);
  transition:
    opacity 190ms cubic-bezier(0.22, 1, 0.36, 1) 45ms,
    transform 240ms cubic-bezier(0.22, 1, 0.36, 1) 35ms;
}

.hud-inner-hidden-right {
  opacity: 0;
  transform: translate3d(6px, 0, 0);
  transition:
    opacity 95ms ease-out,
    transform 120ms ease-out;
}

.hud-inner-hidden-left {
  opacity: 0;
  transform: translate3d(-6px, 0, 0);
  transition:
    opacity 95ms ease-out,
    transform 120ms ease-out;
}

.hud-stagger-0 {
  transition-delay: 25ms;
}

.hud-stagger-1 {
  transition-delay: 42ms;
}

.hud-stagger-2 {
  transition-delay: 56ms;
}

.hud-stagger-3 {
  transition-delay: 70ms;
}

.hud-inner-hidden-right.hud-stagger-0,
.hud-inner-hidden-right.hud-stagger-1,
.hud-inner-hidden-right.hud-stagger-2,
.hud-inner-hidden-right.hud-stagger-3,
.hud-inner-hidden-left.hud-stagger-0,
.hud-inner-hidden-left.hud-stagger-1,
.hud-inner-hidden-left.hud-stagger-2,
.hud-inner-hidden-left.hud-stagger-3 {
  transition-delay: 0ms;
}

@keyframes hudStatusPulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.76;
  }
}

.hud-status-dot-pulse {
  animation: hudStatusPulse 2s ease-in-out infinite;
}

@media (prefers-reduced-motion: reduce) {
  .hud-state1-pill,
  .hud-state1-shell,
  .hud-state2-panel,
  .hud-state2-shell,
  .hud-inner-visible,
  .hud-inner-hidden-right,
  .hud-inner-hidden-left {
    transition-duration: 0.01ms;
    transition-delay: 0ms;
  }

  .hud-status-dot-pulse {
    animation: none;
  }
}
</style>
