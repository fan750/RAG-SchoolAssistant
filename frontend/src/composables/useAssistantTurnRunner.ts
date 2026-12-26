import { computed, ref } from "vue";

import {
  streamConversationTurn,
  submitAnswerFeedback,
  submitConsultationTicket,
} from "../api/chat";
import type { AssistantMessageState } from "../components/AssistantMessageCard.vue";
import type { AnswerId, ConversationId, TurnId } from "../types/domain";

export type AssistantStreamStage =
  | { readonly kind: "idle" }
  | { readonly kind: "tool" }
  | { readonly kind: "retrieving"; readonly evidenceCount: number }
  | { readonly kind: "generating" }
  | { readonly kind: "completed" }
  | { readonly kind: "stopped" }
  | { readonly kind: "error"; readonly message: string };

export function createInitialAssistantMessage(
  localId: string,
  question: string,
): AssistantMessageState {
  return {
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
}

export function useAssistantTurnRunner() {
  const activeController = ref<AbortController | null>(null);
  const streamStage = ref<AssistantStreamStage>({ kind: "idle" });
  const isStreaming = computed(() => activeController.value !== null);

  function stopStreaming(): void {
    if (activeController.value !== null) {
      activeController.value.abort();
      activeController.value = null;
    }
  }

  async function executeTurn(options: {
    readonly resolveConversationId: (signal: AbortSignal) => Promise<
      { readonly ok: true; readonly id: ConversationId } | { readonly ok: false; readonly reason: string }
    >;
    readonly question: string;
    readonly useTongjiCli: boolean;
    readonly onUpdate: (updater: (prev: AssistantMessageState) => AssistantMessageState) => void;
    readonly onAfterEvent?: () => void;
    readonly networkErrorMessage?: string;
  }): Promise<void> {
    const controller = new AbortController();
    activeController.value = controller;
    streamStage.value = options.useTongjiCli
      ? { kind: "tool" }
      : { kind: "retrieving", evidenceCount: 0 };

    try {
      const convRes = await options.resolveConversationId(controller.signal);
      if (!convRes.ok) {
        streamStage.value = { kind: "error", message: convRes.reason };
        options.onUpdate((prev) => ({
          ...prev,
          streaming: false,
          errorMessage: convRes.reason,
        }));
        return;
      }

      const result = await streamConversationTurn(
        {
          conversationId: convRes.id,
          question: options.question,
          useTongjiCli: options.useTongjiCli,
          onEvent: (event) => {
            switch (event.type) {
              case "turn.started":
                streamStage.value = options.useTongjiCli
                  ? { kind: "tool" }
                  : { kind: "retrieving", evidenceCount: 0 };
                break;
              case "tool.executed":
                streamStage.value = { kind: "tool" };
                options.onUpdate((prev) => ({
                  ...prev,
                  liveTraces: [...prev.liveTraces, ...event.traces],
                }));
                break;
              case "evidence.retrieved":
                streamStage.value = { kind: "retrieving", evidenceCount: event.count };
                options.onUpdate((prev) => ({ ...prev, evidenceCount: event.count }));
                break;
              case "answer.delta":
                streamStage.value = { kind: "generating" };
                options.onUpdate((prev) => ({
                  ...prev,
                  streamText: prev.streamText + event.delta,
                }));
                break;
              case "turn.completed":
                streamStage.value = { kind: "completed" };
                options.onUpdate((prev) => ({
                  ...prev,
                  streaming: false,
                  answer: event.answer,
                }));
                break;
              case "turn.error": {
                const errText = `${event.message} (${event.code})`;
                streamStage.value = { kind: "error", message: errText };
                options.onUpdate((prev) => ({
                  ...prev,
                  streaming: false,
                  errorMessage: errText,
                }));
                break;
              }
              default: {
                const _exhaustive: never = event;
                return _exhaustive;
              }
            }
            options.onAfterEvent?.();
          },
        },
        { signal: controller.signal },
      );

      if (!result.ok) {
        streamStage.value = { kind: "error", message: result.reason };
        options.onUpdate((prev) => ({
          ...prev,
          streaming: false,
          errorMessage: result.reason,
        }));
      } else {
        options.onUpdate((prev) => ({ ...prev, streaming: false }));
      }
    } catch {
      const wasAborted = controller.signal.aborted;
      const errMsg =
        options.networkErrorMessage ?? "连接问答流失败，请确认后端服务正常运行。";
      streamStage.value = wasAborted
        ? { kind: "stopped" }
        : { kind: "error", message: errMsg };
      options.onUpdate((prev) => ({
        ...prev,
        streaming: false,
        aborted: wasAborted,
        errorMessage: wasAborted ? null : errMsg,
      }));
    } finally {
      if (activeController.value === controller) {
        activeController.value = null;
      }
    }
  }

  async function sendFeedback(
    answerId: AnswerId,
    helpful: boolean,
    onSuccess: () => void,
    onNotice: (msg: string) => void,
  ): Promise<void> {
    try {
      const res = await submitAnswerFeedback(answerId, helpful);
      if (res.ok) {
        onSuccess();
        onNotice(helpful ? "已记录「有帮助」反馈。" : "已记录「无帮助」反馈。");
      } else {
        onNotice(res.reason);
      }
    } catch {
      onNotice("提交反馈失败，请稍后重试。");
    }
  }

  async function sendConsultation(
    turnId: TurnId,
    question: string,
    onSuccess: () => void,
    onNotice: (msg: string) => void,
    successText = "已提交人工咨询工单。",
  ): Promise<void> {
    try {
      const res = await submitConsultationTicket(turnId, question);
      if (res.ok) {
        onSuccess();
        onNotice(successText);
      } else {
        onNotice(res.reason);
      }
    } catch {
      onNotice("提交人工咨询工单失败。");
    }
  }

  return {
    streamStage,
    isStreaming,
    stopStreaming,
    executeTurn,
    sendFeedback,
    sendConsultation,
  };
}
