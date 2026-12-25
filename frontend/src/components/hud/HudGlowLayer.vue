<script lang="ts">
import type { EdgeDockSide } from "../../api/studentBoard";

export type HudGlowVariant = "strip" | "panel";

const DEFAULT_GLOW_STOPS: readonly [string, string] = ["#0a84ff", "#6cd8ac"];
const SPECULAR_CREST_RGBA = "rgba(255, 255, 255, 0.68)";

function parseHexChannel(pair: string): number | null {
  if (!/^[0-9a-fA-F]{2}$/u.test(pair)) {
    return null;
  }
  const parsed = Number.parseInt(pair, 16);
  return Number.isFinite(parsed) ? parsed : null;
}

export function lightenHexTowardWhite(color: string, ratio = 0.45): string {
  const trimmed = color.trim();
  const clampedRatio = Math.max(0, Math.min(1, ratio));
  let normalized = "";

  if (/^#[0-9a-fA-F]{6}$/u.test(trimmed)) {
    normalized = trimmed.slice(1);
  } else if (/^#[0-9a-fA-F]{3}$/u.test(trimmed)) {
    const c0 = trimmed.charAt(1);
    const c1 = trimmed.charAt(2);
    const c2 = trimmed.charAt(3);
    normalized = `${c0}${c0}${c1}${c1}${c2}${c2}`;
  } else {
    return trimmed;
  }

  const r = parseHexChannel(normalized.slice(0, 2));
  const g = parseHexChannel(normalized.slice(2, 4));
  const b = parseHexChannel(normalized.slice(4, 6));
  if (r === null || g === null || b === null) {
    return trimmed;
  }

  const blend = (channel: number): string => {
    const next = Math.max(
      0,
      Math.min(255, Math.round(channel + (255 - channel) * clampedRatio)),
    );
    return next.toString(16).padStart(2, "0");
  };

  return `#${blend(r)}${blend(g)}${blend(b)}`;
}

export function normalizeGlowStops(
  stops: readonly string[],
): readonly [string, string, ...string[]] {
  const cleaned = stops
    .map((stop) => stop.trim())
    .filter((stop) => stop.length > 0);

  const first = cleaned[0];
  if (first === undefined) {
    return DEFAULT_GLOW_STOPS;
  }
  const second = cleaned[1];
  if (second === undefined) {
    return [first, first];
  }
  return [first, second, ...cleaned.slice(2)];
}

export function buildAmbientHaloGradient(
  stops: readonly string[],
  variant: HudGlowVariant,
): string {
  const normalized = normalizeGlowStops(stops);
  const angle = variant === "strip" ? "180deg" : "135deg";
  return `linear-gradient(${angle}, ${normalized.join(", ")})`;
}

export function buildSpecularConicGradient(stops: readonly string[]): string {
  const normalized = normalizeGlowStops(stops);
  const lightened = normalized.map((stop) => lightenHexTowardWhite(stop, 0.45));
  const head = lightened[0];
  const segments = [...lightened, SPECULAR_CREST_RGBA, head];
  return `conic-gradient(from 0deg at 50% 50%, ${segments.join(", ")})`;
}
</script>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    readonly edgeSide: EdgeDockSide;
    readonly variant: HudGlowVariant;
    readonly stops: readonly string[];
    readonly active: boolean;
    readonly pulseKey: number;
    readonly roundedClass: string;
    readonly paused?: boolean;
  }>(),
  {
    paused: false,
  },
);

const ambientStyle = computed<Record<string, string>>(() => ({
  backgroundImage: buildAmbientHaloGradient(props.stops, props.variant),
}));

const conicRimStyle = computed<Record<string, string>>(() => ({
  backgroundImage: buildSpecularConicGradient(props.stops),
}));

const pulseBloomStyle = computed<Record<string, string>>(() => {
  const lightened = normalizeGlowStops(props.stops).map((stop) =>
    lightenHexTowardWhite(stop, 0.45),
  );
  return {
    backgroundImage: `linear-gradient(135deg, ${SPECULAR_CREST_RGBA}, ${lightened.join(", ")})`,
  };
});

const rimEdgePaddingClass = computed<string>(() =>
  props.edgeSide === "edge-left"
    ? "hud-rim-mask hud-rim-edge-left"
    : "hud-rim-mask hud-rim-edge-right",
);
</script>

