<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowLeft,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  Flag,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  Zap,
} from "lucide-vue-next";

import {
  createConversation,
  listConversationTurns,
  streamConversationTurn,
  submitAnswerCorrection,
  submitAnswerFeedback,
  submitConsultationTicket,
} from "../api/chat";
import {
  type ParseResult,
  buildRequestInit,
  isRecord,
  pickFirstNumber,
  pickFirstString,
  readBoolean,
  readOptionalNumber,
  readOptionalString,
} from "../api/guards";
import type { AssistantMessageState } from "../components/AssistantMessageCard.vue";
import CampusLifeQuickCards from "../components/cockpit/CampusLifeQuickCards.vue";
import CourseDecisionExplorer from "../components/cockpit/CourseDecisionExplorer.vue";
import WeeklyTimetableGrid from "../components/cockpit/WeeklyTimetableGrid.vue";
import EventDiscoveryAndSubPanel from "../components/events/EventDiscoveryAndSubPanel.vue";
import HButton from "../components/ui/HButton.vue";
import HModal from "../components/ui/HModal.vue";
import HudActionStreamCard from "../components/workbench/HudActionStreamCard.vue";
import HudBranchTimeline, {
  type HudInspectorTab,
  type HudTimelineNode,
  type HudTurnPipelineBreakdown,
  type HudTurnTraceRow,
} from "../components/workbench/HudBranchTimeline.vue";
import HudLeftRailAndTree, {
  type HudActiveAlertItem,
  type HudActiveFollowUpSummary,
  type HudPulseItem,
  type HudRecentSessionItem,
  type HudSnapshotPayload,
  type HudVitalRingItem,
  type WorkbenchDomainPanel,
  type WorkbenchSelection,
  isHudAlertKind,
  isHudAlertSeverity,
  isHudPulseCategory,
  isHudVitalLevel,
} from "../components/workbench/HudLeftRailAndTree.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { useHudTheme } from "../composables/useHudTheme";
import {
  type AnswerId,
  CORRECTION_REPORT_LABELS,
  CORRECTION_REPORT_TYPES,
  type CitationItem,
  type ConfirmedFact,
  type ConversationId,
  type CorrectionReportType,
  type PendingNotice,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
  type ToolTraceItem,
  type TurnId,
  formatOutcomeLabel,
  isConversationId,
  isSceneCode,
} from "../types/domain";

interface WorkbenchTurnState extends AssistantMessageState {
  readonly timestampHm: string;
}

interface ProseTokenSegment {
  readonly kind: "text" | "chip";
  readonly text: string;
}

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const hudTheme = useHudTheme();
const lifecycleController = new AbortController();

