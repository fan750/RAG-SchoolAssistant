<script lang="ts">
import type { EdgeDockSide } from "../../api/studentBoard";
import {
  AGENT_HUD_GLOW_DEFAULTS,
  type GlowEffect,
  type GlowStyle,
} from "./glow/glow-motion";

export type HudGlowVariant = "strip" | "panel";

export {
  AGENT_HUD_GLOW_DEFAULTS,
  GLOW_EFFECTS,
  GLOW_STYLES,
  type GlowEffect,
  type GlowStyle,
} from "./glow/glow-motion";
export {
  AGENT_HUD_ALERT_ACCENTS,
  type GlowAlertSpan,
} from "./glow/glow-alert";

const DEFAULT_STRIP_WIDTH = 40;
const DEFAULT_STRIP_HEIGHT = 196;
const DEFAULT_PANEL_WIDTH = 516;
const DEFAULT_PANEL_HEIGHT = 452;

/** Normalize 0..N stops into AgentHUD's 4-slot palette (idle #9a9aa0 when empty). */
export function resolveGlowPalette(
  stops: readonly string[],
): {
  readonly palette: readonly [string, string, string, string];
  readonly stopCount: number;
  readonly noReadings: boolean;
} {
  const cleaned = stops
    .map((stop) => stop.trim())
    .filter((stop) => stop.length > 0);

  if (cleaned.length === 0) {
    const idle = AGENT_HUD_GLOW_DEFAULTS.idleGrey;
    return {
      palette: [idle, idle, idle, idle],
      stopCount: 1,
      noReadings: true,
    };
  }

  if (cleaned.length <= 4) {
    const at = (index: number): string =>
      cleaned[Math.min(index, cleaned.length - 1)] ?? AGENT_HUD_GLOW_DEFAULTS.idleGrey;
    return {
      palette: [at(0), at(1), at(2), at(3)],
      stopCount: cleaned.length,
      noReadings: false,
    };
  }

  const pick = (index: number): string => {
    const mapped = Math.round((index / 3) * (cleaned.length - 1));
    return cleaned[mapped] ?? AGENT_HUD_GLOW_DEFAULTS.idleGrey;
  };
  return {
    palette: [pick(0), pick(1), pick(2), pick(3)],
    stopCount: 4,
    noReadings: false,
  };
}

/** Exact EdgeGlow transform from agent-hud-open/src/packages/hud/src/scene/DockGlow.tsx. */
export function edgeGlowTransform(edgeSide: EdgeDockSide): string {
  return edgeSide === "edge-left" ? "scaleX(-1) rotate(90deg)" : "rotate(90deg)";
}
</script>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";

import {
  AGENT_HUD_ALERT_ACCENTS,
  type GlowAlertSpan,
  ensureFlashKeyframesInjected,
  flashAnimation,
  flashMask,
} from "./glow/glow-alert";
import { type GpuPaint, type PaintValues, startGpuPaint } from "./glow/glow-gpu";
import {
  GLOW_EFFECTS,
  GLOW_STYLES,
  breathFrames,
  breathTiming,
  glowMotion,
  glowPadding,
  halfBreath,
  retimedBreath,
} from "./glow/glow-motion";
import { RIM_COLORS, RIM_NUMBERS, RIM_PAINT } from "./glow/glow-rim-shader";
import { paintStaticRim, releaseCanvas } from "./glow/static-rim";

