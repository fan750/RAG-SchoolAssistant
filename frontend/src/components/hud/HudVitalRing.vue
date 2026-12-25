<script lang="ts">
export type VitalRingLevel = "ok" | "warning" | "critical" | "idle";
export type VitalRingSize = "sm" | "md" | "lg";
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
}

const RING_GEOMETRIES: Readonly<Record<VitalRingSize, RingGeometry>> = {
  sm: {
    diameter: 36,
    center: 18,
    radius: 14.4,
    strokeWidth: 3.2,
    innerTextClass: "text-[9px]",
    figureTextClass: "text-[10px]",
  },
  md: {
    diameter: 44,
    center: 22,
    radius: 17.8,
    strokeWidth: 3.6,
    innerTextClass: "text-[10px]",
    figureTextClass: "text-[11px]",
  },
  lg: {
    diameter: 54,
    center: 27,
    radius: 22,
    strokeWidth: 4.2,
    innerTextClass: "text-[11px]",
    figureTextClass: "text-[12px]",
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
    case "idle":
      return theme === "light" ? "var(--hud-idle, #6e6e73)" : "var(--hud-idle, #9a9aa0)";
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
import { computed } from "vue";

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
    readonly theme?: HudAppearance | undefined;
  }>(),
  {
    size: "md",
    active: false,
    detail: "",
    theme: "dark",
  },
);

const emit = defineEmits<{
  peek: [payload: VitalRingPeekPayload];
  leave: [];
  select: [];
}>();

const resolvedSize = computed<VitalRingSize>(() => props.size ?? "md");
const resolvedTheme = computed<HudAppearance>(() => props.theme ?? "dark");
const resolvedActive = computed<boolean>(() => props.active === true);
const resolvedDetail = computed<string>(() => props.detail ?? "");

const geometry = computed<RingGeometry>(() => RING_GEOMETRIES[resolvedSize.value]);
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

const glowHex = computed<string>(() =>
  resolveRingLevelHex(props.level, resolvedTheme.value),
);

const trackColor = computed<string>(() =>
  resolvedTheme.value === "light"
    ? "rgba(0, 0, 0, 0.12)"
    : "rgba(255, 255, 255, 0.16)",
);

const strokeDasharray = computed<string>(() => {
  if (clampedPercent.value === null && props.level === "idle") {
    return "3 3.5";
  }
  return `${circumference.value.toFixed(2)}`;
});

const strokeDashoffset = computed<string>(() => {
  if (clampedPercent.value === null) {
    if (props.level === "idle") {
      return "0";
    }
    return (circumference.value * 0.22).toFixed(2);
  }
  const effectiveRatio =
    clampedPercent.value === 0
      ? 0
      : Math.max(0.05, clampedPercent.value / 100);
  return (circumference.value * (1 - effectiveRatio)).toFixed(2);
});

const arcOpacity = computed<number>(() => {
  if (props.level === "idle") {
    return clampedPercent.value === null ? 0.55 : 0.72;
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
    :data-active="resolvedActive ? 'true' : 'false'"
    :data-hud-theme="resolvedTheme"
    :aria-label="ariaDescription"
    :aria-pressed="resolvedActive"
    :title="ariaDescription"
    class="hud-vital-ring group relative inline-flex flex-col items-center justify-center gap-1 rounded-2xl px-1.5 py-1 transition-all duration-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff] cursor-pointer select-none"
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
      class="relative inline-flex items-center justify-center"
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

      <span
        data-testid="hud-vital-ring-short-label"
        class="pointer-events-none absolute inset-0 flex items-center justify-center font-medium leading-none tracking-tight"
        :class="[
          geometry.innerTextClass,
          resolvedTheme === 'light' ? 'text-[#1d1d1f]' : 'text-[#f5f5f7]',
        ]"
      >
        {{ props.shortLabel }}
      </span>
    </span>

    <span
      data-testid="hud-vital-ring-figure"
      class="hud-tabular max-w-[58px] truncate font-semibold leading-none tracking-tight"
      :class="geometry.figureTextClass"
      :style="{ color: strokeColor }"
    >
      {{ props.figure }}
    </span>
  </button>
</template>

<style scoped>
.hud-vital-ring {
  background: transparent;
  border: 1px solid transparent;
}

.hud-vital-ring--dark:hover {
  background: rgba(255, 255, 255, 0.08);
}

.hud-vital-ring--light:hover {
  background: rgba(0, 0, 0, 0.06);
}

.hud-vital-ring--active {
  background: color-mix(in srgb, var(--ring-accent) 16%, transparent);
  border-color: color-mix(in srgb, var(--ring-accent) 48%, transparent);
}

.hud-vital-ring__arc {
  transition:
    stroke-dashoffset 0.4s cubic-bezier(0.2, 0.8, 0.2, 1),
    stroke 0.25s ease,
    stroke-opacity 0.25s ease;
}

.hud-vital-ring:hover .hud-vital-ring__arc,
.hud-vital-ring--active .hud-vital-ring__arc {
  filter: drop-shadow(0 0 4px color-mix(in srgb, var(--ring-accent) 60%, transparent));
}

.hud-tabular {
  font-variant-numeric: tabular-nums;
}
</style>
