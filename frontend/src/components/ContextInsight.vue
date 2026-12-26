<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";

import { askSource, fetchAssignmentInsight, fetchNoticeInsight, type Insight, type NoticeSource } from "../api/insights";
import type { StudentCanvasTodoItem } from "../api/studentBoard";
import { useAuthStore } from "../composables/useAuthStore";
import { postNativeHudMessage } from "../composables/useHudTheme";
import { isSafeExternalUrl } from "../utils/campusFormat";
import MagpieIcon from "./ui/MagpieIcon.vue";

const props = defineProps<{
  todo?: StudentCanvasTodoItem;
  notice?: NoticeSource;
  expanded?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const opened = ref(false);
const visible = computed(() => props.expanded || opened.value);
const insight = ref<Insight | null>(null);
const loading = ref(false);
const failed = ref(false);
const retry = ref(0);
const question = ref("");
const showFollowup = ref(false);
const queryField = ref<HTMLInputElement | null>(null);

const title = computed(() => props.todo?.title ?? props.notice?.title);
const sourceUrl = computed(() => {
  const url = insight.value?.sourceUrl || props.todo?.url || props.notice?.url;
  return url && isSafeExternalUrl(url) ? url : null;
});
const due = computed(() => {
  const date = Date.parse(insight.value?.dueAt ?? props.todo?.dueAt ?? "");
  if (!Number.isFinite(date)) return props.todo?.dueLabel;
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(date);
});
const original = computed(() => insight.value?.original || props.notice?.text || "");
const needsLogin = computed(() => insight.value?.status === "login_required");
const warning = computed(() => {
  if (loading.value) return "";
  if (insight.value?.notice) return insight.value.notice;
  if (!insight.value) return props.todo ? "还没读到作业要求" : "暂时无法提炼公告";
  return "";
});

// A board refresh replaces the row object. Only a different source should reset this reading position.
watch(
  [visible, () => props.todo?.courseId, () => props.todo?.id, () => props.notice?.title,
   () => props.notice?.text, () => props.notice?.url, auth.authVersion, retry],
  async (_, __, onCleanup) => {
    insight.value = null;
    failed.value = false;
    loading.value = false;
    question.value = "";
    showFollowup.value = false;
    if (!visible.value) return;
    const { todo, notice } = props;
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    const options = { signal: controller.signal };
    const request = todo?.courseId
      ? fetchAssignmentInsight(todo.courseId, todo.id, options)
      : notice ? fetchNoticeInsight(notice, options) : null;
    if (!request) return;
    loading.value = true;
    try {
      const result = await request;
      if (controller.signal.aborted) return;
      if (result.ok) insight.value = result.value;
      else failed.value = true;
    } catch {
      if (!controller.signal.aborted) failed.value = true;
    } finally {
      if (!controller.signal.aborted) loading.value = false;
    }
  },
  { immediate: true },
);

function close(): void {
  opened.value = false;
  emit("close");
}

function openSource(event: MouseEvent): void {
  if (sourceUrl.value && postNativeHudMessage({ action: "openExternal", url: sourceUrl.value })) {
    event.preventDefault();
  }
}

watch(showFollowup, (show) => { if (show) queryField.value?.focus(); }, { flush: "post" });

// Typing only searches the open document. A model request requires an explicit click.
const matches = computed(() => {
  const term = question.value.trim().toLowerCase().replace(/[？?]+$/u, "");
  if (!term) return [];
  if (props.todo && due.value && /截止|几号|几点|何时|什么时候|哪天|deadline/u.test(term)) return [due.value];
  const passages = [...original.value.split(/\n+|(?<=[。！？；])|(?<=[.!?;])\s+/u), ...(props.notice?.attachments ?? [])];
  const exact = passages.filter(line => line.toLowerCase().includes(term));
  if (exact.length) return exact;
  const topic = [
    { ask: /谁|对象|年级|参加|资格|适用/u, find: /适用对象|仅限|面向|毕业班|年级/u },
    { ask: /截止|几号|几点|何时|什么时候|哪天|deadline/u, find: /截止时间|截止|截至|最晚|deadline/iu },
    { ask: /材料|附件|模板/u, find: /材料|附件|模板/u },
    { ask: /格式|多长|页|命名|字数/u, find: /格式|命名|字数|页|pdf|zip|docx?|pages?/iu },
    { ask: /怎么交|如何提交|哪里交|在哪交|如何办/u, find: /提交方式|办理方式/u },
    { ask: /交什么|提交|上交|文件/u, find: /提交要求|所需材料|上传|上交|交付/u },
    { ask: /做什么|要求|目标/u, find: /作业目标|提交要求|办理方式/u },
  ].find(({ ask }) => ask.test(term));
  if (!topic) return [];
  const facts = insight.value?.facts.filter(f => topic.find.test(f.label)).map(f => f.text) ?? [];
  if (facts.length) return facts;
  return passages.filter(line => topic.find.test(line));
});

const sending = ref(false);
const modelReply = ref("");
let request: AbortController | undefined;
const excerpt = computed(() => (matches.value.length
  ? matches.value.join("\n")
  : original.value).slice(0, 6000));

watch([question, showFollowup, original], () => {
  request?.abort();
  sending.value = false;
  modelReply.value = "";
});
onUnmounted(() => request?.abort());

async function askModel(): Promise<void> {
  const controller = new AbortController();
  request = controller;
  sending.value = true;
  const result = await askSource(question.value.trim(), excerpt.value, controller.signal).catch(() => null);
  if (controller.signal.aborted) return;
  sending.value = false;
  modelReply.value = result?.ok && result.value.answer
    ? result.value.answer : "模型暂不可用，可直接核对原文";
}
</script>

<template>
  <button
    v-if="!expanded"
    type="button"
    class="inline-flex items-center gap-1 text-xs font-medium text-accent-soft-foreground hover:underline"
    :aria-expanded="opened"
    data-testid="insight-toggle"
    @click="opened = !opened"
  >
    <MagpieIcon name="context" :size="13" />
    {{ opened ? "收起" : todo ? "看要求" : "和我有关吗" }}
  </button>
  <slot v-if="!visible" />
  <Transition name="hud-reveal">
    <section
      v-if="visible"
      class="min-w-0 space-y-3 text-[13px] leading-relaxed text-foreground [overflow-wrap:anywhere]"
      :class="{ 'pt-2': !expanded }"
      :aria-label="title"
      :aria-busy="loading"
      data-testid="context-insight"
      @keydown.esc.stop="showFollowup ? showFollowup = false : close()"
    >
      <header v-if="expanded" class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p v-if="todo" class="text-xs text-muted">{{ todo.courseName }}</p>
          <h3 class="font-semibold text-sm">{{ title }}</h3>
        </div>
        <button type="button" aria-label="关闭详情" class="shrink-0 p-1 text-muted hover:text-foreground" @click="close">
          <MagpieIcon name="close" :size="15" />
        </button>
      </header>
      <dl class="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-2">
        <template v-if="due">
          <dt class="text-muted">截止时间</dt>
          <dd class="font-medium tabular-nums">{{ due }}</dd>
        </template>
        <template v-for="fact in insight?.facts" :key="fact.label">
          <dt class="text-muted">{{ fact.label }}</dt>
          <dd>{{ fact.text }}</dd>
        </template>
        <template v-if="notice?.attachments?.length">
          <dt class="text-muted">附件</dt>
          <dd>{{ notice.attachments.join("、") }}</dd>
        </template>
      </dl>
      <p v-if="loading" class="text-xs text-muted" role="status">{{ todo ? "正在读取作业要求…" : "正在梳理公告…" }}</p>
      <p v-else-if="warning" class="text-xs text-muted" role="status">{{ warning }}</p>
      <details v-if="original" :key="title" :open="!loading && !insight?.facts.length" class="text-xs">
        <summary class="cursor-pointer text-muted hover:text-foreground">核对原文</summary>
        <p class="mt-2 max-h-52 overflow-y-auto whitespace-pre-wrap leading-relaxed">{{ original }}</p>
      </details>
      <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-accent-soft-foreground">
        <button v-if="needsLogin" type="button" @click="auth.loginOrManage(todo ? 'canvas' : 'jw')">登录同济</button>
        <button v-else-if="failed || insight?.status === 'unavailable'" type="button" @click="retry++">重试</button>
        <button v-if="original" type="button" :aria-expanded="showFollowup" class="hover:underline" @click="showFollowup = !showFollowup">
          {{ showFollowup ? "收起追问" : "追问原文" }}
        </button>
        <a v-if="sourceUrl" :href="sourceUrl" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 hover:underline" @click="openSource">
          {{ todo ? "打开 Canvas" : "打开公告" }}<MagpieIcon name="open" :size="12" />
        </a>
      </div>
      <div v-if="showFollowup" class="space-y-2">
        <input ref="queryField" v-model="question" maxlength="500" type="search" aria-label="追问原文"
          class="w-full rounded-xl bg-default px-3 py-2 text-xs focus-visible:outline-accent"
          :placeholder="todo ? '问格式、截止时间或查关键词' : '问适用对象、材料或查关键词'" />
        <div v-if="question.trim()" role="status" class="max-h-48 overflow-y-auto text-xs leading-relaxed">
          <p v-for="(match, i) in matches" :key="i">{{ match }}</p>
          <p v-if="!matches.length" class="text-muted">原文中未找到对应内容</p>
          <template v-if="insight?.modelName && excerpt">
            <button type="button" :disabled="sending" class="mt-2 text-accent-soft-foreground hover:underline"
              data-testid="ask-source-model" @click="askModel">
              {{ sending ? "回答中…" : `将问题和${matches.length ? '匹配段落' : '原文节选'}发给 ${insight.modelName}` }}
            </button>
            <p v-if="modelReply" class="mt-2 whitespace-pre-wrap">{{ modelReply }}</p>
          </template>
        </div>
      </div>
    </section>
  </Transition>
</template>
