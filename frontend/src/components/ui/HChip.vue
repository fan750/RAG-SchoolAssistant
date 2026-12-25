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
  primary: "bg-[var(--hud-blue)] text-white border-[var(--hud-blue)] shadow-2xs",
  warning:
    "bg-[var(--hud-warn-tint)] text-[var(--hud-warn-text)] border-[var(--hud-warn-ring)] shadow-2xs",
  secondary:
    "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)] border-[var(--hud-purple-ring)] shadow-2xs",
  default:
    "bg-[var(--hud-card-hover)] text-[var(--hud-ink)] border-[var(--hud-border-strong)] shadow-2xs",
};

const classes = computed(() => {
  if (props.selected) {
    return SELECTED_CLASSES[props.color];
  }
  return "bg-[var(--hud-card)] text-[var(--hud-dim)] border-[var(--hud-border)] hover:border-[var(--hud-border-strong)] hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)]";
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
      'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] leading-none font-medium transition-colors duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/50 focus-visible:ring-offset-1 focus-visible:ring-offset-[var(--hud-bg)]',
      clickable ? 'cursor-pointer active:scale-[0.98]' : 'cursor-default',
      classes,
    ]"
    @click="handleClick"
  >
    <slot />
  </button>
</template>
