<script lang="ts">
import {
  type ParseResult,
  isRecord,
  readBoolean,
  readOptionalNumber,
  readOptionalString,
  readStringArray,
} from "../../api/guards";
import {
  type HudAppearance,
  type VitalRingLevel,
  resolveRingLevelColor,
  resolveRingLevelHex,
} from "./HudVitalRing.vue";

export type HudSurfaceMode = "notch" | "edge-left" | "edge-right";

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

const VALID_RING_LEVELS = ["ok", "warning", "critical", "idle"] as const;
const VALID_ALERT_SEVERITIES = ["warning", "critical", "info", "ok"] as const;
const VALID_ALERT_KINDS = [
  "pending_change",
  "deadline",
  "auth_required",
  "shuttle",
  "event_update",
  "offline",
] as const;
const VALID_PULSE_CATEGORIES = [
  "schedule",
  "homework",
  "notice",
  "life",
  "community",
] as const;

export function isHudSurfaceMode(value: unknown): value is HudSurfaceMode {
  return value === "notch" || value === "edge-left" || value === "edge-right";
}

export function isHudAppearance(value: unknown): value is HudAppearance {
  return value === "dark" || value === "light";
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
  if (!percent.ok) {
    return percent;
  }
  const figure = readOptionalString(raw, "figure");
  if (!figure.ok) {
    return figure;
  }
  const detail = readOptionalString(raw, "detail");
  if (!detail.ok) {
    return detail;
  }
  const subdetail = readOptionalString(raw, "subdetail");
  if (!subdetail.ok) {
    return subdetail;
  }
  const officialUrl = readOptionalString(raw, "official_url");
  if (!officialUrl.ok) {
    return officialUrl;
  }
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
      return { ok: false, reason: "Field \"user\" must be an object or null" };
    }
    const displayName = readOptionalString(rawUser, "display_name");
    if (!displayName.ok || displayName.value === null || displayName.value.trim().length === 0) {
      return { ok: false, reason: "Field \"user.display_name\" must be non-empty string" };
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
    return { ok: false, reason: "Field \"tongji_iam\" must be an object" };
  }
  const cliInstalled = readBoolean(rawIam, "cli_installed", false);
  if (!cliInstalled.ok) return cliInstalled;
  const rawSites = rawIam["sites"];
  if (!isRecord(rawSites)) {
    return { ok: false, reason: "Field \"tongji_iam.sites\" must be an object" };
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
    return { ok: false, reason: "Field \"semester_week\" must be an object" };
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
    return { ok: false, reason: "Field \"vital_rings\" must be an array" };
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
      return { ok: false, reason: "Field \"active_alerts\" must be an array" };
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
      return { ok: false, reason: "Field \"pulse_items\" must be an array" };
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
    activeAlerts: [
      {
        id: "offline-reconnect",
        kind: "offline",
        severity: "info",
        badge: "离线待机",
        title: "暂未连接到本地同济校园 HUD 服务",
        summary: "请确认本机后端已启动，或打开工作台完成同济统一身份认证。",
        commandPreview: "tongji auth status --json",
        primaryActionLabel: "✓ 打开工作台",
        primaryActionRoute: "/workbench",
        secondaryActionLabel: "同济一网通办",
        officialUrl: "https://1.tongji.edu.cn",
        createdAt: "",
      },
    ],
    pulseItems: [],
  };
}
</script>

<script setup lang="ts">
import { computed, onUnmounted, ref, useId, watch } from "vue";
import {
  AlertTriangle,
  BarChart3,
  BookOpen,
  Bus,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Compass,
  CreditCard,
  ExternalLink,
  LayoutGrid,
  Library,
  PanelLeft,
  PanelRight,
  Send,
  ShieldCheck,
  Terminal,
  X,
} from "lucide-vue-next";

import HudVitalRing, { type VitalRingPeekPayload } from "./HudVitalRing.vue";

const props = withDefaults(
  defineProps<{
    readonly snapshot: HudSnapshotData;
    readonly mode?: HudSurfaceMode | undefined;
    readonly theme?: HudAppearance | undefined;
    readonly initialExpanded?: boolean | undefined;
  }>(),
  {
    mode: "notch",
    theme: "dark",
    initialExpanded: false,
  },
);

const emit = defineEmits<{
  "open-route": [path: string];
  "open-auth": [];
  "open-quick-ask": [question: string, contextLabel: string];
  "open-external": [url: string];
  "resize-native": [width: number, height: number, mode: HudSurfaceMode];
  "change-mode": [mode: HudSurfaceMode];
  "keyboard-focus": [enabled: boolean];
}>();

const svgUid = useId();
const rimGradientId = `hud-island-rim-${svgUid}`;
const rimGlowFilterId = `hud-island-glow-${svgUid}`;

const activeMode = ref<HudSurfaceMode>(props.mode ?? "notch");
const resolvedTheme = computed<HudAppearance>(() => props.theme ?? "dark");

const hoveredNotch = ref(false);
const pinnedNotch = ref(props.initialExpanded === true);
const inputFocused = ref(false);
const quickAskDraft = ref("");
const activeAlertIndex = ref(0);

const hoveredEdgeRingId = ref<string | null>(null);
const selectedEdgeRingId = ref<string | null>(null);

let leaveGraceTimer: ReturnType<typeof setTimeout> | null = null;

watch(
  () => props.mode,
  (nextMode) => {
    if (nextMode !== undefined && nextMode !== activeMode.value) {
      activeMode.value = nextMode;
      selectedEdgeRingId.value = null;
      hoveredEdgeRingId.value = null;
    }
  },
);

const isNotchExpanded = computed<boolean>(
  () => hoveredNotch.value || pinnedNotch.value || inputFocused.value,
);

const orderedAlerts = computed<readonly HudActiveAlertItem[]>(() => {
  const rank = (alert: HudActiveAlertItem): number => {
    if (alert.severity === "critical") return 0;
    if (alert.kind === "pending_change") return 1;
    if (alert.severity === "warning") return 2;
    if (alert.kind === "auth_required") return 3;
    return 4;
  };
  return [...props.snapshot.activeAlerts].sort((a, b) => rank(a) - rank(b));
});

watch(
  () => orderedAlerts.value.length,
  (len) => {
    if (activeAlertIndex.value >= len) {
      activeAlertIndex.value = 0;
    }
  },
);

