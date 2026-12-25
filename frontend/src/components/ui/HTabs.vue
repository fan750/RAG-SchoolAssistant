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
    class="hud-seg-track flex-wrap border border-[var(--hud-border)]"
  >
    <button
      v-for="tab in items"
      :key="tab.id"
      type="button"
      role="tab"
      :aria-selected="tab.id === modelValue"
      :class="[
        'hud-seg-pill focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--hud-blue)]/50',
        size === 'sm' ? 'h-[20px] px-2.5 text-[11.5px]' : 'h-[22px] px-3 text-[12px]',
        tab.id === modelValue
          ? 'hud-seg-pill-active bg-[var(--hud-card-hover)] text-[var(--hud-ink)] ring-1 ring-inset ring-[var(--hud-border)]'
          : 'text-[var(--hud-dim)] hover:text-[var(--hud-ink)] hover:bg-[var(--hud-card)]',
      ]"
      @click="selectTab(tab.id)"
    >
      <span>{{ tab.label }}</span>
      <span
        v-if="tab.badge !== undefined && tab.badge !== ''"
        :class="[
          'rounded-full px-1.5 py-0.5 text-[10.5px] leading-none hud-tabular',
          tab.id === modelValue
            ? 'bg-[var(--hud-blue-tint)] text-[var(--hud-blue-text)]'
            : 'bg-[var(--hud-card)] text-[var(--hud-dim)]',
        ]"
      >
        {{ tab.badge }}
      </span>
    </button>
  </div>
</template>
