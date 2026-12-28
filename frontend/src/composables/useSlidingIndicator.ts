import type { ObjectDirective } from "vue";

import { prefersReducedMotion } from "./useMagpieNav";

interface PillRect {
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
}

interface SlidingState {
  pill: HTMLSpanElement;
  lastRect: PillRect | null;
  anim: Animation | null;
  observer: ResizeObserver | null;
  rafId: number | null;
}

const SLIDING_STATES = new WeakMap<HTMLElement, SlidingState>();

const ACTIVE_SELECTOR = [
  '[aria-selected="true"]',
  '[aria-pressed="true"]',
  '[aria-checked="true"]',
  '[data-selected="true"]',
  ".hud-seg-pill-active",
].join(", ");

function findActiveTab(track: HTMLElement): HTMLElement | null {
  return track.querySelector<HTMLElement>(ACTIVE_SELECTOR);
}

function readTargetRect(track: HTMLElement, tab: HTMLElement): PillRect | null {
  const width = tab.offsetWidth;
  const height = tab.offsetHeight;
  if (!width || !height) return null;

  // Both DOMRects include the parent's scale, while scroll offsets are already local.
  const box = track.getBoundingClientRect();
  const button = tab.getBoundingClientRect();
  const scale = track.offsetWidth ? box.width / track.offsetWidth : 1;
  return {
    left: Math.round((button.left - box.left) / scale - track.clientLeft + track.scrollLeft),
    top: Math.round((button.top - box.top) / scale - track.clientTop + track.scrollTop),
    width,
    height,
  };
}

function pillFrame(rect: PillRect) {
  return {
    transform: `translate(${rect.left}px, ${rect.top}px)`,
    width: `${rect.width}px`,
    height: `${rect.height}px`,
  };
}

function cancelActiveAnimation(state: SlidingState): void {
  state.anim?.cancel();
  state.anim = null;
}

function syncSlidingPill(track: HTMLElement, animate: boolean): void {
  const state = SLIDING_STATES.get(track);
  if (!state) return;

  const tab = findActiveTab(track);
  const target = tab && readTargetRect(track, tab);
  const { pill, lastRect } = state;
  if (!target) {
    cancelActiveAnimation(state);
    pill.style.opacity = "0";
    delete track.dataset.slidingReady;
    state.lastRect = null;
    return;
  }

  // A render or resize notification for the same destination must not stop a glide.
  if (lastRect && lastRect.left === target.left && lastRect.top === target.top &&
      lastRect.width === target.width && lastRect.height === target.height) return;

  const to = pillFrame(target);
  let from = lastRect && pillFrame(lastRect);
  if (state.anim) {
    const live = getComputedStyle(pill);
    from = { transform: live.transform, width: live.width, height: live.height };
    cancelActiveAnimation(state);
  }
  const radius = getComputedStyle(tab).borderRadius;
  Object.assign(pill.style, to, {
    opacity: "1",
    borderRadius: radius && radius !== "0px" ? radius : "9999px",
  });
  state.lastRect = target;
  track.dataset.slidingReady = "true";

  if (!animate || !from || document.documentElement.dataset.motion === "reduce" ||
      prefersReducedMotion() || typeof pill.animate !== "function") return;

  const frames = from.height === to.height
    ? [from, to].map(({ transform, width }) => ({ transform, width }))
    : [from, to];
  const animation = pill.animate(frames, {
    id: "thumb",
    duration: 280,
    easing: "cubic-bezier(.2, .8, .2, 1)",
  });
  state.anim = animation;
  animation.onfinish = () => {
    if (state.anim === animation) state.anim = null;
  };
}

function scheduleSync(track: HTMLElement, animate: boolean): void {
  const state = SLIDING_STATES.get(track);
  if (state === undefined) {
    return;
  }
  if (state.rafId !== null && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(state.rafId);
    state.rafId = null;
  }
  if (typeof requestAnimationFrame === "function") {
    state.rafId = requestAnimationFrame(() => {
      state.rafId = null;
      syncSlidingPill(track, animate);
    });
  } else {
    syncSlidingPill(track, animate);
  }
}

export const vSlidingPill: ObjectDirective<HTMLElement, unknown> = {
  mounted(el) {
    if (typeof document === "undefined") {
      return;
    }
    el.classList.add("hud-sliding-track");
    const pill = document.createElement("span");
    pill.setAttribute("aria-hidden", "true");
    pill.setAttribute("data-hud-sliding-pill", "true");
    pill.className = "hud-sliding-pill";
    el.prepend(pill);

    const state: SlidingState = {
      pill,
      lastRect: null,
      anim: null,
      observer: null,
      rafId: null,
    };
    SLIDING_STATES.set(el, state);

    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => {
        syncSlidingPill(el, false);
      });
      observer.observe(el);
      state.observer = observer;
    }

    syncSlidingPill(el, false);
    scheduleSync(el, false);
  },
  updated(el, binding) {
    if (binding.value !== binding.oldValue) {
      syncSlidingPill(el, true);
    } else {
      scheduleSync(el, false);
    }
  },
  beforeUnmount(el) {
    const state = SLIDING_STATES.get(el);
    if (state === undefined) {
      return;
    }
    if (state.rafId !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(state.rafId);
    }
    cancelActiveAnimation(state);
    state.observer?.disconnect();
    state.pill.remove();
    delete el.dataset["slidingReady"];
    SLIDING_STATES.delete(el);
  },
};

const FOCUSABLE_SELECTOR = [
  'button:not([disabled]):not([tabindex="-1"])',
  'a[href]:not([tabindex="-1"])',
  'input:not([disabled]):not([type="hidden"]):not([tabindex="-1"])',
  'select:not([disabled]):not([tabindex="-1"])',
  'textarea:not([disabled]):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

export function captureActiveElement(): HTMLElement | null {
  if (typeof document === "undefined") {
    return null;
  }
  return document.activeElement instanceof HTMLElement ? document.activeElement : null;
}

export function focusFirstInteractive(container: HTMLElement | null): void {
  if (container === null) {
    return;
  }
  const target = container.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
  if (target !== null) {
    target.focus({ preventScroll: true });
    return;
  }
  if (typeof container.focus === "function") {
    container.focus({ preventScroll: true });
  }
}

export function restoreFocusSafely(previous: HTMLElement | null): void {
  if (previous === null || !previous.isConnected) {
    return;
  }
  try {
    previous.focus({ preventScroll: true });
  } catch {
    // Ignore unfocusable detached elements cleanly.
  }
}
