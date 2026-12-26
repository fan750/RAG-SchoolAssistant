<script setup lang="ts">
import { onMounted, onUnmounted, ref, useId, watch } from "vue";
import {
  captureActiveElement,
  focusFirstInteractive,
  restoreFocusSafely,
} from "../../composables/useSlidingIndicator";
import MagpieIcon from "./MagpieIcon.vue";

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
const cardRef = ref<HTMLElement | null>(null);
let previousFocusedEl: HTMLElement | null = null;

watch(
  () => props.open,
  (isOpen, wasOpen) => {
    if (isOpen && !wasOpen) {
      previousFocusedEl = captureActiveElement();
      focusFirstInteractive(cardRef.value);
    } else if (!isOpen && wasOpen) {
      restoreFocusSafely(previousFocusedEl);
      previousFocusedEl = null;
    }
  },
  { flush: "post" },
);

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
    <Transition name="hud-modal">
      <div
        v-if="open"
        class="fixed inset-0 z-50 flex items-center justify-center p-4"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
      >
        <div
          class="fixed inset-0 bg-[var(--hud-backdrop)] backdrop-blur-md"
          aria-hidden="true"
          @click="onBackdropClick"
        />
        <div
          ref="cardRef"
          data-hud-modal-card
          tabindex="-1"
          :class="[
            'relative z-10 w-full rounded-[24px] bg-overlay',
            'text-overlay-foreground shadow-[var(--hud-shadow-modal)]',
            'max-h-[90vh] flex flex-col overflow-hidden focus:outline-none',
            maxWidthClass,
          ]"
        >
          <div
            class="flex items-start justify-between gap-4 px-6 py-4"
          >
            <div class="min-w-0">
              <h2
                :id="titleId"
                class="text-[16px] font-semibold tracking-tight text-foreground"
              >
                {{ title }}
              </h2>
              <p v-if="subtitle" class="mt-0.5 text-[12.5px] text-muted">
                {{ subtitle }}
              </p>
            </div>
            <button
              type="button"
              aria-label="关闭弹窗"
              class="button button--ghost button--icon-only button--sm !h-8 !w-8 !rounded-full text-muted hover:text-foreground"
              @click="emit('close')"
            >
              <MagpieIcon name="close" :size="14" />
            </button>
          </div>

          <div class="hud-bare-scroll overflow-y-auto px-6 py-3 text-foreground">
            <slot />
          </div>

          <div
            v-if="$slots.footer"
            class="flex items-center justify-end gap-2 bg-surface-secondary px-6 py-3.5"
          >
            <slot name="footer" />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
