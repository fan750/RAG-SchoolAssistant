<script setup lang="ts">
import { computed, ref } from "vue";
import {
  AlertTriangle,
  BookOpenCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Flag,
  HelpCircle,
  LifeBuoy,
  Loader2,
  ShieldAlert,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  Users,
} from "lucide-vue-next";

import {
  type AnswerId,
  type CitationSourceStatus,
  type ToolTraceItem,
  type TurnAnswer,
  type TurnId,
  type TurnOutcome,
  formatOutcomeLabel,
} from "../types/domain";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HCard from "./ui/HCard.vue";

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
}>();

const citationsExpanded = ref(true);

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
  <div class="space-y-3">
    <!-- User Question Bubble -->
    <div class="flex justify-end">
      <div
        class="max-w-[85%] rounded-2xl rounded-tr-sm bg-[#006FEE] px-4 py-3 text-sm text-white shadow-sm shadow-blue-500/20"
      >
        <p class="whitespace-pre-wrap leading-relaxed">{{ message.question }}</p>
      </div>
    </div>

    <!-- Assistant Response Card -->
    <HCard>
      <div class="space-y-4">
        <!-- Status & Outcome Header -->
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <HBadge v-if="message.streaming" color="primary" size="sm">
              <Loader2 class="h-3 w-3 animate-spin" />
              <span>正在检索校方依据并核验引用...</span>
            </HBadge>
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
              问答请求未完成
            </HBadge>

            <HBadge
              v-if="message.answer && message.answer.repairCount > 0"
              color="secondary"
              size="sm"
            >
              已自动引用核验修正
            </HBadge>
            <span
              v-if="message.evidenceCount !== null && message.streaming"
              class="text-[11px] text-zinc-400"
            >
              已检索 {{ message.evidenceCount }} 条知识片段
            </span>
          </div>

          <span
            v-if="message.answer?.timingMs?.endToEndMs !== null && message.answer?.timingMs?.endToEndMs !== undefined"
            class="text-[11px] text-zinc-400 tabular-nums"
          >
            {{ message.answer.timingMs.endToEndMs }} ms
          </span>
        </div>

        <!-- Live Tool Traces (tongji-cli vs YourTJ) -->
        <div v-if="mergedTraces.length > 0" class="space-y-2">
          <p class="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
            实时工具调用记录
          </p>
          <div class="flex flex-wrap gap-2">
            <div
              v-for="(trace, idx) in mergedTraces"
              :key="`${trace.toolName}-${idx}`"
              :class="[
                'flex flex-col gap-1 rounded-2xl border px-3.5 py-2.5 text-xs max-w-full',
                trace.sourceKind === 'community_yourtj'
                  ? 'border-amber-200/90 bg-amber-50/70 text-amber-950'
                  : 'border-blue-200/80 bg-blue-50/60 text-blue-950',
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
                <span class="font-semibold">{{ trace.toolName }}</span>
                <HBadge
                  :color="trace.status === 'ok' || trace.status === 'partial' ? 'success' : 'default'"
                  size="sm"
                >
                  {{ trace.status }}
                </HBadge>
              </div>
              <p v-if="trace.summaryText" class="text-xs opacity-90 leading-relaxed">
                {{ trace.summaryText }}
              </p>
              <a
                v-if="trace.officialUrl"
                :href="trace.officialUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 text-[11px] underline opacity-80 hover:opacity-100"
              >
                查看数据来源 <ExternalLink class="h-3 w-3" />
              </a>
            </div>
          </div>
        </div>

        <!-- Error Message -->
        <div
          v-if="message.errorMessage"
          role="alert"
          class="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
        >
          {{ message.errorMessage }}
        </div>

        <!-- PII Warning -->
        <div
          v-if="message.answer?.piiSanitizedWarning"
          class="flex items-center gap-2 rounded-xl border border-violet-200 bg-violet-50/70 px-3.5 py-2 text-xs text-violet-900"
        >
          <ShieldAlert class="h-4 w-4 shrink-0 text-violet-600" />
          <span>检测到提问中包含学工号、手机号或证件等敏感信息，系统已自动脱敏处理后再入库检索。</span>
        </div>

        <!-- Streamed / Synthesized Answer Body -->
        <div
          v-if="displayAnswerText"
          class="rounded-2xl bg-zinc-50/80 border border-zinc-200/70 px-4 py-3.5 text-sm leading-relaxed text-zinc-800 whitespace-pre-wrap"
        >
          {{ displayAnswerText }}
        </div>

        <!-- Structured Confirmed Facts -->
        <div
          v-if="
            message.answer &&
            (message.answer.outcome.resultType === 'complete' ||
              message.answer.outcome.resultType === 'partial_missing' ||
              message.answer.outcome.resultType === 'partial_pending_change') &&
            message.answer.outcome.confirmedFacts.length > 0
          "
          class="space-y-2"
        >
          <p class="text-xs font-semibold text-zinc-700">已核实结论</p>
          <ul class="space-y-1.5">
            <li
              v-for="(fact, idx) in message.answer.outcome.confirmedFacts"
              :key="`${fact.factKey}-${idx}`"
              class="flex items-start gap-2 rounded-xl border border-emerald-200/70 bg-emerald-50/40 px-3.5 py-2.5 text-xs text-zinc-800"
            >
              <CheckCircle2 class="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
              <span class="leading-relaxed">{{ fact.statement }}</span>
            </li>
          </ul>
        </div>

        <!-- Unconfirmed Items -->
        <div
          v-if="
            message.answer &&
            (message.answer.outcome.resultType === 'partial_missing' ||
              message.answer.outcome.resultType === 'partial_pending_change') &&
            message.answer.outcome.unconfirmedItems.length > 0
          "
          class="rounded-xl border border-zinc-200 bg-zinc-50 px-3.5 py-2.5 text-xs text-zinc-600"
        >
          <span class="font-semibold text-zinc-800">以下事项暂未查到有效依据：</span>
          {{ message.answer.outcome.unconfirmedItems.join("、") }}
        </div>

        <!-- Amber BR-09 Pending Notices Banner -->
        <div
          v-if="
            message.answer &&
            (message.answer.outcome.resultType === 'partial_pending_change' ||
              message.answer.outcome.resultType === 'pending_only') &&
            message.answer.outcome.pendingNotices.length > 0
          "
          class="space-y-2 rounded-2xl border border-amber-300/80 bg-amber-50 px-4 py-3.5"
        >
          <div class="flex items-center gap-2 text-xs font-semibold text-amber-900">
            <AlertTriangle class="h-4 w-4 text-amber-600" />
            <span>公告存在待审变更（BR-09 防误导保护）</span>
          </div>
          <ul class="space-y-1.5 text-xs text-amber-900">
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
                class="inline-flex items-center gap-1 font-medium text-amber-800 underline"
              >
                核对原公告 <ExternalLink class="h-3 w-3" />
              </a>
            </li>
          </ul>
        </div>

        <!-- Refused Outcome Help & Consultation -->
        <div
          v-if="message.answer && message.answer.outcome.resultType === 'refused'"
          class="rounded-2xl border border-rose-200/80 bg-rose-50/60 p-4 space-y-3"
        >
          <div class="flex items-start gap-2.5">
            <HelpCircle class="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <div class="text-xs text-rose-900 space-y-1">
              <p class="font-semibold">当前知识库与实时校务工具均未查到足够依据</p>
              <p class="text-rose-800/80">
                为防止误导，系统拒绝猜测具体时间、地点或规则。请通过官方求助通道核实或发起人工咨询工单。
              </p>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <a
              :href="message.answer.outcome.helpEntryUrl"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-flex items-center gap-1.5 rounded-xl bg-white border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50"
            >
              前往官方求助入口 <ExternalLink class="h-3.5 w-3.5" />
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

        <!-- Collapsible Citations Drawer -->
        <div v-if="message.answer && message.answer.citations.length > 0" class="pt-1">
          <button
            type="button"
            class="flex w-full items-center justify-between rounded-xl border border-zinc-200/80 bg-zinc-50/70 px-3.5 py-2 text-xs font-medium text-zinc-700 hover:bg-zinc-100/80 transition-colors cursor-pointer"
            @click="citationsExpanded = !citationsExpanded"
          >
            <span class="inline-flex items-center gap-1.5">
              <BookOpenCheck class="h-3.5 w-3.5 text-[#006FEE]" />
              原文引用核对卡片（{{ message.answer.citations.length }} 条依据）
            </span>
            <ChevronUp v-if="citationsExpanded" class="h-4 w-4 text-zinc-400" />
            <ChevronDown v-else class="h-4 w-4 text-zinc-400" />
          </button>

          <div v-if="citationsExpanded" class="mt-2.5 grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <div
              v-for="(cit, idx) in message.answer.citations"
              :key="`${cit.chunkId}-${idx}`"
              class="rounded-2xl border border-zinc-200/80 bg-white p-3.5 text-xs space-y-2"
            >
              <div class="flex flex-wrap items-start justify-between gap-1.5">
                <p class="font-semibold text-zinc-900 leading-snug">{{ cit.sourceTitle }}</p>
                <HBadge :color="citationStatusBadge(cit.sourceStatus).color" size="sm">
                  {{ citationStatusBadge(cit.sourceStatus).label }}
                </HBadge>
              </div>
              <p
                class="rounded-xl bg-zinc-50 px-3 py-2 text-zinc-600 leading-relaxed border-l-2 border-[#006FEE]/50"
              >
                “{{ cit.excerpt }}”
              </p>
              <div class="flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-500">
                <span>
                  定位：{{ cit.sourceLocator }}
                  <template v-if="cit.publishedAt">
                    · 发布于 {{ cit.publishedAt.slice(0, 10) }}
                  </template>
                </span>
                <a
                  :href="cit.sourceUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 font-medium text-[#006FEE] hover:underline"
                >
                  查看原文 <ExternalLink class="h-3 w-3" />
                </a>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Feedback & Correction Footer -->
      <template v-if="message.answer" #footer>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-1.5">
            <HButton
              :variant="message.feedback === true ? 'solid' : 'ghost'"
              :color="message.feedback === true ? 'success' : 'default'"
              size="sm"
              @click="emit('feedback', message.answer.answerId, true)"
            >
              <ThumbsUp class="h-3.5 w-3.5" />
              有帮助
            </HButton>
            <HButton
              :variant="message.feedback === false ? 'solid' : 'ghost'"
              :color="message.feedback === false ? 'warning' : 'default'"
              size="sm"
              @click="emit('feedback', message.answer.answerId, false)"
            >
              <ThumbsDown class="h-3.5 w-3.5" />
              无帮助
            </HButton>
          </div>
          <HButton
            variant="ghost"
            color="default"
            size="sm"
            @click="emit('openCorrection', message.answer.answerId)"
          >
            <Flag class="h-3.5 w-3.5" />
            信息纠错
          </HButton>
        </div>
      </template>
    </HCard>
  </div>
</template>
