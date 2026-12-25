<script setup lang="ts">
import { computed } from "vue";

export type BadgeColor = "default" | "primary" | "success" | "warning" | "danger" | "secondary";
export type BadgeSize = "sm" | "md";

const props = withDefaults(
  defineProps<{
    color?: BadgeColor;
    size?: BadgeSize;
    dot?: boolean;
  }>(),
  {
    color: "default",
    size: "md",
    dot: false,
  },
);

const COLOR_CLASSES: Record<BadgeColor, string> = {
  primary:
    "bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)] ring-1 ring-inset ring-[var(--hud-blue-ring)]",
  success:
    "bg-[var(--hud-ok-tint)] text-[var(--hud-ok-text)] ring-1 ring-inset ring-[var(--hud-ok-ring)]",
  warning:
    "bg-[var(--hud-warn-tint)] text-[var(--hud-warn-text)] ring-1 ring-inset ring-[var(--hud-warn-ring)]",
  danger:
    "bg-[var(--hud-crit-tint)] text-[var(--hud-crit-text)] ring-1 ring-inset ring-[var(--hud-crit-ring)]",
  secondary:
    "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)] ring-1 ring-inset ring-[var(--hud-purple-ring)]",
  default:
    "bg-[var(--hud-card-hover)] text-[var(--hud-dim)] ring-1 ring-inset ring-[var(--hud-border)]",
};

const DOT_CLASSES: Record<BadgeColor, string> = {
  primary: "bg-[var(--hud-blue)]",
  success: "bg-[var(--hud-ok)]",
  warning: "bg-[var(--hud-warn)]",
  danger: "bg-[var(--hud-crit)]",
  secondary: "bg-[var(--hud-purple)]",
  default: "bg-[var(--hud-idle)]",
};

const colorClasses = computed(() => COLOR_CLASSES[props.color]);
const dotClasses = computed(() => DOT_CLASSES[props.color]);

const sizeClasses = computed(() =>
  props.size === "sm" ? "px-2 py-0.5 text-[11px] gap-1" : "px-2.5 py-1 text-[12px] gap-1.5",
);
</script>

<template>
  <span
    :class="[
      'inline-flex items-center font-medium rounded-full whitespace-nowrap leading-none',
      colorClasses,
      sizeClasses,
    ]"
  >
    <span v-if="dot" :class="['h-1.5 w-1.5 rounded-full shrink-0', dotClasses]" aria-hidden="true" />
    <slot />
  </span>
</template>
