// AgentHUD glow motion & breathing cadence, ported from agent-hud-open
// (src/packages/hud/src/glow-motion.ts & glow-frame-rate.ts).

export type GlowStyle =
  | "blur"
  | "dots"
  | "ascii"
  | "blocks"
  | "braille"
  | "binary";

export type GlowEffect =
  | "breathe"
  | "flow"
  | "scan"
  | "ripple"
  | "shimmer"
  | "boot";

export const GLOW_STYLES: readonly GlowStyle[] = [
  "blur",
  "dots",
  "ascii",
  "blocks",
  "braille",
  "binary",
];

export const GLOW_EFFECTS: readonly GlowEffect[] = [
  "breathe",
  "flow",
  "scan",
  "ripple",
  "shimmer",
  "boot",
];

/** Exact defaults from agent-hud-open/src/packages/protocol/hud-defaults.json */
export const AGENT_HUD_GLOW_DEFAULTS = {
  style: "blur" as GlowStyle,
  effect: "breathe" as GlowEffect,
  breathSeconds: 3,
  idleBreathSeconds: 7,
  breathAmplitude: 0.6,
  glowRange: 14,
  glowBlur: 8,
  glowBrightness: 0.9,
  glowOutwardOnly: true,
  glowGridPitch: 10,
  glowGridCore: 0,
  glowGridFade: 5,
  glowGridDensity: 1,
  dockedFlare: 8,
  idleGrey: "#9a9aa0",
  idleBrightness: 0.35,
} as const;

export function isGlowStyle(value: unknown): value is GlowStyle {
  return typeof value === "string" && GLOW_STYLES.some((s) => s === value);
}

export function isGlowEffect(value: unknown): value is GlowEffect {
  return typeof value === "string" && GLOW_EFFECTS.some((e) => e === value);
}

export interface GlowMotion {
  /** Whole layer breathes in opacity via Web Animations / Core Animation; rim renders once at peak. */
  readonly pulse: boolean;
  /** Shader frames per second for animated patterns; 0 when only redrawing on geometry/color changes. */
  readonly framesPerSecond: number;
}

/** GlowAnimator.swift nominal cadence: 24 fps * (3 / period) with an 8 fps floor. */
export function glowFrameRate(periodSeconds: number): number {
  return Math.floor(
    Math.min(24, Math.max(8, 72 / Math.max(0.5, periodSeconds))),
  );
}

/** Decide compositor opacity pulse vs shader cadence, matching agent-hud-open glowMotion(). */
export function glowMotion(
  style: GlowStyle,
  effect: GlowEffect,
  periodSeconds: number,
  moves: boolean,
  gpu: boolean,
): GlowMotion {
  if (!moves) {
    return { pulse: false, framesPerSecond: 0 };
  }
  if (style === "blur" && effect === "breathe") {
    return { pulse: true, framesPerSecond: 0 };
  }
  return {
    pulse: false,
    framesPerSecond: gpu ? glowFrameRate(periodSeconds) : 0,
  };
}

/** Peak to trough: keeps drawn peak brightness and dims to 1 - amplitude. */
export function breathFrames(amplitude: number): Keyframe[] {
  const depth = Math.min(1, Math.max(0, amplitude));
  return [{ opacity: 1 }, { opacity: 1 - depth }];
}

/** Milliseconds from peak to trough (half period, 0.5 s floor). */
export function halfBreath(periodSeconds: number): number {
  return Math.max(0.5, periodSeconds) * 500;
}

/** Autoreversing ease-in-out Core Animation opacity breath. */
export function breathTiming(periodSeconds: number): KeyframeAnimationOptions {
  return {
    duration: halfBreath(periodSeconds),
    direction: "alternate",
    iterations: Infinity,
    easing: "ease-in-out",
  };
}

/** Phase-preserving currentTime when active/idle breathing period changes mid-cycle. */
export function retimedBreath(
  currentTime: number,
  fromHalf: number,
  toHalf: number,
): number {
  if (!(fromHalf > 0) || !Number.isFinite(currentTime)) {
    return 0;
  }
  const cycle = 2 * fromHalf;
  const into = ((currentTime % cycle) + cycle) % cycle;
  return (into / fromHalf) * toHalf;
}

/** Overhang padding outside the silhouette, matching HUDGlow.tsx. */
export function glowPadding(
  style: GlowStyle,
  range: number,
  blur: number,
  core: number,
  fade: number,
  pitch: number,
): number {
  return style === "blur" ? range + blur * 3 : (core + fade) * pitch + pitch;
}
