<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import {
  AlertOctagon,
  ArchiveX,
  CheckCircle2,
  ExternalLink,
  FileDiff,
  FilePlus2,
  Layers,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  XCircle,
} from "lucide-vue-next";

import {
  type AdminImportItemPayload,
  fetchEntryVersionDetail,
  fetchPendingReviews,
  retryVersionIndex,
  reviewEntryVersion,
  submitAdminImport,
  withdrawEntry,
} from "../api/admin";
import OpsQualityAndEvalPanel from "../components/admin/OpsQualityAndEvalPanel.vue";
import HBadge from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import HCard from "../components/ui/HCard.vue";
import HModal from "../components/ui/HModal.vue";
import HSkeleton from "../components/ui/HSkeleton.vue";
import HTabs, { type TabItem } from "../components/ui/HTabs.vue";
import { useAuthStore } from "../composables/useAuthStore";
import {
  type AdminVersionDetail,
  SCENE_CODES,
  SCENE_LABELS,
  type SceneCode,
} from "../types/domain";

const auth = useAuthStore();
const controller = new AbortController();

const activeAdminTab = ref<string>("governance");
const adminTabs: readonly TabItem[] = [
  { id: "governance", label: "知识治理与审核" },
  { id: "ops_eval", label: "质量看板与 50 题评测" },
];

const pendingQueue = ref<readonly AdminVersionDetail[]>([]);
const queueLoading = ref(false);
const queueError = ref<string | null>(null);

const selectedVersion = ref<AdminVersionDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref<string | null>(null);

const editableFields = ref<Record<string, string>>({});
const reviewComment = ref("");
const actionLoading = ref(false);
const statusBanner = ref<string | null>(null);
const withdrawConfirmOpen = ref(false);

// Quick Import Modal state
const importModalOpen = ref(false);
const importTitle = ref("");
const importScene = ref<SceneCode>("lecture");
const importSourceUrl = ref("https://news.tongji.edu.cn/info/lecture-demo");
const importPublisher = ref("同济大学软件学院");
const importTime = ref("周五 14:00");
const importLocation = ref("四平路校区衷和楼报告厅");
const importRawText = ref("");
const importSimulateLowConfidence = ref(false);
const importSubmitting = ref(false);
const importError = ref<string | null>(null);

const isKbAdmin = computed(
  () =>
    auth.currentUser.value?.roles.includes("kb_admin") === true ||
    auth.currentUser.value?.roles.includes("sys_admin") === true,
);

const failedIndexCount = computed(
  () => pendingQueue.value.filter((item) => item.indexStatus === "failed").length,
);

const lowConfidenceTotal = computed(
  () => pendingQueue.value.filter((item) => item.lowConfidenceFields.length > 0).length,
);

function syncEditableFields(detail: AdminVersionDetail): void {
  const next: Record<string, string> = {};
  for (const [k, v] of Object.entries(detail.structuredFields)) {
    next[k] = v;
  }
  for (const field of detail.lowConfidenceFields) {
    if (next[field] === undefined) {
      next[field] = "";
    }
  }
  editableFields.value = next;
}

async function selectQueueItem(item: AdminVersionDetail): Promise<void> {
  selectedVersion.value = item;
  syncEditableFields(item);
  detailLoading.value = true;
  detailError.value = null;
  reviewComment.value = "";
  try {
    const res = await fetchEntryVersionDetail(item.entryId, item.versionId, {
      signal: controller.signal,
    });
    if (res.ok) {
      selectedVersion.value = res.value;
      syncEditableFields(res.value);
    } else {
      detailError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      detailError.value = "加载版本详情失败，已展示队列摘要。";
    }
  } finally {
    detailLoading.value = false;
  }
}

