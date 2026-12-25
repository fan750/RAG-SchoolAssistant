<script lang="ts">
export type VitalRingLevel = "ok" | "warning" | "critical" | "info" | "idle";
export type VitalRingSize = "xs" | "sm" | "md" | "lg";
export type HudAppearance = "dark" | "light";

export interface VitalRingPeekPayload {
  readonly label: string;
  readonly shortLabel: string;
  readonly figure: string;
  readonly detail: string;
  readonly level: VitalRingLevel;
  readonly percent: number | null;
}

interface RingGeometry {
  readonly diameter: number;
  readonly center: number;
  readonly radius: number;
  readonly strokeWidth: number;
  readonly innerTextClass: string;
  readonly figureTextClass: string;
  readonly labelTextClass: string;
  readonly dotSizePx: number;
}

const COMPACT_RING_MAX_DIAMETER = 34;

const RING_GEOMETRIES: Readonly<Record<VitalRingSize, RingGeometry>> = {
  xs: {
    diameter: 28,
    center: 14,
    radius: 11.4,
    strokeWidth: 2.6,
    innerTextClass: "text-[8.5px]",
    figureTextClass: "text-[9.5px]",
    labelTextClass: "text-[8.5px]",
    dotSizePx: 6,
  },
  sm: {
    diameter: 32,
    center: 16,
    radius: 13.0,
    strokeWidth: 2.8,
    innerTextClass: "text-[9px]",
    figureTextClass: "text-[10.5px]",
    labelTextClass: "text-[9.5px]",
    dotSizePx: 7,
  },
  md: {
    diameter: 44,
    center: 22,
    radius: 18.0,
    strokeWidth: 3.4,
    innerTextClass: "text-[10px]",
    figureTextClass: "text-[11px]",
    labelTextClass: "text-[10px]",
    dotSizePx: 8,
  },
  lg: {
    diameter: 54,
    center: 27,
    radius: 22.2,
    strokeWidth: 4.0,
    innerTextClass: "text-[11px]",
    figureTextClass: "text-[12px]",
    labelTextClass: "text-[10.5px]",
    dotSizePx: 9,
  },
} as const;

