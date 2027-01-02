<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { p, parseList, requestJson } from "../../api/guards";
import type { StudentBoardData } from "../../api/studentBoard";
import { useAuthStore } from "../../composables/useAuthStore";
import { isMacDesktop, postNativeHudMessage } from "../../composables/useHudTheme";
import { calendarFile, parseSchedule, scheduleConflicts, type ScheduleItem } from "../../utils/schedule";
import { safeReadStorage } from "../../utils/storage";
import HButton from "../ui/HButton.vue";
import HModal from "../ui/HModal.vue";
import MagpieIcon from "../ui/MagpieIcon.vue";

const props = defineProps<{ board: StudentBoardData; now: Date; embedded?: boolean }>();
const emit = defineEmits<{ close: []; source: [input: File | string] }>();
const auth = useAuthStore();
const key = computed(() => {
  const owner = auth.currentUser.value?.userId ?? (props.board.isDemoData ? "demo" : null);
  return owner && `tongji-hud:schedule:${owner}`;
});
const open = ref(false);
const source = ref("");
const image = ref("");
const reading = ref(false);
const error = ref("");
const picker = ref<HTMLInputElement>();
const editor = ref<HTMLTextAreaElement>();
const draft = ref(parseSchedule("", props.now));
const saved = ref<readonly ScheduleItem[]>([]);
const conflicts = computed(() => scheduleConflicts(draft.value, saved.value, props.board));
const invalidTime = computed(() => draft.value.end && draft.value.end <= draft.value.start);
const ready = computed(() => draft.value.title.trim() && draft.value.date && draft.value.start && !invalidTime.value);
const itemParser = p.object("ScheduleItem", {
  id: p.reqStr("id"), title: p.reqStr("title"), date: p.reqStr("date"),
  start: p.reqStr("start"), end: p.str("end"), place: p.str("place"),
});

function loadItems() {
  const value = key.value && safeReadStorage(key.value);
  saved.value = [];
  if (!value) return;
  try {
    const result = parseList(JSON.parse(value), itemParser);
    if (result.ok) saved.value = result.value;
  } catch {
    error.value = "无法读取本机日程";
  }
}

function store(items: readonly ScheduleItem[]) {
  if (!key.value) return;
  try {
    localStorage.setItem(key.value, JSON.stringify(items));
    saved.value = items;
    error.value = "";
  } catch {
    error.value = "未能保存，请检查本机存储空间";
  }
}

function save() {
  if (!ready.value || !key.value) return;
  const next = { ...draft.value, id: crypto.randomUUID() };
  store([...saved.value, next].sort((a, b) => (a.date + a.start).localeCompare(b.date + b.start)));
  if (!error.value) reset();
}

function exportCalendar(item: ScheduleItem) {
  const content = calendarFile(item, props.now);
  if (isMacDesktop() && postNativeHudMessage({ action: "saveCalendar", content })) return;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type: "text/calendar;charset=utf-8" }));
  link.download = item.title + ".ics";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function reset() {
  source.value = "";
  image.value = "";
  error.value = "";
  draft.value = parseSchedule("", props.now);
  reading.value = false;
}

function close() {
  open.value = false;
  reset();
  emit("close");
}

function applyText(text: string) {
  source.value = text;
  draft.value = parseSchedule(text, props.now);
}

function acceptDrop(input: File | string) {
  emit("source", input);
  reset();
  loadItems();
  open.value = true;
  if (typeof input === "string") return applyText(input);
  const reader = new FileReader();
  reader.onerror = () => { error.value = "文件读取失败"; };
  reader.onload = () => {
    if (typeof reader.result !== "string" || !open.value) return;
    if (input.type === "text/plain") return applyText(reader.result);
    image.value = reader.result;
    if (isMacDesktop()) void recognize("mac");
  };
  if (input.type === "text/plain") reader.readAsText(input);
  else if (["image/png", "image/jpeg", "image/webp"].includes(input.type)) reader.readAsDataURL(input);
  else error.value = "请选择 PNG、JPEG、WebP 截图或文本文件";
}

async function recognize(reader: "mac" | "model") {
  const screenshot = image.value;
  reading.value = true;
  error.value = "";
  try {
    const result = await requestJson("/api/v1/insights/schedule-image", p.object("Screenshot", { text: p.str("text") }), {
      jsonBody: { reader, image: screenshot },
    });
    if (screenshot !== image.value) return;
    if (!result.ok) error.value = result.reason;
    else if (!result.value.text) error.value = reader === "mac" ? "本机未读到文字" : "模型未读到通知，请核对截图或粘贴文字";
    else applyText(result.value.text);
  } catch {
    if (screenshot === image.value) error.value = "识别服务暂时不可用，可粘贴通知文字";
  } finally {
    if (screenshot === image.value) reading.value = false;
  }
}

function onInput(event: Event) {
  if (event.target instanceof HTMLTextAreaElement) applyText(event.target.value);
}

function onPaste(event: ClipboardEvent) {
  const file = event.clipboardData?.files[0];
  if (!file) return;
  event.preventDefault();
  acceptDrop(file);
}

