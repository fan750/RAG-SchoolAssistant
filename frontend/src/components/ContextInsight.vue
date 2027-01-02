<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { fetchAssignmentInsight, fetchSubmissionChecklist, type Insight } from "../api/insights";
import type { StudentCanvasTodoItem } from "../api/studentBoard";
import { useAuthStore } from "../composables/useAuthStore";
import { postNativeHudMessage } from "../composables/useHudTheme";
import { isSafeExternalUrl } from "../utils/campusFormat";
import CanvasDelivery from "./workbench/CanvasDelivery.vue";
import MagpieIcon from "./ui/MagpieIcon.vue";

const props = defineProps<{
  todo: StudentCanvasTodoItem;
  expanded?: boolean;
  allowDelivery?: boolean;
  initialFiles?: readonly File[];
}>();
const emit = defineEmits<{ close: []; submitted: [] }>();
const auth = useAuthStore();
const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const opened = ref(false);
const visible = computed(() => props.expanded || opened.value);
const confirmed = ref(false);
const insight = ref<Insight | null>(null);
const loading = ref(false);
const retry = ref(0);
const checklist = ref<readonly { text: string; quote: string }[]>([]);
const checked = ref<number[]>([]);
const showList = ref(false);
const generating = ref(false);
const listNotice = ref("");
const quoted = ref<number>();
const canGenerate = computed(() => insight.value?.status === "ok"
  && !!insight.value.modelName && !!insight.value.original.trim());
const method = computed(() => insight.value?.facts.find(f => f.label === "提交方式")?.text);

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
  if (confirmed.value) return "已交";
  if (props.todo.submissionKnown === false) return "提交待确认";
  return props.todo.submitted ? "已交" : "未交";
});

let sourceSignal: AbortSignal;

// A board refresh replaces the row object. Only a different assignment should reset the reading position.
watch(
  [visible, () => props.todo.courseId, () => props.todo.id, auth.authVersion, retry],
  async (_, __, onCleanup) => {
    confirmed.value = false;
    insight.value = null;
    checklist.value = [];
    checked.value = [];
    quoted.value = undefined;
    showList.value = generating.value = false;
    listNotice.value = "";
    const { courseId, id } = props.todo;
    loading.value = false;
    if (!visible.value || !courseId) return;
    loading.value = true;
    const controller = new AbortController();
    sourceSignal = controller.signal;
    onCleanup(() => controller.abort());
    const result = await fetchAssignmentInsight(courseId, id, { signal: controller.signal }).catch(() => null);
    if (controller.signal.aborted) return;
    if (result?.ok) insight.value = result.value;
    loading.value = false;
  },
  { immediate: true },
);

