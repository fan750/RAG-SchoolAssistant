<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowLeft,
  ArrowUp,
  CheckCircle2,
  ChevronRight,
  Command,
  ExternalLink,
  Flag,
  HelpCircle,
  LifeBuoy,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Square,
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
} from "../components/workbench/HudBranchTimeline.vue";
import HudLeftRailAndTree, {
  type HudActiveAlertItem,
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
import { useCommandPalette } from "../composables/useCommandPalette";
import { useHudTheme } from "../composables/useHudTheme";
import {
  type AnswerId,
  CORRECTION_REPORT_LABELS,
  CORRECTION_REPORT_TYPES,
  type CitationItem,
  type ConversationId,
  type CorrectionReportType,
  type PendingNotice,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
  type TurnId,
  formatOutcomeLabel,
  isConversationId,
  isSceneCode,
} from "../types/domain";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const hudTheme = useHudTheme();
const palette = useCommandPalette();
const lifecycleController = new AbortController();

const FALLBACK_VITAL_RINGS: readonly HudVitalRingItem[] = [
  {
    id: "jw_schedule",
    label: "教务课表",
    shortLabel: "教务",
    level: "idle",
    percent: null,
    figure: "待登录",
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
    figure: "未认证",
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
    figure: "开放中",
    detail: "四平 / 嘉定图书馆 08:00-22:00",
    subdetail: "公开实时状态",
    officialUrl: "https://space.tongji.edu.cn/",
  },
  {
    id: "campus_card",
    label: "校园一卡通",
    shortLabel: "¥一卡通",
    level: "idle",
    percent: null,
    figure: "未认证",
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
    figure: "正常",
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
            commandPreview: "$ tongji login --site jw --json  # 只读本地会话同步",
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

function detectDesktopHost(): boolean {
  if (typeof window === "undefined") return false;
  if (!isRecord(window)) return false;
  return window["__TONGJI_HUD_DESKTOP__"] === true;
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

// Shell state
const isDesktopHost = ref(detectDesktopHost());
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

// Active main panel & conversation state
const activePanel = ref<WorkbenchDomainPanel>("assistant");
const activePanelTitle = ref("同济 AI 校园助手");
const activePanelSubtitle = ref("实时工具调用 · RRF 混合检索 · BR-09 引用强校验");
const activeConversationId = ref<ConversationId | null>(null);
const activeSceneFilter = ref<SceneCode | null>(null);
const useTongjiCli = ref(true);
const inputQuestion = ref("");
const messagesByConversation = ref<Record<string, AssistantMessageState[]>>({});
const activeStreamController = ref<AbortController | null>(null);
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

const currentMessages = computed<readonly AssistantMessageState[]>(() => {
  const key = activeConversationId.value ?? "draft";
  return messagesByConversation.value[key] ?? [];
});

const isStreaming = computed(() => activeStreamController.value !== null);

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

const subToolSummaryTokens = computed<readonly string[]>(() => {
  const tokens: string[] = [];
  for (const msg of currentMessages.value) {
    const traces =
      msg.answer && msg.answer.toolTraces.length > 0 ? msg.answer.toolTraces : msg.liveTraces;
    for (const trace of traces) {
      if (!tokens.includes(trace.toolName)) {
        tokens.push(trace.toolName);
      }
    }
  }
  if (tokens.length === 0) {
    return ["calendar_week", "hybrid_rag", "br09_guard"];
  }
  return tokens.slice(0, 4);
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
      durationBadge: "缓存命中",
      status: "ok",
      timestamp: snapshotTime,
    });
    nodes.push({
      id: "boot-rag",
      lane: 1,
      kind: "rag",
      title: "RRF 混合检索索引就绪",
      subtitle: "Keyword + Vector 双路召回待命",
      durationBadge: "ADR-003",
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
      durationBadge: pendingAlertCount.value > 0 ? "BR-09" : "0 告警",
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
      timestamp: null,
    });

    const traces =
      msg.answer && msg.answer.toolTraces.length > 0 ? msg.answer.toolTraces : msg.liveTraces;
    traces.forEach((trace, tIdx) => {
      nodes.push({
        id: `tool-${msg.localId}-${tIdx}`,
        lane: 1,
        kind: "tool",
        title: `tongji-cli · ${trace.toolName}`,
        subtitle: trace.summaryText || trace.status,
        durationBadge: trace.status === "ok" ? "实时" : trace.status,
        status: trace.status === "ok" || trace.status === "partial" ? "ok" : "warning",
        timestamp: trace.fetchedAt !== null ? trace.fetchedAt.slice(11, 16) : null,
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
            : `${evidenceCount} 条`,
        status: evidenceCount > 0 ? "ok" : "warning",
        timestamp: null,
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
        durationBadge: msg.answer.repairCount > 0 ? `修正×${msg.answer.repairCount}` : "已校验",
        status: isPending ? "warning" : outcome.resultType === "refused" ? "critical" : "ok",
        timestamp: null,
      });
    }
  });

  return nodes;
});

function confirmedCount(msg: AssistantMessageState): number {
  const outcome = msg.answer?.outcome;
  if (outcome === undefined) return 0;
  if (
    outcome.resultType === "complete" ||
    outcome.resultType === "partial_missing" ||
    outcome.resultType === "partial_pending_change"
  ) {
    return outcome.confirmedFacts.length;
  }
  return 0;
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
    const hydrated: AssistantMessageState[] = res.value.map((turn) => ({
      localId: `turn-${turn.turnId}`,
      question: turn.question,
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
      activePanelSubtitle.value = selection.subtitle;
      return;
    case "session":
      activePanel.value = "assistant";
      activePanelTitle.value = selection.title;
      activePanelSubtitle.value = "多轮追问会话 · 实时工具与引用核验";
      if (isConversationId(selection.conversationId)) {
        activeConversationId.value = selection.conversationId;
        void hydrateSessionTurns(selection.conversationId);
      }
      return;
    case "prompt":
      activePanel.value = "assistant";
      activePanelTitle.value = selection.contextLabel;
      activePanelSubtitle.value = "实时工具调用 · RRF 混合检索 · BR-09 引用强校验";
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
  activePanelSubtitle.value = "实时工具调用 · RRF 混合检索 · BR-09 引用强校验";
}

function handleDomainAskAssistant(question: string, contextLabel: string): void {
  activePanel.value = "assistant";
  activePanelTitle.value = contextLabel;
  activePanelSubtitle.value = "来自校园功能面板的一键上下文追问";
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
    void navigateRoute(alert.primaryActionRoute);
  }
}

function handleAlertSecondary(alert: HudActiveAlertItem): void {
  if (alert.officialUrl.length > 0 && typeof window !== "undefined") {
    if (!postNativeDesktopMessage({ action: "openExternal", url: alert.officialUrl })) {
      window.open(alert.officialUrl, "_blank", "noopener,noreferrer");
    }
  }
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
  updater: (prev: AssistantMessageState) => AssistantMessageState,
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
  const initialMsg: AssistantMessageState = {
    localId,
    question: text,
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
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [convId]: [...prevList, initialMsg],
  };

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
            case "tool.executed":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                liveTraces: [...prev.liveTraces, ...event.traces],
              }));
              break;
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
              break;
            case "turn.completed":
              updateMessage(convId, localId, (prev) => ({
                ...prev,
                streaming: false,
                answer: event.answer,
              }));
              break;
            case "turn.error":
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
    :class="[
      'flex min-h-[calc(100vh-4rem)] w-full overflow-hidden rounded-2xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-bg,#282828)] text-[var(--hud-ink,#f5f5f7)] shadow-2xl',
      isDesktopHost ? 'pt-7' : '',
    ]"
  >
    <!-- PANE 1: Left 52px Vital Ring Rail + 256px Collapsible Campus Domain Tree -->
    <HudLeftRailAndTree
      :vital-rings="snapshot.vitalRings"
      :recent-sessions="snapshot.recentSessions"
      :pulse-items="snapshot.pulseItems"
      :pending-alert-count="pendingAlertCount"
      :host-label="snapshot.hostLabel"
      :semester-label="snapshot.semesterWeek.label"
      :authenticated="effectiveAuthenticated"
      :active-selection-key="activeSelectionKey"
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
      <!-- Top Title Header + Status Pill -->
      <header class="border-b border-[var(--hud-border,rgba(255,255,255,0.12))] px-5 py-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex min-w-0 items-center gap-2.5">
            <button
              v-if="activePanel !== 'assistant'"
              type="button"
              data-testid="back-to-assistant-btn"
              class="inline-flex items-center gap-1 rounded-lg border border-white/12 bg-white/5 px-2.5 py-1 text-xs font-medium text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="handleNewSession()"
            >
              <ArrowLeft class="h-3.5 w-3.5" />
              返回助手流
            </button>
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h1 class="truncate text-sm font-semibold tracking-tight text-[var(--hud-ink,#f5f5f7)]">
                  {{ activePanelTitle }}
                </h1>
                <span
                  :class="[
                    'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium',
                    isStreaming
                      ? 'bg-[var(--hud-blue,#0a84ff)]/20 text-[var(--hud-turn,#82aaff)]'
                      : effectiveAuthenticated
                        ? 'bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]'
                        : 'bg-white/10 text-[var(--hud-dim,#98989d)]',
                  ]"
                >
                  <span
                    :class="[
                      'h-1.5 w-1.5 rounded-full',
                      isStreaming
                        ? 'bg-[var(--hud-blue,#0a84ff)]'
                        : effectiveAuthenticated
                          ? 'bg-[var(--hud-ok,#3ddc84)]'
                          : 'bg-[var(--hud-idle,#9a9aa0)]',
                    ]"
                  />
                  {{
                    isStreaming
                      ? "SSE 核验中"
                      : effectiveAuthenticated
                        ? "实时就绪"
                        : "访客浏览模式"
                  }}
                </span>
              </div>
              <p class="mt-0.5 truncate text-[11px] text-[var(--hud-dim,#98989d)]">
                {{ activePanelSubtitle }}
              </p>
            </div>
          </div>

          <div class="flex items-center gap-1.5">
            <button
              type="button"
              aria-label="打开全局指令面板"
              class="inline-flex items-center gap-1 rounded-lg border border-white/12 bg-white/5 px-2.5 py-1.5 text-[11px] font-medium text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="palette.openPalette()"
            >
              <Command class="h-3 w-3" />
              <span>⌘K</span>
            </button>

            <button
              type="button"
              aria-label="刷新 HUD 实时快照"
              :disabled="snapshotLoading"
              class="flex h-7 w-7 items-center justify-center rounded-lg border border-white/12 bg-white/5 text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] disabled:opacity-50 cursor-pointer"
              @click="loadHudSnapshot()"
            >
              <RefreshCw :class="['h-3.5 w-3.5', snapshotLoading ? 'animate-spin' : '']" />
            </button>

            <button
              type="button"
              data-testid="toggle-inspector-btn"
              :aria-label="inspectorOpen ? '隐藏右侧时间线检查器' : '展开右侧时间线检查器'"
              class="flex h-7 w-7 items-center justify-center rounded-lg border border-white/12 bg-white/5 text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
              @click="inspectorOpen = !inspectorOpen"
            >
              <PanelRightClose v-if="inspectorOpen" class="h-3.5 w-3.5" />
              <PanelRightOpen v-else class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        <!-- Sub-tool Summary Strip -->
        <button
          type="button"
          data-testid="subtool-summary-strip"
          class="mt-2.5 flex w-full items-center justify-between gap-2 rounded-xl border border-white/8 bg-black/20 px-3 py-1.5 text-left text-[11px] text-[var(--hud-dim,#98989d)] transition-colors hover:border-white/15 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
          @click="
            inspectorOpen = true;
            inspectorTab = 'timeline';
          "
        >
          <span class="truncate font-mono">
            子工具 · {{ subToolSummaryTokens.join(" · ") }}
          </span>
          <ChevronRight class="h-3.5 w-3.5 shrink-0 opacity-70" />
        </button>
      </header>

      <!-- Toast / Error Banners -->
      <div v-if="toastMessage" role="status" class="mx-5 mt-3 rounded-xl border border-[var(--hud-ok,#3ddc84)]/35 bg-[var(--hud-ok,#3ddc84)]/12 px-3.5 py-2 text-xs text-[var(--hud-ok,#3ddc84)]">
        {{ toastMessage }}
      </div>
      <div v-if="snapshotError" role="alert" class="mx-5 mt-3 rounded-xl border border-[var(--hud-warn,#ffd23f)]/35 bg-[var(--hud-warn,#ffd23f)]/12 px-3.5 py-2 text-xs text-[var(--hud-warn,#ffd23f)]">
        {{ snapshotError }}
      </div>

      <!-- MODE A: Interactive Assistant Conversation Stream -->
      <template v-if="activePanel === 'assistant'">
        <div class="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          <!-- Active HUD Alerts (Tongji IAM / BR-09 Pending Change / Event Updates) -->
          <div v-if="snapshot.activeAlerts.length > 0" class="space-y-2.5">
            <HudActionStreamCard
              v-for="alert in snapshot.activeAlerts"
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

          <!-- Empty State Starter Prompts -->
          <div
            v-if="currentMessages.length === 0"
            class="rounded-2xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-5 space-y-3.5"
          >
            <div class="flex items-center gap-2.5">
              <div class="flex h-9 w-9 items-center justify-center rounded-xl bg-[var(--hud-blue,#0a84ff)]/20 text-[var(--hud-turn,#82aaff)]">
                <Sparkles class="h-4.5 w-4.5" />
              </div>
              <div>
                <h2 class="text-sm font-semibold text-[var(--hud-ink,#f5f5f7)]">
                  有依据才作答，不编造时间与地点
                </h2>
                <p class="text-xs text-[var(--hud-dim,#98989d)]">
                  融合官方已审核公告（RRF 混合检索）、只读 tongji-cli 实时数据与 BR-09 改址待核实保护。
                </p>
              </div>
            </div>

            <div class="flex flex-wrap gap-2">
              <button
                v-for="prompt in STARTER_PROMPTS"
                :key="prompt"
                type="button"
                class="rounded-full border border-white/12 bg-white/5 px-3 py-1.5 text-xs text-[var(--hud-ink,#f5f5f7)] transition-colors hover:border-[var(--hud-blue,#0a84ff)]/60 hover:bg-[var(--hud-blue,#0a84ff)]/15 cursor-pointer"
                @click="sendQuestion(prompt)"
              >
                {{ prompt }}
              </button>
            </div>
          </div>

          <!-- Conversation Turns Stream -->
          <div v-else class="space-y-5">
            <div v-for="msg in currentMessages" :key="msg.localId" class="space-y-3">
              <!-- Right-aligned #0a84ff User Bubble -->
              <div class="flex justify-end">
                <div
                  data-testid="workbench-user-bubble"
                  class="max-w-[82%] rounded-2xl rounded-tr-sm bg-[var(--hud-blue,#0a84ff)] px-4 py-2.5 text-sm text-white shadow-sm"
                >
                  <p class="whitespace-pre-wrap leading-relaxed">{{ msg.question }}</p>
                </div>
              </div>

              <!-- Structured Dark Assistant Reply Card -->
              <div
                data-testid="workbench-assistant-card"
                class="space-y-3 rounded-2xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-4"
              >
                <!-- Header: Status + (+confirmed / -pending) Counters -->
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="flex flex-wrap items-center gap-2">
                    <span
                      v-if="msg.streaming"
                      class="inline-flex items-center gap-1.5 rounded-full bg-[var(--hud-blue,#0a84ff)]/20 px-2.5 py-0.5 text-[11px] font-medium text-[var(--hud-turn,#82aaff)]"
                    >
                      <Loader2 class="h-3 w-3 animate-spin" />
                      正在检索依据并核验引用...
                    </span>
                    <span
                      v-else-if="msg.answer !== null"
                      class="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-[var(--hud-ink,#f5f5f7)]"
                    >
                      {{ formatOutcomeLabel(msg.answer.outcome) }}
                    </span>
                    <span
                      v-else-if="msg.aborted"
                      class="rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] text-[var(--hud-dim,#98989d)]"
                    >
                      已停止生成
                    </span>

                    <!-- +confirmed / -pending counters -->
                    <span
                      v-if="msg.answer !== null && confirmedCount(msg) > 0"
                      data-testid="confirmed-counter"
                      class="rounded-md bg-[var(--hud-ok,#3ddc84)]/15 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[var(--hud-ok,#3ddc84)] tabular-nums"
                    >
                      +{{ confirmedCount(msg) }} 已核实
                    </span>
                    <span
                      v-if="msg.answer !== null && pendingCount(msg) > 0"
                      data-testid="pending-counter"
                      class="rounded-md bg-[var(--hud-warn,#ffd23f)]/15 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[var(--hud-warn,#ffd23f)] tabular-nums"
                    >
                      -{{ pendingCount(msg) }} 待核实
                    </span>
                  </div>

                  <span
                    v-if="msg.answer?.timingMs?.endToEndMs !== null && msg.answer?.timingMs?.endToEndMs !== undefined"
                    class="font-mono text-[11px] text-[var(--hud-muted,#6e6e73)] tabular-nums"
                  >
                    {{ msg.answer.timingMs.endToEndMs }}ms
                  </span>
                </div>

                <!-- Live Tool Trace Action Cards -->
                <div
                  v-if="(msg.answer?.toolTraces.length ?? 0) > 0 || msg.liveTraces.length > 0"
                  class="space-y-2"
                >
                  <HudActionStreamCard
                    v-for="(trace, tIdx) in (msg.answer && msg.answer.toolTraces.length > 0
                      ? msg.answer.toolTraces
                      : msg.liveTraces)"
                    :key="`${trace.toolName}-${tIdx}`"
                    :badge="trace.sourceKind === 'community_yourtj' ? 'YourTJ 社区' : 'tongji-cli'"
                    kind="tool_trace"
                    :severity="trace.sourceKind === 'community_yourtj' ? 'warning' : 'info'"
                    :title="trace.toolName"
                    :summary="trace.summaryText || '只读校园工具已返回实时数据。'"
                    :command-preview="`$ tongji ${trace.toolName} --json  # status=${trace.status}`"
                    :official-url="trace.officialUrl"
                    :timestamp="trace.fetchedAt !== null ? trace.fetchedAt.slice(11, 16) : null"
                  />
                </div>

                <!-- Error message -->
                <div
                  v-if="msg.errorMessage"
                  role="alert"
                  class="rounded-xl border border-[var(--hud-crit,#ff453a)]/40 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
                >
                  {{ msg.errorMessage }}
                </div>

                <!-- Synthesized / Streamed Answer Text -->
                <div
                  v-if="msg.streamText.trim().length > 0 || (msg.answer?.summaryText ?? '').length > 0"
                  class="rounded-xl border border-white/8 bg-black/20 px-4 py-3 text-sm leading-relaxed text-[var(--hud-ink,#f5f5f7)] whitespace-pre-wrap"
                >
                  {{ msg.streamText.trim().length > 0 ? msg.streamText : msg.answer?.summaryText }}
                </div>

                <!-- Confirmed Facts -->
                <ul
                  v-if="
                    msg.answer !== null &&
                    (msg.answer.outcome.resultType === 'complete' ||
                      msg.answer.outcome.resultType === 'partial_missing' ||
                      msg.answer.outcome.resultType === 'partial_pending_change') &&
                    msg.answer.outcome.confirmedFacts.length > 0
                  "
                  class="space-y-1.5"
                >
                  <li
                    v-for="(fact, fIdx) in msg.answer.outcome.confirmedFacts"
                    :key="`${fact.factKey}-${fIdx}`"
                    class="flex items-start gap-2 rounded-xl border border-[var(--hud-ok,#3ddc84)]/25 bg-[var(--hud-ok,#3ddc84)]/8 px-3 py-2 text-xs text-[var(--hud-ink,#f5f5f7)]"
                  >
                    <CheckCircle2 class="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--hud-ok,#3ddc84)]" />
                    <span>{{ fact.statement }}</span>
                  </li>
                </ul>

                <!-- BR-09 Pending Change Stream Card -->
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
                  :command-preview="`BR-09 guard: pending_fields=[${msg.answer.outcome.pendingNotices.map((n) => n.field).join(', ')}]`"
                  primary-action-label="在右侧查看引用"
                  secondary-action-label="提交纠错"
                  :official-url="msg.answer.outcome.pendingNotices[0]?.sourceUrl ?? null"
                  @primary-action="
                    inspectorOpen = true;
                    inspectorTab = 'citations';
                  "
                  @secondary-action="openCorrectionModal(msg.answer.answerId)"
                />

                <!-- Refused Consultation Action -->
                <div
                  v-if="msg.answer !== null && msg.answer.outcome.resultType === 'refused'"
                  class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/10 p-3 text-xs"
                >
                  <span class="inline-flex items-center gap-1.5 text-[var(--hud-ink,#f5f5f7)]">
                    <HelpCircle class="h-4 w-4 text-[var(--hud-crit,#ff453a)]" />
                    当前未检索到足够依据，拒绝猜测具体时间或地点。
                  </span>
                  <div class="flex items-center gap-2">
                    <a
                      :href="msg.answer.outcome.helpEntryUrl"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="inline-flex items-center gap-1 text-[var(--hud-turn,#82aaff)] hover:underline"
                    >
                      官方求助
                      <ExternalLink class="h-3 w-3" />
                    </a>
                    <button
                      type="button"
                      :disabled="msg.consultationSubmitted"
                      class="inline-flex items-center gap-1 rounded-lg bg-[var(--hud-crit,#ff453a)] px-2.5 py-1 font-medium text-white disabled:opacity-50 cursor-pointer"
                      @click="handleSubmitConsultation(msg.answer.turnId, msg.question)"
                    >
                      <LifeBuoy class="h-3.5 w-3.5" />
                      {{ msg.consultationSubmitted ? "已转人工" : "转人工咨询" }}
                    </button>
                  </div>
                </div>

                <!-- Inline Citations Summary + Feedback Footer -->
                <div
                  v-if="msg.answer !== null"
                  class="flex flex-wrap items-center justify-between gap-2 border-t border-white/8 pt-2.5 text-[11px]"
                >
                  <button
                    v-if="msg.answer.citations.length > 0"
                    type="button"
                    class="inline-flex items-center gap-1.5 rounded-lg bg-white/6 px-2.5 py-1 font-medium text-[var(--hud-turn,#82aaff)] hover:bg-white/12 cursor-pointer"
                    @click="
                      inspectorOpen = true;
                      inspectorTab = 'citations';
                    "
                  >
                    <span>已绑定 {{ msg.answer.citations.length }} 条原文引用</span>
                    <ChevronRight class="h-3 w-3" />
                  </button>
                  <span v-else class="text-[var(--hud-muted,#6e6e73)]">无正文引用切片</span>

                  <div class="flex items-center gap-1.5">
                    <button
                      type="button"
                      aria-label="标记回答有帮助"
                      :class="[
                        'inline-flex items-center gap-1 rounded-lg px-2 py-1 transition-colors cursor-pointer',
                        msg.feedback === true
                          ? 'bg-[var(--hud-ok,#3ddc84)]/20 text-[var(--hud-ok,#3ddc84)]'
                          : 'text-[var(--hud-dim,#98989d)] hover:bg-white/8',
                      ]"
                      @click="handleFeedback(msg.answer.answerId, true)"
                    >
                      <ThumbsUp class="h-3 w-3" />
                      有帮助
                    </button>
                    <button
                      type="button"
                      aria-label="标记回答无帮助"
                      :class="[
                        'inline-flex items-center gap-1 rounded-lg px-2 py-1 transition-colors cursor-pointer',
                        msg.feedback === false
                          ? 'bg-[var(--hud-warn,#ffd23f)]/20 text-[var(--hud-warn,#ffd23f)]'
                          : 'text-[var(--hud-dim,#98989d)] hover:bg-white/8',
                      ]"
                      @click="handleFeedback(msg.answer.answerId, false)"
                    >
                      <ThumbsDown class="h-3 w-3" />
                      无帮助
                    </button>
                    <button
                      type="button"
                      aria-label="提交信息纠错"
                      class="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[var(--hud-dim,#98989d)] hover:bg-white/8 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                      @click="openCorrectionModal(msg.answer.answerId)"
                    >
                      <Flag class="h-3 w-3" />
                      纠错
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Bottom Docked Agent HUD Composer -->
        <div class="border-t border-[var(--hud-border,rgba(255,255,255,0.12))] px-5 py-3.5">
          <form
            class="rounded-2xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-input,#1c1c1e)] p-3 focus-within:border-[var(--hud-blue,#0a84ff)]/60"
            @submit.prevent="sendQuestion()"
          >
            <textarea
              v-model="inputQuestion"
              rows="2"
              maxlength="2000"
              data-testid="workbench-composer-input"
              aria-label="向同济 AI 校园助手提问"
              placeholder="输入校园问题（支持多轮追问与 tongji-cli 实时查课表/作业/校车/评课），Enter 发送..."
              class="w-full resize-none bg-transparent text-sm text-[var(--hud-ink,#f5f5f7)] placeholder:text-[var(--hud-muted,#6e6e73)] focus:outline-none"
              @keydown="handleComposerKeydown"
            />

            <div class="mt-2 flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  data-testid="workbench-scene-pill"
                  class="inline-flex items-center gap-1 rounded-full border border-white/12 bg-white/5 px-2.5 py-1 text-[11px] font-medium text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
                  @click="cycleSceneFilter()"
                >
                  场景 · {{ activeSceneFilter !== null ? SCENE_LABELS[activeSceneFilter] : "全部" }}
                </button>

                <button
                  type="button"
                  role="switch"
                  :aria-checked="useTongjiCli"
                  data-testid="workbench-toggle-cli"
                  :class="[
                    'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer',
                    useTongjiCli
                      ? 'border-[var(--hud-ok,#3ddc84)]/40 bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]'
                      : 'border-white/12 bg-white/5 text-[var(--hud-muted,#6e6e73)]',
                  ]"
                  @click="useTongjiCli = !useTongjiCli"
                >
                  <Zap class="h-3 w-3" />
                  <span>tongji-cli {{ useTongjiCli ? "开启" : "关闭" }}</span>
                </button>

                <span
                  class="inline-flex items-center gap-1 rounded-full border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/12 px-2.5 py-1 text-[11px] font-medium text-[var(--hud-turn,#82aaff)]"
                >
                  <ShieldCheck class="h-3 w-3" />
                  引用强校验 (BR-09)
                </span>
              </div>

              <div>
                <button
                  v-if="isStreaming"
                  type="button"
                  data-testid="workbench-stop-btn"
                  aria-label="停止流式回答"
                  class="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--hud-crit,#ff453a)] text-white shadow-sm hover:brightness-110 cursor-pointer"
                  @click="stopStreaming()"
                >
                  <Square class="h-3.5 w-3.5 fill-current" />
                </button>
                <button
                  v-else
                  type="submit"
                  data-testid="workbench-send-btn"
                  aria-label="发送提问"
                  :disabled="inputQuestion.trim().length === 0"
                  class="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--hud-blue,#0a84ff)] text-white shadow-sm transition-all hover:brightness-110 disabled:opacity-40 cursor-pointer"
                >
                  <ArrowUp class="h-4 w-4 stroke-[2.5]" />
                </button>
              </div>
            </div>
          </form>
        </div>
      </template>

      <!-- MODE B: Embedded Campus Domain Panels -->
      <div v-else data-testid="workbench-embedded-domain" class="flex-1 overflow-y-auto p-5">
        <div class="rounded-2xl bg-[#f8f9fb] p-4 text-zinc-900">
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

    <!-- PANE 3: Right 316px Toggleable Branching Timeline & Inspector -->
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
      <div class="space-y-4">
        <div>
          <label for="wb-correction-type" class="block text-xs font-medium text-zinc-700">
            问题类型
          </label>
          <select
            id="wb-correction-type"
            v-model="correctionReportType"
            class="mt-1.5 w-full rounded-xl border border-zinc-200 bg-white px-3 py-2 text-sm text-zinc-900"
          >
            <option v-for="code in CORRECTION_REPORT_TYPES" :key="code" :value="code">
              {{ CORRECTION_REPORT_LABELS[code] }}
            </option>
          </select>
        </div>
        <div>
          <label for="wb-correction-desc" class="block text-xs font-medium text-zinc-700">
            纠错说明（必填）
          </label>
          <textarea
            id="wb-correction-desc"
            v-model="correctionDescription"
            rows="4"
            maxlength="1000"
            placeholder="请说明错误字段与最新官方来源..."
            class="mt-1.5 w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2.5 text-sm text-zinc-900"
          />
        </div>
        <p v-if="correctionError" role="alert" class="text-xs text-rose-600">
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