function onDrop(event: DragEvent) {
  const transfer = event.dataTransfer;
  if (transfer) acceptDrop(transfer.files[0] ?? transfer.getData("text/plain"));
}

function onExternalDrop(event: Event) {
  if (event instanceof CustomEvent && (typeof event.detail === "string" || event.detail instanceof File)) {
    acceptDrop(event.detail);
  }
}

watch(open, visible => {
  if (visible && !props.embedded) editor.value?.focus();
}, { flush: "post" });
watch(key, (_, previous) => {
  if (previous) reset();
  loadItems();
});
onMounted(() => {
  if (!props.embedded) window.addEventListener("hud-schedule-drop", onExternalDrop);
});
onUnmounted(() => window.removeEventListener("hud-schedule-drop", onExternalDrop));
defineExpose({ acceptDrop });
</script>

<template>
  <button v-if="!embedded" type="button" class="button button--ghost button--sm !px-2 !text-xs"
    data-testid="schedule-inbox" @click="acceptDrop('')" @dragover.prevent @drop.prevent.stop="onDrop">
    <MagpieIcon name="plus" :size="13" />日程
  </button>
  <component :is="embedded ? 'section' : HModal" v-if="open" :open="open" title="我的日程"
    v-bind="embedded ? { class: 'hud-bare-scroll max-h-full overflow-y-auto text-foreground' } : {}" @close="close">
    <div class="space-y-3 pb-3 text-xs" @paste="onPaste" @dragover.prevent @drop.prevent.stop="onDrop">
      <div v-if="embedded" class="flex items-center justify-between">
        <strong>我的日程</strong>
        <HButton size="sm" variant="ghost" @click="close">关闭</HButton>
      </div>
      <div class="rounded-xl bg-surface-secondary p-3">
        <img v-if="image" :src="image" class="mb-2 max-h-32 w-full object-contain" alt="通知截图" />
        <textarea ref="editor" class="w-full resize-y text-[13px]" rows="2" aria-label="通知文字" :value="source" :disabled="reading"
          placeholder="拖入或粘贴通知、截图，也可以输入「明天下午两点在南楼 310 开会」"
          @input="onInput" />
        <div class="mt-1 flex items-center gap-2">
          <input ref="picker" hidden type="file" accept="image/png,image/jpeg,image/webp,text/plain"
            @change="picker?.files?.[0] && acceptDrop(picker.files[0])" />
          <HButton size="sm" color="default" :disabled="reading" @click="picker?.click()">选择截图</HButton>
          <span v-if="reading" role="status">正在识别…</span>
          <HButton v-else-if="image" size="sm" variant="flat" @click="recognize('model')">发送截图给 AI 识别</HButton>
        </div>
      </div>
      <form class="space-y-3" @submit.prevent="save">
        <div class="grid grid-cols-2 gap-2">
          <label>标题<input v-model.trim="draft.title" required /></label>
          <label>地点<input v-model.trim="draft.place" /></label>
        </div>
        <div class="grid grid-cols-[1.4fr_1fr_1fr] gap-2">
          <label>日期<input v-model="draft.date" required type="date" /></label>
          <label>开始<input v-model="draft.start" required type="time" /></label>
          <label>结束<input v-model="draft.end" type="time" /></label>
        </div>
        <p v-if="invalidTime" role="alert">结束时间须晚于开始时间</p>
        <div v-else-if="draft.date && draft.start" role="status">
          <p v-if="conflicts.names.length" class="text-warning-soft-foreground">与{{ conflicts.names.join("、") }}时间冲突</p>
          <p v-if="!conflicts.checked" class="text-muted">尚未加载当天课表</p>
        </div>
        <div class="flex items-center justify-end gap-3">
          <p v-if="error" role="alert" class="mr-auto text-danger-soft-foreground">{{ error }}</p>
          <HButton v-if="key" type="submit" size="sm" :disabled="!ready || reading">保存到本机</HButton>
          <HButton v-else size="sm" @click="auth.loginOrManage()">登录后保存</HButton>
        </div>
      </form>
      <article v-for="item in saved" :key="item.id" class="flex items-center gap-1 border-t border-divider pt-2">
        <div class="mr-auto min-w-0 break-words">
          <strong>{{ item.title }}</strong>
          <p class="mt-1 text-muted">{{ item.date }} {{ item.start }}{{ item.end ? '–' + item.end : '' }} {{ item.place }}</p>
        </div>
        <HButton size="sm" variant="ghost" @click="exportCalendar(item)">导出日历</HButton>
        <HButton size="sm" variant="ghost" color="danger" @click="store(saved.filter(entry => entry.id !== item.id))">移除</HButton>
      </article>
    </div>
  </component>
</template>

<style scoped>
label { min-width: 0; color: var(--muted); }
label input {
  width: 100%;
  min-width: 0;
  display: block;
  margin-top: 4px;
  padding: 7px 8px;
  border-radius: 8px;
  background: var(--surface-secondary);
  color: var(--foreground);
  font-size: 13px;
}
</style>
