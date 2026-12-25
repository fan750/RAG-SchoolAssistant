<script setup lang="ts">
import { useAuthStore } from "../composables/useAuthStore";
import { type CampusServiceEnvelope, formatCampusStatusLabel } from "../types/domain";
import HBadge from "./ui/HBadge.vue";
import HButton from "./ui/HButton.vue";
import HSkeleton from "./ui/HSkeleton.vue";
import MagpieIcon from "./ui/MagpieIcon.vue";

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
    class="rounded-2xl bg-surface-secondary p-5 text-center"
  >
    <h3 class="text-[13.5px] font-semibold text-foreground">
      {{ emptyTitle ?? "连接同济统一身份认证后查看实时校务数据" }}
    </h3>
    <p class="mx-auto mt-1 max-w-md text-[12px] leading-[1.55] text-muted">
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
        class="button button--tertiary button--sm !h-7 !rounded-full !px-3 !text-[12px]"
      >
        <span>{{ portalLabel ?? "打开官方门户" }}</span>
        <MagpieIcon name="open" :size="12" />
      </a>
    </div>
  </div>

  <div
    v-else-if="error || envelope?.status === 'unavailable' || envelope?.status === 'unverified'"
    class="rounded-2xl bg-warning-soft p-4"
  >
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="flex items-start gap-2.5">
        <MagpieIcon name="warn" :size="14" class="mt-0.5 text-warning-soft-foreground" />
        <div class="space-y-1">
          <div class="flex items-center gap-2">
            <p class="text-[13px] font-medium text-foreground">暂未能同步最新校务数据</p>
            <HBadge v-if="envelope" color="warning" size="sm">
              {{ formatCampusStatusLabel(envelope.status) }}
            </HBadge>
          </div>
          <p class="text-[12px] text-muted">
            {{ envelope?.notice ?? error ?? "校园接口暂不可达，请稍后重试或直接前往官方门户核对。" }}
          </p>
        </div>
      </div>
      <div class="flex items-center gap-2">
        <HButton variant="bordered" color="default" size="sm" @click="emit('retry')">
          <MagpieIcon name="sync" :size="12" />
          重试
        </HButton>
        <a
          v-if="envelope?.officialPortalUrl"
          :href="envelope.officialPortalUrl"
          target="_blank"
          rel="noopener noreferrer"
          class="button button--tertiary button--sm !h-7 !rounded-full !px-3 !text-[12px]"
        >
          <span>官方门户</span>
          <MagpieIcon name="open" :size="12" />
        </a>
      </div>
    </div>
  </div>

  <div v-else class="space-y-3">
    <div
      v-if="envelope?.notice"
      class="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-warning-soft px-3 py-1.5 text-[12px] text-foreground"
    >
      <span>{{ envelope.notice }}</span>
      <span class="text-[11px] text-muted hud-tabular">
        更新于 {{ formatTime(envelope.fetchedAt) }}
      </span>
    </div>
    <slot />
    <div
      v-if="envelope"
      class="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-muted"
    >
      <span>状态：{{ formatCampusStatusLabel(envelope.status) }} · 更新于 {{ formatTime(envelope.fetchedAt) }}</span>
      <a
        :href="envelope.officialPortalUrl"
        target="_blank"
        rel="noopener noreferrer"
        class="inline-flex items-center gap-1 text-muted hover:text-accent-soft-foreground"
      >
        <span>前往官方原始页面核对</span>
        <MagpieIcon name="open" :size="11" />
      </a>
    </div>
  </div>
</template>