function formatClockHm(date: Date): string {
  const hh = String(date.getHours()).padStart(2, "0");
  const mm = String(date.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

function extractIsoHm(iso: string | null | undefined): string | null {
  if (typeof iso !== "string") return null;
  const match = /T(\d{2}:\d{2})/.exec(iso);
  return match?.[1] ?? null;
}

const STRUCTURED_CHIP_PATTERN =
  /(`[^`\n]+`|\d{1,2}:\d{2}(?:\s*[-–~至]\s*\d{1,2}:\d{2})?|第\s*\d+\s*(?:教学)?周|(?:四平路校区|嘉定校区|沪西校区|沪北校区)(?:总馆|图书馆)?|(?:1|canvas|space|lib|news|all|yikatong)\.tongji\.edu\.cn|f\.yourtj\.de)/gu;

function tokenizeProseSegments(text: string): readonly ProseTokenSegment[] {
  if (text.length === 0) return [];
  const segments: ProseTokenSegment[] = [];
  let lastIndex = 0;

  for (const match of text.matchAll(STRUCTURED_CHIP_PATTERN)) {
    const matchText = match[0];
    const matchIndex = match.index;
    if (matchText === undefined || matchIndex === undefined) continue;
    if (matchIndex > lastIndex) {
      segments.push({ kind: "text", text: text.slice(lastIndex, matchIndex) });
    }
    segments.push({ kind: "chip", text: matchText });
    lastIndex = matchIndex + matchText.length;
  }

  if (lastIndex < text.length) {
    segments.push({ kind: "text", text: text.slice(lastIndex) });
  }

  return segments.length > 0 ? segments : [{ kind: "text", text }];
}

const PENDING_FIELD_ZH: Readonly<Record<string, string>> = {
  location: "地点",
  time: "时间",
  contact: "联系方式",
  speaker: "主讲人",
  registration: "报名信息",
  deadline: "截止时间",
  title: "标题",
};

function formatPendingNoticesFieldsZh(notices: readonly PendingNotice[]): string {
  const labels = notices
    .map((n) => n.field.trim())
    .filter((f) => f.length > 0)
    .map((f) => PENDING_FIELD_ZH[f] ?? f);
  return Array.from(new Set(labels)).join("、") || "变动信息";
}

const FALLBACK_VITAL_RINGS: readonly HudVitalRingItem[] = [
  {
    id: "jw_schedule",
    label: "教务课表",
    shortLabel: "教务",
    level: "idle",
    percent: null,
    figure: "--",
    detail: "统一认证后同步今日排课",
    subdetail: "1.tongji.edu.cn",
    officialUrl: "https://1.tongji.edu.cn/workbench",
  },
  {
    id: "canvas_homework",
    label: "Canvas 作业",
    shortLabel: "作业",
    level: "idle",
    percent: null,
    figure: "--",
    detail: "连接后汇总 7 日截止任务",
    subdetail: "canvas.tongji.edu.cn",
    officialUrl: "https://canvas.tongji.edu.cn/courses",
  },
  {
    id: "library_space",
    label: "图书馆与空间",
    shortLabel: "空间",
    level: "ok",
    percent: 72,
    figure: "72%",
    detail: "四平 / 嘉定图书馆 08:00-22:00",
    subdetail: "公开实时状态",
    officialUrl: "https://space.tongji.edu.cn/",
  },
  {
    id: "campus_card",
    label: "校园一卡通",
    shortLabel: "一卡通",
    level: "idle",
    percent: null,
    figure: "--",
    detail: "只读拉取余额，不落库",
    subdetail: "yikatong.tongji.edu.cn",
    officialUrl: "https://yikatong.tongji.edu.cn/",
  },
  {
    id: "shuttle_notices",
    label: "班车与公告",
    shortLabel: "班车",
    level: "ok",
    percent: 85,
    figure: "85%",
    detail: "四平 ↔ 嘉定班车与官方公告",
    subdetail: "公开直查",
    officialUrl: "https://1.tongji.edu.cn",
  },
];

function createFallbackSnapshot(): HudSnapshotPayload {
  return {
    generatedAt: new Date().toISOString(),
    hostLabel: "同济校园 HUD · 本机服务",
    appAuthenticated: auth.isAuthenticated.value,
    user:
      auth.currentUser.value !== null
        ? {
            userId: auth.currentUser.value.userId,
            displayName: auth.currentUser.value.displayName,
            roles: auth.currentUser.value.roles,
          }
        : null,
    tongjiIam: {
      cliInstalled: true,
      sites: { jw: "unknown", canvas: "unknown", space: "unknown", card: "unknown" },
      checkedAt: new Date().toISOString(),
      statusLabel: auth.isAuthenticated.value ? "统一认证已连接" : "等待同济统一认证",
    },
    semesterWeek: {
      semester: "同济大学",
      week: null,
      label: "同济校园 HUD · 离线待同步",
      date: new Date().toISOString().slice(0, 10),
    },
    vitalRings: FALLBACK_VITAL_RINGS,
    activeAlerts: auth.isAuthenticated.value
      ? []
      : [
          {
            id: "fallback-auth-required",
            kind: "auth_required",
            severity: "info",
            badge: "同济统一认证",
            title: "连接同济统一身份认证以启用个人实时校务与多轮问答",
            summary:
              "仅通过本机只读 tongji-cli 同步课表、Canvas 作业与一卡通，严守零隐私落库规范。",
            commandPreview: "同济统一身份认证（1.tongji.edu.cn · Canvas · 一卡通）· 本地只读不落库",
            primaryActionLabel: "立即认证",
            primaryActionRoute: "/auth",
            secondaryActionLabel: "打开 1.tongji.edu.cn",
            officialUrl: "https://1.tongji.edu.cn",
            createdAt: new Date().toISOString(),
          },
        ],
    recentSessions: [],
    pulseItems: [],
  };
}

function parseVitalRing(raw: unknown, index: number): HudVitalRingItem | null {
  if (!isRecord(raw)) return null;
  const id = pickFirstString(raw, ["id"]) ?? `ring-${index}`;
  const label = pickFirstString(raw, ["label"]) ?? "校园状态";
  const shortLabel = pickFirstString(raw, ["short_label", "shortLabel"]) ?? label.slice(0, 4);
  const rawLevel = pickFirstString(raw, ["level"]) ?? "idle";
  const level = isHudVitalLevel(rawLevel) ? rawLevel : "idle";
  const percentRes = readOptionalNumber(raw, "percent");
  const percent = percentRes.ok ? percentRes.value : null;
  return {
    id,
    label,
    shortLabel,
    level,
    percent,
    figure: pickFirstString(raw, ["figure"]) ?? "--",
    detail: pickFirstString(raw, ["detail"]) ?? "",
    subdetail: pickFirstString(raw, ["subdetail"]) ?? "",
    officialUrl: pickFirstString(raw, ["official_url", "officialUrl"]) ?? "https://1.tongji.edu.cn",
  };
}

function parseActiveAlert(raw: unknown, index: number): HudActiveAlertItem | null {
  if (!isRecord(raw)) return null;
  const title = pickFirstString(raw, ["title"]);
  if (title === null) return null;
  const rawKind = pickFirstString(raw, ["kind"]) ?? "pending_change";
  const kind = isHudAlertKind(rawKind) ? rawKind : "pending_change";
  const rawSeverity = pickFirstString(raw, ["severity"]) ?? "warning";
  const severity = isHudAlertSeverity(rawSeverity) ? rawSeverity : "warning";
  return {
    id: pickFirstString(raw, ["id"]) ?? `alert-${index}`,
    kind,
    severity,
    badge: pickFirstString(raw, ["badge"]) ?? "校务提醒",
    title,
    summary: pickFirstString(raw, ["summary"]) ?? "",
    commandPreview: pickFirstString(raw, ["command_preview", "commandPreview"]) ?? "",
    primaryActionLabel: pickFirstString(raw, ["primary_action_label", "primaryActionLabel"]) ?? "确认",
    primaryActionRoute: pickFirstString(raw, ["primary_action_route", "primaryActionRoute"]) ?? "",
    secondaryActionLabel:
      pickFirstString(raw, ["secondary_action_label", "secondaryActionLabel"]) ?? "查看官方源",
    officialUrl: pickFirstString(raw, ["official_url", "officialUrl"]) ?? "https://1.tongji.edu.cn",
    createdAt: pickFirstString(raw, ["created_at", "createdAt"]) ?? "",
  };
}

function parseRecentSession(raw: unknown): HudRecentSessionItem | null {
  if (!isRecord(raw)) return null;
  const conversationId = pickFirstString(raw, ["conversation_id", "conversationId"]);
  if (conversationId === null) return null;
  const rawScene = pickFirstString(raw, ["scene_filter", "sceneFilter"]);
  const sceneFilter = rawScene !== null && isSceneCode(rawScene) ? rawScene : null;
  return {
    conversationId,
    title: pickFirstString(raw, ["title"]) ?? `对话 ${conversationId.slice(0, 8)}`,
    sceneFilter,
    turnCount: pickFirstNumber(raw, ["turn_count", "turnCount"]) ?? 0,
    lastResultType: pickFirstString(raw, ["last_result_type", "lastResultType"]),
    updatedAt: pickFirstString(raw, ["updated_at", "updatedAt"]) ?? "",
  };
}

function parsePulseItem(raw: unknown, index: number): HudPulseItem | null {
  if (!isRecord(raw)) return null;
  const title = pickFirstString(raw, ["title"]);
  if (title === null) return null;
  const rawCat = pickFirstString(raw, ["category"]) ?? "notice";
  const category = isHudPulseCategory(rawCat) ? rawCat : "notice";
  const rawLevel = pickFirstString(raw, ["level"]) ?? "ok";
  const level = isHudVitalLevel(rawLevel) ? rawLevel : "ok";
  return {
    id: pickFirstString(raw, ["id"]) ?? `pulse-${index}`,
    category,
    title,
    subtitle: pickFirstString(raw, ["subtitle"]) ?? "",
    statusBadge: pickFirstString(raw, ["status_badge", "statusBadge"]) ?? "实时",
    level,
    askPrompt: pickFirstString(raw, ["ask_prompt", "askPrompt"]) ?? `帮我核实「${title}」的最新信息`,
    officialUrl: pickFirstString(raw, ["official_url", "officialUrl"]) ?? "",
  };
}

function parseHudSnapshotPayload(raw: unknown): ParseResult<HudSnapshotPayload> {
  if (!isRecord(raw)) {
    return { ok: false, reason: "HUD snapshot payload must be an object" };
  }
  const authRes = readBoolean(raw, "app_authenticated", false);
  if (!authRes.ok) return authRes;

  let user: HudSnapshotPayload["user"] = null;
  if (isRecord(raw["user"])) {
    const userId = pickFirstString(raw["user"], ["user_id", "userId"]);
    const displayName = pickFirstString(raw["user"], ["display_name", "displayName"]);
    const rolesRaw = raw["user"]["roles"];
    const roles = Array.isArray(rolesRaw)
      ? rolesRaw.filter((r): r is string => typeof r === "string")
      : [];
    if (userId !== null && displayName !== null) {
      user = { userId, displayName, roles };
    }
  }

  const iamRaw = isRecord(raw["tongji_iam"]) ? raw["tongji_iam"] : {};
  const sitesRaw = isRecord(iamRaw["sites"]) ? iamRaw["sites"] : {};
  const cliInstalledRes = readBoolean(iamRaw, "cli_installed", false);

  const weekRaw = isRecord(raw["semester_week"]) ? raw["semester_week"] : {};
  const weekNumRes = readOptionalNumber(weekRaw, "week");
  const hostLabelRes = readOptionalString(raw, "host_label");

  const ringsRaw = Array.isArray(raw["vital_rings"]) ? raw["vital_rings"] : [];
  const vitalRings: HudVitalRingItem[] = [];
  ringsRaw.forEach((entry, idx) => {
    const parsed = parseVitalRing(entry, idx);
    if (parsed !== null) vitalRings.push(parsed);
  });

  const alertsRaw = Array.isArray(raw["active_alerts"]) ? raw["active_alerts"] : [];
  const activeAlerts: HudActiveAlertItem[] = [];
  alertsRaw.forEach((entry, idx) => {
    const parsed = parseActiveAlert(entry, idx);
    if (parsed !== null) activeAlerts.push(parsed);
  });

  const sessionsRaw = Array.isArray(raw["recent_sessions"]) ? raw["recent_sessions"] : [];
  const recentSessions: HudRecentSessionItem[] = [];
  for (const entry of sessionsRaw) {
    const parsed = parseRecentSession(entry);
    if (parsed !== null) recentSessions.push(parsed);
  }

  const pulsesRaw = Array.isArray(raw["pulse_items"]) ? raw["pulse_items"] : [];
  const pulseItems: HudPulseItem[] = [];
  pulsesRaw.forEach((entry, idx) => {
    const parsed = parsePulseItem(entry, idx);
    if (parsed !== null) pulseItems.push(parsed);
  });

  return {
    ok: true,
    value: {
      generatedAt: pickFirstString(raw, ["generated_at"]) ?? new Date().toISOString(),
      hostLabel: (hostLabelRes.ok ? hostLabelRes.value : null) ?? "同济校园 HUD · 本机服务",
      appAuthenticated: authRes.value,
      user,
      tongjiIam: {
        cliInstalled: cliInstalledRes.ok ? cliInstalledRes.value : false,
        sites: {
          jw: pickFirstString(sitesRaw, ["jw"]) ?? "unknown",
          canvas: pickFirstString(sitesRaw, ["canvas"]) ?? "unknown",
          space: pickFirstString(sitesRaw, ["space"]) ?? "unknown",
          card: pickFirstString(sitesRaw, ["card"]) ?? "unknown",
        },
        checkedAt: pickFirstString(iamRaw, ["checked_at"]) ?? "",
        statusLabel: pickFirstString(iamRaw, ["status_label"]) ?? "待同步",
      },
      semesterWeek: {
        semester: pickFirstString(weekRaw, ["semester"]) ?? "同济大学",
        week: weekNumRes.ok ? weekNumRes.value : null,
        label: pickFirstString(weekRaw, ["label"]) ?? "同济校历",
        date: pickFirstString(weekRaw, ["date"]) ?? "",
      },
      vitalRings: vitalRings.length > 0 ? vitalRings : FALLBACK_VITAL_RINGS,
      activeAlerts,
      recentSessions,
      pulseItems,
    },
  };
}

function postNativeDesktopMessage(message: Record<string, unknown>): boolean {
  if (typeof window === "undefined" || !isRecord(window)) {
    return false;
  }
  const webkit = window["webkit"];
  if (!isRecord(webkit)) return false;
  const handlers = webkit["messageHandlers"];
  if (!isRecord(handlers)) return false;
  const tongjiHud = handlers["tongjiHud"];
  if (!isRecord(tongjiHud)) return false;
  const postFn = tongjiHud["postMessage"];
  if (typeof postFn !== "function") return false;
  postFn.call(tongjiHud, message);
  return true;
}

function openExternalUrl(url: string): void {
  if (url.length === 0 || typeof window === "undefined") return;
  if (!postNativeDesktopMessage({ action: "openExternal", url })) {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

function normalizeCompareText(input: string): string {
  return input
    .toLowerCase()
    .replace(/[\s。，、；：！？“”‘’"'()（）【】[\]·.,;:!?-]+/g, "");
}

const FACT_BOILERPLATE_RE =
  /^(?:已核实|经核实|结论|事实|讲座|活动|课程|图书馆|校方|官方|本周|该)*(?:时间|地点|开放时间|场馆|安排)?(?:已核实为|已确认为|确定为|定于|为|是)/u;

function isFactCoveredByProse(prose: string, statement: string): boolean {
  const trimmedProse = prose.trim();
  if (trimmedProse.length === 0) return false;
  const normProse = normalizeCompareText(trimmedProse);
  const normFact = normalizeCompareText(statement);
  if (normFact.length === 0) return true;
  if (normProse.includes(normFact)) return true;

  const strippedFact = normalizeCompareText(statement.replace(FACT_BOILERPLATE_RE, ""));
  if (strippedFact.length >= 2 && normProse.includes(strippedFact)) {
    return true;
  }

  const numberTokens = statement.match(/\d+(?::\d+)?/g) ?? [];
  const allNumbersPresent =
    numberTokens.length > 0 && numberTokens.every((token) => trimmedProse.includes(token));

  const core = strippedFact.length >= 2 ? strippedFact : normFact;
  if (core.length < 2) {
    return normProse.includes(core);
  }
  let matchedBigrams = 0;
  const totalBigrams = core.length - 1;
  for (let i = 0; i < totalBigrams; i += 1) {
    const bg = core.slice(i, i + 2);
    if (normProse.includes(bg)) {
      matchedBigrams += 1;
    }
  }
  const overlapRatio = matchedBigrams / totalBigrams;
  if (allNumbersPresent && overlapRatio >= 0.4) {
    return true;
  }
  return overlapRatio >= 0.65;
}

function roundToTwo(val: number): number {
  return Math.round(val * 100) / 100;
}

// Shell state
const treeCollapsed = ref(false);
const inspectorOpen = ref(true);
const inspectorTab = ref<HudInspectorTab>("timeline");
const privacyMasked = ref(false);
const darkTheme = computed(() => hudTheme.theme.value === "dark");
const floatingHudActive = computed(() => hudTheme.floatingHudVisible.value);

// Snapshot state
const snapshot = ref<HudSnapshotPayload>(createFallbackSnapshot());
const snapshotLoading = ref(false);
const snapshotError = ref<string | null>(null);
const snapshotLatencyMs = ref<number>(2);

// Active main panel & conversation state
const activePanel = ref<WorkbenchDomainPanel>("assistant");
const activePanelTitle = ref("同济 AI 校园助手");
const activeDomainSubtitle = ref<string | null>(null);
const activeConversationId = ref<ConversationId | null>(null);
const activeSceneFilter = ref<SceneCode | null>(null);
const useTongjiCli = ref(true);
const inputQuestion = ref("");
const messagesByConversation = ref<Record<string, WorkbenchTurnState[]>>({});
const expandedCitationsByTurn = ref<Readonly<Record<string, boolean>>>({});
const activeStreamController = shallowRef<AbortController | null>(null);
const toastMessage = ref<string | null>(null);

// Correction modal state
const correctionModalOpen = ref(false);
const correctionTargetAnswerId = ref<AnswerId | null>(null);
const correctionReportType = ref<CorrectionReportType>("location_error");
const correctionDescription = ref("");
const correctionSubmitting = ref(false);
const correctionError = ref<string | null>(null);

const STARTER_PROMPTS = [
  "这周是第几教学周？四平与嘉定图书馆几点关门？",
  "周五学术讲座的最新时间和地点是什么？",
  "帮我查看本周课表与未来 7 天 Canvas 作业",
  "四平到嘉定校车下一班几点？",
  "搜一下 YourTJ 上数据结构这门课的评价",
] as const;

const effectiveAuthenticated = computed(
  () => auth.isAuthenticated.value || snapshot.value.appAuthenticated,
);

const isKbAdmin = computed(() => {
  const roles = auth.currentUser.value?.roles ?? snapshot.value.user?.roles ?? [];
  return roles.includes("kb_admin") || roles.includes("sys_admin");
});

const pendingAlertCount = computed(
  () => snapshot.value.activeAlerts.filter((a) => a.kind === "pending_change").length,
);

const activeSelectionKey = computed<string>(() => {
  if (activePanel.value === "assistant" && activeConversationId.value !== null) {
    return `session:${activeConversationId.value}`;
  }
  return `domain:${activePanel.value}`;
});

const currentMessages = computed<readonly WorkbenchTurnState[]>(() => {
  const key = activeConversationId.value ?? "draft";
  return messagesByConversation.value[key] ?? [];
});

const activeFollowUpSummary = computed<HudActiveFollowUpSummary | null>(() => {
  const msgs = currentMessages.value;
  if (msgs.length <= 1) return null;
  const latest = msgs[msgs.length - 1];
  if (latest === undefined) return null;
  return {
    conversationId: activeConversationId.value,
    latestQuestion: latest.question,
    turnCount: msgs.length,
  };
});

const isStreaming = computed(() => activeStreamController.value !== null);

const latestEndToEndMs = computed<number>(() => {
  for (let i = currentMessages.value.length - 1; i >= 0; i -= 1) {
    const ms = currentMessages.value[i]?.answer?.timingMs?.endToEndMs;
    if (ms !== null && ms !== undefined) {
      return ms;
    }
  }
  return snapshotLatencyMs.value;
});

const latestCitations = computed<readonly CitationItem[]>(() => {
  for (let i = currentMessages.value.length - 1; i >= 0; i -= 1) {
    const msg = currentMessages.value[i];
    if (msg?.answer && msg.answer.citations.length > 0) {
      return msg.answer.citations;
    }
  }
  return [];
});

const latestPendingNotices = computed<readonly PendingNotice[]>(() => {
  for (let i = currentMessages.value.length - 1; i >= 0; i -= 1) {
    const msg = currentMessages.value[i];
    const outcome = msg?.answer?.outcome;
    if (
      outcome !== undefined &&
      (outcome.resultType === "partial_pending_change" || outcome.resultType === "pending_only")
    ) {
      return outcome.pendingNotices;
    }
  }
  return [];
});

function turnTraces(msg: AssistantMessageState): readonly ToolTraceItem[] {
  if (msg.answer !== null && msg.answer.toolTraces.length > 0) {
    return msg.answer.toolTraces;
  }
  return msg.liveTraces;
}

const executedCliToolCount = computed<number>(() => {
  let count = 0;
  for (const msg of currentMessages.value) {
    count += turnTraces(msg).length;
  }
  return count;
});

const activeHeaderSubtitle = computed<string>(() => {
  if (activePanel.value !== "assistant" && activeDomainSubtitle.value !== null) {
    return activeDomainSubtitle.value;
  }
  const base = "同济官方知识库 · RRF 混合检索";
  if (executedCliToolCount.value > 0) {
    return `${base} · tongji-cli 实时`;
  }
  if (activeSceneFilter.value !== null) {
    return `${base} · ${SCENE_LABELS[activeSceneFilter.value]}`;
  }
  return base;
});

function displayProseText(msg: AssistantMessageState): string {
  if (msg.streamText.trim().length > 0) {
    return msg.streamText.trim();
  }
  return (msg.answer?.summaryText ?? "").trim();
}

function getConfirmedFacts(msg: AssistantMessageState): readonly ConfirmedFact[] {
  const outcome = msg.answer?.outcome;
  if (outcome === undefined) return [];
  if (
    outcome.resultType === "complete" ||
    outcome.resultType === "partial_missing" ||
    outcome.resultType === "partial_pending_change"
  ) {
    return outcome.confirmedFacts;
  }
  return [];
}

function distinctConfirmedFacts(msg: AssistantMessageState): readonly ConfirmedFact[] {
  const prose = displayProseText(msg);
  const facts = getConfirmedFacts(msg);
  return facts.filter((fact) => !isFactCoveredByProse(prose, fact.statement));
}

function distinctUnconfirmedItems(msg: AssistantMessageState): readonly string[] {
  const outcome = msg.answer?.outcome;
  if (outcome === undefined) return [];
  if (
    outcome.resultType !== "partial_missing" &&
    outcome.resultType !== "partial_pending_change"
  ) {
    return [];
  }
  const prose = displayProseText(msg);
  return outcome.unconfirmedItems.filter((item) => !isFactCoveredByProse(prose, item));
}

function toggleCitationDisclosure(localId: string): void {
  expandedCitationsByTurn.value = {
    ...expandedCitationsByTurn.value,
    [localId]: !(expandedCitationsByTurn.value[localId] ?? false),
  };
}

function isCitationExpanded(localId: string): boolean {
  return expandedCitationsByTurn.value[localId] === true;
}

const latestTurnPipeline = computed<HudTurnPipelineBreakdown | null>(() => {
  for (let i = currentMessages.value.length - 1; i >= 0; i -= 1) {
    const msg = currentMessages.value[i];
    if (msg === undefined) continue;
    const timing = msg.answer?.timingMs ?? null;
    const traces = turnTraces(msg);
    if (timing === null && traces.length === 0 && !msg.streaming) {
      continue;
    }

    const rawEnd =
      timing?.endToEndMs ??
      (timing !== null ? (timing.appProcessingMs ?? 1.2) + (timing.llmWaitMs ?? 0.9) : null);
    const totalMs = Math.max(0.5, rawEnd ?? 2.1);

    let synthMs: number;
    let preSynthMs: number;
    if (
      timing?.llmWaitMs !== null &&
      timing?.llmWaitMs !== undefined &&
      timing.llmWaitMs >= 0 &&
      timing.llmWaitMs <= totalMs
    ) {
      synthMs = timing.llmWaitMs;
      preSynthMs = Math.max(0, roundToTwo(totalMs - synthMs));
    } else if (
      timing?.appProcessingMs !== null &&
      timing?.appProcessingMs !== undefined &&
      timing.appProcessingMs >= 0 &&
      timing.appProcessingMs <= totalMs
    ) {
      preSynthMs = timing.appProcessingMs;
      synthMs = Math.max(0, roundToTwo(totalMs - preSynthMs));
    } else {
      preSynthMs = roundToTwo(totalMs * 0.65);
      synthMs = Math.max(0, roundToTwo(totalMs - preSynthMs));
    }

    const [w0, w1, w2] = traces.length > 0 ? [0.12, 0.3, 0.34] : [0.15, 0.15, 0.42];
    const t0 = 0;
    const t1 = roundToTwo(preSynthMs * w0);
    const t2 = roundToTwo(preSynthMs * (w0 + w1));
    const t3 = roundToTwo(preSynthMs * (w0 + w1 + w2));
    const t4 = roundToTwo(preSynthMs);
    const t5 = roundToTwo(totalMs);

    const citationCount = msg.answer?.citations.length ?? msg.evidenceCount ?? 0;
    const outcome = msg.answer?.outcome;
    const pendingInTurn =
      outcome?.resultType === "partial_pending_change" || outcome?.resultType === "pending_only"
        ? outcome.pendingNotices.length
        : 0;
    const isRefused = outcome?.resultType === "refused";

    const sanitizeDuration = roundToTwo(Math.max(0, t1 - t0));
    const cliDuration = roundToTwo(Math.max(0, t2 - t1));
    const rrfDuration = roundToTwo(Math.max(0, t3 - t2));
    const br09Duration = roundToTwo(Math.max(0, t4 - t3));
    const streamDuration = roundToTwo(Math.max(0, t5 - t4));

    const traceRows: HudTurnTraceRow[] = [
      {
        id: `tr-sanitize-${msg.localId}`,
        stageId: "sanitize",
        stageLabel: "输入脱敏",
        moduleLabel: "PII Guard",
        statusLabel: msg.answer?.piiSanitizedWarning ? "已脱敏" : "通过",
        statusTone: msg.answer?.piiSanitizedWarning ? "warning" : "ok",
        durationMs: sanitizeDuration,
        color: "#b699eb",
      },
    ];

    if (traces.length > 0) {
      const perToolMs = roundToTwo(cliDuration / traces.length);
      traces.forEach((trace, tIdx) => {
        traceRows.push({
          id: `tr-cli-${msg.localId}-${tIdx}`,
          stageId: "cli-cache",
          stageLabel: trace.toolName,
          moduleLabel: trace.sourceKind === "community_yourtj" ? "YourTJ CLI" : "tongji-cli",
          statusLabel: trace.status === "ok" ? "SWR 命中" : trace.status,
          statusTone: trace.status === "ok" || trace.status === "partial" ? "ok" : "warning",
          durationMs: perToolMs,
          color: "#3ddc84",
        });
      });
    } else {
      traceRows.push({
        id: `tr-cli-idle-${msg.localId}`,
        stageId: "cli-cache",
        stageLabel: "CLI 缓存",
        moduleLabel: "tongji-cli",
        statusLabel: useTongjiCli.value ? "SWR 就绪" : "按需跳过",
        statusTone: useTongjiCli.value ? "ok" : "info",
        durationMs: cliDuration,
        color: "#3ddc84",
      });
    }

    traceRows.push(
      {
        id: `tr-rrf-${msg.localId}`,
        stageId: "rrf-search",
        stageLabel: "混合检索",
        moduleLabel: "RAM RRF",
        statusLabel: citationCount > 0 ? `${citationCount} 条命中` : "0 命中",
        statusTone: citationCount > 0 ? "ok" : "warning",
        durationMs: rrfDuration,
        color: "#0a84ff",
      },
      {
        id: `tr-br09-${msg.localId}`,
        stageId: "br09-guard",
        stageLabel: "引用核验",
        moduleLabel: "BR-09 Guard",
        statusLabel:
          pendingInTurn > 0
            ? `隔离 ${pendingInTurn} 项`
            : isRefused
              ? "零依据拒答"
              : "零泄漏",
        statusTone: pendingInTurn > 0 || isRefused ? "warning" : "ok",
        durationMs: br09Duration,
        color: "#ffd23f",
      },
      {
        id: `tr-stream-${msg.localId}`,
        stageId: "stream-synth",
        stageLabel: "流式合成",
        moduleLabel: "SSE Stream",
        statusLabel: msg.streaming ? "流式输出" : "已完成",
        statusTone: msg.streaming ? "running" : "ok",
        durationMs: streamDuration,
        color: "#82aaff",
      },
    );

    const traceTimeFromTool = extractIsoHm(traces[0]?.fetchedAt);
    const turnNumber = i + 1;
    const guardHeadline =
      pendingInTurn > 0
        ? `BR-09 隔离 ${pendingInTurn} 项`
        : isRefused
          ? "BR-09 零依据拒答"
          : "BR-09 零泄漏";

    return {
      turnLabel: `Turn #${turnNumber}`,
      shortTurnLabel: `T${turnNumber}`,
      timestampLabel: traceTimeFromTool ?? msg.timestampHm,
      telemetryLine1: `${citationCount} 条校方引用 · 常驻内存 RRF · ${guardHeadline}`,
      telemetryLine2: `5 阶段流水线 · ${traces.length} 次 CLI 调用 · 本地零隐私落库`,
      toolCallCount: traces.length,
      endToEndMs: t5,
      live: msg.streaming,
      stages: [
        {
          id: "sanitize",
          label: "输入脱敏",
          moduleLabel: "PII Guard",
          fromMs: t0,
          toMs: t1,
          durationMs: sanitizeDuration,
          color: "#b699eb",
        },
        {
          id: "cli-cache",
          label: "tongji-cli 缓存",
          moduleLabel: "tongji-cli",
          fromMs: t1,
          toMs: t2,
          durationMs: cliDuration,
          color: "#3ddc84",
        },
        {
          id: "rrf-search",
          label: "RRF 内存检索",
          moduleLabel: "RAM RRF",
          fromMs: t2,
          toMs: t3,
          durationMs: rrfDuration,
          color: "#0a84ff",
        },
        {
          id: "br09-guard",
          label: "BR-09 引用核验",
          moduleLabel: "BR-09 Guard",
          fromMs: t3,
          toMs: t4,
          durationMs: br09Duration,
          color: "#ffd23f",
        },
        {
          id: "stream-synth",
          label: "流式合成",
          moduleLabel: "SSE Stream",
          fromMs: t4,
          toMs: t5,
          durationMs: streamDuration,
          color: "#82aaff",
        },
      ],
      traceRows,
    };
  }
  return null;
});

