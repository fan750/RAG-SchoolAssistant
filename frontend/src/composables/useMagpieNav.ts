import { computed, readonly, ref } from "vue";

export type MagpieNavLayout = "side" | "top";

export const MAGPIE_SIDE_AT = 1024;
export const MAGPIE_SIDE_MIN = 176;
export const MAGPIE_SIDE_DEFAULT = 212;
export const MAGPIE_SIDE_MAX = 280;
export const MAGPIE_SIDE_COLLAPSE_THRESHOLD = 112;
export const MAGPIE_MORPH_MAX_MS = 1500;

/** SwiftUI-calibrated damped spring constants from yetone/magpie navglide.js. */
export const MAGPIE_NAV_SPRING = {
  response: 0.42,
  damping: 0.84,
} as const;

const LAYOUT_STORAGE_KEY = "tongji_hud.navLayout";
const WIDTH_STORAGE_KEY = "tongji_hud.sideWidth";
const FRAME_STEP_MS = 1000 / 60;

export interface SpringSample {
  readonly y: number;
  readonly vy: number;
  readonly h: number;
  readonly vh: number;
}

export interface SpringPlan {
  readonly samples: readonly SpringSample[];
  readonly durationMs: number;
}

export interface SegmentedThumbRect {
  readonly left: number;
  readonly width: number;
  readonly visible: boolean;
}

/** Pre-compute 60fps spring frames (4 substeps/frame) matching magpie navglide.js. */
export function planNavSpring(
  from: SpringSample,
  targetY: number,
  targetH: number,
): SpringPlan {
  const { response, damping } = MAGPIE_NAV_SPRING;
  const stiffness = ((2 * Math.PI) / response) ** 2;
  const friction = (4 * Math.PI * damping) / response;

  let y = from.y;
  let vy = from.vy;
  let h = from.h;
  let vh = from.vh;

  const samples: SpringSample[] = [{ y, vy, h, vh }];
  const substepDt = FRAME_STEP_MS / 4000;

  for (let frame = 0; frame < 180; frame += 1) {
    for (let sub = 0; sub < 4; sub += 1) {
      vy += (stiffness * (targetY - y) - friction * vy) * substepDt;
      y += vy * substepDt;
      vh += (stiffness * (targetH - h) - friction * vh) * substepDt;
      h += vh * substepDt;
    }
    if (
      Math.abs(targetY - y) < 0.25 &&
      Math.abs(vy) < 4 &&
      Math.abs(targetH - h) < 0.25 &&
      Math.abs(vh) < 4
    ) {
      break;
    }
    samples.push({ y, vy, h, vh });
  }

  samples.push({ y: targetY, vy: 0, h: targetH, vh: 0 });
  return {
    samples,
    durationMs: Math.max(FRAME_STEP_MS, (samples.length - 1) * FRAME_STEP_MS),
  };
}

/** Sample current spring position & velocity at timestamp `nowMs` for mid-flight retargeting. */
export function sampleNavSpringAt(
  plan: SpringPlan,
  startedAtMs: number,
  nowMs: number,
): SpringSample {
  const lastIdx = plan.samples.length - 1;
  if (lastIdx <= 0) {
    return plan.samples[0] ?? { y: 0, vy: 0, h: 30, vh: 0 };
  }
  const f = Math.max(0, (nowMs - startedAtMs) / FRAME_STEP_MS);
  const i = Math.min(Math.floor(f), lastIdx);
  const j = Math.min(i + 1, lastIdx);
  const u = Math.min(1, f - i);
  const a = plan.samples[i]!;
  const b = plan.samples[j]!;
  return {
    y: a.y + (b.y - a.y) * u,
    vy: a.vy + (b.vy - a.vy) * u,
    h: a.h + (b.h - a.h) * u,
    vh: a.vh + (b.vh - a.vh) * u,
  };
}

