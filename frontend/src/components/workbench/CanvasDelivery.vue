<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from "vue";
import { canvasDelivery, type Review } from "../../api/canvasDelivery";
import type { StudentCanvasTodoItem } from "../../api/studentBoard";
import { MAX_UPLOAD_BYTES } from "../../utils/fileChecks";
import MagpieIcon from "../ui/MagpieIcon.vue";
import FileChecks from "./FileChecks.vue";

const props = defineProps<{
  todo: StudentCanvasTodoItem;
  original: string;
  methods: readonly string[];
  initialFiles: readonly File[];
}>();
const emit = defineEmits<{ submitted: [] }>();
const options = [
  { id: "online_upload", label: "文件" },
  { id: "online_text_entry", label: "文本" },
  { id: "online_url", label: "链接" },
].filter(item => props.methods.includes(item.id));
const method = ref(options[0]?.id);
const files = shallowRef(props.initialFiles);
const body = ref("");
const picker = ref<HTMLInputElement>();
const api = canvasDelivery(props.todo.courseId!, props.todo.id);
type State = { phase: "closed" | "edit" | "checking" }
  | { phase: "preview" | "waiting" | "pending"; review: Review }
  | { phase: "done"; time: string; attempt: number };
const state = shallowRef<State>({ phase: files.value.length ? "edit" : "closed" });
const notice = ref("");
const editing = computed(() => state.value.phase === "edit");
const ready = computed(() => method.value === "online_upload" ? files.value.length > 0 : !!body.value.trim());
let disposed = false;

function edit() {
  if (state.value.phase === "preview") void api.discard(state.value.review.ticket);
  state.value = { phase: "edit" };
  notice.value = "";
}

onBeforeUnmount(() => {
  disposed = true;
  if (state.value.phase === "preview") void api.discard(state.value.review.ticket);
});

function add(list: FileList | null) {
  if (!list?.length || !options.some(o => o.id === "online_upload")) return;
  if (state.value.phase === "closed") edit();
  if (!editing.value || method.value !== "online_upload") return;
  notice.value = "";
  files.value = [...files.value, ...list];
  if (picker.value) picker.value.value = "";
}

async function preview() {
  notice.value = "";
  if (method.value === "online_upload" && files.value.reduce((n, file) => n + file.size, 0) > MAX_UPLOAD_BYTES) {
    notice.value = "文件总大小超过 25 MiB，请在 Canvas 原站提交。";
    return;
  }
  state.value = { phase: "checking" };
  const material = method.value === "online_upload" ? { files: files.value }
    : method.value === "online_url" ? { url: body.value.trim() } : { text: body.value };
  const result = await api.preview(material).catch(() => null);
  if (!result?.ok) {
    state.value = { phase: "edit" };
    notice.value = result?.reason || "预检失败，请检查网络和文件后重试。";
    return;
  }
  const review = result.value;
  if (disposed || String(review.course) !== props.todo.courseId || String(review.assignment) !== props.todo.id) {
    void api.discard(review.ticket);
    state.value = { phase: "edit" };
    notice.value = "作业已变化，请重新打开详情。";
    return;
  }
  state.value = { phase: "preview", review };
}

async function confirm() {
  const current = state.value;
  if (current.phase !== "preview" && current.phase !== "pending") return;
  const { review } = current;
  state.value = { phase: "waiting", review };
  const response = await api.confirm(current.phase === "preview" ? "submit" : "receipt", review.ticket).catch(() => null);
  if (response && "rejected" in response) {
    state.value = current.phase === "preview" ? { phase: "edit" } : current;
    notice.value = response.rejected;
    return;
  }
  if (response?.status === "submitted" && response.time && response.attempt === review.attempt + 1) {
    state.value = { phase: "done", time: response.time, attempt: response.attempt };
    emit("submitted");
    return;
  }
  state.value = { phase: "pending", review };
  notice.value = "尚未确认收到本次作业，请先核对提交记录。";
}
</script>

