<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { routerKey } from "vue-router";
import {
  ArrowUpRight,
  ExternalLink,
  KeyRound,
  Loader2,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Terminal,
  X,
} from "lucide-vue-next";

import {
  createConversation,
  streamConversationTurn,
  submitAnswerFeedback,
  submitConsultationTicket,
} from "../api/chat";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";
import type { AnswerId, ConversationId, TurnId } from "../types/domain";
import AssistantMessageCard, { type AssistantMessageState } from "./AssistantMessageCard.vue";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";

type StreamStage =
  | { readonly kind: "idle" }
  | { readonly kind: "tool" }
  | { readonly kind: "retrieving"; readonly evidenceCount: number }
  | { readonly kind: "generating" }
  | { readonly kind: "completed" }
  | { readonly kind: "stopped" }
  | { readonly kind: "error"; readonly message: string };

interface StagePillDisplay {
  readonly label: string;
  readonly color: BadgeColor;
  readonly spinning: boolean;
}

const props = defineProps<{
  onNavigate?: ((path: string) => void) | undefined;
}>();

const palette = useCommandPalette();
const auth = useAuthStore();
const router = inject(routerKey, null);

const useTongjiCli = ref(true);
const conversationId = ref<ConversationId | null>(null);
const messages = ref<readonly AssistantMessageState[]>([]);
const activeController = ref<AbortController | null>(null);
const streamStage = ref<StreamStage>({ kind: "idle" });
const noticeBanner = ref<string | null>(null);
const inputRef = ref<HTMLTextAreaElement | null>(null);
let teardownShortcut: (() => void) | null = null;

const isStreaming = computed(() => activeController.value !== null);

const stagePill = computed<StagePillDisplay | null>(() => {
  const stage = streamStage.value;
  switch (stage.kind) {
    case "idle":
      return null;
    case "tool":
      return { label: "正在调用 tongji-cli...", color: "primary", spinning: true };
    case "retrieving":
      return {
        label:
          stage.evidenceCount > 0
            ? `检索校内知识库...（${stage.evidenceCount} 条）`
            : "检索校内知识库...",
        color: "secondary",
        spinning: true,
      };
    case "generating":
      return { label: "生成回答...", color: "primary", spinning: true };
    case "completed":
      return { label: "回答已核验", color: "success", spinning: false };
    case "stopped":
      return { label: "已停止生成", color: "default", spinning: false };
    case "error":
      return { label: "提问未完成", color: "danger", spinning: false };
    default: {
      const _exhaustive: never = stage;
      return _exhaustive;
    }
  }
});

const fullChatHref = computed(() => {
  const draft = palette.quickAskDraft.value.trim();
  if (draft.length > 0) {
    return `/chat?q=${encodeURIComponent(draft)}`;
  }
  return "/chat";
});

const quickSuggestions = [
  "今天有什么课和截止作业？",
  "嘉定到四平下一班校车几点？",
  "现在图书馆和校医院开放时间？",
] as const;

watch(
  () => auth.authVersion.value,
  () => {
    conversationId.value = null;
  },
);

watch(
  () => palette.isQuickAskOpen.value,
  async (open) => {
    if (open) {
      noticeBanner.value = null;
      await nextTick();
      inputRef.value?.focus();
    }
  },
);

function updateMessage(
  localId: string,
  updater: (prev: AssistantMessageState) => AssistantMessageState,
): void {
  messages.value = messages.value.map((item) =>
    item.localId === localId ? updater(item) : item,
  );
}

function stopStreaming(): void {
  if (activeController.value !== null) {
    activeController.value.abort();
    activeController.value = null;
  }
}

function handleOpenAuth(): void {
  auth.openAuthModal();
}

function handleOpenFullChat(): void {
  const draft = palette.quickAskDraft.value.trim();
  const targetHref = fullChatHref.value;
  palette.closeQuickAsk();
  if (props.onNavigate !== undefined) {
    props.onNavigate(targetHref);
    return;
  }
  if (router !== null) {
    if (draft.length > 0) {
      void router.push({ path: "/chat", query: { q: draft } });
    } else {
      void router.push("/chat");
    }
  }
}