const timelineNodes = computed<readonly HudTimelineNode[]>(() => {
  const nodes: HudTimelineNode[] = [];
  const snapshotTime = snapshot.value.generatedAt.slice(11, 16) || null;

  if (currentMessages.value.length === 0) {
    nodes.push({
      id: "boot-snapshot",
      lane: 0,
      kind: "turn",
      title: "本机 HUD 快照已同步",
      subtitle: snapshot.value.semesterWeek.label,
      durationBadge: `${snapshotLatencyMs.value}ms`,
      status: "ok",
      timestamp: snapshotTime,
    });
    nodes.push({
      id: "boot-rag",
      lane: 1,
      kind: "rag",
      title: "RRF 混合检索索引就绪",
      subtitle: "Keyword + Vector 双路召回待命",
      durationBadge: "1ms",
      status: "ok",
      timestamp: snapshotTime,
    });
    nodes.push({
      id: "boot-br09",
      lane: 2,
      kind: "guard",
      title:
        pendingAlertCount.value > 0
          ? `BR-09 拦截 ${pendingAlertCount.value} 条待审变更`
          : "引用强校验 / BR-09 守卫启用",
      subtitle:
        pendingAlertCount.value > 0
          ? "已自动隐藏未核实的新旧地点"
          : "零依据拒绝编造，保障来源可溯",
      durationBadge: pendingAlertCount.value > 0 ? "BR-09" : "0告警",
      status: pendingAlertCount.value > 0 ? "warning" : "ok",
      timestamp: snapshotTime,
    });
    return nodes;
  }

  currentMessages.value.forEach((msg, index) => {
    const turnNum = index + 1;
    const totalMs = msg.answer?.timingMs?.endToEndMs;
    nodes.push({
      id: `spine-${msg.localId}`,
      lane: 0,
      kind: "turn",
      title: `Turn #${turnNum} · ${msg.question.slice(0, 16)}`,
      subtitle: msg.streaming
        ? "流式检索与工具路由中..."
        : msg.answer !== null
          ? formatOutcomeLabel(msg.answer.outcome)
          : msg.errorMessage ?? "已停止",
      durationBadge:
        totalMs !== null && totalMs !== undefined
          ? `${totalMs}ms`
          : msg.streaming
            ? "执行中"
            : "--",
      status: msg.streaming
        ? "running"
        : msg.errorMessage !== null
          ? "critical"
          : msg.answer?.outcome.resultType === "partial_pending_change" ||
              msg.answer?.outcome.resultType === "pending_only"
            ? "warning"
            : "ok",
      timestamp: msg.timestampHm,
    });

    const traces = turnTraces(msg);
    traces.forEach((trace, tIdx) => {
      nodes.push({
        id: `tool-${msg.localId}-${tIdx}`,
        lane: 1,
        kind: "tool",
        title: `tongji-cli · ${trace.toolName}`,
        subtitle: trace.summaryText || trace.status,
        durationBadge: trace.status === "ok" ? "缓存" : trace.status,
        status: trace.status === "ok" || trace.status === "partial" ? "ok" : "warning",
        timestamp: extractIsoHm(trace.fetchedAt) ?? msg.timestampHm,
      });
    });

    const evidenceCount = msg.answer !== null ? msg.answer.citations.length : msg.evidenceCount;
    if (evidenceCount !== null) {
      nodes.push({
        id: `rag-${msg.localId}`,
        lane: 1,
        kind: "rag",
        title: "RRF 混合检索召回",
        subtitle: `命中 ${evidenceCount} 条官方知识切片`,
        durationBadge:
          msg.answer?.timingMs?.appProcessingMs !== null &&
          msg.answer?.timingMs?.appProcessingMs !== undefined
            ? `${msg.answer.timingMs.appProcessingMs}ms`
            : `${evidenceCount}条`,
        status: evidenceCount > 0 ? "ok" : "warning",
        timestamp: msg.timestampHm,
      });
    }

    if (msg.answer !== null) {
      const outcome = msg.answer.outcome;
      const isPending =
        outcome.resultType === "partial_pending_change" || outcome.resultType === "pending_only";
      nodes.push({
        id: `guard-${msg.localId}`,
        lane: 2,
        kind: "guard",
        title: isPending ? "BR-09 变更字段保护触发" : "引用强校验通过",
        subtitle: isPending
          ? "仅输出已核实字段，待核实字段附官方链接"
          : `绑定 ${msg.answer.citations.length} 条可追溯原文`,
        durationBadge: msg.answer.repairCount > 0 ? `修正×${msg.answer.repairCount}` : "BR-09",
        status: isPending ? "warning" : outcome.resultType === "refused" ? "critical" : "ok",
        timestamp: msg.timestampHm,
      });
    }
  });

  return nodes;
});