const props = withDefaults(
  defineProps<{
    readonly edgeSide: EdgeDockSide;
    readonly variant: HudGlowVariant;
    readonly stops: readonly string[];
    readonly active: boolean;
    readonly pulseKey: number;
    readonly flash?: boolean;
    readonly width?: number | undefined;
    readonly height?: number | undefined;
    readonly radius?: number | undefined;
    readonly flare?: number | undefined;
    readonly attached?: boolean | undefined;
    readonly glowStyle?: GlowStyle | undefined;
    readonly glowEffect?: GlowEffect | undefined;
    readonly range?: number | undefined;
    readonly blur?: number | undefined;
    readonly brightness?: number | undefined;
    readonly amplitude?: number | undefined;
    readonly outwardOnly?: boolean | undefined;
    readonly pitch?: number | undefined;
    readonly core?: number | undefined;
    readonly fade?: number | undefined;
    readonly density?: number | undefined;
    readonly breathSeconds?: number | undefined;
    readonly idleBreathSeconds?: number | undefined;
    readonly alertColor?: string | undefined;
    readonly alertWarning?: boolean | undefined;
    readonly alertSpan?: GlowAlertSpan | null | undefined;
    readonly paused?: boolean | undefined;
    readonly reduceMotion?: boolean | undefined;
  }>(),
  {
    flash: true,
    width: undefined,
    height: undefined,
    radius: 16,
    flare: undefined,
    attached: true,
    glowStyle: AGENT_HUD_GLOW_DEFAULTS.style,
    glowEffect: AGENT_HUD_GLOW_DEFAULTS.effect,
    range: AGENT_HUD_GLOW_DEFAULTS.glowRange,
    blur: AGENT_HUD_GLOW_DEFAULTS.glowBlur,
    brightness: AGENT_HUD_GLOW_DEFAULTS.glowBrightness,
    amplitude: AGENT_HUD_GLOW_DEFAULTS.breathAmplitude,
    outwardOnly: AGENT_HUD_GLOW_DEFAULTS.glowOutwardOnly,
    pitch: AGENT_HUD_GLOW_DEFAULTS.glowGridPitch,
    core: AGENT_HUD_GLOW_DEFAULTS.glowGridCore,
    fade: AGENT_HUD_GLOW_DEFAULTS.glowGridFade,
    density: AGENT_HUD_GLOW_DEFAULTS.glowGridDensity,
    breathSeconds: AGENT_HUD_GLOW_DEFAULTS.breathSeconds,
    idleBreathSeconds: AGENT_HUD_GLOW_DEFAULTS.idleBreathSeconds,
    alertColor: AGENT_HUD_ALERT_ACCENTS.turn,
    alertWarning: false,
    alertSpan: null,
    paused: false,
    reduceMotion: false,
  },
);

const boxWidth = computed<number>(
  () =>
    props.width ??
    (props.variant === "panel" ? DEFAULT_PANEL_WIDTH : DEFAULT_STRIP_WIDTH),
);
const boxHeight = computed<number>(
  () =>
    props.height ??
    (props.variant === "panel" ? DEFAULT_PANEL_HEIGHT : DEFAULT_STRIP_HEIGHT),
);

// Side docks draw lying on the top edge (length = boxHeight, depth = boxWidth)
// then rotate/mirror onto edge-right or edge-left so stops run top-to-bottom.
const length = computed<number>(() => boxHeight.value);
const depth = computed<number>(() => boxWidth.value);
const effectiveFlare = computed<number>(
  () =>
    props.flare ??
    (props.variant === "strip" ? AGENT_HUD_GLOW_DEFAULTS.dockedFlare : 0),
);
const effectiveRadius = computed<number>(() => props.radius ?? 16);
const effectiveAttached = computed<boolean>(() => props.attached ?? true);
const effectiveStyle = computed<GlowStyle>(
  () => props.glowStyle ?? AGENT_HUD_GLOW_DEFAULTS.style,
);
const effectiveEffect = computed<GlowEffect>(
  () => props.glowEffect ?? AGENT_HUD_GLOW_DEFAULTS.effect,
);
const effectiveRange = computed<number>(
  () => props.range ?? AGENT_HUD_GLOW_DEFAULTS.glowRange,
);
const effectiveBlur = computed<number>(
  () => props.blur ?? AGENT_HUD_GLOW_DEFAULTS.glowBlur,
);
const effectivePitch = computed<number>(
  () => props.pitch ?? AGENT_HUD_GLOW_DEFAULTS.glowGridPitch,
);
const effectiveCore = computed<number>(
  () => props.core ?? AGENT_HUD_GLOW_DEFAULTS.glowGridCore,
);
const effectiveFade = computed<number>(
  () => props.fade ?? AGENT_HUD_GLOW_DEFAULTS.glowGridFade,
);
const effectiveDensity = computed<number>(
  () => props.density ?? AGENT_HUD_GLOW_DEFAULTS.glowGridDensity,
);
const effectiveOutwardOnly = computed<boolean>(
  () => props.outwardOnly ?? AGENT_HUD_GLOW_DEFAULTS.glowOutwardOnly,
);
const effectiveAmplitude = computed<number>(
  () => props.amplitude ?? AGENT_HUD_GLOW_DEFAULTS.breathAmplitude,
);