function applySuggestion(question: string): void {
  palette.quickAskDraft.value = question;
  void nextTick(() => {
    inputRef.value?.focus();
  });
}

async function sendQuickAsk(): Promise<void> {
  const question = palette.quickAskDraft.value.trim();
  if (question.length === 0 || isStreaming.value) {
    return;
  }

  if (!auth.isAuthenticated.value) {
    auth.openAuthModal();
    return;
  }

  palette.recordQuery(question);
  palette.quickAskDraft.value = "";
  noticeBanner.value = null;

  const localId = `quick-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const initialMsg: AssistantMessageState = {
    localId,
    question,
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
  messages.value = [...messages.value, initialMsg];

  const controller = new AbortController();
  activeController.value = controller;
  streamStage.value = useTongjiCli.value
    ? { kind: "tool" }
    : { kind: "retrieving", evidenceCount: 0 };

  try {
    let activeConvId = conversationId.value;
    if (activeConvId === null) {
      const created = await createConversation(null, { signal: controller.signal });
      if (!created.ok) {
        streamStage.value = { kind: "error", message: created.reason };
        updateMessage(localId, (prev) => ({
          ...prev,
          streaming: false,
          errorMessage: created.reason,
        }));
        return;
      }
      activeConvId = created.value.conversationId;
      conversationId.value = activeConvId;
    }

    const result = await streamConversationTurn(
      {
        conversationId: activeConvId,
        question,
        useTongjiCli: useTongjiCli.value,
        onEvent: (event) => {
          switch (event.type) {
            case "turn.started":
              streamStage.value = useTongjiCli.value
                ? { kind: "tool" }
                : { kind: "retrieving", evidenceCount: 0 };
              return;
            case "tool.executed":
              streamStage.value = { kind: "tool" };
              updateMessage(localId, (prev) => ({
                ...prev,
                liveTraces: [...prev.liveTraces, ...event.traces],
              }));
              return;
            case "evidence.retrieved":
              streamStage.value = { kind: "retrieving", evidenceCount: event.count };
              updateMessage(localId, (prev) => ({
                ...prev,
                evidenceCount: event.count,
              }));
              return;
            case "answer.delta":
              streamStage.value = { kind: "generating" };
              updateMessage(localId, (prev) => ({
                ...prev,
                streamText: prev.streamText + event.delta,
              }));
              return;
            case "turn.completed":
              streamStage.value = { kind: "completed" };
              updateMessage(localId, (prev) => ({
                ...prev,
                streaming: false,
                answer: event.answer,
              }));
              return;
            case "turn.error": {
              const errText = `${event.message} (${event.code})`;
              streamStage.value = { kind: "error", message: errText };
              updateMessage(localId, (prev) => ({
                ...prev,
                streaming: false,
                errorMessage: errText,
              }));
              return;
            }
            default: {
              const _exhaustive: never = event;
              return _exhaustive;
            }
          }
        },
      },
      { signal: controller.signal },
    );

    if (!result.ok) {
      streamStage.value = { kind: "error", message: result.reason };
      updateMessage(localId, (prev) => ({
        ...prev,
        streaming: false,
        errorMessage: result.reason,
      }));
    } else {
      updateMessage(localId, (prev) => ({
        ...prev,
        streaming: false,
      }));
    }
  } catch {
    const wasAborted = controller.signal.aborted;
    streamStage.value = wasAborted
      ? { kind: "stopped" }
      : { kind: "error", message: "连接问答流失败，请确认后端服务正常运行。" };
    updateMessage(localId, (prev) => ({
      ...prev,
      streaming: false,
      aborted: wasAborted,
      errorMessage: wasAborted ? null : "连接问答流失败，请确认后端服务正常运行。",
    }));
  } finally {
    if (activeController.value === controller) {
      activeController.value = null;
    }
  }
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  if (!auth.isAuthenticated.value) {
    auth.openAuthModal();
    return;
  }
  try {
    const res = await submitAnswerFeedback(answerId, helpful);
    if (res.ok) {
      messages.value = messages.value.map((item) =>
        item.answer?.answerId === answerId ? { ...item, feedback: helpful } : item,
      );
      noticeBanner.value = helpful ? "已记录「有帮助」反馈。" : "已记录「无帮助」反馈。";
    } else {
      noticeBanner.value = res.reason;
    }
  } catch {
    noticeBanner.value = "提交反馈失败，请稍后重试。";
  }
}

function handleOpenCorrection(_answerId: AnswerId): void {
  noticeBanner.value = "如需提交详细纠错单，请点击下方「在完整对话页打开」继续操作。";
}

async function handleSubmitConsultation(turnId: TurnId, question: string): Promise<void> {
  if (!auth.isAuthenticated.value) {
    auth.openAuthModal();
    return;
  }
  try {
    const res = await submitConsultationTicket(turnId, question);
    if (res.ok) {
      messages.value = messages.value.map((item) =>
        item.answer?.turnId === turnId ? { ...item, consultationSubmitted: true } : item,
      );
      noticeBanner.value = "已创建人工咨询工单，管理员核实后将同步回复。";
    } else {
      noticeBanner.value = res.reason;
    }
  } catch {
    noticeBanner.value = "提交人工咨询工单失败。";
  }
}

function handleTextareaKeydown(event: KeyboardEvent): void {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void sendQuickAsk();
  }
}

onMounted(() => {
  teardownShortcut = palette.installGlobalShortcut();
  if (palette.isQuickAskOpen.value) {
    void nextTick(() => {
      inputRef.value?.focus();
    });
  }
});

onUnmounted(() => {
  stopStreaming();
  if (teardownShortcut !== null) {
    teardownShortcut();
    teardownShortcut = null;
  }
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="palette.isQuickAskOpen.value"
      class="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="同济 AI 快捷提问抽屉"
      data-testid="quick-ask-drawer"
    >
      <!-- Backdrop -->
      <div
        class="fixed inset-0 bg-black/50 backdrop-blur-[2px] transition-opacity"
        aria-hidden="true"
        data-testid="quick-ask-backdrop"
        @click="palette.closeQuickAsk()"
      />

      <!-- Slide-over Drawer Panel -->
      <aside
        class="relative z-10 flex h-full w-full max-w-lg flex-col border-l border-[var(--hud-border)] bg-[var(--hud-panel)]/95 text-[var(--hud-ink)] shadow-[var(--hud-shadow-panel)] backdrop-blur-xl"
      >
        <!-- Header -->
        <div class="flex items-start justify-between gap-3 border-b border-[var(--hud-hairline)] px-5 py-3.5">
          <div class="flex items-center gap-3 min-w-0">
            <div
              class="flex h-8 w-8 shrink-0 items-center justify-center rounded-[8px] bg-[var(--hud-blue)] text-white"
            >
              <Sparkles class="h-4 w-4" aria-hidden="true" />
            </div>
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h2 class="truncate text-[14px] font-semibold tracking-tight text-[var(--hud-ink)]">
                  AI 助手快捷提问
                </h2>
                <HBadge color="primary" size="sm">实时核验</HBadge>
              </div>
              <p class="mt-0.5 truncate text-[11.5px] text-[var(--hud-dim)]">
                有依据才作答 · 支持 tongji-cli 与校内知识库双源核对
              </p>
            </div>
          </div>

          <div class="flex shrink-0 items-center gap-1.5">
            <kbd
              class="hidden rounded-[5px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-dim)] sm:inline-block"
            >
              Esc
            </kbd>
            <button
              type="button"
              aria-label="关闭快捷提问抽屉"
              data-testid="quick-ask-close-btn"
              class="rounded-[6px] p-1.5 text-[var(--hud-dim)] transition-colors hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40 cursor-pointer"
              @click="palette.closeQuickAsk()"
            >
              <X class="h-4 w-4" />
            </button>
          </div>
        </div>

        <!-- Context Banner + Live Stage Pill -->
        <div
          class="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--hud-hairline)] bg-[var(--hud-sidebar)] px-5 py-2"
        >
          <div
            class="inline-flex min-w-0 items-center gap-1.5 text-[11.5px] font-medium text-[var(--hud-dim)]"
            data-testid="quick-ask-context-banner"
          >
            <span class="h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--hud-blue)]" aria-hidden="true" />
            <span class="truncate">{{ palette.quickAskContextLabel.value }}</span>
          </div>

          <div
            v-if="stagePill !== null"
            role="status"
            aria-live="polite"
            data-testid="quick-ask-stage-pill"
          >
            <HBadge :color="stagePill.color" size="sm" :dot="!stagePill.spinning">
              <Loader2
                v-if="stagePill.spinning"
                class="h-3 w-3 animate-spin"
                aria-hidden="true"
              />
              <span>{{ stagePill.label }}</span>
            </HBadge>
          </div>
        </div>

        <!-- Main Body -->
        <div class="flex-1 overflow-y-auto bg-[var(--hud-bg)] px-5 py-4 space-y-4">
          <!-- Unauthenticated Guard Card -->
          <div
            v-if="!auth.isAuthenticated.value"
            data-testid="quick-ask-auth-guard"
            class="rounded-[10px] border border-[var(--hud-blue)]/35 bg-[var(--hud-card)] p-4 space-y-3"
          >
            <div class="flex items-start gap-3">
              <div
                class="flex h-9 w-9 shrink-0 items-center justify-center rounded-[8px] bg-[var(--hud-blue)]/15 text-[var(--hud-blue)]"
              >
                <ShieldCheck class="h-4.5 w-4.5" aria-hidden="true" />
              </div>
              <div class="min-w-0 space-y-1">
                <p class="text-[13px] font-semibold text-[var(--hud-ink)]">
                  请先完成同济统一身份认证
                </p>
                <p class="text-xs leading-relaxed text-[var(--hud-dim)]">
                  快捷提问需要建立校园安全会话，以便只读查询您的课表作业并保存问答核验记录。当前不会发送未授权请求。
                </p>
              </div>
            </div>

            <HButton
              variant="solid"
              color="primary"
              size="md"
              full-width
              data-testid="quick-ask-signin-btn"
              @click="handleOpenAuth"
            >
              <KeyRound class="h-4 w-4" aria-hidden="true" />
              同济统一身份认证登录
            </HButton>
          </div>

          <!-- Inline Status Toast -->
          <div
            v-if="noticeBanner"
            role="status"
            class="rounded-[8px] border border-[var(--hud-ok)]/35 bg-[var(--hud-ok)]/12 px-3.5 py-2 text-xs text-[var(--hud-ok)]"
          >
            {{ noticeBanner }}
          </div>

          <!-- Empty State Hints -->
          <div
            v-if="messages.length === 0"
            class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-card)] p-4 space-y-2.5"
          >
            <p class="text-xs font-semibold text-[var(--hud-ink)]">快捷提问示例</p>
            <p class="text-xs leading-relaxed text-[var(--hud-dim)]">
              可直接发送下方预填问题，或点击常见校园场景一键填入。每条结论均附原文出处或实时工具记录。
            </p>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="sample in quickSuggestions"
                :key="sample"
                type="button"
                class="rounded-full border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-1 text-xs text-[var(--hud-ink)] transition-colors hover:border-[var(--hud-blue)]/50 hover:bg-[var(--hud-blue)]/14 hover:text-[var(--hud-blue)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40 cursor-pointer"
                @click="applySuggestion(sample)"
              >
                {{ sample }}
              </button>
            </div>
          </div>

          <!-- Answer Messages -->
          <div v-else class="space-y-4">
            <AssistantMessageCard
              v-for="msg in messages"
              :key="msg.localId"
              :message="msg"
              @feedback="handleFeedback"
              @open-correction="handleOpenCorrection"
              @submit-consultation="handleSubmitConsultation"
            />
          </div>
        </div>

        <!-- Composer Footer -->
        <div class="border-t border-[var(--hud-hairline)] bg-[var(--hud-sidebar)] px-5 py-3.5 space-y-2.5">
          <!-- tongji-cli Toggle Switch -->
          <div class="flex items-center justify-between gap-2">
            <button
              type="button"
              role="switch"
              :aria-checked="useTongjiCli"
              data-testid="quick-ask-tongji-cli-toggle"
              :class="[
                'inline-flex items-center gap-2 rounded-[7px] border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40',
                useTongjiCli
                  ? 'border-[var(--hud-blue)]/40 bg-[var(--hud-blue)]/14 text-[var(--hud-ink)]'
                  : 'border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-dim)]',
              ]"
              @click="useTongjiCli = !useTongjiCli"
            >
              <Terminal class="h-3.5 w-3.5 text-[var(--hud-blue)]" aria-hidden="true" />
              <span>联动 tongji-cli 实时工具</span>
              <span
                :class="[
                  'inline-flex h-4 w-7 items-center rounded-full p-0.5 transition-colors',
                  useTongjiCli ? 'bg-[var(--hud-blue)]' : 'bg-[var(--hud-muted)]/50',
                ]"
              >
                <span
                  :class="[
                    'h-3 w-3 rounded-full bg-white shadow-xs transition-transform',
                    useTongjiCli ? 'translate-x-3' : 'translate-x-0',
                  ]"
                />
              </span>
            </button>

            <a
              :href="fullChatHref"
              data-testid="quick-ask-full-chat-link"
              class="inline-flex items-center gap-1 rounded-[6px] px-2 py-1 text-xs font-medium text-[var(--hud-blue)] transition-colors hover:bg-[var(--hud-blue)]/12 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/40"
              @click.prevent="handleOpenFullChat"
            >
              <span>在完整对话页打开</span>
              <ExternalLink class="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>

          <!-- Question Form -->
          <form class="space-y-2.5" data-testid="quick-ask-form" @submit.prevent="sendQuickAsk">
            <textarea
              ref="inputRef"
              v-model="palette.quickAskDraft.value"
              rows="2"
              maxlength="2000"
              aria-label="输入快捷提问内容"
              data-testid="quick-ask-input"
              placeholder="输入校园问题，按 Enter 发送，Shift+Enter 换行..."
              class="w-full resize-none rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] transition-colors focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
              @keydown="handleTextareaKeydown"
            />

            <div class="flex items-center justify-between gap-2">
              <span class="inline-flex items-center gap-1.5 text-[11px] text-[var(--hud-muted)]">
                <kbd
                  class="rounded-[5px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-dim)]"
                >
                  ↵
                </kbd>
                <span>发送</span>
                <span aria-hidden="true">·</span>
                <kbd
                  class="rounded-[5px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--hud-dim)]"
                >
                  ⌘K
                </kbd>
                <span>指令面板</span>
              </span>

              <HButton
                v-if="isStreaming"
                variant="solid"
                color="danger"
                size="sm"
                data-testid="quick-ask-stop-btn"
                @click="stopStreaming"
              >
                <Square class="h-3.5 w-3.5" aria-hidden="true" />
                停止生成
              </HButton>
              <HButton
                v-else-if="!auth.isAuthenticated.value"
                variant="solid"
                color="primary"
                size="sm"
                data-testid="quick-ask-auth-submit-btn"
                @click="handleOpenAuth"
              >
                <ArrowUpRight class="h-3.5 w-3.5" aria-hidden="true" />
                登录后提问
              </HButton>
              <HButton
                v-else
                type="submit"
                variant="solid"
                color="primary"
                size="sm"
                data-testid="quick-ask-send-btn"
                :disabled="palette.quickAskDraft.value.trim().length === 0"
              >
                <Send class="h-3.5 w-3.5" aria-hidden="true" />
                发送提问
              </HButton>
            </div>
          </form>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
