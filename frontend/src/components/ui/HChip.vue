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
  primary: "chip--primary chip--accent",
  warning: "chip--warning chip--soft",
  secondary: "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]",
  default: "bg-segment text-segment-foreground",
};

const classes = computed(() => {
  if (props.selected) {
    return SELECTED_CLASSES[props.color];
  }
  return "chip--default hover:bg-default-hover text-muted hover:text-foreground";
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
      'chip rounded-full !px-3 !py-1 !text-[12px] !leading-none gap-1.5 transition-all duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50',
      clickable ? 'cursor-pointer active:scale-[0.97]' : 'cursor-default',
      classes,
    ]"
    @click="handleClick"
  >
    <slot />
  </button>
</template>
