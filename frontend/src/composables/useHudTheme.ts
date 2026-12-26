import { readonly, ref } from "vue";

import { isRecord } from "../api/guards";

export const HUD_THEMES = ["dark", "light"] as const;
export type HudTheme = (typeof HUD_THEMES)[number];
export type HudAppearance = HudTheme;

export function isHudAppearance(value: unknown): value is HudAppearance {
  return value === "dark" || value === "light";
}

export const HUD_EDGE_MODES = ["edge-right", "edge-left"] as const;
export type HudEdgeMode = (typeof HUD_EDGE_MODES)[number];

export const HUD_SURFACE_MODES = ["edge-right", "edge-left", "notch"] as const;
export type HudSurfaceMode = (typeof HUD_SURFACE_MODES)[number];

export type NativeHudMessage =
  | {
      readonly action: "resize";
      readonly width: number;
      readonly height: number;
      readonly mode: HudSurfaceMode;
    }
  | {
      readonly action: "setKeyboardFocus";
      readonly enabled: boolean;
    }
  | {
      readonly action: "openRoute";
      readonly path: string;
    }
  | {
      readonly action: "openExternal";
      readonly url: string;
    }
  | {
      readonly action: "openTongjiAuth";
    }
  | {
      readonly action: "toggleHud";
    }
  | {
      readonly action: "setMode";
      readonly mode: HudEdgeMode;
    }
  | {
      readonly action: "startWindowDrag";
    }
  | {
      readonly action: "toggleWindowZoom";
    }
  | {
      readonly action: "startOverlayDrag";
    }
  | {
      readonly action: "authSucceeded";
    };

const THEME_STORAGE_KEY = "tongji-hud:theme";
const SURFACE_MODE_STORAGE_KEY = "tongji-hud:surface-mode";

function isHudTheme(value: unknown): value is HudTheme {
  return value === "dark" || value === "light";
}

export function normalizeHudSurfaceMode(value: unknown): HudEdgeMode {
  return value === "edge-left" ? "edge-left" : "edge-right";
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
    // Ignore storage write errors in restricted browsing contexts.
  }
}

function safeRemoveStorage(key: string): void {
  try {
    if (typeof window === "undefined" || !("localStorage" in window)) {
      return;
    }
    window.localStorage.removeItem(key);
  } catch {
    // Ignore storage cleanup errors in restricted contexts.
  }
}

function applyThemeToDocument(next: HudTheme): void {
  if (typeof document !== "undefined" && document.documentElement !== null) {
    document.documentElement.dataset.theme = next;
    document.documentElement.classList.toggle("dark", next === "dark");
    document.documentElement.classList.toggle("light", next === "light");
  }
}

function detectDesktopApp(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host: unknown = window;
  if (!isRecord(host)) {
    return false;
  }
  return host["__TONGJI_HUD_DESKTOP__"] === true;
}

function resolveInitialTheme(): HudTheme {
  const stored = safeReadStorage(THEME_STORAGE_KEY);
  return isHudTheme(stored) ? stored : "dark";
}

function resolveInitialSurfaceMode(): HudEdgeMode {
  const stored = safeReadStorage(SURFACE_MODE_STORAGE_KEY);
  if (stored === "edge-left") {
    return "edge-left";
  }
  if (stored === "notch") {
    safeWriteStorage(SURFACE_MODE_STORAGE_KEY, "edge-right");
  }
  return "edge-right";
}

const theme = ref<HudTheme>(resolveInitialTheme());
const hudSurfaceMode = ref<HudEdgeMode>(resolveInitialSurfaceMode());
const floatingHudVisible = ref<boolean>(false);
const isDesktopApp = ref<boolean>(detectDesktopApp());

applyThemeToDocument(theme.value);

function setTheme(next: HudTheme): void {
  theme.value = next;
  applyThemeToDocument(next);
  safeWriteStorage(THEME_STORAGE_KEY, next);
}

function toggleTheme(): void {
  setTheme(theme.value === "dark" ? "light" : "dark");
}

function setHudSurfaceMode(next: HudSurfaceMode): void {
  const normalized = normalizeHudSurfaceMode(next);
  hudSurfaceMode.value = normalized;
  safeWriteStorage(SURFACE_MODE_STORAGE_KEY, normalized);
}

function refreshSurfaceModeFromStorage(): HudEdgeMode {
  const resolved = resolveInitialSurfaceMode();
  hudSurfaceMode.value = resolved;
  return resolved;
}

function toggleFloatingHud(): void {
  floatingHudVisible.value = !floatingHudVisible.value;
}

function setFloatingHudVisible(visible: boolean): void {
  floatingHudVisible.value = visible;
}

function refreshDesktopAppFlag(): boolean {
  const detected = detectDesktopApp();
  isDesktopApp.value = detected;
  return detected;
}

export function postNativeHudMessage(payload: NativeHudMessage): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host: unknown = window;
  if (!isRecord(host)) {
    return false;
  }
  const webkit = host["webkit"];
  if (!isRecord(webkit)) {
    return false;
  }
  const messageHandlers = webkit["messageHandlers"];
  if (!isRecord(messageHandlers)) {
    return false;
  }
  const handler = messageHandlers["tongjiHud"];
  if (!isRecord(handler)) {
    return false;
  }
  const postFn = handler["postMessage"];
  if (typeof postFn !== "function") {
    return false;
  }
  try {
    Reflect.apply(postFn, handler, [payload]);
    return true;
  } catch {
    return false;
  }
}

function resetForTests(): void {
  safeRemoveStorage(THEME_STORAGE_KEY);
  safeRemoveStorage(SURFACE_MODE_STORAGE_KEY);
  theme.value = "dark";
  hudSurfaceMode.value = "edge-right";
  floatingHudVisible.value = false;
  isDesktopApp.value = detectDesktopApp();
  applyThemeToDocument("dark");
}

export function useHudTheme() {
  refreshDesktopAppFlag();
  return {
    theme: readonly(theme),
    setTheme,
    toggleTheme,
    hudSurfaceMode: readonly(hudSurfaceMode),
    setHudSurfaceMode,
    refreshSurfaceModeFromStorage,
    floatingHudVisible: readonly(floatingHudVisible),
    toggleFloatingHud,
    setFloatingHudVisible,
    isDesktopApp: readonly(isDesktopApp),
    refreshDesktopAppFlag,
    postNativeHudMessage,
    resetForTests,
  };
}
