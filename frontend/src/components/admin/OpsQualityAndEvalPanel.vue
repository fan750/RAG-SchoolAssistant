<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Clock3,
  Database,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Sparkles,
  TrendingUp,
} from "lucide-vue-next";

import {
  EVAL_RETRIEVAL_MODES,
  type EvalComparisonReport,
  type EvalRetrievalMode,
  type EvalRunSummary,
  type KnowledgeExpirySweepResult,
  type ModerationResolutionStatus,
  type ModerationStatus,
  type ModerationTicketItem,
  type QualityMetricPeriod,
  type QualityMetricsSummary,
  buildEvalComparisonFromRuns,
  fetchEvalComparison,
  fetchModerationTickets,
  fetchQualityMetrics,
  resolveModerationTicket,
  runEvalBenchmark,
  seedEvalDataset,
  triggerKnowledgeExpirySweep,
} from "../../api/ops_and_events";
import { SCENE_LABELS, isSceneCode } from "../../types/domain";
import HBadge from "../ui/HBadge.vue";
import HButton from "../ui/HButton.vue";
import HCard from "../ui/HCard.vue";
import HChip from "../ui/HChip.vue";
import HSkeleton from "../ui/HSkeleton.vue";

const props = withDefaults(
  defineProps<{
    autoLoad?: boolean;
    datasetVersion?: string;
  }>(),
  {
    autoLoad: true,
    datasetVersion: "tongji-eval-v1",
  },
);

const controller = new AbortController();

// Section 1: Quality Metrics + UC-10 Expiry Sweep
const selectedPeriod = ref<QualityMetricPeriod>("daily");
const metrics = ref<QualityMetricsSummary | null>(null);
const metricsLoading = ref(false);
const metricsError = ref<string | null>(null);
const expiryLoading = ref(false);
const expiryResult = ref<KnowledgeExpirySweepResult | null>(null);
const expiryError = ref<string | null>(null);

// Section 2: 50-Question 3-Mode Retrieval Benchmark (ADR-003)
const comparison = ref<EvalComparisonReport | null>(null);
const evalLoading = ref(false);
const seedingEval = ref(false);
const runningBenchmark = ref(false);
const evalError = ref<string | null>(null);
const evalBanner = ref<string | null>(null);

// Section 3: Sensitive Content Moderation Queue
const tickets = ref<readonly ModerationTicketItem[]>([]);
const moderationLoading = ref(false);
const moderationError = ref<string | null>(null);
const moderationBanner = ref<string | null>(null);
const resolutionDrafts = ref<Record<string, string>>({});
const resolvingTicketId = ref<string | null>(null);

interface EvalModeMeta {
  readonly label: string;
  readonly shortLabel: string;
  readonly barClass: string;
  readonly badgeColor: "default" | "secondary" | "primary";
}

const EVAL_MODE_META: Readonly<Record<EvalRetrievalMode, EvalModeMeta>> = {
  keyword: {
    label: "Keyword 关键词",
    shortLabel: "Keyword",
    barClass: "bg-[var(--hud-dim)]",
    badgeColor: "default",
  },
  vector: {
    label: "Vector 向量语义",
    shortLabel: "Vector",
    barClass: "bg-[var(--hud-purple,#b699eb)]",
    badgeColor: "secondary",
  },
  hybrid: {
    label: "Hybrid RRF 融合",
    shortLabel: "Hybrid",
    barClass: "bg-[var(--hud-blue,#0a84ff)]",
    badgeColor: "primary",
  },
};

const orderedEvalRuns = computed<readonly EvalRunSummary[]>(
  () => comparison.value?.orderedRuns ?? [],
);

const maxP95LatencyMs = computed<number>(() => {
  let maxVal = 0;
  for (const run of orderedEvalRuns.value) {
    if (run.p95LatencyMs !== null && run.p95LatencyMs > maxVal) {
      maxVal = run.p95LatencyMs;
    }
  }
  return maxVal > 0 ? maxVal : 100;
});

const pendingModerationCount = computed<number>(
  () => tickets.value.filter((item) => item.status === "pending").length,
);

function formatPercent(rate: number): string {
  const normalized = rate > 1 ? rate : rate * 100;
  const clamped = Math.max(0, Math.min(100, normalized));
  return `${clamped.toFixed(1)}%`;
}

function toPercentWidth(rate: number): number {
  const normalized = rate > 1 ? rate : rate * 100;
  return Math.max(0, Math.min(100, normalized));
}

function toLatencyWidth(latencyMs: number | null): number {
  if (latencyMs === null || latencyMs <= 0) {
    return 0;
  }
  return Math.max(4, Math.min(100, (latencyMs / maxP95LatencyMs.value) * 100));
}

