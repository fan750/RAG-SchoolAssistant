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

function readTargetRect(el: HTMLElement): PillRect | null {
  const width = el.offsetWidth;
  const height = el.offsetHeight;
  if (width <= 0 || height <= 0) {
    return null;
  }
  return {
    left: el.offsetLeft,
    top: el.offsetTop,
    width,
    height,
  };
}

function readLivePillRect(track: HTMLElement, pill: HTMLElement): PillRect | null {
  if (typeof track.getBoundingClientRect !== "function") {
    return null;
  }
  const trackRect = track.getBoundingClientRect();
  const pillRect = pill.getBoundingClientRect();
  if (pillRect.width <= 0 || pillRect.height <= 0) {
    return null;
  }
  return {
    left: pillRect.left - trackRect.left,
    top: pillRect.top - trackRect.top,
    width: pillRect.width,
    height: pillRect.height,
  };
}

function cancelActiveAnimation(state: SlidingState): void {
  if (state.anim !== null) {
    try {
      state.anim.cancel();
    } catch {
      // Ignore already-cancelled animations cleanly.
    }
    state.anim = null;
  }
}

function syncSlidingPill(track: HTMLElement, animate: boolean): void {
  const state = SLIDING_STATES.get(track);
  if (state === undefined) {
    return;
  }

  const activeEl = findActiveTab(track);
  if (activeEl === null) {
    cancelActiveAnimation(state);
    state.pill.style.opacity = "0";
    delete track.dataset["slidingReady"];
    state.lastRect = null;
    return;
  }

  const target = readTargetRect(activeEl);
  if (target === null) {
    cancelActiveAnimation(state);
    state.pill.style.opacity = "0";
    delete track.dataset["slidingReady"];
    return;
  }

  // Capture current visual rect BEFORE snapping (supports mid-flight interruption cleanly).
  const fromRect =
    state.anim !== null
      ? (readLivePillRect(track, state.pill) ?? state.lastRect)
      : state.lastRect;

  cancelActiveAnimation(state);

  const computedRadius =
    typeof window !== "undefined" && typeof window.getComputedStyle === "function"
      ? window.getComputedStyle(activeEl).borderRadius
      : "";
  state.pill.style.borderRadius =
    computedRadius && computedRadius !== "0px" ? computedRadius : "9999px";
  state.pill.style.left = `${target.left}px`;
  state.pill.style.top = `${target.top}px`;
  state.pill.style.width = `${target.width}px`;
  state.pill.style.height = `${target.height}px`;
  state.pill.style.opacity = "1";
  track.dataset["slidingReady"] = "true";

  const canAnimate =
    animate &&
    fromRect !== null &&
    !prefersReducedMotion() &&
    typeof state.pill.animate === "function" &&
    (Math.abs(fromRect.left - target.left) > 0.5 ||
      Math.abs(fromRect.top - target.top) > 0.5 ||
      Math.abs(fromRect.width - target.width) > 0.5);

  if (canAnimate && fromRect !== null) {
    const dx = fromRect.left - target.left;
    const dy = fromRect.top - target.top;
    const sx = Math.max(0.25, Math.min(4, fromRect.width / target.width));
    const sy = Math.max(0.5, Math.min(2, fromRect.height / target.height));
    // Subtle mid-flight stretch + ~12% height compression per ui-continuity mode g.
    const midSx = Math.min(2.2, Math.max(1.04, (1 + sx) / 2 + 0.06));

    const anim = state.pill.animate(
      [
        {
          transform: `translate3d(${dx.toFixed(2)}px, ${dy.toFixed(2)}px, 0) scale(${sx.toFixed(3)}, ${sy.toFixed(3)})`,
        },
        {
          offset: 0.42,
          transform: `translate3d(${(dx * 0.32).toFixed(2)}px, ${(dy * 0.32).toFixed(2)}px, 0) scale(${midSx.toFixed(3)}, 0.88)`,
        },
        {
          transform: "translate3d(0, 0, 0) scale(1, 1)",
        },
      ],
      {
        duration: 240,
        easing: "cubic-bezier(0.32, 0.72, 0, 1)",
      },
    );
    state.anim = anim;
    anim.onfinish = () => {
      if (state.anim === anim) {
        state.anim = null;
      }
    };
  }

  state.lastRect = target;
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