const paletteInfo = computed(() => resolveGlowPalette(props.stops));
const strength = computed<number>(() =>
  paletteInfo.value.noReadings
    ? AGENT_HUD_GLOW_DEFAULTS.idleBrightness
    : (props.brightness ?? AGENT_HUD_GLOW_DEFAULTS.glowBrightness),
);
const padding = computed<number>(() =>
  glowPadding(
    effectiveStyle.value,
    effectiveRange.value,
    effectiveBlur.value,
    effectiveCore.value,
    effectiveFade.value,
    effectivePitch.value,
  ),
);

const systemReduced = ref<boolean>(false);
const pageVisible = ref<boolean>(
  typeof document === "undefined" ? true : !document.hidden,
);
const gpuReady = ref<boolean>(false);
const gpuFailed = ref<boolean>(false);

const reducedMotion = computed<boolean>(
  () => (props.reduceMotion ?? false) || systemReduced.value,
);
const moves = computed<boolean>(
  () =>
    !paletteInfo.value.noReadings &&
    !(props.paused ?? false) &&
    !reducedMotion.value &&
    pageVisible.value,
);
// Breathing changes only opacity. Keep the static rim and its backing store
// through hover transitions instead of constructing two new GPU surfaces.
const still = computed(() => !moves.value || gpuFailed.value ||
  (effectiveStyle.value === "blur" && effectiveEffect.value === "breathe"));
const cycle = computed<number>(() => {
  const seconds = props.active
    ? (props.breathSeconds ?? AGENT_HUD_GLOW_DEFAULTS.breathSeconds)
    : (props.idleBreathSeconds ?? AGENT_HUD_GLOW_DEFAULTS.idleBreathSeconds);
  return Math.max(0.25, seconds);
});
const motion = computed(() =>
  glowMotion(
    effectiveStyle.value,
    effectiveEffect.value,
    cycle.value,
    moves.value,
    !gpuFailed.value,
  ),
);
const drawn = computed<boolean>(
  () => length.value > 0 && depth.value > 0 && strength.value > 0,
);
const rendererMode = computed<"static" | "webgpu">(() =>
  still.value || !gpuReady.value ? "static" : "webgpu",
);
const motionLabel = computed<string>(() =>
  motion.value.pulse
    ? "pulse"
    : motion.value.framesPerSecond > 0
      ? `${motion.value.framesPerSecond}fps`
      : "still",
);

const rotatedHostStyle = computed<Record<string, string>>(() => ({
  position: "absolute",
  left: `${(boxWidth.value - length.value) / 2}px`,
  top: `${(boxHeight.value - depth.value) / 2}px`,
  width: `${length.value}px`,
  height: `${depth.value}px`,
  transform: edgeGlowTransform(props.edgeSide),
}));

const overhangStyle = computed<Record<string, string>>(() => ({
  position: "absolute",
  pointerEvents: "none",
  left: `${-padding.value}px`,
  top: `${-padding.value}px`,
  width: `${length.value + padding.value * 2}px`,
  height: `${depth.value + padding.value * 2}px`,
}));

// DOM refs
const breathHostRef = ref<HTMLDivElement | null>(null);
const staticCanvasRef = ref<HTMLCanvasElement | null>(null);
const gpuHostRef = ref<HTMLDivElement | null>(null);
const flashCanvasRef = ref<HTMLCanvasElement | null>(null);

// Segmented 1.8 s alert flash state (AgentHUD glow-alert / glow-flash)
const activeFlashKey = ref<number>(0);

