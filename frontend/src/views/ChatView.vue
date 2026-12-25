<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  MessageSquarePlus,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Terminal,
  Trash2,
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
import HCard from "../components/ui/HCard.vue";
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

const messagesByConversation = ref<Record<string, AssistantMessageState[]>>({});
const inputQuestion = ref("");
const useTongjiCli = ref(true);
const activeStreamController = ref<AbortController | null>(null);
const toastMessage = ref<string | null>(null);

// Correction modal state
const correctionModalOpen = ref(false);
const correctionTargetAnswerId = ref<AnswerId | null>(null);
const correctionReportType = ref<CorrectionReportType>("location_error");
const correctionDescription = ref("");
const correctionSubmitting = ref(false);
const correctionError = ref<string | null>(null);

const quickStarterPrompts = [
  "这周是第几教学周？四平与嘉定图书馆几点关门？",
  "周五学术讲座的最新时间和地点是什么？",
  "帮我查本周课表和未来 7 天 Canvas 作业",
  "四平到嘉定校车下一班几点？",
  "搜一下 YourTJ 上数据结构这门课的评价",
] as const;

const currentMessages = computed<readonly AssistantMessageState[]>(() => {
  if (activeConversationId.value === null) {
    return messagesByConversation.value["draft"] ?? [];
  }
  return messagesByConversation.value[activeConversationId.value] ?? [];
});

const isStreaming = computed(() => activeStreamController.value !== null);

function showToast(text: string): void {
  toastMessage.value = text;
  window.setTimeout(() => {
    if (toastMessage.value === text) {
      toastMessage.value = null;
    }
  }, 3500);
}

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
  } catch {
    // Ignore transient reload error so user can still send new turns
  }
}

watch(
  activeConversationId,
  (convId) => {
    if (convId !== null && auth.isAuthenticated.value) {
      void loadConversationTurns(convId);
    }
  },
);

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
      showToast("已删除对话并写入脱敏审计记录。");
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

  const controller = new AbortController();
  activeStreamController.value = controller;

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
      errorMessage: wasAborted ? null : "连接问答流失败，请确认后端服务正常运行。",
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
      showToast(helpful ? "已记录「有帮助」反馈。" : "已记录「无帮助」反馈，感谢帮助改进。");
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
      showToast("人工咨询工单已创建，管理员回复后可在工单列表查看。");
    } else {
      showToast(res.reason);
    }
  } catch {
    showToast("提交咨询工单失败。");
  }
}

function handleComposerKeydown(event: KeyboardEvent): void {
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
});

onUnmounted(() => {
  stopStreaming();
});
</script>