const currentAlert = computed<HudActiveAlertItem | null>(() => {
  const item = orderedAlerts.value[activeAlertIndex.value];
  return item ?? orderedAlerts.value[0] ?? null;
});

const hasActiveVital = computed<boolean>(() =>
  props.snapshot.vitalRings.some((ring) => ring.level !== "idle"),
);

const rimStopColors = computed<readonly [string, string, string, string, string]>(() => {
  const theme = resolvedTheme.value;
  if (!hasActiveVital.value) {
    const idleHex = resolveRingLevelHex("idle", theme);
    return [idleHex, idleHex, idleHex, idleHex, idleHex];
  }
  const ringHexAt = (index: number): string => {
    const ring = props.snapshot.vitalRings[index];
    if (ring === undefined) {
      return resolveRingLevelHex("idle", theme);
    }
    return resolveRingLevelHex(ring.level, theme);
  };
  return [
    ringHexAt(0),
    ringHexAt(1),
    ringHexAt(2),
    ringHexAt(3),
    ringHexAt(4),
  ];
});

const overallLevel = computed<VitalRingLevel>(() => {
  const rings = props.snapshot.vitalRings;
  if (
    rings.some((ring) => ring.level === "critical") ||
    orderedAlerts.value.some((alert) => alert.severity === "critical")
  ) {
    return "critical";
  }
  if (
    rings.some((ring) => ring.level === "warning") ||
    orderedAlerts.value.some(
      (alert) => alert.severity === "warning" || alert.kind === "pending_change",
    )
  ) {
    return "warning";
  }
  if (rings.some((ring) => ring.level === "ok")) {
    return "ok";
  }
  return "idle";
});

const compactLeftLabel = computed<string>(() => {
  const sw = props.snapshot.semesterWeek;
  if (sw.week !== null && Number.isFinite(sw.week)) {
    return `同济 HUD · 第${sw.week}周`;
  }
  const trimmed = sw.label.trim();
  if (trimmed.startsWith("同济")) {
    return trimmed;
  }
  return trimmed.length > 0 ? `同济 HUD · ${trimmed}` : "同济 HUD";
});

interface UrgentChip {
  readonly text: string;
  readonly level: VitalRingLevel;
}

const compactRightChip = computed<UrgentChip>(() => {
  const topAlert = orderedAlerts.value[0];
  if (topAlert !== undefined) {
    if (topAlert.severity === "critical") {
      return { text: topAlert.badge || "紧急提醒", level: "critical" };
    }
    if (topAlert.kind === "pending_change" || topAlert.severity === "warning") {
      return { text: topAlert.badge || "待核实", level: "warning" };
    }
  }
  const priorityRing =
    props.snapshot.vitalRings.find((r) => r.level === "critical") ??
    props.snapshot.vitalRings.find((r) => r.level === "warning") ??
    props.snapshot.vitalRings.find((r) => r.id === "campus_card" && r.level === "ok") ??
    props.snapshot.vitalRings.find((r) => r.id === "jw_schedule" && r.level === "ok") ??
    props.snapshot.vitalRings.find((r) => r.level === "ok") ??
    props.snapshot.vitalRings[0];

  if (priorityRing !== undefined) {
    return {
      text: priorityRing.figure,
      level: priorityRing.level,
    };
  }
  return { text: "待连接", level: "idle" };
});

interface SiteBadgeItem {
  readonly key: "jw" | "canvas" | "space" | "card";
  readonly label: string;
  readonly rawStatus: string;
  readonly level: VitalRingLevel;
  readonly statusText: string;
}

function mapSiteStatus(rawStatus: string): { level: VitalRingLevel; statusText: string } {
  const normalized = rawStatus.trim().toLowerCase();
  if (normalized === "authenticated" || normalized === "ok" || normalized === "active") {
    return { level: "ok", statusText: "已连接" };
  }
  if (
    normalized === "login_required" ||
    normalized === "expired" ||
    normalized === "partial" ||
    normalized === "pending"
  ) {
    return { level: "warning", statusText: "待认证" };
  }
  if (normalized === "offline" || normalized === "unavailable" || normalized === "error") {
    return { level: "critical", statusText: "未连接" };
  }
  return { level: "idle", statusText: "未知" };
}

const iamSiteBadges = computed<readonly SiteBadgeItem[]>(() => {
  const sites = props.snapshot.tongjiIam.sites;
  const specs: readonly { readonly key: "jw" | "canvas" | "space" | "card"; readonly label: string }[] = [
    { key: "jw", label: "教务" },
    { key: "canvas", label: "Canvas" },
    { key: "space", label: "空间" },
    { key: "card", label: "一卡通" },
  ] as const;
  return specs.map((spec) => {
    const rawStatus = sites[spec.key];
    const mapped = mapSiteStatus(rawStatus);
    return {
      key: spec.key,
      label: spec.label,
      rawStatus,
      level: mapped.level,
      statusText: mapped.statusText,
    };
  });
});

const iamHeaderTitle = computed<string>(() => {
  if (props.snapshot.appAuthenticated && props.snapshot.user !== null) {
    return props.snapshot.user.displayName;
  }
  return "同济统一身份认证 · 未连接";
});

const notchSvgWidth = computed<number>(() => (isNotchExpanded.value ? 470 : 360));
const notchSvgHeight = computed<number>(() => {
  if (!isNotchExpanded.value) {
    return 38;
  }
  return currentAlert.value !== null ? 454 : 356;
});

function buildIslandPath(width: number, height: number, expanded: boolean): string {
  const flare = 14;
  const bottomR = expanded ? 22 : 15;
  const leftX = flare;
  const rightX = width - flare;
  const bottomY = height - 1;
  return [
    "M 0 0",
    `Q ${leftX} 0 ${leftX} ${flare}`,
    `L ${leftX} ${bottomY - bottomR}`,
    `Q ${leftX} ${bottomY} ${leftX + bottomR} ${bottomY}`,
    `L ${rightX - bottomR} ${bottomY}`,
    `Q ${rightX} ${bottomY} ${rightX} ${bottomY - bottomR}`,
    `L ${rightX} ${flare}`,
    `Q ${rightX} 0 ${width} 0`,
    "Z",
  ].join(" ");
}

