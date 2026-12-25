import {
  type ConversationId,
  type SceneCode,
  type TongjiSiteStatuses,
  type UserProfile,
  isConversationId,
  isSceneCode,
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
  readOptionalNumber,
  readOptionalString,
  readRequiredString,
} from "./guards";

export const HUD_LEVELS = ["ok", "warning", "critical", "idle"] as const;
export type HudLevel = (typeof HUD_LEVELS)[number];

export const HUD_VITAL_RING_IDS = [
  "jw_schedule",
  "canvas_homework",
  "library_space",
  "campus_card",
  "shuttle_notices",
] as const;
export type HudVitalRingId = (typeof HUD_VITAL_RING_IDS)[number];

export const HUD_ALERT_KINDS = [
  "pending_change",
  "deadline",
  "auth_required",
  "shuttle",
  "event_update",
] as const;
export type HudAlertKind = (typeof HUD_ALERT_KINDS)[number];

export const HUD_ALERT_SEVERITIES = ["warning", "critical", "info", "ok"] as const;
export type HudAlertSeverity = (typeof HUD_ALERT_SEVERITIES)[number];

export const HUD_PULSE_CATEGORIES = [
  "schedule",
  "homework",
  "notice",
  "life",
  "community",
] as const;
export type HudPulseCategory = (typeof HUD_PULSE_CATEGORIES)[number];

export const HUD_STAT_RANGES = ["today", "7d", "semester", "eval"] as const;
export type HudStatRange = (typeof HUD_STAT_RANGES)[number];

export const HUD_KPI_ACCENTS = ["ok", "warning", "critical", "turn", "peach"] as const;
export type HudKpiAccent = (typeof HUD_KPI_ACCENTS)[number];

export const HUD_EVAL_SOURCES = ["live_eval_runs", "baseline_reference"] as const;
export type HudEvalSource = (typeof HUD_EVAL_SOURCES)[number];

export type HudHeatmapLevel = 0 | 1 | 2 | 3 | 4;

export interface HudTongjiIamStatus {
  readonly cliInstalled: boolean;
  readonly sites: TongjiSiteStatuses;
  readonly checkedAt: string;
  readonly statusLabel: string;
}

export interface HudSemesterWeek {
  readonly semester: string;
  readonly week: number | null;
  readonly label: string;
  readonly date: string;
}

export interface HudVitalRingItem {
  readonly id: HudVitalRingId;
  readonly label: string;
  readonly shortLabel: string;
  readonly level: HudLevel;
  readonly percent: number | null;
  readonly figure: string;
  readonly detail: string;
  readonly subdetail: string;
  readonly officialUrl: string;
}

export interface HudAlertItem {
  readonly id: string;
  readonly kind: HudAlertKind;
  readonly severity: HudAlertSeverity;
  readonly badge: string;
  readonly title: string;
  readonly summary: string;
  readonly commandPreview: string | null;
  readonly primaryActionLabel: string;
  readonly primaryActionRoute: string | null;
  readonly secondaryActionLabel: string | null;
  readonly officialUrl: string | null;
  readonly createdAt: string | null;
}

export interface HudRecentSessionItem {
  readonly conversationId: ConversationId;
  readonly title: string;
  readonly sceneFilter: SceneCode | null;
  readonly turnCount: number;
  readonly lastResultType: string | null;
  readonly updatedAt: string;
}

export interface HudPulseItem {
  readonly id: string;
  readonly category: HudPulseCategory;
  readonly title: string;
  readonly subtitle: string;
  readonly statusBadge: string;
  readonly level: HudLevel;
  readonly askPrompt: string;
  readonly officialUrl: string | null;
}

export interface HudSnapshot {
  readonly generatedAt: string;
  readonly hostLabel: string;
  readonly appAuthenticated: boolean;
  readonly user: UserProfile | null;
  readonly tongjiIam: HudTongjiIamStatus;
  readonly semesterWeek: HudSemesterWeek;
  readonly vitalRings: readonly HudVitalRingItem[];
  readonly activeAlerts: readonly HudAlertItem[];
  readonly recentSessions: readonly HudRecentSessionItem[];
  readonly pulseItems: readonly HudPulseItem[];
}