const flashStyle = computed<Record<string, string>>(() => {
  const anim = flashAnimation(props.alertWarning ?? false, reducedMotion.value);
  const mask = flashMask(
    props.alertSpan ?? null,
    length.value,
    padding.value,
    length.value,
    0,
  );
  const style: Record<string, string> = {
    position: "absolute",
    inset: "0",
    opacity: "0",
    animation: anim,
  };
  if (mask !== undefined) {
    style["maskImage"] = mask;
    style["WebkitMaskImage"] = mask;
  }
  return style;
});

function handleFlashAnimationEnd(event: AnimationEvent): void {
  if (event.target !== event.currentTarget) {
    return;
  }
  activeFlashKey.value = 0;
}

// GPU + Clock runtime
let gpuPaint: GpuPaint | null = null;
let gpuStartMs = 0;
let clockTimerId: ReturnType<typeof setInterval> | null = null;

// Core Animation / Web Animations API breath runtime (useGlowBreath)
let breathAnimation: Animation | null = null;
let breathLastAmplitude = -1;

function stopBreathAnimation(): void {
  if (breathAnimation !== null) {
    try {
      breathAnimation.cancel();
    } catch {
      // Ignore detached element cancel errors.
    }
    breathAnimation = null;
    breathLastAmplitude = -1;
  }
}

function syncBreathAnimation(): void {
  const el = breathHostRef.value;
  if (!motion.value.pulse || !drawn.value || el === null) {
    stopBreathAnimation();
    return;
  }
  if (typeof el.animate !== "function") {
    return;
  }

  if (breathAnimation === null) {
    breathAnimation = el.animate(
      breathFrames(effectiveAmplitude.value),
      breathTiming(cycle.value),
    );
    breathLastAmplitude = effectiveAmplitude.value;
    return;
  }

  if (breathLastAmplitude !== effectiveAmplitude.value) {
    breathLastAmplitude = effectiveAmplitude.value;
    const effect = breathAnimation.effect;
    if (effect !== null && "setKeyframes" in effect && typeof effect.setKeyframes === "function") {
      effect.setKeyframes(breathFrames(effectiveAmplitude.value));
    }
  }

  const effect = breathAnimation.effect;
  if (effect !== null) {
    const rawDuration = effect.getTiming().duration;
    const fromHalf = typeof rawDuration === "number" ? rawDuration : Number(rawDuration);
    const toHalf = halfBreath(cycle.value);
    if (Number.isFinite(fromHalf) && fromHalf !== toHalf) {
      const current = Number(breathAnimation.currentTime ?? 0);
      effect.updateTiming({ duration: toHalf });
      breathAnimation.currentTime = retimedBreath(current, fromHalf, toHalf);
    }
  }
}

function buildGpuValues(): PaintValues {
  const { palette, stopCount } = paletteInfo.value;
  return {
    stripWidth: length.value,
    stripHeight: depth.value,
    boxWidth: length.value,
    boxHeight: depth.value,
    offsetX: 0,
    offsetY: 0,
    padding: padding.value,
    corner: effectiveRadius.value,
    shoulder: effectiveFlare.value,
    attachedEdge: effectiveAttached.value ? 1 : 0,
    pattern: Math.max(0, GLOW_STYLES.indexOf(effectiveStyle.value)),
    motionKind: Math.max(0, GLOW_EFFECTS.indexOf(effectiveEffect.value)),
    cycle: cycle.value,
    depth: motion.value.pulse ? 0 : effectiveAmplitude.value,
    strength: strength.value,
    reach: effectiveRange.value,
    outwardFalloff: effectiveOutwardOnly.value ? 1 : 0,
    feather: effectiveBlur.value,
    cellPitch: effectivePitch.value,
    coreRows: effectiveCore.value,
    fadeRows: effectiveFade.value,
    cellDensity: effectiveDensity.value,
    colorA: palette[0],
    colorB: palette[1],
    colorC: palette[2],
    colorD: palette[3],
    stopCount,
  };
}