export function resolveRingLevelColor(
  level: VitalRingLevel,
  theme: HudAppearance,
): string {
  switch (level) {
    case "ok":
      return theme === "light" ? "var(--hud-ok, #1f9d4c)" : "var(--hud-ok, #3ddc84)";
    case "warning":
      return theme === "light" ? "var(--hud-warn, #c08000)" : "var(--hud-warn, #ffd23f)";
    case "critical":
      return theme === "light" ? "var(--hud-crit, #ff3b30)" : "var(--hud-crit, #ff453a)";
    case "info":
      return theme === "light" ? "var(--hud-turn, #2f62d0)" : "var(--hud-turn, #82aaff)";
    case "idle":
      return theme === "light" ? "var(--hud-idle, #6e6e73)" : "var(--hud-idle, #9a9aa0)";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}

export function resolveRingLevelTextColor(
  level: VitalRingLevel,
  theme: HudAppearance,
): string {
  if (theme === "dark") {
    return resolveRingLevelColor(level, "dark");
  }
  switch (level) {
    case "ok":
      return "#1e7e34";
    case "warning":
      return "#946300";
    case "critical":
      return "#d70015";
    case "info":
      return "#2f62d0";
    case "idle":
      return "#6e6e73";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}

export function resolveRingLevelHex(
  level: VitalRingLevel,
  theme: HudAppearance,
): string {
  switch (level) {
    case "ok":
      return theme === "light" ? "#1f9d4c" : "#3ddc84";
    case "warning":
      return theme === "light" ? "#c08000" : "#ffd23f";
    case "critical":
      return theme === "light" ? "#ff3b30" : "#ff453a";
    case "info":
      return theme === "light" ? "#2f62d0" : "#82aaff";
    case "idle":
      return theme === "light" ? "#6e6e73" : "#9a9aa0";
    default: {
      const _exhaustive: never = level;
      return _exhaustive;
    }
  }
}
</script>

<script setup lang="ts">
import { computed, useSlots } from "vue";

const props = withDefaults(
  defineProps<{
    readonly label: string;
    readonly shortLabel: string;
    readonly figure: string;
    readonly percent: number | null;
    readonly level: VitalRingLevel;
    readonly size?: VitalRingSize | undefined;
    readonly active?: boolean | undefined;
    readonly detail?: string | undefined;
    readonly centerFigure?: string | undefined;
    readonly theme?: HudAppearance | undefined;
  }>(),
  {
    size: "md",
    active: false,
    detail: "",
    centerFigure: undefined,
    theme: "dark",
  },
);

const emit = defineEmits<{
  peek: [payload: VitalRingPeekPayload];
  leave: [];
  select: [];
}>();

const slots = useSlots();

const resolvedSize = computed<VitalRingSize>(() => props.size ?? "md");
const resolvedTheme = computed<HudAppearance>(() => props.theme ?? "dark");
const resolvedActive = computed<boolean>(() => props.active === true);
const resolvedDetail = computed<string>(() => props.detail ?? "");

const geometry = computed<RingGeometry>(() => RING_GEOMETRIES[resolvedSize.value]);
const isCompactRing = computed<boolean>(
  () => geometry.value.diameter <= COMPACT_RING_MAX_DIAMETER,
);
const hasIconSlot = computed<boolean>(() => slots["icon"] !== undefined);
const showLabelBelow = computed<boolean>(
  () => isCompactRing.value || hasIconSlot.value,
);
const trimmedCenterFigure = computed<string>(() => (props.centerFigure ?? "").trim());

const circumference = computed<number>(() => 2 * Math.PI * geometry.value.radius);

const clampedPercent = computed<number | null>(() => {
  if (props.percent === null || !Number.isFinite(props.percent)) {
    return null;
  }
  return Math.max(0, Math.min(100, props.percent));
});

const strokeColor = computed<string>(() =>
  resolveRingLevelColor(props.level, resolvedTheme.value),
);

const figureColor = computed<string>(() =>
  resolveRingLevelTextColor(props.level, resolvedTheme.value),
);

const glowHex = computed<string>(() =>
  resolveRingLevelHex(props.level, resolvedTheme.value),
);

const trackColor = computed<string>(() =>
  resolvedTheme.value === "light"
    ? "var(--hud-ring-track, rgba(0, 0, 0, 0.11))"
    : "var(--hud-ring-track, rgba(255, 255, 255, 0.16))",
);

const strokeDasharray = computed<string>(() => {
  if (clampedPercent.value === null && props.level === "idle") {
    return "2.5 3.5";
  }
  return `${circumference.value.toFixed(2)}`;
});

const strokeDashoffset = computed<string>(() => {
  if (clampedPercent.value === null) {
    if (props.level === "idle") {
      return "0";
    }
    return (circumference.value * 0.24).toFixed(2);
  }
  const effectiveRatio =
    clampedPercent.value === 0
      ? 0
      : Math.max(0.06, clampedPercent.value / 100);
  return (circumference.value * (1 - effectiveRatio)).toFixed(2);
});

const arcOpacity = computed<number>(() => {
  if (clampedPercent.value === 0) {
    return 0;
  }
  if (props.level === "idle") {
    return clampedPercent.value === null ? 0.5 : 0.72;
  }
  return 1;
});

const ariaDescription = computed<string>(() => {
  const pieces = [props.label, props.figure];
  if (resolvedDetail.value.length > 0) {
    pieces.push(resolvedDetail.value);
  }
  return pieces.join(" · ");
});

function handlePeek(): void {
  emit("peek", {
    label: props.label,
    shortLabel: props.shortLabel,
    figure: props.figure,
    detail: resolvedDetail.value,
    level: props.level,
    percent: clampedPercent.value,
  });
}

function handleLeave(): void {
  emit("leave");
}

function handleSelect(): void {
  emit("select");
}
</script>

<template>
  <button
    type="button"
    data-testid="hud-vital-ring"
    :data-level="props.level"
    :data-size="resolvedSize"
    :data-diameter="geometry.diameter"
    :data-compact="isCompactRing ? 'true' : 'false'"
    :data-active="resolvedActive ? 'true' : 'false'"
    :data-hud-theme="resolvedTheme"
    :aria-label="ariaDescription"
    :aria-pressed="resolvedActive"
    :title="ariaDescription"
    class="hud-vital-ring group relative inline-flex flex-col items-center justify-center gap-1 rounded-[12px] px-1.5 py-1.5 transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff] cursor-pointer select-none"
    :class="[
      resolvedActive ? 'hud-vital-ring--active' : '',
      resolvedTheme === 'light' ? 'hud-vital-ring--light' : 'hud-vital-ring--dark',
    ]"
    :style="{ '--ring-accent': glowHex }"
    @mouseenter="handlePeek"
    @focus="handlePeek"
    @mouseleave="handleLeave"
    @blur="handleLeave"
    @click="handleSelect"
  >
    <span
      data-testid="hud-vital-ring-visual"
      class="relative inline-flex shrink-0 items-center justify-center"
      :style="{
        width: `${geometry.diameter}px`,
        height: `${geometry.diameter}px`,
      }"
    >
      <svg
        :width="geometry.diameter"
        :height="geometry.diameter"
        :viewBox="`0 0 ${geometry.diameter} ${geometry.diameter}`"
        class="block overflow-visible"
        aria-hidden="true"
      >
        <circle
          data-testid="hud-vital-ring-track"
          :cx="geometry.center"
          :cy="geometry.center"
          :r="geometry.radius"
          fill="none"
          :stroke="trackColor"
          :stroke-width="geometry.strokeWidth"
        />
        <circle
          data-testid="hud-vital-ring-arc"
          :cx="geometry.center"
          :cy="geometry.center"
          :r="geometry.radius"
          fill="none"
          :stroke="strokeColor"
          :stroke-width="geometry.strokeWidth"
          :stroke-dasharray="strokeDasharray"
          :stroke-dashoffset="strokeDashoffset"
          :stroke-opacity="arcOpacity"
          stroke-linecap="round"
          :transform="`rotate(-90 ${geometry.center} ${geometry.center})`"
          class="hud-vital-ring__arc"
        />
      </svg>

      <!-- Center Slot: small rings (<= 34px) never cram multi-char labels inside -->
      <span
        data-testid="hud-vital-ring-center"
        class="pointer-events-none absolute inset-0 flex items-center justify-center leading-none"
        :class="resolvedTheme === 'light' ? 'text-[#1d1d1f]' : 'text-[#f5f5f7]'"
      >
        <slot v-if="hasIconSlot" name="icon" />
        <span
          v-else-if="isCompactRing && trimmedCenterFigure.length > 0"
          data-testid="hud-vital-ring-center-figure"
          class="hud-tabular font-semibold tracking-tight"
          :class="geometry.innerTextClass"
        >
          {{ trimmedCenterFigure }}
        </span>
        <span
          v-else-if="isCompactRing"
          data-testid="hud-vital-ring-center-dot"
          class="hud-vital-ring__dot rounded-full"
          :style="{
            width: `${geometry.dotSizePx}px`,
            height: `${geometry.dotSizePx}px`,
            backgroundColor: glowHex,
          }"
        />
        <span
          v-else
          data-testid="hud-vital-ring-short-label"
          class="max-w-[82%] truncate font-medium tracking-tight"
          :class="geometry.innerTextClass"
        >
          {{ props.shortLabel }}
        </span>
      </span>
    </span>

    <span class="flex flex-col items-center gap-0.5 leading-none">
      <span
        data-testid="hud-vital-ring-figure"
        class="hud-tabular max-w-[66px] truncate font-semibold leading-none tracking-tight"
        :class="geometry.figureTextClass"
        :style="{ color: figureColor }"
      >
        {{ props.figure }}
      </span>

      <span
        v-if="showLabelBelow"
        data-testid="hud-vital-ring-short-label"
        class="max-w-[66px] truncate font-medium leading-none tracking-tight"
        :class="[
          geometry.labelTextClass,
          resolvedTheme === 'light' ? 'text-[#6e6e73]' : 'text-[#98989d]',
        ]"
      >
        {{ props.shortLabel }}
      </span>
    </span>
  </button>
