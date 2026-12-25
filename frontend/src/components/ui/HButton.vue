<script setup lang="ts">
import { computed } from "vue";
import { Loader2 } from "lucide-vue-next";

export type ButtonVariant = "solid" | "bordered" | "flat" | "ghost";
export type ButtonColor = "primary" | "default" | "secondary" | "success" | "warning" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

const props = withDefaults(
  defineProps<{
    variant?: ButtonVariant;
    color?: ButtonColor;
    size?: ButtonSize;
    type?: "button" | "submit" | "reset";
    loading?: boolean;
    disabled?: boolean;
    fullWidth?: boolean;
  }>(),
  {
    variant: "solid",
    color: "primary",
    size: "md",
    type: "button",
    loading: false,
    disabled: false,
    fullWidth: false,
  },
);

const emit = defineEmits<{
  click: [event: MouseEvent];
}>();

const isDisabled = computed(() => props.disabled || props.loading);

const sizeClasses = computed(() => {
  switch (props.size) {
    case "sm":
      return "h-8 px-3 text-xs rounded-xl gap-1.5";
    case "lg":
      return "h-11 px-5 text-sm rounded-2xl gap-2";
    case "md":
    default:
      return "h-9.5 px-4 text-sm rounded-xl gap-2";
  }
});

const styleClasses = computed(() => {
  if (props.variant === "solid") {
    switch (props.color) {
      case "primary":
        return "bg-[#006FEE] text-white hover:bg-[#005BC4] shadow-sm shadow-blue-500/20";
      case "secondary":
        return "bg-violet-600 text-white hover:bg-violet-700 shadow-sm shadow-violet-500/20";
      case "success":
        return "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm shadow-emerald-500/20";
      case "warning":
        return "bg-amber-500 text-white hover:bg-amber-600 shadow-sm shadow-amber-500/20";
      case "danger":
        return "bg-rose-600 text-white hover:bg-rose-700 shadow-sm shadow-rose-500/20";
      case "default":
      default:
        return "bg-zinc-900 text-white hover:bg-zinc-800 shadow-sm";
    }
  }
  if (props.variant === "bordered") {
    switch (props.color) {
      case "primary":
        return "bg-white border border-blue-200 text-blue-700 hover:bg-blue-50/70";
      case "secondary":
        return "bg-white border border-violet-200 text-violet-700 hover:bg-violet-50/70";
      case "success":
        return "bg-white border border-emerald-200 text-emerald-700 hover:bg-emerald-50/70";
      case "warning":
        return "bg-white border border-amber-200 text-amber-800 hover:bg-amber-50/70";
      case "danger":
        return "bg-white border border-rose-200 text-rose-700 hover:bg-rose-50/70";
      case "default":
      default:
        return "bg-white border border-zinc-200 text-zinc-700 hover:bg-zinc-50 hover:border-zinc-300";
    }
  }
  if (props.variant === "flat") {
    switch (props.color) {
      case "primary":
        return "bg-blue-50 text-blue-700 hover:bg-blue-100/80";
      case "secondary":
        return "bg-violet-50 text-violet-700 hover:bg-violet-100/80";
      case "success":
        return "bg-emerald-50 text-emerald-700 hover:bg-emerald-100/80";
      case "warning":
        return "bg-amber-50 text-amber-800 hover:bg-amber-100/80";
      case "danger":
        return "bg-rose-50 text-rose-700 hover:bg-rose-100/80";
      case "default":
      default:
        return "bg-zinc-100 text-zinc-800 hover:bg-zinc-200/80";
    }
  }
  switch (props.color) {
    case "primary":
      return "bg-transparent text-blue-700 hover:bg-blue-50/80";
    case "danger":
      return "bg-transparent text-rose-600 hover:bg-rose-50/80";
    case "warning":
      return "bg-transparent text-amber-700 hover:bg-amber-50/80";
    case "success":
      return "bg-transparent text-emerald-700 hover:bg-emerald-50/80";
    case "secondary":
      return "bg-transparent text-violet-700 hover:bg-violet-50/80";
    case "default":
    default:
      return "bg-transparent text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900";
  }
});

function handleClick(event: MouseEvent): void {
  if (!isDisabled.value) {
    emit("click", event);
  }
}
</script>

<template>
  <button
    :type="type"
    :disabled="isDisabled"
    :aria-busy="loading"
    :class="[
      'inline-flex items-center justify-center font-medium cursor-pointer select-none transition-all duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40 focus-visible:ring-offset-2',
      'active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed disabled:active:scale-100',
      sizeClasses,
      styleClasses,
      fullWidth ? 'w-full' : '',
    ]"
    @click="handleClick"
  >
    <Loader2 v-if="loading" class="h-4 w-4 animate-spin shrink-0" aria-hidden="true" />
    <slot />
  </button>
</template>