function confirmedCount(msg: AssistantMessageState): number {
  return getConfirmedFacts(msg).length;
}

function pendingCount(msg: AssistantMessageState): number {
  const outcome = msg.answer?.outcome;
  if (outcome === undefined) return 0;
  if (outcome.resultType === "partial_pending_change") {
    return outcome.pendingNotices.length + outcome.unconfirmedItems.length;
  }
  if (outcome.resultType === "pending_only") {
    return outcome.pendingNotices.length;
  }
  if (outcome.resultType === "partial_missing") {
    return outcome.unconfirmedItems.length;
  }
  return 0;
}

function showToast(text: string): void {
  toastMessage.value = text;
  window.setTimeout(() => {
    if (toastMessage.value === text) {
      toastMessage.value = null;
    }
  }, 3500);
}

async function loadHudSnapshot(): Promise<void> {
  snapshotLoading.value = true;
  snapshotError.value = null;
  const startedAt = typeof performance !== "undefined" ? performance.now() : Date.now();
  try {
    const response = await fetch(
      "/api/v1/hud/snapshot",
      buildRequestInit({ signal: lifecycleController.signal }),
    );
    if (!response.ok) {
      snapshotError.value = `HUD 快照同步异常 (HTTP ${response.status})`;
      return;
    }
    const raw: unknown = await response.json();
    const elapsed = Math.max(
      1,
      Math.round((typeof performance !== "undefined" ? performance.now() : Date.now()) - startedAt),
    );
    snapshotLatencyMs.value = Math.min(elapsed, 99);
    const parsed = parseHudSnapshotPayload(raw);
    if (parsed.ok) {
      snapshot.value = parsed.value;
      auth.setSemesterWeekPill(parsed.value.semesterWeek.label);
    } else {
      snapshotError.value = parsed.reason;
    }
  } catch {
    if (!lifecycleController.signal.aborted) {
      snapshotError.value = "暂未连接本机 HUD 后端服务，已展示离线基础状态。";
    }
  } finally {
    snapshotLoading.value = false;
  }
}

async function hydrateSessionTurns(conversationId: ConversationId): Promise<void> {
  if (!effectiveAuthenticated.value) return;
  try {
    const res = await listConversationTurns(conversationId, {
      signal: lifecycleController.signal,
    });
    if (!res.ok) return;
    const sessionSummary = snapshot.value.recentSessions.find(
      (item) => item.conversationId === conversationId,
    );
    const fallbackHm =
      extractIsoHm(sessionSummary?.updatedAt) ??
      extractIsoHm(snapshot.value.generatedAt) ??
      formatClockHm(new Date());

    const hydrated: WorkbenchTurnState[] = res.value.map((turn) => ({
      localId: `turn-${turn.turnId}`,
      question: turn.question,
      timestampHm: extractIsoHm(turn.answer?.toolTraces[0]?.fetchedAt) ?? fallbackHm,
      streaming: false,
      aborted: false,
      streamText: "",
      liveTraces: turn.answer?.toolTraces ?? [],
      evidenceCount: turn.answer !== null ? turn.answer.citations.length : null,
      errorMessage: turn.answer === null ? "该轮次未生成完整答复" : null,
      answer: turn.answer,
      feedback: null,
      consultationSubmitted: false,
    }));
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [conversationId]: hydrated,
    };
  } catch {
    // Allow user to continue asking even if history hydration is transient.
  }
}

function handleTreeSelection(selection: WorkbenchSelection): void {
  switch (selection.kind) {
    case "domain":
      activePanel.value = selection.panel;
      activePanelTitle.value = selection.title;
      activeDomainSubtitle.value = selection.subtitle;
      return;
    case "session":
      activePanel.value = "assistant";
      activePanelTitle.value = selection.title;
      activeDomainSubtitle.value = null;
      if (isConversationId(selection.conversationId)) {
        activeConversationId.value = selection.conversationId;
        void hydrateSessionTurns(selection.conversationId);
      }
      return;
    case "prompt":
      activePanel.value = "assistant";
      activePanelTitle.value = selection.contextLabel;
      activeDomainSubtitle.value = null;
      void sendQuestion(selection.prompt);
      return;
    default: {
      const _exhaustive: never = selection;
      return _exhaustive;
    }
  }
}

