<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowDown,
  ArrowUp,
  BookOpen,
  Bus,
  CalendarDays,
  MessageSquare,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Sparkles,
  Square,
  Star,
  Trash2,
  Zap,
} from "lucide-vue-next";

import {
  createConversation,
  deleteConversation,
  listConversations,
  listConversationTurns,
  streamConversationTurn,
  submitAnswerCorrection,
  submitAnswerFeedback,
  submitConsultationTicket,
  updateConversationScene,
} from "../api/chat";
import AssistantMessageCard, {
  type AssistantMessageState,
} from "../components/AssistantMessageCard.vue";
import HBadge from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import HChip from "../components/ui/HChip.vue";
import HModal from "../components/ui/HModal.vue";
import { useAuthStore } from "../composables/useAuthStore";
import {
  type AnswerId,
  CORRECTION_REPORT_LABELS,
  CORRECTION_REPORT_TYPES,
  type ConversationId,
  type ConversationSummary,
  type CorrectionReportType,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
  type TurnId,
} from "../types/domain";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const conversations = ref<readonly ConversationSummary[]>([]);
const conversationsLoading = ref(false);
const activeConversationId = ref<ConversationId | null>(null);
const activeSceneFilter = ref<SceneCode | null>(null);
const sidebarError = ref<string | null>(null);
const historySidebarOpen = ref(true);

const messagesByConversation = ref<Record<string, AssistantMessageState[]>>({});
const inputQuestion = ref("");
const useTongjiCli = ref(true);
const activeStreamController = ref<AbortController | null>(null);
const toastMessage = ref<string | null>(null);

const chatScrollRef = ref<HTMLElement | null>(null);
const composerRef = ref<HTMLTextAreaElement | null>(null);
const showScrollToBottom = ref(false);

// Correction modal state
const correctionModalOpen = ref(false);
const correctionTargetAnswerId = ref<AnswerId | null>(null);
const correctionReportType = ref<CorrectionReportType>("location_error");
const correctionDescription = ref("");
const correctionSubmitting = ref(false);
const correctionError = ref<string | null>(null);

interface StarterCardItem {
  readonly icon: "schedule" | "ddl" | "bus" | "review";
  readonly title: string;
  readonly subtitle: string;
  readonly prompt: string;
}

const STARTER_CARDS: readonly StarterCardItem[] = [
  {
    icon: "schedule",
    title: "查本周课表与校历",
    subtitle: "联动 1系统教务与教学周",
    prompt: "这周是第几教学周？帮我查本周课表和四平、嘉定图书馆开放时间",
  },
  {
    icon: "ddl",
    title: "盘点近 7 天 Canvas 作业",
    subtitle: "按截止时间排查未交待办",
    prompt: "帮我查未来 7 天有哪些 Canvas 作业截止，按紧急程度排一下",
  },
  {
    icon: "bus",
    title: "跨校区班车与短驳",
    subtitle: "四平与嘉定下一班发车时刻",
    prompt: "四平到嘉定校车下一班几点？需要提前预约吗？",
  },
  {
    icon: "review",
    title: "YourTJ 选课口碑速查",
    subtitle: "汇总学生社区真实课程评价",
    prompt: "搜一下 YourTJ 上数据结构这门课的评分与选课评价",
  },
];

const currentMessages = computed<readonly AssistantMessageState[]>(() => {
  if (activeConversationId.value === null) {
    return messagesByConversation.value["draft"] ?? [];
  }
  return messagesByConversation.value[activeConversationId.value] ?? [];
});

const isStreaming = computed(() => activeStreamController.value !== null);

const activeConversationTitle = computed<string>(() => {
  const msgs = currentMessages.value;
  const firstQ = msgs[0]?.question.trim();
  if (firstQ && firstQ.length > 0) {
    return firstQ.length > 26 ? `${firstQ.slice(0, 26)}…` : firstQ;
  }
  if (activeSceneFilter.value !== null) {
    return `${SCENE_LABELS[activeSceneFilter.value]} · 新对话`;
  }
  return "新对话";
});

