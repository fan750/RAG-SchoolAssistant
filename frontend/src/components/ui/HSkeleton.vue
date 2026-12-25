<script setup lang="ts">
const props = withDefaults(
  defineProps<{
    lines?: number;
    heightClass?: string;
    roundedClass?: string;
  }>(),
  {
    lines: 1,
    heightClass: "h-4",
    roundedClass: "rounded-lg",
  },
);
</script>

<template>
  <div class="space-y-2.5" aria-hidden="true">
    <div
      v-for="idx in props.lines"
      :key="idx"
      :class="[
        'animate-pulse bg-zinc-200/75',
        props.heightClass,
        props.roundedClass,
        props.lines > 1 && idx === props.lines ? 'w-2/3' : 'w-full',
      ]"
    />
  </div>
</template>