function formatDeltaPercent(delta: number | null): string {
  if (delta === null) {
    return "--";
  }
  const pts = Math.abs(delta) <= 1 ? delta * 100 : delta;
  const sign = pts > 0 ? "+" : "";
  return `${sign}${pts.toFixed(1)}%`;
}

function deltaBadgeColor(delta: number | null): "success" | "warning" | "default" {
  if (delta === null || Math.abs(delta) < 0.0005) {
    return "default";
  }
  return delta > 0 ? "success" : "warning";
}

function formatSceneLabel(scene: string): string {
  return isSceneCode(scene) ? SCENE_LABELS[scene] : scene;
}

function moderationStatusLabel(status: ModerationStatus): string {
  switch (status) {
    case "pending":
      return "待复核";
    case "approved":
      return "已放行";
    case "blocked":
      return "已维持拦截";
    case "resolved":
      return "已处置";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function moderationStatusColor(
  status: ModerationStatus,
): "warning" | "success" | "danger" | "primary" {
  switch (status) {
    case "pending":
      return "warning";
    case "approved":
      return "success";
    case "blocked":
      return "danger";
    case "resolved":
      return "primary";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function defaultResolutionText(status: ModerationResolutionStatus): string {
  switch (status) {
    case "approved":
      return "管理员核实后确认合规，予以放行";
    case "blocked":
      return "管理员复核确认存在风险，维持拦截";
    case "resolved":
      return "管理员已完成敏感内容处置并留痕";
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}

function getResolutionDraft(ticketId: string): string {
  return resolutionDrafts.value[ticketId] ?? "";
}

function handleResolutionInput(ticketId: string, event: Event): void {
  if (event.target instanceof HTMLInputElement) {
    resolutionDrafts.value = {
      ...resolutionDrafts.value,
      [ticketId]: event.target.value,
    };
  }
}

async function loadQualityMetrics(period: QualityMetricPeriod = selectedPeriod.value): Promise<void> {
  selectedPeriod.value = period;
  metricsLoading.value = true;
  metricsError.value = null;
  try {
    const res = await fetchQualityMetrics(period, { signal: controller.signal });
    if (res.ok) {
      metrics.value = res.value;
    } else {
      metricsError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      metricsError.value = "加载问答质量指标失败，请确认管理员登录状态。";
    }
  } finally {
    metricsLoading.value = false;
  }
}

async function handleRunExpirySweep(): Promise<void> {
  expiryLoading.value = true;
  expiryError.value = null;
  try {
    const res = await triggerKnowledgeExpirySweep({ signal: controller.signal });
    if (res.ok) {
      expiryResult.value = res.value;
    } else {
      expiryError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      expiryError.value = "执行过期条目标记失败，请检查后端服务状态。";
    }
  } finally {
    expiryLoading.value = false;
  }
}

async function loadEvalComparison(): Promise<void> {
  evalLoading.value = true;
  evalError.value = null;
  try {
    const res = await fetchEvalComparison(props.datasetVersion, { signal: controller.signal });
    if (res.ok) {
      comparison.value = res.value;
    } else {
      evalError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      evalError.value = "读取评测对比结果失败。";
    }
  } finally {
    evalLoading.value = false;
  }
}

async function handleSeedEvalDataset(): Promise<void> {
  seedingEval.value = true;
  evalError.value = null;
  evalBanner.value = null;
  try {
    const res = await seedEvalDataset({
      datasetVersion: props.datasetVersion,
      signal: controller.signal,
    });
    if (res.ok) {
      evalBanner.value = `评测集 ${res.value.datasetVersion} 已就绪，共 ${res.value.totalCases} 题（新增 ${res.value.insertedCount}，更新/保留 ${res.value.updatedCount}）。`;
    } else {
      evalError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      evalError.value = "初始化 50 题评测集失败。";
    }
  } finally {
    seedingEval.value = false;
  }
}

async function handleRunThreeModeBenchmark(): Promise<void> {
  runningBenchmark.value = true;
  evalError.value = null;
  evalBanner.value = null;
  try {
    const runRes = await runEvalBenchmark(EVAL_RETRIEVAL_MODES, {
      datasetVersion: props.datasetVersion,
      signal: controller.signal,
    });
    if (!runRes.ok) {
      evalError.value = runRes.reason;
      return;
    }
    if (runRes.value.comparison !== null && runRes.value.comparison.orderedRuns.length > 0) {
      comparison.value = runRes.value.comparison;
    } else {
      const compareRes = await fetchEvalComparison(runRes.value.datasetVersion, {
        signal: controller.signal,
      });
      if (compareRes.ok && compareRes.value.orderedRuns.length > 0) {
        comparison.value = compareRes.value;
      } else {
        comparison.value = buildEvalComparisonFromRuns(
          runRes.value.datasetVersion,
          runRes.value.runs,
        );
      }
    }
    evalBanner.value = `已完成 Keyword / Vector / Hybrid 三路检索对比评测（${runRes.value.datasetVersion}）。`;
  } catch {
    if (!controller.signal.aborted) {
      evalError.value = "运行三路检索对比评测失败。";
    }
  } finally {
    runningBenchmark.value = false;
  }
}

async function loadModerationQueue(): Promise<void> {
  moderationLoading.value = true;
  moderationError.value = null;
  try {
    const res = await fetchModerationTickets({ signal: controller.signal });
    if (res.ok) {
      tickets.value = res.value;
    } else {
      moderationError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      moderationError.value = "加载敏感内容复核队列失败。";
    }
  } finally {
    moderationLoading.value = false;
  }
}

async function handleResolveTicket(
  ticket: ModerationTicketItem,
  status: ModerationResolutionStatus,
): Promise<void> {
  resolvingTicketId.value = ticket.ticketId;
  moderationError.value = null;
  moderationBanner.value = null;
  const draft = getResolutionDraft(ticket.ticketId).trim();
  const finalResolution = draft.length > 0 ? draft : defaultResolutionText(status);
  try {
    const res = await resolveModerationTicket(ticket.ticketId, status, finalResolution, {
      signal: controller.signal,
    });
    if (res.ok) {
      tickets.value = tickets.value.map((item) =>
        item.ticketId === ticket.ticketId ? res.value : item,
      );
      moderationBanner.value = `复核单已更新为「${moderationStatusLabel(res.value.status)}」并留存处置说明。`;
    } else {
      moderationError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      moderationError.value = "提交复核结论失败，请稍后重试。";
    }
  } finally {
    resolvingTicketId.value = null;
  }
}

async function loadAll(): Promise<void> {
  await Promise.all([
    loadQualityMetrics(selectedPeriod.value),
    loadEvalComparison(),
    loadModerationQueue(),
  ]);
}

onMounted(() => {
  if (props.autoLoad) {
    void loadAll();
  }
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <div class="space-y-5" data-testid="ops-quality-eval-panel">
    <!-- Section 1: Quality Metrics Dashboard + UC-10 Expiry Sweep -->
    <HCard>
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2.5">
            <span
              class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-blue,#0a84ff)]"
            >
              <Activity class="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">问答质量看板</h2>
              <p class="text-[11px] text-[var(--hud-dim)]">
                实时聚合问答轮次、引用覆盖、用户有用率与高频未答问题，支持一键触发过期条目巡检。
              </p>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <div class="inline-flex items-center gap-1.5" role="group" aria-label="统计周期切换">
              <HChip
                data-testid="period-daily"
                :selected="selectedPeriod === 'daily'"
                @click="loadQualityMetrics('daily')"
              >
                日维度
              </HChip>
              <HChip
                data-testid="period-weekly"
                :selected="selectedPeriod === 'weekly'"
                @click="loadQualityMetrics('weekly')"
              >
                周维度
              </HChip>
            </div>

            <HButton
              variant="bordered"
              color="default"
              size="sm"
              :loading="metricsLoading"
              @click="loadQualityMetrics(selectedPeriod)"
            >
              <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
              刷新
            </HButton>

            <HButton
              variant="flat"
              color="warning"
              size="sm"
              data-testid="run-expiry-sweep-btn"
              :loading="expiryLoading"
              @click="handleRunExpirySweep"
            >
              <Clock3 class="h-3.5 w-3.5" aria-hidden="true" />
              执行过期条目标记 (UC-10)
            </HButton>
          </div>
        </div>
      </template>

      <div class="space-y-4">
        <div
          v-if="expiryResult"
          role="status"
          data-testid="expiry-sweep-result"
          class="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-ink)]"
        >
          <span class="font-medium hud-tabular">
            已完成过期巡检：扫描 {{ expiryResult.scannedCount }} 条已发布知识，标记
            {{ expiryResult.expiredCount }} 条为已过期。
          </span>
          <HBadge color="success" size="sm">UC-10 已执行</HBadge>
        </div>

        <div
          v-if="expiryError"
          role="alert"
          class="rounded-[10px] border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
        >
          {{ expiryError }}
        </div>

        <div
          v-if="metricsError"
          role="alert"
          class="rounded-[10px] border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
        >
          {{ metricsError }}
        </div>

        <HSkeleton v-if="metricsLoading && metrics === null" :lines="4" height-class="h-12" />

        <template v-else-if="metrics !== null">
          <!-- KPI Grid -->
          <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5">
              <p class="text-xs text-[var(--hud-dim)]">总提问数</p>
              <p
                class="mt-1.5 text-2xl font-bold tracking-tight text-[var(--hud-ink)] hud-tabular"
                data-testid="kpi-total-questions"
              >
                {{ metrics.totalQuestions }}
              </p>
              <p class="mt-1 text-[11px] text-[var(--hud-muted)]">
                统计口径：{{ metrics.periodType === "daily" ? "近 24 小时" : "近 7 日" }}
              </p>
            </div>

            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5">
              <div class="flex items-center justify-between">
                <p class="text-xs text-[var(--hud-dim)]">拒答率</p>
                <HBadge color="warning" size="sm">边界保护</HBadge>
              </div>
              <p
                class="mt-1.5 text-2xl font-bold tracking-tight text-[var(--hud-warn,#ffd23f)] hud-tabular"
                data-testid="kpi-refusal-rate"
              >
                {{ formatPercent(metrics.refusalRate) }}
              </p>
              <div class="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--hud-border)]">
                <div
                  class="h-full rounded-full bg-[var(--hud-warn,#ffd23f)] transition-all duration-300"
                  :style="{ width: `${toPercentWidth(metrics.refusalRate)}%` }"
                />
              </div>
            </div>

            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5">
              <div class="flex items-center justify-between">
                <p class="text-xs text-[var(--hud-dim)]">引用覆盖率</p>
                <HBadge color="success" size="sm">原文依据</HBadge>
              </div>
              <p
                class="mt-1.5 text-2xl font-bold tracking-tight text-[var(--hud-ok,#3ddc84)] hud-tabular"
                data-testid="kpi-citation-coverage"
              >
                {{ formatPercent(metrics.citationCoverage) }}
              </p>
              <div class="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--hud-border)]">
                <div
                  class="h-full rounded-full bg-[var(--hud-ok,#3ddc84)] transition-all duration-300"
                  :style="{ width: `${toPercentWidth(metrics.citationCoverage)}%` }"
                />
              </div>
            </div>

            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5">
              <div class="flex items-center justify-between">
                <p class="text-xs text-[var(--hud-dim)]">有用率</p>
                <HBadge color="primary" size="sm">师生反馈</HBadge>
              </div>
              <p
                class="mt-1.5 text-2xl font-bold tracking-tight text-[var(--hud-blue,#0a84ff)] hud-tabular"
                data-testid="kpi-helpful-rate"
              >
                {{ formatPercent(metrics.helpfulRate) }}
              </p>
              <div class="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--hud-border)]">
                <div
                  class="h-full rounded-full bg-[var(--hud-blue,#0a84ff)] transition-all duration-300"
                  :style="{ width: `${toPercentWidth(metrics.helpfulRate)}%` }"
                />
              </div>
            </div>
          </div>

          <!-- Scene Breakdown Table & Top Unanswered -->
          <div class="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div class="lg:col-span-7 overflow-hidden rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)]">
              <div class="border-b border-[var(--hud-hairline)] bg-[var(--hud-sidebar)] px-4 py-2.5">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">分场景质量明细</h3>
              </div>
              <div v-if="metrics.byScene.length === 0" class="px-4 py-8 text-center text-xs text-[var(--hud-dim)]">
                当前周期内暂无分场景问答统计数据。
              </div>
              <div v-else class="overflow-x-auto">
                <table class="min-w-full divide-y divide-[var(--hud-hairline)] text-left text-xs">
                  <thead class="bg-[var(--hud-sidebar)] text-[var(--hud-dim)]">
                    <tr>
                      <th scope="col" class="px-4 py-2 font-medium">场景</th>
                      <th scope="col" class="px-3 py-2 font-medium text-right">提问数</th>
                      <th scope="col" class="px-3 py-2 font-medium text-right">拒答率</th>
                      <th scope="col" class="px-3 py-2 font-medium text-right">引用覆盖率</th>
                      <th scope="col" class="px-4 py-2 font-medium text-right">有用率</th>
                    </tr>
                  </thead>
                  <tbody class="divide-y divide-[var(--hud-hairline)] bg-[var(--hud-card)]">
                    <tr v-for="row in metrics.byScene" :key="row.scene" class="transition-colors hover:bg-[var(--hud-card-hover)]">
                      <td class="px-4 py-2.5 font-medium text-[var(--hud-ink)]">
                        {{ formatSceneLabel(row.scene) }}
                      </td>
                      <td class="px-3 py-2.5 text-right hud-tabular text-[var(--hud-dim)]">
                        {{ row.questionCount }}
                      </td>
                      <td class="px-3 py-2.5 text-right hud-tabular text-[var(--hud-warn,#ffd23f)]">
                        {{ formatPercent(row.refusalRate) }}
                      </td>
                      <td class="px-3 py-2.5 text-right hud-tabular text-[var(--hud-ok,#3ddc84)]">
                        {{ formatPercent(row.citationCoverage) }}
                      </td>
                      <td class="px-4 py-2.5 text-right hud-tabular text-[var(--hud-blue,#0a84ff)]">
                        {{ formatPercent(row.helpfulRate) }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div class="lg:col-span-5 rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5">
              <div class="flex items-center justify-between gap-2">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">高频未答 / 拒答问题</h3>
                <HBadge color="default" size="sm">{{ metrics.topUnanswered.length }} 项</HBadge>
              </div>
              <p
                v-if="metrics.topUnanswered.length === 0"
                class="py-8 text-center text-xs text-[var(--hud-dim)]"
              >
                暂无高频未答记录。
              </p>
              <ol
                v-else
                class="mt-3 overflow-hidden rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-card)] divide-y divide-[var(--hud-hairline)]"
              >
                <li
                  v-for="(item, idx) in metrics.topUnanswered"
                  :key="`${idx}-${item.question}`"
                  class="flex items-start justify-between gap-2 px-3 py-2 text-xs transition-colors hover:bg-[var(--hud-card-hover)]"
                >
                  <div class="min-w-0 space-y-1">
                    <p class="font-medium text-[var(--hud-ink)] leading-snug">
                      {{ idx + 1 }}. {{ item.question }}
                    </p>
                    <HBadge v-if="item.scene" color="default" size="sm">
                      {{ formatSceneLabel(item.scene) }}
                    </HBadge>
                  </div>
                  <HBadge v-if="item.count !== null" color="warning" size="sm">
                    <span class="hud-tabular">{{ item.count }} 次</span>
                  </HBadge>
                </li>
              </ol>
            </div>
          </div>
        </template>

        <p v-else class="py-6 text-center text-xs text-[var(--hud-dim)]">
          点击「刷新」加载问答质量指标。
        </p>
      </div>
    </HCard>

    <!-- Section 2: 50-Question 3-Mode Retrieval Comparison Benchmark (ADR-003) -->
    <HCard tone="tinted">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2.5">
            <span
              class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-purple,#b699eb)]/15 text-[var(--hud-purple,#b699eb)]"
            >
              <BarChart3 class="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <div class="flex flex-wrap items-center gap-2">
                <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">
                  50 题三路检索对比基准 (ADR-003)
                </h2>
                <HBadge color="secondary" size="sm">{{ datasetVersion }}</HBadge>
              </div>
              <p class="text-[11px] text-[var(--hud-dim)]">
                对比 Keyword 关键词、Vector 向量语义与 Hybrid RRF 融合在命中率、引用准确率、拒答准确率与 P95 延迟的表现。
              </p>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <HButton
              variant="bordered"
              color="primary"
              size="sm"
              data-testid="seed-eval-btn"
              :loading="seedingEval"
              @click="handleSeedEvalDataset"
            >
              <Database class="h-3.5 w-3.5" aria-hidden="true" />
              初始化 50 题评测集
            </HButton>

            <HButton
              variant="solid"
              color="primary"
              size="sm"
              data-testid="run-eval-compare-btn"
              :loading="runningBenchmark"
              @click="handleRunThreeModeBenchmark"
            >
              <Play class="h-3.5 w-3.5" aria-hidden="true" />
              一键运行 Keyword / Vector / Hybrid 对比
            </HButton>
          </div>
        </div>
      </template>

      <div class="space-y-4">
        <div
          v-if="evalBanner"
          role="status"
          class="rounded-[10px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/12 px-3.5 py-2.5 text-xs font-medium text-[var(--hud-ok,#3ddc84)]"
        >
          {{ evalBanner }}
        </div>

        <div
          v-if="evalError"
          role="alert"
          class="rounded-[10px] border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
        >
          {{ evalError }}
        </div>

        <HSkeleton v-if="evalLoading && comparison === null" :lines="4" height-class="h-10" />

        <div
          v-else-if="orderedEvalRuns.length === 0"
          class="rounded-[10px] border border-dashed border-[var(--hud-border)] bg-[var(--hud-sidebar)] px-5 py-7 text-center text-xs text-[var(--hud-dim)]"
        >
          尚未生成三路对比基准数据。请先点击「初始化 50 题评测集」，再点击「一键运行 Keyword / Vector / Hybrid 对比」。
        </div>

        <template v-else-if="comparison !== null">
          <!-- Delta Highlight Strip -->
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-[10px] border border-[var(--hud-blue,#0a84ff)]/30 bg-[var(--hud-blue,#0a84ff)]/8 px-3.5 py-2.5">
            <div class="flex items-center gap-2 text-xs font-semibold text-[var(--hud-ink)]">
              <TrendingUp class="h-4 w-4 text-[var(--hud-blue,#0a84ff)]" aria-hidden="true" />
              <span>Hybrid RRF 融合增益亮点</span>
            </div>
            <div class="flex flex-wrap items-center gap-2">
              <HBadge
                :color="deltaBadgeColor(comparison.deltas.hybridVsKeywordHitDelta)"
                size="md"
                data-testid="delta-hybrid-vs-keyword"
              >
                <Sparkles class="h-3 w-3" aria-hidden="true" />
                <span class="hud-tabular">vs Keyword 命中率 {{ formatDeltaPercent(comparison.deltas.hybridVsKeywordHitDelta) }}</span>
              </HBadge>
              <HBadge
                :color="deltaBadgeColor(comparison.deltas.hybridVsVectorHitDelta)"
                size="md"
                data-testid="delta-hybrid-vs-vector"
              >
                <Sparkles class="h-3 w-3" aria-hidden="true" />
                <span class="hud-tabular">vs Vector 命中率 {{ formatDeltaPercent(comparison.deltas.hybridVsVectorHitDelta) }}</span>
              </HBadge>
              <HBadge
                v-if="comparison.deltas.hybridVsKeywordCitationDelta !== null"
                :color="deltaBadgeColor(comparison.deltas.hybridVsKeywordCitationDelta)"
                size="sm"
              >
                <span class="hud-tabular">引用准确率 {{ formatDeltaPercent(comparison.deltas.hybridVsKeywordCitationDelta) }}</span>
              </HBadge>
            </div>
          </div>

          <!-- Mode Summary Pills -->
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div
              v-for="run in orderedEvalRuns"
              :key="run.retrievalMode"
              :data-testid="`eval-mode-card-${run.retrievalMode}`"
              :class="[
                'rounded-[10px] border bg-[var(--hud-sidebar)] p-3.5 transition-colors',
                run.retrievalMode === 'hybrid'
                  ? 'border-[var(--hud-blue,#0a84ff)]/50 ring-1 ring-[var(--hud-blue,#0a84ff)]/25'
                  : 'border-[var(--hud-border)]',
              ]"
            >
              <div class="flex items-center justify-between gap-2">
                <HBadge :color="EVAL_MODE_META[run.retrievalMode].badgeColor" size="sm" dot>
                  {{ EVAL_MODE_META[run.retrievalMode].label }}
                </HBadge>
                <span class="text-[11px] text-[var(--hud-dim)] hud-tabular">
                  通过 {{ run.passedCases }}/{{ run.totalCases || 50 }}
                </span>
              </div>
              <div class="mt-2.5 flex items-baseline justify-between">
                <span class="text-xs text-[var(--hud-dim)]">综合命中率</span>
                <span class="text-lg font-bold text-[var(--hud-ink)] hud-tabular">
                  {{ formatPercent(run.hitRate) }}
                </span>
              </div>
            </div>
          </div>

          <!-- Side-by-Side Horizontal Metric Bars -->
          <div class="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
            <!-- Hit Rate -->
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">命中率 (hit_rate)</h3>
                <span class="text-[11px] text-[var(--hud-muted)]">越高越好</span>
              </div>
              <div class="space-y-2.5">
                <div v-for="run in orderedEvalRuns" :key="`hit-${run.retrievalMode}`" class="space-y-1">
                  <div class="flex items-center justify-between text-xs">
                    <span class="font-medium text-[var(--hud-dim)]">
                      {{ EVAL_MODE_META[run.retrievalMode].label }}
                    </span>
                    <span class="font-semibold text-[var(--hud-ink)] hud-tabular">
                      {{ formatPercent(run.hitRate) }}
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    :aria-label="`${EVAL_MODE_META[run.retrievalMode].shortLabel} 命中率`"
                    :aria-valuenow="Math.round(toPercentWidth(run.hitRate))"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    class="h-2 w-full overflow-hidden rounded-full bg-[var(--hud-border)]"
                  >
                    <div
                      :class="[
                        'h-full rounded-full transition-all duration-300',
                        EVAL_MODE_META[run.retrievalMode].barClass,
                      ]"
                      :style="{ width: `${toPercentWidth(run.hitRate)}%` }"
                    />
                  </div>
                </div>
              </div>
            </div>

            <!-- Citation Accuracy -->
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">引用准确率 (citation_accuracy)</h3>
                <span class="text-[11px] text-[var(--hud-muted)]">越高越好</span>
              </div>
              <div class="space-y-2.5">
                <div
                  v-for="run in orderedEvalRuns"
                  :key="`citation-${run.retrievalMode}`"
                  class="space-y-1"
                >
                  <div class="flex items-center justify-between text-xs">
                    <span class="font-medium text-[var(--hud-dim)]">
                      {{ EVAL_MODE_META[run.retrievalMode].label }}
                    </span>
                    <span class="font-semibold text-[var(--hud-ink)] hud-tabular">
                      {{ formatPercent(run.citationAccuracy) }}
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    :aria-label="`${EVAL_MODE_META[run.retrievalMode].shortLabel} 引用准确率`"
                    :aria-valuenow="Math.round(toPercentWidth(run.citationAccuracy))"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    class="h-2 w-full overflow-hidden rounded-full bg-[var(--hud-border)]"
                  >
                    <div
                      :class="[
                        'h-full rounded-full transition-all duration-300',
                        EVAL_MODE_META[run.retrievalMode].barClass,
                      ]"
                      :style="{ width: `${toPercentWidth(run.citationAccuracy)}%` }"
                    />
                  </div>
                </div>
              </div>
            </div>

            <!-- Refusal Accuracy -->
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">拒答准确率 (refusal_accuracy)</h3>
                <span class="text-[11px] text-[var(--hud-muted)]">越高越好</span>
              </div>
              <div class="space-y-2.5">
                <div
                  v-for="run in orderedEvalRuns"
                  :key="`refusal-${run.retrievalMode}`"
                  class="space-y-1"
                >
                  <div class="flex items-center justify-between text-xs">
                    <span class="font-medium text-[var(--hud-dim)]">
                      {{ EVAL_MODE_META[run.retrievalMode].label }}
                    </span>
                    <span class="font-semibold text-[var(--hud-ink)] hud-tabular">
                      {{ formatPercent(run.refusalAccuracy) }}
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    :aria-label="`${EVAL_MODE_META[run.retrievalMode].shortLabel} 拒答准确率`"
                    :aria-valuenow="Math.round(toPercentWidth(run.refusalAccuracy))"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    class="h-2 w-full overflow-hidden rounded-full bg-[var(--hud-border)]"
                  >
                    <div
                      :class="[
                        'h-full rounded-full transition-all duration-300',
                        EVAL_MODE_META[run.retrievalMode].barClass,
                      ]"
                      :style="{ width: `${toPercentWidth(run.refusalAccuracy)}%` }"
                    />
                  </div>
                </div>
              </div>
            </div>

            <!-- P95 Latency -->
            <div class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 space-y-3">
              <div class="flex items-center justify-between">
                <h3 class="text-xs font-semibold text-[var(--hud-ink)]">P95 延迟 (p95_latency_ms)</h3>
                <span class="text-[11px] text-[var(--hud-muted)]">越低越快</span>
              </div>
              <div class="space-y-2.5">
                <div
                  v-for="run in orderedEvalRuns"
                  :key="`latency-${run.retrievalMode}`"
                  class="space-y-1"
                >
                  <div class="flex items-center justify-between text-xs">
                    <span class="font-medium text-[var(--hud-dim)]">
                      {{ EVAL_MODE_META[run.retrievalMode].label }}
                    </span>
                    <span class="font-semibold text-[var(--hud-ink)] hud-tabular">
                      {{ run.p95LatencyMs !== null ? `${run.p95LatencyMs.toFixed(1)} ms` : "--" }}
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    :aria-label="`${EVAL_MODE_META[run.retrievalMode].shortLabel} P95 延迟`"
                    :aria-valuenow="Math.round(run.p95LatencyMs ?? 0)"
                    aria-valuemin="0"
                    :aria-valuemax="Math.round(maxP95LatencyMs)"
                    class="h-2 w-full overflow-hidden rounded-full bg-[var(--hud-border)]"
                  >
                    <div
                      :class="[
                        'h-full rounded-full transition-all duration-300',
                        EVAL_MODE_META[run.retrievalMode].barClass,
                      ]"
                      :style="{ width: `${toLatencyWidth(run.p95LatencyMs)}%` }"
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </template>
      </div>
    </HCard>

    <!-- Section 3: Sensitive Content Moderation Queue -->
    <HCard>
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2.5">
            <span
              class="flex h-8 w-8 items-center justify-center rounded-[8px] bg-[var(--hud-crit,#ff453a)]/15 text-[var(--hud-crit,#ff453a)]"
            >
              <ShieldAlert class="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <div class="flex items-center gap-2">
                <h2 class="text-[13px] font-semibold text-[var(--hud-ink)]">敏感内容复核队列</h2>
                <HBadge :color="pendingModerationCount > 0 ? 'warning' : 'success'" size="sm" dot>
                  待复核 {{ pendingModerationCount }} 项
                </HBadge>
              </div>
              <p class="text-[11px] text-[var(--hud-dim)]">
                审核被敏感规则拦截的问答记录，填写处置说明并执行放行、维持拦截或标记已处置。
              </p>
            </div>
          </div>

          <HButton
            variant="bordered"
            color="default"
            size="sm"
            :loading="moderationLoading"
            @click="loadModerationQueue"
          >
            <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" />
            刷新队列
          </HButton>
        </div>
      </template>

      <div class="space-y-4">
        <div
          v-if="moderationBanner"
          role="status"
          class="rounded-[10px] border border-[var(--hud-ok,#3ddc84)]/30 bg-[var(--hud-ok,#3ddc84)]/12 px-3.5 py-2.5 text-xs font-medium text-[var(--hud-ok,#3ddc84)]"
        >
          {{ moderationBanner }}
        </div>

        <div
          v-if="moderationError"
          role="alert"
          class="rounded-[10px] border border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 px-3.5 py-2.5 text-xs text-[var(--hud-crit,#ff453a)]"
        >
          {{ moderationError }}
        </div>

        <HSkeleton v-if="moderationLoading && tickets.length === 0" :lines="3" height-class="h-14" />

        <p
          v-else-if="tickets.length === 0"
          class="py-8 text-center text-xs text-[var(--hud-dim)]"
        >
          当前暂无敏感内容复核工单。
        </p>

        <div v-else class="space-y-3">
          <article
            v-for="ticket in tickets"
            :key="ticket.ticketId"
            data-testid="moderation-ticket-row"
            class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3.5 space-y-3"
          >
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-2">
                <HBadge :color="moderationStatusColor(ticket.status)" size="sm" dot>
                  {{ moderationStatusLabel(ticket.status) }}
                </HBadge>
                <HBadge color="default" size="sm">拦截原因：{{ ticket.blockReason }}</HBadge>
              </div>
              <span class="text-[11px] text-[var(--hud-muted)] font-mono hud-tabular">
                工单 {{ ticket.ticketId.slice(0, 8) }}
              </span>
            </div>

            <p v-if="ticket.questionPreview" class="text-xs text-[var(--hud-dim)]">
              关联提问：<span class="text-[var(--hud-ink)]">{{ ticket.questionPreview }}</span>
            </p>

            <div class="rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] leading-relaxed">
              {{ ticket.restrictedContent }}
            </div>

            <p v-if="ticket.resolution" class="text-xs text-[var(--hud-dim)]">
              最新处置结论：<span class="font-medium text-[var(--hud-ink)]">{{ ticket.resolution }}</span>
            </p>

            <div class="flex flex-col gap-2.5 sm:flex-row sm:items-center">
              <label :for="`mod-res-${ticket.ticketId}`" class="sr-only">复核处置说明</label>
              <input
                :id="`mod-res-${ticket.ticketId}`"
                :data-testid="`moderation-input-${ticket.ticketId}`"
                type="text"
                :value="getResolutionDraft(ticket.ticketId)"
                placeholder="输入复核处置说明（留空将填入标准结论）"
                class="h-7 flex-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue,#0a84ff)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue,#0a84ff)]/25"
                @input="handleResolutionInput(ticket.ticketId, $event)"
              />

              <div class="flex flex-wrap items-center gap-2">
                <HButton
                  variant="flat"
                  color="success"
                  size="sm"
                  :data-testid="`moderation-approve-${ticket.ticketId}`"
                  :loading="resolvingTicketId === ticket.ticketId"
                  @click="handleResolveTicket(ticket, 'approved')"
                >
                  <ShieldCheck class="h-3.5 w-3.5" aria-hidden="true" />
                  放行
                </HButton>

                <HButton
                  variant="flat"
                  color="danger"
                  size="sm"
                  :data-testid="`moderation-block-${ticket.ticketId}`"
                  :loading="resolvingTicketId === ticket.ticketId"
                  @click="handleResolveTicket(ticket, 'blocked')"
                >
                  <ShieldOff class="h-3.5 w-3.5" aria-hidden="true" />
                  维持拦截
                </HButton>

                <HButton
                  variant="bordered"
                  color="primary"
                  size="sm"
                  :data-testid="`moderation-resolve-${ticket.ticketId}`"
                  :loading="resolvingTicketId === ticket.ticketId"
                  @click="handleResolveTicket(ticket, 'resolved')"
                >
                  <CheckCircle2 class="h-3.5 w-3.5" aria-hidden="true" />
                  标记已处置
                </HButton>
              </div>
            </div>
          </article>
        </div>
      </div>
    </HCard>
  </div>
</template>
