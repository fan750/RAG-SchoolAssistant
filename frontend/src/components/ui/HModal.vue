<script setup lang="ts">
import { onMounted, onUnmounted, useId } from "vue";
import { X } from "lucide-vue-next";

const props = withDefaults(
  defineProps<{
    open: boolean;
    title: string;
    subtitle?: string | undefined;
    maxWidthClass?: string;
    closeOnBackdrop?: boolean;
  }>(),
  {
    subtitle: undefined,
    maxWidthClass: "max-w-lg",
    closeOnBackdrop: true,
  },
);

const emit = defineEmits<{
  close: [];
}>();

const titleId = `hmodal-title-${useId()}`;

function onKeydown(event: KeyboardEvent): void {
  if (props.open && event.key === "Escape") {
    emit("close");
  }
}

function onBackdropClick(): void {
  if (props.closeOnBackdrop) {
    emit("close");
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
});

onUnmounted(() => {
  window.removeEventListener("keydown", onKeydown);
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
    >
      <div
        class="fixed inset-0 bg-[var(--hud-backdrop)] backdrop-blur-md transition-opacity"
        aria-hidden="true"
        @click="onBackdropClick"
      />
      <div
        :class="[
          'relative z-10 w-full rounded-[14px] bg-[var(--hud-elevated)]/95 backdrop-blur-xl',
          'border border-[var(--hud-border)] text-[var(--hud-ink)] shadow-[var(--hud-shadow-modal)]',
          'max-h-[90vh] flex flex-col overflow-hidden',
          maxWidthClass,
        ]"
      >
        <div
          class="flex items-start justify-between gap-4 border-b border-[var(--hud-hairline)] px-5 py-3.5"
        >
          <div class="min-w-0">
            <h2
              :id="titleId"
              class="text-[15px] font-semibold tracking-tight text-[var(--hud-ink)]"
            >
              {{ title }}
            </h2>
            <p v-if="subtitle" class="mt-0.5 text-[12px] text-[var(--hud-dim)]">
              {{ subtitle }}
            </p>
          </div>
          <button
            type="button"
            aria-label="关闭弹窗"
            class="rounded-[7px] p-1.5 text-[var(--hud-dim)] hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)] transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/50"
            @click="emit('close')"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="hud-bare-scroll overflow-y-auto px-5 py-4 text-[var(--hud-ink)]">
          <slot />
        </div>

        <div
          v-if="$slots.footer"
          class="flex items-center justify-end gap-2 border-t border-[var(--hud-hairline)] bg-[var(--hud-card-subtle)] px-5 py-3"
        >
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
