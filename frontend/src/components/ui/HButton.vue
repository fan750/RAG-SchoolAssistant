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

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-7 px-2.5 text-[12px] rounded-[6px] gap-1.5",
  md: "h-8 px-3 text-[12.5px] rounded-[7px] gap-1.5",
  lg: "h-9 px-4 text-[13px] rounded-[8px] gap-2",
};

const VARIANT_CLASSES: Record<ButtonVariant, Record<ButtonColor, string>> = {
  solid: {
    primary: "bg-[var(--hud-blue)] text-white hover:bg-[var(--hud-blue-hover)] shadow-2xs",
    secondary:
      "bg-[var(--hud-purple)] text-[var(--hud-purple-ink)] hover:opacity-90 shadow-2xs",
    success: "bg-[#3ddc84] text-[#0b1a10] hover:bg-[#32cc77] font-semibold shadow-2xs",
    warning: "bg-[var(--hud-warn)] text-[var(--hud-warn-ink)] hover:opacity-90 shadow-2xs",
    danger:
      "bg-[var(--hud-crit-tint)] border border-[var(--hud-crit-ring)] text-[var(--hud-crit-text)] hover:bg-[var(--hud-crit-tint-hover)]",
    default:
      "bg-[var(--hud-elevated)] border border-[var(--hud-border)] text-[var(--hud-ink)] hover:bg-[var(--hud-card-hover)] hover:border-[var(--hud-border-strong)]",
  },
  bordered: {
    primary:
      "bg-[var(--hud-card)] border border-[var(--hud-blue-ring)] text-[var(--hud-blue-text)] hover:bg-[var(--hud-blue-tint)]",
    secondary:
      "bg-[var(--hud-card)] border border-[var(--hud-purple-ring)] text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint)]",
    success:
      "bg-[var(--hud-card)] border border-[var(--hud-ok-ring)] text-[var(--hud-ok-text)] hover:bg-[var(--hud-ok-tint)]",
    warning:
      "bg-[var(--hud-card)] border border-[var(--hud-warn-ring)] text-[var(--hud-warn-text)] hover:bg-[var(--hud-warn-tint)]",
    danger:
      "bg-[var(--hud-crit-tint)] border border-[var(--hud-crit-ring)] text-[var(--hud-crit-text)] hover:bg-[var(--hud-crit-tint-hover)]",
    default:
      "bg-[var(--hud-card)] border border-[var(--hud-border)] text-[var(--hud-ink)] hover:bg-[var(--hud-card-hover)] hover:border-[var(--hud-border-strong)]",
  },
  flat: {
    primary: "bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)] hover:bg-[var(--hud-blue-tint-hover)]",
    secondary:
      "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint-hover)]",
    success: "bg-[var(--hud-ok-tint)] text-[var(--hud-ok-text)] hover:bg-[var(--hud-ok-tint-hover)]",
    warning: "bg-[var(--hud-warn-tint)] text-[var(--hud-warn-text)] hover:bg-[var(--hud-warn-tint-hover)]",
    danger:
      "bg-[var(--hud-crit-tint)] border border-[var(--hud-crit-ring)] text-[var(--hud-crit-text)] hover:bg-[var(--hud-crit-tint-hover)]",
    default: "bg-[var(--hud-card)] text-[var(--hud-ink)] hover:bg-[var(--hud-card-hover)]",
  },
  ghost: {
    primary: "bg-transparent text-[var(--hud-blue-text)] hover:bg-[var(--hud-blue-tint)]",
    secondary: "bg-transparent text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint)]",
    success: "bg-transparent text-[var(--hud-ok-text)] hover:bg-[var(--hud-ok-tint)]",
    warning: "bg-transparent text-[var(--hud-warn-text)] hover:bg-[var(--hud-warn-tint)]",
    danger: "bg-transparent text-[var(--hud-crit-text)] hover:bg-[var(--hud-crit-tint)]",
    default:
      "bg-transparent text-[var(--hud-dim)] hover:bg-[var(--hud-card-hover)] hover:text-[var(--hud-ink)]",
  },
};

const sizeClasses = computed(() => SIZE_CLASSES[props.size]);
const styleClasses = computed(() => VARIANT_CLASSES[props.variant][props.color]);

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
      'inline-flex items-center justify-center whitespace-nowrap font-medium cursor-pointer select-none transition-all duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/50 focus-visible:ring-offset-1 focus-visible:ring-offset-[var(--hud-bg)]',
      'active:scale-[0.98] disabled:opacity-45 disabled:cursor-not-allowed disabled:active:scale-100',
      sizeClasses,
      styleClasses,
      fullWidth ? 'w-full' : 'shrink-0',
    ]"
    @click="handleClick"
  >
    <Loader2 v-if="loading" class="h-3.5 w-3.5 animate-spin shrink-0" aria-hidden="true" />
    <slot />
  </button>
</template>
