<script setup lang="ts">
import { computed } from "vue";
import MagpieIcon from "./ui/MagpieIcon.vue";

const props = defineProps<{
  readonly loginPhase: string;
  readonly progressMessage: string | null;
}>();

const emit = defineEmits<{
  cancel: [];
}>();

const isStage1Complete = computed<boolean>(() => props.loginPhase === "waiting_user_login");

interface LoginStageRow {
  readonly id: number;
  readonly state: "done" | "active" | "pending";
  readonly text: string;
  readonly emphasis: "done" | "active-strong" | "active" | "pending";
}

const stages = computed<readonly LoginStageRow[]>(() => [
  {
    id: 1,
    state: isStage1Complete.value ? "done" : "active",
    text: "内置引擎唤起官方认证窗口",
    emphasis: isStage1Complete.value ? "done" : "active",
  },
  {
    id: 2,
    state: isStage1Complete.value ? "active" : "pending",
    text: "在弹出的 iam.tongji.edu.cn 窗口登录一次",
    emphasis: isStage1Complete.value ? "active-strong" : "pending",
  },
  {
    id: 3,
    state: "pending",
    text: "自动同步课表、Canvas 与一卡通",
    emphasis: "pending",
  },
]);
</script>

<template>
  <div
    data-testid="tongji-login-progress-card"
    :data-login-phase="loginPhase"
    class="hud-glow-card-upcoming rounded-2xl bg-accent-soft p-3.5 space-y-2.5"
  >
    <div class="flex items-center justify-between gap-2.5">
      <div class="flex min-w-0 items-center gap-2">
        <MagpieIcon name="spin" :size="13" class="animate-spin text-accent" />
        <p class="truncate text-[12px] font-medium text-foreground">
          {{ progressMessage || "正在等待官方统一身份认证完成..." }}
        </p>
      </div>

      <button
        type="button"
        data-testid="tongji-login-cancel-btn"
        class="button button--tertiary button--sm !h-7 !px-2.5 !text-[11.5px] shrink-0 whitespace-nowrap cursor-pointer"
        @click="emit('cancel')"
      >
        <span>取消等待</span>
      </button>
    </div>

    <ol class="space-y-1.5 text-[12px]">
      <li
        v-for="stage in stages"
        :key="stage.id"
        :data-testid="`tongji-login-stage-${stage.id}`"
        :data-stage-state="stage.state"
        class="flex items-center gap-2"
      >
        <MagpieIcon v-if="stage.state === 'done'" name="check" :size="13" class="text-success" />
        <span
          v-else-if="stage.state === 'active'"
          class="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center"
          aria-hidden="true"
        >
          <span class="hud-auth-beacon absolute h-2.5 w-2.5 rounded-full bg-accent/45" />
          <span class="relative h-2 w-2 rounded-full bg-accent" />
        </span>
        <span
          v-else
          class="flex h-3.5 w-3.5 shrink-0 items-center justify-center"
          aria-hidden="true"
        >
          <span class="h-1.5 w-1.5 rounded-full bg-muted/60" />
        </span>
        <span
          :class="
            stage.emphasis === 'done'
              ? 'font-medium text-success-soft-foreground'
              : stage.emphasis === 'active-strong'
                ? 'font-semibold text-foreground'
                : stage.emphasis === 'active'
                  ? 'font-medium text-foreground'
                  : 'text-muted'
          "
        >
          {{ stage.text }}
        </span>
      </li>
    </ol>
  </div>
</template>
