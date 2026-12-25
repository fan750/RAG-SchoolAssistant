<script setup lang="ts">
import { computed } from "vue";
import {
  AlertTriangle,
  BellRing,
  Check,
  ExternalLink,
  ShieldCheck,
  Terminal,
} from "lucide-vue-next";

import type { HudAlertKind, HudAlertSeverity } from "./HudLeftRailAndTree.vue";

const props = withDefaults(
  defineProps<{
    badge: string;
    kind: HudAlertKind | "tool_trace";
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

const badgeClasses = computed<string>(() => {
  switch (props.severity) {
    case "critical":
      return "border-[var(--hud-crit,#ff453a)]/40 bg-[var(--hud-crit,#ff453a)]/15 text-[var(--hud-crit,#ff453a)]";
    case "warning":
      return "border-[var(--hud-warn,#ffd23f)]/40 bg-[var(--hud-warn,#ffd23f)]/15 text-[var(--hud-warn,#ffd23f)]";
    case "ok":
      return "border-[var(--hud-ok,#3ddc84)]/40 bg-[var(--hud-ok,#3ddc84)]/15 text-[var(--hud-ok,#3ddc84)]";
    case "info":
      return "border-[var(--hud-blue,#0a84ff)]/40 bg-[var(--hud-blue,#0a84ff)]/15 text-[var(--hud-turn,#82aaff)]";
    default: {
      const _exhaustive: never = props.severity;
      return _exhaustive;
    }
  }
});

const accentBarClass = computed<string>(() => {
  switch (props.severity) {
    case "critical":
      return "bg-[var(--hud-crit,#ff453a)]";
    case "warning":
      return "bg-[var(--hud-warn,#ffd23f)]";
    case "ok":
      return "bg-[var(--hud-ok,#3ddc84)]";
    case "info":
      return "bg-[var(--hud-blue,#0a84ff)]";
    default: {
      const _exhaustive: never = props.severity;
      return _exhaustive;
    }
  }
});

const secondaryButtonClasses = computed<string>(() => {
  if (props.severity === "critical" || props.kind === "pending_change") {
    return "border-[var(--hud-crit,#ff453a)]/35 bg-[var(--hud-crit,#ff453a)]/12 text-[var(--hud-crit,#ff453a)] hover:bg-[var(--hud-crit,#ff453a)]/20";
  }
  return "border-[var(--hud-border,rgba(255,255,255,0.12))] bg-white/5 text-[var(--hud-dim,#98989d)] hover:bg-white/10 hover:text-[var(--hud-ink,#f5f5f7)]";
});
const normalizedTimestamp = computed<string | null>(() => {
  const val = props.timestamp?.trim();
  return val !== undefined && val.length > 0 ? val : null;
});

const normalizedCommandPreview = computed<string | null>(() => {
  const val = props.commandPreview?.trim();
  return val !== undefined && val.length > 0 ? val : null;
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
    class="relative overflow-hidden rounded-2xl border border-[var(--hud-border,rgba(255,255,255,0.12))] bg-[var(--hud-card,rgba(255,255,255,0.05))] p-3.5 transition-colors hover:bg-[var(--hud-card-hover,rgba(255,255,255,0.08))]"
  >
    <span
      :class="['absolute inset-y-0 left-0 w-1', accentBarClass]"
      aria-hidden="true"
    />

    <div class="space-y-2.5 pl-2">
      <!-- Header Row -->
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex flex-wrap items-center gap-2">
          <span
            data-testid="action-card-badge"
            :class="[
              'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold leading-none',
              badgeClasses,
            ]"
          >
            <Terminal v-if="kind === 'tool_trace' || kind === 'shuttle'" class="h-3 w-3" />
            <ShieldCheck v-else-if="kind === 'auth_required'" class="h-3 w-3" />
            <BellRing v-else-if="kind === 'event_update'" class="h-3 w-3" />
            <AlertTriangle v-else class="h-3 w-3" />
            {{ badge }}
          </span>
          <h3 class="text-xs font-semibold text-[var(--hud-ink,#f5f5f7)]">
            {{ title }}
          </h3>
        </div>

        <span
          v-if="normalizedTimestamp !== null"
          class="text-[10px] text-[var(--hud-muted,#6e6e73)] tabular-nums"
        >
          {{ normalizedTimestamp }}
        </span>
      </div>

      <!-- Summary -->
      <p class="text-xs leading-relaxed text-[var(--hud-dim,#98989d)]">
        {{ summary }}
      </p>

      <!-- Monospace Command / Evidence Inset Box -->
      <div
        v-if="normalizedCommandPreview !== null"
        data-testid="action-card-command"
        class="rounded-xl border border-white/10 bg-black/25 px-3 py-2 font-mono text-[11px] leading-relaxed text-[var(--hud-ink,#f5f5f7)] break-all"
      >
        {{ normalizedCommandPreview }}
      </div>

      <!-- Bottom Action Bar -->
      <div
        v-if="
          normalizedSecondaryLabel !== null ||
          normalizedPrimaryLabel !== null ||
          normalizedOfficialUrl !== null
        "
        class="flex flex-wrap items-center justify-between gap-2 pt-0.5"
      >
        <div class="flex flex-wrap items-center gap-2">
          <button
            v-if="normalizedSecondaryLabel !== null"
            type="button"
            data-testid="action-card-secondary-btn"
            :class="[
              'inline-flex items-center gap-1 rounded-xl border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer',
              secondaryButtonClasses,
            ]"
            @click="emit('secondary-action')"
          >
            {{ normalizedSecondaryLabel }}
          </button>

          <a
            v-if="normalizedOfficialUrl !== null"
            :href="normalizedOfficialUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="inline-flex items-center gap-1 text-[11px] text-[var(--hud-dim,#98989d)] hover:text-[var(--hud-ink,#f5f5f7)]"
          >
            官方来源
            <ExternalLink class="h-3 w-3" />
          </a>
        </div>

        <button
          v-if="normalizedPrimaryLabel !== null"
          type="button"
          :disabled="busy"
          data-testid="action-card-primary-btn"
          class="inline-flex items-center gap-1.5 rounded-xl bg-[var(--hud-ok,#3ddc84)] px-3.5 py-1.5 text-xs font-semibold text-[#081b0f] shadow-xs transition-all hover:brightness-105 active:scale-[0.98] disabled:opacity-50 cursor-pointer"
          @click="emit('primary-action')"
        >
          <Check class="h-3.5 w-3.5 stroke-[2.5]" />
          <span>{{ normalizedPrimaryLabel }}</span>
        </button>
      </div>
    </div>
  </article>
</template>
