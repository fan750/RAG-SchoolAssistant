<script setup lang="ts">
import { computed } from "vue";
import MagpieIcon from "./MagpieIcon.vue";

const page = defineModel<number>({ required: true });
const props = defineProps<{
  label: string;
  size: number;
  total: number;
  busy?: boolean;
  more?: boolean;
  compact?: boolean;
}>();
const emit = defineEmits<{ more: [] }>();
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.size)));
</script>

<template>
  <footer class="pt-pager" :class="{ compact }">
    <slot />
    <nav v-if="pages > 1 || more || total" class="page-tools" :aria-label="label + '翻页'">
      <span v-if="total && !compact" class="amount">{{ total }} 条</span>
      <template v-if="pages > 1 || more">
        <button class="pt-tool" type="button" :aria-label="label + '上一页'" :disabled="busy || page <= 1" @click="page--">
          <MagpieIcon name="chev-left" :size="13" />
        </button>
        <label class="page-indicator">
          <span aria-live="polite">{{ page }} / {{ pages }}</span>
          <select v-model.number="page" :aria-label="label + '跳转页码'" :disabled="busy">
            <option v-for="i in pages" :key="i" :value="i">第 {{ i }} 页</option>
          </select>
        </label>
        <button class="pt-tool" type="button" :aria-label="label + '下一页'" :disabled="busy || (page >= pages && !more)"
          @click="page < pages ? page++ : emit('more')">
          <MagpieIcon :name="busy ? 'spin' : 'chev-right'" :class="{ 'animate-spin': busy }" :size="13" />
        </button>
      </template>
    </nav>
  </footer>
</template>

<style scoped>
.pt-pager, .page-tools, .page-indicator {display:flex;align-items:center}
.pt-pager {flex:none;height:42px;gap:6px;font-size:12px;color:var(--muted);min-width:0}
.page-tools {margin-left:auto;gap:1px;flex:none;font-variant-numeric:tabular-nums}
.amount {font-size:11.5px;margin-right:6px;color:var(--muted)}
.page-indicator {position:relative;justify-content:center;min-width:44px;height:28px;padding:0 4px;color:var(--foreground);border-radius:8px}
.page-indicator:hover {background:var(--surface-secondary)}
.page-indicator select {opacity:0;position:absolute;inset:0;width:100%;height:100%;cursor:pointer}
.page-indicator:focus-within {outline:2px solid var(--accent)}
@container portal (max-width:880px) {
  .pt-pager {height:36px}
  .amount {margin-right:0}
}
.pt-pager.compact {height:24px}
.compact .pt-tool {width:22px;height:24px;display:grid;place-items:center;color:var(--hud-ink-2);border-radius:6px;cursor:pointer}
.compact .pt-tool:hover:not(:disabled) {background:var(--hud-pill)}
.compact .pt-tool:disabled {opacity:.3;cursor:default}
.compact .page-indicator {min-width:36px;height:24px;font-size:11px}
</style>