<template>
  <section class="space-y-4 text-[var(--hud-ink)]">
    <!-- Top Header Strip -->
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <p class="text-[11.5px] font-medium text-[var(--hud-blue)]">校园问答工作台 · SSE 流式核验引擎</p>
        <h1 class="mt-0.5 text-xl font-semibold tracking-tight text-[var(--hud-ink)]">
          同济 AI 校园助手
        </h1>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          role="switch"
          :aria-checked="useTongjiCli"
          data-testid="toggle-tongji-cli"
          :class="[
            'inline-flex items-center gap-2 rounded-[8px] border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer',
            useTongjiCli
              ? 'border-[var(--hud-blue)]/40 bg-[var(--hud-blue)]/14 text-[var(--hud-ink)]'
              : 'border-[var(--hud-border)] bg-[var(--hud-card)] text-[var(--hud-dim)]',
          ]"
          @click="useTongjiCli = !useTongjiCli"
        >
          <Terminal class="h-3.5 w-3.5 text-[var(--hud-blue)]" />
          <span>允许助手调用 tongji-cli 实时查课表/作业/校车/评课</span>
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
      </div>
    </div>

    <!-- Toast Banner -->
    <div
      v-if="toastMessage"
      role="status"
      class="rounded-[10px] border border-[var(--hud-ok)]/35 bg-[var(--hud-ok)]/12 px-4 py-2.5 text-xs font-medium text-[var(--hud-ok)]"
    >
      {{ toastMessage }}
    </div>

    <!-- 2-Column Workspace -->
    <div class="grid grid-cols-1 gap-5 lg:grid-cols-12 items-start">
      <!-- Sidebar -->
      <HCard class="lg:col-span-3" :padded="false">
        <div class="p-4 space-y-4">
          <HButton variant="solid" color="primary" full-width @click="handleNewConversation()">
            <MessageSquarePlus class="h-4 w-4" />
            新建对话
          </HButton>

          <!-- Scene filter chips -->
          <div class="space-y-2">
            <p class="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
              对话场景筛选
            </p>
            <div class="flex flex-wrap gap-1.5">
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

          <p v-if="sidebarError" class="text-xs text-[var(--hud-crit)]">{{ sidebarError }}</p>

          <!-- Conversation History -->
          <div class="space-y-1.5 border-t border-[var(--hud-hairline)] pt-3">
            <p class="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--hud-muted)]">
              历史会话
            </p>
            <p v-if="conversationsLoading" class="py-3 text-xs text-[var(--hud-muted)]">
              正在加载会话...
            </p>
            <p
              v-else-if="!auth.isAuthenticated.value"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3 text-xs text-[var(--hud-dim)]"
            >
              登录后自动隔离保存本人多轮问答历史。
            </p>
            <p
              v-else-if="conversations.length === 0"
              class="rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)] p-3 text-xs text-[var(--hud-dim)]"
            >
              暂无会话，点击上方「新建对话」或直接提问即可开始。
            </p>
            <ul v-else class="space-y-1">
              <li
                v-for="conv in conversations"
                :key="conv.conversationId"
                :class="[
                  'group flex items-center justify-between gap-2 rounded-[8px] border px-2.5 py-2 text-xs transition-colors cursor-pointer',
                  activeConversationId === conv.conversationId
                    ? 'border-[var(--hud-blue)]/40 bg-[var(--hud-blue)]/14 text-[var(--hud-ink)] font-medium'
                    : 'border-transparent text-[var(--hud-dim)] hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)]',
                ]"
                @click="activeConversationId = conv.conversationId"
              >
                <div class="min-w-0 flex-1">
                  <p class="truncate text-[var(--hud-ink)]">
                    对话 {{ conv.conversationId.slice(0, 8) }}
                  </p>
                  <p class="mt-0.5 text-[10px] text-[var(--hud-muted)] hud-tabular">
                    {{
                      conv.sceneFilter ? SCENE_LABELS[conv.sceneFilter] : "全场景"
                    }}
                    · {{ conv.createdAt.slice(0, 10) }}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label="删除会话"
                  class="rounded-[6px] p-1 text-[var(--hud-muted)] opacity-70 hover:bg-[var(--hud-crit)]/15 hover:text-[var(--hud-crit)] hover:opacity-100 cursor-pointer"
                  @click.stop="handleDeleteConversation(conv.conversationId)"
                >
                  <Trash2 class="h-3.5 w-3.5" />
                </button>
              </li>
            </ul>
          </div>
        </div>
      </HCard>

      <!-- Main Chat Area -->
      <div class="lg:col-span-9 flex flex-col gap-4">
        <!-- Auth Gate Notice if not signed in -->
        <HCard v-if="!auth.isAuthenticated.value" tone="tinted">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex items-center gap-3">
              <div class="flex h-9 w-9 items-center justify-center rounded-[8px] bg-[var(--hud-blue)]/15 text-[var(--hud-blue)]">
                <ShieldCheck class="h-4.5 w-4.5" />
              </div>
              <div>
                <p class="text-[13.5px] font-semibold text-[var(--hud-ink)]">请先完成同济统一身份认证</p>
                <p class="text-xs text-[var(--hud-dim)]">
                  登录后可发起多轮追问、实时调用 tongji-cli 查课表/作业，并自动核验原文引用。
                </p>
              </div>
            </div>
            <HButton variant="solid" color="primary" size="sm" @click="auth.openAuthModal()">
              立即登录
            </HButton>
          </div>
        </HCard>

        <!-- Empty Welcome + Starter Chips -->
        <HCard v-if="currentMessages.length === 0" class="py-5">
          <div class="mx-auto max-w-2xl text-center space-y-3.5">
            <div class="mx-auto flex h-11 w-11 items-center justify-center rounded-[10px] bg-[var(--hud-blue)]/15 text-[var(--hud-blue)]">
              <Sparkles class="h-5 w-5" />
            </div>
            <div>
              <h2 class="text-base font-semibold tracking-tight text-[var(--hud-ink)]">
                有依据才作答，不编造时间地点
              </h2>
              <p class="mt-1 text-xs text-[var(--hud-dim)] leading-relaxed">
                每条校内公告结论均绑定原文片段与定位；遇到待审变更（BR-09）自动提示核实；启用 tongji-cli 后可实时查课表、作业、班车与 YourTJ 评课。
              </p>
            </div>
            <div class="flex flex-wrap justify-center gap-2 pt-1.5">
              <HChip
                v-for="prompt in quickStarterPrompts"
                :key="prompt"
                @click="sendQuestion(prompt)"
              >
                {{ prompt }}
              </HChip>
            </div>
          </div>
        </HCard>

        <!-- Message Stream -->
        <div v-else class="space-y-4">
          <AssistantMessageCard
            v-for="msg in currentMessages"
            :key="msg.localId"
            :message="msg"
            @feedback="handleFeedback"
            @open-correction="openCorrectionModal"
            @submit-consultation="handleSubmitConsultation"
          />
        </div>

        <!-- Composer -->
        <HCard :padded="false" class="mt-2">
          <form class="p-3.5 space-y-2.5" @submit.prevent="sendQuestion()">
            <textarea
              v-model="inputQuestion"
              rows="2"
              maxlength="2000"
              placeholder="输入校园问题（支持多轮追问），按 Enter 发送、Shift+Enter 换行..."
              class="w-full resize-none rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2.5 text-[13.5px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
              @keydown="handleComposerKeydown"
            />
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-2 text-[11px] text-[var(--hud-muted)]">
                <HBadge v-if="activeSceneFilter" color="primary" size="sm">
                  场景：{{ SCENE_LABELS[activeSceneFilter] }}
                </HBadge>
                <span>支持 SSE 实时流式响应与五类结果自动校验</span>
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
                  <Square class="h-3.5 w-3.5" />
                  停止生成
                </HButton>
                <HButton
                  v-else
                  type="submit"
                  variant="solid"
                  color="primary"
                  size="sm"
                  :disabled="inputQuestion.trim().length === 0"
                >
                  <Send class="h-3.5 w-3.5" />
                  发送提问
                </HButton>
              </div>
            </div>
          </form>
        </HCard>
      </div>
    </div>

    <!-- Correction Report Modal -->
    <HModal
      :open="correctionModalOpen"
      title="提交信息纠错单"
      subtitle="纠错工单将进入知识管理员审核队列，不会直接绕过审核修改公开知识库（BR-12）。"
      @close="correctionModalOpen = false"
    >
      <div class="space-y-4 text-[var(--hud-ink)]">
        <div>
          <label for="correction-type" class="block text-xs font-medium text-[var(--hud-dim)]">
            问题类型
          </label>
          <select
            id="correction-type"
            v-model="correctionReportType"
            class="mt-1.5 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-[13px] text-[var(--hud-ink)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
          >
            <option v-for="code in CORRECTION_REPORT_TYPES" :key="code" :value="code">
              {{ CORRECTION_REPORT_LABELS[code] }}
            </option>
          </select>
        </div>

        <div>
          <label for="correction-desc" class="block text-xs font-medium text-[var(--hud-dim)]">
            纠错说明（必填）
          </label>
          <textarea
            id="correction-desc"
            v-model="correctionDescription"
            rows="4"
            maxlength="1000"
            placeholder="请说明错误字段、正确信息来源或最新通知链接..."
            class="mt-1.5 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3.5 py-2.5 text-[13px] text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
          />
        </div>

        <p v-if="correctionError" role="alert" class="text-xs text-[var(--hud-crit)]">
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
  </section>
</template>