export function clampSidebarWidth(rawWidth: number, viewportWidth?: number): number {
  const maxByViewport =
    viewportWidth !== undefined && viewportWidth > 0
      ? Math.round(viewportWidth * 0.36)
      : MAGPIE_SIDE_MAX;
  const upperBound = Math.max(MAGPIE_SIDE_MIN, Math.min(MAGPIE_SIDE_MAX, maxByViewport));
  return Math.round(Math.max(MAGPIE_SIDE_MIN, Math.min(rawWidth, upperBound)));
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function safeReadStorage(key: string): string | null {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return null;
    }
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeWriteStorage(key: string, value: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return;
    }
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore private/sandboxed storage errors cleanly.
  }
}

function safeRemoveStorage(key: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return;
    }
    window.localStorage.removeItem(key);
  } catch {
    // Ignore storage cleanup errors cleanly.
  }
}

function readStoredLayoutPick(): MagpieNavLayout | null {
  const raw = safeReadStorage(LAYOUT_STORAGE_KEY);
  return raw === "side" || raw === "top" ? raw : null;
}

function readStoredSidebarWidth(): number {
  const raw = safeReadStorage(WIDTH_STORAGE_KEY);
  if (raw === null) return MAGPIE_SIDE_DEFAULT;
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed <= 0) return MAGPIE_SIDE_DEFAULT;
  const vw = typeof window !== "undefined" ? window.innerWidth : undefined;
  return clampSidebarWidth(parsed, vw);
}

function resolveDefaultLayout(): MagpieNavLayout {
  if (typeof window === "undefined") {
    return "top";
  }
  return window.innerWidth >= MAGPIE_SIDE_AT ? "side" : "top";
}

const storedPick = ref<MagpieNavLayout | null>(readStoredLayoutPick());
const viewportWide = ref<boolean>(
  typeof window !== "undefined" ? window.innerWidth >= MAGPIE_SIDE_AT : false,
);
const sidebarWidth = ref<number>(readStoredSidebarWidth());
const isDraggingSidebar = ref<boolean>(false);

const navLayout = computed<MagpieNavLayout>(() => {
  if (storedPick.value !== null) {
    return storedPick.value;
  }
  return viewportWide.value ? "side" : "top";
});

const isSidebarMode = computed<boolean>(() => navLayout.value === "side");

interface DocumentWithViewTransition {
  startViewTransition?: (callback: () => void | Promise<void>) => {
    finished: Promise<void>;
    skipTransition?: () => void;
  };
}

/** Run layout switch inside a CSS View Transition (`.magpie-nav-morph`) matching magpie's navMorph. */
export function runMagpieNavMorph(change: () => void | Promise<void>): void {
  if (typeof document === "undefined" || prefersReducedMotion()) {
    void change();
    return;
  }
  const doc = document as unknown as DocumentWithViewTransition;
  if (typeof doc.startViewTransition !== "function") {
    void change();
    return;
  }

  const root = document.documentElement;
  root.classList.add("magpie-nav-morph");
  try {
    const vt = doc.startViewTransition(change);
    const guardTimer = setTimeout(() => {
      vt.skipTransition?.();
    }, MAGPIE_MORPH_MAX_MS);
    void vt.finished
      .catch(() => {
        // Ignore skipped or aborted view transitions cleanly.
      })
      .finally(() => {
        clearTimeout(guardTimer);
        root.classList.remove("magpie-nav-morph");
      });
  } catch {
    root.classList.remove("magpie-nav-morph");
    void change();
  }
}

/** Torch-light radial heat falloff matching yetone/magpie navlamp.js. */
function torchHeat(normalizedDistance: number): number {
  if (normalizedDistance <= 0.12) return 1;
  if (normalizedDistance <= 0.45) {
    return 1 - ((normalizedDistance - 0.12) / 0.33) * 0.55;
  }
  return Math.max(0, 0.45 * (1 - (normalizedDistance - 0.45) / 0.55));
}

