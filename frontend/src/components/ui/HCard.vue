<script setup lang="ts">
import { computed } from "vue";

export type CardTone = "default" | "subtle" | "tinted";

const props = withDefaults(
  defineProps<{
    hoverable?: boolean;
    padded?: boolean;
    tone?: CardTone;
  }>(),
  {
    hoverable: false,
    padded: true,
    tone: "default",
  },
);

const TONE_CLASSES: Record<CardTone, string> = {
  default: "card--default bg-surface",
  subtle: "card--secondary bg-surface-secondary",
  tinted: "bg-accent-soft",
};

const surfaceClass = computed(() => TONE_CLASSES[props.tone]);
</script>

<template>
  <div
    :class="[
      'card !gap-0 !p-0 !rounded-[18px] text-foreground transition-colors duration-150',
      surfaceClass,
      hoverable ? 'hover:bg-surface-hover' : '',
    ]"
  >
    <div
      v-if="$slots.header"
      :class="padded ? 'px-4 pt-3.5 pb-1' : ''"
    >
      <slot name="header" />
    </div>
    <div :class="padded ? ($slots.header ? 'px-4 pt-2 pb-4' : 'p-4') : ''">
      <slot />
    </div>
    <div
      v-if="$slots.footer"
      :class="[
        'bg-surface-secondary rounded-b-[18px]',
        padded ? 'px-4 py-2.5' : '',
      ]"
    >
      <slot name="footer" />
    </div>
  </div>
</template>