function handleNewSession(): void {
  activePanel.value = "assistant";
  activeConversationId.value = null;
  activePanelTitle.value = "同济 AI 校园助手";
  activeDomainSubtitle.value = null;
}

function handleDomainAskAssistant(question: string, contextLabel: string): void {
  activePanel.value = "assistant";
  activePanelTitle.value = contextLabel;
  activeDomainSubtitle.value = null;
  void sendQuestion(question);
}

function handleAlertPrimary(alert: HudActiveAlertItem): void {
  if (alert.kind === "auth_required" || alert.primaryActionRoute === "/auth") {
    auth.openAuthModal();
    return;
  }
  if (alert.kind === "pending_change") {
    inspectorOpen.value = true;
    inspectorTab.value = "citations";
    void sendQuestion(`请核实「${alert.title}」目前的最新已确认信息及待核实变更提示。`);
    return;
  }
  if (alert.primaryActionRoute.startsWith("/")) {
    navigateRoute(alert.primaryActionRoute);
  }
}

function handleAlertSecondary(alert: HudActiveAlertItem): void {
  openExternalUrl(alert.officialUrl);
}

function navigateRoute(path: string): void {
  if (postNativeDesktopMessage({ action: "openRoute", path })) {
    return;
  }
  void router.push(path);
}

function toggleTheme(): void {
  hudTheme.toggleTheme();
}

function toggleFloatingHud(): void {
  hudTheme.toggleFloatingHud();
  if (!postNativeDesktopMessage({ action: "toggleHud" })) {
    showToast(
      hudTheme.floatingHudVisible.value
        ? "已开启顶部刘海悬浮 HUD 预览，支持在刘海与侧边圆环间切换。"
        : "已收起顶部刘海悬浮 HUD 预览。",
    );
  }
}

function cycleSceneFilter(): void {
  if (activeSceneFilter.value === null) {
    activeSceneFilter.value = SCENE_CODES[0];
    return;
  }
  const idx = SCENE_CODES.indexOf(activeSceneFilter.value);
  const next = SCENE_CODES[idx + 1];
  activeSceneFilter.value = next ?? null;
}

function updateMessage(
  bucketKey: string,
  localId: string,
  updater: (prev: WorkbenchTurnState) => WorkbenchTurnState,
): void {
  const existing = messagesByConversation.value[bucketKey] ?? [];
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [bucketKey]: existing.map((item) => (item.localId === localId ? updater(item) : item)),
  };
}

function stopStreaming(): void {
  if (activeStreamController.value !== null) {
    activeStreamController.value.abort();
    activeStreamController.value = null;
  }
}

