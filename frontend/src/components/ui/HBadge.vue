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

const colorClasses = computed(() => {
  switch (props.color) {
    case "primary":
      return "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200/70";
    case "success":
      return "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200/70";
    case "warning":
      return "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200/80";
    case "danger":
      return "bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-200/70";
    case "secondary":
      return "bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-200/70";
    case "default":
    default:
      return "bg-zinc-100 text-zinc-700 ring-1 ring-inset ring-zinc-200/80";
  }
});

const dotClasses = computed(() => {
  switch (props.color) {
    case "primary":
      return "bg-blue-500";
    case "success":
      return "bg-emerald-500";
    case "warning":
      return "bg-amber-500";
    case "danger":
      return "bg-rose-500";
    case "secondary":
      return "bg-violet-500";
    case "default":
    default:
      return "bg-zinc-400";
  }
});

const sizeClasses = computed(() =>
  props.size === "sm" ? "px-2 py-0.5 text-[11px] gap-1" : "px-2.5 py-1 text-xs gap-1.5",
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
