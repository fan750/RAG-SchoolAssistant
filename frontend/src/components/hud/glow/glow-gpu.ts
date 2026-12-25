// Strict-TS WebGPU rim painter & shared device/canvas pool, ported from agent-hud-open
// (src/packages/hud/src/glow-gpu.ts & glow-gpu-device.ts).

import { isRecord } from "../../../api/guards";

export type PaintValues = Readonly<Record<string, number | string>>;

export interface GpuPaint {
  update(values: PaintValues, now?: boolean): void;
  dispose(): void;
}

export interface GpuPaintOptions {
  readonly host: HTMLElement;
  readonly numbers: readonly string[];
  readonly colors: readonly string[];
  readonly paint: string;
  readonly values: PaintValues;
  readonly onReady: () => void;
  readonly onUnavailable: () => void;
}

// Narrow structural WebGPU interfaces (DOM lib does not bundle @webgpu/types).
interface GpuBufferLike {
  readonly destroy: () => void;
}

interface GpuBindGroupLike {}

interface GpuPipelineLike {
  readonly getBindGroupLayout: (index: number) => unknown;
}

interface GpuRenderPassLike {
  readonly setPipeline: (pipeline: GpuPipelineLike) => void;
  readonly setBindGroup: (index: number, group: GpuBindGroupLike) => void;
  readonly draw: (vertexCount: number) => void;
  readonly end: () => void;
}

interface GpuCommandEncoderLike {
  readonly beginRenderPass: (descriptor: unknown) => GpuRenderPassLike;
  readonly finish: () => unknown;
}

interface GpuQueueLike {
  readonly writeBuffer: (
    buffer: GpuBufferLike,
    bufferOffset: number,
    data: Float32Array,
  ) => void;
  readonly submit: (commandBuffers: readonly unknown[]) => void;
  readonly onSubmittedWorkDone: () => Promise<void>;
}

interface GpuDeviceLike {
  readonly lost: Promise<unknown>;
  readonly queue: GpuQueueLike;
  readonly createShaderModule: (descriptor: { readonly code: string }) => unknown;
  readonly createRenderPipelineAsync: (
    descriptor: unknown,
  ) => Promise<GpuPipelineLike>;
  readonly createBuffer: (descriptor: {
    readonly size: number;
    readonly usage: number;
  }) => GpuBufferLike;
  readonly createBindGroup: (descriptor: {
    readonly layout: unknown;
    readonly entries: readonly {
      readonly binding: number;
      readonly resource: { readonly buffer: GpuBufferLike };
    }[];
  }) => GpuBindGroupLike;
  readonly createCommandEncoder: () => GpuCommandEncoderLike;
}

interface GpuAdapterLike {
  readonly requestDevice: () => Promise<GpuDeviceLike | null>;
}

interface GpuApiLike {
  readonly requestAdapter: () => Promise<GpuAdapterLike | null>;
  readonly getPreferredCanvasFormat: () => string;
}

interface GpuTextureLike {
  readonly createView: () => unknown;
}

interface GpuCanvasContextLike {
  readonly configure: (config: {
    readonly device: GpuDeviceLike;
    readonly format: string;
    readonly alphaMode: "premultiplied" | "opaque";
  }) => void;
  readonly unconfigure: () => void;
  readonly getCurrentTexture: () => GpuTextureLike;
}

interface SharedDevice {
  readonly gpu: GpuDeviceLike;
  readonly lost: Set<() => void>;
  readonly pipelines: Map<string, Promise<GpuPipelineLike>>;
}

const UNIFORM_USAGE = 0x40;
const COPY_DST_USAGE = 0x08;

let sharedDevicePromise: Promise<SharedDevice | null> | undefined;
const spareCanvases: HTMLCanvasElement[] = [];

function getNavigatorGpu(): GpuApiLike | null {
  if (typeof navigator === "undefined") {
    return null;
  }
  const nav: unknown = navigator;
  if (!isRecord(nav)) {
    return null;
  }
  const gpu = nav["gpu"];
  if (!isRecord(gpu)) {
    return null;
  }
  const requestAdapter = gpu["requestAdapter"];
  const getPreferredCanvasFormat = gpu["getPreferredCanvasFormat"];
  if (
    typeof requestAdapter !== "function" ||
    typeof getPreferredCanvasFormat !== "function"
  ) {
    return null;
  }
  return {
    requestAdapter: () =>
      Reflect.apply(requestAdapter, gpu, []) as Promise<GpuAdapterLike | null>,
    getPreferredCanvasFormat: () =>
      String(Reflect.apply(getPreferredCanvasFormat, gpu, [])),
  };
}

