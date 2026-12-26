<script setup lang="ts">
import { vSlidingPill } from "../../composables/useSlidingIndicator";
import MagpieIcon, { type MagpieIconName } from "./MagpieIcon.vue";

export interface TabItem {
  readonly id: string;
  readonly label: string;
  readonly icon?: MagpieIconName | undefined;
  readonly badge?: string | number | undefined;
}

const props = withDefaults(
  defineProps<{
    items: readonly TabItem[];
    modelValue: string;
    ariaLabel?: string;
    size?: "sm" | "md";
  }>(),
  {
    ariaLabel: "内容标签页",
    size: "md",
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: string];
}>();

function selectTab(id: string): void {
  if (id !== props.modelValue) {
    emit("update:modelValue", id);
  }
}
</script>

<template>
  <div
    v-sliding-pill="modelValue"
    role="tablist"
    :aria-label="ariaLabel"
    class="tabs__list-container inline-flex flex-wrap items-center gap-0.5 rounded-full bg-fill p-1"
  >
    <button
      v-for="tab in items"
      :key="tab.id"
      type="button"
      role="tab"
      :data-selected="tab.id === modelValue ? 'true' : 'false'"
      :aria-selected="tab.id === modelValue"
      :class="[
        'hud-seg-pill rounded-full',
        size === 'sm' ? '!h-6 !px-3 !text-[11.5px]' : '!h-7 !px-3.5 !text-[12px]',
        tab.id === modelValue
          ? 'hud-seg-pill-active bg-segment text-segment-foreground'
          : 'text-muted hover:text-foreground',
      ]"
      @click="selectTab(tab.id)"
    >
      <MagpieIcon v-if="tab.icon !== undefined" :name="tab.icon" :size="13" />
      <span>{{ tab.label }}</span>
      <span
        v-if="tab.badge !== undefined && tab.badge !== ''"
        :class="[
          'chip chip--sm !px-1.5 !py-0 !text-[10.5px] hud-tabular',
          tab.id === modelValue
            ? 'chip--accent chip--soft'
            : 'chip--default chip--soft',
        ]"
      >
        {{ tab.badge }}
      </span>
    </button>
  </div>
</template>
