<script lang="ts">
export type HudTimelineBranchKind = "turn" | "tool" | "rag" | "guard";

export interface HudTimelineNode {
  readonly id: string;
  readonly lane: 0 | 1 | 2;
  readonly kind: HudTimelineBranchKind;
  readonly title: string;
  readonly subtitle: string;
  readonly durationBadge: string;
  readonly status: "ok" | "warning" | "running" | "critical";
  readonly timestamp: string | null;
}

export interface HudPipelineStageItem {
  readonly id: string;
  readonly label: string;
  readonly moduleLabel?: string;
  readonly statusLabel?: string;
  readonly fromMs: number;
  readonly toMs: number;
  readonly durationMs: number;
  readonly color: string;
}

export interface HudTurnTraceRow {
  readonly id: string;
  readonly stageId: string;
  readonly stageLabel: string;
  readonly moduleLabel: string;
  readonly statusLabel: string;
  readonly statusTone: "ok" | "warning" | "running" | "info";
  readonly durationMs: number;
  readonly color: string;
}

export interface HudTurnPipelineBreakdown {
  readonly turnLabel: string;
  readonly shortTurnLabel?: string;
  readonly timestampLabel?: string;
  readonly telemetryLine1?: string;
  readonly telemetryLine2?: string;
  readonly toolCallCount?: number;
  readonly endToEndMs: number;
  readonly live: boolean;
  readonly stages: readonly HudPipelineStageItem[];
  readonly traceRows?: readonly HudTurnTraceRow[];
}

export type HudInspectorTab = "timeline" | "citations" | "pulse" | "governance";
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Activity,
  AlertTriangle,
  BookOpenCheck,
  ExternalLink,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-vue-next";

import type { CitationItem, PendingNotice } from "../../types/domain";
import type { HudPulseItem, HudVitalLevel } from "./HudLeftRailAndTree.vue";

const props = withDefaults(
  defineProps<{
    nodes: readonly HudTimelineNode[];
    citations: readonly CitationItem[];
    pendingNotices: readonly PendingNotice[];
    pulseItems: readonly HudPulseItem[];
    pendingAlertCount: number;
    isKbAdmin: boolean;
    authenticated: boolean;
    activeTab?: HudInspectorTab;
    turnPipeline?: HudTurnPipelineBreakdown | null;
  }>(),
  {
    activeTab: "timeline",
    turnPipeline: null,
  },
);

const emit = defineEmits<{
  "ask-pulse": [prompt: string, contextLabel: string];
  "open-route": [path: string];
  close: [];
}>();

const INSPECTOR_TABS: readonly { readonly id: HudInspectorTab; readonly label: string }[] = [
  { id: "timeline", label: "时间线" },
  { id: "citations", label: "引用" },
  { id: "pulse", label: "脉搏" },
  { id: "governance", label: "治理" },
] as const;

const TURN_LEGEND_CHIPS = [
  { id: "sanitize", label: "输入与鉴权", color: "#b699eb" },
  { id: "cli", label: "CLI SWR", color: "#3ddc84" },
  { id: "rrf", label: "RRF 索引", color: "#0a84ff" },
  { id: "guard", label: "引用核验", color: "#ffd23f" },
] as const;

const currentTab = ref<HudInspectorTab>(props.activeTab);
const focusedStageId = ref<string | null>(null);
const hoveredStageId = ref<string | null>(null);

watch(
  () => props.activeTab,
  (next) => {
    currentTab.value = next;
  },
);

watch(
  () => props.turnPipeline?.turnLabel,
  () => {
    focusedStageId.value = null;
    hoveredStageId.value = null;
  },
);

function toggleStageFocus(stageId: string): void {
  focusedStageId.value = focusedStageId.value === stageId ? null : stageId;
}

function isStageDimmed(stageId: string): boolean {
  return focusedStageId.value !== null && focusedStageId.value !== stageId;
}

const ROW_HEIGHT = 76;
const SPINE_X = 16;
const LANE_X: Readonly<Record<0 | 1 | 2, number>> = {
  0: 16,
  1: 42,
  2: 64,
};

