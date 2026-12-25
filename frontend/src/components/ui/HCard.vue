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
  default: "bg-[var(--hud-card)]",
  subtle: "bg-[var(--hud-card-subtle)]",
  tinted: "bg-[var(--hud-card-tinted)]",
};

const surfaceClass = computed(() => TONE_CLASSES[props.tone]);
</script>

<template>
  <div
    :class="[
      'rounded-[12px] text-[var(--hud-ink)] transition-colors duration-150',
      surfaceClass,
      hoverable ? 'hover:bg-[var(--hud-card-hover)]' : '',
    ]"
  >
    <div
      v-if="$slots.header"
      :class="['border-b border-[var(--hud-hairline)]', padded ? 'px-4 py-3' : '']"
    >
      <slot name="header" />
    </div>
    <div :class="padded ? 'p-4' : ''">
      <slot />
    </div>
    <div
      v-if="$slots.footer"
      :class="[
        'bg-[var(--hud-card-subtle)] rounded-b-[12px]',
        padded ? 'px-4 py-2.5' : '',
      ]"
    >
      <slot name="footer" />
    </div>
  </div>
</template>
