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
  primary: "chip--accent chip--soft",
  success: "chip--success chip--soft",
  warning: "chip--warning chip--soft",
  danger: "chip--danger chip--soft",
  secondary: "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)]",
  default: "chip--default chip--soft",
};

const DOT_CLASSES: Record<BadgeColor, string> = {
  primary: "bg-accent",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  secondary: "bg-[var(--hud-purple)]",
  default: "bg-muted",
};

const colorClasses = computed(() => COLOR_CLASSES[props.color]);
const dotClasses = computed(() => DOT_CLASSES[props.color]);

const sizeClasses = computed(() =>
  props.size === "sm" ? "chip--sm !px-2 !py-0.5 !text-[11px] gap-1" : "chip--md !px-2.5 !py-0.5 !text-[12px] gap-1.5",
);
</script>

<template>
  <span
    :class="[
      'chip rounded-full whitespace-nowrap leading-none',
      colorClasses,
      sizeClasses,
    ]"
  >
    <span v-if="dot" :class="['h-1.5 w-1.5 rounded-full shrink-0', dotClasses]" aria-hidden="true" />
    <slot />
  </span>
</template>