function laneColor(kind: HudTimelineBranchKind, status: HudTimelineNode["status"]): string {
  if (status === "critical") return "var(--hud-crit, #ff453a)";
  if (status === "warning") return "var(--hud-warn, #ffd23f)";
  switch (kind) {
    case "turn":
      return "var(--hud-peach, #e9a16d)";
    case "tool":
      return "var(--hud-ok, #3ddc84)";
    case "rag":
      return "var(--hud-turn, #82aaff)";
    case "guard":
      return "var(--hud-ok, #3ddc84)";
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

function statusTextColor(status: HudTimelineNode["status"]): string {
  switch (status) {
    case "ok":
      return "text-[#3ddc84]";
    case "running":
      return "text-[#82aaff]";
    case "warning":
      return "text-[#ffd23f]";
    case "critical":
      return "text-[#ff453a]";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function traceToneClasses(tone: HudTurnTraceRow["statusTone"]): string {
  switch (tone) {
    case "ok":
      return "text-[#3ddc84]";
    case "warning":
      return "text-[#ffd23f]";
    case "running":
      return "text-[#82aaff]";
    case "info":
      return "text-[var(--hud-dim,#98989d)]";
    default: {
      const _exhaustive: never = tone;
      return _exhaustive;
    }
  }
}

function formatNodeStatusLine(node: HudTimelineNode): string {
  switch (node.status) {
    case "ok":
      return `已核验 · ${node.durationBadge}`;
    case "warning":
      return `待核实 · ${node.durationBadge}`;
    case "running":
      return "进行中";
    case "critical":
      return `需关注 · ${node.durationBadge}`;
    default: {
      const _exhaustive: never = node.status;
      return _exhaustive;
    }
  }
}

interface SvgBranchArc {
  readonly id: string;
  readonly d: string;
  readonly stroke: string;
  readonly dashed: boolean;
}

interface SvgNodeBadge {
  readonly id: string;
  readonly cx: number;
  readonly cy: number;
  readonly stroke: string;
  readonly running: boolean;
  readonly capsuleText: string;
}

const svgHeight = computed(() => Math.max(ROW_HEIGHT, props.nodes.length * ROW_HEIGHT));

const spineEndY = computed(() =>
  props.nodes.length > 0 ? (props.nodes.length - 1) * ROW_HEIGHT + ROW_HEIGHT / 2 : ROW_HEIGHT / 2,
);

const svgGeometry = computed<{
  readonly arcs: readonly SvgBranchArc[];
  readonly badges: readonly SvgNodeBadge[];
}>(() => {
  const arcs: SvgBranchArc[] = [];
  const badges: SvgNodeBadge[] = [];

  for (let i = 0; i < props.nodes.length; i += 1) {
    const node = props.nodes[i];
    if (node === undefined) continue;
    const cy = i * ROW_HEIGHT + ROW_HEIGHT / 2 - 6;
    const cx = LANE_X[node.lane];
    const color = laneColor(node.kind, node.status);

    badges.push({
      id: node.id,
      cx,
      cy,
      stroke: color,
      running: node.status === "running",
      capsuleText: node.durationBadge,
    });

    if (node.lane > 0) {
      const fromY = Math.max(18, cy - ROW_HEIGHT * 0.58);
      const midY = (fromY + cy) / 2;
      arcs.push({
        id: `in-${node.id}`,
        d: `M ${SPINE_X} ${fromY} C ${SPINE_X} ${midY}, ${cx} ${midY}, ${cx} ${cy - 9}`,
        stroke: color,
        dashed: node.kind === "guard",
      });

      const nextNode = props.nodes[i + 1];
      if (nextNode !== undefined && nextNode.lane === node.lane) {
        const nextCy = (i + 1) * ROW_HEIGHT + ROW_HEIGHT / 2 - 6;
        arcs.push({
          id: `cont-${node.id}`,
          d: `M ${cx} ${cy + 9} L ${cx} ${nextCy - 9}`,
          stroke: color,
          dashed: false,
        });
      } else {
        const toY = Math.min(svgHeight.value - 12, cy + ROW_HEIGHT * 0.56);
        const mergeMid = (cy + toY) / 2;
        arcs.push({
          id: `out-${node.id}`,
          d: `M ${cx} ${cy + 9} C ${cx} ${mergeMid}, ${SPINE_X} ${mergeMid}, ${SPINE_X} ${toY}`,
          stroke: color,
          dashed: node.kind === "guard",
        });
      }
    }
  }

  return { arcs, badges };
});

const branchNodeCount = computed(
  () => props.nodes.filter((n) => n.kind === "tool" || n.kind === "rag").length,
);

const attentionNodeCount = computed(
  () => props.nodes.filter((n) => n.status === "warning" || n.status === "critical").length,
);

function formatDurationMs(ms: number): string {
  if (ms <= 0) return "0 ms";
  if (ms < 1) return `${ms.toFixed(1)} ms`;
  if (Number.isInteger(ms)) return `${ms} ms`;
  return `${ms.toFixed(1)} ms`;
}

const activePipeline = computed<HudTurnPipelineBreakdown | null>(() => props.turnPipeline ?? null);

const swimlaneSpanMs = computed<number>(() => {
  const pipeline = activePipeline.value;
  if (pipeline === null) return 1;
  return Math.max(0.5, pipeline.endToEndMs);
});

const resolvedShortTurnLabel = computed<string>(() => {
  const pipeline = activePipeline.value;
  if (pipeline === null) return "T1";
  if (pipeline.shortTurnLabel !== undefined && pipeline.shortTurnLabel.length > 0) {
    return pipeline.shortTurnLabel;
  }
  const numMatch = /(\d+)/.exec(pipeline.turnLabel);
  return numMatch?.[1] !== undefined ? `T${numMatch[1]}` : pipeline.turnLabel;
});

const resolvedTimestampLabel = computed<string>(() => {
  const pipeline = activePipeline.value;
  if (
    pipeline !== null &&
    pipeline.timestampLabel !== undefined &&
    pipeline.timestampLabel.trim().length > 0
  ) {
    return pipeline.timestampLabel.trim();
  }
  const latestNodeWithTs = [...props.nodes].reverse().find((n) => n.timestamp !== null);
  return latestNodeWithTs?.timestamp ?? "实时";
});

const resolvedTelemetryLine1 = computed<string>(() => {
  const pipeline = activePipeline.value;
  if (pipeline?.telemetryLine1 !== undefined && pipeline.telemetryLine1.length > 0) {
    return pipeline.telemetryLine1;
  }
  const guardText =
    props.pendingNotices.length > 0
      ? `BR-09 隔离 ${props.pendingNotices.length} 项`
      : "BR-09 零泄漏";
  return `${props.citations.length} 条校方引用 · 常驻内存 RRF · ${guardText}`;
});

const resolvedTelemetryLine2 = computed<string>(() => {
  const pipeline = activePipeline.value;
  if (pipeline?.telemetryLine2 !== undefined && pipeline.telemetryLine2.length > 0) {
    return pipeline.telemetryLine2;
  }
  const stageCount = pipeline?.stages.length ?? 5;
  const cliCount = pipeline?.toolCallCount ?? 0;
  return `${stageCount} 阶段流水线 · ${cliCount} 次 CLI 调用 · 本地零隐私落库`;
});

function defaultModuleForStage(stageId: string): string {
  switch (stageId) {
    case "sanitize":
      return "PII Guard";
    case "cli-cache":
      return "tongji-cli";
    case "rrf-search":
      return "RAM RRF";
    case "br09-guard":
      return "BR-09 Guard";
    case "stream-synth":
      return "SSE Stream";
    default:
      return "HUD Engine";
  }
}

function defaultStatusForStage(stageId: string, live: boolean): {
  readonly label: string;
  readonly tone: HudTurnTraceRow["statusTone"];
} {
  if (live && stageId === "stream-synth") {
    return { label: "流式输出", tone: "running" };
  }
  switch (stageId) {
    case "sanitize":
      return { label: "通过", tone: "ok" };
    case "cli-cache":
      return { label: "SWR 就绪", tone: "ok" };
    case "rrf-search":
      return props.citations.length > 0
        ? { label: `${props.citations.length} 条命中`, tone: "ok" }
        : { label: "0 命中", tone: "info" };
    case "br09-guard":
      return props.pendingNotices.length > 0
        ? { label: `隔离 ${props.pendingNotices.length} 项`, tone: "warning" }
        : { label: "零泄漏", tone: "ok" };
    case "stream-synth":
      return { label: "已完成", tone: "ok" };
    default:
      return { label: "就绪", tone: "ok" };
  }
}

const resolvedTraceRows = computed<readonly HudTurnTraceRow[]>(() => {
  const pipeline = activePipeline.value;
  if (pipeline === null) return [];
  if (pipeline.traceRows !== undefined && pipeline.traceRows.length > 0) {
    return pipeline.traceRows;
  }
  return pipeline.stages.map((stage) => {
    const status = defaultStatusForStage(stage.id, pipeline.live);
    return {
      id: `trace-${stage.id}`,
      stageId: stage.id,
      stageLabel: stage.label,
      moduleLabel: stage.moduleLabel ?? defaultModuleForStage(stage.id),
      statusLabel: stage.statusLabel ?? status.label,
      statusTone: status.tone,
      durationMs: stage.durationMs,
      color: stage.color,
    };
  });
});

const activeInspectedStage = computed<HudPipelineStageItem | null>(() => {
  const pipeline = activePipeline.value;
  if (pipeline === null) return null;
  const targetId = hoveredStageId.value ?? focusedStageId.value;
  if (targetId === null) return null;
  return pipeline.stages.find((s) => s.id === targetId) ?? null;
});

function formatStageSharePercent(stage: HudPipelineStageItem): number {
  return Math.max(1, Math.min(100, Math.round((stage.durationMs / swimlaneSpanMs.value) * 100)));
}

function stageLeftPercent(stage: HudPipelineStageItem): number {
  const span = swimlaneSpanMs.value;
  return Math.max(0, Math.min(96, (stage.fromMs / span) * 100));
}

function stageWidthPercent(stage: HudPipelineStageItem): number {
  const span = swimlaneSpanMs.value;
  const raw = (stage.durationMs / span) * 100;
  const left = stageLeftPercent(stage);
  return Math.max(3, Math.min(100 - left, raw));
}

function pulseBadgeClasses(level: HudVitalLevel): string {
  switch (level) {
    case "ok":
      return "bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]";
    case "warning":
      return "bg-[var(--hud-warn,#ffd23f)]/15 text-[var(--hud-warn,#ffd23f)]";
    case "critical":
      return "bg-[var(--hud-crit,#ff453a)]/15 text-[var(--hud-crit,#ff453a)]";
    case "idle":
      return "bg-white/10 text-[var(--hud-dim,#98989d)]";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}

function tabBadgeCount(tabId: HudInspectorTab): number | null {
  switch (tabId) {
    case "timeline":
      return null;
    case "citations":
      return props.citations.length + props.pendingNotices.length > 0
        ? props.citations.length + props.pendingNotices.length
        : null;
    case "pulse":
      return props.pulseItems.length > 0 ? props.pulseItems.length : null;
    case "governance":
      return props.pendingAlertCount > 0 ? props.pendingAlertCount : null;
    default: {
      const _exhaustive: never = tabId;
      return _exhaustive;
    }
  }
}
</script>

<template>
  <aside
    data-testid="hud-branch-timeline"
    aria-label="右侧多轨道时间线与核验检查器"
    class="flex h-full w-[316px] shrink-0 flex-col border-l border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-sidebar,#1f1f1f)] text-[var(--hud-ink,#f5f5f7)]"
  >
    <!-- Inspector Tab Strip -->
    <div
      class="flex h-[46px] shrink-0 items-center justify-between gap-1 border-b border-[var(--hud-hairline,var(--hud-border))] px-3"
    >
      <div class="flex h-full items-center gap-3" role="tablist" aria-label="右侧检查器视图">
        <button
          v-for="tab in INSPECTOR_TABS"
          :key="tab.id"
          type="button"
          role="tab"
          :aria-selected="currentTab === tab.id"
          :data-testid="`inspector-tab-${tab.id}`"
          :class="[
            'relative inline-flex h-full items-center gap-1 text-[12px] font-medium transition-colors cursor-pointer',
            currentTab === tab.id
              ? 'text-[var(--hud-ink,#f5f5f7)]'
              : 'text-[var(--hud-dim,#98989d)] hover:text-[var(--hud-ink,#f5f5f7)]',
          ]"
          @click="currentTab = tab.id"
        >
          <span>{{ tab.label }}</span>
          <span
            v-if="tabBadgeCount(tab.id) !== null"
            class="hud-tabular text-[10.5px] text-[var(--hud-muted,#6e6e73)]"
          >
            {{ tabBadgeCount(tab.id) }}
          </span>
          <span
            v-if="currentTab === tab.id"
            class="absolute inset-x-0 bottom-0 h-[1.5px] bg-[var(--hud-ink,#f5f5f7)]"
            aria-hidden="true"
          />
        </button>
      </div>

      <button
        type="button"
        aria-label="收起右侧检查器"
        class="flex h-6 w-6 items-center justify-center rounded-[5px] text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.08] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
        @click="emit('close')"
      >
        <X class="h-3.5 w-3.5" />
      </button>
    </div>

    <!-- Tab Body -->
    <div class="hud-bare-scroll flex-1 overflow-y-auto px-3 py-2.5">
      <!-- TAB 1: mac-session-turn.webp Turn Inspector + Call Trace Table + Branch Track -->
      <div v-if="currentTab === 'timeline'" data-testid="timeline-svg-graph" class="space-y-3">
        <!-- Active Turn Telemetry Header + Interactive Gantt Swimlane (mac-session-turn.webp) -->
        <section
          v-if="activePipeline !== null"
          data-testid="turn-pipeline-swimlane"
          aria-label="本轮耗时分解泳道图"
          class="rounded-[10px] border border-[var(--hud-hairline,var(--hud-border))] bg-[var(--hud-input,#1c1c1e)] px-2.5 py-2.5 space-y-2"
        >
          <!-- T# · HH:MM on Left + Bold Duration on Right -->
          <div class="flex items-baseline justify-between gap-2">
            <div
              data-testid="swimlane-turn-heading"
              class="hud-tabular flex min-w-0 items-baseline gap-1.5"
            >
              <span class="text-[13px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
                {{ resolvedShortTurnLabel }} · {{ resolvedTimestampLabel }}
              </span>
            </div>

            <span data-testid="swimlane-total-ms" class="hud-tabular shrink-0 text-right">
              <template v-if="activePipeline.live">
                <span class="text-[11.5px] font-semibold text-[#82aaff]">流式执行中</span>
              </template>
              <template v-else>
                <span class="sr-only">端到端 </span>
                <strong
                  :class="[
                    'text-[13px] font-bold',
                    activePipeline.endToEndMs <= 15
                      ? 'text-[#3ddc84]'
                      : 'text-[var(--hud-ink,#f5f5f7)]',
                  ]"
                >
                  {{ formatDurationMs(activePipeline.endToEndMs) }}
                </strong>
                <span class="ml-1 text-[10px] text-[var(--hud-muted,#6e6e73)]">端到端</span>
              </template>
            </span>
          </div>

          <!-- Concise 2-Line Telemetry Summary -->
          <div
            data-testid="swimlane-telemetry-summary"
            class="hud-tabular space-y-0.5 text-[10.5px] leading-[1.4] text-[var(--hud-dim,#98989d)]"
          >
            <p class="truncate">{{ resolvedTelemetryLine1 }}</p>
            <p class="truncate text-[var(--hud-muted,#6e6e73)]">{{ resolvedTelemetryLine2 }}</p>
          </div>

          <!-- 4 Colored Square Legend Chips (mac-session-turn.webp parity) -->
          <div
            data-testid="turn-legend-chips"
            class="flex flex-wrap items-center gap-x-2.5 gap-y-1 border-y border-[var(--hud-hairline,rgba(255,255,255,0.07))] py-1.5 text-[10px] text-[var(--hud-dim,#98989d)]"
          >
            <span
              v-for="chip in TURN_LEGEND_CHIPS"
              :key="chip.id"
              data-testid="turn-legend-chip"
              class="inline-flex items-center gap-1"
            >
              <span
                class="inline-block h-[7px] w-[7px] shrink-0 rounded-[1.5px]"
                :style="{ backgroundColor: chip.color }"
                aria-hidden="true"
              />
              <span>{{ chip.label }}</span>
            </span>
          </div>

          <!-- Interactive Horizontal Gantt Bars (Click to Focus/Dim + Hover Tooltip) -->
          <div class="space-y-1">
            <div
              v-for="stage in activePipeline.stages"
              :key="stage.id"
              role="button"
              tabindex="0"
              data-testid="swimlane-stage-row"
              :data-stage-id="stage.id"
              :data-focused="focusedStageId === stage.id ? 'true' : 'false'"
              :data-dimmed="isStageDimmed(stage.id) ? 'true' : 'false'"
              :aria-pressed="focusedStageId === stage.id"
              :class="[
                'grid h-[22px] grid-cols-[88px_1fr_46px] items-center gap-1.5 rounded-[4px] px-1 transition-all duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[var(--hud-blue,#0a84ff)]',
                focusedStageId === stage.id
                  ? 'bg-white/[0.06] ring-1 ring-white/[0.1]'
                  : 'hover:bg-white/[0.035]',
                isStageDimmed(stage.id) ? 'opacity-30' : 'opacity-100',
              ]"
              @click="toggleStageFocus(stage.id)"
              @keydown.enter.prevent="toggleStageFocus(stage.id)"
              @keydown.space.prevent="toggleStageFocus(stage.id)"
              @mouseenter="hoveredStageId = stage.id"
              @mouseleave="hoveredStageId = null"
            >
              <div class="flex min-w-0 items-center gap-1.5">
                <span
                  class="h-3 w-[2px] shrink-0 rounded-full"
                  :style="{ backgroundColor: stage.color }"
                  aria-hidden="true"
                />
                <span
                  :class="[
                    'truncate text-[10.5px]',
                    focusedStageId === stage.id
                      ? 'font-medium text-[var(--hud-ink,#f5f5f7)]'
                      : 'text-[var(--hud-dim,#98989d)]',
                  ]"
                >
                  {{ stage.label }}
                </span>
              </div>

              <!-- Plot area with vertical grid hairlines -->
              <div class="relative h-[12px] overflow-hidden rounded-[2px] bg-white/[0.035]">
                <span
                  class="pointer-events-none absolute inset-y-0 left-1/4 w-px bg-white/[0.04]"
                  aria-hidden="true"
                />
                <span
                  class="pointer-events-none absolute inset-y-0 left-1/2 w-px bg-white/[0.06]"
                  aria-hidden="true"
                />
                <span
                  class="pointer-events-none absolute inset-y-0 left-3/4 w-px bg-white/[0.04]"
                  aria-hidden="true"
                />
                <div
                  data-testid="swimlane-stage-bar"
                  class="absolute top-[2px] h-[8px] rounded-[2px] transition-all duration-200"
                  :style="{
                    left: `${stageLeftPercent(stage)}%`,
                    width: `${stageWidthPercent(stage)}%`,
                    backgroundColor: stage.color,
                  }"
                />
              </div>

              <span class="hud-tabular text-right font-mono text-[10px] text-[var(--hud-ink,#f5f5f7)]">
                {{ formatDurationMs(stage.durationMs) }}
              </span>
            </div>
          </div>

          <!-- Hover / Focus Stage Tooltip & Reset Control (SubagentTimeline.tsx parity) -->
          <div
            v-if="activeInspectedStage !== null"
            data-testid="swimlane-stage-tooltip"
            class="hud-tabular flex items-center justify-between gap-2 rounded-[6px] border border-[var(--hud-hairline,rgba(255,255,255,0.09))] bg-black/25 px-2 py-1 text-[10px]"
          >
            <div class="flex min-w-0 items-center gap-1.5">
              <span
                class="h-2 w-2 shrink-0 rounded-[2px]"
                :style="{ backgroundColor: activeInspectedStage.color }"
                aria-hidden="true"
              />
              <span class="truncate font-medium text-[var(--hud-ink,#f5f5f7)]">
                {{ activeInspectedStage.label }}
              </span>
              <span class="shrink-0 text-[var(--hud-dim,#98989d)]">
                {{ formatDurationMs(activeInspectedStage.fromMs) }} →
                {{ formatDurationMs(activeInspectedStage.toMs) }}
                ({{ formatStageSharePercent(activeInspectedStage) }}%)
              </span>
            </div>

            <button
              v-if="focusedStageId !== null"
              type="button"
              data-testid="swimlane-reset-focus"
              class="shrink-0 text-[10px] font-medium text-[var(--hud-turn,#82aaff)] hover:underline cursor-pointer"
              @click="focusedStageId = null"
            >
              全部
            </button>
          </div>

          <!-- Time Axis Readout -->
          <div class="hud-tabular flex items-center justify-between pl-[92px] pr-[50px] text-[9.5px] text-[var(--hud-muted,#6e6e73)]">
            <span>0 ms</span>
            <span>{{ formatDurationMs(Number((activePipeline.endToEndMs / 2).toFixed(1))) }}</span>
            <span>{{ formatDurationMs(activePipeline.endToEndMs) }}</span>
          </div>
        </section>

        <!-- Dense Call & Evidence Trace Table (mac-session-turn.webp bottom-right table parity) -->
        <section
          v-if="activePipeline !== null && resolvedTraceRows.length > 0"
          aria-label="本轮调用与核验明细表"
          class="overflow-hidden rounded-[9px] border border-[var(--hud-hairline,var(--hud-border))] bg-[var(--hud-input,#1c1c1e)]"
        >
          <table
            data-testid="turn-call-trace-table"
            class="hud-tabular w-full border-collapse text-left text-[10.5px]"
          >
            <thead>
              <tr class="border-b border-[var(--hud-hairline,rgba(255,255,255,0.08))] text-[10px] font-medium text-[var(--hud-muted,#6e6e73)]">
                <th scope="col" class="py-1.5 pl-2.5 pr-1 font-medium">阶段</th>
                <th scope="col" class="py-1.5 px-1 font-medium">模块</th>
                <th scope="col" class="py-1.5 px-1 font-medium">状态</th>
                <th scope="col" class="py-1.5 pl-1 pr-2.5 text-right font-medium">耗时</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[var(--hud-hairline,rgba(255,255,255,0.05))]">
              <tr
                v-for="row in resolvedTraceRows"
                :key="row.id"
                data-testid="turn-call-trace-row"
                :data-stage-id="row.stageId"
                :data-dimmed="isStageDimmed(row.stageId) ? 'true' : 'false'"
                :class="[
                  'transition-opacity duration-150 cursor-pointer hover:bg-white/[0.03]',
                  focusedStageId === row.stageId ? 'bg-white/[0.055]' : '',
                  isStageDimmed(row.stageId) ? 'opacity-35' : 'opacity-100',
                ]"
                @click="toggleStageFocus(row.stageId)"
              >
                <td class="max-w-[82px] truncate py-1.5 pl-2.5 pr-1 font-medium text-[var(--hud-ink,#f5f5f7)]">
                  <span class="inline-flex items-center gap-1.5">
                    <span
                      class="inline-block h-[6px] w-[6px] shrink-0 rounded-[1.5px]"
                      :style="{ backgroundColor: row.color }"
                      aria-hidden="true"
                    />
                    <span class="truncate">{{ row.stageLabel }}</span>
                  </span>
                </td>
                <td class="max-w-[76px] truncate py-1.5 px-1 font-mono text-[10px] text-[var(--hud-dim,#98989d)]">
                  {{ row.moduleLabel }}
                </td>
                <td :class="['max-w-[66px] truncate py-1.5 px-1 font-medium', traceToneClasses(row.statusTone)]">
                  {{ row.statusLabel }}
                </td>
                <td class="whitespace-nowrap py-1.5 pl-1 pr-2.5 text-right font-mono text-[10px] text-[var(--hud-ink,#f5f5f7)]">
                  {{ formatDurationMs(row.durationMs) }}
                </td>
              </tr>
            </tbody>
          </table>
        </section>

        <!-- Counter summary matching "全部 11  互发 7  出错 0" -->
        <div class="hud-tabular flex items-center gap-3.5 px-0.5 pt-0.5 text-[11.5px]">
          <span class="font-semibold text-[var(--hud-ink,#f5f5f7)]">
            全部 {{ nodes.length }}
          </span>
          <span class="text-[var(--hud-dim,#98989d)]">工具 {{ branchNodeCount }}</span>
          <span class="text-[var(--hud-dim,#98989d)]">待核 {{ attentionNodeCount }}</span>
        </div>

        <!-- Multi-Lane Vertical SVG Bezier Track + Borderless Node Rows -->
        <div class="relative flex">
          <div class="relative w-[82px] shrink-0" :style="{ height: `${svgHeight}px` }">
            <svg
              :width="82"
              :height="svgHeight"
              :viewBox="`0 0 82 ${svgHeight}`"
              class="overflow-visible"
              aria-label="多轨道分支时间线图"
            >
              <!-- Main vertical turn spine -->
              <line
                :x1="SPINE_X"
                :y1="14"
                :x2="SPINE_X"
                :y2="spineEndY"
                stroke="rgba(233, 161, 109, 0.42)"
                stroke-width="1.6"
                stroke-linecap="round"
              />

              <!-- Bezier branch arcs -->
              <path
                v-for="arc in svgGeometry.arcs"
                :key="arc.id"
                :d="arc.d"
                fill="none"
                :stroke="arc.stroke"
                stroke-width="1.6"
                stroke-linecap="round"
                :stroke-dasharray="arc.dashed ? '3 3' : undefined"
                stroke-opacity="0.78"
              />

              <!-- 18px Circular Colored Node Badges -->
              <g v-for="badge in svgGeometry.badges" :key="badge.id">
                <circle
                  v-if="badge.running"
                  :cx="badge.cx"
                  :cy="badge.cy"
                  r="12"
                  :fill="badge.stroke"
                  fill-opacity="0.18"
                />
                <circle
                  :cx="badge.cx"
                  :cy="badge.cy"
                  r="9"
                  fill="var(--hud-rail, #191919)"
                  :stroke="badge.stroke"
                  stroke-width="1.5"
                />
                <circle
                  :cx="badge.cx"
                  :cy="badge.cy"
                  r="3.2"
                  :fill="badge.stroke"
                />
              </g>
            </svg>

            <!-- Compact Duration Capsules on the Track -->
            <span
              v-for="badge in svgGeometry.badges"
              :key="`cap-${badge.id}`"
              data-testid="timeline-duration-capsule"
              class="hud-tabular pointer-events-none absolute -translate-x-1/2 whitespace-nowrap rounded-full border border-[var(--hud-border,rgba(255,255,255,0.14))] bg-[var(--hud-sidebar,#1f1f1f)] px-1.5 py-[1px] font-mono text-[9.5px] leading-tight text-[var(--hud-dim,#98989d)]"
              :style="{
                left: `${Math.min(60, Math.max(22, badge.cx))}px`,
                top: `${badge.cy + 12}px`,
              }"
            >
              {{ badge.capsuleText }}
            </span>
          </div>

          <!-- Borderless Right Rows (Zero Card Boxes!) -->
          <div class="min-w-0 flex-1">
            <div
              v-for="node in nodes"
              :key="node.id"
              data-testid="timeline-node-row"
              class="flex flex-col justify-center pr-1"
              :style="{ height: `${ROW_HEIGHT}px` }"
            >
              <div class="flex items-baseline justify-between gap-2">
                <p class="truncate text-[12.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
                  {{ node.title }}
                </p>
                <span
                  v-if="node.timestamp !== null"
                  class="hud-tabular shrink-0 text-[11px] text-[var(--hud-muted,#6e6e73)]"
                >
                  {{ node.timestamp }}
                </span>
              </div>
              <p class="mt-0.5 truncate text-[12px] leading-[1.4] text-[var(--hud-dim,#98989d)]">
                {{ node.subtitle }}
              </p>
              <p :class="['hud-tabular mt-0.5 truncate text-[11.5px] font-medium', statusTextColor(node.status)]">
                {{ formatNodeStatusLine(node) }}
              </p>
            </div>
          </div>
        </div>
      </div>

      <!-- TAB 2: Verified Citations & BR-09 Notices -->
      <div v-else-if="currentTab === 'citations'" data-testid="inspector-citations-panel" class="space-y-2.5">
        <div
          v-if="pendingNotices.length > 0"
          class="space-y-1.5 rounded-[10px] border border-[var(--hud-warn,#ffd23f)]/30 bg-[var(--hud-warn,#ffd23f)]/10 p-3"
        >
          <p class="flex items-center gap-1.5 text-[12px] font-semibold text-[var(--hud-warn,#ffd23f)]">
            <AlertTriangle class="h-3.5 w-3.5" />
            BR-09 变更待核实提示
          </p>
          <div
            v-for="(notice, idx) in pendingNotices"
            :key="`${notice.field}-${idx}`"
            class="space-y-1 text-[11.5px] text-[var(--hud-ink,#f5f5f7)]"
          >
            <p>{{ notice.notice }}</p>
            <a
              :href="notice.sourceUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[var(--hud-warn,#ffd23f)] underline"
            >
              核对官方原公告
              <ExternalLink class="h-3 w-3" />
            </a>
          </div>
        </div>

        <div v-if="citations.length > 0" class="space-y-2">
          <div
            v-for="(cit, idx) in citations"
            :key="`${cit.chunkId}-${idx}`"
            data-testid="inspector-citation-card"
            class="rounded-[10px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-input,#1c1c1e)] p-3 space-y-1.5"
          >
            <div class="flex items-start justify-between gap-1.5">
              <p class="text-[12.5px] font-semibold leading-snug text-[var(--hud-ink,#f5f5f7)]">
                {{ cit.sourceTitle }}
              </p>
              <span class="shrink-0 rounded-[4px] bg-[var(--hud-ok,#3ddc84)]/15 px-1.5 py-0.5 text-[10px] font-medium text-[var(--hud-ok,#3ddc84)]">
                {{ cit.sourceStatus === "published" ? "已核实" : cit.sourceStatus }}
              </span>
            </div>
            <p class="text-[11.5px] leading-relaxed text-[var(--hud-dim,#98989d)]">
              “{{ cit.excerpt }}”
            </p>
            <div class="flex items-center justify-between gap-2 text-[10.5px] text-[var(--hud-muted,#6e6e73)]">
              <span class="truncate">
                {{ cit.publisherUnit ? `${cit.publisherUnit} · ` : "" }}{{ cit.sourceLocator }}
              </span>
              <a
                :href="cit.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex shrink-0 items-center gap-1 text-[var(--hud-turn,#82aaff)] hover:underline"
              >
                原文
                <ExternalLink class="h-3 w-3" />
              </a>
            </div>
          </div>
        </div>

        <div
          v-else-if="pendingNotices.length === 0"
          class="rounded-[10px] border border-dashed border-[var(--hud-border,rgba(255,255,255,0.12))] px-3 py-8 text-center text-[12px] text-[var(--hud-muted,#6e6e73)]"
        >
          <BookOpenCheck class="mx-auto mb-2 h-5 w-5 opacity-60" />
          发起问答后，此处展示逐条绑定的原文引用片段与定位。
        </div>
      </div>

      <!-- TAB 3: Live Campus Pulse -->
      <div v-else-if="currentTab === 'pulse'" data-testid="inspector-pulse-panel" class="space-y-2">
        <div class="flex items-center gap-1.5 px-0.5 text-[11px] text-[var(--hud-dim,#98989d)]">
          <Activity class="h-3.5 w-3.5 text-[var(--hud-ok,#3ddc84)]" />
          <span>校园实时脉搏 · 点击直问助手</span>
        </div>

        <div
          v-for="item in pulseItems"
          :key="item.id"
          data-testid="inspector-pulse-card"
          class="rounded-[10px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3 space-y-1.5"
        >
          <div class="flex items-start justify-between gap-2">
            <p class="text-[12.5px] font-semibold leading-snug text-[var(--hud-ink,#f5f5f7)]">
              {{ item.title }}
            </p>
            <span
              :class="[
                'shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium',
                pulseBadgeClasses(item.level),
              ]"
            >
              {{ item.statusBadge }}
            </span>
          </div>
          <p class="text-[11.5px] leading-relaxed text-[var(--hud-dim,#98989d)]">
            {{ item.subtitle }}
          </p>
          <div class="flex items-center justify-between gap-2 pt-0.5">
            <a
              v-if="item.officialUrl.length > 0"
              :href="item.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[10.5px] text-[var(--hud-muted,#6e6e73)] hover:text-[var(--hud-ink,#f5f5f7)]"
            >
              来源
              <ExternalLink class="h-3 w-3" />
            </a>
            <button
              type="button"
              data-testid="pulse-ask-btn"
              class="inline-flex items-center gap-1 rounded-[6px] bg-[var(--hud-blue,#0a84ff)]/18 px-2.5 py-1 text-[11px] font-medium text-[var(--hud-turn,#82aaff)] hover:bg-[var(--hud-blue,#0a84ff)]/28 cursor-pointer"
              @click="emit('ask-pulse', item.askPrompt, item.title)"
            >
              <Sparkles class="h-3 w-3" />
              问助手
            </button>
          </div>
        </div>

        <p
          v-if="pulseItems.length === 0"
          class="rounded-[10px] border border-dashed border-[var(--hud-border,rgba(255,255,255,0.12))] px-3 py-6 text-center text-[12px] text-[var(--hud-muted,#6e6e73)]"
        >
          暂无可展示的校园脉搏项。
        </p>
      </div>

      <!-- TAB 4: Governance & 50-Question Benchmark -->
      <div v-else data-testid="inspector-governance-panel" class="space-y-2.5">
        <div class="rounded-[10px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3 space-y-2">
          <div class="flex items-center justify-between">
            <span class="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">
              <ShieldCheck class="h-4 w-4 text-[var(--hud-ok,#3ddc84)]" />
              知识库审核与 BR-09 守卫
            </span>
            <span class="rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-[var(--hud-dim,#98989d)]">
              {{ isKbAdmin ? "kb_admin" : authenticated ? "校内师生" : "访客" }}
            </span>
          </div>
          <p class="text-[11.5px] leading-relaxed text-[var(--hud-dim,#98989d)]">
            当前待核实变更条目：
            <span class="hud-tabular font-semibold text-[var(--hud-warn,#ffd23f)]">
              {{ pendingAlertCount }}
            </span>
            项。所有待审变更字段在入库复核通过前自动触发 BR-09 隐藏保护。
          </p>
          <button
            type="button"
            data-testid="governance-open-admin-btn"
            class="w-full rounded-[7px] bg-white/[0.08] px-3 py-1.5 text-[12px] font-medium text-[var(--hud-ink,#f5f5f7)] transition-colors hover:bg-white/[0.13] cursor-pointer"
            @click="emit('open-route', '/admin')"
          >
            打开审核台与 50 题三路评测基准 (ADR-003)
          </button>
        </div>

        <div class="rounded-[10px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3 space-y-2">
          <p class="text-[12.5px] font-semibold text-[var(--hud-ink,#f5f5f7)]">活动组织者发布入口</p>
          <p class="text-[11.5px] leading-relaxed text-[var(--hud-dim,#98989d)]">
            校内讲座与学科竞赛组织者可提交或更新结构化活动条目，变更自动触发订阅通知。
          </p>
          <button
            type="button"
            class="w-full rounded-[7px] border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-transparent px-3 py-1.5 text-[12px] font-medium text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/[0.06] hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
            @click="emit('open-route', '/organizer')"
          >
            前往活动组织者工作台
          </button>
        </div>
      </div>
    </div>
  </aside>
</template>