function redrawStaticMain(): void {
  const canvas = staticCanvasRef.value;
  if (canvas === null || !drawn.value) {
    return;
  }
  paintStaticRim(canvas, {
    width: length.value,
    height: depth.value,
    padding: padding.value,
    radius: effectiveRadius.value,
    flare: effectiveFlare.value,
    attached: effectiveAttached.value,
    style: effectiveStyle.value,
    colors: paletteInfo.value.palette,
    stopCount: paletteInfo.value.stopCount,
    range: effectiveRange.value,
    outwardOnly: effectiveOutwardOnly.value,
    blur: effectiveBlur.value,
    pitch: effectivePitch.value,
    core: effectiveCore.value,
    fade: effectiveFade.value,
    density: effectiveDensity.value,
    brightness: strength.value,
  });
}

function redrawFlashCanvas(): void {
  const canvas = flashCanvasRef.value;
  if (canvas === null || activeFlashKey.value <= 0 || !drawn.value) {
    return;
  }
  const color = props.alertColor ?? AGENT_HUD_ALERT_ACCENTS.turn;
  paintStaticRim(canvas, {
    width: length.value,
    height: depth.value,
    padding: padding.value,
    radius: effectiveRadius.value,
    flare: effectiveFlare.value,
    attached: effectiveAttached.value,
    style: effectiveStyle.value,
    colors: [color, color, color, color],
    stopCount: 1,
    range: effectiveRange.value,
    outwardOnly: effectiveOutwardOnly.value,
    blur: effectiveBlur.value,
    pitch: effectivePitch.value,
    core: effectiveCore.value,
    fade: effectiveFade.value,
    density: effectiveDensity.value,
    brightness: 1,
  });
}

function stopGpuClock(): void {
  if (clockTimerId !== null) {
    clearInterval(clockTimerId);
    clockTimerId = null;
  }
}

function syncGpuClock(): void {
  stopGpuClock();
  const fps = motion.value.framesPerSecond;
  if (still.value || fps <= 0 || gpuPaint === null) {
    return;
  }
  clockTimerId = setInterval(() => {
    gpuPaint?.update({
      clock: (performance.now() - gpuStartMs) / 1000,
    });
  }, 1000 / fps);
}

function disposeGpu(): void {
  stopGpuClock();
  if (gpuPaint !== null) {
    gpuPaint.dispose();
    gpuPaint = null;
  }
  gpuReady.value = false;
}

function mountOrSyncGpu(): void {
  if (still.value || !drawn.value) {
    disposeGpu();
    return;
  }
  const host = gpuHostRef.value;
  if (host === null) {
    return;
  }
  if (gpuPaint === null) {
    gpuStartMs = performance.now();
    gpuPaint = startGpuPaint({
      host,
      numbers: RIM_NUMBERS,
      colors: RIM_COLORS,
      paint: RIM_PAINT,
      values: { ...buildGpuValues(), clock: 0 },
      onReady: () => {
        gpuReady.value = true;
      },
      onUnavailable: () => {
        gpuFailed.value = true;
        gpuReady.value = false;
      },
    });
    syncGpuClock();
    return;
  }
  gpuPaint.update({ ...buildGpuValues(), clock: (performance.now() - gpuStartMs) / 1000 });
  syncGpuClock();
}

// Watchers
watch(cycle, (next, previous) => {
  if (gpuPaint === null) return;
  // The shader divides elapsed seconds by the cycle. Keep that phase unchanged.
  const now = performance.now();
  gpuStartMs = now - (now - gpuStartMs) * next / previous;
});

watch(
  [
    drawn,
    length,
    depth,
    padding,
    effectiveRadius,
    effectiveFlare,
    effectiveAttached,
    effectiveStyle,
    paletteInfo,
    effectiveRange,
    effectiveOutwardOnly,
    effectiveBlur,
    effectivePitch,
    effectiveCore,
    effectiveFade,
    effectiveDensity,
    strength,
    still,
    gpuReady,
  ],
  () => {
    void nextTick(() => {
      if (still.value || !gpuReady.value) {
        redrawStaticMain();
      }
    });
  },
  { flush: "post" },
);

