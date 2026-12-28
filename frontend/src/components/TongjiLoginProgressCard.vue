<script setup lang="ts">
import MagpieIcon from "./ui/MagpieIcon.vue";

defineProps<{
  readonly loginPhase: string;
  readonly progressMessage: string;
}>();

const emit = defineEmits<{ cancel: [] }>();
</script>

<template>
  <div
    data-testid="tongji-login-progress-card"
    :data-login-phase="loginPhase"
    class="flex items-center justify-between gap-3 py-2"
  >
    <div role="status" class="flex min-w-0 items-center gap-2 text-[13px] leading-normal">
      <MagpieIcon name="spin" :size="15" class="shrink-0 motion-safe:animate-spin text-accent" />
      <span>{{ progressMessage }}</span>
    </div>
    <button
      type="button"
      data-testid="tongji-login-cancel-btn"
      class="button button--tertiary button--sm !h-7 !px-3 text-xs shrink-0 whitespace-nowrap cursor-pointer"
      @click="emit('cancel')"
    >
      取消等待
    </button>
  </div>
</template>
