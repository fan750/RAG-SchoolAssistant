<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { fetchAssignmentInsight } from "../../api/insights";
import type { StudentBoardData } from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { postNativeHudMessage } from "../../composables/useHudTheme";
import { isSafeExternalUrl } from "../../utils/campusFormat";
import { packingQuotes, tomorrowSources } from "../../utils/tomorrowPack";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = defineProps<{ board: StudentBoardData; now: Date; next?: StudentBoardData | null }>();
const tomorrow = computed(() => tomorrowSources(props.board, props.next ?? null, props.now));
const results = ref(new Map<string, { quotes: string[]; notice: string; url: string }>());
const loading = ref(false);
const checked = ref<string[]>([]);
const auth = useAuthStore();
const sources = computed(() => tomorrow.value.sources.map(({ todo, reason }) => {
  const result = results.value.get(todo.id);
  return {
    todo, reason, url: result?.url || todo.url,
    quotes: result?.quotes ?? packingQuotes(todo.title),
    notice: result?.notice ?? (todo.courseId ? "" : "请核对 Canvas 原文"),
  };
}));

let controller: AbortController | undefined;
watch([() => tomorrow.value.date, auth.authVersion, () => props.board.isDemoData], (_, __, onCleanup) => {
  results.value.clear();
  checked.value = [];
  loading.value = false;
  onCleanup(() => controller?.abort());
}, { immediate: true });

async function readRequirements() {
  controller = new AbortController();
  const { signal } = controller;
  loading.value = true;
  for (const { todo } of sources.value) {
    if (!todo.courseId) continue;
    const result = await fetchAssignmentInsight(todo.courseId, todo.id, { signal }).catch(() => null);
    if (signal.aborted) return;
    const source = result?.ok ? result.value : null;
    const quotes = packingQuotes(todo.title + "\n" + (source?.original ?? ""));
    const notice = source?.status === "ok" ? (quotes.length ? "" : "未找到明确的携带要求")
      : source?.notice || "暂时无法读取原文";
    results.value.set(todo.id, { quotes, notice, url: source?.sourceUrl || todo.url });
  }
  loading.value = false;
}

function openSource(event: MouseEvent, url: string) {
  if (postNativeHudMessage({ action: "openExternal", url })) event.preventDefault();
}
</script>

<template>
  <section class="desk-panel tomorrow-pack" aria-label="明天要带什么">
    <header>
      <h2>明天要带什么</h2>
      <button v-if="sources.some(row => row.todo.courseId)" type="button" :disabled="loading" @click="readRequirements">
        {{ loading ? "读取中…" : results.size ? "重新核对" : "查看携带要求" }}
      </button>
    </header>
    <div class="requirements" aria-live="polite">
      <article v-for="row in sources" :key="row.todo.id">
        <div class="source">
          <a v-if="isSafeExternalUrl(row.url)" :href="row.url" target="_blank" rel="noopener noreferrer"
            :title="row.todo.courseName + ' · ' + row.todo.title" @click="openSource($event, row.url)">
            <span>{{ row.todo.courseName }} · {{ row.todo.title }}</span><MagpieIcon name="open" :size="11" />
          </a>
          <span v-else>{{ row.todo.title }}</span>
          <small>{{ row.reason }}</small>
        </div>
        <label v-for="quote in row.quotes" :key="quote">
          <input v-model="checked" type="checkbox" :value="row.todo.id + quote" />
          <span>{{ quote }}</span>
        </label>
        <p v-if="row.notice">{{ row.notice }}</p>
      </article>
      <p v-if="!sources.length">
        {{ [...tomorrow.courses].join("、") }}
        {{ board.canvasTodos.status !== "ok" ? "Canvas 尚未完整同步" : "暂无匹配的 Canvas 作业" }}
      </p>
    </div>
  </section>
</template>

<style scoped>
.tomorrow-pack {
  display: flex; flex-direction: column; min-width: 0; min-height: 0;
  padding: var(--pad, 16px); font-size: 13px;
}
header, .source, a, label { display: flex; align-items: center; gap: 6px; }
header { justify-content: space-between; min-height: 26px; flex-wrap: wrap; }
h2 { font-size: 15px; font-weight: 610; }
button { padding: 4px 8px; font-size: 12px; border-radius: 6px; background: var(--hud-pill); cursor: pointer; }
button:hover { background: var(--hud-pill-hover); }
button:disabled { cursor: progress; }
.requirements { overflow: auto; margin-top: 6px; }
article { padding-block: 5px; }
a { min-width: 0; color: var(--hud-ink-2); }
a:hover { color: var(--foreground); }
.source span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.source small { margin-left: auto; flex-shrink: 0; }
small, p { font-size: 12px; color: var(--hud-dim); }
label { cursor: pointer; align-items: flex-start; margin-top: 4px; overflow-wrap: anywhere; }
input { accent-color: var(--desk-mint); margin-top: 3px; }
input:checked + span { text-decoration: line-through; color: var(--muted); }
</style>
