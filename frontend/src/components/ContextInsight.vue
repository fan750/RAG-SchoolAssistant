<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { fetchAssignmentInsight, type Insight } from "../api/insights";
import type { StudentCanvasTodoItem } from "../api/studentBoard";
import { useAuthStore } from "../composables/useAuthStore";
import { postNativeHudMessage } from "../composables/useHudTheme";
import { isSafeExternalUrl } from "../utils/campusFormat";
import MagpieIcon from "./ui/MagpieIcon.vue";

const props = defineProps<{
  todo: StudentCanvasTodoItem;
  expanded?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();
const auth = useAuthStore();
const opened = ref(false);
const visible = computed(() => props.expanded || opened.value);
const insight = ref<Insight | null>(null);
const loading = ref(false);
const retry = ref(0);

const sourceUrl = computed(() => {
  const url = insight.value?.sourceUrl || props.todo.url;
  return isSafeExternalUrl(url) ? url : null;
});
const due = computed(() => {
  const date = Date.parse(insight.value?.dueAt ?? props.todo.dueAt ?? "");
  if (!Number.isFinite(date)) return props.todo.dueLabel;
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(date);
});
const submission = computed(() => {
  if (props.todo.submissionKnown === false) return "提交待确认";
  return props.todo.submitted ? "已交" : "未交";
});

// A board refresh replaces the row object. Only a different assignment should reset the reading position.
watch(
  [visible, () => props.todo.courseId, () => props.todo.id, auth.authVersion, retry],
  async (_, __, onCleanup) => {
    insight.value = null;
    const { courseId, id } = props.todo;
    loading.value = false;
    if (!visible.value || !courseId) return;
    loading.value = true;
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    const result = await fetchAssignmentInsight(courseId, id, { signal: controller.signal }).catch(() => null);
    if (controller.signal.aborted) return;
    if (result?.ok) insight.value = result.value;
    loading.value = false;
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
</script>

<template>
  <button
    v-if="!expanded"
    type="button"
    class="inline-flex items-center gap-1 text-xs font-medium text-muted hover:text-foreground"
    :aria-expanded="opened"
    data-testid="insight-toggle"
    @click="opened = !opened"
  >
    {{ opened ? "收起" : "看要求" }}
  </button>
  <Transition name="hud-reveal">
    <section
      v-if="visible"
      class="min-w-0 space-y-3 text-[13px] leading-relaxed text-foreground [overflow-wrap:anywhere]"
      :class="{ 'pt-2': !expanded }"
      :aria-label="todo.title"
      :aria-busy="loading"
      data-testid="context-insight"
      @keydown.esc.stop="close"
    >
      <header v-if="expanded" class="flex items-start justify-between gap-3">
        <div class="min-w-0">
          <p class="text-xs text-muted">{{ todo.courseName }}</p>
          <h3 class="text-sm font-semibold">{{ todo.title }}</h3>
        </div>
        <button type="button" aria-label="关闭详情" class="shrink-0 p-1 text-muted hover:text-foreground" @click="close">
          <MagpieIcon name="close" :size="15" />
        </button>
      </header>
      <dl class="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1.5">
        <template v-if="due">
          <dt class="text-muted">截止时间</dt>
          <dd class="font-medium tabular-nums">{{ due }}</dd>
        </template>
        <dt class="text-muted">提交状态</dt>
        <dd>{{ submission }}</dd>
        <template v-for="fact in insight?.facts" :key="fact.label">
          <dt class="text-muted">{{ fact.label }}</dt>
          <dd>{{ fact.text }}</dd>
        </template>
      </dl>
      <p v-if="loading" class="text-xs text-muted" role="status">正在读取作业要求…</p>
      <p v-else-if="!insight || insight.notice" class="text-xs text-muted" role="status">
        {{ insight?.notice || "还没读到作业要求" }}
      </p>
      <details v-if="insight?.original" :key="todo.id" :open="!insight.facts.length">
        <summary class="cursor-pointer text-xs text-muted hover:text-foreground">作业原文</summary>
        <p class="mt-2 whitespace-pre-wrap">{{ insight.original }}</p>
      </details>
      <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-accent-soft-foreground">
        <button v-if="insight?.status === 'login_required'" type="button" @click="auth.loginOrManage('canvas')">登录同济</button>
        <button v-else-if="!loading && todo.courseId && (!insight || insight.status === 'unavailable')" type="button" @click="retry++">重试</button>
        <a v-if="sourceUrl" :href="sourceUrl" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 hover:underline" @click="openSource">
          打开 Canvas<MagpieIcon name="open" :size="12" />
        </a>
      </div>
    </section>
  </Transition>
</template>