export interface HudStatKpiItem {
  readonly id: string;
  readonly label: string;
  readonly value: string;
  readonly subtext: string;
  readonly accent: HudKpiAccent;
  readonly sparkline: readonly number[];
}

export interface HudHeatmapCell {
  readonly week: number;
  readonly weekday: number;
  readonly date: string;
  readonly count: number;
  readonly level: HudHeatmapLevel;
  readonly courses: number;
  readonly deadlines: number;
  readonly events: number;
  readonly summary: string;
}

export interface HudHeatmapSummary {
  readonly activeDays: number;
  readonly totalDays: number;
  readonly dailyAvg: number;
  readonly peakLabel: string;
  readonly streakDays: number;
}

export interface HudDailyBarItem {
  readonly label: string;
  readonly schedule: number;
  readonly homework: number;
  readonly ragQa: number;
  readonly campusLife: number;
}

export interface HudEvalModeMetric {
  readonly mode: string;
  readonly hitRate: number;
  readonly citationAccuracy: number;
  readonly refusalAccuracy: number;
  readonly p95LatencyMs: number;
}

export interface HudEvalComparison {
  readonly datasetVersion: string;
  readonly totalCases: number;
  readonly source: HudEvalSource;
  readonly modes: readonly HudEvalModeMetric[];
}

export interface HudSourceShareItem {
  readonly id: string;
  readonly label: string;
  readonly count: number;
  readonly sharePercent: number;
  readonly color: string;
  readonly detail: string;
}

export interface HudStatistics {
  readonly range: HudStatRange;
  readonly generatedAt: string;
  readonly semesterLabel: string;
  readonly currentWeek: number;
  readonly kpis: readonly HudStatKpiItem[];
  readonly heatmapCells: readonly HudHeatmapCell[];
  readonly heatmapSummary: HudHeatmapSummary;
  readonly dailyBars: readonly HudDailyBarItem[];
  readonly evalComparison: HudEvalComparison;
  readonly sourceShare: readonly HudSourceShareItem[];
}

function isHudLevel(value: unknown): value is HudLevel {
  return typeof value === "string" && HUD_LEVELS.some((item) => item === value);
}

function isHudVitalRingId(value: unknown): value is HudVitalRingId {
  return typeof value === "string" && HUD_VITAL_RING_IDS.some((item) => item === value);
}

function isHudAlertKind(value: unknown): value is HudAlertKind {
  return typeof value === "string" && HUD_ALERT_KINDS.some((item) => item === value);
}

function isHudAlertSeverity(value: unknown): value is HudAlertSeverity {
  return typeof value === "string" && HUD_ALERT_SEVERITIES.some((item) => item === value);
}

function isHudPulseCategory(value: unknown): value is HudPulseCategory {
  return typeof value === "string" && HUD_PULSE_CATEGORIES.some((item) => item === value);
}

function isHudStatRange(value: unknown): value is HudStatRange {
  return typeof value === "string" && HUD_STAT_RANGES.some((item) => item === value);
}

function isHudKpiAccent(value: unknown): value is HudKpiAccent {
  return typeof value === "string" && HUD_KPI_ACCENTS.some((item) => item === value);
}

function isHudEvalSource(value: unknown): value is HudEvalSource {
  return typeof value === "string" && HUD_EVAL_SOURCES.some((item) => item === value);
}

function isHudHeatmapLevel(value: unknown): value is HudHeatmapLevel {
  return value === 0 || value === 1 || value === 2 || value === 3 || value === 4;
}

