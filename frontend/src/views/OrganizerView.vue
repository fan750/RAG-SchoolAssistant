<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  CalendarPlus,
  Clock,
  ExternalLink,
  MapPin,
  MessageSquareText,
  Sparkles,
} from "lucide-vue-next";

import { createCampusEvent } from "../api/events";
import { fetchPublicEntries } from "../api/client";
import EventDiscoveryAndSubPanel from "../components/events/EventDiscoveryAndSubPanel.vue";
import HBadge from "../components/ui/HBadge.vue";
import HButton from "../components/ui/HButton.vue";
import HCard from "../components/ui/HCard.vue";
import HSkeleton from "../components/ui/HSkeleton.vue";
import { useAuthStore } from "../composables/useAuthStore";
import { type PublicEntryView, SCENE_LABELS } from "../types/domain";

const router = useRouter();
const auth = useAuthStore();
const controller = new AbortController();

const lectureEntries = ref<readonly PublicEntryView[]>([]);
const loading = ref(false);
const errorMessage = ref<string | null>(null);

const titleInput = ref("");
const startsAtInput = ref("");
const validUntilInput = ref("");
const locationInput = ref("");
const sourceUrlInput = ref("");
const bodyInput = ref("");
const submitting = ref(false);
const formNotice = ref<string | null>(null);
const formError = ref<string | null>(null);
const discoveryRefreshKey = ref(0);

const canEditAllEvents = computed(
  () =>
    auth.currentUser.value?.roles.includes("kb_admin") === true ||
    auth.currentUser.value?.roles.includes("sys_admin") === true,
);

async function loadEvents(): Promise<void> {
  loading.value = true;
  errorMessage.value = null;
  try {
    const res = await fetchPublicEntries({ scene: "lecture", signal: controller.signal });
    if (res.ok) {
      lectureEntries.value = res.value;
    } else {
      errorMessage.value = res.reason;
    }
  } catch {
    if (!controller.signal.aborted) {
      errorMessage.value = "暂未连接后端服务。";
    }
  } finally {
    loading.value = false;
  }
}

async function handleSubmitNotice(): Promise<void> {
  formError.value = null;
  formNotice.value = null;
  if (!auth.isAuthenticated.value) {
    auth.openAuthModal();
    return;
  }
  const title = titleInput.value.trim();
  const location = locationInput.value.trim();
  const startsAt = startsAtInput.value.trim();
  const validUntil = validUntilInput.value.trim();
  const body = bodyInput.value.trim();

  if (title.length === 0 || location.length === 0 || body.length === 0) {
    formError.value = "请填写活动标题、地点和详情说明。";
    return;
  }
  if (startsAt.length > 0 && validUntil.length > 0 && validUntil < startsAt) {
    formError.value = "有效期截止时间不可早于活动开始时间（AC-05c）。";
    return;
  }

  submitting.value = true;
  try {
    const now = new Date();
    const startsIso = startsAt.length > 0 ? new Date(startsAt).toISOString() : now.toISOString();
    const fallbackValid = new Date(now.getTime() + 7 * 24 * 3600 * 1000).toISOString();
    const validIso =
      validUntil.length > 0 ? new Date(validUntil).toISOString() : fallbackValid;
    const safeUrl = sourceUrlInput.value.trim() || undefined;
    const res = await createCampusEvent({
      title,
      event_type: "lecture",
      starts_at: startsIso,
      valid_until: validIso,
      location_text: location,
      body_text: body,
      source_url: safeUrl,
    });
    if (res.ok) {
      formNotice.value = `活动「${title}」已直接发布并同步有效期至知识库，师生现可检索查阅。`;
      titleInput.value = "";
      locationInput.value = "";
      bodyInput.value = "";
      discoveryRefreshKey.value += 1;
      await loadEvents();
    } else {
      formError.value = res.reason;
    }
  } catch {
    formError.value = "提交失败，请确认当前账号具备发布权限。";
  } finally {
    submitting.value = false;
  }
}

onMounted(() => {
  void loadEvents();
});

onUnmounted(() => {
  controller.abort();
});
</script>