/** Attach Magpie's horizontal pointer torch-light glow onto a sidebar container. */
export function attachSidebarTorch(container: HTMLElement): () => void {
  if (typeof window === "undefined") {
    return () => {};
  }

  const lit = new Map<HTMLElement, number>();
  let activeWord: HTMLElement | null = null;
  let targetX = 0;
  let currentX = 0;
  let rafId = 0;

  const findIcon = (wordEl: HTMLElement): HTMLElement | null => {
    const parent = wordEl.parentElement;
    if (parent === null) return null;
    return parent.querySelector<HTMLElement>("[data-nav-icon]");
  };

  const clearWord = (wordEl: HTMLElement): void => {
    lit.delete(wordEl);
    const iconEl = findIcon(wordEl);
    for (const el of [wordEl, iconEl]) {
      if (el === null) continue;
      el.classList.remove("magpie-lit");
      el.style.removeProperty("--si");
      el.style.removeProperty("--lx");
      el.style.removeProperty("--iw");
    }
  };

  const step = (): void => {
    rafId = 0;
    const still = prefersReducedMotion();
    const row =
      activeWord !== null &&
      activeWord.isConnected &&
      activeWord.parentElement?.getAttribute("data-nav-active") !== "true"
        ? activeWord
        : null;

    if (row !== null && !lit.has(row)) {
      lit.set(row, 0);
    }

    currentX = still ? targetX : currentX + (targetX - currentX) * 0.22;
    let keepRunning = Math.abs(targetX - currentX) > 0.3;

    for (const [wordEl, prevIntensity] of lit) {
      if (
        !wordEl.isConnected ||
        wordEl.parentElement?.getAttribute("data-nav-active") === "true"
      ) {
        clearWord(wordEl);
        continue;
      }
      const goal = wordEl === row ? 1 : 0;
      const nextIntensity = still
        ? goal
        : prevIntensity + (goal - prevIntensity) * (goal > prevIntensity ? 0.22 : 0.1);

      if (goal === 0 && nextIntensity < 0.01) {
        clearWord(wordEl);
        continue;
      }
      if (Math.abs(goal - nextIntensity) > 0.002) {
        keepRunning = true;
      }

      lit.set(wordEl, nextIntensity);
      wordEl.classList.add("magpie-lit");
      wordEl.style.setProperty("--si", nextIntensity.toFixed(3));
      const wordRect = wordEl.getBoundingClientRect();
      wordEl.style.setProperty("--lx", `${(currentX - wordRect.left).toFixed(1)}px`);

      const iconEl = findIcon(wordEl);
      if (iconEl !== null) {
        const iconRect = iconEl.getBoundingClientRect();
        const dist = Math.abs(currentX - (iconRect.left + iconRect.width / 2)) / 36;
        iconEl.classList.add("magpie-lit");
        iconEl.style.setProperty("--si", nextIntensity.toFixed(3));
        iconEl.style.setProperty("--iw", torchHeat(dist).toFixed(3));
      }
    }

    if (keepRunning) {
      rafId = requestAnimationFrame(step);
    }
  };

  const kick = (): void => {
    if (rafId === 0) {
      rafId = requestAnimationFrame(step);
    }
  };

  const onPointerMove = (event: PointerEvent): void => {
    if (event.pointerType === "touch" || !(event.target instanceof Element)) {
      return;
    }
    const rowEl = event.target.closest("[data-nav-torch-row]");
    const wordEl = rowEl?.querySelector<HTMLElement>("[data-nav-label]") ?? null;
    if (wordEl !== null && activeWord === null) {
      currentX = event.clientX;
    }
    targetX = event.clientX;
    if (wordEl !== activeWord) {
      activeWord = wordEl;
    }
    if (activeWord !== null || lit.size > 0) {
      kick();
    }
  };

  const onPointerLeave = (): void => {
    activeWord = null;
    if (lit.size > 0) {
      kick();
    }
  };

  const onClick = (): void => {
    for (const wordEl of [...lit.keys()]) {
      if (
        !wordEl.isConnected ||
        wordEl.parentElement?.getAttribute("data-nav-active") === "true"
      ) {
        clearWord(wordEl);
      }
    }
  };

  container.addEventListener("pointermove", onPointerMove, { passive: true });
  container.addEventListener("pointerleave", onPointerLeave, { passive: true });
  container.addEventListener("click", onClick, { passive: true });

  return () => {
    if (rafId !== 0) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    container.removeEventListener("pointermove", onPointerMove);
    container.removeEventListener("pointerleave", onPointerLeave);
    container.removeEventListener("click", onClick);
    for (const wordEl of [...lit.keys()]) {
      clearWord(wordEl);
    }
  };
}