async function loadQueue(): Promise<void> {
  if (!auth.isAuthenticated.value || !isKbAdmin.value) {
    pendingQueue.value = [];
    selectedVersion.value = null;
    queueError.value = null;
    detailError.value = null;
    return;
  }
  queueLoading.value = true;
  queueError.value = null;
  try {
    const res = await fetchPendingReviews({ signal: controller.signal });
    if (res.ok) {
      pendingQueue.value = res.value;
      const first = res.value[0];
      if (first !== undefined) {
        const keep = res.value.find(
          (item) => item.versionId === selectedVersion.value?.versionId,
        );
        await selectQueueItem(keep ?? first);
      } else {
        selectedVersion.value = null;
      }
    } else {
      queueError.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      queueError.value = "暂未连接知识治理后端，或当前账号缺少 kb_admin 权限。";
    }
  } finally {
    queueLoading.value = false;
  }
}

async function handleReview(decision: "approve" | "reject"): Promise<void> {
  const current = selectedVersion.value;
  if (current === null) return;
  actionLoading.value = true;
  statusBanner.value = null;
  detailError.value = null;
  try {
    const confirmed: Record<string, string> = {};
    for (const [k, v] of Object.entries(editableFields.value)) {
      if (v.trim().length > 0) {
        confirmed[k] = v.trim();
      }
    }
    const res = await reviewEntryVersion(current.entryId, current.versionId, {
      decision,
      comment: reviewComment.value.trim() || undefined,
      confirmedFields: decision === "approve" ? confirmed : undefined,
    });
    if (res.ok) {
      selectedVersion.value = res.value;
      statusBanner.value =
        decision === "approve"
          ? `版本 v${res.value.versionNo} 已批准并原子切换发布（索引状态：${res.value.indexStatus}）。`
          : `版本 v${res.value.versionNo} 已驳回，现行公开版本保持不变。`;
      await loadQueue();
    } else {
      detailError.value = res.reason;
    }
  } catch {
    detailError.value = "审核操作请求失败。";
  } finally {
    actionLoading.value = false;
  }
}

async function handleRetryIndex(): Promise<void> {
  const current = selectedVersion.value;
  if (current === null) return;
  actionLoading.value = true;
  detailError.value = null;
  try {
    const res = await retryVersionIndex(current.entryId, current.versionId);
    if (res.ok) {
      selectedVersion.value = res.value;
      statusBanner.value = `索引重试完成，当前索引状态：${res.value.indexStatus}。`;
      await loadQueue();
    } else {
      detailError.value = res.reason;
    }
  } catch {
    detailError.value = "重试索引请求失败。";
  } finally {
    actionLoading.value = false;
  }
}

async function handleWithdraw(): Promise<void> {
  const current = selectedVersion.value;
  if (current === null) return;
  actionLoading.value = true;
  detailError.value = null;
  try {
    const res = await withdrawEntry(current.entryId);
    if (res.ok) {
      withdrawConfirmOpen.value = false;
      statusBanner.value = `条目「${current.title}」已下架并移出默认检索，历史归档记录已保留。`;
      await loadQueue();
    } else {
      detailError.value = res.reason;
    }
  } catch {
    detailError.value = "下架条目请求失败。";
  } finally {
    actionLoading.value = false;
  }
}

function applyVenueChangePreset(): void {
  importTitle.value = "同济周五人工智能前沿学术讲座（改址更新）";
  importScene.value = "lecture";
  importSourceUrl.value = "https://news.tongji.edu.cn/lectures/friday-ai-2026";
  importPublisher.value = "同济大学电子与信息工程学院";
  importTime.value = "周五 14:00";
  importLocation.value = "四平路校区衷和楼报告厅";
  importRawText.value =
    "【地点变更通知】原定于嘉定校区济事楼 417 举办的周五人工智能前沿学术讲座，时间仍为周五 14:00，地点变更为四平路校区衷和楼报告厅，请已报名同学按时到场。";
  importSimulateLowConfidence.value = true;
}