async function sendQuestion(explicitQuestion?: string): Promise<void> {
  const text = (explicitQuestion ?? inputQuestion.value).trim();
  if (text.length === 0 || isStreaming.value) {
    return;
  }
  if (!effectiveAuthenticated.value) {
    inputQuestion.value = text;
    auth.openAuthModal();
    return;
  }

  let convId = activeConversationId.value;
  if (convId === null) {
    const created = await createConversation(activeSceneFilter.value);
    if (!created.ok) {
      showToast(created.reason);
      return;
    }
    convId = created.value.conversationId;
    activeConversationId.value = convId;
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: [],
    };
  }

  inputQuestion.value = "";
  const localId = `wb-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const initialMsg: WorkbenchTurnState = {
    localId,
    question: text,
    timestampHm: formatClockHm(new Date()),
    streaming: true,
    aborted: false,
    streamText: "",
    liveTraces: [],
    evidenceCount: null,
    errorMessage: null,
    answer: null,
    feedback: null,
    consultationSubmitted: false,
  };

  const prevList = messagesByConversation.value[convId] ?? [];
  if (prevList.length === 0 && activePanelTitle.value === "同济 AI 校园助手") {
    activePanelTitle.value = text.length > 26 ? `${text.slice(0, 26)}…` : text;
  }
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [convId]: [...prevList, initialMsg],
  };
  showAllAlerts.value = false;
  scrollToLatestTurn();

  const streamController = new AbortController();
  activeStreamController.value = streamController;

  try {
    const result = await streamConversationTurn(
      {
        conversationId: convId,
        question: text,
        useTongjiCli: useTongjiCli.value,
        onEvent: (event) => {
          switch (event.type) {
            case "turn.started":
              break;
            case "tool.executed": {
              const toolHm = extractIsoHm(event.traces[0]?.fetchedAt);
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                timestampHm: toolHm ?? prev.timestampHm,
                liveTraces: [...prev.liveTraces, ...event.traces],
              }));
              break;
            }
            case "evidence.retrieved":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                evidenceCount: event.count,
              }));
              break;
            case "answer.delta":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                streamText: prev.streamText + event.delta,
              }));
              scrollToLatestTurn();
              break;
            case "turn.completed": {
              if (activeStreamController.value === streamController) {
                activeStreamController.value = null;
              }
              const completedToolHm = extractIsoHm(event.answer.toolTraces[0]?.fetchedAt);
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                timestampHm: completedToolHm ?? prev.timestampHm,
                streaming: false,
                answer: event.answer,
              }));
              scrollToLatestTurn();
              break;
            }
            case "turn.error":
              if (activeStreamController.value === streamController) {
                activeStreamController.value = null;
              }
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                streaming: false,
                errorMessage: `${event.message} (${event.code})`,
              }));
              break;
            default: {
              const _exhaustive: never = event;
              return _exhaustive;
            }
          }
        },
      },
      { signal: streamController.signal },
    );

    if (!result.ok) {
      updateMessage(convId, localId, (prev) => ({
        ...prev,
        streaming: false,
        errorMessage: result.reason,
      }));
    } else {
      updateMessage(convId, localId, (prev) => ({
        ...prev,
        streaming: false,
      }));
      void loadHudSnapshot();
    }
  } catch {
    const wasAborted = streamController.signal.aborted;
    updateMessage(convId, localId, (prev) => ({
      ...prev,
      streaming: false,
      aborted: wasAborted,
      errorMessage: wasAborted ? null : "连接 SSE 问答流失败，请确认后端服务正常运行。",
    }));
  } finally {
    if (activeStreamController.value === streamController) {
      activeStreamController.value = null;
    }
  }
}

const showAllAlerts = ref(false);
const streamScrollContainer = ref<HTMLElement | null>(null);

const visibleActiveAlerts = computed<readonly HudActiveAlertItem[]>(() => {
  const alerts = snapshot.value.activeAlerts;
  if (alerts.length === 0) return [];
  if (showAllAlerts.value) return alerts;
  if (currentMessages.value.length > 0) return [];
  return alerts.slice(0, 2);
});

const hiddenAlertCount = computed<number>(() =>
  Math.max(0, snapshot.value.activeAlerts.length - visibleActiveAlerts.value.length),
);

function scrollToLatestTurn(): void {
  void nextTick(() => {
    const el = streamScrollContainer.value;
    if (el !== null) {
      el.scrollTop = el.scrollHeight;
    }
  });
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  const res = await submitAnswerFeedback(answerId, helpful);
  if (res.ok) {
    const list = messagesByConversation.value[convId] ?? [];
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: list.map((m) =>
        m.answer?.answerId === answerId ? { ...m, feedback: helpful } : m,
      ),
    };
    showToast(helpful ? "已记录「有帮助」反馈。" : "已记录「无帮助」反馈。");
  }
}

function openCorrectionModal(answerId: AnswerId): void {
  correctionTargetAnswerId.value = answerId;
  correctionReportType.value = "location_error";
  correctionDescription.value = "";
  correctionError.value = null;
  correctionModalOpen.value = true;
}

async function handleSubmitCorrection(): Promise<void> {
  if (correctionTargetAnswerId.value === null) return;
  const desc = correctionDescription.value.trim();
  if (desc.length === 0) {
    correctionError.value = "请填写具体纠错说明（不能为空，BR-12）。";
    return;
  }
  correctionSubmitting.value = true;
  correctionError.value = null;
  try {
    const res = await submitAnswerCorrection(correctionTargetAnswerId.value, {
      reportType: correctionReportType.value,
      description: desc,
    });
    if (res.ok) {
      correctionModalOpen.value = false;
      showToast("已提交信息纠错单，将由知识库管理员人工核实处理。");
    } else {
      correctionError.value = res.reason;
    }
  } catch {
    correctionError.value = "提交纠错失败，请检查网络连接。";
  } finally {
    correctionSubmitting.value = false;
  }
}

async function handleSubmitConsultation(turnId: TurnId, question: string): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  const res = await submitConsultationTicket(turnId, question);
  if (res.ok) {
    const list = messagesByConversation.value[convId] ?? [];
    messagesByConversation.value = {
      ...messagesByConversation.value,
      [convId]: list.map((m) =>
        m.answer?.turnId === turnId ? { ...m, consultationSubmitted: true } : m,
      ),
    };
    showToast("人工咨询工单已创建。");
  }
}

function handleComposerKeydown(event: KeyboardEvent): void {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void sendQuestion();
  }
}

function handleDesktopOpenAuthEvent(): void {
  auth.openAuthModal();
}

watch(
  () => auth.authVersion.value,
  () => {
    void loadHudSnapshot();
  },
);

onMounted(async () => {
  if (typeof window !== "undefined") {
    window.addEventListener("tongji-hud:open-auth", handleDesktopOpenAuthEvent);
  }
  await loadHudSnapshot();

  const rawQ = route.query["q"];
  const qText = typeof rawQ === "string" ? rawQ.trim() : "";
  if (qText.length > 0) {
    inputQuestion.value = qText;
    if (effectiveAuthenticated.value) {
      void sendQuestion(qText);
    }
  }
});

onUnmounted(() => {
  if (typeof window !== "undefined") {
    window.removeEventListener("tongji-hud:open-auth", handleDesktopOpenAuthEvent);
  }
  stopStreaming();
  lifecycleController.abort();
});
</script>

<template>
  <div
    data-testid="hud-workbench-shell"
    class="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-[var(--hud-bg,#282828)] text-[var(--hud-ink,#f5f5f7)]"
  >
    <!-- PANE 1: Left 46px Bottom-Anchored Vital Ring Rail + 236px Collapsible Tree -->
    <HudLeftRailAndTree
      :vital-rings="snapshot.vitalRings"
      :recent-sessions="snapshot.recentSessions"
      :pulse-items="snapshot.pulseItems"
      :pending-alert-count="pendingAlertCount"
      :host-label="snapshot.hostLabel"
      :semester-label="snapshot.semesterWeek.label"
      :authenticated="effectiveAuthenticated"
      :active-selection-key="activeSelectionKey"
      :active-follow-up="activeFollowUpSummary"
      :tree-collapsed="treeCollapsed"
      :privacy-masked="privacyMasked"
      :dark-theme="darkTheme"
      :floating-hud-active="floatingHudActive"
      @select-item="handleTreeSelection"
      @new-session="handleNewSession"
      @toggle-privacy="privacyMasked = !privacyMasked"
      @toggle-theme="toggleTheme"
      @toggle-floating-hud="toggleFloatingHud"
      @toggle-tree="treeCollapsed = !treeCollapsed"
      @open-auth="auth.openAuthModal()"
    />

    <!-- PANE 2: Center Main Stage -->
    <main class="flex min-w-0 flex-1 flex-col bg-[var(--hud-bg,#282828)]">
      <!-- Two-Line Human-Readable Thread Header (workbench.zh-CN.png parity) -->
      <header
        data-testid="workbench-thread-bar"
        class="flex h-[46px] shrink-0 items-center justify-between gap-3 border-b border-[var(--hud-hairline,var(--hud-border))] px-4"
      >
        <div class="flex min-w-0 items-center gap-2.5">
          <button
            v-if="activePanel !== 'assistant'"
            type="button"
            data-testid="back-to-assistant-btn"
            class="inline-flex h-[24px] shrink-0 items-center gap-1 rounded-[6px] bg-white/[0.07] px-2 text-[11.5px] font-medium text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.12] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
            @click="handleNewSession()"
          >
            <ArrowLeft class="h-3 w-3" />
            <span>返回助手流</span>
          </button>

          <Sparkles class="h-4 w-4 shrink-0 text-[var(--hud-peach,#e9a16d)]" aria-hidden="true" />

          <div class="min-w-0">
            <h1
              data-testid="workbench-header-title"
              class="truncate text-[13.5px] font-semibold leading-[1.25] text-[var(--hud-ink,#f5f5f7)]"
            >
              {{ activePanelTitle }}
            </h1>
            <p
              data-testid="workbench-header-subtitle"
              class="truncate text-[11px] leading-[1.25] text-[var(--hud-dim,#98989d)]"
            >
              {{ activeHeaderSubtitle }}
            </p>
          </div>
        </div>

        <div class="flex shrink-0 items-center gap-1.5">
          <span
            data-testid="workbench-status-pill"
            :class="[
              'inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium',
              isStreaming
                ? 'bg-[var(--hud-blue,#0a84ff)]/18 text-[var(--hud-turn,#82aaff)]'
                : latestPendingNotices.length > 0 || pendingAlertCount > 0
                  ? 'bg-[#e9a16d]/18 text-[#e9a16d]'
                  : effectiveAuthenticated
                    ? 'bg-[var(--hud-ok,#3ddc84)]/14 text-[var(--hud-ok,#3ddc84)]'
                    : 'bg-white/[0.07] text-[var(--hud-dim,#98989d)]',
            ]"
          >
            <span
              :class="[
                'h-1.5 w-1.5 rounded-full',
                isStreaming
                  ? 'bg-[var(--hud-blue,#0a84ff)]'
                  : latestPendingNotices.length > 0 || pendingAlertCount > 0
                    ? 'bg-[#e9a16d]'
                    : effectiveAuthenticated
                      ? 'bg-[var(--hud-ok,#3ddc84)]'
                      : 'bg-[var(--hud-idle,#9a9aa0)]',
              ]"
            />
            {{
              isStreaming
                ? "SSE 核验中"
                : latestPendingNotices.length > 0 || pendingAlertCount > 0
                  ? "等待核实"
                  : effectiveAuthenticated
                    ? "引用已核验"
                    : "公开只读"
            }}
          </span>

          <span
            data-testid="header-latency-pill"
            class="hud-tabular rounded-[5px] bg-white/[0.055] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--hud-dim,#98989d)]"
          >
            {{ latestEndToEndMs }} ms
          </span>

          <button
            type="button"
            aria-label="刷新 HUD 实时快照"
            :disabled="snapshotLoading"
            class="flex h-6 w-6 items-center justify-center rounded-[5px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)] disabled:opacity-50 cursor-pointer"
            @click="loadHudSnapshot()"
          >
            <RefreshCw :class="['h-3.5 w-3.5', snapshotLoading ? 'animate-spin' : '']" />
          </button>

          <button
            type="button"
            data-testid="toggle-inspector-btn"
            :aria-label="inspectorOpen ? '隐藏右侧时间线检查器' : '展开右侧时间线检查器'"
            class="flex h-6 w-6 items-center justify-center rounded-[5px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
            @click="inspectorOpen = !inspectorOpen"
          >
            <PanelRightClose v-if="inspectorOpen" class="h-3.5 w-3.5" />
            <PanelRightOpen v-else class="h-3.5 w-3.5" />
          </button>
        </div>
      </header>

      <!-- Toast / Error Banners -->
      <div
        v-if="toastMessage"
        role="status"
        class="mx-6 mt-2.5 rounded-[8px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/10 px-3 py-1.5 text-[12px] text-[var(--hud-ok,#3ddc84)]"
      >
        {{ toastMessage }}
      </div>
      <div
        v-if="snapshotError"
        role="alert"
        class="mx-6 mt-2.5 rounded-[8px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 px-3 py-1.5 text-[12px] text-[var(--hud-warn,#ffd23f)]"
      >
        {{ snapshotError }}
      </div>

      <!-- MODE A: Clean Borderless Assistant Stream -->
      <template v-if="activePanel === 'assistant'">
        <div ref="streamScrollContainer" class="hud-bare-scroll flex-1 overflow-y-auto px-6 py-5">
          <div class="mx-auto w-full max-w-[760px] space-y-5">
            <!-- Genuine Actionable HUD Alerts -->
            <div v-if="snapshot.activeAlerts.length > 0" class="space-y-2.5">
              <div
                v-if="hiddenAlertCount > 0 || (showAllAlerts && snapshot.activeAlerts.length > 1)"
                data-testid="workbench-alerts-summary-bar"
                class="flex items-center justify-between gap-2 rounded-[8px] border border-[var(--hud-warn,#ffd23f)]/25 bg-[var(--hud-warn,#ffd23f)]/8 px-3 py-1.5 text-[12px]"
              >
                <span class="truncate text-[var(--hud-ink,#f5f5f7)]">
                  <span class="font-medium text-[var(--hud-warn,#ffd23f)]">校务待核实</span>
                  <span class="mx-1.5 text-[var(--hud-muted,#6e6e73)]">·</span>
                  <span class="text-[var(--hud-dim,#98989d)]">
                    {{
                      currentMessages.length > 0 && !showAllAlerts
                        ? `共 ${snapshot.activeAlerts.length} 条 BR-09 变更提醒已折叠`
                        : `其余 ${hiddenAlertCount} 条 BR-09 变更提醒`
                    }}
                  </span>
                </span>
                <button
                  type="button"
                  data-testid="toggle-all-alerts-btn"
                  class="inline-flex shrink-0 items-center gap-1 rounded-[5px] px-2 py-0.5 text-[11.5px] font-medium text-[var(--hud-ink,#f5f5f7)] transition-colors hover:bg-white/[0.08] cursor-pointer"
                  @click="showAllAlerts = !showAllAlerts"
                >
                  <span>{{ showAllAlerts ? "收起提醒" : "展开查看" }}</span>
                  <ChevronRight
                    :class="[
                      'h-3 w-3 transition-transform',
                      showAllAlerts ? 'rotate-90' : '',
                    ]"
                  />
                </button>
              </div>

              <HudActionStreamCard
                v-for="alert in visibleActiveAlerts"
                :key="alert.id"
                :badge="alert.badge"
                :kind="alert.kind"
                :severity="alert.severity"
                :title="alert.title"
                :summary="alert.summary"
                :command-preview="alert.commandPreview"
                :primary-action-label="alert.primaryActionLabel"
                :secondary-action-label="alert.secondaryActionLabel"
                :official-url="alert.officialUrl"
                :timestamp="alert.createdAt.slice(11, 16)"
                @primary-action="handleAlertPrimary(alert)"
                @secondary-action="handleAlertSecondary(alert)"
              />
            </div>

            <!-- Clean Empty State Starter Prompts -->
            <div
              v-if="currentMessages.length === 0"
              class="rounded-[11px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-4 space-y-3"
            >
              <div>
                <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
                  有依据才作答，不编造时间与地点
                </h2>
                <p class="mt-0.5 text-[12px] text-[var(--hud-dim,#98989d)]">
                  融合官方已审核公告（RRF 混合检索）、只读 tongji-cli 实时数据与 BR-09 改址待核实保护。
                </p>
              </div>

              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="prompt in STARTER_PROMPTS"
                  :key="prompt"
                  type="button"
                  class="rounded-[7px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-white/[0.04] px-2.5 py-1.5 text-[12px] text-[var(--hud-ink,#f5f5f7)] transition-colors hover:bg-white/[0.09] cursor-pointer"
                  @click="sendQuestion(prompt)"
                >
                  {{ prompt }}
                </button>
              </div>
            </div>

            <!-- Borderless Conversation Turns Stream -->
            <div v-else class="space-y-6">
              <div v-for="msg in currentMessages" :key="msg.localId" class="space-y-3.5">
                <!-- Vibrant #0a84ff Apple/Agent-HUD Blue User Prompt Pill (workbench.zh-CN.png parity) -->
                <div class="flex justify-end">
                  <div
                    data-testid="workbench-user-bubble"
                    class="hud-user-bubble max-w-[82%] bg-[#0a84ff] text-white rounded-[16px] rounded-br-[5px] px-4 py-2 text-[13px] leading-[1.55] shadow-xs"
                  >
                    <p class="whitespace-pre-wrap">{{ msg.question }}</p>
                  </div>
                </div>

                <!-- Borderless Assistant Turn Directly on var(--hud-bg) -->
                <div data-testid="workbench-assistant-turn" class="space-y-2.5">
                  <!-- Assistant Turn Header: 12px Warm Spark + HH:MM Timestamp + Subtle Outcome -->
                  <div class="flex flex-wrap items-center gap-1.5 text-[11.5px] text-[var(--hud-dim,#98989d)]">
                    <Sparkles class="h-3 w-3 shrink-0 text-[var(--hud-peach,#e9a16d)]" aria-hidden="true" />
                    <span
                      data-testid="turn-timestamp"
                      class="hud-tabular text-[11.5px] text-[var(--hud-muted,#6e6e73)]"
                    >
                      {{ msg.timestampHm }}
                    </span>

                    <template v-if="msg.streaming">
                      <span aria-hidden="true" class="text-[var(--hud-muted,#6e6e73)]">·</span>
                      <span class="inline-flex items-center gap-1.5 text-[var(--hud-turn,#82aaff)]">
                        <Loader2 class="h-3 w-3 animate-spin" />
                        正在检索依据并核验引用...
                      </span>
                    </template>
                    <template v-else-if="msg.answer !== null">
                      <span aria-hidden="true" class="text-[var(--hud-muted,#6e6e73)]">·</span>
                      <span>{{ formatOutcomeLabel(msg.answer.outcome) }}</span>
                    </template>
                    <template v-else-if="msg.aborted">
                      <span aria-hidden="true" class="text-[var(--hud-muted,#6e6e73)]">·</span>
                      <span>已停止生成</span>
                    </template>

                    <!-- Inline Tool Trace Summary -->
                    <button
                      v-if="turnTraces(msg).length > 0"
                      type="button"
                      data-testid="inline-tool-trace"
                      class="inline-flex items-center gap-1 rounded-[5px] bg-white/[0.05] px-1.5 py-0.5 font-mono text-[11px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.09] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                      @click="
                        inspectorOpen = true;
                        inspectorTab = 'timeline';
                      "
                    >
                      <Terminal class="h-3 w-3 text-[var(--hud-ok,#3ddc84)]" />
                      <span>
                        {{ turnTraces(msg).map((t) => t.toolName).join(", ") }}
                      </span>
                    </button>
                  </div>

                  <!-- PII Desensitization Inline Notice -->
                  <p
                    v-if="msg.answer?.piiSanitizedWarning"
                    class="inline-flex items-center gap-1.5 text-[12px] text-[var(--hud-warn,#ffd23f)]"
                  >
                    <ShieldAlert class="h-3.5 w-3.5 shrink-0" />
                    <span>提问中的学工号或联系方式已在入库检索前自动脱敏。</span>
                  </p>

                  <!-- Error Alert -->
                  <div
                    v-if="msg.errorMessage"
                    role="alert"
                    class="rounded-[8px] border border-[#ff453a]/35 bg-[#ff453a]/10 px-3 py-2 text-[12.5px] text-[#ff453a]"
                  >
                    {{ msg.errorMessage }}
                  </div>

                  <!-- Borderless 13.5px/1.65 Prose with Sleek Inline Code Chips -->
                  <div
                    v-if="displayProseText(msg).length > 0"
                    data-testid="workbench-assistant-prose"
                    class="text-[13.5px] leading-[1.65] text-[var(--hud-ink,#f5f5f7)] whitespace-pre-wrap"
                  >
                    <template
                      v-for="(seg, sIdx) in tokenizeProseSegments(displayProseText(msg))"
                      :key="sIdx"
                    >
                      <code
                        v-if="seg.kind === 'chip'"
                        data-testid="prose-inline-chip"
                        class="hud-inline-chip rounded-[4px] px-1.5 py-[1px] font-mono text-[12.5px]"
                      >{{ seg.text }}</code>
                      <template v-else>{{ seg.text }}</template>
                    </template>
                  </div>

                  <!-- Deduplicated Multi-Facet Structured Facts (Only When Not Covered by Prose) -->
                  <div
                    v-if="distinctConfirmedFacts(msg).length > 0"
                    data-testid="distinct-facts-list"
                    class="divide-y divide-[var(--hud-hairline,rgba(255,255,255,0.08))] rounded-[8px] border border-[var(--hud-hairline,rgba(255,255,255,0.08))] bg-[var(--hud-input,#1c1c1e)]"
                  >
                    <div
                      v-for="(fact, fIdx) in distinctConfirmedFacts(msg)"
                      :key="`${fact.factKey}-${fIdx}`"
                      data-testid="distinct-fact-row"
                      class="flex items-baseline gap-2.5 px-3 py-2 text-[12.5px] leading-[1.55]"
                    >
                      <span class="shrink-0 font-mono text-[10.5px] text-[var(--hud-muted,#6e6e73)]">
                        {{ fact.factKey }}
                      </span>
                      <span class="text-[var(--hud-ink,#f5f5f7)]">
                        <template
                          v-for="(seg, fSegIdx) in tokenizeProseSegments(fact.statement)"
                          :key="fSegIdx"
                        >
                          <code
                            v-if="seg.kind === 'chip'"
                            data-testid="prose-inline-chip"
                            class="hud-inline-chip rounded-[4px] px-1.5 py-[1px] font-mono text-[12px]"
                          >{{ seg.text }}</code>
                          <template v-else>{{ seg.text }}</template>
                        </template>
                      </span>
                    </div>
                  </div>

                  <!-- Distinct Unconfirmed Items -->
                  <p
                    v-if="distinctUnconfirmedItems(msg).length > 0"
                    class="text-[12px] text-[var(--hud-dim,#98989d)]"
                  >
                    暂未查到依据：{{ distinctUnconfirmedItems(msg).join("、") }}
                  </p>

                  <!-- Understated Disclosure ("1 条校方原文 · 端到端 2 ms  +1 -0  >", workbench.zh-CN.png parity) -->
                  <div v-if="msg.answer !== null" class="space-y-2 pt-0.5">
                    <div class="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                      <button
                        type="button"
                        data-testid="citation-disclosure-toggle"
                        :aria-expanded="isCitationExpanded(msg.localId)"
                        class="inline-flex flex-wrap items-center gap-2 text-[12px] text-[var(--hud-dim,#98989d)] transition-colors hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                        @click="toggleCitationDisclosure(msg.localId)"
                      >
                        <span class="hud-tabular">
                          {{ msg.answer.citations.length }} 条校方原文<template
                            v-if="
                              msg.answer.timingMs?.endToEndMs !== null &&
                              msg.answer.timingMs?.endToEndMs !== undefined
                            "
                          >
                            · 端到端 {{ msg.answer.timingMs.endToEndMs }} ms
                          </template>
                        </span>

                        <span class="hud-tabular inline-flex items-center gap-1.5 font-mono text-[11.5px] font-medium">
                          <span
                            data-testid="confirmed-counter"
                            :title="`已核实 ${confirmedCount(msg)} 项`"
                            class="text-[#3ddc84]"
                          >
                            +{{ confirmedCount(msg) }}
                          </span>
                          <span
                            data-testid="pending-counter"
                            :title="`待核实 ${pendingCount(msg)} 项`"
                            :class="
                              pendingCount(msg) > 0
                                ? 'text-[#ff6961]'
                                : 'text-[var(--hud-muted,#6e6e73)]'
                            "
                          >
                            -{{ pendingCount(msg) }}
                          </span>
                        </span>

                        <ChevronRight
                          :class="[
                            'h-3.5 w-3.5 shrink-0 opacity-75 transition-transform duration-150',
                            isCitationExpanded(msg.localId) ? 'rotate-90' : '',
                          ]"
                        />
                      </button>

                      <!-- Quiet Inline Feedback Controls -->
                      <div class="flex items-center gap-1 text-[11.5px]">
                        <button
                          type="button"
                          aria-label="标记回答有帮助"
                          :class="[
                            'inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 transition-colors cursor-pointer',
                            msg.feedback === true
                              ? 'text-[#3ddc84]'
                              : 'text-[var(--hud-muted,#6e6e73)] hover:text-[var(--hud-ink,#f5f5f7)]',
                          ]"
                          @click="handleFeedback(msg.answer.answerId, true)"
                        >
                          <ThumbsUp class="h-3 w-3" />
                          <span>有帮助</span>
                        </button>
                        <button
                          type="button"
                          aria-label="标记回答无帮助"
                          :class="[
                            'inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 transition-colors cursor-pointer',
                            msg.feedback === false
                              ? 'text-[#ffd23f]'
                              : 'text-[var(--hud-muted,#6e6e73)] hover:text-[var(--hud-ink,#f5f5f7)]',
                          ]"
                          @click="handleFeedback(msg.answer.answerId, false)"
                        >
                          <ThumbsDown class="h-3 w-3" />
                          <span>无帮助</span>
                        </button>
                        <button
                          type="button"
                          aria-label="提交信息纠错"
                          class="inline-flex items-center gap-1 rounded-[5px] px-1.5 py-0.5 text-[var(--hud-muted,#6e6e73)] transition-colors hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                          @click="openCorrectionModal(msg.answer.answerId)"
                        >
                          <Flag class="h-3 w-3" />
                          <span>纠错</span>
                        </button>
                      </div>
                    </div>

                    <!-- Expanded Inset #1c1c1e Citation Cards -->
                    <div
                      v-if="isCitationExpanded(msg.localId) && msg.answer.citations.length > 0"
                      data-testid="inline-citation-drawer"
                      class="space-y-2"
                    >
                      <div
                        v-for="(cit, cIdx) in msg.answer.citations"
                        :key="`${cit.chunkId}-${cIdx}`"
                        data-testid="inline-citation-card"
                        class="rounded-[8px] border border-[var(--hud-hairline,rgba(255,255,255,0.08))] bg-[var(--hud-input,#1c1c1e)] px-3.5 py-2.5 space-y-1.5"
                      >
                        <div class="flex flex-wrap items-center justify-between gap-2">
                          <span class="text-[12.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
                            {{ cit.sourceTitle }}
                          </span>
                          <span class="text-[11px] text-[var(--hud-muted,#6e6e73)]">
                            {{ cit.publisherUnit ? `${cit.publisherUnit} · ` : "" }}{{ cit.sourceLocator }}
                          </span>
                        </div>
                        <p class="text-[12px] leading-relaxed text-[var(--hud-dim,#98989d)]">
                          “{{ cit.excerpt }}”
                        </p>
                        <div class="flex items-center justify-between gap-2 text-[11px]">
                          <button
                            type="button"
                            class="text-[var(--hud-muted,#6e6e73)] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                            @click="
                              inspectorOpen = true;
                              inspectorTab = 'citations';
                            "
                          >
                            在右侧检查器固定
                          </button>
                          <a
                            :href="cit.sourceUrl"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="inline-flex items-center gap-1 text-[var(--hud-turn,#82aaff)] hover:underline"
                          >
                            <span>查看校方原文</span>
                            <ExternalLink class="h-3 w-3" />
                          </a>
                        </div>
                      </div>
                    </div>
                  </div>

                  <!-- Actionable Card 1: BR-09 Pending-Change Verification Notice -->
                  <HudActionStreamCard
                    v-if="
                      msg.answer !== null &&
                      (msg.answer.outcome.resultType === 'partial_pending_change' ||
                        msg.answer.outcome.resultType === 'pending_only') &&
                      msg.answer.outcome.pendingNotices.length > 0
                    "
                    badge="BR-09 核实"
                    kind="pending_change"
                    severity="warning"
                    title="公告存在待审变更，已自动屏蔽未核实字段"
                    :summary="msg.answer.outcome.pendingNotices.map((n) => n.notice).join('；')"
                    :command-preview="`待复核字段（${formatPendingNoticesFieldsZh(msg.answer.outcome.pendingNotices)}）已按 BR-09 隔离 · 点击核对官方原文`"
                    primary-action-label="核对原文引用"
                    secondary-action-label="提交纠错"
                    :official-url="msg.answer.outcome.pendingNotices[0]?.sourceUrl ?? null"
                    :timestamp="msg.timestampHm"
                    @primary-action="
                      inspectorOpen = true;
                      inspectorTab = 'citations';
                    "
                    @secondary-action="openCorrectionModal(msg.answer.answerId)"
                  />

                  <!-- Actionable Card 2: Refusal Official-Help Escalation -->
                  <HudActionStreamCard
                    v-if="msg.answer !== null && msg.answer.outcome.resultType === 'refused'"
                    badge="零依据拒答"
                    kind="refused"
                    severity="critical"
                    title="当前未检索到足够依据，拒绝猜测具体时间或地点"
                    summary="知识库与实时校务工具均未命中已审核依据，可通过官方求助通道或转交人工咨询工单核实。"
                    command-preview="零已核实依据 · 已触发拒答守卫并开放官方求助与人工咨询"
                    :primary-action-label="msg.consultationSubmitted ? '已转人工工单' : '转人工咨询'"
                    secondary-action-label="官方求助通道"
                    :official-url="msg.answer.outcome.helpEntryUrl"
                    :timestamp="msg.timestampHm"
                    :busy="msg.consultationSubmitted"
                    @primary-action="handleSubmitConsultation(msg.answer.turnId, msg.question)"
                    @secondary-action="
                      msg.answer.outcome.resultType === 'refused'
                        ? openExternalUrl(msg.answer.outcome.helpEntryUrl)
                        : undefined
                    "
                  />
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Floating Bottom #323234 / bg-white/[0.055] Agent-HUD Composer (workbench.zh-CN.png parity) -->
        <div class="shrink-0 px-6 pb-3.5 pt-1">
          <form
            data-testid="workbench-composer-form"
            class="hud-composer-surface mx-auto w-full max-w-[760px] rounded-[14px] border border-[var(--hud-hairline,rgba(255,255,255,0.09))] bg-white/[0.055] px-3.5 pt-2.5 pb-2 transition-colors focus-within:border-white/20"
            @submit.prevent="sendQuestion()"
          >
            <textarea
              v-model="inputQuestion"
              rows="2"
              maxlength="2000"
              data-testid="workbench-composer-input"
              aria-label="向同济 AI 校园助手提问"
              placeholder="回复同济 AI 校园助手（课表 / 作业 / 讲座 / 班车 / YourTJ 评课），Enter 发送..."
              class="w-full resize-none bg-transparent text-[13px] leading-relaxed text-[var(--hud-ink,#f5f5f7)] placeholder:text-[var(--hud-muted,#6e6e73)] focus:outline-none"
              @keydown="handleComposerKeydown"
            />

            <div class="mt-1.5 flex flex-wrap items-center justify-between gap-2">
              <!-- Understated #98989d Ghost Triggers Along Bottom -->
              <div class="flex flex-wrap items-center gap-1">
                <button
                  type="button"
                  role="switch"
                  :aria-checked="useTongjiCli"
                  data-testid="workbench-toggle-cli"
                  class="hud-composer-ghost inline-flex h-[24px] items-center gap-1 rounded-[6px] px-2 text-[11.5px] text-[#98989d] transition-colors hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                  @click="useTongjiCli = !useTongjiCli"
                >
                  <Zap
                    :class="[
                      'h-3 w-3 transition-opacity',
                      useTongjiCli ? 'opacity-90' : 'opacity-40',
                    ]"
                  />
                  <span>{{ useTongjiCli ? "tongji-cli 实时" : "仅知识库检索" }}</span>
                  <ChevronDown class="h-3 w-3 opacity-55" aria-hidden="true" />
                </button>

                <button
                  type="button"
                  data-testid="workbench-scene-pill"
                  class="hud-composer-ghost inline-flex h-[24px] items-center gap-1 rounded-[6px] px-2 text-[11.5px] text-[#98989d] transition-colors hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                  @click="cycleSceneFilter()"
                >
                  <span>
                    场景 · {{ activeSceneFilter !== null ? SCENE_LABELS[activeSceneFilter] : "全部" }}
                  </span>
                  <ChevronDown class="h-3 w-3 opacity-55" aria-hidden="true" />
                </button>

                <span
                  class="hidden h-[24px] items-center gap-1 px-2 text-[11.5px] text-[#98989d] sm:inline-flex"
                >
                  <ShieldCheck class="h-3 w-3 opacity-75" aria-hidden="true" />
                  <span>BR-09 引用强校验</span>
                </span>
              </div>

              <div>
                <button
                  v-if="isStreaming"
                  type="button"
                  data-testid="workbench-stop-btn"
                  aria-label="停止流式回答"
                  class="flex h-[26px] w-[26px] items-center justify-center rounded-full bg-[#ff453a] text-white transition-all hover:brightness-110 cursor-pointer"
                  @click="stopStreaming()"
                >
                  <Square class="h-2.5 w-2.5 fill-current" />
                </button>
                <button
                  v-else
                  type="submit"
                  data-testid="workbench-send-btn"
                  aria-label="发送提问"
                  :disabled="inputQuestion.trim().length === 0"
                  class="hud-send-btn flex h-[26px] w-[26px] items-center justify-center rounded-full bg-[#0a84ff] text-white transition-all hover:brightness-110 disabled:opacity-38 cursor-pointer"
                >
                  <ArrowUp class="h-3.5 w-3.5 stroke-[2.4]" />
                </button>
              </div>
            </div>
          </form>
        </div>
      </template>

      <!-- MODE B: Embedded Campus Domain Panels -->
      <div v-else data-testid="workbench-embedded-domain" class="hud-bare-scroll flex-1 overflow-y-auto p-5">
        <div class="mx-auto max-w-5xl text-[var(--hud-ink,#f5f5f7)]">
          <WeeklyTimetableGrid
            v-if="activePanel === 'timetable'"
            :authenticated="effectiveAuthenticated"
            @ask-assistant="handleDomainAskAssistant"
            @request-login="auth.openAuthModal()"
          />
          <CourseDecisionExplorer
            v-else-if="activePanel === 'courses'"
            @ask-assistant="handleDomainAskAssistant"
          />
          <CampusLifeQuickCards
            v-else-if="activePanel === 'life'"
            @ask-assistant="handleDomainAskAssistant"
          />
          <EventDiscoveryAndSubPanel
            v-else-if="activePanel === 'events'"
            :authenticated="effectiveAuthenticated"
            @request-login="auth.openAuthModal()"
          />
        </div>
      </div>
    </main>

    <!-- PANE 3: Right 316px Toggleable Branching Timeline & Swimlane Inspector -->
    <HudBranchTimeline
      v-if="inspectorOpen"
      :nodes="timelineNodes"
      :citations="latestCitations"
      :pending-notices="latestPendingNotices"
      :pulse-items="snapshot.pulseItems"
      :pending-alert-count="pendingAlertCount"
      :is-kb-admin="isKbAdmin"
      :authenticated="effectiveAuthenticated"
      :active-tab="inspectorTab"
      :turn-pipeline="latestTurnPipeline"
      @ask-pulse="handleDomainAskAssistant"
      @open-route="navigateRoute"
      @close="inspectorOpen = false"
    />

    <!-- Correction Report Modal -->
    <HModal
      :open="correctionModalOpen"
      title="提交信息纠错单"
      subtitle="纠错工单将进入知识管理员审核队列，不会绕过审核直接修改公开知识库（BR-12）。"
      @close="correctionModalOpen = false"
    >
      <div class="space-y-3.5">
        <div>
          <label for="wb-correction-type" class="block text-xs font-medium text-[var(--hud-dim,#98989d)]">
            问题类型
          </label>
          <select
            id="wb-correction-type"
            v-model="correctionReportType"
            class="mt-1.5 w-full rounded-[8px] border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-input,#1c1c1e)] px-3 py-2 text-[13px] text-[var(--hud-ink,#f5f5f7)]"
          >
            <option v-for="code in CORRECTION_REPORT_TYPES" :key="code" :value="code">
              {{ CORRECTION_REPORT_LABELS[code] }}
            </option>
          </select>
        </div>
        <div>
          <label for="wb-correction-desc" class="block text-xs font-medium text-[var(--hud-dim,#98989d)]">
            纠错说明（必填）
          </label>
          <textarea
            id="wb-correction-desc"
            v-model="correctionDescription"
            rows="4"
            maxlength="1000"
            placeholder="请说明错误字段与最新官方来源..."
            class="mt-1.5 w-full rounded-[8px] border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-input,#1c1c1e)] px-3 py-2 text-[13px] text-[var(--hud-ink,#f5f5f7)]"
          />
        </div>
        <p v-if="correctionError" role="alert" class="text-xs text-[#ff453a]">
          {{ correctionError }}
        </p>
      </div>
      <template #footer>
        <HButton variant="bordered" color="default" size="sm" @click="correctionModalOpen = false">
          取消
        </HButton>
        <HButton
          variant="solid"
          color="primary"
          size="sm"
          :loading="correctionSubmitting"
          @click="handleSubmitCorrection"
        >
          提交纠错
        </HButton>
      </template>
    </HModal>
  </div>
</template>

<style scoped>
.hud-inline-chip {
  background-color: rgba(255, 255, 255, 0.08);
  color: var(--hud-ink, #f5f5f7);
}

.hud-composer-ghost:hover {
  background-color: rgba(255, 255, 255, 0.06);
}

:global([data-theme="light"]) .hud-user-bubble {
  background-color: #007aff;
  color: #ffffff;
}

:global([data-theme="light"]) .hud-inline-chip {
  background-color: rgba(0, 0, 0, 0.065);
  color: var(--hud-ink, #1d1d1f);
}

:global([data-theme="light"]) .hud-composer-surface {
  background-color: #ffffff;
  border-color: rgba(0, 0, 0, 0.1);
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.045);
}

:global([data-theme="light"]) .hud-composer-ghost {
  color: #6e6e73;
}

:global([data-theme="light"]) .hud-composer-ghost:hover {
  background-color: rgba(0, 0, 0, 0.055);
  color: #1d1d1f;
}

:global([data-theme="light"]) .hud-send-btn {
  background-color: #007aff;
}
</style>
