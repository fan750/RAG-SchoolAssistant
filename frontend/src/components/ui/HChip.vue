<script setup lang="ts">
import { computed } from "vue";

export type ChipColor = "primary" | "default" | "warning" | "secondary";

const props = withDefaults(
  defineProps<{
    selected?: boolean;
    color?: ChipColor;
    clickable?: boolean;
  }>(),
  {
    selected: false,
    color: "primary",
    clickable: true,
  },
);

const emit = defineEmits<{
  click: [event: MouseEvent];
}>();

const SELECTED_CLASSES: Record<ChipColor, string> = {
  primary: "bg-[var(--hud-blue)] text-white",
  warning: "bg-[var(--hud-warn-tint)] text-[var(--hud-warn-text)]",
  secondary: "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]",
  default: "bg-[var(--hud-pill-hover)] text-[var(--hud-ink)]",
};

const classes = computed(() => {
  if (props.selected) {
    return SELECTED_CLASSES[props.color];
  }
  return "bg-[var(--hud-pill)] text-[var(--hud-dim)] hover:bg-[var(--hud-pill-hover)] hover:text-[var(--hud-ink)]";
});

function handleClick(event: MouseEvent): void {
  if (props.clickable) {
    emit("click", event);
  }
}
</script>

<template>
  <button
    type="button"
    :aria-pressed="selected"
    :disabled="!clickable"
    :class="[
      'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] leading-none font-medium transition-colors duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/50 focus-visible:ring-offset-1 focus-visible:ring-offset-[var(--hud-bg)]',
      clickable ? 'cursor-pointer active:scale-[0.98]' : 'cursor-default',
      classes,
    ]"
    @click="handleClick"
  >
    <slot />
  </button>
</template>