async function handleImportSubmit(): Promise<void> {
  const title = importTitle.value.trim();
  const sourceUrl = importSourceUrl.value.trim();
  const rawText = importRawText.value.trim();
  if (title.length === 0 || sourceUrl.length === 0 || rawText.length === 0) {
    importError.value = "请完整填写公告标题、原文链接与正文内容。";
    return;
  }
  importSubmitting.value = true;
  importError.value = null;
  try {
    const structured: Record<string, string> = {};
    if (importTime.value.trim().length > 0) structured["time"] = importTime.value.trim();
    if (importLocation.value.trim().length > 0) structured["location"] = importLocation.value.trim();

    const item: AdminImportItemPayload = {
      file_name: `${title.slice(0, 24)}.md`,
      title,
      scene: importScene.value,
      source_url: sourceUrl,
      publisher_unit: importPublisher.value.trim() || undefined,
      source_published_at: new Date().toISOString(),
      body_text: rawText,
      has_text_layer: true,
      structured_fields: structured,
      poster_confidences: importSimulateLowConfidence.value
        ? { time: 0.96, location: 0.72 }
        : undefined,
    };
    const res = await submitAdminImport([item]);
    if (res.ok) {
      importModalOpen.value = false;
      statusBanner.value = `已导入「${title}」，新版本已进入待审队列。`;
      await loadQueue();
    } else {
      importError.value = res.reason;
    }
  } catch {
    importError.value = "导入请求失败，请检查后端服务状态。";
  } finally {
    importSubmitting.value = false;
  }
}

watch(
  [() => auth.authVersion.value, () => auth.isAuthenticated.value, () => isKbAdmin.value],
  () => {
    if (!auth.isAuthenticated.value || !isKbAdmin.value) {
      pendingQueue.value = [];
      selectedVersion.value = null;
      queueError.value = null;
      detailError.value = null;
      return;
    }
    void loadQueue();
  },
);