<template>
  <section class="space-y-6 text-[var(--hud-ink)]">
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <p class="text-[11.5px] font-medium text-[var(--hud-blue)]">讲座与校园活动信息维护</p>
        <h1 class="mt-0.5 text-2xl font-semibold tracking-tight text-[var(--hud-ink)]">
          活动组织者管理
        </h1>
        <p class="mt-1 text-[13px] text-[var(--hud-dim)]">
          用于活动与讲座发布、有效期校验及变更通知提交，保障校内师生获得带原文依据的活动指引。
        </p>
      </div>
      <HButton variant="bordered" color="default" size="sm" @click="router.push('/admin')">
        前往知识治理审核台
      </HButton>
    </div>

    <div class="grid grid-cols-1 gap-6 lg:grid-cols-12 items-start">
      <!-- Publish / Submit Form -->
      <HCard class="lg:col-span-5">
        <template #header>
          <div class="flex items-center gap-2">
            <CalendarPlus class="h-4 w-4 text-[var(--hud-blue)]" />
            <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">发布讲座或提交变更</h2>
          </div>
        </template>

        <form class="space-y-3.5" @submit.prevent="handleSubmitNotice">
          <div>
            <label for="org-title" class="block text-xs font-medium text-[var(--hud-dim)]">活动名称</label>
            <input
              id="org-title"
              v-model="titleInput"
              type="text"
              placeholder="例如：同济软件工程前沿分享会"
              class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label for="org-start" class="block text-xs font-medium text-[var(--hud-dim)]">开始时间</label>
              <input
                id="org-start"
                v-model="startsAtInput"
                type="datetime-local"
                class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
              />
            </div>
            <div>
              <label for="org-valid" class="block text-xs font-medium text-[var(--hud-dim)]">有效期截止</label>
              <input
                id="org-valid"
                v-model="validUntilInput"
                type="datetime-local"
                class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
              />
            </div>
          </div>

          <div>
            <label for="org-location" class="block text-xs font-medium text-[var(--hud-dim)]">活动地点</label>
            <input
              id="org-location"
              v-model="locationInput"
              type="text"
              placeholder="例如：嘉定校区济事楼 417"
              class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
          </div>

          <div>
            <label for="org-url" class="block text-xs font-medium text-[var(--hud-dim)]">
              官方通知或报名链接（可选）
            </label>
            <input
              id="org-url"
              v-model="sourceUrlInput"
              type="url"
              placeholder="https://..."
              class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
          </div>

          <div>
            <label for="org-body" class="block text-xs font-medium text-[var(--hud-dim)]">活动说明正文</label>
            <textarea
              id="org-body"
              v-model="bodyInput"
              rows="4"
              placeholder="输入主讲人、报名方式、签到要求与注意事项..."
              class="mt-1 w-full rounded-[8px] border border-[var(--hud-border)] bg-[var(--hud-input)] px-3 py-2 text-xs text-[var(--hud-ink)] placeholder:text-[var(--hud-muted)] focus:border-[var(--hud-blue)] focus:outline-none focus:ring-2 focus:ring-[var(--hud-blue)]/25"
            />
          </div>

          <p v-if="formError" role="alert" class="text-xs text-[var(--hud-crit)]">{{ formError }}</p>
          <p v-if="formNotice" role="status" class="text-xs text-[var(--hud-ok)]">{{ formNotice }}</p>

          <HButton type="submit" variant="solid" color="primary" full-width :loading="submitting">
            <Sparkles class="h-4 w-4" />
            提交活动信息
          </HButton>
        </form>
      </HCard>

      <!-- Published Lecture List -->
      <div class="lg:col-span-7 space-y-4">
        <div class="flex items-center justify-between">
          <h2 class="text-[13.5px] font-semibold text-[var(--hud-ink)]">当前公开讲座与活动</h2>
          <HBadge color="primary" size="sm">{{ lectureEntries.length }} 条</HBadge>
        </div>

        <HCard v-if="loading">
          <HSkeleton :lines="3" />
        </HCard>

        <HCard v-else-if="errorMessage" tone="subtle">
          <p class="text-xs text-[var(--hud-crit)]">{{ errorMessage }}</p>
        </HCard>

        <HCard v-else-if="lectureEntries.length === 0" tone="subtle">
          <p class="py-10 text-center text-xs text-[var(--hud-dim)]">
            当前暂无已发布的讲座活动条目。
          </p>
        </HCard>

        <div v-else class="space-y-3">
          <HCard v-for="item in lectureEntries" :key="item.entryId" hoverable>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex items-center gap-1.5">
                <HBadge color="primary" size="sm">{{ SCENE_LABELS[item.scene] }}</HBadge>
                <HBadge
                  :color="item.kind === 'pending_change' ? 'warning' : 'success'"
                  size="sm"
                  dot
                >
                  {{ item.kind === "pending_change" ? "地点待核实" : "已发布" }}
                </HBadge>
              </div>
              <a
                :href="item.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="inline-flex items-center gap-1 text-xs text-[var(--hud-dim)] hover:text-[var(--hud-blue)]"
              >
                原公告 <ExternalLink class="h-3 w-3" />
              </a>
            </div>

            <h3 class="mt-2.5 text-[13.5px] font-semibold text-[var(--hud-ink)]">{{ item.title }}</h3>

            <div class="mt-2 space-y-1 text-xs text-[var(--hud-dim)]">
              <p v-if="item.confirmedTime" class="flex items-center gap-1.5">
                <Clock class="h-3.5 w-3.5 text-[var(--hud-muted)]" /> {{ item.confirmedTime }}
              </p>
              <p v-if="item.kind === 'published' && item.confirmedLocation" class="flex items-center gap-1.5">
                <MapPin class="h-3.5 w-3.5 text-[var(--hud-muted)]" /> {{ item.confirmedLocation }}
              </p>
              <p
                v-else-if="item.kind === 'pending_change'"
                class="rounded-[8px] border border-[var(--hud-warn)]/35 bg-[var(--hud-warn)]/12 px-3 py-1.5 text-[var(--hud-warn)]"
              >
                {{ item.pendingNotice }}
              </p>
            </div>

            <template #footer>
              <div class="flex justify-end">
                <HButton
                  variant="flat"
                  color="primary"
                  size="sm"
                  @click="router.push({ path: '/chat', query: { q: `关于「${item.title}」的最新安排是什么？` } })"
                >
                  <MessageSquareText class="h-3.5 w-3.5" />
                  向助手核对详情
                </HButton>
              </div>
            </template>
          </HCard>
        </div>
      </div>
    </div>

    <!-- Events v2 Discovery, Subscriptions, Owner Edit & D-3 Venue Navigation -->
    <EventDiscoveryAndSubPanel
      :key="discoveryRefreshKey"
      :authenticated="auth.isAuthenticated.value"
      :current-user-id="auth.currentUser.value?.userId ?? null"
      :can-edit-all="canEditAllEvents"
      @request-login="auth.openAuthModal()"
      @event-updated="loadEvents()"
    />
  </section>
</template>
