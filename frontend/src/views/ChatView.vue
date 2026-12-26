<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  createConversation,
  deleteConversation,
  listConversations,
  listConversationTurns,
  submitAnswerCorrection,
  updateConversationScene,
} from "../api/chat";
import {
  createInitialAssistantMessage,
  useAssistantTurnRunner,
} from "../composables/useAssistantTurnRunner";
import AssistantMessageCard, {
  type AssistantMessageState,
} from "../components/AssistantMessageCard.vue";
import HButton from "../components/ui/HButton.vue";
import HModal from "../components/ui/HModal.vue";
import MagpieIcon, { type MagpieIconName } from "../components/ui/MagpieIcon.vue";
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
  isAnswerId,
  isConversationId,
  isSceneCode,
} from "../types/domain";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const conversations = ref<readonly ConversationSummary[]>([]);
const conversationsLoading = ref(false);
const activeConversationId = ref<ConversationId | null>(null);
const activeSceneFilter = ref<SceneCode | null>(null);
const sidebarError = ref<string | null>(null);
const historyOpen = ref(false);
const creating = ref(false);

const messagesByConversation = ref<Record<string, AssistantMessageState[]>>({});
const inputQuestion = ref("");
const useTongjiCli = ref(true);
const runner = useAssistantTurnRunner();
const { isStreaming, stopStreaming } = runner;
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

const suggestions: readonly { icon: MagpieIconName; question: string }[] = [
  { icon: "rules", question: "还有哪些 Canvas 作业逾期没交？" },
  { icon: "people", question: "YourTJ 上大家怎么评价数据结构？" },
  { icon: "clock", question: "嘉定到四平下一班校车几点？" },
];

const currentMessages = computed<readonly AssistantMessageState[]>(() =>
  activeConversationId.value ? messagesByConversation.value[activeConversationId.value] ?? [] : [],
);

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
  return conv.title || (conv.sceneFilter ? SCENE_LABELS[conv.sceneFilter] : "校园问答");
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
    if (!res.ok) {
      showToast(res.reason);
      return;
    }
    if (activeConversationId.value !== convId) return;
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
    showToast("暂时无法读取对话");
  }
}

function beginDraft(): void {
  stopStreaming();
  activeConversationId.value = null;
  activeSceneFilter.value = null;
  historyOpen.value = false;
  inputQuestion.value = "";
  showScrollToBottom.value = false;
  void nextTick(() => composerRef.value?.focus());
}

function selectConversation(convId: ConversationId, scene: SceneCode | null): void {
  stopStreaming();
  activeConversationId.value = convId;
  activeSceneFilter.value = scene;
  historyOpen.value = false;
  inputQuestion.value = "";
  void loadConversationTurns(convId);
}

