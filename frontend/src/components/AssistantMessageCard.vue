<script setup lang="ts">
import { computed, ref } from "vue";
import {
  AlertTriangle,
  BookOpenCheck,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  Flag,
  HelpCircle,
  LifeBuoy,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  Users,
} from "lucide-vue-next";

import {
  type AnswerId,
  type CitationSourceStatus,
  type ConfirmedFact,
  type ToolTraceItem,
  type TurnAnswer,
  type TurnId,
  type TurnOutcome,
  formatOutcomeLabel,
} from "../types/domain";
import AssistantProse from "./AssistantProse.vue";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";

export interface AssistantMessageState {
  readonly localId: string;
  readonly question: string;
  readonly streaming: boolean;
  readonly aborted: boolean;
  readonly streamText: string;
  readonly liveTraces: readonly ToolTraceItem[];
  readonly evidenceCount: number | null;
  readonly errorMessage: string | null;
  readonly answer: TurnAnswer | null;
  readonly feedback: boolean | null;
  readonly consultationSubmitted: boolean;
}

const props = defineProps<{
  message: AssistantMessageState;
}>();

const emit = defineEmits<{
  feedback: [answerId: AnswerId, helpful: boolean];
  openCorrection: [answerId: AnswerId];
  submitConsultation: [turnId: TurnId, question: string];
  retry: [question: string];
}>();

const citationsExpanded = ref(true);
const copiedAnswer = ref(false);

const mergedTraces = computed<readonly ToolTraceItem[]>(() => {
  if (props.message.answer && props.message.answer.toolTraces.length > 0) {
    return props.message.answer.toolTraces;
  }
  return props.message.liveTraces;
});

const displayAnswerText = computed(() => {
  if (props.message.streamText.trim().length > 0) {
    return props.message.streamText;
  }
  return props.message.answer?.summaryText ?? "";
});

async function handleCopyAnswer(): Promise<void> {
  const text = displayAnswerText.value.trim();
  if (text.length === 0) return;
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard !== undefined) {
      await navigator.clipboard.writeText(text);
      copiedAnswer.value = true;
      window.setTimeout(() => {
        copiedAnswer.value = false;
      }, 1600);
    }
  } catch {
    // Ignore restricted clipboard contexts.
  }
}