function readRequiredNumber(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<number> {
  const raw = obj[key];
  if (typeof raw === "number" && Number.isFinite(raw)) {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a finite number` };
}

function readStringAllowEmpty(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<string> {
  const raw = obj[key];
  if (typeof raw === "string") {
    return { ok: true, value: raw };
  }
  return { ok: false, reason: `Field "${key}" must be a string` };
}

function readNumberArray(
  obj: Record<string, unknown>,
  key: string,
): ParseResult<readonly number[]> {
  const raw = obj[key];
  if (!Array.isArray(raw)) {
    return { ok: false, reason: `Field "${key}" must be an array of numbers` };
  }
  const values: number[] = [];
  for (const item of raw) {
    if (typeof item !== "number" || !Number.isFinite(item)) {
      return { ok: false, reason: `Field "${key}" contains non-numeric element` };
    }
    values.push(item);
  }
  return { ok: true, value: values };
}

function parseSites(raw: unknown): ParseResult<TongjiSiteStatuses> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "tongji_iam.sites must be an object" };
  }
  return {
    ok: true,
    value: {
      jw: pickFirstString(raw, ["jw"]) ?? "unknown",
      canvas: pickFirstString(raw, ["canvas"]) ?? "unknown",
      space: pickFirstString(raw, ["space"]) ?? "unknown",
      card: pickFirstString(raw, ["card"]) ?? "unknown",
    },
  };
}

function parseTongjiIam(raw: unknown): ParseResult<HudTongjiIamStatus> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "tongji_iam must be an object" };
  }
  const cliInstalled = readBoolean(raw, "cli_installed");
  if (!cliInstalled.ok) return cliInstalled;
  const sites = parseSites(raw["sites"]);
  if (!sites.ok) return sites;
  const checkedAt = readRequiredString(raw, "checked_at");
  if (!checkedAt.ok) return checkedAt;
  const statusLabel = readRequiredString(raw, "status_label");
  if (!statusLabel.ok) return statusLabel;
  return {
    ok: true,
    value: {
      cliInstalled: cliInstalled.value,
      sites: sites.value,
      checkedAt: checkedAt.value,
      statusLabel: statusLabel.value,
    },
  };
}

function parseSemesterWeek(raw: unknown): ParseResult<HudSemesterWeek> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "semester_week must be an object" };
  }
  const semester = readRequiredString(raw, "semester");
  if (!semester.ok) return semester;
  const week = readOptionalNumber(raw, "week");
  if (!week.ok) return week;
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const date = readRequiredString(raw, "date");
  if (!date.ok) return date;
  return {
    ok: true,
    value: {
      semester: semester.value,
      week: week.value,
      label: label.value,
      date: date.value,
    },
  };
}

function parseVitalRing(raw: unknown): ParseResult<HudVitalRingItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "vital_rings item must be an object" };
  }
  const id = raw["id"];
  if (!isHudVitalRingId(id)) {
    return { ok: false, reason: "Invalid vital_rings item id" };
  }
  const level = raw["level"];
  if (!isHudLevel(level)) {
    return { ok: false, reason: "Invalid vital_rings item level" };
  }
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const shortLabel = readRequiredString(raw, "short_label");
  if (!shortLabel.ok) return shortLabel;
  const percent = readOptionalNumber(raw, "percent");
  if (!percent.ok) return percent;
  const figure = readRequiredString(raw, "figure");
  if (!figure.ok) return figure;
  const detail = readStringAllowEmpty(raw, "detail");
  if (!detail.ok) return detail;
  const subdetail = readStringAllowEmpty(raw, "subdetail");
  if (!subdetail.ok) return subdetail;
  const officialUrl = readRequiredString(raw, "official_url");
  if (!officialUrl.ok) return officialUrl;

  return {
    ok: true,
    value: {
      id,
      label: label.value,
      shortLabel: shortLabel.value,
      level,
      percent: percent.value,
      figure: figure.value,
      detail: detail.value,
      subdetail: subdetail.value,
      officialUrl: officialUrl.value,
    },
  };
}

function parseAlertItem(raw: unknown): ParseResult<HudAlertItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "active_alerts item must be an object" };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const kind = raw["kind"];
  if (!isHudAlertKind(kind)) {
    return { ok: false, reason: "Invalid active_alerts kind" };
  }
  const severity = raw["severity"];
  if (!isHudAlertSeverity(severity)) {
    return { ok: false, reason: "Invalid active_alerts severity" };
  }
  const badge = readRequiredString(raw, "badge");
  if (!badge.ok) return badge;
  const title = readRequiredString(raw, "title");
  if (!title.ok) return title;
  const summary = readRequiredString(raw, "summary");
  if (!summary.ok) return summary;
  const commandPreview = readOptionalString(raw, "command_preview");
  if (!commandPreview.ok) return commandPreview;
  const primaryActionLabel = readRequiredString(raw, "primary_action_label");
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
      severity,
      badge: badge.value,
      title: title.value,
      summary: summary.value,
      commandPreview: commandPreview.value,
      primaryActionLabel: primaryActionLabel.value,
      primaryActionRoute: primaryActionRoute.value,
      secondaryActionLabel: secondaryActionLabel.value,
      officialUrl: officialUrl.value,
      createdAt: createdAt.value,
    },
  };
}

function parseRecentSession(raw: unknown): ParseResult<HudRecentSessionItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "recent_sessions item must be an object" };
  }
  const rawConvId = raw["conversation_id"] ?? raw["id"];
  if (typeof rawConvId !== "string" || !isConversationId(rawConvId)) {
    return { ok: false, reason: "Invalid recent_sessions conversation_id UUID" };
  }
  const title = readRequiredString(raw, "title");
  if (!title.ok) return title;

  const sceneRaw = raw["scene_filter"];
  let sceneFilter: SceneCode | null = null;
  if (sceneRaw !== undefined && sceneRaw !== null) {
    if (typeof sceneRaw !== "string" || !isSceneCode(sceneRaw)) {
      return { ok: false, reason: "Invalid recent_sessions scene_filter" };
    }
    sceneFilter = sceneRaw;
  }

  const turnCount = readRequiredNumber(raw, "turn_count");
  if (!turnCount.ok) return turnCount;
  const lastResultType = readOptionalString(raw, "last_result_type");
  if (!lastResultType.ok) return lastResultType;
  const updatedAt = readRequiredString(raw, "updated_at");
  if (!updatedAt.ok) return updatedAt;

  return {
    ok: true,
    value: {
      conversationId: rawConvId,
      title: title.value,
      sceneFilter,
      turnCount: turnCount.value,
      lastResultType: lastResultType.value,
      updatedAt: updatedAt.value,
    },
  };
}

function parsePulseItem(raw: unknown): ParseResult<HudPulseItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "pulse_items entry must be an object" };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const category = raw["category"];
  if (!isHudPulseCategory(category)) {
    return { ok: false, reason: "Invalid pulse_items category" };
  }
  const level = raw["level"];
  if (!isHudLevel(level)) {
    return { ok: false, reason: "Invalid pulse_items level" };
  }
  const title = readRequiredString(raw, "title");
  if (!title.ok) return title;
  const subtitle = readStringAllowEmpty(raw, "subtitle");
  if (!subtitle.ok) return subtitle;
  const statusBadge = readRequiredString(raw, "status_badge");
  if (!statusBadge.ok) return statusBadge;
  const askPrompt = readRequiredString(raw, "ask_prompt");
  if (!askPrompt.ok) return askPrompt;
  const officialUrl = readOptionalString(raw, "official_url");
  if (!officialUrl.ok) return officialUrl;

  return {
    ok: true,
    value: {
      id: id.value,
      category,
      title: title.value,
      subtitle: subtitle.value,
      statusBadge: statusBadge.value,
      level,
      askPrompt: askPrompt.value,
      officialUrl: officialUrl.value,
    },
  };
}

export function parseHudSnapshot(raw: unknown): ParseResult<HudSnapshot> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "HudSnapshot payload must be an object" };
  }
  const generatedAt = readRequiredString(raw, "generated_at");
  if (!generatedAt.ok) return generatedAt;
  const hostLabel = readRequiredString(raw, "host_label");
  if (!hostLabel.ok) return hostLabel;
  const appAuthenticated = readBoolean(raw, "app_authenticated");
  if (!appAuthenticated.ok) return appAuthenticated;

  let user: UserProfile | null = null;
  if (raw["user"] !== undefined && raw["user"] !== null) {
    const parsedUser = parseUserProfile(raw["user"]);
    if (!parsedUser.ok) return parsedUser;
    user = parsedUser.value;
  }

  const tongjiIam = parseTongjiIam(raw["tongji_iam"]);
  if (!tongjiIam.ok) return tongjiIam;

  const semesterWeek = parseSemesterWeek(raw["semester_week"]);
  if (!semesterWeek.ok) return semesterWeek;

  const ringsRaw = raw["vital_rings"];
  if (!Array.isArray(ringsRaw)) {
    return { ok: false, reason: "vital_rings must be an array" };
  }
  const vitalRings: HudVitalRingItem[] = [];
  for (const entry of ringsRaw) {
    const parsed = parseVitalRing(entry);
    if (!parsed.ok) return parsed;
    vitalRings.push(parsed.value);
  }

  const alertsRaw = raw["active_alerts"];
  if (!Array.isArray(alertsRaw)) {
    return { ok: false, reason: "active_alerts must be an array" };
  }
  const activeAlerts: HudAlertItem[] = [];
  for (const entry of alertsRaw) {
    const parsed = parseAlertItem(entry);
    if (!parsed.ok) return parsed;
    activeAlerts.push(parsed.value);
  }

  const sessionsRaw = raw["recent_sessions"];
  if (!Array.isArray(sessionsRaw)) {
    return { ok: false, reason: "recent_sessions must be an array" };
  }
  const recentSessions: HudRecentSessionItem[] = [];
  for (const entry of sessionsRaw) {
    const parsed = parseRecentSession(entry);
    if (!parsed.ok) return parsed;
    recentSessions.push(parsed.value);
  }

  const pulseRaw = raw["pulse_items"];
  if (!Array.isArray(pulseRaw)) {
    return { ok: false, reason: "pulse_items must be an array" };
  }
  const pulseItems: HudPulseItem[] = [];
  for (const entry of pulseRaw) {
    const parsed = parsePulseItem(entry);
    if (!parsed.ok) return parsed;
    pulseItems.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      generatedAt: generatedAt.value,
      hostLabel: hostLabel.value,
      appAuthenticated: appAuthenticated.value,
      user,
      tongjiIam: tongjiIam.value,
      semesterWeek: semesterWeek.value,
      vitalRings,
      activeAlerts,
      recentSessions,
      pulseItems,
    },
  };
}

function parseKpiItem(raw: unknown): ParseResult<HudStatKpiItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "kpis item must be an object" };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const value = readRequiredString(raw, "value");
  if (!value.ok) return value;
  const subtext = readStringAllowEmpty(raw, "subtext");
  if (!subtext.ok) return subtext;
  const accent = raw["accent"];
  if (!isHudKpiAccent(accent)) {
    return { ok: false, reason: "Invalid kpis accent" };
  }
  const sparkline = readNumberArray(raw, "sparkline");
  if (!sparkline.ok) return sparkline;

  return {
    ok: true,
    value: {
      id: id.value,
      label: label.value,
      value: value.value,
      subtext: subtext.value,
      accent,
      sparkline: sparkline.value,
    },
  };
}

function parseHeatmapCell(raw: unknown): ParseResult<HudHeatmapCell> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "heatmap_cells item must be an object" };
  }
  const week = readRequiredNumber(raw, "week");
  if (!week.ok) return week;
  const weekday = readRequiredNumber(raw, "weekday");
  if (!weekday.ok) return weekday;
  const date = readRequiredString(raw, "date");
  if (!date.ok) return date;
  const count = readRequiredNumber(raw, "count");
  if (!count.ok) return count;
  const level = raw["level"];
  if (!isHudHeatmapLevel(level)) {
    return { ok: false, reason: "heatmap_cells level must be an integer 0..4" };
  }
  const courses = readRequiredNumber(raw, "courses");
  if (!courses.ok) return courses;
  const deadlines = readRequiredNumber(raw, "deadlines");
  if (!deadlines.ok) return deadlines;
  const events = readRequiredNumber(raw, "events");
  if (!events.ok) return events;
  const summary = readStringAllowEmpty(raw, "summary");
  if (!summary.ok) return summary;

  return {
    ok: true,
    value: {
      week: week.value,
      weekday: weekday.value,
      date: date.value,
      count: count.value,
      level,
      courses: courses.value,
      deadlines: deadlines.value,
      events: events.value,
      summary: summary.value,
    },
  };
}

function parseHeatmapSummary(raw: unknown): ParseResult<HudHeatmapSummary> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "heatmap_summary must be an object" };
  }
  const activeDays = readRequiredNumber(raw, "active_days");
  if (!activeDays.ok) return activeDays;
  const totalDays = readRequiredNumber(raw, "total_days");
  if (!totalDays.ok) return totalDays;
  const dailyAvg = readRequiredNumber(raw, "daily_avg");
  if (!dailyAvg.ok) return dailyAvg;
  const peakLabel = readRequiredString(raw, "peak_label");
  if (!peakLabel.ok) return peakLabel;
  const streakDays = readRequiredNumber(raw, "streak_days");
  if (!streakDays.ok) return streakDays;

  return {
    ok: true,
    value: {
      activeDays: activeDays.value,
      totalDays: totalDays.value,
      dailyAvg: dailyAvg.value,
      peakLabel: peakLabel.value,
      streakDays: streakDays.value,
    },
  };
}

function parseDailyBar(raw: unknown): ParseResult<HudDailyBarItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "daily_bars item must be an object" };
  }
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const schedule = readRequiredNumber(raw, "schedule");
  if (!schedule.ok) return schedule;
  const homework = readRequiredNumber(raw, "homework");
  if (!homework.ok) return homework;
  const ragQa = readRequiredNumber(raw, "rag_qa");
  if (!ragQa.ok) return ragQa;
  const campusLife = readRequiredNumber(raw, "campus_life");
  if (!campusLife.ok) return campusLife;

  return {
    ok: true,
    value: {
      label: label.value,
      schedule: schedule.value,
      homework: homework.value,
      ragQa: ragQa.value,
      campusLife: campusLife.value,
    },
  };
}

function parseEvalComparison(raw: unknown): ParseResult<HudEvalComparison> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "eval_comparison must be an object" };
  }
  const datasetVersion = readRequiredString(raw, "dataset_version");
  if (!datasetVersion.ok) return datasetVersion;
  const totalCases = readRequiredNumber(raw, "total_cases");
  if (!totalCases.ok) return totalCases;
  const source = raw["source"];
  if (!isHudEvalSource(source)) {
    return { ok: false, reason: "Invalid eval_comparison source" };
  }
  const modesRaw = raw["modes"];
  if (!Array.isArray(modesRaw)) {
    return { ok: false, reason: "eval_comparison.modes must be an array" };
  }
  const modes: HudEvalModeMetric[] = [];
  for (const item of modesRaw) {
    if (!isRecord(item)) {
      return { ok: false, reason: "eval_comparison mode entry must be an object" };
    }
    const mode = readRequiredString(item, "mode");
    if (!mode.ok) return mode;
    const hitRate = readRequiredNumber(item, "hit_rate");
    if (!hitRate.ok) return hitRate;
    const citationAccuracy = readRequiredNumber(item, "citation_accuracy");
    if (!citationAccuracy.ok) return citationAccuracy;
    const refusalAccuracy = readRequiredNumber(item, "refusal_accuracy");
    if (!refusalAccuracy.ok) return refusalAccuracy;
    const p95LatencyMs = readRequiredNumber(item, "p95_latency_ms");
    if (!p95LatencyMs.ok) return p95LatencyMs;
    modes.push({
      mode: mode.value,
      hitRate: hitRate.value,
      citationAccuracy: citationAccuracy.value,
      refusalAccuracy: refusalAccuracy.value,
      p95LatencyMs: p95LatencyMs.value,
    });
  }

  return {
    ok: true,
    value: {
      datasetVersion: datasetVersion.value,
      totalCases: totalCases.value,
      source,
      modes,
    },
  };
}

function parseSourceShareItem(raw: unknown): ParseResult<HudSourceShareItem> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "source_share item must be an object" };
  }
  const id = readRequiredString(raw, "id");
  if (!id.ok) return id;
  const label = readRequiredString(raw, "label");
  if (!label.ok) return label;
  const count = readRequiredNumber(raw, "count");
  if (!count.ok) return count;
  const sharePercent = readRequiredNumber(raw, "share_percent");
  if (!sharePercent.ok) return sharePercent;
  const color = readRequiredString(raw, "color");
  if (!color.ok) return color;
  const detail = readStringAllowEmpty(raw, "detail");
  if (!detail.ok) return detail;

  return {
    ok: true,
    value: {
      id: id.value,
      label: label.value,
      count: count.value,
      sharePercent: sharePercent.value,
      color: color.value,
      detail: detail.value,
    },
  };
}

export function parseHudStatistics(raw: unknown): ParseResult<HudStatistics> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "HudStatistics payload must be an object" };
  }
  const range = raw["range"];
  if (!isHudStatRange(range)) {
    return { ok: false, reason: "Invalid HudStatistics range" };
  }
  const generatedAt = readRequiredString(raw, "generated_at");
  if (!generatedAt.ok) return generatedAt;
  const semesterLabel = readRequiredString(raw, "semester_label");
  if (!semesterLabel.ok) return semesterLabel;
  const currentWeek = readRequiredNumber(raw, "current_week");
  if (!currentWeek.ok) return currentWeek;

  const kpisRaw = raw["kpis"];
  if (!Array.isArray(kpisRaw)) {
    return { ok: false, reason: "kpis must be an array" };
  }
  const kpis: HudStatKpiItem[] = [];
  for (const entry of kpisRaw) {
    const parsed = parseKpiItem(entry);
    if (!parsed.ok) return parsed;
    kpis.push(parsed.value);
  }

  const cellsRaw = raw["heatmap_cells"];
  if (!Array.isArray(cellsRaw)) {
    return { ok: false, reason: "heatmap_cells must be an array" };
  }
  const heatmapCells: HudHeatmapCell[] = [];
  for (const entry of cellsRaw) {
    const parsed = parseHeatmapCell(entry);
    if (!parsed.ok) return parsed;
    heatmapCells.push(parsed.value);
  }

  const heatmapSummary = parseHeatmapSummary(raw["heatmap_summary"]);
  if (!heatmapSummary.ok) return heatmapSummary;

  const barsRaw = raw["daily_bars"];
  if (!Array.isArray(barsRaw)) {
    return { ok: false, reason: "daily_bars must be an array" };
  }
  const dailyBars: HudDailyBarItem[] = [];
  for (const entry of barsRaw) {
    const parsed = parseDailyBar(entry);
    if (!parsed.ok) return parsed;
    dailyBars.push(parsed.value);
  }

  const evalComparison = parseEvalComparison(raw["eval_comparison"]);
  if (!evalComparison.ok) return evalComparison;

  const shareRaw = raw["source_share"];
  if (!Array.isArray(shareRaw)) {
    return { ok: false, reason: "source_share must be an array" };
  }
  const sourceShare: HudSourceShareItem[] = [];
  for (const entry of shareRaw) {
    const parsed = parseSourceShareItem(entry);
    if (!parsed.ok) return parsed;
    sourceShare.push(parsed.value);
  }

  return {
    ok: true,
    value: {
      range,
      generatedAt: generatedAt.value,
      semesterLabel: semesterLabel.value,
      currentWeek: currentWeek.value,
      kpis,
      heatmapCells,
      heatmapSummary: heatmapSummary.value,
      dailyBars,
      evalComparison: evalComparison.value,
      sourceShare,
    },
  };
}

export async function fetchHudSnapshot(
  options: FetchOptions = {},
): Promise<ParseResult<HudSnapshot>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    "/api/v1/hud/snapshot",
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseHudSnapshot(json);
}

export async function fetchHudStatistics(
  range: HudStatRange = "semester",
  options: FetchOptions = {},
): Promise<ParseResult<HudStatistics>> {
  const fetcher = options.fetcher ?? fetch;
  const response = await fetcher(
    `/api/v1/hud/statistics?range=${encodeURIComponent(range)}`,
    buildRequestInit({ signal: options.signal }),
  );
  if (!response.ok) {
    return { ok: false, reason: await readHttpErrorMessage(response) };
  }
  const json: unknown = await response.json();
  return parseHudStatistics(json);
}