async function openHistory(): Promise<void> {
  historyOpen.value = true;
  if (!auth.isAuthenticated.value) {
    conversations.value = [];
    return;
  }
  conversationsLoading.value = true;
  sidebarError.value = null;
  try {
    const res = await listConversations({});
    if (res.ok) {
      conversations.value = res.value;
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
  creating.value = true;
  try {
    const res = await createConversation(activeSceneFilter.value);
    if (!res.ok) {
      showToast(res.reason);
      return null;
    }
    activeConversationId.value = res.value.conversationId;
    return res.value.conversationId;
  } catch {
    showToast("创建新对话失败");
    return null;
  } finally {
    creating.value = false;
  }
}

function handleSceneSelectChange(event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLSelectElement)) return;
  const val = target.value;
  void handleSceneChange(isSceneCode(val) ? val : null);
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
        activeConversationId.value = null;
        activeSceneFilter.value = null;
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

async function sendQuestion(explicitQuestion?: string): Promise<void> {
  const text = (explicitQuestion ?? inputQuestion.value).trim();
  if (text.length === 0 || isStreaming.value || creating.value) return;
  if (!auth.isAuthenticated.value) {
    inputQuestion.value = text;
    void auth.loginOrManage();
    return;
  }

  let convId = activeConversationId.value;
  if (convId === null) {
    convId = await handleNewConversation();
    if (convId === null) return;
  }

  inputQuestion.value = "";
  void nextTick(() => resizeComposer());

  const localId = `msg-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
  const prevList = messagesByConversation.value[convId] ?? [];
  messagesByConversation.value = {
    ...messagesByConversation.value,
    [convId]: [...prevList, createInitialAssistantMessage(localId, text)],
  };
  scrollToBottom(true);

  const targetConvId = convId;
  await runner.executeTurn({
    resolveConversationId: async () => ({ ok: true, id: targetConvId }),
    question: text,
    useTongjiCli: useTongjiCli.value,
    onUpdate: (updater) => updateMessage(targetConvId, localId, updater),
    onAfterEvent: () => {
      if (isNearBottom()) scrollToBottom(false);
      else showScrollToBottom.value = true;
    },
    networkErrorMessage: "连接问答流失败，请确认本地后端服务正常运行。",
  });
}

async function handleFeedback(answerId: AnswerId, helpful: boolean): Promise<void> {
  const convId = activeConversationId.value;
  if (convId === null) return;
  await runner.sendFeedback(
    answerId,
    helpful,
    () => {
      const list = messagesByConversation.value[convId] ?? [];
      messagesByConversation.value = {
        ...messagesByConversation.value,
        [convId]: list.map((m) =>
          m.answer?.answerId === answerId ? { ...m, feedback: helpful } : m,
        ),
      };
    },
    showToast,
  );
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
  await runner.sendConsultation(
    turnId,
    question,
    () => {
      const list = messagesByConversation.value[convId] ?? [];
      messagesByConversation.value = {
        ...messagesByConversation.value,
        [convId]: list.map((m) =>
          m.answer?.turnId === turnId ? { ...m, consultationSubmitted: true } : m,
        ),
      };
    },
    showToast,
  );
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

watch(
  [() => route.query, auth.isAuthenticated],
  async ([query, loggedIn], [, wasLoggedIn]) => {
    if (wasLoggedIn && !loggedIn) {
      beginDraft();
      messagesByConversation.value = {};
      conversations.value = [];
    }
    if (route.path !== "/chat") return;
    const q = typeof query["q"] === "string" ? query["q"].trim() : "";
    const draft = typeof query["draft"] === "string" ? query["draft"] : "";
    const id = query["conversation"];
    if (!q && !id && !draft) return;
    if (!loggedIn) {
      inputQuestion.value = q || draft;
      return;
    }
    // A contextual question starts its own thread. Only a drawer handoff continues one.
    if (!q && typeof id === "string" && isConversationId(id)) {
      selectConversation(id, null);
      const answerId = query["correct"];
      if (typeof answerId === "string" && isAnswerId(answerId)) openCorrectionModal(answerId);
    } else {
      beginDraft();
    }
    inputQuestion.value = q || draft;
    await router.replace({ path: "/chat" });
    if (q) await sendQuestion(q);
  },
  { immediate: true },
);

onUnmounted(() => {
  stopStreaming();
});
</script>

<template>
  <div
    data-testid="chat-studio-shell"
    class="flex h-full min-h-0 w-full flex-1 overflow-hidden bg-background text-foreground"
  >
    <div class="relative flex min-w-0 flex-1 flex-col min-h-0">
      <header class="flex h-12 shrink-0 items-center gap-3 px-5">
        <h1 class="min-w-0 flex-1 truncate text-sm font-medium">
          <span :class="{ 'sr-only': !activeConversationId }">{{ activeConversationTitle }}</span>
        </h1>
        <HButton v-if="auth.isAuthenticated.value" variant="ghost" color="default"
          data-testid="chat-history-open" @click="openHistory">
          <MagpieIcon name="clock" :size="14" /> 历史对话
        </HButton>
        <HButton v-if="activeConversationId" variant="flat" color="default"
          data-testid="chat-new" @click="beginDraft">
          <MagpieIcon name="plus" :size="13" /> 新对话
        </HButton>
      </header>

      <HModal :open="historyOpen" title="历史对话" @close="historyOpen = false">
        <p v-if="conversationsLoading" class="pb-3 text-sm text-muted">正在读取…</p>
        <p v-else-if="sidebarError" role="alert" class="pb-3 text-sm text-danger">{{ sidebarError }}</p>
        <p v-else-if="!conversations.length" class="pb-3 text-sm text-muted">暂无对话</p>
        <ul v-else class="space-y-1 pb-3">
          <li v-for="conv in conversations" :key="conv.conversationId"
            :class="['group flex items-center gap-2 rounded-xl px-3 hover:bg-surface-secondary', activeConversationId === conv.conversationId && 'bg-surface-secondary']">
            <button type="button" class="min-w-0 flex-1 cursor-pointer py-2.5 text-left"
              @click="selectConversation(conv.conversationId, conv.sceneFilter)">
              <span class="block truncate text-sm font-medium">{{ formatConversationLabel(conv) }}</span>
              <span class="mt-0.5 block text-xs text-muted hud-tabular">
                {{ new Date(conv.createdAt).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) }}
              </span>
            </button>
            <button type="button" aria-label="删除会话"
              class="button button--ghost button--icon-only button--sm !h-7 !w-7 !rounded-full text-muted hover:text-danger"
              @click="handleDeleteConversation(conv.conversationId)">
              <MagpieIcon name="trash" :size="14" />
            </button>
          </li>
        </ul>
      </HModal>

      <!-- Floating Toast -->
      <Transition name="hud-pill-pop">
        <div
          v-if="toastMessage"
          role="status"
          class="mx-auto mb-1 max-w-[760px] rounded-full bg-success-soft px-4 py-1.5 text-xs font-medium text-success-soft-foreground"
        >
          {{ toastMessage }}
        </div>
      </Transition>

      <div
        v-show="currentMessages.length"
        ref="chatScrollRef"
        class="hud-bare-scroll min-h-0 flex-1 overflow-y-auto px-5"
        @scroll="handleStreamScroll"
      >
        <div class="mx-auto flex min-h-full w-full max-w-[760px] flex-col py-6">
          <!-- Active Multi-Turn Stream -->
          <TransitionGroup name="hud-list" tag="div" class="relative space-y-7 pb-6">
            <AssistantMessageCard
              v-for="msg in currentMessages"
              :key="msg.localId"
              :message="msg"
              @feedback="handleFeedback"
              @open-correction="openCorrectionModal"
              @submit-consultation="handleSubmitConsultation"
              @retry="sendQuestion"
            />
          </TransitionGroup>
        </div>
      </div>

      <!-- Floating Scroll-to-Bottom Pill -->
      <Transition name="hud-pill-pop">
        <div
          v-if="showScrollToBottom && currentMessages.length > 0"
          class="pointer-events-none absolute inset-x-0 bottom-[106px] z-20 flex justify-center"
        >
          <button
            type="button"
            class="pointer-events-auto button button--secondary button--sm !h-7 !rounded-full !px-3 !text-xs shadow-lg"
            @click="scrollToBottom(true)"
          >
            <MagpieIcon name="down" :size="13" />
            <span>回到最新</span>
          </button>
        </div>
      </Transition>

      <div :class="[
        'px-5 pb-4 pt-2',
        currentMessages.length ? 'shrink-0' : 'flex min-h-0 flex-1 flex-col items-center justify-center overflow-auto',
      ]">
        <h2 v-if="!currentMessages.length" class="mb-6 text-[24px] font-semibold tracking-tight">
          今天想查点什么？
        </h2>
        <form
          class="mx-auto w-full max-w-[720px] rounded-[20px] bg-surface px-4 pt-4 pb-3 transition-colors focus-within:bg-surface-secondary"
          @submit.prevent="sendQuestion()"
        >
          <textarea
            ref="composerRef"
            v-model="inputQuestion"
            rows="2"
            maxlength="2000"
            aria-label="校园提问"
            :placeholder="currentMessages.length ? '继续追问…' : '查课表、作业、通知或选课评价…'"
            class="hud-bare-scroll w-full resize-none bg-transparent text-[15px] leading-relaxed text-foreground placeholder:text-muted focus:outline-none"
            @keydown="handleComposerKeydown"
          />
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <div class="relative">
              <select
                aria-label="场景"
                data-testid="chat-scene-select"
                :value="activeSceneFilter ?? ''"
                class="h-7 appearance-none rounded-full bg-default pr-7 pl-3 text-xs text-foreground outline-none focus-visible:ring-2 focus-visible:ring-accent/45 cursor-pointer"
                @change="handleSceneSelectChange">
                <option value="">全部场景</option>
                <option v-for="scene in SCENE_CODES" :key="scene" :value="scene">{{ SCENE_LABELS[scene] }}</option>
              </select>
              <MagpieIcon name="chev-down" :size="12" class="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-muted" />
            </div>
            <button type="button" role="switch" :aria-checked="useTongjiCli" data-testid="toggle-tongji-cli"
              aria-label="查询校园数据" :class="['mr-auto inline-flex h-7 items-center gap-1.5 rounded-full px-2 text-xs cursor-pointer hover:bg-default', useTongjiCli ? 'text-accent-soft-foreground' : 'text-muted']"
              @click="useTongjiCli = !useTongjiCli">
              <MagpieIcon :name="useTongjiCli ? 'check' : 'plus'" :size="12" />
              查询校园数据
            </button>
            <div class="flex items-center gap-2">
              <HButton
                v-if="isStreaming"
                variant="solid"
                color="danger"
                size="sm"
                data-testid="stop-stream-btn"
                @click="stopStreaming()"
              >
                <MagpieIcon name="stop" :size="12" />
                停止生成
              </HButton>
              <HButton v-else-if="!auth.isAuthenticated.value" size="sm" @click="auth.loginOrManage()">
                登录后提问
              </HButton>
              <button
                v-else
                type="submit"
                aria-label="发送提问"
                :disabled="creating || inputQuestion.trim().length === 0"
                class="button button--primary button--icon-only button--sm !h-8 !w-8 !rounded-full"
              >
                <MagpieIcon name="up" :size="14" />
              </button>
            </div>
          </div>
        </form>
        <div v-if="!currentMessages.length" class="mt-4 flex w-full max-w-[720px] flex-col items-start gap-0.5 pb-10">
          <button v-for="item in suggestions" :key="item.question" type="button"
            class="group flex w-full cursor-pointer items-center gap-3 rounded-xl px-4 py-2.5 text-left text-[13px] text-muted transition-colors hover:bg-surface hover:text-foreground"
            @click="sendQuestion(item.question)">
            <MagpieIcon :name="item.icon" :size="14" />
            {{ item.question }}
            <MagpieIcon name="chev-right" :size="13" class="ml-auto opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
          </button>
        </div>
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