function formatConversationLabel(conv: ConversationSummary): string {
  const cachedMsgs = messagesByConversation.value[conv.conversationId];
  const firstQ = cachedMsgs?.[0]?.question.trim();
  if (firstQ && firstQ.length > 0) {
    return firstQ.length > 20 ? `${firstQ.slice(0, 20)}…` : firstQ;
  }
  const sceneText = conv.sceneFilter ? SCENE_LABELS[conv.sceneFilter] : "校园问答";
  return `${sceneText} · ${conv.createdAt.slice(5, 10)}`;
}

function showToast(text: string): void {
  toastMessage.value = text;
  window.setTimeout(() => {
    if (toastMessage.value === text) {
      toastMessage.value = null;
    }
  }, 3200);
}

function resizeComposer(): void {
  const el = composerRef.value;
  if (el === null) return;
  el.style.height = "auto";
  const nextHeight = Math.min(168, Math.max(40, el.scrollHeight));
  el.style.height = `${nextHeight}px`;
}

function isNearBottom(): boolean {
  const el = chatScrollRef.value;
  if (el === null) return true;
  return el.scrollHeight - el.scrollTop - el.clientHeight < 96;
}

function scrollToBottom(smooth = true): void {
  void nextTick(() => {
    const el = chatScrollRef.value;
    if (el === null) return;
    if (typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
    } else {
      el.scrollTop = el.scrollHeight;
    }
    showScrollToBottom.value = false;
  });
}

function handleStreamScroll(): void {
  showScrollToBottom.value = !isNearBottom();
}

watch(inputQuestion, () => {
  void nextTick(() => resizeComposer());
});

async function loadConversationTurns(convId: ConversationId): Promise<void> {
  if (!auth.isAuthenticated.value) return;
  try {
    const res = await listConversationTurns(convId);
    if (!res.ok) return;
    const existing = messagesByConversation.value[convId] ?? [];
    if (existing.some((m) => m.streaming)) return;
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
      [convId]: hydrated,
    };
    scrollToBottom(false);
  } catch {
    // Ignore transient reload error so user can still send new turns
  }
}

watch(activeConversationId, (convId) => {
  if (convId !== null && auth.isAuthenticated.value) {
    void loadConversationTurns(convId);
  }
});

async function loadConversations(): Promise<void> {
  if (!auth.isAuthenticated.value) {
    conversations.value = [];
    return;
  }
  conversationsLoading.value = true;
  sidebarError.value = null;
  try {
    const res = await listConversations({
      scene: activeSceneFilter.value ?? undefined,
    });
    if (res.ok) {
      conversations.value = res.value;
      if (
        activeConversationId.value === null &&
        res.value.length > 0 &&
        res.value[0] !== undefined
      ) {
        activeConversationId.value = res.value[0].conversationId;
      }
    } else {
      sidebarError.value = res.reason;
    }
  } catch {
    sidebarError.value = "无法加载会话列表";
  } finally {
    conversationsLoading.value = false;
  }
}

async function handleNewConversation(): Promise<ConversationId | null> {
  if (!auth.isAuthenticated.value) {
    auth.openAuthModal();
    return null;
  }
  sidebarError.value = null;
  try {
    const res = await createConversation(activeSceneFilter.value);
    if (res.ok) {
      conversations.value = [res.value, ...conversations.value];
      activeConversationId.value = res.value.conversationId;
      messagesByConversation.value = {
        ...messagesByConversation.value,
        [res.value.conversationId]: [],
      };
      void nextTick(() => composerRef.value?.focus());
      return res.value.conversationId;
    }
    sidebarError.value = res.reason;
  } catch {
    sidebarError.value = "创建新对话失败";
  }
  return null;
}

async function handleSceneChange(scene: SceneCode | null): Promise<void> {
  activeSceneFilter.value = scene;
  if (activeConversationId.value !== null && auth.isAuthenticated.value) {
    try {
      const res = await updateConversationScene(activeConversationId.value, scene);
      if (res.ok) {
        conversations.value = conversations.value.map((conv) =>
          conv.conversationId === res.value.conversationId ? res.value : conv,
        );
      }
    } catch {
      // Keep local filter.
    }
  }
}

