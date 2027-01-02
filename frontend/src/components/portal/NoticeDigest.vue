<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import { fetchJwNoticeDetail } from "../../api/campus";
import { fetchNoticeDigest, fetchNoticeInsight, type Insight } from "../../api/insights";
import type { JwNoticeDetail, JwNoticeItem } from "../../types/domain";

const props = defineProps<{ current: JwNoticeDetail; others: readonly JwNoticeItem[] }>();
const controller = new AbortController();
const { signal } = controller;
onUnmounted(() => controller.abort());

const local = ref<Insight>();
const ai = ref<Insight["facts"]>();
const message = ref("");
const busy = ref(false);
const showAi = ref(false);
const quotes = computed(() => {
  const facts = showAi.value ? ai.value : local.value?.facts;
  const grouped = new Map<string, string[]>();
  for (const { label, text } of facts ?? []) {
    const labels = grouped.get(text) ?? [];
    labels.push(label);
    grouped.set(text, labels);
  }
  return [...grouped].map(([text, labels]) => ({ text, label: labels.join("、") }));
});

async function summarize(): Promise<void> {
  if (ai.value) {
    showAi.value = !showAi.value;
    return;
  }
  if (Array.from(props.current.body).length > 12000) {
    message.value = "正文超过 12000 字，仅显示本地摘录";
    return;
  }
  busy.value = true;
  message.value = "";
  const result = await fetchNoticeDigest(props.current.body, signal).catch(() => null);
  busy.value = false;
  if (!result?.ok || !result.value.facts.length) {
    message.value = "AI 未能提取要点，请核对原文";
    return;
  }
  ai.value = result.value.facts;
  showAi.value = true;
}

async function readLocal(): Promise<void> {
  busy.value = true;
  message.value = "";
  const result = await fetchNoticeInsight({
    title: props.current.title, text: props.current.body,
  }, { signal }).catch(() => null);
  busy.value = false;
  if (result?.ok && result.value.status === "ok") local.value = result.value;
  else message.value = "未能提取公告要点";
}

const previousId = ref("");
const previous = ref<JwNoticeDetail>();
const comparison = ref("");
watch(previousId, async (id, _, onCleanup) => {
  previous.value = undefined;
  comparison.value = "";
  if (!id) return;
  const task = new AbortController();
  onCleanup(() => task.abort());
  comparison.value = "正在读取旧公告…";
  const result = await fetchJwNoticeDetail(id, { signal: task.signal }).catch(() => null);
  if (task.signal.aborted) return;
  if (!result?.ok || !result.value.data?.body) {
    comparison.value = "未能读取旧公告正文";
    return;
  }
  previous.value = result.value.data;
  comparison.value = "";
});

function passages(notice: JwNoticeDetail): Map<string, string> {
  const sentences = notice.body.split(/(?<![：:])\n+|(?<=[。！？；])|(?<=[.!?;])\s+/);
  const quotes = new Map<string, string>();
  for (const text of [...sentences, ...notice.attachments]) {
    const key = text.trim().replace(/\s+/g, " ");
    if (key) quotes.set(key, text.trim());
  }
  return quotes;
}

const changes = computed(() => {
  if (!previous.value) return;
  const old = passages(previous.value);
  const current = passages(props.current);
  return {
    removed: [...old].filter(([key]) => !current.has(key)).map(([, text]) => text),
    added: [...current].filter(([key]) => !old.has(key)).map(([, text]) => text),
  };
});
</script>

<template>
  <section class="notice-digest" aria-label="公告速读">
    <div class="digest-tools">
      <button v-if="!local" class="pt-action" type="button" :disabled="busy" @click="readLocal">
        {{ busy ? "提取中…" : "公告速读" }}
      </button>
      <strong v-else>{{ showAi ? "AI 速读" : "原文摘录" }}</strong>
      <button v-if="local?.modelName" type="button" class="pt-action" :disabled="busy"
        :title="ai ? undefined : '仅将本条公告正文发给已配置的模型'" @click="summarize">
        {{ busy ? "提取中…" : showAi ? "查看本地摘录" : "AI 公告速读" }}
      </button>
      <select v-if="others.length" v-model="previousId" aria-label="选择旧公告对比" class="feed-filter">
        <option value="">对比旧公告</option>
        <option v-for="item in others" :key="item.id" :value="item.id">
          {{ item.publishedAt }} {{ item.title }}
        </option>
      </select>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <dl v-if="quotes.length">
      <template v-for="quote in quotes" :key="quote.text">
        <dt>{{ quote.label }}</dt>
        <dd>{{ quote.text }}</dd>
      </template>
    </dl>
    <p v-else-if="local && !message">未提取到明确要求</p>
    <p v-if="comparison" role="status">{{ comparison }}</p>
    <div v-if="previous && changes" class="notice-changes" aria-live="polite">
      <strong>旧公告 · {{ previous.title }} {{ previous.publishedAt }}</strong>
      <p v-for="text in changes.removed" :key="text"><span>原</span>{{ text }}</p>
      <strong>当前公告 · {{ current.title }} {{ current.publishedAt }}</strong>
      <p v-for="text in changes.added" :key="text"><span>现</span>{{ text }}</p>
      <p v-if="!changes.removed.length && !changes.added.length">正文和附件名称未发现差异</p>
    </div>
  </section>
</template>

<style scoped>
.notice-digest {font-size:13px;line-height:1.6;overflow-wrap:anywhere}
.digest-tools {display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.digest-tools select {max-width:min(45%,240px);margin-left:auto;text-overflow:ellipsis}
.notice-digest dl {display:grid;grid-template-columns:fit-content(10em) minmax(0,1fr);gap:6px;margin-top:10px}
.notice-digest dt,.notice-digest > p {color:var(--muted)}
.notice-digest dd,.notice-changes p {white-space:pre-wrap}
.notice-changes {margin-top:12px;padding:10px 12px;background:var(--surface-secondary);border-radius:10px}
.notice-changes strong {display:block}
.notice-changes p + strong,.notice-changes strong + strong {margin-top:8px}
.notice-changes span {display:inline-block;font-weight:600;color:var(--hud-amber-text);width:1.6em}
.notice-changes strong:nth-of-type(2) ~ p span {color:var(--accent)}
</style>
