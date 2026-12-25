<script setup lang="ts">
import { computed, useSlots } from "vue";

const props = withDefaults(
  defineProps<{
    hoverable?: boolean;
    padded?: boolean;
    tone?: "default" | "subtle" | "tinted";
  }>(),
  {
    hoverable: false,
    padded: true,
    tone: "default",
  },
);

const slots = useSlots();

const surfaceClass = computed(() => {
  switch (props.tone) {
    case "subtle":
      return "bg-zinc-50/80 border-zinc-200/70";
    case "tinted":
      return "bg-gradient-to-br from-white via-white to-blue-50/40 border-blue-200/60";
    case "default":
    default:
      return "bg-white border-zinc-200/80";
  }
});

const hasHeader = computed(() => Boolean(slots.header));
const hasFooter = computed(() => Boolean(slots.footer));
</script>

<template>
  <div
    :class="[
      'rounded-2xl border heroui-card-shadow transition-all duration-200',
      surfaceClass,
      hoverable ? 'hover:heroui-card-shadow-hover hover:border-zinc-300/90 hover:-translate-y-0.5' : '',
    ]"
  >
    <div
      v-if="hasHeader"
      :class="['border-b border-zinc-100', padded ? 'px-5 py-3.5' : '']"
    >
      <slot name="header" />
    </div>
    <div :class="padded ? 'p-5' : ''">
      <slot />
    </div>
    <div
      v-if="hasFooter"
      :class="['border-t border-zinc-100 bg-zinc-50/50 rounded-b-2xl', padded ? 'px-5 py-3' : '']"
    >
      <slot name="footer" />
    </div>
  </div>
</template>
