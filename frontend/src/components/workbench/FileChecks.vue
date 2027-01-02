<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";

import { inspectFile, type FileSummary } from "../../api/fileChecks";
import { fileHints, pageLimit, MAX_UPLOAD_BYTES } from "../../utils/fileChecks";

const props = defineProps<{ files: readonly File[]; original: string }>();
const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const readable = computed(() => props.files.filter((file) => file.size && file.size <= MAX_UPLOAD_BYTES && /\.(pdf|zip)$/i.test(file.name)));
const results = ref<{ name: string; summary: FileSummary }[]>([]);
const busy = ref(false);
let controller: AbortController | undefined;

const hints = computed(() => {
  const archives = results.value.flatMap(({ summary }) => "extensions" in summary ? [summary.extensions] : []);
  return fileHints(props.files, props.original, !busy.value && archives.length ? archives.flat() : null);
});
const limit = computed(() => pageLimit(props.original));
const action = computed(() => {
  const labels = new Set(readable.value.map((file) => /\.pdf$/i.test(file.name) ? "页数" : "压缩包"));
  return "本机检查" + [...labels].join("和");
});

watch(() => props.files, () => {
  controller?.abort();
  busy.value = false;
  results.value = [];
}, { deep: true });
onUnmounted(() => controller?.abort());

async function checkContents() {
  controller = new AbortController();
  const { signal } = controller;
  busy.value = true;
  results.value = [];
  for (const file of readable.value) {
    const summary = await inspectFile(file, signal).catch(() => ({ error: "检查失败" }));
    if (signal.aborted) return;
    results.value.push({ name: file.name, summary });
  }
  busy.value = false;
}
</script>

<template>
  <div v-if="files.length" class="space-y-1 text-xs wrap-anywhere" aria-live="polite">
    <p v-for="hint in hints" :key="hint" class="font-medium">{{ hint }}</p>
    <p v-for="({ name, summary }, index) in results" :key="index" class="text-muted">
      {{ name }} ·
      <template v-if="'error' in summary">{{ summary.error }}</template>
      <template v-else-if="'pages' in summary">
        {{ summary.pages }} 页
        <strong v-if="limit && summary.pages > limit" class="text-foreground">，超过 {{ limit }} 页上限</strong>
      </template>
      <template v-else>共 {{ summary.count }} 个文件</template>
    </p>
    <button
      v-if="local && readable.length"
      type="button"
      class="button button--tertiary button--sm"
      :disabled="busy"
      @click="checkContents"
    >{{ busy ? "检查中…" : action }}</button>
  </div>
</template>