function buildIslandRimPath(width: number, height: number, expanded: boolean): string {
  const flare = 14;
  const bottomR = expanded ? 22 : 15;
  const leftX = flare;
  const rightX = width - flare;
  const bottomY = height - 1;
  return [
    `M ${leftX} ${flare}`,
    `L ${leftX} ${bottomY - bottomR}`,
    `Q ${leftX} ${bottomY} ${leftX + bottomR} ${bottomY}`,
    `L ${rightX - bottomR} ${bottomY}`,
    `Q ${rightX} ${bottomY} ${rightX} ${bottomY - bottomR}`,
    `L ${rightX} ${flare}`,
  ].join(" ");
}

const islandFillPath = computed<string>(() =>
  buildIslandPath(notchSvgWidth.value, notchSvgHeight.value, isNotchExpanded.value),
);

const islandRimPath = computed<string>(() =>
  buildIslandRimPath(notchSvgWidth.value, notchSvgHeight.value, isNotchExpanded.value),
);

const hoveredEdgeRing = computed<HudVitalRingItem | null>(() => {
  if (hoveredEdgeRingId.value === null) {
    return null;
  }
  return (
    props.snapshot.vitalRings.find((r) => r.id === hoveredEdgeRingId.value) ?? null
  );
});

const selectedEdgeRing = computed<HudVitalRingItem | null>(() => {
  if (selectedEdgeRingId.value === null) {
    return null;
  }
  return (
    props.snapshot.vitalRings.find((r) => r.id === selectedEdgeRingId.value) ?? null
  );
});

const matchingEdgePulseItems = computed<readonly HudPulseItem[]>(() => {
  const selected = selectedEdgeRing.value;
  if (selected === null) {
    return [];
  }
  const categoryMap: Readonly<Record<string, readonly HudPulseCategory[]>> = {
    jw_schedule: ["schedule"],
    canvas_homework: ["homework"],
    library_space: ["life", "notice"],
    campus_card: ["life"],
    shuttle_notices: ["notice", "life", "community"],
  };
  const wanted = categoryMap[selected.id] ?? [];
  const filtered = props.snapshot.pulseItems.filter((item) =>
    wanted.includes(item.category),
  );
  return (filtered.length > 0 ? filtered : props.snapshot.pulseItems).slice(0, 3);
});

const nativeFrameTarget = computed<{
  readonly width: number;
  readonly height: number;
  readonly mode: HudSurfaceMode;
}>(() => {
  const mode = activeMode.value;
  if (mode === "notch") {
    if (!isNotchExpanded.value) {
      return { width: 380, height: 44, mode };
    }
    return {
      width: 490,
      height: currentAlert.value !== null ? 474 : 376,
      mode,
    };
  }
  if (selectedEdgeRing.value !== null) {
    return { width: 460, height: 440, mode };
  }
  if (hoveredEdgeRing.value !== null) {
    return { width: 292, height: 372, mode };
  }
  return { width: 84, height: 372, mode };
});

let lastEmittedFrameKey = "";

watch(
  nativeFrameTarget,
  (target) => {
    const key = `${target.width}x${target.height}:${target.mode}`;
    if (key === lastEmittedFrameKey) {
      return;
    }
    lastEmittedFrameKey = key;
    emit("resize-native", target.width, target.height, target.mode);
  },
  { immediate: true },
);

function clearLeaveGraceTimer(): void {
  if (leaveGraceTimer !== null) {
    clearTimeout(leaveGraceTimer);
    leaveGraceTimer = null;
  }
}

function handleNotchMouseEnter(): void {
  clearLeaveGraceTimer();
  hoveredNotch.value = true;
}

function handleNotchMouseLeave(): void {
  clearLeaveGraceTimer();
  if (pinnedNotch.value || inputFocused.value) {
    return;
  }
  leaveGraceTimer = setTimeout(() => {
    hoveredNotch.value = false;
  }, 180);
}

function handleNotchToggleClick(): void {
  clearLeaveGraceTimer();
  if (isNotchExpanded.value && pinnedNotch.value) {
    pinnedNotch.value = false;
    hoveredNotch.value = false;
  } else {
    pinnedNotch.value = true;
    hoveredNotch.value = true;
  }
}

function handleEscapeCollapse(): void {
  pinnedNotch.value = false;
  hoveredNotch.value = false;
  selectedEdgeRingId.value = null;
  hoveredEdgeRingId.value = null;
  if (inputFocused.value) {
    inputFocused.value = false;
    emit("keyboard-focus", false);
  }
}

function resolveRingBarWidth(ring: HudVitalRingItem): string {
  if (ring.percent !== null && Number.isFinite(ring.percent)) {
    const clamped = Math.max(0, Math.min(100, ring.percent));
    return `${clamped === 0 ? 0 : Math.max(8, clamped)}%`;
  }
  return ring.level === "idle" ? "14%" : "76%";
}

function resolveSeverityBadgeStyle(severity: HudAlertSeverity): {
  readonly backgroundColor: string;
  readonly color: string;
} {
  const light = resolvedTheme.value === "light";
  switch (severity) {
    case "critical":
      return {
        backgroundColor: light ? "rgba(255, 59, 48, 0.14)" : "rgba(255, 69, 58, 0.20)",
        color: light ? "#d92d20" : "#ff6961",
      };
    case "warning":
      return {
        backgroundColor: light ? "rgba(192, 128, 0, 0.14)" : "rgba(255, 210, 63, 0.18)",
        color: light ? "#9a6500" : "#ffd23f",
      };
    case "info":
      return {
        backgroundColor: light ? "rgba(47, 98, 208, 0.14)" : "rgba(130, 170, 255, 0.18)",
        color: light ? "#2f62d0" : "#82aaff",
      };
    case "ok":
      return {
        backgroundColor: light ? "rgba(31, 157, 76, 0.14)" : "rgba(61, 220, 132, 0.18)",
        color: light ? "#1f9d4c" : "#3ddc84",
      };
    default: {
      const _exhaustive: never = severity;
      return _exhaustive;
    }
  }
}

function resolveRingRoute(ringId: string): string {
  switch (ringId) {
    case "jw_schedule":
    case "canvas_homework":
    case "library_space":
    case "campus_card":
      return "/workbench";
    case "shuttle_notices":
      return "/portal";
    default:
      return "/workbench";
  }
}

function handleAlertPrimary(alert: HudActiveAlertItem): void {
  if (alert.kind === "auth_required") {
    emit("open-auth");
    return;
  }
  if (alert.primaryActionRoute.startsWith("/")) {
    emit("open-route", alert.primaryActionRoute);
    return;
  }
  if (alert.officialUrl.startsWith("http://") || alert.officialUrl.startsWith("https://")) {
    emit("open-external", alert.officialUrl);
    return;
  }
  emit("open-route", "/workbench");
}

