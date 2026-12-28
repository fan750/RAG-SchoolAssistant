<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(defineProps<{
  values: readonly number[];
  labels?: readonly string[];
  active?: number;
  tone?: "mint" | "blue" | "amber" | "violet";
}>(), { tone: "mint" });

const columns = computed(() => {
  const peak = Math.max(1, ...props.values);
  return props.values.map((value, index) => ({
    title: `${props.labels?.[index] ?? `第${index + 1}天`} ${value}`,
    empty: value === 0,
    offset: value === 0 ? "calc(100% - 1px)" : `min(${100 - value * 100 / peak}%, 100% - 2px)`,
  }));
});
</script>

<template>
  <span
    v-if="columns.length"
    class="micro-bars grid h-full w-full min-w-0"
    role="img"
    :aria-label="columns.map(column => column.title).join('，')"
    :data-tone="tone"
  >
    <span
      v-for="(column, index) in columns"
      :key="index"
      class="micro-column"
      :title="column.title"
      :data-active="index === active || undefined"
      :data-empty="column.empty || undefined"
    >
      <span class="micro-fill" :style="{ transform: `translateY(${column.offset})` }" />
    </span>
  </span>
</template>

<style scoped>
.micro-bars {
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  color: var(--desk-mint, #2dd4bf);
}
.micro-bars[data-tone="blue"] { color: var(--desk-blue, #60a5fa); }
.micro-bars[data-tone="amber"] { color: var(--desk-amber, #fb923c); }
.micro-bars[data-tone="violet"] { color: var(--desk-violet, #c084fc); }

.micro-column {
  display: flex;
  justify-content: center;
  overflow: hidden;
  border-radius: 2px;
}
.micro-fill {
  width: min(60%, 10px);
  border-radius: 2px 2px 0 0;
  background-color: currentColor;
  opacity: .76;
  transition: transform 240ms cubic-bezier(.22, .68, .36, 1), opacity 100ms;
}
.micro-column[data-empty] .micro-fill { opacity: .48; }
.micro-column[data-active] .micro-fill,
.micro-column:hover .micro-fill { opacity: 1; }
.micro-column[data-active]:not([data-empty]),
.micro-column:hover { background-color: color-mix(in srgb, currentColor 12%, transparent); }

@media (prefers-reduced-motion: reduce) {
  .micro-fill { transition: none; }
}
</style>