</template>

<style scoped>
.hud-vital-ring {
  background: transparent;
  border: 1px solid transparent;
}

.hud-vital-ring--dark:hover {
  background: rgba(255, 255, 255, 0.07);
}

.hud-vital-ring--light:hover {
  background: rgba(0, 0, 0, 0.05);
}

.hud-vital-ring--active {
  background: color-mix(in srgb, var(--ring-accent) 14%, transparent);
  border-color: color-mix(in srgb, var(--ring-accent) 40%, transparent);
}

.hud-vital-ring__arc {
  transition:
    stroke-dashoffset 0.42s cubic-bezier(0.2, 0.8, 0.2, 1),
    stroke 0.25s ease,
    stroke-opacity 0.25s ease;
}

.hud-vital-ring:hover .hud-vital-ring__arc,
.hud-vital-ring--active .hud-vital-ring__arc {
  filter: drop-shadow(0 0 3px color-mix(in srgb, var(--ring-accent) 52%, transparent));
}

.hud-vital-ring__dot {
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--ring-accent) 22%, transparent);
}

.hud-tabular {
  font-variant-numeric: tabular-nums;
  font-feature-settings: "tnum" 1;
}

@media (prefers-reduced-motion: reduce) {
  .hud-vital-ring__arc {
    transition-duration: 0.01ms;
  }
}
</style>