function handleAlertSecondary(alert: HudActiveAlertItem): void {
  if (alert.officialUrl.startsWith("http://") || alert.officialUrl.startsWith("https://")) {
    emit("open-external", alert.officialUrl);
    return;
  }
  emit("open-route", alert.primaryActionRoute.startsWith("/") ? alert.primaryActionRoute : "/portal");
}

function stepAlert(delta: number): void {
  const total = orderedAlerts.value.length;
  if (total <= 1) {
    return;
  }
  activeAlertIndex.value = (activeAlertIndex.value + delta + total) % total;
}

function handleQuickAskFocus(): void {
  inputFocused.value = true;
  emit("keyboard-focus", true);
}

function handleQuickAskBlur(): void {
  inputFocused.value = false;
  emit("keyboard-focus", false);
}

function handleQuickAskSubmit(contextLabel: string): void {
  const question = quickAskDraft.value.trim();
  if (question.length === 0) {
    return;
  }
  emit("open-quick-ask", question, contextLabel);
  quickAskDraft.value = "";
  if (inputFocused.value) {
    inputFocused.value = false;
    emit("keyboard-focus", false);
  }
}

function switchSurfaceMode(nextMode: HudSurfaceMode): void {
  clearLeaveGraceTimer();
  activeMode.value = nextMode;
  pinnedNotch.value = false;
  hoveredNotch.value = false;
  selectedEdgeRingId.value = null;
  hoveredEdgeRingId.value = null;
  emit("change-mode", nextMode);
}

function toggleNotchOrEdgeMode(): void {
  if (activeMode.value === "notch") {
    switchSurfaceMode("edge-left");
  } else {
    switchSurfaceMode("notch");
  }
}

function flipEdgeSide(): void {
  if (activeMode.value === "edge-left") {
    switchSurfaceMode("edge-right");
  } else {
    switchSurfaceMode("edge-left");
  }
}

function handleEdgeRingPeek(ringId: string, _payload: VitalRingPeekPayload): void {
  hoveredEdgeRingId.value = ringId;
}

function handleEdgeRingLeave(ringId: string): void {
  if (hoveredEdgeRingId.value === ringId) {
    hoveredEdgeRingId.value = null;
  }
}

function handleEdgeRingSelect(ringId: string): void {
  selectedEdgeRingId.value = selectedEdgeRingId.value === ringId ? null : ringId;
  hoveredEdgeRingId.value = null;
}

onUnmounted(() => {
  clearLeaveGraceTimer();
});
</script>