<template>
  <div v-if="method" class="delivery" :class="{ composing: state.phase !== 'closed' && state.phase !== 'done' }" data-testid="canvas-delivery" @drop.stop.prevent="add($event.dataTransfer?.files ?? null)" @dragover.prevent.stop>
    <button v-if="state.phase === 'closed'" type="button" class="action" @click="edit">
      {{ todo.submitted ? "准备重新提交" : "提交作业" }}
    </button>
    <div v-else-if="state.phase === 'done'" class="flex items-center gap-2" role="status">
      <strong>Canvas 已确认</strong> 第 {{ state.attempt }} 次 · {{ new Date(state.time).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" }) }}
    </div>
    <template v-else>
      <div v-if="editing && options.length > 1" class="flex gap-1">
        <button v-for="option in options" :key="option.id" type="button" class="quiet"
          :aria-pressed="method === option.id" @click="method = option.id; body = ''; notice = ''">{{ option.label }}</button>
      </div>
      <template v-if="method === 'online_upload'">
        <input ref="picker" type="file" hidden multiple @change="add(picker?.files ?? null)" />
        <button v-if="editing && !files.length" class="target" type="button" @click="picker?.click()">拖入或选择文件</button>
        <div v-for="(file,i) in files" :key="i" class="flex items-center gap-2">
          <MagpieIcon name="doc" :size="15" />
          <span class="min-w-0 flex-1">{{ file.name }}</span>
          <small>{{ Math.ceil(file.size/1024) }} KB</small>
          <button v-if="editing" type="button" :aria-label="'移除 '+file.name" @click="files=files.filter((_,j)=>i!==j)">
            <MagpieIcon name="close" :size="14" />
          </button>
        </div>
        <FileChecks v-if="files.length && editing" :files="files" :original="original" />
      </template>
      <textarea v-else-if="editing" v-model="body" :rows="method==='online_url' ? 2 : 5"
        :aria-label="method==='online_url' ? '作业链接' : '作业正文'" :placeholder="method==='online_url' ? 'https://' : '填写作业正文'" />
      <p v-else class="whitespace-pre-wrap">{{ body }}</p>
      <div v-if="state.phase === 'preview'" class="review">
        <strong>{{ todo.courseName }} · {{ state.review.title }}</strong>
        <div>第 {{ state.review.attempt+1 }} 次提交
          <span v-if="state.review.remaining !== null"> · 剩 {{ state.review.remaining }} 次机会</span>
          <strong v-if="state.review.group"> · 代表小组提交</strong>
        </div>
      </div>
      <p v-if="notice" role="alert">{{ notice }}</p>
      <div class="flex items-center gap-2">
        <template v-if="editing">
          <button v-if="files.length && method==='online_upload'" type="button" class="quiet" @click="picker?.click()">添加文件</button>
          <button type="button" class="quiet" @click="state={phase:'closed'};files=[];body=''">取消</button>
          <button type="button" class="action ml-auto" :disabled="!ready" @click="preview">核对提交内容</button>
        </template>
        <template v-else-if="state.phase==='preview'">
          <button class="quiet" type="button" @click="edit">修改</button>
          <button class="action ml-auto" type="button" :disabled="state.review.remaining === 0" @click="confirm">
            {{ state.review.attempt ? "重新提交到 Canvas" : "提交到 Canvas" }}
          </button>
        </template>
        <button v-else-if="state.phase==='pending'" class="quiet" type="button" @click="confirm">核对提交记录</button>
        <span v-else role="status">{{ state.phase==='checking' ? "正在核对作业与材料…" : "正在等待 Canvas 回执…" }}</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.delivery { display:grid; gap:8px; font-size:13px; }
button { cursor:pointer; }
button:disabled { opacity:.52; cursor:default; }
.action,.quiet,.target,textarea,.review { border-radius:7px; padding:5px 10px; background:var(--hud-pill); }
.quiet:hover,.quiet[aria-pressed=true],.target:hover { background:var(--hud-pill-hover); }
.action { justify-self:start; color:var(--accent-soft-foreground); background:var(--accent-soft); font-weight:500; }
.action:hover { background:var(--accent-soft-hover); }
.target { padding:14px; }
small,[role=status] { color:var(--muted); }
[role=alert] { color:var(--desk-deadline); }
textarea { width:100%; resize:vertical; }
</style>