function getWebGpuCanvasContext(
  canvas: HTMLCanvasElement,
): GpuCanvasContextLike | null {
  try {
    const raw: unknown = canvas.getContext("webgpu");
    if (!isRecord(raw)) {
      return null;
    }
    if (
      typeof raw["configure"] !== "function" ||
      typeof raw["unconfigure"] !== "function" ||
      typeof raw["getCurrentTexture"] !== "function"
    ) {
      return null;
    }
    return {
      configure: (cfg) => {
        Reflect.apply(raw["configure"] as (...a: unknown[]) => unknown, raw, [cfg]);
      },
      unconfigure: () => {
        Reflect.apply(raw["unconfigure"] as (...a: unknown[]) => unknown, raw, []);
      },
      getCurrentTexture: () =>
        Reflect.apply(
          raw["getCurrentTexture"] as (...a: unknown[]) => unknown,
          raw,
          [],
        ) as GpuTextureLike,
    };
  } catch {
    return null;
  }
}

function sharedDevice(): Promise<SharedDevice | null> {
  if (sharedDevicePromise !== undefined) {
    return sharedDevicePromise;
  }
  sharedDevicePromise = (async (): Promise<SharedDevice | null> => {
    const api = getNavigatorGpu();
    if (api === null) {
      return null;
    }
    const adapter = await api.requestAdapter();
    if (adapter === null) {
      return null;
    }
    const gpu = await adapter.requestDevice();
    if (gpu === null) {
      return null;
    }
    const shared: SharedDevice = {
      gpu,
      lost: new Set(),
      pipelines: new Map(),
    };
    void gpu.lost.then(() => {
      sharedDevicePromise = undefined;
      for (const listener of [...shared.lost]) {
        listener();
      }
      shared.lost.clear();
    });
    return shared;
  })().catch(() => null);
  return sharedDevicePromise;
}

function compiledPipeline(
  shared: SharedDevice,
  code: string,
  format: string,
): Promise<GpuPipelineLike> {
  const key = `${format}\n${code}`;
  let existing = shared.pipelines.get(key);
  if (existing === undefined) {
    const module = shared.gpu.createShaderModule({ code });
    existing = shared.gpu.createRenderPipelineAsync({
      layout: "auto",
      vertex: { module, entryPoint: "vertexMain" },
      fragment: { module, entryPoint: "fragmentMain", targets: [{ format }] },
    });
    shared.pipelines.set(key, existing);
    existing.catch(() => {
      shared.pipelines.delete(key);
    });
  }
  return existing;
}

/** Reuse WebGPU canvases across mounts to avoid WebKit's per-canvas 2.6 MB surface retention. */
function takeCanvas(): HTMLCanvasElement {
  return spareCanvases.pop() ?? document.createElement("canvas");
}

function giveBack(canvas: HTMLCanvasElement): void {
  canvas.remove();
  spareCanvases.push(canvas);
}

/** Fast sRGB channel parser (0..255) supporting #rgb, #rrggbb, rgb(), rgba(), with 2D canvas fallback. */
export function cssChannels(css: string): readonly [number, number, number, number] {
  const trimmed = css.trim();
  if (/^#[0-9a-fA-F]{6}$/u.test(trimmed)) {
    return [
      Number.parseInt(trimmed.slice(1, 3), 16),
      Number.parseInt(trimmed.slice(3, 5), 16),
      Number.parseInt(trimmed.slice(5, 7), 16),
      255,
    ];
  }
  if (/^#[0-9a-fA-F]{3}$/u.test(trimmed)) {
    const c0 = trimmed.charAt(1);
    const c1 = trimmed.charAt(2);
    const c2 = trimmed.charAt(3);
    return [
      Number.parseInt(`${c0}${c0}`, 16),
      Number.parseInt(`${c1}${c1}`, 16),
      Number.parseInt(`${c2}${c2}`, 16),
      255,
    ];
  }
  const rgbMatch =
    /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)$/u.exec(
      trimmed,
    );
  if (rgbMatch !== null) {
    const r = Math.max(0, Math.min(255, Math.round(Number(rgbMatch[1] ?? 0))));
    const g = Math.max(0, Math.min(255, Math.round(Number(rgbMatch[2] ?? 0))));
    const b = Math.max(0, Math.min(255, Math.round(Number(rgbMatch[3] ?? 0))));
    const aRaw = rgbMatch[4] !== undefined ? Number(rgbMatch[4]) : 1;
    const a = Math.max(0, Math.min(255, Math.round(aRaw * 255)));
    return [r, g, b, a];
  }
  if (typeof document !== "undefined") {
    try {
      const probe = document.createElement("canvas");
      probe.width = 1;
      probe.height = 1;
      const ctx = probe.getContext("2d", { willReadFrequently: true });
      if (ctx !== null) {
        ctx.fillStyle = trimmed;
        ctx.fillRect(0, 0, 1, 1);
        const data = ctx.getImageData(0, 0, 1, 1).data;
        return [data[0] ?? 154, data[1] ?? 154, data[2] ?? 160, data[3] ?? 255];
      }
    } catch {
      // Fallback to AgentHUD idle grey.
    }
  }
  return [154, 154, 160, 255];
}