function normalizeCompareText(value: string): string {
  return value
    .replace(/\s+/g, "")
    .replace(/[。，、；：！？“”‘’「」《》（）()[\]【】.,!?;:'"-]/g, "")
    .toLowerCase();
}

function extractConfirmedFacts(outcome: TurnOutcome): readonly ConfirmedFact[] {
  switch (outcome.resultType) {
    case "complete":
    case "partial_missing":
    case "partial_pending_change":
      return outcome.confirmedFacts;
    case "pending_only":
    case "refused":
      return [];
    default: {
      const _exhaustive: never = outcome;
      return _exhaustive;
    }
  }
}

const dedupedConfirmedFacts = computed<readonly ConfirmedFact[]>(() => {
  const answer = props.message.answer;
  if (answer === null) {
    return [];
  }
  const facts = extractConfirmedFacts(answer.outcome);
  if (facts.length === 0) {
    return [];
  }
  const normalizedSummary = normalizeCompareText(displayAnswerText.value);
  if (normalizedSummary.length === 0) {
    return facts;
  }
  return facts.filter((fact) => {
    const normalizedFact = normalizeCompareText(fact.statement);
    return normalizedFact.length > 0 && !normalizedSummary.includes(normalizedFact);
  });
});

function outcomeBadgeColor(outcome: TurnOutcome): BadgeColor {
  switch (outcome.resultType) {
    case "complete":
      return "success";
    case "partial_missing":
      return "primary";
    case "partial_pending_change":
    case "pending_only":
      return "warning";
    case "refused":
      return "danger";
    default: {
      const _exhaustive: never = outcome;
      return _exhaustive;
    }
  }
}

function citationStatusBadge(status: CitationSourceStatus): { label: string; color: BadgeColor } {
  switch (status) {
    case "published":
      return { label: "已核实生效", color: "success" };
    case "pending_change":
      return { label: "变更待核实", color: "warning" };
    case "expired":
      return { label: "已过有效期", color: "default" };
    case "withdrawn":
      return { label: "已下架归档", color: "danger" };
    default: {
      const _exhaustive: never = status;
      return _exhaustive;
    }
  }
}
</script>

<template>
  <article class="space-y-4">
    <!-- User Prompt Bubble (HeroUI Native Accent Pill) -->
    <div class="flex justify-end">
      <div
        class="max-w-[82%] rounded-[22px] rounded-br-[6px] bg-accent px-4 py-2.5 text-[14px] leading-[1.6] text-accent-foreground"
      >
        <p class="whitespace-pre-wrap break-words">{{ message.question }}</p>
      </div>
    </div>

    <!-- Clean Borderless Assistant Column -->
    <div class="flex items-start gap-3">
      <div
        class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent-soft-foreground"
        aria-hidden="true"
      >
        <Sparkles class="h-3.5 w-3.5" />
      </div>

      <div class="min-w-0 flex-1 space-y-3">
        <!-- Quiet Status & Outcome Row -->
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-1.5">
            <span
              v-if="message.streaming"
              class="chip chip--accent chip--soft chip--sm !px-2.5 !py-0.5 gap-1.5"
            >
              <span class="inline-flex items-center gap-0.5" aria-hidden="true">
                <span class="h-1.5 w-1.5 rounded-full bg-accent animate-pulse" />
                <span class="h-1.5 w-1.5 rounded-full bg-accent animate-pulse [animation-delay:150ms]" />
                <span class="h-1.5 w-1.5 rounded-full bg-accent animate-pulse [animation-delay:300ms]" />
              </span>
              <span>正在检索校方依据并核验...</span>
            </span>

            <HBadge
              v-else-if="message.answer"
              :color="outcomeBadgeColor(message.answer.outcome)"
              size="sm"
              dot
            >
              {{ formatOutcomeLabel(message.answer.outcome) }}
            </HBadge>
            <HBadge v-else-if="message.aborted" color="default" size="sm">
              已停止生成
            </HBadge>
            <HBadge v-else-if="message.errorMessage" color="danger" size="sm">
              请求未完成
            </HBadge>

            <HBadge
              v-if="message.answer && message.answer.repairCount > 0"
              color="secondary"
              size="sm"
            >
              已核验修正
            </HBadge>

            <span
              v-if="message.evidenceCount !== null && message.streaming"
              class="text-[11.5px] text-muted hud-tabular"
            >
              已检索 {{ message.evidenceCount }} 条片段
            </span>
          </div>

          <span
            v-if="
              message.answer?.timingMs?.endToEndMs !== null &&
              message.answer?.timingMs?.endToEndMs !== undefined
            "
            class="font-mono text-[11px] text-muted hud-tabular"
          >
            {{ message.answer.timingMs.endToEndMs }} ms
          </span>
        </div>

        <!-- Compact HeroUI Tool Trace Pills -->
        <div v-if="mergedTraces.length > 0" class="flex flex-wrap gap-2">
          <div
            v-for="(trace, idx) in mergedTraces"
            :key="`${trace.toolName}-${idx}`"
            :class="[
              'flex flex-col gap-1 rounded-2xl px-3 py-2 text-xs max-w-full',
              trace.sourceKind === 'community_yourtj'
                ? 'bg-warning-soft'
                : 'bg-surface',
            ]"
          >
            <div class="flex flex-wrap items-center gap-1.5">
              <HBadge
                :color="trace.sourceKind === 'community_yourtj' ? 'warning' : 'primary'"
                size="sm"
              >
                <Users v-if="trace.sourceKind === 'community_yourtj'" class="h-3 w-3" />
                <Terminal v-else class="h-3 w-3" />
                <span>
                  {{
                    trace.sourceKind === "community_yourtj"
                      ? "学生社区 · YourTJ"
                      : "校方官方 · tongji-cli"
                  }}
                </span>
              </HBadge>
              <span class="font-mono text-[11.5px] font-medium text-foreground">
                {{ trace.toolName }}
              </span>
              <HBadge
                :color="trace.status === 'ok' || trace.status === 'partial' ? 'success' : 'default'"
                size="sm"
              >
                {{ trace.status }}
              </HBadge>
            </div>
            <p v-if="trace.summaryText" class="text-[12px] text-muted leading-relaxed">
              {{ trace.summaryText }}
            </p>
            <a
              v-if="trace.officialUrl"
              :href="trace.officialUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1 text-[11px] font-medium text-accent-soft-foreground hover:underline"
            >
              查看来源 <ExternalLink class="h-3 w-3" />
            </a>
          </div>
        </div>

        <!-- Error Alert -->
        <div
          v-if="message.errorMessage"
          role="alert"
          class="rounded-2xl bg-danger-soft px-3.5 py-2.5 text-[12.5px] text-danger-soft-foreground"
        >
          {{ message.errorMessage }}
        </div>

        <!-- PII Redaction Notice -->
        <div
          v-if="message.answer?.piiSanitizedWarning"
          class="flex items-center gap-2 rounded-2xl bg-[var(--hud-purple-tint)] px-3.5 py-2 text-xs text-foreground"
        >
          <ShieldAlert class="h-4 w-4 shrink-0 text-[var(--hud-purple-text)]" />
          <span>提问中的个人敏感信息已自动脱敏后再检索。</span>
        </div>

        <!-- Rich Markdown-Rendered Assistant Prose -->
        <AssistantProse v-if="displayAnswerText" :content="displayAnswerText" />

        <!-- Pulsing Skeleton Lines while waiting for first token -->
        <div
          v-else-if="message.streaming"
          class="space-y-2 py-1"
          aria-hidden="true"
        >
          <div class="h-3.5 w-3/4 rounded-full bg-surface animate-pulse" />
          <div class="h-3.5 w-1/2 rounded-full bg-surface animate-pulse [animation-delay:120ms]" />
        </div>

        <!-- Non-Redundant Confirmed Facts -->
        <ul v-if="dedupedConfirmedFacts.length > 0" class="space-y-1.5">
          <li
            v-for="(fact, idx) in dedupedConfirmedFacts"
            :key="`${fact.factKey}-${idx}`"
            class="flex items-start gap-2 rounded-2xl bg-success-soft px-3.5 py-2 text-[12.5px] text-foreground"
          >
            <CheckCircle2 class="mt-0.5 h-3.5 w-3.5 shrink-0 text-success" />
            <span class="leading-relaxed">{{ fact.statement }}</span>
          </li>
        </ul>

        <!-- Unconfirmed Items -->
        <div
          v-if="
            message.answer &&
            (message.answer.outcome.resultType === 'partial_missing' ||
              message.answer.outcome.resultType === 'partial_pending_change') &&
            message.answer.outcome.unconfirmedItems.length > 0
          "
          class="rounded-2xl bg-surface px-3.5 py-2.5 text-[12.5px] text-muted"
        >
          <span class="font-medium text-foreground">暂未查到有效依据：</span>
          {{ message.answer.outcome.unconfirmedItems.join("、") }}
        </div>

        <!-- Pending Change Warning -->
        <div
          v-if="
            message.answer &&
            (message.answer.outcome.resultType === 'partial_pending_change' ||
              message.answer.outcome.resultType === 'pending_only') &&
            message.answer.outcome.pendingNotices.length > 0
          "
          class="space-y-1.5 rounded-2xl bg-warning-soft px-4 py-3"
        >
          <div class="flex items-center gap-2 text-xs font-semibold text-warning-soft-foreground">
            <AlertTriangle class="h-4 w-4 shrink-0" />
            <span>公告存在待审变更，请以原公告为准</span>
          </div>
          <ul class="space-y-1 text-xs text-foreground">
            <li
              v-for="(notice, idx) in message.answer.outcome.pendingNotices"
              :key="`${notice.field}-${idx}`"
              class="flex flex-wrap items-center justify-between gap-2"
            >
              <span>{{ notice.notice }}</span>
              <a
                :href="notice.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 font-medium text-warning-soft-foreground hover:underline"
              >
                核对原公告 <ExternalLink class="h-3 w-3" />
              </a>
            </li>
          </ul>
        </div>

        <!-- Refused Outcome Actions -->
        <div
          v-if="message.answer && message.answer.outcome.resultType === 'refused'"
          class="rounded-2xl bg-danger-soft p-4 space-y-2.5"
        >
          <div class="flex items-start gap-2.5">
            <HelpCircle class="mt-0.5 h-4 w-4 shrink-0 text-danger-soft-foreground" />
            <div class="text-xs space-y-1">
              <p class="font-semibold text-foreground">当前知识库与实时校务工具均未查到足够依据</p>
              <p class="text-muted">
                为防止误导，助手不会猜测时间、地点或规则，请前往官方渠道核实或提交人工咨询。
              </p>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <a
              :href="message.answer.outcome.helpEntryUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="button button--tertiary button--sm !h-7 !rounded-full !px-3 !text-xs"
            >
              前往官方求助入口 <ExternalLink class="h-3 w-3" />
            </a>
            <HButton
              variant="solid"
              color="danger"
              size="sm"
              :disabled="message.consultationSubmitted"
              @click="emit('submitConsultation', message.answer.turnId, message.question)"
            >
              <LifeBuoy class="h-3.5 w-3.5" />
              {{ message.consultationSubmitted ? "已提交人工咨询工单" : "转人工咨询工单" }}
            </HButton>
          </div>
        </div>

        <!-- Clean HeroUI Citation Strip -->
        <div v-if="message.answer && message.answer.citations.length > 0" class="pt-0.5 space-y-2">
          <button
            type="button"
            :aria-expanded="citationsExpanded"
            class="button button--tertiary button--sm !h-7 !rounded-full !px-3 !text-xs text-muted hover:text-foreground"
            @click="citationsExpanded = !citationsExpanded"
          >
            <BookOpenCheck class="h-3.5 w-3.5 text-accent" />
            <span>原文依据 · {{ message.answer.citations.length }} 条</span>
            <ChevronUp v-if="citationsExpanded" class="h-3.5 w-3.5" />
            <ChevronDown v-else class="h-3.5 w-3.5" />
          </button>

          <div v-if="citationsExpanded" class="grid grid-cols-1 gap-2 md:grid-cols-2">
            <div
              v-for="(cit, idx) in message.answer.citations"
              :key="`${cit.chunkId}-${idx}`"
              class="rounded-2xl bg-surface p-3.5 text-xs space-y-2"
            >
              <div class="flex flex-wrap items-start justify-between gap-1.5">
                <p class="font-semibold text-foreground leading-snug">{{ cit.sourceTitle }}</p>
                <HBadge :color="citationStatusBadge(cit.sourceStatus).color" size="sm">
                  {{ citationStatusBadge(cit.sourceStatus).label }}
                </HBadge>
              </div>
              <p class="rounded-xl bg-surface-secondary px-3 py-2 text-muted leading-relaxed">
                “{{ cit.excerpt }}”
              </p>
              <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted">
                <span>
                  定位：{{ cit.sourceLocator }}
                  <template v-if="cit.publishedAt">
                    · {{ cit.publishedAt.slice(0, 10) }}
                  </template>
                </span>
                <a
                  :href="cit.sourceUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 font-medium text-accent-soft-foreground hover:underline"
                >
                  查看原文 <ExternalLink class="h-3 w-3" />
                </a>
              </div>
            </div>
          </div>
        </div>

        <!-- Quiet Inline Action Bar (Copy, Retry, Helpful/Unhelpful, Correction) -->
        <div
          v-if="!message.streaming && (message.answer || displayAnswerText)"
          class="flex flex-wrap items-center gap-1 pt-0.5"
        >
          <button
            v-if="displayAnswerText"
            type="button"
            data-testid="copy-answer-btn"
            class="button button--ghost button--sm !h-7 !rounded-full !px-2.5 !text-[11.5px] text-muted hover:text-foreground"
            @click="handleCopyAnswer()"
          >
            <Check v-if="copiedAnswer" class="h-3.5 w-3.5 text-success" />
            <Copy v-else class="h-3.5 w-3.5" />
            <span>{{ copiedAnswer ? "已复制" : "复制" }}</span>
          </button>

          <button
            type="button"
            data-testid="retry-answer-btn"
            class="button button--ghost button--sm !h-7 !rounded-full !px-2.5 !text-[11.5px] text-muted hover:text-foreground"
            @click="emit('retry', message.question)"
          >
            <RotateCcw class="h-3.5 w-3.5" />
            <span>重试</span>
          </button>

          <template v-if="message.answer">
            <HButton
              :variant="message.feedback === true ? 'flat' : 'ghost'"
              :color="message.feedback === true ? 'success' : 'default'"
              size="sm"
              @click="emit('feedback', message.answer.answerId, true)"
            >
              <ThumbsUp class="h-3.5 w-3.5" />
              有帮助
            </HButton>
            <HButton
              :variant="message.feedback === false ? 'flat' : 'ghost'"
              :color="message.feedback === false ? 'warning' : 'default'"
              size="sm"
              @click="emit('feedback', message.answer.answerId, false)"
            >
              <ThumbsDown class="h-3.5 w-3.5" />
              无帮助
            </HButton>
            <HButton
              variant="ghost"
              color="default"
              size="sm"
              @click="emit('openCorrection', message.answer.answerId)"
            >
              <Flag class="h-3.5 w-3.5" />
              信息纠错
            </HButton>
          </template>
        </div>
      </div>
    </div>
  </article>
</template>
