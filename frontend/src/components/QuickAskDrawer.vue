<script setup lang="ts">
import { computed, inject, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { routerKey } from "vue-router";

import { createConversation } from "../api/chat";
import {
  createInitialAssistantMessage,
  useAssistantTurnRunner,
} from "../composables/useAssistantTurnRunner";
import { commandShortcutLabel } from "../composables/useHudTheme";
import { useAuthStore } from "../composables/useAuthStore";
import { useCommandPalette } from "../composables/useCommandPalette";
import { captureActiveElement, restoreFocusSafely } from "../composables/useSlidingIndicator";
import type { AnswerId, ConversationId, TurnId } from "../types/domain";
import MagpieIcon from "./ui/MagpieIcon.vue";
import AssistantMessageCard, { type AssistantMessageState } from "./AssistantMessageCard.vue";
import HBadge, { type BadgeColor } from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";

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
const runner = useAssistantTurnRunner();
const { streamStage, isStreaming, stopStreaming } = runner;
const noticeBanner = ref<string | null>(null);
const inputRef = ref<HTMLTextAreaElement | null>(null);
let teardownShortcut: (() => void) | null = null;
let previousFocusedEl: HTMLElement | null = null;

const stagePill = computed<StagePillDisplay | null>(() => {
  if (!messages.value.length) return null;
  const stage = streamStage.value;
  switch (stage.kind) {
    case "idle":
      return null;
    case "tool":
      return { label: "查询校园数据…", color: "primary", spinning: true };
    case "retrieving":
      return {
        label:
          stage.evidenceCount > 0
            ? `核对校内资料…（${stage.evidenceCount} 条）`
            : "核对校内资料…",
        color: "secondary",
        spinning: true,
      };
    case "generating":
      return { label: "整理回答…", color: "primary", spinning: true };
    case "completed":
      return null;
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
  const params = new URLSearchParams();
  if (conversationId.value) params.set("conversation", conversationId.value);
  const draft = palette.quickAskDraft.value.trim();
  if (draft) params.set("draft", draft);
  return params.size ? `/chat?${params}` : "/chat";
});

const quickSuggestions = [
  "今天有什么课和截止作业？",
  "嘉定到四平下一班校车几点？",
  "现在图书馆和校医院开放时间？",
] as const;

function startNewQuestion(): void {
  stopStreaming();
  conversationId.value = null;
  messages.value = [];
  noticeBanner.value = null;
}

watch(auth.isAuthenticated, (loggedIn) => {
  if (!loggedIn) {
    startNewQuestion();
    palette.quickAskDraft.value = "";
    palette.clearRecentQueries();
  }
});

watch(
  () => palette.isQuickAskOpen.value,
  async (open, wasOpen) => {
    if (open) {
      previousFocusedEl = captureActiveElement();
      startNewQuestion();
      await nextTick();
      inputRef.value?.focus();
    } else if (wasOpen) {
      restoreFocusSafely(previousFocusedEl);
      previousFocusedEl = null;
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

function handleOpenAuth(): void {
  void auth.loginOrManage();
}

function handleOpenFullChat(): void {
  const targetHref = fullChatHref.value;
  palette.closeQuickAsk();
  if (props.onNavigate) props.onNavigate(targetHref);
  else if (router) void router.push(targetHref);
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
    void auth.loginOrManage();
    return;
  }

  palette.recordQuery(question);
  palette.quickAskDraft.value = "";
  noticeBanner.value = null;

  const localId = `quick-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  messages.value = [...messages.value, createInitialAssistantMessage(localId, question)];

  await runner.executeTurn({
    resolveConversationId: async (signal) => {
      if (conversationId.value !== null) return { ok: true, id: conversationId.value };
      const created = await createConversation(null, { signal });
      if (!created.ok) return created;
      conversationId.value = created.value.conversationId;
      return { ok: true, id: created.value.conversationId };
    },
    question,
    useTongjiCli: useTongjiCli.value,
    onUpdate: (updater) => updateMessage(localId, updater),
  });
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  if (!auth.isAuthenticated.value) {
    void auth.loginOrManage();
    return;
  }
  await runner.sendFeedback(
    answerId,
    helpful,
    () => {
      messages.value = messages.value.map((item) =>
        item.answer?.answerId === answerId ? { ...item, feedback: helpful } : item,
      );
    },
    (msg) => {
      noticeBanner.value = msg;
    },
  );
}

function handleOpenCorrection(answerId: AnswerId): void {
  if (!conversationId.value) return;
  const path = `/chat?conversation=${conversationId.value}&correct=${answerId}`;
  palette.closeQuickAsk();
  if (props.onNavigate) props.onNavigate(path);
  else if (router) void router.push(path);
}

async function handleSubmitConsultation(turnId: TurnId, question: string): Promise<void> {
  if (!auth.isAuthenticated.value) {
    void auth.loginOrManage();
    return;
  }
  await runner.sendConsultation(
    turnId,
    question,
    () => {
      messages.value = messages.value.map((item) =>
        item.answer?.turnId === turnId ? { ...item, consultationSubmitted: true } : item,
      );
    },
    (msg) => {
      noticeBanner.value = msg;
    },
    "已创建人工咨询工单，管理员核实后将同步回复。",
  );
}

function handleTextareaKeydown(event: KeyboardEvent): void {
  if (event.isComposing || event.keyCode === 229) return;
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
    <Transition name="hud-drawer-right">
      <div
        v-if="palette.isQuickAskOpen.value"
        class="fixed inset-0 z-40 flex justify-end"
        role="dialog"
        aria-modal="true"
        aria-label="同济 AI 快捷提问抽屉"
        data-testid="quick-ask-drawer"
      >
        <!-- Backdrop -->
        <div
          class="fixed inset-0 bg-black/50 backdrop-blur-[2px]"
          aria-hidden="true"
          data-testid="quick-ask-backdrop"
          @click="palette.closeQuickAsk()"
        />

        <!-- Slide-over Drawer Panel -->
        <aside
          data-hud-drawer-panel
          class="relative z-10 flex h-full w-full max-w-lg flex-col bg-[var(--hud-panel)] text-[var(--hud-ink)] shadow-[var(--hud-shadow-panel)] backdrop-blur-xl"
        >
          <header class="flex items-center gap-3 px-5 py-4">
            <h2 class="min-w-0 flex-1 truncate text-sm font-semibold" data-testid="quick-ask-context-banner">
              {{ palette.quickAskContextLabel.value }}
            </h2>
            <a v-if="!isStreaming || streamStage.kind === 'completed'" :href="fullChatHref" data-testid="quick-ask-full-chat-link"
              class="inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs text-muted hover:bg-default hover:text-foreground"
              @click.prevent="handleOpenFullChat">
              <span>完整对话</span><MagpieIcon name="open" :size="12" />
            </a>
            <button type="button" aria-label="关闭快捷提问抽屉" data-testid="quick-ask-close-btn"
              class="button button--ghost button--icon-only button--sm !h-7 !w-7 !rounded-full text-muted hover:text-foreground cursor-pointer"
              @click="palette.closeQuickAsk()">
              <MagpieIcon name="close" :size="14" />
            </button>
          </header>
          <div
            v-if="stagePill !== null"
            role="status"
            aria-live="polite"
            class="px-5 pb-2"
            data-testid="quick-ask-stage-pill"
          >
            <HBadge :color="stagePill.color" size="sm" :dot="!stagePill.spinning">
              <MagpieIcon
                v-if="stagePill.spinning"
                name="spin"
                :size="11"
                class="animate-spin"
              />
              <span>{{ stagePill.label }}</span>
            </HBadge>
          </div>

        <!-- Main Body -->
        <div :class="['overflow-y-auto px-5 space-y-4', messages.length ? 'flex-1 py-4' : 'order-last']">
          <!-- Inline Status Toast -->
          <div
            v-if="noticeBanner"
            role="status"
            class="rounded-[8px] bg-[var(--hud-ok)]/12 px-3.5 py-2 text-xs text-[var(--hud-ok)]"
          >
            {{ noticeBanner }}
          </div>

          <div v-if="messages.length === 0 && !palette.quickAskDraft.value" class="space-y-1 pt-3">
            <button v-for="sample in quickSuggestions" :key="sample" type="button"
              class="flex cursor-pointer items-center gap-2.5 rounded-xl px-2.5 py-2.5 text-left text-[13px] text-muted hover:bg-surface hover:text-foreground"
              @click="applySuggestion(sample)">
              <MagpieIcon name="search" :size="13" /> {{ sample }}
            </button>
          </div>

          <!-- Answer Messages -->
          <div v-else-if="messages.length" class="space-y-4">
            <AssistantMessageCard
              v-for="msg in messages"
              :key="msg.localId"
              :message="msg"
              @feedback="handleFeedback"
              @open-correction="handleOpenCorrection"
              @submit-consultation="handleSubmitConsultation"
              @retry="applySuggestion"
            />
          </div>
        </div>

        <div class="p-4">
          <!-- Question Form -->
          <form class="rounded-[18px] bg-surface-secondary p-3 space-y-1.5" data-testid="quick-ask-form" @submit.prevent="sendQuickAsk">
            <textarea
              ref="inputRef"
              v-model="palette.quickAskDraft.value"
              rows="2"
              maxlength="2000"
              aria-label="输入快捷提问内容"
              data-testid="quick-ask-input"
              :placeholder="messages.length ? '继续追问…' : '查校园信息…'"
              class="w-full resize-none rounded-[8px] bg-transparent px-1.5 py-1.5 text-[14px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] transition-colors focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
              @keydown="handleTextareaKeydown"
            />

            <div class="flex items-center justify-between gap-2">
              <button type="button" role="switch" :aria-checked="useTongjiCli"
                data-testid="quick-ask-tongji-cli-toggle"
                :class="['inline-flex items-center gap-1.5 rounded-full px-2 py-1 text-xs hover:bg-default cursor-pointer', useTongjiCli ? 'text-accent-soft-foreground' : 'text-muted']"
                @click="useTongjiCli = !useTongjiCli">
                <MagpieIcon :name="useTongjiCli ? 'check' : 'plus'" :size="13" />
                查询校园数据
              </button>
              <button type="button" class="mr-auto hidden cursor-pointer gap-1.5 rounded-full px-2 py-1 text-xs text-muted hover:bg-default sm:inline-flex"
                aria-label="打开全局搜索" @click="palette.openPalette()">
                <MagpieIcon name="search" :size="12" /><kbd>{{ commandShortcutLabel }}</kbd>
              </button>
              <HButton
                v-if="isStreaming"
                variant="solid"
                color="danger"
                size="sm"
                data-testid="quick-ask-stop-btn"
                @click="stopStreaming"
              >
                <MagpieIcon name="stop" :size="12" />
                停止生成
              </HButton>
              <HButton
                v-else-if="!auth.isAuthenticated.value"
                variant="solid"
                color="primary"
                size="sm"
                data-testid="quick-ask-signin-btn"
                @click="handleOpenAuth"
              >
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
                <MagpieIcon name="up" :size="12" />
                发送提问
              </HButton>
            </div>
          </form>
        </div>
      </aside>
      </div>
    </Transition>
  </Teleport>
</template>