function linearColor(css: string): readonly [number, number, number, number] {
  const [r, g, b, a] = cssChannels(css);
  const decode = (channel: number): number => {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return [decode(r), decode(g), decode(b), a / 255];
}

function buildUniformLayout(
  numbers: readonly string[],
  colors: readonly string[],
) {
  const resolutionOffset = colors.length * 4;
  const offsets = new Map<string, number>();
  colors.forEach((name, idx) => offsets.set(name, idx * 4));
  numbers.forEach((name, idx) => offsets.set(name, resolutionOffset + 2 + idx));
  const floats = Math.ceil((resolutionOffset + 2 + numbers.length) / 4) * 4;
  const fields = [
    ...colors.map((name) => `${name}: vec4f,`),
    "resolution: vec2f,",
    ...numbers.map((name) => `${name}: f32,`),
  ].join("\n  ");
  const names = [...colors, ...numbers]
    .map((name) => `let ${name} = paintUniforms.${name};`)
    .join("\n  ");
  return { offsets, resolutionOffset, floats, fields, names };
}

function buildWgslShader(fields: string, names: string, paint: string): string {
  return /* wgsl */ `
struct PaintUniforms {
  ${fields}
}
@group(0) @binding(0) var<uniform> paintUniforms: PaintUniforms;

@vertex fn vertexMain(@builtin(vertex_index) index: u32) -> @builtin(position) vec4f {
  var corners = array<vec2f, 3>(vec2f(-1.0, -3.0), vec2f(-1.0, 1.0), vec2f(3.0, 1.0));
  return vec4f(corners[index], 0.0, 1.0);
}

fn paintAt(uv: vec2f) -> vec4f {
  ${names}
  ${paint}
}

fn encodeSrgb(color: vec3f) -> vec3f {
  return select(pow(color, vec3f(0.41666)) * 1.055 - 0.055, color * 12.92, color <= vec3f(0.0031308));
}

@fragment fn fragmentMain(@builtin(position) at: vec4f) -> @location(0) vec4f {
  let color = paintAt(at.xy / paintUniforms.resolution);
  return vec4f(encodeSrgb(color.rgb) * color.a, color.a);
}
`;
}

export function startGpuPaint(options: GpuPaintOptions): GpuPaint {
  const { host, numbers, colors, paint } = options;
  const canvas = takeCanvas();
  canvas.dataset["renderer"] = "webgpu";
  canvas.style.cssText = "display:block;width:100%;height:100%";
  host.append(canvas);

  const plan = buildUniformLayout(numbers, colors);
  const data = new Float32Array(plan.floats);
  const sent: Record<string, number | string> = {};
  let disposed = false;
  let rafId = 0;
  let drawn = false;
  let drawFn: (() => void) | undefined;
  let observer: ResizeObserver | undefined;
  let buffer: GpuBufferLike | undefined;
  let configured: GpuCanvasContextLike | undefined;
  let leaveLost: (() => void) | undefined;

  const write = (values: PaintValues): boolean => {
    let changed = false;
    for (const [key, value] of Object.entries(values)) {
      const offset = plan.offsets.get(key);
      if (offset === undefined || sent[key] === value) {
        continue;
      }
      sent[key] = value;
      if (typeof value === "string") {
        data.set(linearColor(value), offset);
      } else {
        data[offset] = value;
      }
      changed = true;
    }
    return changed;
  };

  const scheduleDraw = (): void => {
    if (disposed || drawFn === undefined || rafId !== 0) {
      return;
    }
    rafId = requestAnimationFrame(() => {
      rafId = 0;
      drawFn?.();
    });
  };

  const drawNow = (): void => {
    if (disposed || drawFn === undefined) {
      return;
    }
    if (rafId !== 0) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    drawFn();
  };

  const signalUnavailable = (): void => {
    if (!disposed) {
      options.onUnavailable();
    }
  };

  write(options.values);

  void (async () => {
    const api = getNavigatorGpu();
    const shared = await sharedDevice();
    if (disposed) return;
    const context = getWebGpuCanvasContext(canvas);
    if (api === null || shared === null || context === null) {
      signalUnavailable();
      return;
    }
    const format = api.getPreferredCanvasFormat();
    context.configure({
      device: shared.gpu,
      format,
      alphaMode: "premultiplied",
    });
    configured = context;

    let drawing: GpuPipelineLike;
    try {
      drawing = await compiledPipeline(
        shared,
        buildWgslShader(plan.fields, plan.names, paint),
        format,
      );
    } catch {
      signalUnavailable();
      return;
    }
    if (disposed) return;

    buffer = shared.gpu.createBuffer({
      size: data.byteLength,
      usage: UNIFORM_USAGE | COPY_DST_USAGE,
    });
    const group = shared.gpu.createBindGroup({
      layout: drawing.getBindGroupLayout(0),
      entries: [{ binding: 0, resource: { buffer } }],
    });
    const onLost = (): void => {
      drawFn = undefined;
      signalUnavailable();
    };
    shared.lost.add(onLost);
    leaveLost = () => {
      shared.lost.delete(onLost);
    };

    drawFn = (): void => {
      if (buffer === undefined || canvas.width <= 0 || canvas.height <= 0) {
        return;
      }
      data[plan.resolutionOffset] = canvas.width;
      data[plan.resolutionOffset + 1] = canvas.height;
      shared.gpu.queue.writeBuffer(buffer, 0, data);
      const encoder = shared.gpu.createCommandEncoder();
      const pass = encoder.beginRenderPass({
        colorAttachments: [
          {
            view: context.getCurrentTexture().createView(),
            clearValue: { r: 0, g: 0, b: 0, a: 0 },
            loadOp: "clear",
            storeOp: "store",
          },
        ],
      });
      pass.setPipeline(drawing);
      pass.setBindGroup(0, group);
      pass.draw(3);
      pass.end();
      shared.gpu.queue.submit([encoder.finish()]);
      if (!drawn) {
        drawn = true;
        void shared.gpu.queue.onSubmittedWorkDone().then(() => {
          if (!disposed) {
            options.onReady();
          }
        });
      }
    };

    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver((entries) => {
        const entry = entries[0];
        if (entry === undefined) return;
        const scale = window.devicePixelRatio || 1;
        const deviceBox = entry.devicePixelContentBoxSize?.[0];
        const nextWidth =
          deviceBox !== undefined
            ? deviceBox.inlineSize
            : Math.round(entry.contentRect.width * scale);
        const nextHeight =
          deviceBox !== undefined
            ? deviceBox.blockSize
            : Math.round(entry.contentRect.height * scale);
        if (nextWidth === canvas.width && nextHeight === canvas.height && drawn) {
          return;
        }
        canvas.width = Math.max(1, nextWidth);
        canvas.height = Math.max(1, nextHeight);
        drawNow();
      });
      try {
        observer.observe(canvas, { box: "device-pixel-content-box" });
      } catch {
        observer.observe(canvas);
      }
    } else {
      const scale = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.round(host.clientWidth * scale));
      canvas.height = Math.max(1, Math.round(host.clientHeight * scale));
      drawNow();
    }
  })();

  return {
    update(values: PaintValues, now = false): void {
      if (!write(values)) return;
      if (now) drawNow();
      else scheduleDraw();
    },
    dispose(): void {
      if (disposed) return;
      disposed = true;
      drawFn = undefined;
      if (rafId !== 0) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      observer?.disconnect();
      leaveLost?.();
      buffer?.destroy();
      configured?.unconfigure();
      giveBack(canvas);
    },
  };
}
