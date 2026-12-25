<script setup lang="ts">
import { computed } from "vue";
import { Check, ExternalLink, X } from "lucide-vue-next";

import type { HudAlertKind, HudAlertSeverity } from "./HudLeftRailAndTree.vue";

const props = withDefaults(
  defineProps<{
    badge: string;
    kind: HudAlertKind | "refused" | "tool_trace";
    severity?: HudAlertSeverity;
    title: string;
    summary: string;
    commandPreview?: string | null;
    secondaryActionLabel?: string | null;
    primaryActionLabel?: string | null;
    officialUrl?: string | null;
    timestamp?: string | null;
    busy?: boolean;
  }>(),
  {
    severity: "warning",
    commandPreview: null,
    secondaryActionLabel: null,
    primaryActionLabel: null,
    officialUrl: null,
    timestamp: null,
    busy: false,
  },
);

const emit = defineEmits<{
  "primary-action": [];
  "secondary-action": [];
}>();

const PENDING_FIELD_LABELS: Readonly<Record<string, string>> = {
  location: "地点",
  time: "时间",
  contact: "联系方式",
  speaker: "主讲人",
  registration: "报名信息",
  deadline: "截止时间",
  title: "标题",
};

function formatPendingFieldsLabel(rawFields: string): string {
  const tokens = rawFields
    .split(/[\s,]+/)
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
  if (tokens.length === 0) return "";
  const mapped = tokens.map((token) => PENDING_FIELD_LABELS[token] ?? token);
  return Array.from(new Set(mapped)).join("、");
}

function humanizeVerificationPreview(
  raw: string,
  kind: HudAlertKind | "refused" | "tool_trace",
): string {
  const trimmed = raw.trim();
  if (trimmed.length === 0) return "";

  if (/^(?:br09\.guard|BR-09\s+guard:)/i.test(trimmed)) {
    const bracketMatch = /pending_fields=\[([^\]]*)\]/i.exec(trimmed);
    const maskMatch = /--mask\s+([^\s]+)/i.exec(trimmed);
    const extracted = bracketMatch?.[1] ?? maskMatch?.[1] ?? "";
    const fieldsZh = formatPendingFieldsLabel(extracted);
    return fieldsZh.length > 0
      ? `待复核字段（${fieldsZh}）已按 BR-09 隔离 · 点击核对官方原文`
      : "待复核字段已按 BR-09 隔离 · 点击核对官方原文";
  }

  if (/^\$?\s*tongji\s+login/i.test(trimmed)) {
    return "同济统一身份认证（1.tongji.edu.cn · Canvas · 一卡通）· 本地只读不落库";
  }

  if (/^citation_guard:/i.test(trimmed)) {
    return "零已核实依据 · 已触发拒答守卫并开放官方求助与人工咨询";
  }

  if (/^events\.notify/i.test(trimmed)) {
    return "校内活动订阅变更提醒 · 请以最新官方通知为准";
  }

  if (kind === "auth_required" && trimmed.includes("tongji")) {
    return "同济统一身份认证（1.tongji.edu.cn · Canvas · 一卡通）· 本地只读不落库";
  }

  return trimmed;
}

const badgeClasses = computed<string>(() => {
  switch (props.severity) {
    case "critical":
      return "bg-[#ff453a]/16 text-[#ff453a]";
    case "warning":
      return "bg-[#e9a16d]/18 text-[#e9a16d]";
    case "ok":
      return "bg-[#3ddc84]/16 text-[#3ddc84]";
    case "info":
      return "bg-[#0a84ff]/18 text-[#82aaff]";
    default: {
      const _exhaustive: never = props.severity;
      return _exhaustive;
    }
  }
});

const normalizedTimestamp = computed<string | null>(() => {
  const val = props.timestamp?.trim();
  return val !== undefined && val.length > 0 ? val : null;
});

const normalizedCommandPreview = computed<string | null>(() => {
  const val = props.commandPreview?.trim();
  if (val === undefined || val.length === 0) return null;
  return humanizeVerificationPreview(val, props.kind);
});

const normalizedSecondaryLabel = computed<string | null>(() => {
  const val = props.secondaryActionLabel?.trim();
  return val !== undefined && val.length > 0 ? val : null;
});