onMounted(() => {
  if (!auth.isAuthenticated.value || !isKbAdmin.value) {
    pendingQueue.value = [];
    selectedVersion.value = null;
    queueError.value = null;
    detailError.value = null;
    return;
  }
  void loadQueue();
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section class="space-y-6">
    <!-- Header -->
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <p class="text-xs font-medium text-[#006FEE]">DES-02 &amp; DES-03 知识审核工作台</p>
        <h1 class="mt-0.5 text-2xl font-bold tracking-tight text-zinc-900">
          知识审核与系统治理
        </h1>
        <p class="mt-1 text-sm text-zinc-500">
          核对原文发布时间、结构化差异与低置信字段；批准时先完成向量化建索引再原子切换现行版本（BR-05 / BR-09）。
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <HButton variant="bordered" color="default" size="sm" @click="loadQueue()">
          <RefreshCw class="h-3.5 w-3.5" />
          刷新队列
        </HButton>
        <HButton
          variant="solid"
          color="primary"
          size="sm"
          data-testid="open-import-modal"
          @click="importModalOpen = true"
        >
          <FilePlus2 class="h-3.5 w-3.5" />
          快速导入公告 / 改址变更
        </HButton>
      </div>
    </div>

    <HTabs
      v-model="activeAdminTab"
      :items="adminTabs"
      aria-label="管理员工作台功能切换"
    />

    <!-- Role Notice if not kb_admin -->
    <HCard v-if="!auth.isAuthenticated.value || !isKbAdmin" tone="tinted">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-3">
          <ShieldAlert class="h-5 w-5 text-[#006FEE]" />
          <div class="text-xs">
            <p class="font-semibold text-zinc-900">需要知识库管理员（kb_admin）权限</p>
            <p class="text-zinc-500">
              请通过同济统一身份认证或 Mock 管理员演示登录以执行待审发布、索引重试、三路检索评测与敏感复核。
            </p>
          </div>
        </div>
        <HButton variant="solid" color="primary" size="sm" @click="auth.openAuthModal()">
          前往身份认证
        </HButton>
      </div>
    </HCard>

    <OpsQualityAndEvalPanel
      v-if="activeAdminTab === 'ops_eval'"
      :auto-load="auth.isAuthenticated.value && isKbAdmin"
    />

    <template v-else>
      <!-- Summary Strip -->
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <HCard>
          <p class="text-xs text-zinc-500">待审核版本队列</p>
          <p class="mt-1.5 text-2xl font-bold text-zinc-900 tabular-nums">
            {{ pendingQueue.length }}
          </p>
        </HCard>
        <HCard>
          <p class="text-xs text-zinc-500">低置信度海报/字段告警</p>
          <p class="mt-1.5 text-2xl font-bold text-rose-600 tabular-nums">
            {{ lowConfidenceTotal }}
          </p>
        </HCard>
        <HCard>
          <p class="text-xs text-zinc-500">索引构建失败待重试</p>
          <p class="mt-1.5 text-2xl font-bold text-amber-600 tabular-nums">
            {{ failedIndexCount }}
          </p>
        </HCard>
      </div>

    <div
      v-if="statusBanner"
      role="status"
      class="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800"
    >
      {{ statusBanner }}
    </div>

    <div
      v-if="queueError"
      role="alert"
      class="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700"
    >
      {{ queueError }}
    </div>

    <!-- 2-Column Workbench -->
    <div class="grid grid-cols-1 gap-6 lg:grid-cols-12 items-start">
      <!-- Pending Queue List -->
      <HCard class="lg:col-span-4" :padded="false">
        <template #header>
          <div class="px-5 py-3.5 flex items-center justify-between">
            <span class="text-sm font-semibold text-zinc-900">待审与异常队列</span>
            <HBadge color="primary" size="sm">{{ pendingQueue.length }} 项</HBadge>
          </div>
        </template>

        <div class="p-3 space-y-2">
          <HSkeleton v-if="queueLoading" :lines="4" height-class="h-14" />
          <p
            v-else-if="pendingQueue.length === 0"
            class="py-10 text-center text-xs text-zinc-500"
          >
            当前暂无待审或索引异常的知识版本。
          </p>
          <button
            v-for="item in pendingQueue"
            :key="item.versionId"
            type="button"
            :class="[
              'w-full rounded-2xl border p-3.5 text-left transition-all cursor-pointer space-y-2',
              selectedVersion?.versionId === item.versionId
                ? 'border-[#006FEE] bg-blue-50/50 ring-2 ring-[#006FEE]/15'
                : 'border-zinc-200/80 bg-white hover:border-zinc-300',
            ]"
            @click="selectQueueItem(item)"
          >
            <div class="flex items-start justify-between gap-2">
              <p class="text-xs font-semibold text-zinc-900 leading-snug">{{ item.title }}</p>
              <HBadge color="default" size="sm">v{{ item.versionNo }}</HBadge>
            </div>
            <div class="flex flex-wrap items-center gap-1.5">
              <HBadge
                :color="item.reviewStatus === 'pending' ? 'warning' : item.reviewStatus === 'approved' ? 'success' : 'danger'"
                size="sm"
              >
                审核：{{ item.reviewStatus }}
              </HBadge>
              <HBadge
                :color="item.indexStatus === 'failed' ? 'danger' : item.indexStatus === 'indexed' ? 'success' : 'default'"
                size="sm"
              >
                索引：{{ item.indexStatus }}
              </HBadge>
              <HBadge v-if="item.lowConfidenceFields.length > 0" color="danger" size="sm" dot>
                {{ item.lowConfidenceFields.length }} 个低置信字段
              </HBadge>
            </div>
          </button>
        </div>
      </HCard>

      <!-- Detail Diff & Review Panel -->
      <div class="lg:col-span-8 space-y-5">
        <HCard v-if="detailLoading">
          <HSkeleton :lines="5" />
        </HCard>

        <HCard v-else-if="selectedVersion === null" tone="subtle">
          <p class="py-14 text-center text-sm text-zinc-500">
            从左侧选择一条待审版本，或点击右上角「快速导入公告 / 改址变更」创建新待审版本。
          </p>
        </HCard>

        <template v-else>
          <HCard>
            <template #header>
              <div class="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div class="flex flex-wrap items-center gap-2">
                    <h2 class="text-base font-semibold text-zinc-900">
                      {{ selectedVersion.title }}
                    </h2>
                    <HBadge color="primary" size="sm">v{{ selectedVersion.versionNo }}</HBadge>
                  </div>
                  <p class="mt-1 text-xs text-zinc-500">
                    发布单位：{{ selectedVersion.publisherUnit ?? "未标注单位" }} · 原公告发布时间：
                    <span class="font-medium text-zinc-700">
                      {{ selectedVersion.sourcePublishedAt ?? "未标注发布时间（禁止以抓取时间替代）" }}
                    </span>
                  </p>
                </div>
                <a
                  :href="selectedVersion.sourceUrl"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 rounded-xl border border-zinc-200 px-3 py-1.5 text-xs font-medium text-zinc-700 hover:bg-zinc-50"
                >
                  原文链接 <ExternalLink class="h-3.5 w-3.5" />
                </a>
              </div>
            </template>

            <div class="space-y-5">
              <div
                v-if="detailError"
                role="alert"
                class="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700"
              >
                {{ detailError }}
              </div>

              <!-- Low-Confidence Fields Alert (UC-24) -->
              <div
                v-if="selectedVersion.lowConfidenceFields.length > 0"
                class="rounded-2xl border border-rose-200 bg-rose-50/70 p-4 space-y-2.5"
              >
                <div class="flex items-center gap-2 text-xs font-semibold text-rose-800">
                  <AlertOctagon class="h-4 w-4 text-rose-600" />
                  <span>低置信度字段人工复核提醒（置信度 &lt; 0.85）</span>
                </div>
                <div class="flex flex-wrap gap-1.5">
                  <HBadge
                    v-for="field in selectedVersion.lowConfidenceFields"
                    :key="field"
                    color="danger"
                    size="sm"
                    dot
                  >
                    待人工确认：{{ field }}
                  </HBadge>
                </div>
              </div>

              <!-- Diff Summary -->
              <div class="rounded-2xl border border-zinc-200/80 bg-zinc-50/70 p-4 space-y-3">
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <div class="flex items-center gap-2 text-xs font-semibold text-zinc-800">
                    <FileDiff class="h-4 w-4 text-[#006FEE]" />
                    <span>与现行版本差异摘要（diff_summary）</span>
                  </div>
                  <div v-if="selectedVersion.diffSummary" class="flex items-center gap-2 text-xs">
                    <HBadge color="success" size="sm">
                      +{{ selectedVersion.diffSummary.addedChunksCount }} 切片
                    </HBadge>
                    <HBadge color="danger" size="sm">
                      -{{ selectedVersion.diffSummary.removedChunksCount }} 切片
                    </HBadge>
                  </div>
                </div>

                <div
                  v-if="selectedVersion.diffSummary && selectedVersion.diffSummary.changedFields.length > 0"
                  class="flex flex-wrap items-center gap-1.5 text-xs"
                >
                  <span class="text-zinc-500">变更字段：</span>
                  <HBadge
                    v-for="field in selectedVersion.diffSummary.changedFields"
                    :key="field"
                    color="warning"
                    size="sm"
                  >
                    {{ field }}
                  </HBadge>
                </div>
                <p v-else class="text-xs text-zinc-500">
                  首次发布版本或未检测到结构化字段变更。
                </p>

                <!-- Editable confirmed fields -->
                <div
                  v-if="Object.keys(editableFields).length > 0"
                  class="grid grid-cols-1 gap-3 sm:grid-cols-2 pt-1"
                >
                  <div
                    v-for="fieldKey in Object.keys(editableFields)"
                    :key="fieldKey"
                    class="space-y-1"
                  >
                    <div class="flex items-center gap-1.5">
                      <label :for="`field-${fieldKey}`" class="text-xs font-medium text-zinc-700">
                        {{ fieldKey }}
                      </label>
                      <HBadge
                        v-if="selectedVersion.lowConfidenceFields.includes(fieldKey)"
                        color="danger"
                        size="sm"
                      >
                        低置信
                      </HBadge>
                      <HBadge
                        v-else-if="selectedVersion.diffSummary?.changedFields.includes(fieldKey)"
                        color="warning"
                        size="sm"
                      >
                        已变更
                      </HBadge>
                    </div>
                    <input
                      :id="`field-${fieldKey}`"
                      v-model="editableFields[fieldKey]"
                      type="text"
                      class="w-full rounded-xl border border-zinc-200 bg-white px-3 py-1.5 text-xs text-zinc-900 focus:border-[#006FEE] focus:outline-none focus:ring-2 focus:ring-[#006FEE]/20"
                    />
                  </div>
                </div>
              </div>

              <!-- Chunk Previews -->
              <div class="space-y-2.5">
                <div class="flex items-center gap-2 text-xs font-semibold text-zinc-800">
                  <Layers class="h-4 w-4 text-zinc-500" />
                  <span>切片抽检预览（{{ selectedVersion.chunkPreviews.length }} 段）</span>
                </div>
                <p
                  v-if="selectedVersion.chunkPreviews.length === 0"
                  class="rounded-xl bg-zinc-50 p-4 text-xs text-zinc-500"
                >
                  暂无可预览切片（若为无文字层扫描件需人工补录后入库）。
                </p>
                <div v-else class="space-y-2">
                  <div
                    v-for="chunk in selectedVersion.chunkPreviews"
                    :key="chunk.chunkIndex"
                    class="rounded-xl border border-zinc-200/80 bg-white p-3.5 text-xs space-y-2"
                  >
                    <div class="flex items-center justify-between gap-2">
                      <HBadge color="default" size="sm">
                        #{{ chunk.chunkIndex + 1 }} · {{ chunk.locator ?? "正文切片" }}
                      </HBadge>
                    </div>
                    <p class="text-zinc-700 leading-relaxed whitespace-pre-wrap">
                      {{ chunk.chunkText }}
                    </p>
                    <div v-if="chunk.tableHeaders.length > 0" class="overflow-x-auto pt-1">
                      <table class="min-w-full border border-zinc-200 text-[11px]">
                        <thead class="bg-zinc-50">
                          <tr>
                            <th
                              v-for="(h, i) in chunk.tableHeaders"
                              :key="i"
                              class="border border-zinc-200 px-2 py-1 text-left font-semibold"
                            >
                              {{ h }}
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="(row, rIdx) in chunk.tableRows" :key="rIdx">
                            <td
                              v-for="(cell, cIdx) in row"
                              :key="cIdx"
                              class="border border-zinc-200 px-2 py-1"
                            >
                              {{ cell }}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Review Comment -->
              <div>
                <label for="review-comment" class="block text-xs font-medium text-zinc-700">
                  审核备注（可选）
                </label>
                <input
                  id="review-comment"
                  v-model="reviewComment"
                  type="text"
                  placeholder="例如：已核对官网原公告，确认新场地无误"
                  class="mt-1.5 w-full rounded-xl border border-zinc-200 bg-white px-3.5 py-2 text-xs text-zinc-900 focus:border-[#006FEE] focus:outline-none focus:ring-2 focus:ring-[#006FEE]/20"
                />
              </div>
            </div>

            <template #footer>
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-2">
                  <HButton
                    variant="solid"
                    color="success"
                    size="sm"
                    :loading="actionLoading"
                    data-testid="approve-version-btn"
                    @click="handleReview('approve')"
                  >
                    <CheckCircle2 class="h-3.5 w-3.5" />
                    批准发布
                  </HButton>
                  <HButton
                    variant="flat"
                    color="danger"
                    size="sm"
                    :loading="actionLoading"
                    data-testid="reject-version-btn"
                    @click="handleReview('reject')"
                  >
                    <XCircle class="h-3.5 w-3.5" />
                    驳回
                  </HButton>
                  <HButton
                    variant="bordered"
                    color="warning"
                    size="sm"
                    :loading="actionLoading"
                    data-testid="retry-index-btn"
                    @click="handleRetryIndex"
                  >
                    <RotateCcw class="h-3.5 w-3.5" />
                    重试索引
                  </HButton>
                </div>
                <HButton
                  variant="ghost"
                  color="danger"
                  size="sm"
                  data-testid="withdraw-entry-btn"
                  @click="withdrawConfirmOpen = true"
                >
                  <ArchiveX class="h-3.5 w-3.5" />
                  下架条目
                </HButton>
              </div>
            </template>
          </HCard>
        </template>
      </div>
    </div>
    </template>

    <!-- Withdraw Confirm Modal -->
    <HModal
      :open="withdrawConfirmOpen"
      title="确认下架知识条目"
      subtitle="下架后该条目将立即移出公开浏览与问答检索，但保留归档审计记录（AC-10c）。"
      @close="withdrawConfirmOpen = false"
    >
      <p class="text-sm text-zinc-700">
        确定下架「{{ selectedVersion?.title }}」吗？
      </p>
      <template #footer>
        <HButton variant="bordered" color="default" size="sm" @click="withdrawConfirmOpen = false">
          取消
        </HButton>
        <HButton
          variant="solid"
          color="danger"
          size="sm"
          :loading="actionLoading"
          @click="handleWithdraw"
        >
          确认下架
        </HButton>
      </template>
    </HModal>

    <!-- Quick Import / Venue-Change Modal -->
    <HModal
      :open="importModalOpen"
      title="快速导入公告或改址变更"
      subtitle="通过 POST /api/v1/admin/imports 导入文本公告；相同 source_url 将自动触发改址待审版本对比（BR-09）。"
      max-width-class="max-w-xl"
      @close="importModalOpen = false"
    >
      <div class="space-y-4">
        <div class="flex items-center justify-between rounded-xl bg-blue-50/70 px-3.5 py-2 text-xs text-blue-900">
          <span>一键填充「同 URL 讲座改址 + 低置信度字段」演示样例</span>
          <HButton variant="flat" color="primary" size="sm" @click="applyVenueChangePreset">
            填入演示样例
          </HButton>
        </div>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label for="imp-title" class="block text-xs font-medium text-zinc-700">公告标题</label>
            <input
              id="imp-title"
              v-model="importTitle"
              type="text"
              placeholder="例如：周五人工智能前沿学术讲座"
              class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label for="imp-scene" class="block text-xs font-medium text-zinc-700">场景分类</label>
            <select
              id="imp-scene"
              v-model="importScene"
              class="mt-1 w-full rounded-xl border border-zinc-200 bg-white px-3 py-2 text-xs"
            >
              <option v-for="scene in SCENE_CODES" :key="scene" :value="scene">
                {{ SCENE_LABELS[scene] }}
              </option>
            </select>
          </div>
        </div>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label for="imp-url" class="block text-xs font-medium text-zinc-700">
              原公告 URL（同 URL 触发版本迭代）
            </label>
            <input
              id="imp-url"
              v-model="importSourceUrl"
              type="url"
              class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label for="imp-unit" class="block text-xs font-medium text-zinc-700">发布单位</label>
            <input
              id="imp-unit"
              v-model="importPublisher"
              type="text"
              class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
            />
          </div>
        </div>

        <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label for="imp-time" class="block text-xs font-medium text-zinc-700">
              结构化时间（time）
            </label>
            <input
              id="imp-time"
              v-model="importTime"
              type="text"
              class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label for="imp-loc" class="block text-xs font-medium text-zinc-700">
              结构化地点（location）
            </label>
            <input
              id="imp-loc"
              v-model="importLocation"
              type="text"
              class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
            />
          </div>
        </div>

        <div>
          <label for="imp-body" class="block text-xs font-medium text-zinc-700">公告正文</label>
          <textarea
            id="imp-body"
            v-model="importRawText"
            rows="4"
            placeholder="粘贴公告正文文本，系统将按段落切分并计算内容指纹..."
            class="mt-1 w-full rounded-xl border border-zinc-200 px-3 py-2 text-xs"
          />
        </div>

        <label class="flex items-center gap-2 text-xs text-zinc-600 cursor-pointer">
          <input v-model="importSimulateLowConfidence" type="checkbox" class="rounded" />
          <span>附加海报低置信度标记（location = 0.72，便于验收 UC-24 标红复核）</span>
        </label>

        <p v-if="importError" role="alert" class="text-xs text-rose-600">{{ importError }}</p>
      </div>

      <template #footer>
        <HButton variant="bordered" color="default" size="sm" @click="importModalOpen = false">
          取消
        </HButton>
        <HButton
          variant="solid"
          color="primary"
          size="sm"
          :loading="importSubmitting"
          @click="handleImportSubmit"
        >
          导入并提交审核
        </HButton>
      </template>
    </HModal>
  </section>
</template>