async function toggleChecklist() {
  if (checklist.value.length) {
    showList.value = !showList.value;
    return;
  }
  const original = insight.value!.original;
  if (original.length > 12000) {
    listNotice.value = "正文超过 12000 字，请直接核对作业原文。";
    return;
  }
  const signal = sourceSignal;
  generating.value = true;
  listNotice.value = "";
  const result = await fetchSubmissionChecklist(original, signal).catch(() => null);
  if (signal.aborted) return;
  generating.value = false;
  if (!result?.ok || result.value.status === "unavailable") {
    listNotice.value = "清单生成失败，请核对作业原文。";
  } else if (result.value.status === "empty") {
    listNotice.value = "正文没有明确的提交要求，请核对附件。";
  } else {
    checklist.value = result.value.items;
    showList.value = true;
  }
}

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
      :class="{ 'pt-2': !expanded, 'checklist-view': showList }"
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
      <CanvasDelivery
        v-if="local && allowDelivery && todo.courseId && insight?.submissionTypes?.length"
        :key="'deliver-' + todo.id" :todo="todo" :methods="insight.submissionTypes"
        :initial-files="initialFiles ?? []" :original="insight.original"
        @submitted="confirmed = true; emit('submitted')"
      />
      <dl v-if="showList" class="flex flex-wrap gap-x-3 text-xs text-muted">
        <template v-if="due">
          <dt class="sr-only">截止时间</dt>
          <dd class="tabular-nums">{{ due }} 截止</dd>
        </template>
        <dt class="sr-only">提交状态</dt>
        <dd>{{ submission }}</dd>
        <template v-if="method">
          <dt class="sr-only">提交方式</dt>
          <dd>{{ method }}</dd>
        </template>
      </dl>
      <dl v-else class="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1.5">
        <template v-if="due">
          <dt class="text-muted">截止时间</dt>
          <dd class="font-medium tabular-nums">{{ due }}</dd>
        </template>
        <dt class="text-muted">提交状态</dt>
        <dd class="flex items-center gap-2">
          {{ submission }}
          <button v-if="canGenerate" type="button" data-testid="ai-checklist"
            class="checklist-trigger ml-auto" :disabled="generating"
            :title="checklist.length ? '切换清单与原文摘录' : '将这份作业正文发给已配置的 AI 模型，不含附件'"
            @click="toggleChecklist">
            <MagpieIcon v-if="generating" name="sync" class="motion-safe:animate-spin" :size="12" />
            {{ generating ? "整理中…" : "AI 提交清单" }}
          </button>
        </dd>
        <template v-for="fact in insight?.facts" :key="fact.label">
          <dt class="text-muted">{{ fact.label }}</dt>
          <dd>{{ fact.text }}</dd>
        </template>
      </dl>
      <p v-if="listNotice" role="status" class="text-xs text-muted">{{ listNotice }}</p>
      <Transition name="hud-reveal">
        <section v-if="showList" aria-label="AI 提交清单" data-testid="submission-checklist">
          <div class="mb-1 flex items-center gap-2 text-xs text-muted">
            <span class="font-medium text-foreground">AI 提交清单</span>
            <span role="status" class="tabular-nums">{{ checked.length }}/{{ checklist.length }} 已核对</span>
            <button type="button" data-testid="ai-checklist" class="ml-auto cursor-pointer hover:text-foreground"
              @click="toggleChecklist">查看摘录</button>
          </div>
          <ul>
            <li v-for="(item, index) in checklist" :key="index">
              <div class="flex items-start gap-2 py-0.5">
                <label class="flex min-w-0 flex-1 cursor-pointer items-start gap-2">
                  <input v-model="checked" type="checkbox" :value="index" class="mt-1 shrink-0 cursor-pointer" />
                  <span :class="{ 'text-muted line-through': checked.includes(index) }">{{ item.text }}</span>
                </label>
                <button type="button" class="shrink-0 cursor-pointer py-0.5 text-xs text-muted hover:text-foreground"
                  :aria-label="'核对原句 · ' + item.text" :aria-expanded="quoted === index"
                  @click="quoted = quoted === index ? undefined : index">
                  {{ quoted === index ? "收起" : "原句" }}
                </button>
              </div>
              <blockquote v-if="quoted === index" class="ml-5 rounded-md bg-[var(--hud-pill)] px-2 py-1.5 text-xs leading-relaxed text-muted">{{ item.quote }}</blockquote>
            </li>
          </ul>
        </section>
      </Transition>
      <p v-if="loading" class="text-xs text-muted" role="status">正在读取作业要求…</p>
      <p v-else-if="!insight || insight.notice" class="text-xs text-muted" role="status">
        {{ insight?.notice || "还没读到作业要求" }}
      </p>
      <details v-if="insight?.original" :key="todo.id" :open="!showList && !insight.facts.length">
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

<style scoped>
.checklist-view { line-height: 1.5; }
.checklist-view > :not(:last-child) { margin-block-end: 8px; }
.checklist-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: var(--hud-pill);
  color: var(--hud-ink-2);
  padding: 3px 8px;
  border-radius: 6px;
  line-height: 18px;
  font-size: 12px;
  cursor: pointer;
}
.checklist-trigger:hover { background: var(--hud-pill-hover); color: var(--foreground); }
.checklist-trigger:disabled { cursor: progress; }
input[type="checkbox"] { accent-color: var(--desk-mint); }
</style>
