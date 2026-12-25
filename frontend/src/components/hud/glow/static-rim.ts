// AgentHUD CPU Canvas2D SDF rim renderer, ported 1:1 from agent-hud-open
// (src/packages/hud/src/StaticRim.tsx & release-canvas.ts).
// Shares the exact contour SDF, concave shoulder cutout, outward power falloff,
// multi-stop horizontal gradient, Bayer 4x4 dithering, and 5x7 bitmap glyphs.

import { cssChannels } from "./glow-gpu";
import type { GlowStyle } from "./glow-motion";

const BAYER: readonly number[] = [
  0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5,
];

// Local 5x7 raster forms of .:-=+*#%@01 (zero remote font/atlas fetches).
const GLYPH_LO: readonly number[] = [
  134217728, 138416256, 1015808, 32537600, 139432064, 720353952, 2515893578,
  438440307, 2212165166, 2738546222, 2286031044,
];
const GLYPH_HI: readonly number[] = [1, 0, 0, 0, 0, 0, 2, 3, 3, 3, 3];

export interface StaticRimParams {
  readonly width: number;
  readonly height: number;
  readonly padding: number;
  readonly radius: number;
  readonly flare: number;
  readonly attached: boolean;
  readonly style: GlowStyle;
  readonly colors: readonly [string, string, string, string];
  readonly stopCount: number;
  readonly range: number;
  readonly outwardOnly: boolean;
  readonly blur: number;
  readonly pitch: number;
  readonly core: number;
  readonly fade: number;
  readonly density: number;
  readonly brightness: number;
}

const clamp = (value: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, value));

/** Exact signed distance to the attached notch/tab or rounded floating pill silhouette. */
export function rimContourDistance(
  x: number,
  y: number,
  width: number,
  height: number,
  radius: number,
  attached: boolean,
): number {
  const r = Math.min(radius, width / 2, height / 2);
  if (attached) {
    return y < height - r
      ? Math.max(-x, x - width)
      : Math.hypot(x - clamp(x, r, width - r), Math.max(y - height + r, 0)) - r;
  }
  const qx = Math.abs(x - width / 2) - width / 2 + r;
  const qy = Math.abs(y - height / 2) - height / 2 + r;
  return (
    Math.hypot(Math.max(0, qx), Math.max(0, qy)) +
    Math.min(Math.max(qx, qy), 0) -
    r
  );
}

/** Exact outward power falloff matching GlowRenderer.swift / StaticRim.tsx / glow-rim-shader.ts. */
export function evaluateRimFalloff(
  distance: number,
  style: GlowStyle,
  range: number,
  blur: number,
  outwardOnly: boolean,
  pitch: number,
  core: number,
  fade: number,
): number {
  if (distance < 0) {
    return 0;
  }
  if (style !== "blur") {
    const fall = Math.max(0, distance / Math.max(0.5, pitch) - core) / Math.max(0.01, fade);
    if (fall > 1) {
      return 0;
    }
    return Math.exp(-2.995732 * fall * fall);
  }
  if (blur <= 0) {
    return distance <= range ? 1 : 0;
  }
  if (!outwardOnly) {
    const featherWidth = Math.min(range, blur * 2);
    const t = clamp(
      (distance - range + featherWidth) / Math.max(0.5, featherWidth + blur * 3),
      0,
      1,
    );
    return (1 - t) ** 2;
  }
  return Math.pow(
    Math.max(0, 1 - distance / Math.max(0.5, range + blur * 3)),
    Math.max(1, (8 * blur) / Math.max(0.5, range)),
  );
}

/** Releases a 2D canvas backing store on unmount to avoid WebKit buffer retention. */
export function releaseCanvas(canvas: HTMLCanvasElement | null | undefined): void {
  if (canvas !== null && canvas !== undefined) {
    canvas.width = 0;
    canvas.height = 0;
  }
}