export function useMagpieNav() {
  function syncViewportWidth(): void {
    if (typeof window === "undefined") return;
    viewportWide.value = window.innerWidth >= MAGPIE_SIDE_AT;
    sidebarWidth.value = clampSidebarWidth(sidebarWidth.value, window.innerWidth);
  }

  function setNavLayout(next: MagpieNavLayout, animate = true): void {
    const apply = (): void => {
      storedPick.value = next;
      safeWriteStorage(LAYOUT_STORAGE_KEY, next);
    };
    if (animate) {
      runMagpieNavMorph(apply);
    } else {
      apply();
    }
  }

  function toggleNavLayout(animate = true): void {
    setNavLayout(isSidebarMode.value ? "top" : "side", animate);
  }

  function setSidebarWidth(width: number): void {
    const vw = typeof window !== "undefined" ? window.innerWidth : undefined;
    const clamped = clampSidebarWidth(width, vw);
    sidebarWidth.value = clamped;
    safeWriteStorage(WIDTH_STORAGE_KEY, String(clamped));
  }

  function beginSidebarResize(event: PointerEvent, sidebarEl: HTMLElement | null): void {
    if (event.button !== 0 || !isSidebarMode.value || sidebarEl === null) {
      return;
    }
    event.preventDefault();
    const target = event.currentTarget instanceof HTMLElement ? event.currentTarget : null;
    if (target !== null && typeof target.setPointerCapture === "function") {
      try {
        target.setPointerCapture(event.pointerId);
      } catch {
        // Ignore synthetic pointer events without active pointerId.
      }
    }

    const startOffset = sidebarEl.getBoundingClientRect().width - event.clientX;
    const widthBeforeDrag = sidebarWidth.value;
    let committedWidth = 0;
    isDraggingSidebar.value = true;

    const onMove = (moveEvent: PointerEvent): void => {
      const want = startOffset + moveEvent.clientX;
      if (want < MAGPIE_SIDE_COLLAPSE_THRESHOLD) {
        committedWidth = 0;
        cleanup();
        sidebarWidth.value = widthBeforeDrag;
        toggleNavLayout(true);
        return;
      }
      committedWidth = clampSidebarWidth(
        want,
        typeof window !== "undefined" ? window.innerWidth : undefined,
      );
      sidebarWidth.value = committedWidth;
    };

    const cleanup = (): void => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      if (
        target !== null &&
        typeof target.hasPointerCapture === "function" &&
        target.hasPointerCapture(event.pointerId)
      ) {
        target.releasePointerCapture(event.pointerId);
      }
      isDraggingSidebar.value = false;
    };

    const onEnd = (): void => {
      cleanup();
      if (committedWidth > 0) {
        setSidebarWidth(committedWidth);
      }
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
  }

  function installGlobalShortcut(): () => void {
    if (typeof window === "undefined") {
      return () => {};
    }
    const onKeyDown = (event: KeyboardEvent): void => {
      const isMacShortcut = event.ctrlKey && event.metaKey && !event.altKey && !event.shiftKey;
      const isOtherShortcut =
        event.ctrlKey && event.shiftKey && !event.metaKey && !event.altKey;
      if ((isMacShortcut || isOtherShortcut) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        toggleNavLayout(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", syncViewportWidth);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("resize", syncViewportWidth);
    };
  }

  function resetForTests(): void {
    safeRemoveStorage(LAYOUT_STORAGE_KEY);
    safeRemoveStorage(WIDTH_STORAGE_KEY);
    storedPick.value = null;
    viewportWide.value = resolveDefaultLayout() === "side";
    sidebarWidth.value = MAGPIE_SIDE_DEFAULT;
    isDraggingSidebar.value = false;
  }

  return {
    navLayout,
    isSidebarMode,
    sidebarWidth: readonly(sidebarWidth),
    isDraggingSidebar: readonly(isDraggingSidebar),
    setNavLayout,
    toggleNavLayout,
    setSidebarWidth,
    beginSidebarResize,
    syncViewportWidth,
    installGlobalShortcut,
    resetForTests,
  };
}
