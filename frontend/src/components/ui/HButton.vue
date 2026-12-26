<script setup lang="ts">
import { computed } from "vue";
import MagpieIcon from "./MagpieIcon.vue";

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
  sm: "button--sm !h-7 !px-3 !text-[12px] !rounded-full gap-1.5",
  md: "button--md !h-8 !px-3.5 !text-[12.5px] !rounded-full gap-1.5",
  lg: "button--lg !h-10 !px-5 !text-[13.5px] !rounded-full gap-2",
};

const VARIANT_CLASSES: Record<ButtonVariant, Record<ButtonColor, string>> = {
  solid: {
    primary: "button--primary",
    secondary: "bg-[var(--hud-purple)] text-[var(--hud-purple-ink)] hover:opacity-90",
    success: "bg-success text-success-foreground hover:bg-success-hover font-semibold",
    warning: "bg-warning text-warning-foreground hover:bg-warning-hover",
    danger: "button--danger-soft",
    default: "button--tertiary text-default-foreground",
  },
  bordered: {
    primary: "bg-accent-soft text-accent-soft-foreground hover:bg-accent-soft-hover",
    secondary:
      "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint-hover)]",
    success: "bg-success-soft text-success-soft-foreground hover:bg-success-soft-hover",
    warning: "bg-warning-soft text-warning-soft-foreground hover:bg-warning-soft-hover",
    danger: "button--danger-soft",
    default: "button--tertiary text-default-foreground",
  },
  flat: {
    primary: "bg-accent-soft text-accent-soft-foreground hover:bg-accent-soft-hover",
    secondary:
      "bg-[var(--hud-purple-tint)] text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint-hover)]",
    success: "bg-success-soft text-success-soft-foreground hover:bg-success-soft-hover",
    warning: "bg-warning-soft text-warning-soft-foreground hover:bg-warning-soft-hover",
    danger: "button--danger-soft",
    default: "button--tertiary text-default-foreground",
  },
  ghost: {
    primary: "button--ghost text-accent-soft-foreground hover:bg-accent-soft",
    secondary: "button--ghost text-[var(--hud-purple-text)] hover:bg-[var(--hud-purple-tint)]",
    success: "button--ghost text-success-soft-foreground hover:bg-success-soft",
    warning: "button--ghost text-warning-soft-foreground hover:bg-warning-soft",
    danger: "button--ghost text-danger-soft-foreground hover:bg-danger-soft",
    default: "button--ghost text-muted hover:text-foreground",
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
    :data-loading="loading ? 'true' : undefined"
    :class="[
      'button',
      sizeClasses,
      styleClasses,
      fullWidth ? 'button--full-width' : 'shrink-0',
    ]"
    @click="handleClick"
  >
    <MagpieIcon
      v-if="loading"
      name="spin"
      :size="13"
      data-hbtn-spinner
      class="animate-spin"
    />
    <slot />
  </button>
</template>

<style scoped>
button[data-loading="true"] > :deep(svg:not([data-hbtn-spinner])) {
  display: none;
}
</style>
