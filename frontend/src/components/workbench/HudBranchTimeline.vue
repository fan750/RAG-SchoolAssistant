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

export type HudInspectorTab = "timeline" | "citations" | "pulse" | "governance";
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  Activity,
  AlertTriangle,
  BookOpenCheck,
  ExternalLink,
  GitBranch,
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
  }>(),
  {
    activeTab: "timeline",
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

const currentTab = ref<HudInspectorTab>(props.activeTab);

watch(
  () => props.activeTab,
  (next) => {
    currentTab.value = next;
  },
);

const ROW_HEIGHT = 68;
const SPINE_X = 14;
const LANE_X: Readonly<Record<0 | 1 | 2, number>> = {
  0: 14,
  1: 32,
  2: 50,
};

function laneColor(kind: HudTimelineBranchKind, status: HudTimelineNode["status"]): string {
  if (status === "critical") return "var(--hud-crit, #ff453a)";
  if (status === "warning") return "var(--hud-warn, #ffd23f)";
  switch (kind) {
    case "turn":
      return "var(--hud-turn, #82aaff)";
    case "tool":
      return "var(--hud-ok, #3ddc84)";
    case "rag":
      return "var(--hud-blue, #0a84ff)";
    case "guard":
      return "var(--hud-peach, #e9a16d)";
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}

function statusPillClasses(status: HudTimelineNode["status"]): string {
  switch (status) {
    case "ok":
      return "bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]";
    case "warning":
      return "bg-[var(--hud-warn,#ffd23f)]/15 text-[var(--hud-warn,#ffd23f)]";
    case "running":
      return "bg-[var(--hud-blue,#0a84ff)]/20 text-[var(--hud-turn,#82aaff)]";
    case "critical":
      return "bg-[var(--hud-crit,#ff453a)]/15 text-[var(--hud-crit,#ff453a)]";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function statusText(status: HudTimelineNode["status"]): string {
  switch (status) {
    case "ok":
      return "已完成";
    case "warning":
      return "待核实";
    case "running":
      return "执行中";
    case "critical":
      return "需关注";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

interface SvgBranchArc {
  readonly id: string;
  readonly d: string;
  readonly stroke: string;
}

interface SvgNodePoint {
  readonly id: string;
  readonly cx: number;
  readonly cy: number;
  readonly fill: string;
  readonly running: boolean;
}

const svgHeight = computed(() => Math.max(ROW_HEIGHT, props.nodes.length * ROW_HEIGHT));

const spineEndY = computed(() =>
  props.nodes.length > 0 ? (props.nodes.length - 1) * ROW_HEIGHT + ROW_HEIGHT / 2 : ROW_HEIGHT / 2,
);

const svgGeometry = computed<{
  readonly arcs: readonly SvgBranchArc[];
  readonly points: readonly SvgNodePoint[];
}>(() => {
  const arcs: SvgBranchArc[] = [];
  const points: SvgNodePoint[] = [];

  for (let i = 0; i < props.nodes.length; i += 1) {
    const node = props.nodes[i];
    if (node === undefined) continue;
    const cy = i * ROW_HEIGHT + ROW_HEIGHT / 2;
    const cx = LANE_X[node.lane];
    const color = laneColor(node.kind, node.status);

    points.push({
      id: node.id,
      cx,
      cy,
      fill: color,
      running: node.status === "running",
    });

    if (node.lane > 0) {
      const fromY = Math.max(ROW_HEIGHT / 2, cy - ROW_HEIGHT * 0.62);
      const midY = (fromY + cy) / 2;
      arcs.push({
        id: `in-${node.id}`,
        d: `M ${SPINE_X} ${fromY} C ${SPINE_X} ${midY}, ${cx} ${midY}, ${cx} ${cy}`,
        stroke: color,
      });

      const nextNode = props.nodes[i + 1];
      if (nextNode !== undefined && nextNode.lane < node.lane) {
        const toY = cy + ROW_HEIGHT * 0.62;
        const mergeMid = (cy + toY) / 2;
        arcs.push({
          id: `out-${node.id}`,
          d: `M ${cx} ${cy} C ${cx} ${mergeMid}, ${SPINE_X} ${mergeMid}, ${SPINE_X} ${toY}`,
          stroke: color,
        });
      }
    }
  }

  return { arcs, points };
});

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
      return props.nodes.length > 0 ? props.nodes.length : null;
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
    class="flex h-full w-[316px] shrink-0 flex-col border-l border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-sidebar,#1f1f1f)] text-[var(--hud-ink,#f5f5f7)]"
  >
    <!-- Top Tab Strip -->
    <div class="flex items-center justify-between gap-1 border-b border-[var(--hud-border,rgba(255,255,255,0.12))] px-2.5 py-2.5">
      <div class="flex items-center gap-1" role="tablist" aria-label="右侧检查器视图">
        <button
          v-for="tab in INSPECTOR_TABS"
          :key="tab.id"
          type="button"
          role="tab"
          :aria-selected="currentTab === tab.id"
          :data-testid="`inspector-tab-${tab.id}`"
          :class="[
            'inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer',
            currentTab === tab.id
              ? 'bg-white/12 text-[var(--hud-ink,#f5f5f7)]'
              : 'text-[var(--hud-dim,#98989d)] hover:bg-white/6 hover:text-[var(--hud-ink,#f5f5f7)]',
          ]"
          @click="currentTab = tab.id"
        >
          <span>{{ tab.label }}</span>
          <span
            v-if="tabBadgeCount(tab.id) !== null"
            class="rounded-full bg-white/10 px-1.5 py-0.2 text-[10px] tabular-nums"
          >
            {{ tabBadgeCount(tab.id) }}
          </span>
        </button>
      </div>

      <button
        type="button"
        aria-label="收起右侧检查器"
        class="flex h-6 w-6 items-center justify-center rounded-lg text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
        @click="emit('close')"
      >
        <X class="h-3.5 w-3.5" />
      </button>
    </div>

    <!-- Tab Body -->
    <div class="flex-1 overflow-y-auto p-3">
      <!-- TAB 1: Vertical Multi-Lane Branching SVG Timeline -->
      <div v-if="currentTab === 'timeline'" data-testid="timeline-svg-graph" class="space-y-3">
        <div class="flex items-center justify-between text-[11px] text-[var(--hud-dim,#98989d)]">
          <span class="inline-flex items-center gap-1.5 font-medium">
            <GitBranch class="h-3.5 w-3.5 text-[var(--hud-turn,#82aaff)]" />
            多轨道工具与核验链路
          </span>
          <span class="tabular-nums">{{ nodes.length }} 节点</span>
        </div>

        <div class="relative flex">
          <!-- Multi-Lane SVG Canvas -->
          <svg
            :width="62"
            :height="svgHeight"
            :viewBox="`0 0 62 ${svgHeight}`"
            class="shrink-0 overflow-visible"
            aria-label="多轨道分支时间线图"
          >
            <!-- Main vertical turn spine -->
            <line
              :x1="SPINE_X"
              :y1="ROW_HEIGHT / 2"
              :x2="SPINE_X"
              :y2="spineEndY"
              stroke="rgba(130, 170, 255, 0.35)"
              stroke-width="2"
              stroke-linecap="round"
            />

            <!-- Colored Bezier branch arcs -->
            <path
              v-for="arc in svgGeometry.arcs"
              :key="arc.id"
              :d="arc.d"
              fill="none"
              :stroke="arc.stroke"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-opacity="0.82"
            />

            <!-- Node dots -->
            <g v-for="pt in svgGeometry.points" :key="pt.id">
              <circle
                v-if="pt.running"
                :cx="pt.cx"
                :cy="pt.cy"
                r="8"
                :fill="pt.fill"
                fill-opacity="0.22"
              />
              <circle
                :cx="pt.cx"
                :cy="pt.cy"
                r="4.5"
                :fill="pt.fill"
                stroke="#1f1f1f"
                stroke-width="1.5"
              />
            </g>
          </svg>

          <!-- Aligned Node Cards -->
          <div class="min-w-0 flex-1">
            <div
              v-for="node in nodes"
              :key="node.id"
              data-testid="timeline-node-row"
              class="flex flex-col justify-center border-b border-white/5 py-1.5 pr-1 last:border-b-0"
              :style="{ height: `${ROW_HEIGHT}px` }"
            >
              <div class="flex items-center justify-between gap-1.5">
                <p class="truncate text-xs font-semibold text-[var(--hud-ink,#f5f5f7)]">
                  {{ node.title }}
                </p>
                <span
                  class="shrink-0 rounded-full bg-white/8 px-2 py-0.5 font-mono text-[10px] text-[var(--hud-ink,#f5f5f7)] tabular-nums"
                >
                  {{ node.durationBadge }}
                </span>
              </div>
              <p class="mt-0.5 truncate text-[11px] text-[var(--hud-dim,#98989d)]">
                {{ node.subtitle }}
              </p>
              <div class="mt-1 flex items-center justify-between gap-1">
                <span
                  :class="[
                    'inline-flex items-center rounded-md px-1.5 py-0.5 text-[10px] font-medium leading-none',
                    statusPillClasses(node.status),
                  ]"
                >
                  {{ statusText(node.status) }}
                </span>
                <span
                  v-if="node.timestamp !== null"
                  class="text-[10px] text-[var(--hud-muted,#6e6e73)] tabular-nums"
                >
                  {{ node.timestamp }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- TAB 2: Verified Citations & BR-09 Notices -->
      <div v-else-if="currentTab === 'citations'" data-testid="inspector-citations-panel" class="space-y-3">
        <div
          v-if="pendingNotices.length > 0"
          class="space-y-2 rounded-xl border border-[var(--hud-warn,#ffd23f)]/35 bg-[var(--hud-warn,#ffd23f)]/10 p-3"
        >
          <p class="flex items-center gap-1.5 text-xs font-semibold text-[var(--hud-warn,#ffd23f)]">
            <AlertTriangle class="h-3.5 w-3.5" />
            BR-09 变更待核实提示
          </p>
          <div
            v-for="(notice, idx) in pendingNotices"
            :key="`${notice.field}-${idx}`"
            class="space-y-1 text-[11px] text-[var(--hud-ink,#f5f5f7)]"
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

        <div v-if="citations.length > 0" class="space-y-2.5">
          <div
            v-for="(cit, idx) in citations"
            :key="`${cit.chunkId}-${idx}`"
            data-testid="inspector-citation-card"
            class="rounded-xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3 space-y-1.5"
          >
            <div class="flex items-start justify-between gap-1.5">
              <p class="text-xs font-semibold text-[var(--hud-ink,#f5f5f7)] leading-snug">
                {{ cit.sourceTitle }}
              </p>
              <span class="shrink-0 rounded-md bg-[var(--hud-ok,#3ddc84)]/15 px-1.5 py-0.5 text-[10px] text-[var(--hud-ok,#3ddc84)]">
                {{ cit.sourceStatus === "published" ? "已核实" : cit.sourceStatus }}
              </span>
            </div>
            <p class="rounded-lg bg-black/25 px-2.5 py-1.5 text-[11px] leading-relaxed text-[var(--hud-dim,#98989d)]">
              “{{ cit.excerpt }}”
            </p>
            <div class="flex items-center justify-between gap-2 text-[10px] text-[var(--hud-muted,#6e6e73)]">
              <span class="truncate">{{ cit.sourceLocator }}</span>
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
          class="rounded-xl border border-dashed border-white/15 px-3 py-8 text-center text-xs text-[var(--hud-muted,#6e6e73)]"
        >
          <BookOpenCheck class="mx-auto mb-2 h-5 w-5 opacity-60" />
          发起问答后，此处将展示逐条绑定的原文引用片段与定位。
        </div>
      </div>

      <!-- TAB 3: Live Campus Pulse -->
      <div v-else-if="currentTab === 'pulse'" data-testid="inspector-pulse-panel" class="space-y-2.5">
        <div class="flex items-center gap-1.5 text-[11px] text-[var(--hud-dim,#98989d)]">
          <Activity class="h-3.5 w-3.5 text-[var(--hud-ok,#3ddc84)]" />
          <span>校园实时脉搏（点击一键直问助手）</span>
        </div>

        <div
          v-for="item in pulseItems"
          :key="item.id"
          data-testid="inspector-pulse-card"
          class="rounded-xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3 space-y-2"
        >
          <div class="flex items-start justify-between gap-2">
            <p class="text-xs font-semibold text-[var(--hud-ink,#f5f5f7)] leading-snug">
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
          <p class="text-[11px] text-[var(--hud-dim,#98989d)] leading-relaxed">
            {{ item.subtitle }}
          </p>
          <div class="flex items-center justify-between gap-2 pt-0.5">
            <a
              v-if="item.officialUrl.length > 0"
              :href="item.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[10px] text-[var(--hud-muted,#6e6e73)] hover:text-[var(--hud-ink,#f5f5f7)]"
            >
              来源
              <ExternalLink class="h-3 w-3" />
            </a>
            <button
              type="button"
              data-testid="pulse-ask-btn"
              class="inline-flex items-center gap-1 rounded-lg bg-[var(--hud-blue,#0a84ff)]/20 px-2.5 py-1 text-[11px] font-medium text-[var(--hud-turn,#82aaff)] hover:bg-[var(--hud-blue,#0a84ff)]/30 cursor-pointer"
              @click="emit('ask-pulse', item.askPrompt, item.title)"
            >
              <Sparkles class="h-3 w-3" />
              问助手
            </button>
          </div>
        </div>

        <p
          v-if="pulseItems.length === 0"
          class="rounded-xl border border-dashed border-white/15 px-3 py-6 text-center text-xs text-[var(--hud-muted,#6e6e73)]"
        >
          暂无可展示的校园脉搏项。
        </p>
      </div>

      <!-- TAB 4: Governance & 50-Question Benchmark -->
      <div v-else data-testid="inspector-governance-panel" class="space-y-3">
        <div class="rounded-xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3.5 space-y-2">
          <div class="flex items-center justify-between">
            <span class="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--hud-ink,#f5f5f7)]">
              <ShieldCheck class="h-4 w-4 text-[var(--hud-ok,#3ddc84)]" />
              知识库审核与防误导守卫
            </span>
            <span class="rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-[var(--hud-dim,#98989d)]">
              {{ isKbAdmin ? "kb_admin" : authenticated ? "校内师生" : "访客" }}
            </span>
          </div>
          <p class="text-[11px] leading-relaxed text-[var(--hud-dim,#98989d)]">
            当前待核实变更条目：
            <span class="font-semibold text-[var(--hud-warn,#ffd23f)] tabular-nums">
              {{ pendingAlertCount }}
            </span>
            项。所有待审变更字段在入库复核通过前自动触发 BR-09 隐藏保护。
          </p>
          <button
            type="button"
            data-testid="governance-open-admin-btn"
            class="w-full rounded-xl bg-white/8 px-3 py-2 text-xs font-medium text-[var(--hud-ink,#f5f5f7)] transition-colors hover:bg-white/14 cursor-pointer"
            @click="emit('open-route', '/admin')"
          >
            打开审核台与 50 题三路评测基准 (ADR-003)
          </button>
        </div>

        <div class="rounded-xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3.5 space-y-2">
          <p class="text-xs font-semibold text-[var(--hud-ink,#f5f5f7)]">活动组织者发布入口</p>
          <p class="text-[11px] leading-relaxed text-[var(--hud-dim,#98989d)]">
            校内讲座与学科竞赛组织者可提交或更新结构化活动条目，变更自动触发订阅通知。
          </p>
          <button
            type="button"
            class="w-full rounded-xl border border-white/12 bg-transparent px-3 py-2 text-xs font-medium text-[var(--hud-dim,#98989d)] transition-colors hover:bg-white/8 hover:text-[var(--hud-ink,#f5f5f7)] cursor-pointer"
            @click="emit('open-route', '/organizer')"
          >
            前往活动组织者工作台
          </button>
        </div>
      </div>
    </div>
  </aside>
</template>