const normalizedPrimaryLabel = computed<string | null>(() => {
  const val = props.primaryActionLabel?.trim();
  return val !== undefined && val.length > 0 ? val : null;
});

const normalizedOfficialUrl = computed<string | null>(() => {
  const val = props.officialUrl?.trim();
  return val !== undefined && val.length > 0 ? val : null;
});
</script>

<template>
  <article
    data-testid="hud-action-stream-card"
    :data-alert-kind="kind"
    class="rounded-[11px] border border-[var(--hud-border,rgba(255,255,255,0.11))] bg-[var(--hud-card,rgba(255,255,255,0.055))] px-4 py-3.5 transition-colors"
  >
    <div class="space-y-2.5">
      <!-- Header Row: Compact Agent-HUD Verification Tag + Title -->
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex min-w-0 flex-wrap items-center gap-2">
          <span
            data-testid="action-card-badge"
            :class="[
              'inline-flex shrink-0 items-center rounded-[5px] px-1.5 py-0.5 text-[11px] font-medium leading-none',
              badgeClasses,
            ]"
          >
            {{ badge }}
          </span>
          <h3 class="text-[13px] font-semibold leading-snug text-[var(--hud-ink,#f5f5f7)]">
            {{ title }}
          </h3>
        </div>

        <span
          v-if="normalizedTimestamp !== null"
          class="hud-tabular text-[11px] text-[var(--hud-muted,#6e6e73)]"
        >
          {{ normalizedTimestamp }}
        </span>
      </div>

      <!-- Concise Explanation -->
      <p
        v-if="summary.trim().length > 0"
        class="text-[12.5px] leading-[1.55] text-[var(--hud-dim,#98989d)]"
      >
        {{ summary }}
      </p>

      <!-- Inset Human-Readable Tongji Verification Preview Block -->
      <div
        v-if="normalizedCommandPreview !== null"
        data-testid="action-card-command"
        class="hud-tabular rounded-[8px] border border-[var(--hud-hairline,rgba(255,255,255,0.08))] bg-[var(--hud-input,#1c1c1e)] px-3 py-2 text-[12px] leading-relaxed text-[var(--hud-ink,#f5f5f7)]"
      >
        {{ normalizedCommandPreview }}
      </div>

      <!-- Bottom Action Row (#ff453a Outline Left + #3ddc84 Black-Ink Right) -->
      <div
        v-if="
          normalizedSecondaryLabel !== null ||
          normalizedPrimaryLabel !== null ||
          normalizedOfficialUrl !== null
        "
        class="flex flex-wrap items-center justify-between gap-2 pt-0.5"
      >
        <div class="flex flex-wrap items-center gap-2.5">
          <button
            v-if="normalizedSecondaryLabel !== null"
            type="button"
            data-testid="action-card-secondary-btn"
            class="inline-flex h-[30px] items-center gap-1.5 rounded-[7px] border border-[#ff453a]/40 bg-[#ff453a]/10 px-3.5 text-[12px] font-medium text-[#ff453a] transition-colors hover:bg-[#ff453a]/18 cursor-pointer"
            @click="emit('secondary-action')"
          >
            <X class="h-3 w-3 opacity-85" />
            <span>{{ normalizedSecondaryLabel }}</span>
          </button>

          <a
            v-if="normalizedOfficialUrl !== null"
            :href="normalizedOfficialUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-[11.5px] text-[var(--hud-dim,#98989d)] transition-colors hover:text-[var(--hud-ink,#f5f5f7)]"
          >
            <span>官方来源</span>
            <ExternalLink class="h-3 w-3" />
          </a>
        </div>

        <button
          v-if="normalizedPrimaryLabel !== null"
          type="button"
          :disabled="busy"
          data-testid="action-card-primary-btn"
          class="inline-flex h-[30px] items-center gap-1.5 rounded-[7px] bg-[#3ddc84] px-4 text-[12px] font-semibold text-[#0b1a10] transition-all hover:brightness-105 active:scale-[0.99] disabled:opacity-50 cursor-pointer"
          @click="emit('primary-action')"
        >
          <Check class="h-3.5 w-3.5 stroke-[2.5]" />
          <span>{{ normalizedPrimaryLabel }}</span>
        </button>
      </div>
    </div>
  </article>
</template>
