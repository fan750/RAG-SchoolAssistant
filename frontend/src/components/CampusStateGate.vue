<script setup lang="ts">
import { AlertTriangle, ExternalLink, Lock, RefreshCw } from "lucide-vue-next";

import { useAuthStore } from "../composables/useAuthStore";
import { type CampusServiceEnvelope, formatCampusStatusLabel } from "../types/domain";
import HBadge from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HSkeleton from "./ui/HSkeleton.vue";

defineProps<{
  loading: boolean;
  error: string | null;
  envelope: CampusServiceEnvelope<unknown> | null;
  emptyTitle?: string;
  emptyDescription?: string;
  portalLabel?: string;
}>();

const emit = defineEmits<{
  retry: [];
}>();

const auth = useAuthStore();

function formatTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}
</script>

<template>
  <div v-if="loading" class="space-y-3 py-2">
    <HSkeleton :lines="3" height-class="h-4" />
  </div>

  <div
    v-else-if="envelope?.status === 'login_required'"
    class="rounded-[10px] border border-[var(--hud-border)] bg-[var(--hud-sidebar)]/70 p-5 text-center"
  >
    <div
      class="mx-auto flex h-10 w-10 items-center justify-center rounded-[10px] border border-[var(--hud-blue)]/30 bg-[var(--hud-blue)]/14 text-[var(--hud-blue)]"
    >
      <Lock class="h-4 w-4" />
    </div>
    <h3 class="mt-3 text-[13.5px] font-semibold text-[var(--hud-ink)]">
      {{ emptyTitle ?? "连接同济统一身份认证后查看实时校务数据" }}
    </h3>
    <p class="mx-auto mt-1 max-w-md text-[12px] leading-[1.55] text-[var(--hud-dim)]">
      {{
        envelope.notice ??
        emptyDescription ??
        "仅通过本地 tongji-cli 只读拉取您的课表、作业、成绩或一卡通信息，不在服务端持久化个人隐私数据。"
      }}
    </p>
    <div class="mt-4 flex flex-wrap items-center justify-center gap-2">
      <HButton variant="solid" color="primary" size="sm" @click="auth.openAuthModal()">
        连接同济统一认证
      </HButton>
      <a
        :href="envelope.officialPortalUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 text-[12px] font-medium text-[var(--hud-ink)] transition-colors hover:bg-[var(--hud-card-hover)]"
      >
        {{ portalLabel ?? "打开官方门户" }}
        <ExternalLink class="h-3.5 w-3.5 text-[var(--hud-dim)]" />
      </a>
    </div>
  </div>

  <div
    v-else-if="error || envelope?.status === 'unavailable' || envelope?.status === 'unverified'"
    class="rounded-[10px] border border-[var(--hud-warn)]/30 bg-[var(--hud-warn)]/10 p-4"
  >
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="flex items-start gap-2.5">
        <AlertTriangle class="mt-0.5 h-4 w-4 shrink-0 text-[var(--hud-warn)]" />
        <div class="space-y-1">
          <div class="flex items-center gap-2">
            <p class="text-[13px] font-medium text-[var(--hud-ink)]">暂未能同步最新校务数据</p>
            <HBadge v-if="envelope" color="warning" size="sm">
              {{ formatCampusStatusLabel(envelope.status) }}
            </HBadge>
          </div>
          <p class="text-[12px] text-[var(--hud-dim)]">
            {{ envelope?.notice ?? error ?? "校园接口暂不可达，请稍后重试或直接前往官方门户核对。" }}
          </p>
        </div>
      </div>
      <div class="flex items-center gap-2">
        <HButton variant="bordered" color="default" size="sm" @click="emit('retry')">
          <RefreshCw class="h-3.5 w-3.5" />
          重试
        </HButton>
        <a
          v-if="envelope?.officialPortalUrl"
          :href="envelope.officialPortalUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="inline-flex h-7 items-center gap-1 rounded-[6px] border border-[var(--hud-border)] bg-[var(--hud-card)] px-2.5 text-[12px] font-medium text-[var(--hud-ink)] transition-colors hover:bg-[var(--hud-card-hover)]"
        >
          官方门户
          <ExternalLink class="h-3.5 w-3.5 text-[var(--hud-dim)]" />
        </a>
      </div>
    </div>
  </div>

  <div v-else class="space-y-3">
    <div
      v-if="envelope?.notice"
      class="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border border-[var(--hud-warn)]/30 bg-[var(--hud-warn)]/10 px-3 py-1.5 text-[12px] text-[var(--hud-ink)]"
    >
      <span>{{ envelope.notice }}</span>
      <span class="text-[11px] text-[var(--hud-dim)] hud-tabular">
        更新于 {{ formatTime(envelope.fetchedAt) }}
      </span>
    </div>
    <slot />
    <div
      v-if="envelope"
      class="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-[var(--hud-muted)]"
    >
      <span>状态：{{ formatCampusStatusLabel(envelope.status) }} · 更新于 {{ formatTime(envelope.fetchedAt) }}</span>
      <a
        :href="envelope.officialPortalUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="inline-flex items-center gap-1 text-[var(--hud-dim)] hover:text-[var(--hud-blue)]"
      >
        前往官方原始页面核对
        <ExternalLink class="h-3 w-3" />
      </a>
    </div>
  </div>
</template>
