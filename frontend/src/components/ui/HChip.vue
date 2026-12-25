<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    selected?: boolean;
    color?: "primary" | "default" | "warning" | "secondary";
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

const classes = computed(() => {
  if (props.selected) {
    switch (props.color) {
      case "warning":
        return "bg-amber-500 text-white border-amber-500 shadow-xs";
      case "secondary":
        return "bg-violet-600 text-white border-violet-600 shadow-xs";
      case "default":
        return "bg-zinc-900 text-white border-zinc-900 shadow-xs";
      case "primary":
      default:
        return "bg-[#006FEE] text-white border-[#006FEE] shadow-xs shadow-blue-500/20";
    }
  }
  return "bg-white text-zinc-700 border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50";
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
      'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-all duration-150',
      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40 focus-visible:ring-offset-1',
      clickable ? 'cursor-pointer active:scale-[0.98]' : 'cursor-default',
      classes,
    ]"
    @click="handleClick"
  >
    <slot />
  </button>
</template>