<template>
  <div
    data-testid="hud-notch-island-root"
    :data-hud-mode="activeMode"
    :data-hud-theme="resolvedTheme"
    :data-glow-state="hasActiveVital ? 'breathing' : 'idle'"
    class="hud-island-shell font-sans select-none"
    @keydown.escape="handleEscapeCollapse"
  >
    <!-- MODE A: Authentic Agent HUD Camera-Notch Island -->
    <div
      v-if="activeMode === 'notch'"
      data-testid="hud-notch-surface"
      class="hud-notch-wrapper relative mx-auto"
      :class="isNotchExpanded ? 'hud-notch-wrapper--expanded' : 'hud-notch-wrapper--compact'"
      :style="{ width: `${notchSvgWidth}px` }"
      @mouseenter="handleNotchMouseEnter"
      @mouseleave="handleNotchMouseLeave"
    >
      <!-- Flared SVG IslandShape housing + multi-segment breathing glow rim -->
      <svg
        data-testid="hud-island-shape-svg"
        class="hud-island-bg pointer-events-none absolute inset-0 h-full w-full overflow-visible"
        :viewBox="`0 0 ${notchSvgWidth} ${notchSvgHeight}`"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient :id="rimGradientId" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" :stop-color="rimStopColors[0]" />
            <stop offset="25%" :stop-color="rimStopColors[1]" />
            <stop offset="50%" :stop-color="rimStopColors[2]" />
            <stop offset="75%" :stop-color="rimStopColors[3]" />
            <stop offset="100%" :stop-color="rimStopColors[4]" />
          </linearGradient>
          <filter :id="rimGlowFilterId" x="-12%" y="-12%" width="124%" height="128%">
            <feGaussianBlur stdDeviation="3.2" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        <path
          data-testid="hud-island-housing"
          :d="islandFillPath"
          class="hud-island-housing-path"
        />

        <!-- Soft outer glow aura when active -->
        <path
          v-if="hasActiveVital"
          data-testid="hud-island-glow-aura"
          :d="islandRimPath"
          fill="none"
          :stroke="`url(#${rimGradientId})`"
          stroke-width="3.2"
          stroke-linecap="round"
          :filter="`url(#${rimGlowFilterId})`"
          class="hud-island-rim-breathe"
        />

        <!-- Crisp 1.6px multi-segment rim stroke -->
        <path
          data-testid="hud-island-rim"
          :d="islandRimPath"
          fill="none"
          :stroke="`url(#${rimGradientId})`"
          stroke-width="1.6"
          stroke-linecap="round"
          :class="hasActiveVital ? 'hud-island-rim-stroke-active' : 'hud-island-rim-stroke-idle'"
        />
      </svg>

      <!-- Foreground Notch Content (inset inside the 14px flared wings) -->
      <div class="relative z-10 px-[18px]">
        <!-- Resting Compact Strip (~360x38px) -->
        <button
          type="button"
          data-testid="hud-notch-trigger"
          :aria-expanded="isNotchExpanded"
          aria-label="展开或收起同济校园刘海悬浮面板"
          class="flex h-[38px] w-full items-center justify-between gap-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff] rounded-b-xl cursor-pointer"
          @click="handleNotchToggleClick"
        >
          <!-- Left Wing -->
          <span class="flex min-w-0 items-center gap-1.5">
            <span
              class="inline-block h-2 w-2 shrink-0 rounded-full"
              :class="hasActiveVital ? 'hud-status-dot-pulse' : ''"
              :style="{ backgroundColor: resolveRingLevelHex(overallLevel, resolvedTheme) }"
            />
            <span
              data-testid="hud-notch-left-wing"
              class="truncate text-[11.5px] font-semibold tracking-tight hud-ink"
            >
              {{ compactLeftLabel }}
            </span>
          </span>

          <!-- Hardware Camera Notch Center Gap -->
          <span class="h-1.5 w-6 shrink-0" aria-hidden="true" />

          <!-- Right Wing -->
          <span
            data-testid="hud-notch-right-wing"
            class="hud-tabular inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold"
            :style="{
              color: resolveRingLevelColor(compactRightChip.level, resolvedTheme),
              backgroundColor:
                resolvedTheme === 'light'
                  ? 'rgba(0, 0, 0, 0.05)'
                  : 'rgba(255, 255, 255, 0.08)',
            }"
          >
            {{ compactRightChip.text }}
          </span>
        </button>

        <!-- Expanded 470px HoverPanel -->
        <div
          v-if="isNotchExpanded"
          data-testid="hud-notch-panel"
          class="hud-panel-body flex flex-col gap-2.5 pb-3.5 pt-1"
        >
          <!-- 1. Tongji IAM Account Header -->
          <div
            data-testid="hud-iam-header"
            class="flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 hud-card"
          >
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <ShieldCheck
                  class="h-3.5 w-3.5 shrink-0"
                  :style="{
                    color: props.snapshot.appAuthenticated
                      ? resolveRingLevelHex('ok', resolvedTheme)
                      : resolveRingLevelHex('idle', resolvedTheme),
                  }"
                />
                <span
                  data-testid="hud-iam-title"
                  class="truncate text-[12px] font-semibold hud-ink"
                >
                  {{ iamHeaderTitle }}
                </span>
              </div>
              <div class="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5">
                <span
                  v-for="site in iamSiteBadges"
                  :key="site.key"
                  :data-testid="`hud-site-dot-${site.key}`"
                  :title="`${site.label}: ${site.statusText}`"
                  class="inline-flex items-center gap-1 text-[10px] hud-dim"
                >
                  <span
                    class="inline-block h-1.5 w-1.5 rounded-full"
                    :style="{
                      backgroundColor: resolveRingLevelHex(site.level, resolvedTheme),
                    }"
                  />
                  <span>{{ site.label }}</span>
                </span>
              </div>
            </div>

            <button
              type="button"
              data-testid="hud-header-auth-btn"
              class="shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer"
              :class="
                props.snapshot.appAuthenticated
                  ? 'hud-pill-ok'
                  : 'hud-pill-neutral'
              "
              @click="emit('open-auth')"
            >
              统一认证
            </button>
          </div>

          <!-- 2. 5 Campus Progress & Countdown Rows -->
          <div
            data-testid="hud-campus-rows"
            class="flex flex-col gap-1.5 rounded-xl px-2.5 py-2 hud-card"
          >
            <button
              v-for="ring in props.snapshot.vitalRings"
              :key="ring.id"
              type="button"
              data-testid="hud-campus-row"
              :data-ring-id="ring.id"
              :data-level="ring.level"
              class="hud-row-btn flex w-full items-center gap-2.5 rounded-lg px-1.5 py-1 text-left transition-colors cursor-pointer"
              @click="emit('open-route', resolveRingRoute(ring.id))"
            >
              <!-- Icon + dot + shortLabel -->
              <span class="flex w-[64px] shrink-0 items-center gap-1.5">
                <span
                  class="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
                  :style="{
                    backgroundColor: resolveRingLevelHex(ring.level, resolvedTheme),
                  }"
                />
                <Calendar
                  v-if="ring.id === 'jw_schedule'"
                  class="h-3.5 w-3.5 shrink-0 hud-dim"
                />
                <BookOpen
                  v-else-if="ring.id === 'canvas_homework'"
                  class="h-3.5 w-3.5 shrink-0 hud-dim"
                />
                <Library
                  v-else-if="ring.id === 'library_space'"
                  class="h-3.5 w-3.5 shrink-0 hud-dim"
                />
                <CreditCard
                  v-else-if="ring.id === 'campus_card'"
                  class="h-3.5 w-3.5 shrink-0 hud-dim"
                />
                <Bus v-else class="h-3.5 w-3.5 shrink-0 hud-dim" />
                <span class="truncate text-[11px] font-medium hud-ink">
                  {{ ring.shortLabel }}
                </span>
              </span>

              <!-- 4px Progress Bar + Detail -->
              <span class="min-w-0 flex-1">
                <span class="block h-1 w-full overflow-hidden rounded-full hud-track">
                  <span
                    class="block h-full rounded-full transition-all duration-300"
                    :style="{
                      width: resolveRingBarWidth(ring),
                      backgroundColor: resolveRingLevelHex(ring.level, resolvedTheme),
                    }"
                  />
                </span>
                <span class="mt-0.5 block truncate text-[10px] leading-tight hud-dim">
                  {{ ring.detail || ring.label }}
                </span>
              </span>

              <!-- Right-aligned tabular figure -->
              <span
                class="hud-tabular w-[58px] shrink-0 text-right text-[11.5px] font-semibold"
                :style="{ color: resolveRingLevelColor(ring.level, resolvedTheme) }"
              >
                {{ ring.figure }}
              </span>
            </button>
          </div>

          <!-- 3. Inline Alert / Action Card (PermissionColor #3ddc84 primary CTA) -->
          <div
            v-if="currentAlert !== null"
            data-testid="hud-alert-card"
            :data-alert-kind="currentAlert.kind"
            class="flex flex-col gap-1.5 rounded-xl px-2.5 py-2 hud-alert-card"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="flex min-w-0 items-center gap-1.5">
                <span
                  data-testid="hud-alert-badge"
                  class="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-semibold"
                  :style="resolveSeverityBadgeStyle(currentAlert.severity)"
                >
                  <AlertTriangle class="h-2.5 w-2.5" />
                  <span>{{ currentAlert.badge }}</span>
                </span>
                <span class="truncate text-[11.5px] font-semibold hud-ink">
                  {{ currentAlert.title }}
                </span>
              </div>

              <div
                v-if="orderedAlerts.length > 1"
                class="flex shrink-0 items-center gap-0.5 text-[10px] hud-dim"
              >
                <button
                  type="button"
                  aria-label="上一条提醒"
                  class="rounded p-0.5 hover:bg-white/10 cursor-pointer"
                  @click="stepAlert(-1)"
                >
                  <ChevronLeft class="h-3 w-3" />
                </button>
                <span class="hud-tabular">
                  {{ activeAlertIndex + 1 }}/{{ orderedAlerts.length }}
                </span>
                <button
                  type="button"
                  aria-label="下一条提醒"
                  class="rounded p-0.5 hover:bg-white/10 cursor-pointer"
                  @click="stepAlert(1)"
                >
                  <ChevronRight class="h-3 w-3" />
                </button>
              </div>
            </div>

            <p class="line-clamp-2 text-[10.5px] leading-snug hud-dim">
              {{ currentAlert.summary }}
            </p>

            <div
              v-if="currentAlert.commandPreview.length > 0"
              data-testid="hud-alert-command"
              class="flex items-center gap-1.5 rounded-lg px-2 py-1 font-mono text-[10.5px] hud-cmd-box"
            >
              <Terminal class="h-3 w-3 shrink-0 hud-dim" />
              <code class="truncate">{{ currentAlert.commandPreview }}</code>
            </div>

            <div class="mt-0.5 flex items-center justify-between gap-2">
              <button
                type="button"
                data-testid="hud-alert-secondary"
                class="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors hud-btn-secondary cursor-pointer"
                @click="handleAlertSecondary(currentAlert)"
              >
                <ExternalLink class="h-3 w-3" />
                <span>{{ currentAlert.secondaryActionLabel || "查看官方源" }}</span>
              </button>

              <button
                type="button"
                data-testid="hud-alert-primary"
                class="inline-flex items-center gap-1 rounded-lg bg-[#3ddc84] px-3 py-1 text-[11px] font-semibold text-[#090a0b] shadow-xs transition-opacity hover:opacity-92 cursor-pointer"
                @click="handleAlertPrimary(currentAlert)"
              >
                <span>{{ currentAlert.primaryActionLabel }}</span>
              </button>
            </div>
          </div>

          <!-- 4. Inline Mini Quick-Ask Bar -->
          <form
            data-testid="hud-quick-ask-form"
            class="flex items-center gap-1.5 rounded-xl px-2 py-1.5 hud-input-bar"
            @submit.prevent="handleQuickAskSubmit('来自同济悬浮 HUD 快捷提问')"
          >
            <input
              v-model="quickAskDraft"
              type="text"
              data-testid="hud-quick-ask-input"
              aria-label="直问同济助手"
              placeholder="直问同济助手（支持 tongji-cli）..."
              class="min-w-0 flex-1 bg-transparent text-[11.5px] hud-ink placeholder:text-[#6e6e73] focus:outline-none"
              @focus="handleQuickAskFocus"
              @blur="handleQuickAskBlur"
            />
            <button
              type="submit"
              data-testid="hud-quick-ask-submit"
              aria-label="发送快捷提问"
              :disabled="quickAskDraft.trim().length === 0"
              class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#0a84ff] text-white transition-opacity disabled:opacity-40 cursor-pointer disabled:cursor-default"
            >
              <Send class="h-3 w-3" />
            </button>
          </form>

          <!-- 5. Panel Footer -->
          <div
            data-testid="hud-panel-footer"
            class="flex items-center justify-between gap-1.5 pt-0.5"
          >
            <button
              type="button"
              data-testid="hud-mode-switch"
              class="hud-footer-pill inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
              @click="toggleNotchOrEdgeMode"
            >
              <PanelLeft class="h-3 w-3" />
              <span>切换刘海 / 侧边环</span>
            </button>

            <div class="flex items-center gap-1">
              <button
                type="button"
                data-testid="hud-footer-stats"
                class="hud-footer-pill inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
                @click="emit('open-route', '/stats')"
              >
                <BarChart3 class="h-3 w-3" />
                <span>校园统计</span>
              </button>

              <button
                type="button"
                data-testid="hud-footer-workbench"
                class="hud-footer-pill inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
                @click="emit('open-route', '/workbench')"
              >
                <Compass class="h-3 w-3" />
                <span>打开工作台</span>
              </button>

              <button
                type="button"
                data-testid="hud-footer-auth"
                class="hud-footer-pill inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
                @click="emit('open-auth')"
              >
                <ShieldCheck class="h-3 w-3" />
                <span>统一认证</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- MODE B: Simple Screen-Edge Ring Dock (edge-left | edge-right) -->
    <div
      v-else
      data-testid="hud-edge-dock-surface"
      :data-edge-side="activeMode"
      class="hud-edge-container flex items-center gap-2.5"
      :class="activeMode === 'edge-right' ? 'flex-row-reverse mr-[3px]' : 'flex-row ml-[3px]'"
    >
      <!-- Floating Translucent Vertical Ring Pill (3px off screen edge) -->
      <div
        data-testid="hud-edge-pill"
        class="hud-edge-pill flex flex-col items-center gap-1 rounded-[26px] px-1.5 py-2"
      >
        <div
          v-for="ring in props.snapshot.vitalRings"
          :key="ring.id"
          class="relative flex items-center"
        >
          <HudVitalRing
            :label="ring.label"
            :short-label="ring.shortLabel"
            :figure="ring.figure"
            :percent="ring.percent"
            :level="ring.level"
            :detail="ring.detail"
            size="sm"
            :active="selectedEdgeRingId === ring.id"
            :theme="resolvedTheme"
            @peek="(payload) => handleEdgeRingPeek(ring.id, payload)"
            @leave="handleEdgeRingLeave(ring.id)"
            @select="handleEdgeRingSelect(ring.id)"
          />

          <!-- Hover 1-Line Peek Bubble beside the hovered ring -->
          <div
            v-if="hoveredEdgeRingId === ring.id && selectedEdgeRingId === null"
            data-testid="hud-edge-peek"
            role="status"
            class="hud-edge-peek pointer-events-none absolute top-1/2 z-20 flex -translate-y-1/2 items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 text-[11px] font-medium"
            :class="activeMode === 'edge-right' ? 'right-full mr-2' : 'left-full ml-2'"
          >
            <span
              class="inline-block h-1.5 w-1.5 shrink-0 rounded-full"
              :style="{ backgroundColor: resolveRingLevelHex(ring.level, resolvedTheme) }"
            />
            <span class="font-semibold hud-ink">{{ ring.label }}</span>
            <span
              class="hud-tabular font-semibold"
              :style="{ color: resolveRingLevelColor(ring.level, resolvedTheme) }"
            >
              {{ ring.figure }}
            </span>
            <span v-if="ring.detail" class="max-w-[120px] truncate hud-dim">
              · {{ ring.detail }}
            </span>
          </div>
        </div>

        <!-- Compact Dock Switchers -->
        <div class="mt-1 flex items-center gap-1 border-t pt-1.5 hud-hairline-top">
          <button
            type="button"
            data-testid="hud-edge-to-notch"
            title="切换回顶部刘海岛"
            aria-label="切换回顶部刘海岛"
            class="hud-icon-btn rounded-full p-1 cursor-pointer"
            @click="switchSurfaceMode('notch')"
          >
            <LayoutGrid class="h-3 w-3" />
          </button>
          <button
            type="button"
            data-testid="hud-edge-flip-side"
            :title="activeMode === 'edge-left' ? '切换至右侧边环' : '切换至左侧边环'"
            :aria-label="activeMode === 'edge-left' ? '切换至右侧边环' : '切换至左侧边环'"
            class="hud-icon-btn rounded-full p-1 cursor-pointer"
            @click="flipEdgeSide"
          >
            <PanelRight v-if="activeMode === 'edge-left'" class="h-3 w-3" />
            <PanelLeft v-else class="h-3 w-3" />
          </button>
        </div>
      </div>

      <!-- Detached 22px-radius Detail Card on ring click -->
      <div
        v-if="selectedEdgeRing !== null"
        data-testid="hud-edge-detail-card"
        class="hud-edge-detail flex w-[348px] flex-col gap-2.5 rounded-[22px] p-3.5"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="flex items-center gap-2.5 min-w-0">
            <HudVitalRing
              :label="selectedEdgeRing.label"
              :short-label="selectedEdgeRing.shortLabel"
              :figure="selectedEdgeRing.figure"
              :percent="selectedEdgeRing.percent"
              :level="selectedEdgeRing.level"
              :detail="selectedEdgeRing.detail"
              size="lg"
              :active="true"
              :theme="resolvedTheme"
            />
            <div class="min-w-0">
              <p class="truncate text-[13px] font-semibold hud-ink">
                {{ selectedEdgeRing.label }}
              </p>
              <p class="mt-0.5 text-[11px] leading-snug hud-dim">
                {{ selectedEdgeRing.detail || "暂无详细说明" }}
              </p>
              <p
                v-if="selectedEdgeRing.subdetail"
                class="mt-0.5 truncate font-mono text-[10px] hud-muted"
              >
                {{ selectedEdgeRing.subdetail }}
              </p>
            </div>
          </div>

          <button
            type="button"
            data-testid="hud-edge-detail-close"
            aria-label="关闭侧边环详情卡片"
            class="hud-icon-btn rounded-full p-1 cursor-pointer"
            @click="selectedEdgeRingId = null"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>

        <!-- Inline Alert inside Detached Card (if present) -->
        <div
          v-if="currentAlert !== null"
          class="flex flex-col gap-1.5 rounded-xl px-2.5 py-2 hud-alert-card"
        >
          <div class="flex items-center gap-1.5">
            <span
              class="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-semibold"
              :style="resolveSeverityBadgeStyle(currentAlert.severity)"
            >
              {{ currentAlert.badge }}
            </span>
            <span class="truncate text-[11px] font-semibold hud-ink">
              {{ currentAlert.title }}
            </span>
          </div>
          <p class="line-clamp-2 text-[10.5px] hud-dim">
            {{ currentAlert.summary }}
          </p>
          <div class="flex items-center justify-between gap-2 pt-0.5">
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[10.5px] font-medium hud-btn-secondary cursor-pointer"
              @click="handleAlertSecondary(currentAlert)"
            >
              <ExternalLink class="h-3 w-3" />
              <span>{{ currentAlert.secondaryActionLabel || "查看官方源" }}</span>
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1 rounded-lg bg-[#3ddc84] px-2.5 py-1 text-[10.5px] font-semibold text-[#090a0b] cursor-pointer"
              @click="handleAlertPrimary(currentAlert)"
            >
              <span>{{ currentAlert.primaryActionLabel }}</span>
            </button>
          </div>
        </div>

        <!-- Matching Campus Pulse Items -->
        <div
          v-if="matchingEdgePulseItems.length > 0"
          class="flex flex-col gap-1 rounded-xl px-2.5 py-2 hud-card"
        >
          <button
            v-for="item in matchingEdgePulseItems"
            :key="item.id"
            type="button"
            class="hud-row-btn flex items-center justify-between gap-2 rounded-lg px-1.5 py-1 text-left cursor-pointer"
            @click="emit('open-quick-ask', item.askPrompt, `来自侧边环 · ${selectedEdgeRing.label}`)"
          >
            <span class="min-w-0">
              <span class="block truncate text-[11px] font-medium hud-ink">
                {{ item.title }}
              </span>
              <span class="block truncate text-[10px] hud-dim">
                {{ item.subtitle }}
              </span>
            </span>
            <span
              v-if="item.statusBadge"
              class="shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
              :style="{ color: resolveRingLevelColor(item.level, resolvedTheme) }"
            >
              {{ item.statusBadge }}
            </span>
          </button>
        </div>

        <!-- Inline Quick Ask inside Detached Card -->
        <form
          class="flex items-center gap-1.5 rounded-xl px-2 py-1.5 hud-input-bar"
          @submit.prevent="
            handleQuickAskSubmit(`来自侧边环 · ${selectedEdgeRing.label}`)
          "
        >
          <input
            v-model="quickAskDraft"
            type="text"
            aria-label="围绕当前校园环直问同济助手"
            placeholder="直问同济助手（支持 tongji-cli）..."
            class="min-w-0 flex-1 bg-transparent text-[11px] hud-ink placeholder:text-[#6e6e73] focus:outline-none"
            @focus="handleQuickAskFocus"
            @blur="handleQuickAskBlur"
          />
          <button
            type="submit"
            aria-label="发送快捷提问"
            :disabled="quickAskDraft.trim().length === 0"
            class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#0a84ff] text-white disabled:opacity-40 cursor-pointer"
          >
            <Send class="h-3 w-3" />
          </button>
        </form>

        <!-- Detached Card Footer -->
        <div class="flex items-center justify-between gap-1.5">
          <button
            type="button"
            class="hud-footer-pill inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
            @click="switchSurfaceMode('notch')"
          >
            <LayoutGrid class="h-3 w-3" />
            <span>切回刘海</span>
          </button>
          <div class="flex items-center gap-1">
            <button
              type="button"
              class="hud-footer-pill inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
              @click="emit('open-route', '/stats')"
            >
              <span>校园统计</span>
            </button>
            <button
              type="button"
              class="hud-footer-pill inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
              @click="emit('open-route', '/workbench')"
            >
              <span>打开工作台</span>
            </button>
            <button
              type="button"
              class="hud-footer-pill inline-flex items-center gap-1 rounded-full px-2 py-1 text-[10.5px] font-medium cursor-pointer"
              @click="emit('open-auth')"
            >
              <span>统一认证</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hud-island-shell {
  --island-housing: #000000;
  --island-panel: var(--hud-sidebar, #1f1f1f);
  --island-card: var(--hud-card, rgba(255, 255, 255, 0.05));
  --island-card-hover: var(--hud-card-hover, rgba(255, 255, 255, 0.1));
  --island-hairline: var(--hud-border, rgba(255, 255, 255, 0.14));
  --island-input: var(--hud-input, #161618);
  --island-ink: var(--hud-ink, #f5f5f7);
  --island-dim: var(--hud-dim, #98989d);
  --island-muted: var(--hud-muted, #6e6e73);
  --island-dock-bg: rgba(18, 18, 20, 0.86);
  --island-cmd-bg: rgba(0, 0, 0, 0.42);
  --island-track: rgba(255, 255, 255, 0.14);
}

.hud-island-shell[data-hud-theme="light"] {
  --island-housing: #f5f5f7;
  --island-panel: #ffffff;
  --island-card: rgba(0, 0, 0, 0.04);
  --island-card-hover: rgba(0, 0, 0, 0.08);
  --island-hairline: rgba(0, 0, 0, 0.12);
  --island-input: #ffffff;
  --island-ink: #1d1d1f;
  --island-dim: #6e6e73;
  --island-muted: #8e8e93;
  --island-dock-bg: rgba(250, 250, 252, 0.9);
  --island-cmd-bg: rgba(0, 0, 0, 0.06);
  --island-track: rgba(0, 0, 0, 0.1);
}

.hud-notch-wrapper {
  transition:
    width 0.4s cubic-bezier(0.2, 0.8, 0.2, 1),
    height 0.4s cubic-bezier(0.2, 0.8, 0.2, 1),
    transform 0.4s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.hud-island-housing-path {
  fill: var(--island-housing);
  transition: fill 0.3s ease;
}

.hud-island-rim-stroke-idle {
  opacity: 0.42;
  transition: opacity 0.3s ease;
}

.hud-island-rim-stroke-active {
  opacity: 0.92;
  transition: opacity 0.3s ease;
}

.hud-island-rim-breathe {
  animation: hud-island-glow-breathe 2.8s cubic-bezier(0.2, 0.8, 0.2, 1) infinite;
}

.hud-status-dot-pulse {
  animation: hud-island-dot-pulse 2.4s ease-in-out infinite;
}

.hud-panel-body {
  animation: hud-panel-reveal 0.4s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.hud-ink {
  color: var(--island-ink);
}

.hud-dim {
  color: var(--island-dim);
}

.hud-muted {
  color: var(--island-muted);
}

.hud-tabular {
  font-variant-numeric: tabular-nums;
}

.hud-card {
  background: var(--island-card);
  border: 1px solid var(--island-hairline);
}

.hud-alert-card {
  background: var(--island-panel);
  border: 1px solid var(--island-hairline);
}

.hud-cmd-box {
  background: var(--island-cmd-bg);
  border: 1px solid var(--island-hairline);
  color: var(--island-ink);
}

.hud-track {
  background: var(--island-track);
}

.hud-row-btn:hover {
  background: var(--island-card-hover);
}

.hud-input-bar {
  background: var(--island-input);
  border: 1px solid var(--island-hairline);
  transition: border-color 0.25s ease;
}

.hud-input-bar:focus-within {
  border-color: #0a84ff;
}

.hud-pill-ok {
  background: rgba(61, 220, 132, 0.18);
  color: #3ddc84;
  border: 1px solid rgba(61, 220, 132, 0.35);
}

.hud-island-shell[data-hud-theme="light"] .hud-pill-ok {
  background: rgba(31, 157, 76, 0.14);
  color: #1f9d4c;
  border-color: rgba(31, 157, 76, 0.32);
}

.hud-pill-neutral {
  background: var(--island-card-hover);
  color: var(--island-ink);
  border: 1px solid var(--island-hairline);
}

.hud-pill-neutral:hover {
  border-color: #0a84ff;
}

.hud-btn-secondary {
  background: var(--island-card);
  color: var(--island-ink);
  border: 1px solid var(--island-hairline);
}

.hud-btn-secondary:hover {
  background: var(--island-card-hover);
}

.hud-footer-pill {
  background: var(--island-card);
  color: var(--island-dim);
  border: 1px solid var(--island-hairline);
  transition:
    color 0.2s ease,
    background-color 0.2s ease;
}

.hud-footer-pill:hover {
  background: var(--island-card-hover);
  color: var(--island-ink);
}

.hud-edge-pill {
  background: var(--island-dock-bg);
  border: 1px solid var(--island-hairline);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.34);
  transition: all 0.4s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.hud-edge-peek {
  background: var(--island-dock-bg);
  border: 1px solid var(--island-hairline);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.32);
  animation: hud-panel-reveal 0.22s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.hud-edge-detail {
  background: var(--island-panel);
  border: 1px solid var(--island-hairline);
  backdrop-filter: blur(22px);
  -webkit-backdrop-filter: blur(22px);
  box-shadow: 0 18px 44px rgba(0, 0, 0, 0.42);
  animation: hud-panel-reveal 0.4s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.hud-hairline-top {
  border-color: var(--island-hairline);
}

.hud-icon-btn {
  color: var(--island-dim);
  transition:
    color 0.2s ease,
    background-color 0.2s ease;
}

.hud-icon-btn:hover {
  color: var(--island-ink);
  background: var(--island-card-hover);
}

@keyframes hud-island-glow-breathe {
  0%,
  100% {
    opacity: 0.35;
  }
  50% {
    opacity: 0.92;
  }
}

@keyframes hud-island-dot-pulse {
  0%,
  100% {
    opacity: 0.65;
    transform: scale(0.92);
  }
  50% {
    opacity: 1;
    transform: scale(1.1);
  }
}

@keyframes hud-panel-reveal {
  from {
    opacity: 0;
    transform: translateY(-4px) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}
</style>
