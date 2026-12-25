<script setup lang="ts">
import { computed, onMounted, onUnmounted, useSlots } from "vue";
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

const slots = useSlots();
const hasFooter = computed(() => Boolean(slots.footer));
const titleId = `hmodal-title-${Math.random().toString(36).slice(2, 9)}`;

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
        class="fixed inset-0 bg-zinc-950/35 backdrop-blur-sm transition-opacity"
        aria-hidden="true"
        @click="onBackdropClick"
      />
      <div
        :class="[
          'relative z-10 w-full rounded-3xl bg-white border border-zinc-200/80 shadow-2xl shadow-zinc-900/15',
          'max-h-[90vh] flex flex-col overflow-hidden',
          maxWidthClass,
        ]"
      >
        <div class="flex items-start justify-between gap-4 border-b border-zinc-100 px-6 py-4">
          <div class="min-w-0">
            <h2 :id="titleId" class="text-base font-semibold tracking-tight text-zinc-900">
              {{ title }}
            </h2>
            <p v-if="subtitle" class="mt-0.5 text-xs text-zinc-500">
              {{ subtitle }}
            </p>
          </div>
          <button
            type="button"
            aria-label="关闭弹窗"
            class="rounded-xl p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40"
            @click="emit('close')"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="overflow-y-auto px-6 py-5">
          <slot />
        </div>

        <div
          v-if="hasFooter"
          class="flex items-center justify-end gap-2.5 border-t border-zinc-100 bg-zinc-50/70 px-6 py-3.5"
        >
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
