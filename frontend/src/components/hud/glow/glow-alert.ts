// AgentHUD segmented 1.8 s alert flash on the glow rim, ported from agent-hud-open
// (src/packages/hud/src/glow-alert.ts).

export const AGENT_HUD_ALERT_ACCENTS = {
  turn: "#82aaff",
  warning: "#e9a16d",
  calm: "#6cd8ac",
} as const;

export interface GlowAlertSpan {
  readonly from: number;
  readonly to: number;
  readonly feather: number;
}

export interface GlowAlert {
  readonly id: string;
  readonly color: string;
  readonly warning: boolean;
  /** Fraction along the rim's gradient with feathered ends; null flashes the whole rim. */
  readonly span: GlowAlertSpan | null;
}

export interface FlashKeyframeStop {
  readonly opacity: number;
  readonly offset?: number;
}

/** AgentHUD's exact 1.8 s pulse keyframes: double flash for warnings, single for news, faint under reduced motion. */
export function pulseFrames(
  warning: boolean,
  reduced: boolean,
): readonly FlashKeyframeStop[] {
  if (reduced) {
    return [
      { opacity: 0 },
      { opacity: 0.12, offset: 0.3 },
      { opacity: 0 },
    ];
  }
  return warning
    ? [
        { opacity: 0 },
        { opacity: 0.22, offset: 0.2 },
        { opacity: 0.05, offset: 0.45 },
        { opacity: 0.22, offset: 0.65 },
        { opacity: 0 },
      ]
    : [
        { opacity: 0 },
        { opacity: 0.22, offset: 0.25 },
        { opacity: 0.15, offset: 0.65 },
        { opacity: 0 },
      ];
}

function flashName(warning: boolean, reduced: boolean): string {
  if (reduced) return "hud-glow-flash-reduced";
  return warning ? "hud-glow-flash-warning" : "hud-glow-flash";
}

/** Generates CSS @keyframes for all three alert flash curves (injected once to avoid WebKit Web Animation retention). */
export function flashKeyframes(): string {
  return (
    [
      [false, false],
      [true, false],
      [false, true],
    ] as const
  )
    .map(([warning, reduced]) => {
      const frames = pulseFrames(warning, reduced);
      const stops = frames.map((frame, index) => {
        const at = frame.offset ?? (index === 0 ? 0 : 1);
        return `${Math.round(at * 1000) / 10}% { opacity: ${frame.opacity}; }`;
      });
      return `@keyframes ${flashName(warning, reduced)} { ${stops.join(" ")} }`;
    })
    .join("\n");
}

let keyframesInjected = false;

export function ensureFlashKeyframesInjected(): void {
  if (keyframesInjected || typeof document === "undefined") {
    return;
  }
  keyframesInjected = true;
  const style = document.createElement("style");
  style.dataset["hudGlowFlash"] = "";
  style.textContent = flashKeyframes();
  document.head.append(style);
}

/** 1800 ms linear CSS animation ending at opacity 0. */
export function flashAnimation(warning: boolean, reduced: boolean): string {
  return `${flashName(warning, reduced)} 1800ms linear forwards`;
}

/** Horizontal mask isolating the flash to the sender's segment of the rim gradient (before EdgeGlow rotation). */
export function flashMask(
  span: GlowAlertSpan | null,
  width: number,
  padding: number,
  box = width,
  offset = 0,
): string | undefined {
  if (span === null) {
    return undefined;
  }
  const total = box + padding * 2;
  if (!(total > 0)) {
    return undefined;
  }
  const at = (fraction: number): string =>
    `${+(((offset + padding + fraction * width) / total) * 100).toFixed(4)}%`;
  const { from, to, feather } = span;
  return `linear-gradient(to right, transparent ${at(Math.max(0, from - feather))}, black ${at(from + feather)}, black ${at(to - feather)}, transparent ${at(Math.min(1, to + feather))})`;
}