<template>
  <div
    data-testid="hud-glow-layer"
    :data-variant="variant"
    :data-active="active ? 'true' : 'false'"
    :data-paused="paused ? 'true' : 'false'"
    :data-edge-side="edgeSide"
    :data-pulse-key="String(pulseKey)"
    aria-hidden="true"
    class="hud-glow-layer pointer-events-none absolute inset-0 overflow-visible"
    :class="paused ? 'hud-glow-paused' : ''"
  >
    <!-- Layer 1: Outward Gaussian Ambient Halo (z-0, GPU-cached blur breathing purely via CALayer opacity) -->
    <div
      data-testid="hud-glow-ambient"
      class="hud-glow-ambient pointer-events-none absolute inset-0 z-0"
      :class="[
        roundedClass,
        variant === 'panel' ? 'hud-glow-blur-panel' : 'hud-glow-blur-strip',
        active ? 'hud-glow-breathe-active' : 'hud-glow-breathe-calm',
      ]"
      :style="ambientStyle"
    />

    <!-- Layer 2: Flowing 1.25px Specular Conic Rim (z-20, 0% CPU repaint via GPU transform-rotated rotor) -->
    <div
      data-testid="hud-glow-conic-rim"
      class="hud-glow-conic-rim pointer-events-none absolute inset-0 z-20 overflow-hidden"
      :class="[roundedClass, rimEdgePaddingClass]"
    >
      <div
        class="hud-conic-rotor"
        :class="active ? 'hud-conic-flow-active' : 'hud-conic-flow-calm'"
        :style="conicRimStyle"
      />
    </div>

    <!-- Layer 3: 1.8s Bloom / Turn Alert Rim Flash Pulse (re-keyed on pulseKey > 0) -->
    <template v-if="pulseKey > 0">
      <div
        :key="`halo-${pulseKey}`"
        data-testid="hud-glow-bloom-halo"
        class="hud-glow-bloom-pulse pointer-events-none absolute inset-0 z-0"
        :class="[
          roundedClass,
          variant === 'panel' ? 'hud-glow-blur-panel' : 'hud-glow-blur-strip',
        ]"
        :style="pulseBloomStyle"
      />
      <div
        :key="`rim-${pulseKey}`"
        data-testid="hud-glow-bloom-rim"
        class="hud-glow-bloom-pulse pointer-events-none absolute inset-0 z-20"
        :class="[roundedClass, rimEdgePaddingClass]"
        :style="pulseBloomStyle"
      />
    </template>
  </div>
</template>

<style scoped>
.hud-glow-blur-strip {
  filter: blur(13px);
  transform: translate3d(0, 0, 0);
  backface-visibility: hidden;
  will-change: opacity;
}

.hud-glow-blur-panel {
  filter: blur(18px);
  transform: translate3d(0, 0, 0);
  backface-visibility: hidden;
  will-change: opacity;
}

.hud-glow-breathe-active {
  animation: hudAmbientBreathe 2.4s ease-in-out infinite;
}

.hud-glow-breathe-calm {
  animation: hudAmbientBreathe 3.8s ease-in-out infinite;
}

.hud-rim-mask {
  padding: 1.25px;
  -webkit-mask:
    linear-gradient(#000 0 0) content-box,
    linear-gradient(#000 0 0);
  -webkit-mask-composite: xor;
  mask:
    linear-gradient(#000 0 0) content-box,
    linear-gradient(#000 0 0);
  mask-composite: exclude;
}

.hud-rim-edge-right {
  padding-right: 0;
}

.hud-rim-edge-left {
  padding-left: 0;
}

.hud-glow-conic-rim {
  opacity: 0.78;
}

.hud-conic-rotor {
  position: absolute;
  left: 50%;
  top: 50%;
  width: 720px;
  height: 720px;
  transform: translate3d(-50%, -50%, 0) rotate(0deg);
  backface-visibility: hidden;
  will-change: transform;
}

.hud-conic-flow-active {
  animation: hudConicSpin 4.4s linear infinite;
}

.hud-conic-flow-calm {
  animation: hudConicSpin 7.2s linear infinite;
}

.hud-glow-paused .hud-glow-ambient,
.hud-glow-paused .hud-conic-rotor,
.hud-glow-paused .hud-glow-bloom-pulse {
  animation-play-state: paused;
}

.hud-glow-bloom-pulse {
  opacity: 0;
  will-change: opacity;
  animation: hudTurnAlertFlash 1.8s cubic-bezier(0.2, 0.8, 0.2, 1) forwards;
}

@keyframes hudAmbientBreathe {
  0%,
  100% {
    opacity: 0.38;
  }
  50% {
    opacity: 0.84;
  }
}

@keyframes hudConicSpin {
  0% {
    transform: translate3d(-50%, -50%, 0) rotate(0deg);
  }
  100% {
    transform: translate3d(-50%, -50%, 0) rotate(360deg);
  }
}

@keyframes hudTurnAlertFlash {
  0% {
    opacity: 0;
  }
  20% {
    opacity: 0.42;
  }
  46% {
    opacity: 0.12;
  }
  70% {
    opacity: 0.32;
  }
  100% {
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .hud-glow-breathe-active,
  .hud-glow-breathe-calm {
    animation: none;
    opacity: 0.46;
  }

  .hud-conic-flow-active,
  .hud-conic-flow-calm {
    animation: none;
    opacity: 0.34;
  }

  .hud-glow-bloom-pulse {
    animation: none;
    opacity: 0;
  }
}
</style>
