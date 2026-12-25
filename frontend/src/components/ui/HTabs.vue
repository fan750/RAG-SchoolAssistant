<script setup lang="ts">
export interface TabItem {
  readonly id: string;
  readonly label: string;
  readonly badge?: string | number | undefined;
}

const props = withDefaults(
  defineProps<{
    items: readonly TabItem[];
    modelValue: string;
    ariaLabel?: string;
    size?: "sm" | "md";
  }>(),
  {
    ariaLabel: "内容标签页",
    size: "md",
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: string];
}>();

function selectTab(id: string): void {
  if (id !== props.modelValue) {
    emit("update:modelValue", id);
  }
}
</script>

<template>
  <div
    role="tablist"
    :aria-label="ariaLabel"
    class="inline-flex flex-wrap items-center gap-1 rounded-2xl bg-zinc-100/90 p-1 border border-zinc-200/70"
  >
    <button
      v-for="tab in items"
      :key="tab.id"
      type="button"
      role="tab"
      :aria-selected="tab.id === modelValue"
      :class="[
        'inline-flex items-center gap-1.5 rounded-xl font-medium cursor-pointer transition-all duration-150',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#006FEE]/40',
        size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-3.5 py-2 text-sm',
        tab.id === modelValue
          ? 'bg-white text-zinc-900 shadow-sm ring-1 ring-zinc-200/80'
          : 'text-zinc-600 hover:text-zinc-900 hover:bg-white/50',
      ]"
      @click="selectTab(tab.id)"
    >
      <span>{{ tab.label }}</span>
      <span
        v-if="tab.badge !== undefined && tab.badge !== ''"
        :class="[
          'rounded-full px-1.5 py-0.5 text-[11px] leading-none tabular-nums',
          tab.id === modelValue ? 'bg-blue-50 text-blue-700' : 'bg-zinc-200/80 text-zinc-600',
        ]"
      >
        {{ tab.badge }}
      </span>
    </button>
  </div>
</template>