async function handleDeleteConversation(convId: ConversationId): Promise<void> {
  try {
    const res = await deleteConversation(convId);
    if (res.ok) {
      conversations.value = conversations.value.filter((c) => c.conversationId !== convId);
      const nextMap = { ...messagesByConversation.value };
      delete nextMap[convId];
      messagesByConversation.value = nextMap;
      if (activeConversationId.value === convId) {
        activeConversationId.value = conversations.value[0]?.conversationId ?? null;
      }
      showToast("已删除该对话。");
    } else {
      sidebarError.value = res.reason;
    }
  } catch {
    sidebarError.value = "删除对话失败";
  }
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
  if (!auth.isAuthenticated.value) {
    inputQuestion.value = text;
    auth.openAuthModal();
    return;
  }

  let convId = activeConversationId.value;
  if (convId === null) {
    convId = await handleNewConversation();
    if (convId === null) {
      return;
    }
  }

  inputQuestion.value = "";
  void nextTick(() => resizeComposer());

  const localId = `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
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
  scrollToBottom(true);

  const controller = new AbortController();
  activeStreamController.value = controller;

  try {
    const result = await streamConversationTurn(
      {
        conversationId: convId,
        question: text,
        useTongjiCli: useTongjiCli.value,
        onEvent: (event) => {
          const stickBottom = isNearBottom();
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
          if (stickBottom) {
            scrollToBottom(false);
          } else {
            showScrollToBottom.value = true;
          }
        },
      },
      { signal: controller.signal },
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
    }
  } catch {
    const wasAborted = controller.signal.aborted;
    updateMessage(convId, localId, (prev) => ({
      ...prev,
      streaming: false,
      aborted: wasAborted,
      errorMessage: wasAborted ? null : "连接问答流失败，请确认本地后端服务正常运行。",
    }));
  } finally {
    if (activeStreamController.value === controller) {
      activeStreamController.value = null;
    }
  }
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  try {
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
    } else {
      showToast(res.reason);
    }
  } catch {
    showToast("提交反馈失败，请稍后重试。");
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
    correctionError.value = "请填写具体纠错说明，内容不能为空。";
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
      showToast("已提交信息纠错单，将由管理员核实处理。");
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
  try {
    const res = await submitConsultationTicket(turnId, question);
    if (res.ok) {
      const list = messagesByConversation.value[convId] ?? [];
      messagesByConversation.value = {
        ...messagesByConversation.value,
        [convId]: list.map((m) =>
          m.answer?.turnId === turnId ? { ...m, consultationSubmitted: true } : m,
        ),
      };
      showToast("已提交人工咨询工单。");
    } else {
      showToast(res.reason);
    }
  } catch {
    showToast("提交咨询工单失败。");
  }
}

function handleComposerKeydown(event: KeyboardEvent): void {
  if (event.isComposing || event.keyCode === 229) {
    return;
  }
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    void sendQuestion();
  }
}

async function consumeQueryPrompt(): Promise<void> {
  const rawQ = route.query["q"];
  const qText = typeof rawQ === "string" ? rawQ.trim() : "";
  if (qText.length === 0) {
    return;
  }
  inputQuestion.value = qText;
  if (auth.isAuthenticated.value) {
    await router.replace({ path: "/chat" });
    await sendQuestion(qText);
  }
}

watch(
  () => auth.isAuthenticated.value,
  async (loggedIn) => {
    if (loggedIn) {
      await loadConversations();
      await consumeQueryPrompt();
    }
  },
);

onMounted(async () => {
  if (auth.isAuthenticated.value) {
    await loadConversations();
  }
  await consumeQueryPrompt();
  resizeComposer();
});

onUnmounted(() => {
  stopStreaming();
});
</script>

<template>
  <div
    data-testid="chat-studio-shell"
    class="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-background text-foreground"
  >
    <!-- Left Collapsible Conversation History Rail (HeroUI Surface Secondary) -->
    <aside
      v-if="historySidebarOpen"
      aria-label="会话历史"
      class="flex w-[256px] shrink-0 flex-col bg-[var(--hud-sidebar)] p-3 gap-3"
    >
      <div class="flex items-center gap-2">
        <HButton variant="solid" color="primary" size="md" full-width @click="handleNewConversation()">
          <MessageSquarePlus class="h-4 w-4" />
          新建对话
        </HButton>
        <button
          type="button"
          aria-label="收起会话列表"
          title="收起会话列表"
          class="button button--ghost button--icon-only button--sm !h-8 !w-8 shrink-0 !rounded-full text-muted hover:text-foreground"
          @click="historySidebarOpen = false"
        >
          <PanelLeftClose class="h-4 w-4" />
        </button>
      </div>

      <!-- Compact Scene Filter Chips -->
      <div class="space-y-1.5">
        <p class="px-1 text-[10.5px] font-medium tracking-wider text-muted">场景</p>
        <div class="flex flex-wrap gap-1">
          <HChip :selected="activeSceneFilter === null" @click="handleSceneChange(null)">
            全部
          </HChip>
          <HChip
            v-for="scene in SCENE_CODES"
            :key="scene"
            :selected="activeSceneFilter === scene"
            @click="handleSceneChange(scene)"
          >
            {{ SCENE_LABELS[scene] }}
          </HChip>
        </div>
      </div>

      <p v-if="sidebarError" class="px-1 text-xs text-danger-soft-foreground">{{ sidebarError }}</p>

      <!-- Scrollable Conversation List -->
      <div class="hud-bare-scroll flex-1 min-h-0 overflow-y-auto space-y-1">
        <p class="px-1 pb-1 text-[10.5px] font-medium tracking-wider text-muted">最近会话</p>

        <p v-if="conversationsLoading" class="px-2 py-3 text-xs text-muted">
          正在加载会话...
        </p>
        <div
          v-else-if="!auth.isAuthenticated.value"
          class="rounded-2xl bg-surface p-3 text-xs text-muted leading-relaxed"
        >
          登录后自动保存本人多轮校园问答记录。
        </div>
        <div
          v-else-if="conversations.length === 0"
          class="rounded-2xl bg-surface p-3 text-xs text-muted leading-relaxed"
        >
          暂无历史会话，直接提问即可开始。
        </div>
        <ul v-else class="space-y-1">
          <li
            v-for="conv in conversations"
            :key="conv.conversationId"
            :class="[
              'group flex items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-xs transition-colors cursor-pointer',
              activeConversationId === conv.conversationId
                ? 'bg-surface text-foreground font-medium'
                : 'text-muted hover:bg-surface/60 hover:text-foreground',
            ]"
            @click="activeConversationId = conv.conversationId"
          >
            <div class="flex min-w-0 flex-1 items-center gap-2">
              <MessageSquare class="h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden="true" />
              <div class="min-w-0 flex-1">
                <p class="truncate text-foreground">
                  {{ formatConversationLabel(conv) }}
                </p>
                <p class="mt-0.5 text-[10px] text-muted hud-tabular">
                  {{ conv.sceneFilter ? SCENE_LABELS[conv.sceneFilter] : "全场景" }}
                  · {{ conv.createdAt.slice(0, 10) }}
                </p>
              </div>
            </div>
            <button
              type="button"
              aria-label="删除会话"
              class="button button--ghost button--icon-only button--sm !h-6 !w-6 shrink-0 !rounded-full text-muted opacity-0 group-hover:opacity-100 hover:bg-danger-soft hover:text-danger-soft-foreground transition-opacity"
              @click.stop="handleDeleteConversation(conv.conversationId)"
            >
              <Trash2 class="h-3 w-3" />
            </button>
          </li>
        </ul>
      </div>
    </aside>

    <!-- Right Centered HeroUI Chat Canvas (Fixed Viewport, Sticky Bottom Composer) -->
    <div class="relative flex min-w-0 flex-1 flex-col min-h-0">
      <!-- Slim Top Canvas Bar -->
      <header class="flex h-[44px] shrink-0 items-center justify-between gap-3 px-4">
        <div class="flex min-w-0 items-center gap-2">
          <button
            v-if="!historySidebarOpen"
            type="button"
            aria-label="展开会话列表"
            title="展开会话列表"
            class="button button--tertiary button--icon-only button--sm !h-7 !w-7 !rounded-full text-muted hover:text-foreground"
            @click="historySidebarOpen = true"
          >
            <PanelLeftOpen class="h-3.5 w-3.5" />
          </button>

          <h1 class="truncate text-[13.5px] font-semibold text-foreground">
            {{ activeConversationTitle }}
          </h1>

          <HBadge v-if="activeSceneFilter" color="primary" size="sm">
            {{ SCENE_LABELS[activeSceneFilter] }}
          </HBadge>
        </div>

        <button
          type="button"
          role="switch"
          :aria-checked="useTongjiCli"
          data-testid="toggle-tongji-cli"
          :class="[
            'button button--sm !h-7 !rounded-full !px-3 !text-[11.5px] gap-1.5',
            useTongjiCli
              ? 'bg-success-soft text-success-soft-foreground hover:bg-success-soft-hover'
              : 'button--tertiary text-muted hover:text-foreground',
          ]"
          @click="useTongjiCli = !useTongjiCli"
        >
          <Zap class="h-3 w-3" aria-hidden="true" />
          <span>tongji-cli 实时查课/作业/评课</span>
        </button>
      </header>

      <!-- Floating Toast -->
      <div
        v-if="toastMessage"
        role="status"
        class="mx-auto mb-1 max-w-[760px] rounded-full bg-success-soft px-4 py-1.5 text-xs font-medium text-success-soft-foreground"
      >
        {{ toastMessage }}
      </div>

      <!-- Scrollable Conversation Stream -->
      <div
        ref="chatScrollRef"
        class="hud-bare-scroll flex-1 min-h-0 overflow-y-auto px-5"
        @scroll="handleStreamScroll"
      >
        <div class="mx-auto flex min-h-full w-full max-w-[760px] flex-col py-6">
          <!-- Auth Prompt if Signed Out -->
          <div
            v-if="!auth.isAuthenticated.value"
            class="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-3xl bg-accent-soft px-5 py-3.5"
          >
            <div class="flex items-center gap-3 min-w-0">
              <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl bg-accent text-accent-foreground">
                <ShieldCheck class="h-4.5 w-4.5" />
              </div>
              <div class="min-w-0">
                <p class="text-[13.5px] font-semibold text-foreground">先登录同济统一身份认证</p>
                <p class="text-xs text-muted">
                  登录后可实时调用 tongji-cli 查本人课表、Canvas 作业并保存多轮对话。
                </p>
              </div>
            </div>
            <HButton variant="solid" color="primary" size="sm" @click="auth.openAuthModal()">
              立即登录
            </HButton>
          </div>

          <!-- Centered Modern HeroUI Empty State -->
          <div
            v-if="currentMessages.length === 0"
            class="my-auto flex flex-col items-center justify-center py-8 text-center"
          >
            <div
              class="flex h-12 w-12 items-center justify-center rounded-[18px] bg-accent-soft text-accent-soft-foreground"
            >
              <Sparkles class="h-6 w-6" />
            </div>
            <h2 class="mt-4 text-[22px] font-semibold tracking-tight text-foreground">
              今天想查点什么？
            </h2>
            <p class="mt-1.5 max-w-md text-[13px] text-muted leading-relaxed">
              实时联动 1系统课表、Canvas 待办、班车时刻与 YourTJ 选课口碑，每条校内结论均附带原文依据。
            </p>

            <div class="mt-6 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
              <button
                v-for="card in STARTER_CARDS"
                :key="card.title"
                type="button"
                class="group flex items-start gap-3 rounded-[20px] bg-surface p-4 text-left transition-all duration-150 hover:bg-surface-hover active:scale-[0.985] cursor-pointer"
                @click="sendQuestion(card.prompt)"
              >
                <div
                  class="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-surface-secondary text-accent-soft-foreground group-hover:bg-accent-soft transition-colors"
                  aria-hidden="true"
                >
                  <CalendarDays v-if="card.icon === 'schedule'" class="h-4 w-4" />
                  <BookOpen v-else-if="card.icon === 'ddl'" class="h-4 w-4" />
                  <Bus v-else-if="card.icon === 'bus'" class="h-4 w-4" />
                  <Star v-else class="h-4 w-4" />
                </div>
                <div class="min-w-0">
                  <p class="text-[13px] font-semibold text-foreground">{{ card.title }}</p>
                  <p class="mt-0.5 text-[11.5px] text-muted line-clamp-1">{{ card.subtitle }}</p>
                </div>
              </button>
            </div>
          </div>

          <!-- Active Multi-Turn Stream -->
          <div v-else class="space-y-7 pb-6">
            <AssistantMessageCard
              v-for="msg in currentMessages"
              :key="msg.localId"
              :message="msg"
              @feedback="handleFeedback"
              @open-correction="openCorrectionModal"
              @submit-consultation="handleSubmitConsultation"
              @retry="sendQuestion"
            />
          </div>
        </div>
      </div>

      <!-- Floating Scroll-to-Bottom Pill -->
      <div
        v-if="showScrollToBottom && currentMessages.length > 0"
        class="pointer-events-none absolute inset-x-0 bottom-[106px] z-20 flex justify-center"
      >
        <button
          type="button"
          class="pointer-events-auto button button--secondary button--sm !h-7 !rounded-full !px-3 !text-xs shadow-lg"
          @click="scrollToBottom(true)"
        >
          <ArrowDown class="h-3.5 w-3.5" />
          <span>回到最新</span>
        </button>
      </div>

      <!-- Sticky Bottom HeroUI Floating Pill Composer -->
      <div class="shrink-0 px-5 pb-4 pt-2">
        <form
          class="mx-auto w-full max-w-[760px] rounded-[24px] bg-surface px-4 pt-3 pb-2.5 transition-colors focus-within:bg-surface-secondary"
          @submit.prevent="sendQuestion()"
        >
          <textarea
            ref="composerRef"
            v-model="inputQuestion"
            rows="1"
            maxlength="2000"
            placeholder="提问课表、Canvas 作业、校车时刻或选课口碑..."
            class="hud-bare-scroll w-full resize-none bg-transparent text-[14px] leading-[1.6] text-foreground placeholder:text-muted focus:outline-none"
            @keydown="handleComposerKeydown"
          />

          <div class="mt-2 flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 text-[11px] text-muted">
              <span class="hidden sm:inline">Enter 发送 · Shift + Enter 换行</span>
            </div>

            <div class="flex items-center gap-2">
              <HButton
                v-if="isStreaming"
                variant="solid"
                color="danger"
                size="sm"
                data-testid="stop-stream-btn"
                @click="stopStreaming()"
              >
                <Square class="h-3 w-3 fill-current" />
                停止生成
              </HButton>
              <button
                v-else
                type="submit"
                aria-label="发送提问"
                :disabled="inputQuestion.trim().length === 0"
                class="button button--primary button--icon-only button--sm !h-8 !w-8 !rounded-full"
              >
                <ArrowUp class="h-4 w-4 stroke-[2.4]" />
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>

    <!-- Correction Report Modal -->
    <HModal
      :open="correctionModalOpen"
      title="提交信息纠错单"
      subtitle="纠错记录将交由知识库管理员核实官方来源。"
      @close="correctionModalOpen = false"
    >
      <div class="space-y-4 text-foreground">
        <div>
          <label for="correction-type" class="block text-xs font-medium text-muted">
            问题类型
          </label>
          <select
            id="correction-type"
            v-model="correctionReportType"
            class="input mt-1.5 w-full rounded-xl bg-surface-secondary px-3 py-2 text-[13px] text-foreground"
          >
            <option v-for="code in CORRECTION_REPORT_TYPES" :key="code" :value="code">
              {{ CORRECTION_REPORT_LABELS[code] }}
            </option>
          </select>
        </div>

        <div>
          <label for="correction-desc" class="block text-xs font-medium text-muted">
            纠错说明
          </label>
          <textarea
            id="correction-desc"
            v-model="correctionDescription"
            rows="4"
            maxlength="1000"
            placeholder="请说明错误字段、正确信息来源或最新通知链接..."
            class="textarea mt-1.5 w-full resize-none rounded-xl bg-surface-secondary px-3.5 py-2.5 text-[13px] text-foreground placeholder:text-muted"
          />
        </div>

        <p v-if="correctionError" role="alert" class="text-xs text-danger-soft-foreground">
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
