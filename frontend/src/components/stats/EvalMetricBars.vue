<script setup lang="ts">
import { computed } from "vue";
import { EVAL_MODE_META, type EvalModeKey, formatPercent, toPercentValue } from "../../utils/campusFormat";

export interface EvalMetricItem {
  readonly mode: EvalModeKey;
  readonly hitRate: number;
  readonly citationAccuracy: number;
  readonly refusalAccuracy: number;
  readonly p95LatencyMs: number | null;
}

const props = withDefaults(
  defineProps<{
    readonly items: readonly EvalMetricItem[];
    readonly variant?: "compact" | "detailed";
  }>(),
  { variant: "compact" },
);

const maxLatencyMs = computed<number>(() => {
  let max = 0;
  for (const item of props.items) {
    if (item.p95LatencyMs !== null && item.p95LatencyMs > max) max = item.p95LatencyMs;
  }
  return max > 0 ? max : 100;
});

function latencyRatio(latencyMs: number | null): number {
  if (latencyMs === null || latencyMs <= 0) return 0;
  const floor = props.variant === "compact" ? 0.08 : 0.04;
  return Math.max(floor, Math.min(1, latencyMs / maxLatencyMs.value));
}

interface MetricSpec {
  readonly key: string;
  readonly testId: string;
  readonly title: string;
  readonly hint: string;
  readonly ariaSuffix: string;
  readonly valueText: (item: EvalMetricItem) => string;
  readonly ratio: (item: EvalMetricItem) => number;
  readonly ariaValue: (item: EvalMetricItem) => number;
  readonly ariaMax: () => number;
}

const metricSpecs = computed<readonly MetricSpec[]>(() => {
  const compact = props.variant === "compact";
  return [
    {
      key: "hit",
      testId: "eval-metric-hit-rate",
      title: "命中率",
      hint: compact ? "Hit" : "越高越好",
      ariaSuffix: "命中率",
      valueText: (it) => formatPercent(it.hitRate),
      ratio: (it) => toPercentValue(it.hitRate) / 100,
      ariaValue: (it) => Math.round(toPercentValue(it.hitRate)),
      ariaMax: () => 100,
    },
    {
      key: "cit",
      testId: "eval-metric-citation-accuracy",
      title: "引用准确率",
      hint: compact ? "BR-09" : "越高越好",
      ariaSuffix: "引用准确率",
      valueText: (it) => formatPercent(it.citationAccuracy),
      ratio: (it) => toPercentValue(it.citationAccuracy) / 100,
      ariaValue: (it) => Math.round(toPercentValue(it.citationAccuracy)),
      ariaMax: () => 100,
    },
    {
      key: "ref",
      testId: "eval-metric-refusal-accuracy",
      title: "拒答准确率",
      hint: compact ? "零编造" : "越高越好",
      ariaSuffix: "拒答准确率",
      valueText: (it) => formatPercent(it.refusalAccuracy),
      ratio: (it) => toPercentValue(it.refusalAccuracy) / 100,
      ariaValue: (it) => Math.round(toPercentValue(it.refusalAccuracy)),
      ariaMax: () => 100,
    },
    {
      key: "lat",
      testId: "eval-metric-p95-latency",
      title: "P95 延迟",
      hint: compact ? "ms" : "越低越快",
      ariaSuffix: "P95 延迟",
      valueText: (it) =>
        it.p95LatencyMs !== null
          ? `${compact ? Math.round(it.p95LatencyMs) : it.p95LatencyMs.toFixed(1)} ms`
          : "--",
      ratio: (it) => latencyRatio(it.p95LatencyMs),
      ariaValue: (it) => Math.round(it.p95LatencyMs ?? 0),
      ariaMax: () => Math.round(maxLatencyMs.value),
    },
  ];
});
</script>

<template>
  <div
    :class="
      variant === 'compact'
        ? 'grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-1.5'
        : 'grid grid-cols-1 gap-3.5 lg:grid-cols-2'
    "
  >
    <div
      v-for="spec in metricSpecs"
      :key="spec.key"
      :data-testid="spec.testId"
      :class="
        variant === 'compact'
          ? 'space-y-1 min-w-0'
          : 'rounded-[10px] bg-[var(--hud-sidebar)] p-3.5 space-y-3'
      "
    >
      <div
        :class="
          variant === 'compact'
            ? 'flex items-center justify-between text-[10.5px]'
            : 'flex items-center justify-between'
        "
      >
        <span
          :class="
            variant === 'compact'
              ? 'font-medium text-[var(--hud-ink)] truncate'
              : 'text-xs font-semibold text-[var(--hud-ink)]'
          "
        >
          {{ spec.title }}
        </span>
        <span
          :class="
            variant === 'compact'
              ? 'text-[9.5px] text-[var(--hud-muted)] shrink-0'
              : 'text-[11px] text-[var(--hud-muted)]'
          "
        >
          {{ spec.hint }}
        </span>
      </div>

      <div :class="variant === 'compact' ? 'space-y-1' : 'space-y-2.5'">
        <div
          v-for="item in items"
          :key="`${spec.key}-${item.mode}`"
          :class="variant === 'compact' ? 'space-y-0.5' : 'space-y-1'"
        >
          <div
            :class="
              variant === 'compact'
                ? 'flex items-center justify-between text-[10px] leading-[12px] hud-tabular'
                : 'flex items-center justify-between text-xs'
            "
          >
            <span
              :class="
                variant === 'compact'
                  ? 'text-[var(--hud-dim)] truncate'
                  : 'font-medium text-[var(--hud-dim)]'
              "
            >
              {{ variant === "compact" ? EVAL_MODE_META[item.mode].shortLabel : EVAL_MODE_META[item.mode].fullLabel }}
            </span>
            <span class="font-semibold text-[var(--hud-ink)] hud-tabular shrink-0">
              {{ spec.valueText(item) }}
            </span>
          </div>

          <div
            role="progressbar"
            :aria-label="`${EVAL_MODE_META[item.mode].shortLabel} ${spec.ariaSuffix}`"
            :aria-valuenow="spec.ariaValue(item)"
            aria-valuemin="0"
            :aria-valuemax="spec.ariaMax()"
            :class="
              variant === 'compact'
                ? 'h-[3px] rounded-full bg-[var(--hud-ring-track)] overflow-hidden'
                : 'h-2 w-full overflow-hidden rounded-full bg-[var(--hud-card)]'
            "
          >
            <div
              :class="[
                'h-full w-full origin-left rounded-full transition-transform duration-300 ease-out',
                variant === 'detailed' ? EVAL_MODE_META[item.mode].barClass : '',
              ]"
              :style="{
                transform: `scaleX(${spec.ratio(item).toFixed(4)})`,
                ...(variant === 'compact' ? { backgroundColor: EVAL_MODE_META[item.mode].color } : {}),
              }"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