/** Paint the AgentHUD SDF rim onto a 2D canvas. Safe no-op in headless/JSDOM without 2D context. */
export function paintStaticRim(
  canvas: HTMLCanvasElement,
  params: StaticRimParams,
): boolean {
  let context: CanvasRenderingContext2D | null = null;
  try {
    context = canvas.getContext("2d");
  } catch {
    return false;
  }
  if (context === null) {
    return false;
  }

  const {
    width,
    height,
    padding,
    radius,
    flare,
    attached,
    style,
    colors,
    stopCount,
    range,
    outwardOnly,
    blur,
    pitch,
    core,
    fade,
    density,
    brightness,
  } = params;

  const w = Math.ceil(width + padding * 2);
  const h = Math.ceil(height + padding * 2);
  if (w <= 0 || h <= 0) {
    return false;
  }
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;

  const image = context.createImageData(w, h);
  const rgb: readonly (readonly [number, number, number])[] = colors.map((c) => {
    const [r, g, b] = cssChannels(c);
    return [r, g, b] as const;
  });

  const safePitch = Math.max(0.5, pitch);
  const step = style === "braille" ? safePitch / 2 : safePitch;

  // Palette varies only along x; resolve once per column.
  const gradient = new Uint8ClampedArray(w * 3);
  for (let x = 0; x < w; x++) {
    const col = Math.floor((x - padding) / step);
    const sx = style === "blur" ? x : (col + 0.5) * step + padding;
    const location = clamp((sx / w) * stopCount - 0.5, 0, Math.max(0, stopCount - 1));
    const idx = Math.min(2, Math.floor(location));
    const frac = location - idx;
    const cA = rgb[idx] ?? [154, 154, 160];
    const cB = rgb[idx + 1] ?? cA;
    gradient[x * 3] = Math.round(cA[0] * (1 - frac) + cB[0] * frac);
    gradient[x * 3 + 1] = Math.round(cA[1] * (1 - frac) + cB[1] * frac);
    gradient[x * 3 + 2] = Math.round(cA[2] * (1 - frac) + cB[2] * frac);
  }

  const lip = Math.min(flare, height / 2);

  for (let y = 0; y < h; y++) {
    const py = y - padding;
    const inLipBand = attached && lip > 0 && py >= 0 && py < lip;
    const lipOutside = inLipBand ? lip * (1 - Math.sqrt(py / lip)) ** 2 : 0;

    for (let x = 0; x < w; x++) {
      const px = x - padding;
      const pixelDistance = rimContourDistance(px, py, width, height, radius, attached);
      if (pixelDistance < 0) continue;
      if (inLipBand && px >= -lipOutside && px <= width + lipOutside) continue;

      const col = Math.floor((x - padding) / step);
      const row = Math.floor((y - padding - height) / step);
      const sx = style === "blur" ? x : (col + 0.5) * step + padding;
      const sy = style === "blur" ? y : (row + 0.5) * step + padding + height;
      const distance =
        style === "blur"
          ? pixelDistance
          : rimContourDistance(sx - padding, sy - padding, width, height, radius, attached);
      if (distance < 0) continue;

      let value = evaluateRimFalloff(
        distance,
        style,
        range,
        blur,
        outwardOnly,
        safePitch,
        core,
        fade,
      );
      if (value < 0.06) continue;

      if (style !== "blur") {
        const lx = (x - sx) / step;
        const ly = (y - sy) / step;
        const bayerVal = BAYER[(row & 3) * 4 + (col & 3)] ?? 0;
        const threshold = (bayerVal + 0.5) / 16;

        if (style === "dots") {
          value = clamp(
            (density * (0.07 + 0.45 * Math.sqrt(value)) - Math.hypot(lx, ly)) / 0.045,
            0,
            1,
          );
        } else if (style === "braille") {
          value =
            0.1 + 0.9 * value > threshold && Math.hypot(lx, ly) < density * 0.34
              ? 0.45 + 0.55 * Math.sqrt(value)
              : 0;
        } else if (style === "blocks") {
          const level = Math.min(3, Math.floor(value * 4 + threshold - 0.5));
          const micro =
            ((Math.floor((lx + 0.5) * 4) + Math.floor((ly + 0.5) * 4) * 3) % 4) / 4;
          value =
            micro < (level + 1) / 4 && Math.max(Math.abs(lx), Math.abs(ly)) <= density / 2
              ? 0.45 + 0.55 * Math.sqrt(value)
              : 0;
        } else {
          const letter =
            style === "binary"
              ? 0.1 + 0.9 * value > threshold
                ? 10
                : 9
              : clamp(Math.floor(value * 9 + threshold - 0.5), 0, 8);
          const safeDensity = Math.max(0.1, density);
          const gx = Math.floor((lx / safeDensity + 0.5) * 5);
          const gy = Math.floor((ly / safeDensity + 0.5) * 7);
          const bit = gy * 5 + gx;
          const word =
            bit < 32 ? (GLYPH_LO[letter] ?? 0) : (GLYPH_HI[letter] ?? 0);
          const ink =
            gx >= 0 &&
            gx < 5 &&
            gy >= 0 &&
            gy < 7 &&
            ((word >>> (bit % 32)) & 1) === 1;
          value = ink
            ? (0.45 + 0.55 * Math.sqrt(value)) * (letter === 9 ? 0.35 : 1)
            : 0;
        }
      }

      if (value <= 0) continue;
      const offset = (y * w + x) * 4;
      image.data[offset] = gradient[x * 3] ?? 154;
      image.data[offset + 1] = gradient[x * 3 + 1] ?? 154;
      image.data[offset + 2] = gradient[x * 3 + 2] ?? 160;
      image.data[offset + 3] = Math.round(clamp(value * brightness, 0, 1) * 255);
    }
  }

  context.putImageData(image, 0, 0);
  return true;
}