watch(
  [
    still,
    drawn,
    length,
    depth,
    padding,
    effectiveRadius,
    effectiveFlare,
    effectiveAttached,
    effectiveStyle,
    effectiveEffect,
    paletteInfo,
    cycle,
    effectiveAmplitude,
    strength,
    effectiveRange,
    effectiveOutwardOnly,
    effectiveBlur,
    effectivePitch,
    effectiveCore,
    effectiveFade,
    effectiveDensity,
    motion,
  ],
  () => {
    void nextTick(() => {
      mountOrSyncGpu();
      syncBreathAnimation();
    });
  },
  { flush: "post" },
);

watch(
  () => props.pulseKey,
  (nextKey) => {
    if (props.flash && nextKey > 0 && !props.paused) {
      ensureFlashKeyframesInjected();
      activeFlashKey.value = nextKey;
      void nextTick(() => {
        redrawFlashCanvas();
      });
    } else if (nextKey <= 0) {
      activeFlashKey.value = 0;
    }
  },
);

watch(
  () => props.paused,
  (isPaused) => {
    if (isPaused) {
      activeFlashKey.value = 0;
    }
  },
);

// System reduced-motion + document visibility listeners
let motionMediaQuery: MediaQueryList | null = null;
function handleReducedMotionChange(): void {
  if (motionMediaQuery !== null) {
    systemReduced.value = motionMediaQuery.matches;
  }
}
function handleVisibilityChange(): void {
  if (typeof document !== "undefined") {
    pageVisible.value = !document.hidden;
  }
}

onMounted(() => {
  ensureFlashKeyframesInjected();
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    motionMediaQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    systemReduced.value = motionMediaQuery.matches;
    motionMediaQuery.addEventListener("change", handleReducedMotionChange);
  }
  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", handleVisibilityChange);
  }
  if (props.flash && props.pulseKey > 0 && !props.paused) {
    activeFlashKey.value = props.pulseKey;
  }
  void nextTick(() => {
    redrawStaticMain();
    mountOrSyncGpu();
    syncBreathAnimation();
    redrawFlashCanvas();
  });
});

onUnmounted(() => {
  stopBreathAnimation();
  disposeGpu();
  releaseCanvas(staticCanvasRef.value);
  releaseCanvas(flashCanvasRef.value);
  if (motionMediaQuery !== null) {
    motionMediaQuery.removeEventListener("change", handleReducedMotionChange);
    motionMediaQuery = null;
  }
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  }
});
</script>

<template>
  <div
    v-if="drawn"
    data-testid="hud-glow-layer"
    :data-hud-glow="effectiveStyle"
    :data-glow-effect="effectiveEffect"
    :data-renderer="rendererMode"
    :data-motion="motionLabel"
    :data-variant="variant"
    :data-active="active ? 'true' : 'false'"
    :data-paused="paused ? 'true' : 'false'"
    :data-edge-side="edgeSide"
    :data-pulse-key="String(pulseKey)"
    aria-hidden="true"
    class="hud-dock-glow pointer-events-none absolute inset-0 z-0 overflow-visible"
  >
    <div :style="rotatedHostStyle">
      <div :style="overhangStyle">
        <div
          ref="breathHostRef"
          data-glow-breath
          data-testid="hud-glow-breath"
          class="absolute inset-0"
        >
          <canvas
            v-if="still || !gpuReady"
            ref="staticCanvasRef"
            data-testid="hud-glow-static-canvas"
            class="block h-full w-full"
          />
          <div
            v-if="!still"
            ref="gpuHostRef"
            data-testid="hud-glow-gpu-host"
            class="absolute inset-0 h-full w-full"
            :style="{ opacity: gpuReady ? 1 : 0 }"
          />
        </div>

        <div
          v-if="activeFlashKey > 0"
          :key="`flash-${activeFlashKey}`"
          data-testid="hud-glow-alert-flash"
          :data-glow-alert="String(activeFlashKey)"
          :style="flashStyle"
          @animationend="handleFlashAnimationEnd"
        >
          <canvas
            ref="flashCanvasRef"
            data-testid="hud-glow-flash-canvas"
            class="block h-full w-full"
          />
        </div>
      </div>
    </div>
  </div>
</template>
