import { computed, readonly, ref } from "vue";
import { safeReadStorage, safeRemoveStorage, safeWriteStorage } from "../utils/storage";

export type MagpieNavLayout = "side" | "top";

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

export function moveTopNavThumb(thumb: HTMLElement, item: HTMLElement, animate: boolean): void {
  const to = { transform: `translateX(${item.offsetLeft}px)`, width: `${item.offsetWidth}px` };
  if (thumb.style.transform === to.transform && thumb.style.width === to.width) return;

  // Read the rendered position before cancelling a glide that may be mid-flight.
  const style = getComputedStyle(thumb);
  const from = thumb.style.width ? { transform: style.transform, width: style.width } : null;
  thumb.getAnimations?.().forEach(animation => animation.cancel());
  Object.assign(thumb.style, to);
  if (animate && from && !prefersReducedMotion() && typeof thumb.animate === "function") {
    thumb.animate([from, to], { duration: 280, easing: "cubic-bezier(.2,.8,.2,1)", id: "thumb" });
  }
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

function readStoredSidebarWidth(): number {
  const raw = safeReadStorage(WIDTH_STORAGE_KEY);
  if (raw === null) return MAGPIE_SIDE_DEFAULT;
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed <= 0) return MAGPIE_SIDE_DEFAULT;
  const vw = typeof window !== "undefined" ? window.innerWidth : undefined;
  return clampSidebarWidth(parsed, vw);
}

const navLayout = ref<MagpieNavLayout>(safeReadStorage(LAYOUT_STORAGE_KEY) === "side" ? "side" : "top");
const sidebarWidth = ref<number>(readStoredSidebarWidth());
const isDraggingSidebar = ref<boolean>(false);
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

export function useMagpieNav() {
  function syncViewportWidth(): void {
    if (typeof window === "undefined") return;
    sidebarWidth.value = clampSidebarWidth(sidebarWidth.value, window.innerWidth);
  }

  function setNavLayout(next: MagpieNavLayout, animate = true): void {
    const apply = (): void => {
      navLayout.value = next;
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
        runMagpieNavMorph(() => {
          setNavLayout("top", false);
          sidebarWidth.value = widthBeforeDrag;
        });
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
    navLayout.value = "top";
    sidebarWidth.value = MAGPIE_SIDE_DEFAULT;
    isDraggingSidebar.value = false;
  }

  return {
    navLayout: readonly(navLayout),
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
